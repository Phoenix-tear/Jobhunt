"""Brief v24 Part B regression tests: skipped sources, 404 board-gone, catch-up, morning-check exit code."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jobhunt import build_info, companies as company_repo
from jobhunt.api.routes_health import build_health
from jobhunt.config import Config, LifecycleSettings, ScheduleSettings, SourceSettings
from jobhunt.schedule import morning_check
from jobhunt.schedule.catchup import find_due_catchup_tasks
from jobhunt.schedule.runner import GMAIL_STATE_KEY, set_state


def _seed_base(conn: sqlite3.Connection, now: datetime) -> None:
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    old = (now - timedelta(hours=120)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT OR REPLACE INTO source_state (source, last_run_at, last_success_at, fetch_count_today) VALUES ('gmail', ?, ?, 0)",
        (old, old),
    )
    conn.execute(
        "INSERT OR REPLACE INTO ingestion_runs (source, started_at, finished_at, companies_checked, jobs_seen, jobs_new, jobs_closed, jobs_skipped_by_prefilter, errors_json) "
        "VALUES ('greenhouse', ?, ?, 10, 50, 2, 0, 0, ?)",
        (
            stamp,
            stamp,
            json.dumps([
                {"company": "greenhouse/dead1", "kind": "not_found", "message": "HTTP 404"},
                {"company": "greenhouse/dead2", "kind": "board_gone", "message": "gone"},
            ]),
        ),
    )
    conn.commit()


def test_skipped_gmail_and_needs_setup_adzuna_never_raise_stale(
    connection: sqlite3.Connection, config: Config, tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    now = datetime(2026, 12, 20, 16, 0, tzinfo=UTC)
    _seed_base(connection, now)

    # Simulate an existing Gmail token whose refresh was rejected (sets GMAIL_STATE_KEY)
    token_file = tmp_path / "token.json"
    token_file.write_text('{"scopes": ["https://www.googleapis.com/auth/gmail.readonly"]}', encoding="utf-8")
    creds_file = tmp_path / "credentials.json"
    creds_file.write_text("{}", encoding="utf-8")
    set_state(connection, GMAIL_STATE_KEY, {"expired": True, "reason": "Google rejected refresh token"})
    connection.commit()

    cfg = dataclasses.replace(
        config,
        email=dataclasses.replace(config.email, token_file=str(token_file), credentials_file=str(creds_file)),
        sources={"greenhouse": SourceSettings(enabled=True), "adzuna": SourceSettings(enabled=True)},
    )
    connection.execute(
        "INSERT OR REPLACE INTO source_state (source, last_run_at, last_success_at, fetch_count_today) VALUES ('greenhouse', ?, ?, 1)",
        (now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%Y-%m-%dT%H:%M:%SZ")),
    )
    connection.commit()
    health = build_health(connection, cfg, now)
    by_src = {s.source: s for s in health.sources}
    assert by_src["gmail"].stale is False
    assert by_src["adzuna"].stale is False
    assert by_src["adzuna"].needs_setup is True

    warning_codes = {w.code for w in health.warnings}
    assert "source_stale" not in warning_codes
    assert "source_never_run" not in warning_codes
    assert "source_errors" not in warning_codes


def test_three_consecutive_404_auto_deactivates_and_keeps_reversible_note(connection: sqlite3.Connection) -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    connection.execute(
        "INSERT INTO companies (name, ats_type, slug, status, created_at) VALUES ('Gone Co', 'greenhouse', 'goneco', 'active', ?)",
        (now.strftime("%Y-%m-%dT%H:%M:%SZ"),),
    )
    cid = connection.execute("SELECT id FROM companies WHERE slug = 'goneco'").fetchone()[0]
    connection.commit()
    settings = LifecycleSettings(failures_to_deactivate=10, distinct_failure_days_to_deactivate=10)
    assert company_repo.record_failure(connection, cid, now, "HTTP 404", settings) == "active"
    assert company_repo.record_failure(connection, cid, now + timedelta(minutes=1), "HTTP 404", settings) == "active"
    assert company_repo.record_failure(connection, cid, now + timedelta(minutes=2), "HTTP 404", settings) == "inactive"
    row = company_repo.get_company(connection, cid)
    assert "reversible" in (row["last_error"] or "").lower()
    assert "3 consecutive 404 runs" in (row["last_error"] or "").lower()
    # Subsequent 404 stays inactive and keeps the reversible note
    assert company_repo.record_failure(connection, cid, now + timedelta(minutes=3), "HTTP 404", settings) == "inactive"
    row2 = company_repo.get_company(connection, cid)
    assert "reversible" in (row2["last_error"] or "").lower()


def test_catchup_offers_match_and_triage_when_missed(connection: sqlite3.Connection, config: Config) -> None:
    now = datetime(2026, 12, 20, 16, 0, tzinfo=UTC)
    recent_ok = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    old_ok = (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    connection.executemany(
        "INSERT INTO scheduled_runs (task, trigger, started_at, finished_at, status, detail) VALUES (?, 'scheduled', ?, ?, 'ok', '')",
        [
            ("ingest", recent_ok, recent_ok),
            ("match", old_ok, old_ok),
            ("triage", old_ok, old_ok),
        ],
    )
    connection.commit()
    cfg = dataclasses.replace(config, schedule=ScheduleSettings(timezone="UTC", triage_time="07:30"))
    plan = find_due_catchup_tasks(connection, cfg, now, allow_paid_if_ok=False)
    tasks = [item.task for item in plan]
    assert "match" in tasks
    assert "triage" in tasks
    assert "ingest" not in tasks


def test_morning_check_exits_zero_when_attention_needed(
    connection: sqlite3.Connection, config: Config, tmp_path: Path, monkeypatch,
) -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    old_ok = (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    connection.execute(
        "INSERT INTO scheduled_runs (task, trigger, started_at, finished_at, status, detail) VALUES ('ingest', 'scheduled', ?, ?, 'ok', '')",
        (old_ok, old_ok),
    )
    connection.commit()
    cfg = dataclasses.replace(
        config,
        schedule=ScheduleSettings(timezone="UTC"),
    )
    monkeypatch.setattr(build_info, "check_live_server_build", lambda *a, **kw: None)
    code, report_text = morning_check.run_morning_check(connection, cfg, now=now, output_path=tmp_path / "mc.txt")
    assert code == 0
    assert "ATTENTION" in report_text.upper() or "MISSED" in report_text.upper()
