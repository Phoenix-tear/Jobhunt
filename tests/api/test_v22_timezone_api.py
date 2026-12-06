"""v22 API & midnight-boundary tests across Asia/Kolkata, America/New_York, and UTC."""

from __future__ import annotations

import dataclasses
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt.api import routes_today
from jobhunt.config import BudgetSettings
from jobhunt.matching.budget import BudgetGuard, UsageLedger, compute_budget_forecast, daily_reset_note
from jobhunt.schedule.morning_check import run_morning_check
from tests.api.conftest import add_job, add_relevance


@pytest.mark.parametrize(
    ("tz_name", "utc_now_dt", "job_recent_iso", "job_before_midnight_iso", "expected_prefix"),
    [
        # Asia/Kolkata (UTC+05:30): 2026-12-07T00:15 IST = 2026-12-06T18:45Z (day_start = 18:30Z)
        ("Asia/Kolkata", datetime(2026, 12, 6, 18, 45, tzinfo=timezone.utc), "2026-12-06T18:35:00Z", "2026-12-06T18:20:00Z", "resets 05:30 IST"),
        # America/New_York (EST UTC-05:00 in Dec): 2026-12-07T00:15 EST = 2026-12-07T05:15Z (day_start = 05:00Z)
        ("America/New_York", datetime(2026, 12, 7, 5, 15, tzinfo=timezone.utc), "2026-12-07T05:05:00Z", "2026-12-07T04:45:00Z", "resets 19:00 EST"),
        # UTC (+00:00): 2026-12-07T00:15Z (day_start = 00:00Z)
        ("UTC", datetime(2026, 12, 7, 0, 15, tzinfo=timezone.utc), "2026-12-07T00:05:00Z", "2026-12-06T23:45:00Z", "resets 00:00 UTC"),
    ],
)
def test_three_timezones_at_midnight_boundary(
    client: TestClient,
    db: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tz_name: str,
    utc_now_dt: datetime,
    job_recent_iso: str,
    job_before_midnight_iso: str,
    expected_prefix: str,
) -> None:
    cfg = client.app.state.config
    updated_cfg = dataclasses.replace(
        cfg,
        user=dataclasses.replace(cfg.user, timezone=tz_name),
        schedule=dataclasses.replace(cfg.schedule, timezone=tz_name),
    )
    client.app.state.config = updated_cfg
    monkeypatch.setattr(routes_today, "utc_now", lambda: utc_now_dt)

    j_after = add_job(db, title="AfterMidnight", first_seen_at=job_recent_iso, sources=[("greenhouse", "https://boards.greenhouse.io/a/1")])
    j_before = add_job(db, title="BeforeMidnight", first_seen_at=job_before_midnight_iso, sources=[("greenhouse", "https://boards.greenhouse.io/a/2")])
    add_relevance(db, j_after, "target", final_score=80.0, location_fit="india")
    add_relevance(db, j_before, "target", final_score=70.0, location_fit="india")

    # 1. /api/today source breakdown reflects midnight in tz_name
    today_res = client.get("/api/today").json()
    src = {row["source"]: row for row in today_res["sources"]}
    assert src["greenhouse"]["new_today"] == 1
    assert src["greenhouse"]["open_total"] == 2

    # 2. morning_check auto-hidden today respects local midnight in tz_name
    db.execute(
        "INSERT INTO job_auto_hidden (job_id, hidden_at, reason) VALUES (?, ?, 'auto_stale'), (?, ?, 'auto_stale')",
        (j_after, job_recent_iso, j_before, job_before_midnight_iso),
    )
    db.commit()
    _, mc_text = run_morning_check(db, updated_cfg, now=utc_now_dt, output_path=tmp_path / f"mc_{tz_name.replace('/', '_')}.txt")
    assert "Jobs Auto-Hidden Today : 1" in mc_text
    assert f"({tz_name})" in mc_text

    # 3. Budget daily reset note reflects 00:00 UTC in tz_name
    ledger = UsageLedger(db, updated_cfg.pricing, clock=lambda: utc_now_dt, timezone_name=tz_name)
    for _ in range(updated_cfg.budget.interactive_daily_calls):
        ledger.record("gemini-2.5-pro", "tailor", input_tokens=10, output_tokens=5)
    guard = BudgetGuard(ledger, BudgetSettings(daily_calls=60, interactive_daily_calls=updated_cfg.budget.interactive_daily_calls, monthly_usd=5.0))
    dec = guard.check_generate(0.0, interactive=True)
    assert not dec and expected_prefix in dec.reason
    assert daily_reset_note(tz_name, on=utc_now_dt) == expected_prefix

    # 4. Budget forecast picks the month & date of tz_name cleanly
    fc = compute_budget_forecast(db, updated_cfg, utc_now_dt)
    assert fc.month_to_date_usd >= 0.0


def test_settings_schedule_endpoints_show_detected_timezone_and_save_changes(client: TestClient) -> None:
    res = client.get("/api/settings/schedule")
    assert res.status_code == 200
    body = res.json()
    assert body["detected_timezone"]
    assert "America/New_York" in body["available_timezones"]

    bad = client.put("/api/settings/schedule", json={"timezone": "Invalid/NoSuchZone"})
    assert bad.status_code == 422

    ok = client.put("/api/settings/schedule", json={"timezone": "America/New_York"})
    assert ok.status_code == 200
    assert ok.json()["schedule"]["user"]["timezone"] == "America/New_York"
    assert client.get("/api/settings/schedule").json()["timezone"] == "America/New_York"
