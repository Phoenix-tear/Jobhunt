"""Tests for Brief v23 Part C: unified missed-run counting, Gmail wording, grouped alerts, 404 deactivation, Adzuna needs_setup."""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jobhunt import companies as company_repo
from jobhunt.api.routes_health import build_health
from jobhunt.config import Config, LifecycleSettings, SourceSettings
from jobhunt.schedule.definitions import build_task_specs, count_missed_runs, resolved_timezone
from jobhunt.schedule.health import GMAIL_EXPIRED_MESSAGE, build_schedule_health, local_gmail_status
from jobhunt.schedule.morning_check import run_morning_check
from jobhunt.schedule.runner import GMAIL_STATE_KEY, set_state

UTC = timezone.utc


def _seed_ok(connection, task: str, when: datetime) -> None:  # noqa: ANN001
    stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    connection.execute(
        "INSERT INTO scheduled_runs (task, trigger, started_at, finished_at, status, duration_seconds) "
        "VALUES (?, 'scheduler', ?, ?, 'ok', 30)",
        (task, stamp, stamp),
    )
    connection.commit()


def test_missed_runs_identical_across_health_and_morning_check_and_skips_gmail(
    config: Config, connection, tmp_path: Path, monkeypatch  # noqa: ANN001
) -> None:
    creds = tmp_path / "credentials.json"
    token = tmp_path / "token.json"
    creds.write_text("{}", encoding="utf-8")
    token.write_text(json.dumps({"scopes": ["https://www.googleapis.com/auth/gmail.readonly"]}), encoding="utf-8")
    cfg = dataclasses.replace(
        config,
        project_root=tmp_path,
        email=dataclasses.replace(config.email, credentials_file=str(creds), token_file=str(token)),
        schedule=dataclasses.replace(config.schedule, triage_time="07:30"),
    )
    now = datetime(2026, 12, 20, 8, 9, tzinfo=UTC)
    _seed_ok(connection, "ingest", datetime(2026, 12, 15, 14, 32, tzinfo=UTC))
    _seed_ok(connection, "match", datetime(2026, 12, 13, 1, 15, tzinfo=UTC))
    _seed_ok(connection, "triage", datetime(2026, 12, 13, 2, 0, tzinfo=UTC))
    _seed_ok(connection, "ingest-email", datetime(2026, 10, 21, 18, 50, tzinfo=UTC))
    set_state(connection, GMAIL_STATE_KEY, {"expired": True, "reason": "Google rejected the refresh token"})

    # Ensure morning_check sees all tasks as installed
    class FakeBackend:
        def installed_tasks(self):  # noqa: ANN201
            return [{"TaskName": f"jobhunt-{k}"} for k in build_task_specs(cfg.schedule)]

    import jobhunt.schedule.backends as backends_mod
    monkeypatch.setattr(backends_mod, "get_scheduler_backend", lambda *a, **k: FakeBackend())

    sched = build_schedule_health(connection, cfg, now)
    by_task = {t["task"]: t for t in sched["tasks"]}
    assert by_task["ingest-email"]["missed_runs"] == 0
    assert by_task["ingest-email"]["missed_warning"] is False
    assert by_task["ingest-email"]["skipped_reason"] == GMAIL_EXPIRED_MESSAGE
    assert by_task["ingest"]["missed_runs"] == count_missed_runs(
        build_task_specs(cfg.schedule)["ingest"], "2026-12-15T14:32:00Z", now, resolved_timezone(cfg)
    )
    assert by_task["ingest"]["missed_runs"] <= 14

    _, mc_text = run_morning_check(connection, cfg, now=now, output_path=tmp_path / "mc.txt")
    assert GMAIL_EXPIRED_MESSAGE in mc_text
    assert "Gmail not configured" not in mc_text
    assert f"MISSED ({by_task['ingest']['missed_runs']} due runs)" in mc_text
    assert f"MISSED ({by_task['match']['missed_runs']} due runs)" in mc_text
    assert "356" not in mc_text


