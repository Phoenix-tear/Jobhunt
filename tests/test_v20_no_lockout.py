"""Tests for Phase 2: Gemini billing status is advisory only (no self-lockout, 30m probe cooldown)."""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from jobhunt.config import load_config
from jobhunt.db import apply_migrations, connect
from jobhunt.matching.budget import BudgetGuard, UsageLedger
from jobhunt.matching.gemini import GeminiAuthError, GeminiBillingError, GenerateResult
from jobhunt.matching.gemini_status import (
    billing_probe_gate,
    get_gemini_billing_status,
    record_gemini_outcome,
)
from jobhunt.matching.scoring import compute_final_scores, run_score, submit_score_batch
from jobhunt.matching.triage import TriageJudge
from jobhunt.settings.demo import setup_demo_workspace
from jobhunt.tailoring.engine import Tailor
from jobhunt.tailoring.latex import CompileResult
from jobhunt.writing.service import WritingService


class _FakeOnePageCompiler:
    engine = "fake"

    def compile(self, tex_path: Path, out_dir: Path) -> CompileResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf = out_dir / "resume.pdf"
        pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
        return CompileResult(True, pdf, 1, "fake")


class _FailingGeminiClient:
    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls: int = 0

    def generate_json(self, model: str, **kwargs):  # noqa: ANN003, ANN201
        self.calls += 1
        raise self.error

    def submit_batch(self, model: str, items, display_name: str) -> str:  # noqa: ANN001
        self.calls += 1
        raise self.error


class _SucceedingGeminiClient:
    def __init__(self) -> None:
        self.calls: int = 0

    def generate_json(self, model: str, *, system_instruction: str, user_text: str, response_schema: dict, **kwargs):  # noqa: ANN003
        self.calls += 1
        props = response_schema.get("properties") or {}
        if "fit_score" in props:
            payload = {
                "fit_score": 84,
                "skills_score": 85,
                "seniority_score": 90,
                "domain_score": 80,
                "location_score": 95,
                "matched_skills": ["Python", "Go"],
                "missing_skills": [],
                "red_flags": [],
                "is_excluded_role": False,
                "recommended_profile": "ai",
                "reason": "Good fit for backend and systems engineering.",
            }
        elif "verdicts" in props:
            payload = {
                "verdicts": [
                    {
                        "job": 1,
                        "level": "entry",
                        "level_quote": "",
                        "new_grad": "yes",
                        "new_grad_quote": "",
                        "required_years_min": 0,
                        "required_years_quote": "",
                        "india_eligible": "yes",
                        "india_eligible_quote": "",
                        "location_scope": "worldwide",
                        "eligibility_blockers": [],
                        "blocker_quotes": [],
                        "reason": "Entry-level friendly.",
                    }
                ]
            }
        elif "boosts" in props:
            payload = {"boosts": [], "avoid": []}
        elif "recipe" in props:
            payload = {"recipe": "systems", "summary_variant": "base", "keywords": [], "priority_bullets": []}
        elif "cited_fact_ids" in props:
            payload = {"text": "Waterloo Systems student building Go and Rust infrastructure services at Acme Corp.", "cited_fact_ids": [], "refusal": ""}
        else:
            payload = {"status": "ok"}
        return GenerateResult(json.dumps(payload), input_tokens=40, output_tokens=20)

    def submit_batch(self, model: str, items, display_name: str) -> str:  # noqa: ANN001
        self.calls += 1
        return "batches/test-ok-1"


def _setup_workspace(tmp_path: Path):
    src_fixtures = Path("tests/fixtures/persona_demo")
    dst_fixtures = tmp_path / "tests" / "fixtures" / "persona_demo"
    dst_fixtures.mkdir(parents=True, exist_ok=True)
    for item in src_fixtures.iterdir():
        if item.is_file():
            (dst_fixtures / item.name).write_bytes(item.read_bytes())

    cfg = load_config()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    base_cfg = dataclasses.replace(
        cfg,
        project_root=tmp_path,
        data_dir=data_dir,
        database_path=str(data_dir / "jobhunt.sqlite3"),
        migrations_dir=str(Path("migrations").resolve()),
    )
    demo_cfg = setup_demo_workspace(base_cfg)
    conn = connect(demo_cfg.database_file)
    # Seed profiles table, similarity scores & target gate so run_score / triage / tailoring can run cleanly
    conn.execute(
        "INSERT OR REPLACE INTO profiles (name, source_file, source_hash, text_hash, stripped_text, built_at) "
        "VALUES ('ai', 'resume_systems.tex', 'sh1', 'th1', 'Alex Chen Go Rust distributed systems', '2026-11-01T00:00:00Z')"
    )
    job_rows = conn.execute("SELECT id, description_text FROM jobs ORDER BY id LIMIT 3").fetchall()
    for r in job_rows:
        jid = int(r["id"])
        conn.execute(
            "INSERT OR REPLACE INTO job_relevance "
            "(job_id, computed_at, rules_hash, input_hash, gate_status, gate_rule, gate_reason, "
            " similarity_ai, similarity_fullstack, similarity_percentile, local_rank_score, location_fit) "
            "VALUES (?, '2026-11-01T00:00:00Z', 'r1', ?, 'target', 'target_title', 'ok', 0.85, 0.80, 0.90, 82.0, 'india')",
            (jid, f"ih-{jid}"),
        )
    conn.commit()
    return conn, demo_cfg, int(job_rows[0]["id"])


