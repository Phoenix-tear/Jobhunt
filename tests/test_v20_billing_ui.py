"""Tests for Phase 3: 402 vs 403 messaging, Google error display, and /gemini-billing/recheck."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.config import load_config
from jobhunt.db import apply_migrations, connect
from jobhunt.doctor import SystemDoctor
from jobhunt.matching.gemini import GeminiAuthError, GeminiBillingError, explain_gemini_error
from jobhunt.matching.gemini_status import get_gemini_billing_status, record_gemini_outcome
from jobhunt.schedule.morning_check import run_morning_check


def _seed(tmp_path: Path):
    cfg = load_config()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "jobhunt.sqlite3"
    conn = connect(db_path)
    apply_migrations(conn, Path("migrations"))
    cfg = dataclasses.replace(
        cfg,
        project_root=tmp_path,
        data_dir=data_dir,
        database_path=str(db_path),
        migrations_dir=str(Path("migrations").resolve()),
    )
    return conn, cfg


def test_402_vs_403_guidance_and_exact_google_message_across_cli_and_doctor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    conn, cfg = _seed(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFixtureKey1234567890")
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    try:
        err_402 = GeminiBillingError("models/gemini-3.8-flash: HTTP 402 RESOURCE_EXHAUSTED: prepayment credits depleted", status=402)
        _, msg_402 = explain_gemini_error(err_402)
        assert "add credits" in msg_402.lower()

        record_gemini_outcome(conn, ok=False, error=err_402, now=now)
        conn.commit()
        st_402 = get_gemini_billing_status(conn, cfg, now)
        assert st_402.billing_kind == "credits_depleted"
        assert "add credits" in st_402.message.lower()
        assert st_402.detail and "prepayment credits depleted" in st_402.detail

        err_403 = GeminiAuthError(
            "models/gemini-3.5-flash-lite: HTTP 403 PERMISSION_DENIED: Your billing account has an outstanding balance. "
            "Make a payment at https://aistudio.google.com/billing",
            status=403,
        )
        _, msg_403 = explain_gemini_error(err_403)
        assert "pay the outstanding balance at the billing page" in msg_403.lower()
        assert "adding credits may not fix it" in msg_403.lower()

        record_gemini_outcome(conn, ok=False, error=err_403, now=now)
        conn.commit()
        st_403 = get_gemini_billing_status(conn, cfg, now)
        assert st_403.billing_kind == "outstanding_balance"
        assert "403" in st_403.label
        assert "pay the outstanding balance at the billing page" in st_403.message.lower()
        assert "adding credits may not fix it" in st_403.message.lower()
        assert st_403.detail and "outstanding balance" in st_403.detail

        # morning-check shows both guidance and exact Google message
        with patch("jobhunt.schedule.morning_check.ollama_answers", return_value=True), \
             patch("jobhunt.schedule.morning_check.get_gpu_info", return_value="N/A"):
            code, text = run_morning_check(conn, cfg, now=now, output_path=tmp_path / "data" / "morning_check.txt")
        assert code == 0
        assert "pay the outstanding balance at the billing page" in text.lower()
        assert "Your billing account has an outstanding balance" in text

        # doctor shows both guidance and exact Google message
        doc = SystemDoctor(cfg).check_gemini_key()
        assert doc.status == "warn"
        assert "Your billing account has an outstanding balance" in doc.message
        assert doc.hint and "pay the outstanding balance at the billing page" in doc.hint.lower()
    finally:
        conn.close()


def test_recheck_billing_endpoint_clears_or_updates_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    conn, cfg = _seed(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFixtureKey1234567890")
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    record_gemini_outcome(
        conn,
        ok=False,
        error=GeminiAuthError("models/gemini-3.5-flash-lite: HTTP 403 PERMISSION_DENIED: Your billing account has an outstanding balance.", status=403),
        now=now,
    )
    conn.commit()
    conn.close()

    app = create_app(cfg)
    app.state.test_gemini_transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": '{"status": "ok"}'}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4},
        })
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        token = client.get("/api/bootstrap").json()["token"]
        headers = {"Origin": "http://127.0.0.1", "X-Jobhunt-Token": token}
        sec = client.get("/api/settings/secrets-status").json()
        assert sec["gemini_billing"]["status"] == "billing"
        assert sec["gemini_billing"]["billing_kind"] == "outstanding_balance"

        resp = client.post("/api/settings/gemini-billing/recheck", headers=headers, json={})
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["billing"]["status"] == "ok"

        health = client.get("/api/health").json()
        assert health["gemini_billing"]["status"] == "ok"