def test_gmail_status_distinguishes_not_configured_from_auth_expired(
    config: Config, connection, tmp_path: Path  # noqa: ANN001
) -> None:
    cfg_none = dataclasses.replace(
        config,
        project_root=tmp_path,
        email=dataclasses.replace(config.email, credentials_file=str(tmp_path / "missing.json"), token_file=str(tmp_path / "missing_tok.json")),
    )
    state, msg, _ = local_gmail_status(connection, cfg_none)
    assert state == "not_configured" and "not configured" in msg.lower()

    creds = tmp_path / "credentials.json"
    creds.write_text("{}", encoding="utf-8")
    cfg_exp = dataclasses.replace(
        config,
        project_root=tmp_path,
        email=dataclasses.replace(config.email, credentials_file=str(creds), token_file=str(tmp_path / "missing_tok.json")),
    )
    state2, msg2, _ = local_gmail_status(connection, cfg_exp)
    assert state2 == "auth_expired" and "Testing mode" in msg2 and "jobhunt gmail-auth" in msg2


def test_health_groups_alerts_under_six_and_marks_adzuna_needs_setup(
    config: Config, connection, tmp_path: Path, monkeypatch  # noqa: ANN001
) -> None:
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    creds = tmp_path / "credentials.json"
    creds.write_text("{}", encoding="utf-8")
    sources = {f"src_{i}": SourceSettings(enabled=True) for i in range(20)}
    sources["greenhouse"] = SourceSettings(enabled=True)
    sources["adzuna"] = SourceSettings(enabled=True)
    cfg = dataclasses.replace(
        config,
        project_root=tmp_path,
        user_agent_contact="https://example.com",
        sources=sources,
        email=dataclasses.replace(config.email, credentials_file=str(creds), token_file=str(tmp_path / "tok.json")),
        schedule=dataclasses.replace(config.schedule, triage_time="07:30"),
    )
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    old = (now - timedelta(hours=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for i in range(20):
        connection.execute(
            "INSERT INTO source_state (source, last_run_at, last_success_at, fetch_count_today) VALUES (?, ?, ?, 0)",
            (f"src_{i}", old, old),
        )
    connection.execute(
        "INSERT INTO source_state (source, last_run_at, last_success_at, fetch_count_today) VALUES ('greenhouse', ?, ?, 0)",
        (old, old),
    )
    connection.execute(
        "INSERT INTO source_state (source, last_run_at, last_success_at, fetch_count_today) VALUES ('gmail', ?, ?, 0)",
        ((now - timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ"), (now - timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ")),
    )
    connection.execute(
        "INSERT INTO ingestion_runs (source, started_at, finished_at, companies_checked, jobs_seen, jobs_new, jobs_closed, jobs_skipped_by_prefilter, errors_json) "
        "VALUES ('greenhouse', ?, ?, 10, 100, 0, 0, 0, ?)",
        (old, old, json.dumps([{"company": "greenhouse/bad", "kind": "not_found", "message": "HTTP 404"}] * 7)),
    )
    _seed_ok(connection, "ingest", now - timedelta(days=5))
    _seed_ok(connection, "match", now - timedelta(days=7))
    _seed_ok(connection, "triage", now - timedelta(days=7))
    _seed_ok(connection, "ingest-email", now - timedelta(days=60))
    set_state(connection, GMAIL_STATE_KEY, {"expired": True, "reason": "Google rejected the refresh token"})
    connection.commit()

    health = build_health(connection, cfg, now)
    assert len(health.warnings) <= 6, [(w.code, w.message) for w in health.warnings]
    codes = [w.code for w in health.warnings]
    assert codes.count("source_stale") == 1
    assert codes.count("scheduled_task_missed") == 1
    assert codes.count("gmail_auth_expired") == 1
    assert "source_never_run" not in codes
    assert "gmail" not in next(w.message for w in health.warnings if w.code == "source_stale")

    adzuna = next(s for s in health.sources if s.source == "adzuna")
    assert adzuna.needs_setup is True and "ADZUNA_APP_ID" in (adzuna.setup_reason or "")


def test_five_consecutive_404_failures_auto_deactivate_with_reversible_note(connection) -> None:  # noqa: ANN001
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    connection.execute(
        "INSERT INTO companies (name, ats_type, slug, status, created_at) VALUES ('Bad Co', 'greenhouse', 'badco', 'active', ?)",
        (now.strftime("%Y-%m-%dT%H:%M:%SZ"),),
    )
    cid = connection.execute("SELECT id FROM companies WHERE slug = 'badco'").fetchone()[0]
    connection.commit()
    settings = LifecycleSettings(failures_to_deactivate=10, distinct_failure_days_to_deactivate=10)
    status = "active"
    for i in range(5):
        status = company_repo.record_failure(connection, cid, now + timedelta(minutes=i), "HTTP 404", settings)
    assert status == "inactive"
    row = company_repo.get_company(connection, cid)
    assert "reversible" in (row["last_error"] or "").lower()