def _seed_billing_error(conn, now: datetime) -> None:
    record_gemini_outcome(
        conn,
        ok=False,
        error=GeminiAuthError("models/gemini-3.5-flash-lite: HTTP 403 PERMISSION_DENIED: Your billing account has an outstanding balance.", status=403),
        now=now,
        probe_attempted=False,
    )
    conn.commit()


def test_every_caller_clears_billing_status_on_success(tmp_path: Path) -> None:
    conn, cfg, job_id = _setup_workspace(tmp_path)
    t0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    try:
        # 1. Production scorer (run_score)
        _seed_billing_error(conn, t0)
        assert get_gemini_billing_status(conn, cfg, t0).status == "billing"
        client = _SucceedingGeminiClient()
        ledger = UsageLedger(conn, cfg.pricing, clock=lambda: t0)
        guard = BudgetGuard(ledger, cfg.budget)
        score_cfg = dataclasses.replace(cfg, llm=dataclasses.replace(cfg.llm, classify_enabled=False, workplace_enabled=False, remote_enabled=False))
        stats = run_score(conn, score_cfg, client, ledger, guard, k=1, clock=lambda: t0, workers=1)
        assert stats.scored >= 1 and client.calls >= 1
        assert get_gemini_billing_status(conn, cfg, t0).status == "ok"

        # 2. Batch scorer (submit_score_batch)
        _seed_billing_error(conn, t0)
        batch_client = _SucceedingGeminiClient()
        bstats = submit_score_batch(conn, cfg, batch_client, ledger, guard, k=1, clock=lambda: t0)
        assert bstats.submitted >= 1 and batch_client.calls == 1
        assert get_gemini_billing_status(conn, cfg, t0).status == "ok"

        # 3. TriageJudge.judge
        _seed_billing_error(conn, t0)
        triage_client = _SucceedingGeminiClient()
        triage_run = TriageJudge(conn, cfg, triage_client, ledger, guard, clock=lambda: t0).judge([job_id], max_calls=1, max_usd=0.5)
        assert triage_run.calls == 1 and triage_run.judged == 1
        assert get_gemini_billing_status(conn, cfg, t0).status == "ok"

        # 4. Tailoring classic plan (_advise) & dynamic plan (_plan_call)
        _seed_billing_error(conn, t0)
        t_client = _SucceedingGeminiClient()
        adv_cfg = dataclasses.replace(cfg, tailoring=dataclasses.replace(cfg.tailoring, llm_enabled=True))
        tailor = Tailor(conn, adv_cfg, _FakeOnePageCompiler(), t_client, ledger=ledger, guard=guard, clock=lambda: t0)
        res_classic = tailor.tailor(job_id, base="systems", use_llm=True, force=True, mode="classic")
        assert res_classic.model and t_client.calls >= 1
        assert get_gemini_billing_status(conn, cfg, t0).status == "ok"

        from jobhunt.tailoring.dynamic.engine import DynamicOptions

        _seed_billing_error(conn, t0)
        t_client2 = _SucceedingGeminiClient()
        dyn_cfg = dataclasses.replace(cfg, tailoring=dataclasses.replace(cfg.tailoring, llm_enabled=True, dynamic=dataclasses.replace(cfg.tailoring.dynamic, use_model_plan=True)))
        tailor2 = Tailor(conn, dyn_cfg, _FakeOnePageCompiler(), t_client2, ledger=ledger, guard=guard, clock=lambda: t0)
        tailor2.tailor(job_id, use_llm=True, dry_run_dir=tmp_path / "dry_d", mode="dynamic", dynamic_options=DynamicOptions(plan=True))
        assert t_client2.calls == 1
        assert get_gemini_billing_status(conn, cfg, t0).status == "ok"

        # 5. WritingService.answer (single-call path)
        _seed_billing_error(conn, t0)
        w_client = _SucceedingGeminiClient()
        w_cfg = dataclasses.replace(cfg, tailoring=dataclasses.replace(cfg.tailoring, llm_enabled=True), writing=dataclasses.replace(cfg.writing, pipeline="single"))
        tailor_w = Tailor(conn, w_cfg, _FakeOnePageCompiler(), w_client, ledger=ledger, guard=guard, clock=lambda: t0)
        w_res = WritingService(conn, w_cfg, tailor_w).answer(job_id, "Why do you want to work here?", regenerate=True)
        assert w_client.calls == 1 and w_res.text
        assert get_gemini_billing_status(conn, cfg, t0).status == "ok"
    finally:
        conn.close()


