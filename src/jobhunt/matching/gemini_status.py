"""Gemini billing & quota status tracking across live calls, tailored resumes, and scheduled runs."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from jobhunt.matching.gemini import GeminiBillingError, GeminiQuotaError, is_billing_error
from jobhunt.timeutil import parse_iso, to_iso, utc_now

GEMINI_STATUS_KEY = "gemini_api_status"
BILLING_PROBE_COOLDOWN_MINUTES = 30
CREDIT_FIX_SENTENCE = "Prepayment credits depleted — add credits in Google AI Studio or Cloud billing to restore Gemini calls."
BALANCE_FIX_SENTENCE = (
    "Billing account has an outstanding balance — pay the outstanding balance at the billing page "
    "(https://aistudio.google.com/billing) in Google AI Studio; adding credits may not fix it."
)
QUOTA_FIX_SENTENCE = "Gemini rate or daily quota limit (429) hit recently; retry later or lower daily call limits."

_HTTP_STATUS_RE = re.compile(r"HTTP (\d{3})")


@dataclass(frozen=True)
class GeminiBillingStatus:
    """Normalized Gemini billing and recent-error state for Health, morning-check, and doctor."""

    status: str                  # "ok" | "billing" | "quota"
    label: str                   # "OK" | "billing error (402) since <date>" | "billing error (403) since <date>" | "quota/rate error (429) since <date>"
    message: str                 # Plain-language status / remediation sentence
    billing_kind: str | None = None  # "credits_depleted" | "outstanding_balance" | None
    since: str | None = None
    last_seen_at: str | None = None
    recent_error_24h: bool = False
    recent_code: int | None = None
    detail: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "label": self.label,
            "message": self.message,
            "billing_kind": self.billing_kind,
            "since": self.since,
            "last_seen_at": self.last_seen_at,
            "recent_error_24h": self.recent_error_24h,
            "recent_code": self.recent_code,
            "detail": self.detail,
        }


def classify_billing_issue(text: str, status: int | None = None) -> tuple[str, str]:
    """Return `(billing_kind, guidance_message)` distinguishing 402 credits depleted vs 403 outstanding balance."""
    lowered = (text or "").lower()
    if (
        status == 403
        or "outstanding balance" in lowered
        or "billing account" in lowered
        or "aistudio.google.com/billing" in lowered
        or ("make a payment" in lowered and "billing" in lowered)
    ):
        return "outstanding_balance", BALANCE_FIX_SENTENCE
    return "credits_depleted", CREDIT_FIX_SENTENCE


def is_quota_error(error: BaseException | str, status: int | None = None) -> bool:
    """True when an error represents an HTTP 429 rate or quota limit (not billing depletion)."""
    if is_billing_error(error, status):
        return False
    code = status if status is not None else getattr(error, "status", None)
    if isinstance(error, GeminiQuotaError) or code == 429:
        return True
    lowered = str(error).lower()
    return "http 429" in lowered or "rate limited" in lowered or "quota" in lowered


def _extract_http_code(text: str, explicit: int | None = None) -> int | None:
    if explicit is not None:
        return explicit
    match = _HTTP_STATUS_RE.search(text or "")
    return int(match.group(1)) if match else None


def _ensure_app_state(connection: sqlite3.Connection) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'app_state'"
    ).fetchone()
    return row is not None


def record_gemini_outcome(
    connection: sqlite3.Connection,
    *,
    ok: bool,
    error: BaseException | None = None,
    status_code: int | None = None,
    message: str = "",
    now: datetime | None = None,
    probe_attempted: bool = False,
) -> None:
    """Persist the latest Gemini API call outcome in `app_state` (safe no-op if `app_state` is absent)."""
    try:
        if not _ensure_app_state(connection):
            return
    except sqlite3.OperationalError:
        return

    current_time = now or utc_now()
    now_iso = to_iso(current_time)

    if ok:
        payload = {
            "status": "ok",
            "http_status": 200,
            "since": None,
            "last_seen_at": now_iso,
            "last_ok_at": now_iso,
            "last_probe_at": now_iso,
            "message": "",
        }
    else:
        raw_text = f"{error or ''} {message}".strip()
        code = _extract_http_code(raw_text, status_code or getattr(error, "status", None))
        if is_billing_error(error or raw_text, code):
            kind = "billing"
            code = code or 402
        elif is_quota_error(error or raw_text, code):
            kind = "quota"
            code = code or 429
        else:
            return

        existing: dict[str, Any] = {}
        row = connection.execute("SELECT value FROM app_state WHERE key = ?", (GEMINI_STATUS_KEY,)).fetchone()
        if row and row[0]:
            try:
                existing = json.loads(row[0])
            except ValueError:
                existing = {}

        since = existing.get("since") if existing.get("status") == kind and existing.get("since") else now_iso
        codes_seen = list(existing.get("codes_seen") or []) if existing.get("status") == kind else []
        if code not in codes_seen:
            codes_seen.append(code)
        last_probe = now_iso if probe_attempted else (existing.get("last_probe_at") if existing.get("status") == kind else None)
        payload = {
            "status": kind,
            "http_status": code,
            "codes_seen": codes_seen,
            "since": since,
            "last_seen_at": now_iso,
            "last_ok_at": existing.get("last_ok_at"),
            "last_probe_at": last_probe,
            "message": raw_text[:300],
        }

    connection.execute(
        """INSERT INTO app_state (key, value, updated_at) VALUES (?, ?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
        (GEMINI_STATUS_KEY, json.dumps(payload), now_iso),
    )


