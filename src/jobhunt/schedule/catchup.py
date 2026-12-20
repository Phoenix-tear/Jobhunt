"""Catch-up runner for missed non-paid scheduled tasks (Brief v23 Part B).

Runs due non-paid tasks that missed their window on app start or when triggered from Health:
- ingest (`ingest` + `relevance-run`)
- match (`match --skip-paid`, or full `match` ONLY when daily budget allows AND Gemini billing status is OK)
- triage (`triage-llm-run --apply`, local-LLM-first; skips Gemini confirmation unless budget & billing allow)

Paid Gemini work is NEVER started when billing status is not OK or daily budget caps are exhausted.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from jobhunt.config import Config
from jobhunt.matching.budget import UsageLedger
from jobhunt.matching.gemini_status import get_gemini_billing_status
from jobhunt.platform.locking import pid_alive
from jobhunt.platform.process import run_hidden
from jobhunt.schedule.definitions import build_task_specs, count_missed_runs, resolved_timezone
from jobhunt.schedule.runner import RunLock, _console_python, redact
from jobhunt.timeutil import to_iso, utc_now

logger = logging.getLogger(__name__)

# Catch-up order: ingest -> match (embed/rank) -> triage (local)
CATCHUP_TASKS: tuple[str, ...] = ("ingest", "match", "triage")

_catchup_guard = threading.Lock()
_catchup_running = False


@dataclass(frozen=True)
class CatchupPlanItem:
    task: str
    missed_runs: int
    steps: tuple[tuple[str, ...], ...]
    paid_allowed: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "missed_runs": self.missed_runs,
            "steps": [" ".join(step) for step in self.steps],
            "paid_allowed": self.paid_allowed,
            "reason": self.reason,
        }


def should_allow_paid_work(connection: sqlite3.Connection, config: Config, now: datetime) -> tuple[bool, str]:
    """True only when Gemini billing status is OK and daily/monthly budget caps still have room."""
    try:
        billing = get_gemini_billing_status(connection, config, now)
        if billing.status != "ok":
            return False, f"Gemini billing not OK ({billing.label})"
    except Exception as exc:  # noqa: BLE001 - fail closed for paid work
        return False, f"could not verify Gemini billing status ({exc})"
    try:
        tz_name = resolved_timezone(config)
        summary = UsageLedger(connection, config.pricing, clock=lambda: now, timezone_name=tz_name).summary()
        if summary.generate_calls_today >= config.budget.daily_calls:
            return False, f"daily pipeline call cap reached ({summary.generate_calls_today}/{config.budget.daily_calls})"
        if summary.usd_month >= config.budget.monthly_usd:
            return False, f"monthly USD cap reached (${summary.usd_month:.2f}/${config.budget.monthly_usd:.2f})"
    except sqlite3.OperationalError:
        return False, "usage ledger unavailable"
    return True, "budget and billing OK"


def find_due_catchup_tasks(
    connection: sqlite3.Connection,
    config: Config,
    now: datetime,
    *,
    allow_paid_if_ok: bool = True,
) -> list[CatchupPlanItem]:
    """Return missed catch-up tasks in execution order (ingest -> match -> triage).

    Never includes paid Gemini work unless `allow_paid_if_ok` is True AND billing status is OK AND budget allows.
    """
    specs = build_task_specs(config.schedule)
    tz_name = resolved_timezone(config)
    try:
        has_runs = connection.execute("SELECT 1 FROM scheduled_runs LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError:
        return []
    if not has_runs:
        return []

    paid_ok, paid_reason = (False, "non-paid catch-up only")
    if allow_paid_if_ok:
        paid_ok, paid_reason = should_allow_paid_work(connection, config, now)

    plan: list[CatchupPlanItem] = []
    for key in CATCHUP_TASKS:
        spec = specs.get(key)
        if spec is None:
            continue
        last_ok = connection.execute(
            "SELECT started_at FROM scheduled_runs WHERE task = ? AND status = 'ok' ORDER BY id DESC LIMIT 1",
            (key,),
        ).fetchone()
        last_ok_at = last_ok["started_at"] if last_ok else None
        missed = count_missed_runs(spec, last_ok_at, now, tz_name)
        if missed <= 0:
            continue
        if key == "ingest":
            steps: tuple[tuple[str, ...], ...] = (("ingest",), ("relevance-run",))
            reason = f"missed {missed} run(s) since {last_ok_at} (non-paid)"
            plan.append(CatchupPlanItem(key, missed, steps, False, reason))
        elif key == "match":
            if paid_ok:
                steps = (("match",),)
                reason = f"missed {missed} run(s) since {last_ok_at} ({paid_reason})"
            else:
                steps = (("match", "--skip-paid"),)
                reason = f"missed {missed} run(s) since {last_ok_at}; paid steps skipped ({paid_reason})"
            plan.append(CatchupPlanItem(key, missed, steps, paid_ok, reason))
        elif key == "triage":
            # triage-llm-run is local-LLM-first; pass --apply without forcing paid calls
            steps = (("triage-llm-run", "--apply"),)
            reason = f"missed {missed} run(s) since {last_ok_at} (local triage)"
            plan.append(CatchupPlanItem(key, missed, steps, False, reason))
    return plan


def run_catchup(
    connection: sqlite3.Connection,
    config: Config,
    config_path: Path,
    *,
    now: datetime | None = None,
    trigger: str = "catchup",
    allow_paid_if_ok: bool = True,
    python: str | None = None,
    run_command: Callable[[list[str], float], tuple[int, str]] | None = None,
    alive: Callable[[int], bool] = pid_alive,
) -> dict[str, Any]:
    """Execute missed catch-up tasks sequentially, guarded by RunLock."""
    ts = now or utc_now()
    plan = find_due_catchup_tasks(connection, config, ts, allow_paid_if_ok=allow_paid_if_ok)
    if not plan:
        return {"started": False, "reason": "no missed tasks", "tasks": [], "results": []}

    settings = config.schedule
    lock = RunLock(config.resolve_path(settings.lock_file), "catchup", settings.execution_limit_hours * 3600 + 600, alive=alive)
    if not lock.try_acquire():
        return {
            "started": False,
            "reason": f"another scheduled run holds the lock: {lock.holder_description()}",
            "tasks": [item.as_dict() for item in plan],
            "results": [],
        }

    py = python or _console_python()
    runner = run_command or (lambda cmd, timeout: run_hidden(cmd, timeout=timeout))
    timeout_s = max(300.0, float(settings.execution_limit_hours * 3600))
    results: list[dict[str, Any]] = []
    try:
        for item in plan:
            cursor = connection.execute(
                "INSERT INTO scheduled_runs (task, trigger, started_at, status) VALUES (?, ?, ?, 'running')",
                (item.task, trigger, to_iso(utc_now())),
            )
            connection.commit()
            run_id = int(cursor.lastrowid)
            t0 = utc_now()
            step_ok = True
            details: list[str] = []
            error = ""
            exit_code = 0
            try:
                for step in item.steps:
                    cmd = [py, "-m", "jobhunt", "--config", str(config_path), *step]
                    code, out = runner(cmd, timeout_s)
                    details.append(f"{' '.join(step)}: exit {code}")
                    if code != 0:
                        step_ok = False
                        exit_code = code
                        last_line = redact(out.strip().splitlines()[-1])[:200] if out.strip() else f"exit {code}"
                        error = f"{' '.join(step)}: {last_line}"
                        break
            except Exception as exc:  # noqa: BLE001 - always finalize scheduled_runs row
                step_ok = False
                exit_code = 1
                error = redact(f"{type(exc).__name__}: {exc}")[:400]
            dur = round((utc_now() - t0).total_seconds(), 1)
            status = "ok" if step_ok else "failed"
            connection.execute(
                """UPDATE scheduled_runs
                   SET finished_at = ?, status = ?, detail = ?, error = ?, exit_code = ?, duration_seconds = ?
                   WHERE id = ?""",
                (to_iso(utc_now()), status, "; ".join(details)[:500], error[:500], exit_code, dur, run_id),
            )
            connection.commit()
            results.append({"task": item.task, "status": status, "duration_seconds": dur, "detail": "; ".join(details), "error": error})
    finally:
        lock.release()
    return {"started": True, "reason": "completed", "tasks": [item.as_dict() for item in plan], "results": results}


def is_catchup_running() -> bool:
    with _catchup_guard:
        return _catchup_running


def start_catchup_in_background(
    config: Config,
    config_path: Path | None = None,
    *,
    trigger: str = "catchup",
    allow_paid_if_ok: bool = True,
) -> dict[str, Any]:
    """Start missed-task catch-up on a daemon thread without blocking app startup or HTTP requests."""
    global _catchup_running
    from jobhunt.db import connect

    cfg_path = config_path or (config.project_root / "config.yaml")
    with _catchup_guard:
        if _catchup_running:
            return {"started": False, "reason": "catch-up is already running", "tasks": []}
        conn = connect(config.database_file)
        try:
            plan = find_due_catchup_tasks(conn, config, utc_now(), allow_paid_if_ok=allow_paid_if_ok)
        finally:
            conn.close()
        if not plan:
            return {"started": False, "reason": "no missed tasks to catch up", "tasks": []}
        lock = RunLock(
            config.resolve_path(config.schedule.lock_file),
            "catchup-probe",
            config.schedule.execution_limit_hours * 3600 + 600,
        )
        if not lock.try_acquire():
            return {
                "started": False,
                "reason": f"another scheduled run holds the lock: {lock.holder_description()}",
                "tasks": [item.as_dict() for item in plan],
            }
        lock.release()
        _catchup_running = True

    def _worker() -> None:
        global _catchup_running
        wconn = connect(config.database_file)
        try:
            run_catchup(wconn, config, cfg_path, trigger=trigger, allow_paid_if_ok=allow_paid_if_ok)
        except Exception:  # noqa: BLE001 - background thread must never crash server
            logger.exception("background catch-up failed")
        finally:
            wconn.close()
            with _catchup_guard:
                _catchup_running = False

    thread = threading.Thread(target=_worker, name="jobhunt-catchup", daemon=True)
    thread.start()
    return {"started": True, "reason": f"started {len(plan)} missed task(s) in background", "tasks": [item.as_dict() for item in plan]}


__all__ = [
    "CATCHUP_TASKS",
    "CatchupPlanItem",
    "find_due_catchup_tasks",
    "is_catchup_running",
    "run_catchup",
    "should_allow_paid_work",
    "start_catchup_in_background",
]