def test_failing_client_throttles_to_one_probe_per_30m_while_non_gemini_continues(tmp_path: Path) -> None:
    conn, cfg, job_id = _setup_workspace(tmp_path)
    t0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    now_box = [t0]
    try:
        _seed_billing_error(conn, t0 - timedelta(hours=2))
        failing = _FailingGeminiClient(GeminiBillingError("HTTP 402 prepayment credits depleted", status=402))
        ledger = UsageLedger(conn, cfg.pricing, clock=lambda: now_box[0])
        guard = BudgetGuard(ledger, cfg.budget)
        score_cfg = dataclasses.replace(cfg, llm=dataclasses.replace(cfg.llm, classify_enabled=False, workplace_enabled=False, remote_enabled=False))

        # Run 1 at t0: tries exactly 1 call (never all 3 jobs), records cooldown, non-Gemini blend still scores all 3
        stats1 = run_score(conn, score_cfg, failing, ledger, guard, k=3, clock=lambda: now_box[0], workers=4)
        assert failing.calls == 1
        assert stats1.final_scores == 3
        assert stats1.stopped_reason

        # Run 2 at t0 + 5m across scorer, triage, tailoring, writing: 0 Gemini calls made, non-Gemini work continues
        now_box[0] = t0 + timedelta(minutes=5)
        allowed, active, _ = billing_probe_gate(conn, now=now_box[0])
        assert allowed is False and active is True

        stats2 = run_score(conn, score_cfg, failing, ledger, guard, k=3, clock=lambda: now_box[0], workers=4)
        assert failing.calls == 1
        assert stats2.final_scores == 3

        triage_run = TriageJudge(conn, cfg, failing, ledger, guard, clock=lambda: now_box[0]).judge([job_id], max_calls=2, max_usd=0.5)
        assert failing.calls == 1
        assert "cooldown" in (triage_run.stopped or "").lower()

        tailor_fail = Tailor(conn, cfg, _FakeOnePageCompiler(), failing, ledger=ledger, guard=guard, clock=lambda: now_box[0])
        res_fallback = tailor_fail.tailor(job_id, base="systems", use_llm=True, dry_run_dir=tmp_path / "dry_fb", mode="classic")
        assert failing.calls == 1
        assert res_fallback.status in ("ok", "fallback") and res_fallback.tex

        # Run 3 at t0 + 31m: cooldown elapsed -> tries 1 more probe call (no permanent lockout)
        now_box[0] = t0 + timedelta(minutes=31)
        stats3 = run_score(conn, score_cfg, failing, ledger, guard, k=3, clock=lambda: now_box[0], workers=4)
        assert failing.calls == 2
        assert stats3.final_scores == 3

        # Final recovery at t0 + 62m with fixed client -> 1 call clears status
        now_box[0] = t0 + timedelta(minutes=62)
        ok_client = _SucceedingGeminiClient()
        compute_final_scores(conn, cfg, clock=lambda: now_box[0])
        # Reset failed llm_status from test jobs so shortlist sends a fresh job
        conn.execute("UPDATE job_relevance SET llm_status = NULL, scored_at = NULL")
        conn.commit()
        stats4 = run_score(conn, score_cfg, ok_client, ledger, guard, k=1, clock=lambda: now_box[0], workers=1)
        assert ok_client.calls == 1 and stats4.scored == 1
        assert get_gemini_billing_status(conn, cfg, now_box[0]).status == "ok"
    finally:
        conn.close()