def billing_probe_gate(
    connection: sqlite3.Connection | None,
    *,
    now: datetime | None = None,
    cooldown_minutes: int = BILLING_PROBE_COOLDOWN_MINUTES,
) -> tuple[bool, bool, str]:
    """Advisory billing check: never locks out permanently; allows 1 probe per `cooldown_minutes` after failure.

    Returns `(allowed, billing_active, reason)`:
    - `(True, False, "")` when billing status is OK (or unknown) -> proceed normally.
    - `(True, True, "")` when billing error is active and no probe failed within `cooldown_minutes` -> allow 1 probe call.
    - `(False, True, reason)` when a billing probe already failed within `cooldown_minutes` -> skip Gemini calls until cooldown elapses.
    """
    if connection is None:
        return True, False, ""
    current = now or utc_now()
    status = get_gemini_billing_status(connection, now=current)
    if status.status != "billing":
        return True, False, ""

    last_probe_dt: datetime | None = None
    try:
        if _ensure_app_state(connection):
            row = connection.execute("SELECT value FROM app_state WHERE key = ?", (GEMINI_STATUS_KEY,)).fetchone()
            if row and row[0]:
                state = json.loads(row[0])
                raw_probe = state.get("last_probe_at")
                if raw_probe:
                    last_probe_dt = parse_iso(raw_probe)
    except (sqlite3.OperationalError, ValueError, TypeError):
        last_probe_dt = None

    if last_probe_dt is not None:
        elapsed = current - last_probe_dt
        window = timedelta(minutes=max(1, cooldown_minutes))
        if elapsed < window:
            wait_mins = max(1, int((window - elapsed).total_seconds() // 60) + 1)
            return False, True, (
                f"Gemini billing error cooldown active (1 probe per {cooldown_minutes}m; retry in ~{wait_mins}m)"
            )
    return True, True, ""


def _format_local_date(iso_ts: str, config: Any | None) -> str:
    try:
        dt = parse_iso(iso_ts)
        tz_name = getattr(getattr(config, "schedule", None), "timezone", None)
        if tz_name:
            from jobhunt.schedule.definitions import zone
            dt = dt.astimezone(zone(tz_name))
        return dt.date().isoformat()
    except Exception:
        return iso_ts[:10]


def get_gemini_billing_status(
    connection: sqlite3.Connection | None,
    config: Any | None = None,
    now: datetime | None = None,
) -> GeminiBillingStatus:
    """Compute Gemini billing & recent 402/429 status from `app_state`, `llm_usage`, `tailored_resumes`, and `scheduled_runs`."""
    current = now or utc_now()
    if connection is None:
        return GeminiBillingStatus(status="ok", label="OK", message="OK")

    state: dict[str, Any] = {}
    last_ok_dt: datetime | None = None

    try:
        if _ensure_app_state(connection):
            row = connection.execute("SELECT value FROM app_state WHERE key = ?", (GEMINI_STATUS_KEY,)).fetchone()
            if row and row[0]:
                state = json.loads(row[0])
                if state.get("last_ok_at"):
                    try:
                        last_ok_dt = parse_iso(state["last_ok_at"])
                    except ValueError:
                        last_ok_dt = None
    except (sqlite3.OperationalError, ValueError):
        state = {}

    try:
        row = connection.execute(
            "SELECT MAX(created_at) FROM llm_usage WHERE model NOT LIKE 'ollama:%' AND calls > 0"
        ).fetchone()
        if row and row[0]:
            usage_dt = parse_iso(row[0])
            if last_ok_dt is None or usage_dt > last_ok_dt:
                last_ok_dt = usage_dt
    except (sqlite3.OperationalError, ValueError):
        pass

    billing_events: list[tuple[datetime, int, str]] = []
    quota_events: list[tuple[datetime, int, str]] = []

    def _collect(ts_raw: str | None, text: str | None) -> None:
        if not ts_raw or not text:
            return
        try:
            dt = parse_iso(ts_raw)
        except ValueError:
            return
        if last_ok_dt is not None and dt <= last_ok_dt:
            return
        code = _extract_http_code(text)
        if is_billing_error(text, code):
            billing_events.append((dt, code or 402, text[:240]))
        elif is_quota_error(text, code):
            quota_events.append((dt, code or 429, text[:240]))

    if state.get("status") == "billing" and state.get("last_seen_at"):
        try:
            seen_dt = parse_iso(state["last_seen_at"])
            if last_ok_dt is None or seen_dt > last_ok_dt:
                since_dt = parse_iso(state["since"]) if state.get("since") else seen_dt
                code_num = int(state.get("http_status") or 402)
                msg_txt = str(state.get("message") or "")
                billing_events.append((since_dt, 402 if 402 in (state.get("codes_seen") or []) else code_num, msg_txt))
                billing_events.append((seen_dt, code_num, msg_txt))
        except (ValueError, TypeError):
            pass
    elif state.get("status") == "quota" and state.get("last_seen_at"):
        try:
            seen_dt = parse_iso(state["last_seen_at"])
            if last_ok_dt is None or seen_dt > last_ok_dt:
                since_dt = parse_iso(state["since"]) if state.get("since") else seen_dt
                quota_events.append((since_dt, 429, str(state.get("message") or "")))
                quota_events.append((seen_dt, 429, str(state.get("message") or "")))
        except (ValueError, TypeError):
            pass

    for table, ts_col, msg_col in (
        ("tailored_resumes", "created_at", "message"),
        ("scheduled_runs", "started_at", "error"),
    ):
        try:
            rows = connection.execute(
                f"SELECT {ts_col}, {msg_col} FROM {table} WHERE {msg_col} IS NOT NULL AND {msg_col} != ''"
            ).fetchall()
            for r in rows:
                _collect(r[0], r[1])
        except sqlite3.OperationalError:
            pass

    cutoff_24h = current - timedelta(hours=24)

    if billing_events:
        billing_events.sort(key=lambda item: item[0])
        earliest_dt, earliest_code, _ = billing_events[0]
        latest_dt, latest_code, latest_msg = billing_events[-1]
        since_iso = to_iso(earliest_dt)
        last_iso = to_iso(latest_dt)
        since_date = _format_local_date(since_iso, config)
        billing_kind, guidance = classify_billing_issue(latest_msg, latest_code)
        display_code = 403 if billing_kind == "outstanding_balance" else (
            402 if any(c == 402 for _, c, _ in billing_events) else latest_code
        )
        recent_24h = latest_dt >= cutoff_24h
        return GeminiBillingStatus(
            status="billing",
            label=f"billing error ({display_code}) since {since_date}",
            message=guidance,
            billing_kind=billing_kind,
            since=since_iso,
            last_seen_at=last_iso,
            recent_error_24h=recent_24h,
            recent_code=latest_code if recent_24h else None,
            detail=latest_msg or None,
        )

    if quota_events:
        quota_events.sort(key=lambda item: item[0])
        earliest_dt, _, _ = quota_events[0]
        latest_dt, latest_code, latest_msg = quota_events[-1]
        recent_24h = latest_dt >= cutoff_24h
        if recent_24h:
            since_iso = to_iso(earliest_dt)
            since_date = _format_local_date(since_iso, config)
            return GeminiBillingStatus(
                status="quota",
                label=f"quota/rate error (429) since {since_date}",
                message=QUOTA_FIX_SENTENCE,
                since=since_iso,
                last_seen_at=to_iso(latest_dt),
                recent_error_24h=True,
                recent_code=latest_code,
                detail=latest_msg or None,
            )

    return GeminiBillingStatus(status="ok", label="OK", message="OK")
