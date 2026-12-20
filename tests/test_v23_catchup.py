"""Tests for Brief v23 Part B: catch-up runner with fake clocks and budget/billing guards."""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jobhunt.config import Config
from jobhunt.schedule.catchup import find_due_catchup_tasks, run_catchup
from jobhunt.schedule.runner import RunLock, set_state

UTC = timezone.utc


def _seed_ok(connection, task: str, when: datetime) -> None:  # noqa: ANN001
    stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    connection.execute(
        "INSERT INTO scheduled_runs (task, trigger, started_at, finished_at, status, duration_seconds) "
        "VALUES (?, 'scheduler', ?, ?, 'ok', 60)",
        (task, stamp, stamp),
    )
    connection.commit()


def test_find_due_catchup_tasks_uses_fake_clock_and_skips_paid_when_billing_bad(
    config: Config, connection, tmp_path: Path  # noqa: ANN001
) -> None:
    cfg = dataclasses.replace(config, project_root=tmp_path, schedule=dataclasses.replace(config.schedule, triage_time="07:30"))
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    _seed_ok(connection, "ingest", now - timedelta(days=3))
    _seed_ok(connection, "match", now - timedelta(days=3))
    _seed_ok(connection, "triage", now - timedelta(days=3))
    set_state(connection, "gemini_api_status", {
        "status": "billing", "http_status": 402, "since": "2026-12-20T00:00:00Z",
        "last_seen_at": "2026-12-20T00:00:00Z", "message": "Credits exhausted",
    })

    plan = find_due_catchup_tasks(connection, cfg, now)
    assert [p.task for p in plan] == ["ingest", "match", "triage"]
    match_item = next(p for p in plan if p.task == "match")
    assert match_item.paid_allowed is False
    assert match_item.steps == (("match", "--skip-paid"),)
    assert "billing" in match_item.reason.lower()


def test_find_due_catchup_tasks_skips_paid_when_daily_cap_reached(
    config: Config, connection, tmp_path: Path  # noqa: ANN001
) -> None:
    cfg = dataclasses.replace(
        config,
        project_root=tmp_path,
        budget=dataclasses.replace(config.budget, daily_calls=5),
    )
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    _seed_ok(connection, "match", now - timedelta(days=3))
    connection.execute(
        "INSERT INTO llm_usage (day, model, purpose, calls, items, input_tokens, output_tokens, estimated_usd, created_at) "
        "VALUES (?, 'gemini-2.5-flash', 'score', 5, 5, 1000, 100, 0.01, ?)",
        (now.date().isoformat(), now.strftime("%Y-%m-%dT%H:%M:%SZ")),
    )
    connection.commit()

    plan = find_due_catchup_tasks(connection, cfg, now)
    assert len(plan) == 1 and plan[0].task == "match"
    assert plan[0].paid_allowed is False
    assert plan[0].steps == (("match", "--skip-paid"),)
    assert "cap" in plan[0].reason.lower()


def test_find_due_catchup_tasks_allows_full_match_when_budget_and_billing_ok(
    config: Config, connection, tmp_path: Path  # noqa: ANN001
) -> None:
    cfg = dataclasses.replace(config, project_root=tmp_path)
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    _seed_ok(connection, "ingest", now - timedelta(days=2))
    _seed_ok(connection, "match", now - timedelta(days=2))
    set_state(connection, "gemini_api_status", {
        "status": "ok", "http_status": 200, "since": None, "last_ok_at": "2026-12-20T08:00:00Z", "message": "",
    })

    plan = find_due_catchup_tasks(connection, cfg, now)
    match_item = next(p for p in plan if p.task == "match")
    assert match_item.paid_allowed is True
    assert match_item.steps == (("match",),)


def test_find_due_catchup_tasks_returns_empty_when_nothing_missed(
    config: Config, connection, tmp_path: Path  # noqa: ANN001
) -> None:
    cfg = dataclasses.replace(config, project_root=tmp_path)
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    _seed_ok(connection, "ingest", now - timedelta(hours=1))
    _seed_ok(connection, "match", now - timedelta(hours=1))

    assert find_due_catchup_tasks(connection, cfg, now) == []


def test_run_catchup_executes_non_paid_steps_and_respects_lock(
    config: Config, connection, tmp_path: Path  # noqa: ANN001
) -> None:
    cfg = dataclasses.replace(config, project_root=tmp_path)
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    _seed_ok(connection, "ingest", now - timedelta(days=3))

    lock = RunLock(cfg.resolve_path(cfg.schedule.lock_file), "ingest", 3600, alive=lambda pid: True)
    assert lock.try_acquire()
    try:
        blocked = run_catchup(
            connection, cfg, tmp_path / "config.yaml", now=now,
            run_command=lambda cmd, t: (0, "ok"), alive=lambda pid: True,
        )
        assert blocked["started"] is False and "lock" in blocked["reason"]
    finally:
        lock.release()

    ran: list[list[str]] = []
    res = run_catchup(
        connection, cfg, tmp_path / "config.yaml", now=now,
        python="py",
        run_command=lambda cmd, t: (ran.append(cmd) or 0, "done"),
        alive=lambda pid: False,
    )
    assert res["started"] is True
    assert [c[-1] for c in ran] == ["ingest", "relevance-run"]
    row = connection.execute("SELECT task, trigger, status FROM scheduled_runs ORDER BY id DESC LIMIT 1").fetchone()
    assert row["task"] == "ingest" and row["trigger"] == "catchup" and row["status"] == "ok"
