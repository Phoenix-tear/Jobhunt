"""v22 unit tests: configurable timezone detection, fallback, and month-boundary budget forecast."""

from __future__ import annotations

import dataclasses
import sqlite3
from datetime import datetime, timezone

import pytest

from jobhunt.config import ScheduleSettings, UserSettings, load_config
from jobhunt.matching.budget import compute_budget_forecast
from jobhunt.schedule import definitions


def test_default_config_uses_local_timezone_and_falls_back_to_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = load_config(use_local=False)
    assert cfg.schedule.timezone == "auto"
    assert cfg.user.timezone in (None, "", "auto")

    monkeypatch.setattr(definitions, "detect_local_timezone", lambda: "America/New_York")
    assert cfg.effective_timezone == "America/New_York"

    # When local detection yields an unknown / unresolvable zone name, fallback cleanly to UTC
    monkeypatch.setattr(definitions, "zone", lambda name: (_ for _ in ()).throw(ValueError("bad zone")) if name == "Mars/Olympus" else timezone.utc)
    assert definitions.resolved_timezone("Mars/Olympus") == "UTC"


def test_detected_local_timezone_is_valid_iana() -> None:
    detected = definitions.detect_local_timezone()
    assert detected
    tz = definitions.zone(detected)
    assert datetime.now(tz).utcoffset() is not None


def test_budget_forecast_uses_configured_timezone_at_month_boundary() -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE llm_usage (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, day TEXT, model TEXT, "
        "purpose TEXT, calls INTEGER, items INTEGER, input_tokens INTEGER, output_tokens INTEGER, estimated_usd REAL, note TEXT)"
    )
    conn.execute(
        "INSERT INTO llm_usage (created_at, day, model, purpose, calls, items, input_tokens, output_tokens, estimated_usd) "
        "VALUES ('2026-12-01T01:00:00Z', '2026-12-01', 'gemini-2.5-flash', 'score', 1, 1, 100, 10, 1.25)"
    )
    conn.commit()
    base = load_config(use_local=False)
    # 2026-12-01T02:00Z = 2026-11-30 21:00 EST in America/New_York, 2026-12-01 in UTC and Asia/Kolkata
    instant = datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)
    ny_cfg = dataclasses.replace(base, user=UserSettings(timezone="America/New_York"), schedule=ScheduleSettings(timezone="America/New_York"))
    utc_cfg = dataclasses.replace(base, user=UserSettings(timezone="UTC"), schedule=ScheduleSettings(timezone="UTC"))
    ist_cfg = dataclasses.replace(base, user=UserSettings(timezone="Asia/Kolkata"), schedule=ScheduleSettings(timezone="Asia/Kolkata"))

    assert compute_budget_forecast(conn, ny_cfg, instant).month_to_date_usd == 0.0
    assert compute_budget_forecast(conn, utc_cfg, instant).month_to_date_usd == 1.25
    assert compute_budget_forecast(conn, ist_cfg, instant).month_to_date_usd == 1.25
    conn.close()
