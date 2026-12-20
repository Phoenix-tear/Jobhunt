"""What the Health page, schedule-status, doctor, and morning check show about scheduled tasks and Gmail status."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from jobhunt.alerts.gmail import READONLY_SCOPE
from jobhunt.config import Config
from jobhunt.schedule.definitions import (
    DEFAULT_MISSED_CAP,
    DEFAULT_MISSED_WINDOW_DAYS,
    build_task_specs,
    count_missed_runs,
    describe_triggers,
    next_occurrence,
    resolved_timezone,
)
from jobhunt.schedule.runner import GMAIL_STATE_KEY, REAUTH_COMMAND, get_state
from jobhunt.timeutil import to_iso

GMAIL_EXPIRED_MESSAGE = (
    "Gmail authorization expired. Run `jobhunt gmail-auth` "
    "(see SETUP.md; projects in Google's Testing mode get 7-day tokens)"
)
GMAIL_NOT_CONFIGURED_MESSAGE = "Gmail not configured"


def local_gmail_status(connection: sqlite3.Connection | None, config: Config) -> tuple[str, str, str | None]:
    """Return `(state, message, detail)` using local files and DB state only (no network calls).

    `state` is one of: `"ok"`, `"auth_expired"`, `"not_configured"`.
    """
    creds_file = config.resolve_path(config.email.credentials_file)
    token_file = config.resolve_path(config.email.token_file)
    gmail_state = get_state(connection, GMAIL_STATE_KEY) if connection is not None else None
    gmail_state = gmail_state if isinstance(gmail_state, dict) else {}

    if gmail_state.get("expired"):
        return "auth_expired", GMAIL_EXPIRED_MESSAGE, str(gmail_state.get("reason") or "") or None
    if not creds_file.is_file():
        return "not_configured", GMAIL_NOT_CONFIGURED_MESSAGE, None

    # Credentials exist: any missing/invalid/rejected/wrong-scope token is an authorization problem, never "not configured".
    if not token_file.is_file():
        return "auth_expired", GMAIL_EXPIRED_MESSAGE, "token file not found"
    try:
        data = json.loads(token_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "auth_expired", GMAIL_EXPIRED_MESSAGE, "token file is not valid JSON"
    if not isinstance(data, dict):
        return "auth_expired", GMAIL_EXPIRED_MESSAGE, "token file content is not a JSON object"
    scopes = data.get("scopes") if isinstance(data.get("scopes"), list) else []
    if [str(s) for s in scopes] != [READONLY_SCOPE]:
        return "auth_expired", GMAIL_EXPIRED_MESSAGE, "token does not carry exactly the read-only scope"
    return "ok", "Gmail configured", None


def build_schedule_health(
    connection: sqlite3.Connection,
    config: Config,
    now: datetime,
    *,
    max_missed_days: int = DEFAULT_MISSED_WINDOW_DAYS,
    missed_cap: int = DEFAULT_MISSED_CAP,
) -> dict[str, Any]:
    """{'tasks': [...], 'gmail_status': str, 'gmail_auth_expired': bool, ...}. `now` is timezone-aware (UTC)."""
    specs = build_task_specs(config.schedule)
    tasks: list[dict[str, Any]] = []
    try:
        any_run = connection.execute("SELECT 1 FROM scheduled_runs LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError:
        any_run = False
    tz_name = resolved_timezone(config)
    gmail_status, gmail_message, gmail_detail = local_gmail_status(connection, config)
    gmail_state = get_state(connection, GMAIL_STATE_KEY) or {}
    gmail_expired = gmail_status == "auth_expired"
    email_skip_reason: str | None = None
    if gmail_status == "not_configured":
        email_skip_reason = GMAIL_NOT_CONFIGURED_MESSAGE
    elif gmail_status == "auth_expired":
        email_skip_reason = GMAIL_EXPIRED_MESSAGE

    for key, spec in specs.items():
        last = last_ok = None
        if any_run:
            last = connection.execute(
                "SELECT * FROM scheduled_runs WHERE task = ? ORDER BY id DESC LIMIT 1", (key,)).fetchone()
            last_ok = connection.execute(
                "SELECT started_at FROM scheduled_runs WHERE task = ? AND status = 'ok' ORDER BY id DESC LIMIT 1",
                (key,)).fetchone()
        nxt = next_occurrence(spec, now, tz_name)
        skipped_reason = email_skip_reason if key == "ingest-email" else None
        missed = count_missed_runs(
            spec,
            last_ok["started_at"] if last_ok is not None else None,
            now,
            tz_name,
            max_days=max_missed_days,
            cap=missed_cap,
            skipped_reason=skipped_reason,
        )
        tasks.append({
            "task": key, "name": spec.task_name(config.schedule.task_prefix), "description": spec.description,
            "schedule": describe_triggers(spec, tz_name), "heavy": spec.heavy,
            "last_run_at": last["started_at"] if last else None,
            "last_status": "skipped" if skipped_reason else (last["status"] if last else None),
            "last_duration_seconds": last["duration_seconds"] if last else None,
            "last_detail": skipped_reason or ((last["detail"] or last["error"]) if last else None),
            "last_ok_at": last_ok["started_at"] if last_ok else None,
            "next_run_at": to_iso(nxt) if nxt else None,
            "missed_runs": missed,
            "missed_warning": missed > config.schedule.missed_runs_warning,
            "skipped_reason": skipped_reason,
        })
    missed_list = [
        {"task": t["task"], "name": t["name"], "missed_runs": t["missed_runs"]}
        for t in tasks
        if t["missed_runs"] > 0 and not t["skipped_reason"]
    ]
    return {
        "backend": config.schedule.backend,
        "tasks": tasks,
        "missed_runs": missed_list,
        "gmail_status": gmail_status,
        "gmail_message": gmail_message,
        "gmail_auth_expired": gmail_expired,
        "gmail_auth_reason": gmail_detail or gmail_state.get("reason"),
        "gmail_auth_since": gmail_state.get("since"),
        "gmail_reauth_command": gmail_state.get("command") or REAUTH_COMMAND,
    }


__all__ = [
    "GMAIL_EXPIRED_MESSAGE",
    "GMAIL_NOT_CONFIGURED_MESSAGE",
    "build_schedule_health",
    "local_gmail_status",
]
