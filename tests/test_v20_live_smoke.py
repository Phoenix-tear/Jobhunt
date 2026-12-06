"""Unit tests for jobhunt live-smoke runner, boilerplate blacklist, cap abort, and 402/403/429 abort."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from jobhunt.config import load_config
from jobhunt.db import connect
from jobhunt.matching.budget import BudgetGuard, UsageLedger
from jobhunt.matching.gemini import GeminiAuthError, GeminiBillingError, GeminiQuotaError, GenerateResult, ModelInfo
from jobhunt.matching.live_smoke import BOILERPLATE_PHRASES, run_live_smoke
from jobhunt.matching.triage import TriageJudge, cached_ids
from jobhunt.projects import extractor
from jobhunt.projects.models import Project
from jobhunt.settings.demo import setup_demo_workspace
from jobhunt.tailoring.latex import CompileResult
from jobhunt.tailoring.facts import TexFact
from jobhunt.writing.letter import split_letter, with_name
from jobhunt.writing.quality import check_quality
from jobhunt.writing.validator import validate_text


class _FakeOnePageCompiler:
    engine = "fake"

    def compile(self, tex_path: Path, out_dir: Path) -> CompileResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf = out_dir / "resume.pdf"
        pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
        return CompileResult(True, pdf, 1, "fake")


class _MockLiveSmokeClient:
    def __init__(self, *, high_tokens: bool = False) -> None:
        self.calls: int = 0
        self.high_tokens = high_tokens

    def list_model_infos(self) -> list[ModelInfo]:
        return [
            ModelInfo("gemini-3.8-flash", ("generateContent",)),
            ModelInfo("gemini-3.5-flash-lite", ("generateContent",)),
            ModelInfo("gemini-2.5-pro", ("generateContent",)),
            ModelInfo("gemini-2.5-flash", ("generateContent",)),
        ]

    def generate_json(self, model: str, *, system_instruction: str, user_text: str, response_schema: dict, **kwargs):  # noqa: ANN003
        self.calls += 1
        props = response_schema.get("properties") or {}
        if "fit_score" in props:
            payload = {
                "fit_score": 88,
                "skills_score": 85,
                "seniority_score": 92,
                "domain_score": 82,
                "location_score": 95,
                "matched_skills": ["Go", "Python"],
                "missing_skills": [],
                "red_flags": [],
                "is_excluded_role": False,
                "recommended_profile": "ai",
                "reason": "Strong backend systems alignment.",
            }
        elif "verdicts" in props:
            verdicts = []
            for idx in range(1, 6):
                if f"JOB {idx} " in user_text or f"#{idx}" in user_text or idx <= 5:
                    verdicts.append({
                        "job": idx,
                        "level": "unknown",
                        "level_quote": "",
                        "new_grad": "unknown",
                        "new_grad_quote": "",
                        "required_years_min": None,
                        "required_years_quote": "",
                        "india_eligible": "unclear",
                        "india_eligible_quote": "",
                        "location_scope": "unclear",
                        "eligibility_blockers": [],
                        "blocker_quotes": [],
                        "reason": "No explicit seniority or restriction quote in mock snippet.",
                    })
            payload = {"verdicts": verdicts}
        elif "prefer" in props:
            payload = {"prefer": [], "avoid": []}
        elif "paragraphs" in props:
            # Cover letter planner
            payload = {
                "job_angle": "systems and infrastructure work",
                "company_paragraph": False,
                "paragraphs": [
                    {"intent": "hook", "point": "interest in systems role", "why_for_role": "", "fact_ids": []},
                    {"intent": "proof", "point": "distributed cache project", "why_for_role": "", "fact_ids": []},
                ],
                "refusal": "",
            }
        elif "candidates" in props:
            payload = {
                "candidates": [
                    {
                        "text": "Engineered a distributed in-memory LRU cache in Go.",
                        "skills": ["Go"],
                        "metric": None,
                        "evidence_quote": "Engineered a distributed in-memory LRU cache in Go to prevent cascading database overloads during traffic spikes.",
                        "style_tags": ["systems"],
                        "variants": [],
                    },
                    {
                        "text": "I built an invented Redis 99% layer.",
                        "skills": ["Snowflake"],
                        "metric": "99%",
                        "evidence_quote": "not in the text",
                        "style_tags": [],
                        "variants": [],
                    },
                ]
            }
        elif "cited_fact_ids" in props:
            # Application answer or cover letter draft
            if "cover letter" in user_text.lower() or "cover letter" in system_instruction.lower():
                letter_body = (
                    "Dear Hiring Team,\n\n"
                    "My studies at University of Waterloo focused on building reliable systems software for CanCloud Systems and Distributed Systems Engineer work. "
                    "During my Systems Engineering Intern work at NorthInfra Corp, I built distributed tracing instrumentation across services. "
                    "I also engineered Raft consensus protocols for multi-node state replication in Go and Rust. "
                    "Each step strengthened my ability to diagnose production bottlenecks cleanly.\n\n"
                    "Thank you for considering my application for this role.\n\n"
                    "Sincerely,\nAlex Chen"
                )
                payload = {"text": letter_body, "cited_fact_ids": [], "refusal": ""}
            else:
                payload = {
                    "text": "I want to work at CanCloud Systems to build reliable systems in Go and Rust as trained at University of Waterloo.",
                    "cited_fact_ids": [],
                    "refusal": "",
                }
        else:
            payload = {"text": ""}
        in_tok = 500_000 if self.high_tokens else 100
        out_tok = 500_000 if self.high_tokens else 50
        return GenerateResult(json.dumps(payload), input_tokens=in_tok, output_tokens=out_tok)


def _seed_demo(tmp_path: Path):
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
    conn.execute(
        "INSERT OR REPLACE INTO profiles (name, source_file, source_hash, text_hash, stripped_text, built_at) "
        "VALUES ('ai', 'resume_systems.tex', 'sh1', 'th1', 'Alex Chen Go Rust distributed systems', '2026-11-01T00:00:00Z')"
    )
    for idx, r in enumerate(conn.execute("SELECT id, title FROM jobs ORDER BY id LIMIT 6").fetchall(), start=1):
        jid = int(r["id"])
        conn.execute(
            "INSERT OR REPLACE INTO job_relevance "
            "(job_id, computed_at, rules_hash, input_hash, gate_status, gate_rule, gate_reason, "
            " similarity_ai, similarity_fullstack, similarity_percentile, local_rank_score, location_fit) "
            "VALUES (?, '2026-11-01T00:00:00Z', 'r1', ?, 'target', 'target_title', 'ok', 0.85, 0.80, 0.90, ?, 'india')",
            (jid, f"ih-{jid}", 90.0 - idx),
        )
    conn.commit()
    return conn, demo_cfg


def test_boilerplate_blacklist_always_fails_quality() -> None:
    for phrase in BOILERPLATE_PHRASES:
        report = check_quality(
            f"{phrase}. I built backend APIs in Go.", kind="cover_letter", extra_banned=BOILERPLATE_PHRASES,
        )
        assert not report.ok, f"Expected boilerplate phrase to fail: {phrase!r}"


@pytest.mark.parametrize(
    "error",
    [
        GeminiBillingError("HTTP 402 prepayment depleted", status=402),
        GeminiAuthError("HTTP 403 outstanding balance", status=403),
        GeminiQuotaError("HTTP 429 rate limited", status=429),
    ],
)
def test_live_smoke_aborts_immediately_on_402_403_429(tmp_path: Path, error: Exception) -> None:
    conn, cfg = _seed_demo(tmp_path)

    class _AbortClient(_MockLiveSmokeClient):
        def generate_json(self, model: str, **kwargs):  # noqa: ANN003
            self.calls += 1
            raise error

    try:
        report = run_live_smoke(
            conn, cfg, cap_usd=0.40, client=_AbortClient(), compiler=_FakeOnePageCompiler(),
            artifact_dir=tmp_path / "out", report_path=tmp_path / "report.md",
        )
        assert report.aborted_reason is not None
        assert not report.all_passed
        assert (tmp_path / "report.md").is_file()
    finally:
        conn.close()


def test_live_smoke_aborts_at_cap_and_records_experiment_purpose(tmp_path: Path) -> None:
    conn, cfg = _seed_demo(tmp_path)
    try:
        report = run_live_smoke(
            conn, cfg, cap_usd=0.05, client=_MockLiveSmokeClient(high_tokens=True), compiler=_FakeOnePageCompiler(),
            artifact_dir=tmp_path / "out", report_path=tmp_path / "report.md",
        )
        assert report.aborted_reason is not None and "cap" in report.aborted_reason.lower()
        assert (tmp_path / "out" / "summary.json").is_file()
        purposes = {r[0] for r in conn.execute("SELECT DISTINCT purpose FROM llm_usage").fetchall()}
        assert purposes <= {"experiment"}
    finally:
        conn.close()


def test_live_smoke_all_7_steps_pass_with_mock_client(tmp_path: Path) -> None:
    conn, cfg = _seed_demo(tmp_path)
    try:
        report = run_live_smoke(
            conn, cfg, cap_usd=0.40, client=_MockLiveSmokeClient(), compiler=_FakeOnePageCompiler(),
            artifact_dir=tmp_path / "out", report_path=tmp_path / "report.md",
        )
        assert len(report.steps) == 7
        assert report.aborted_reason is None
        assert report.steps[0].passed  # models.list
        assert report.steps[1].passed  # score
        assert report.steps[2].passed  # triage batch 5
        assert report.steps[3].passed  # tailoring dynamic + classic parity
        assert report.steps[6].passed  # suggest facts
        assert report.cover_letter_path and Path(report.cover_letter_path).is_file()
        purposes = {r[0] for r in conn.execute("SELECT DISTINCT purpose FROM llm_usage").fetchall()}
        assert purposes == {"experiment"}
        assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM tailored_resumes").fetchone()[0] == 0
        assert "[Your Name]" not in Path(report.cover_letter_path).read_text(encoding="utf-8")
    finally:
        conn.close()


def test_triage_cached_ids_ignores_local_verdicts_when_gemini_only(tmp_path: Path) -> None:
    conn, cfg = _seed_demo(tmp_path)
    try:
        ledger = UsageLedger(conn, cfg.pricing)
        guard = BudgetGuard(ledger, cfg.budget)
        client = _MockLiveSmokeClient()
        judge = TriageJudge(conn, cfg, client, ledger, guard)
        first = judge.judge([1], max_calls=1, max_usd=1.0, enforce_daily=False)
        assert first.judged == 1
        row = conn.execute("SELECT content_hash FROM job_llm_verdicts WHERE job_id = 1").fetchone()
        assert row is not None
        hashes = {1: str(row["content_hash"])}
        assert cached_ids(conn, hashes, cfg.triage.rubric_version, gemini_only=True) == {1}

        # Overwrite source/model to simulate an existing local_llm verdict on the same evidence hash
        conn.execute(
            "UPDATE job_llm_verdicts SET source = 'local_llm', model = 'qwen2.5:7b-instruct' WHERE job_id = 1",
        )
        conn.commit()
        assert cached_ids(conn, hashes, cfg.triage.rubric_version) == {1}
        assert cached_ids(conn, hashes, cfg.triage.rubric_version, gemini_only=True) == set()
        second = judge.judge([1], max_calls=1, max_usd=1.0, enforce_daily=False)
        assert second.judged == 1
        assert cached_ids(conn, hashes, cfg.triage.rubric_version, gemini_only=True) == {1}
    finally:
        conn.close()


def test_cover_letter_quality_body_check_and_aligns_verb() -> None:
    sample = (
        "Dear Acme Hiring Team,\n\n"
        "The Software Development Engineer Intern role aligns cleanly with my distributed systems coursework. "
        "I built backend APIs in Python during an internship.\n\n"
        "Sincerely,\n[Your Name]"
    )
    exported = with_name(sample, "Aarav Mehta")
    assert "[Your Name]" not in exported
    assert "Aarav Mehta" in exported
    _, body, _ = split_letter(exported)
    q = check_quality(body, kind="cover_letter")
    assert q.ok, f"unexpected warnings: {q.warnings}"


def test_validate_text_accepts_numeric_equivalents_like_60k_and_99_9_percent() -> None:
    facts = {
        "F-1": TexFact(
            id="F-1",
            kind="project_bullet",
            raw="Served ~60k visitors at 99.9\\% uptime and supported 1000+ students.",
            sources=("master.tex",),
            entry="P-1",
            text="Served ~60k visitors at 99.9% uptime and supported 1000+ students.",
        ),
        "P-1": TexFact(
            id="P-1",
            kind="project",
            raw="Campus Portal",
            sources=("master.tex",),
            entry="P-1",
            text="Campus Portal",
        ),
    }
    job = {"title": "SDE Intern", "company": "Acme", "location": "Bengaluru", "description": "Backend"}
    ok_verdict = validate_text(
        "My work served 60,000 visitors with 99.9 percent availability for 1,000 active students.",
        kind="answer",
        cited_ids=["F-1"],
        facts=facts,
        job=job,
        max_words=150,
    )
    assert ok_verdict.ok, f"unexpected violations: {ok_verdict.violations}"
    bad_verdict = validate_text(
        "My work served 50,000 visitors at 99.9% uptime.",
        kind="answer",
        cited_ids=["F-1"],
        facts=facts,
        job=job,
        max_words=150,
    )
    assert not bad_verdict.ok
    assert any(v["rule"] == "number_not_in_cited_facts" and "50000" in v["offending"] for v in bad_verdict.violations)


def test_suggest_facts_extractor_passes_high_token_budget_and_thinking_level() -> None:
    captured: list[dict] = []

    class _RecordingClient:
        def generate_json(self, model: str, **kwargs):  # noqa: ANN003
            captured.append({"model": model, **kwargs})
            return GenerateResult(
                text=json.dumps(
                    {
                        "candidates": [
                            {
                                "text": "Built gRPC endpoints in Python delivering 50,000 ops/sec.",
                                "skills": ["Python", "gRPC"],
                                "metric": "50,000 ops/sec",
                                "evidence_quote": "Built gRPC endpoints in Python achieving 50,000 ops/sec throughput.",
                                "style_tags": ["backend"],
                                "variants": [],
                            }
                        ]
                    }
                ),
                input_tokens=100,
                output_tokens=50,
            )

    project = Project(
        id=1, profile_id="demo", slug="demo", title="Demo", role="Author",
        start="2026-01", end="2026-03", links={}, stack=["Python", "gRPC"],
        one_liner="Demo service",
        detail_text="Built gRPC endpoints in Python achieving 50,000 ops/sec throughput.",
        priority=1, flagship=True, status="active",
        created_at="2026-01-01T00:00:00Z", updated_at="2026-01-01T00:00:00Z", content_hash="h1",
    )
    out = extractor.suggest_facts_from_writeup(_RecordingClient(), project, existing_facts=[], model="gemini-3.8-flash")
    assert captured and captured[0]["max_output_tokens"] >= 4096
    assert captured[0]["thinking_level"] == "low"
    assert len(out["valid_candidates"]) == 1


def test_staged_feedback_remembers_earlier_draft_rejections() -> None:
    from jobhunt.writing.staged_run import StagedRun

    stub = StagedRun.__new__(StagedRun)
    stub.last_rejected = [{"rule": "states_years_of_experience", "offending": "2 years", "source": ""}]
    stub.prior_rejections = [
        "it mentioned react, which is not in the evidence: remove it",
        "it wrote \"2 years\", which sounds like years of experience (say what you built instead)",
    ]
    stub.last_failure = ""
    stub.best = None
    fb = stub._feedback()
    assert "2 years" in fb
    assert "react" in fb


def test_candidate_name_skips_latex_comment_lines() -> None:
    from types import SimpleNamespace
    from jobhunt.writing.service import candidate_name

    doc = SimpleNamespace(
        header="% --- Header ---\n\\begin{center}\n{\\Large \\textbf{AARAV MEHTA}}\\\\\n\\vspace{3pt}\na@example.com"
    )
    tailor = SimpleNamespace(
        config=SimpleNamespace(profiles=SimpleNamespace(authoritative="ai")),
        bases=SimpleNamespace(docs={"ai": doc}),
    )
    assert candidate_name(tailor) == "Aarav Mehta"


def test_live_smoke_does_not_overwrite_model_letter_on_budget_abort(tmp_path: Path) -> None:
    conn, cfg = _seed_demo(tmp_path)
    from jobhunt.matching.live_smoke import _pick_target_job_id
    tid = _pick_target_job_id(conn)
    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    preserved = out_dir / f"cover_letter_{tid}.md"
    preserved.write_text("Dear Acme Hiring Team,\n\nPreserved body.\n\nSincerely,\nAarav Mehta", encoding="utf-8")
    try:
        # Exhaust interactive daily limit beforehand cleanly via UsageLedger
        ledger = UsageLedger(conn, cfg.pricing)
        for _ in range(cfg.budget.interactive_daily_calls):
            ledger.record("gemini-2.5-pro", "cover_letter", input_tokens=10, output_tokens=10, note="limit")
        conn.commit()
        report = run_live_smoke(
            conn, cfg, cap_usd=0.40, client=_MockLiveSmokeClient(), compiler=_FakeOnePageCompiler(),
            artifact_dir=out_dir, report_path=tmp_path / "report.md",
        )
        assert report.aborted_reason is not None and "interactive limit" in report.aborted_reason
        assert "Preserved body." in preserved.read_text(encoding="utf-8")
        assert (out_dir / f"cover_letter_{tid}_fallback.md").is_file()
    finally:
        conn.close()
