"""Tests for Gemini billing status reporting across Health, morning-check, and doctor (v19 Part A.5)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from jobhunt.api.routes_health import build_health
from jobhunt.config import load_config
from jobhunt.db import apply_migrations, connect
from jobhunt.doctor import SystemDoctor
from jobhunt.matching.gemini import GeminiAuthError, GeminiBadRequest, explain_gemini_error
from jobhunt.matching.gemini_status import get_gemini_billing_status, record_gemini_outcome
from jobhunt.schedule.morning_check import run_morning_check


def _seed_db(tmp_path: Path) -> tuple[sqlite3.Connection, object]:
    cfg = load_config()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "jobhunt.sqlite3"
    conn = connect(db_path)
    apply_migrations(conn, Path("migrations"))
    import dataclasses
    cfg = dataclasses.replace(
        cfg,
        project_root=tmp_path,
        data_dir=data_dir,
        database_path=str(db_path),
        user=dataclasses.replace(cfg.user, timezone="Asia/Kolkata"),
        schedule=dataclasses.replace(cfg.schedule, timezone="Asia/Kolkata"),
    )
    return conn, cfg


def test_explain_403_outstanding_balance_is_billing() -> None:
    err = GeminiAuthError(
        "models/gemini-3.5-flash-lite: HTTP 403 PERMISSION_DENIED: "
        "Your billing account has an outstanding balance. Make a payment at https://aistudio.google.com/billing",
        status=403,
    )
    code, msg = explain_gemini_error(err)
    assert code == "billing"
    assert "Google AI Studio" in msg and "billing" in msg


def test_billing_status_ok_by_default(tmp_path: Path) -> None:
    conn, cfg = _seed_db(tmp_path)
    now = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    try:
        status = get_gemini_billing_status(conn, cfg, now)
        assert status.status == "ok"
        assert status.label == "OK"
        assert status.recent_error_24h is False

        health = build_health(conn, cfg, now)
        assert health.gemini_billing is not None
        assert health.gemini_billing.label == "OK"
        assert not any(w.code in ("gemini_billing_error", "gemini_quota_error") for w in health.warnings)
    finally:
        conn.close()


def test_billing_error_from_tailored_resumes_and_recovered_by_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    conn, cfg = _seed_db(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFixtureKey1234567890")
    try:
        conn.execute(
            "INSERT INTO jobs (id, fingerprint, canonical_apply_url, title, company_name, status, first_seen_at, last_seen_at) "
            "VALUES (1, 'fp-1', 'https://example.com/1', 'SWE', 'Acme', 'open', '2026-11-01T00:00:00Z', '2026-11-06T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO tailored_resumes (id, job_id, base_profile, mode, cache_key, status, model, message, created_at) "
            "VALUES (204, 1, 'ai', 'classic', 'k-204', 'fallback', 'gemini-3.8-flash', "
            "'gemini-3.8-flash failed (models/gemini-3.8-flash: HTTP 402 RESOURCE_EXHAUSTED: Your prepayment credits ar)', "
            "'2026-11-06T23:14:13Z')"
        )
        conn.commit()

        now = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
        status = get_gemini_billing_status(conn, cfg, now)
        assert status.status == "billing"
        assert status.label == "billing error (402) since 2026-11-07"
        assert "Google AI Studio or Cloud billing" in status.message
        assert status.recent_error_24h is False

        # Health + morning-check + doctor all show the same billing message
        health = build_health(conn, cfg, now)
        assert health.gemini_billing is not None
        assert health.gemini_billing.label == "billing error (402) since 2026-11-07"
        assert any(w.code == "gemini_billing_error" for w in health.warnings)

        out_txt = tmp_path / "data" / "morning_check.txt"
        with patch("jobhunt.schedule.morning_check.ollama_answers", return_value=True), \
             patch("jobhunt.schedule.morning_check.get_gpu_info", return_value="N/A"):
            code, text = run_morning_check(conn, cfg, now=now, output_path=out_txt)
        assert code == 0
        assert "Gemini Billing      : billing error (402) since 2026-11-07" in text
        assert "Google AI Studio or Cloud billing" in text
        assert "billing error (402) since 2026-11-07" in out_txt.read_text(encoding="utf-8")

        doc_check = SystemDoctor(cfg).check_gemini_key()
        assert doc_check.status == "warn"
        assert "billing error (402) since 2026-11-07" in doc_check.message
        assert doc_check.hint and "Google AI Studio or Cloud billing" in doc_check.hint

        # Once a later real Gemini call succeeds, status clears back to OK
        record_gemini_outcome(conn, ok=True, now=now)
        conn.commit()
        cleared = get_gemini_billing_status(conn, cfg, now + timedelta(minutes=1))
        assert cleared.status == "ok" and cleared.label == "OK"
    finally:
        conn.close()


def test_recent_402_or_429_sets_24h_banner_flag(tmp_path: Path) -> None:
    conn, cfg = _seed_db(tmp_path)
    now = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    try:
        record_gemini_outcome(
            conn,
            ok=False,
            error=GeminiBadRequest("models/x: HTTP 402 RESOURCE_EXHAUSTED: prepayment depleted", status=402),
            now=now - timedelta(hours=2),
        )
        conn.commit()
        health = build_health(conn, cfg, now)
        assert health.gemini_billing is not None
        assert health.gemini_billing.recent_error_24h is True
        assert health.gemini_billing.recent_code == 402

        # Also test 429 in last 24h
        record_gemini_outcome(conn, ok=True, now=now - timedelta(hours=1))
        record_gemini_outcome(conn, ok=False, status_code=429, message="HTTP 429 rate limited", now=now - timedelta(minutes=15))
        conn.commit()
        health_429 = build_health(conn, cfg, now)
        assert health_429.gemini_billing is not None
        assert health_429.gemini_billing.status == "quota"
        assert health_429.gemini_billing.recent_error_24h is True
        assert health_429.gemini_billing.recent_code == 429
        assert any(w.code == "gemini_quota_error" for w in health_429.warnings)
    finally:
        conn.close()
