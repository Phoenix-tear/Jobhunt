"""Tests for Brief v23 Part D: Projects validator fixes, metric selection, derived stack, and approve-facts contract."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.config import load_config
from jobhunt.db import apply_migrations, connect
from jobhunt.projects import extractor
from jobhunt.projects.models import CandidateFact
from jobhunt.projects.validator import find_unrecognised_terms, validate_candidate_fact
from jobhunt.tailoring.latex import SubprocessCompiler, find_engine
from jobhunt.writing.service import plain_letter_tex


def test_markup_allows_plain_special_chars_and_rejects_latex_and_html() -> None:
    writeup = (
        "Measured about 3 cents per letter ($0.028 measured) with 100% test coverage "
        "during R&D for the C# service."
    )
    ok_cand = CandidateFact(
        text="Measured about 3 cents per letter ($0.028 measured) with 100% coverage in R&D for C#.",
        skills=["C#"],
        metric="$0.028",
        evidence_quote="about 3 cents per letter ($0.028 measured)",
    )
    res = validate_candidate_fact(ok_cand, writeup, ["C#"])
    assert res.valid, res.problems

    for bad_text in (
        r"Built a \textbf{bold} runner in Python.",
        "Built a {braced} runner in Python.",
        "Built a <b>bold</b> runner in Python.",
        "Built a **bold** runner in Python.",
    ):
        bad_cand = CandidateFact(
            text=bad_text,
            skills=[],
            evidence_quote="about 3 cents",
        )
        bad_res = validate_candidate_fact(bad_cand, writeup, [])
        assert not bad_res.valid and bad_res.rule_broken == "markup_not_allowed", (bad_text, bad_res.problems)


def test_latex_renderer_escapes_dollar_percent_ampersand_hash(tmp_path: Path) -> None:
    text = "Dear Hiring Team,\n\nMeasured about 3 cents per letter ($0.028 measured), 100% pass rate, R&D for C#.\n\nSincerely,\nAlex Chen"
    tex = plain_letter_tex("Alex Chen", "alex@example.com", text)
    assert r"\$0.028" in tex
    assert r"100\%" in tex
    assert r"R\&D" in tex
    assert r"C\#" in tex
    if find_engine(Path(__file__).resolve().parent.parent):
        tex_path = tmp_path / "letter.tex"
        tex_path.write_text(tex, encoding="utf-8")
        done = SubprocessCompiler(Path(__file__).resolve().parent.parent).compile(tex_path, tmp_path)
        assert done.success and done.pdf_path is not None and done.pdf_path.is_file(), done.log[-300:]


def test_averaging_and_average_rejected_without_source_word() -> None:
    writeup = "Measured one run at $0.028 per cover letter using Gemini."
    cand = CandidateFact(
        text="Built a writer averaging $0.028 per cover letter using Gemini.",
        skills=["Gemini"],
        metric="$0.028",
        evidence_quote="Measured one run at $0.028 per cover letter",
    )
    res = validate_candidate_fact(cand, writeup, ["Gemini"])
    assert not res.valid and "average" in " ".join(res.problems).lower()

    writeup_ok = "Measured an average cost of $0.028 per cover letter across runs."
    cand_ok = CandidateFact(
        text="Built a writer averaging $0.028 per cover letter.",
        skills=[],
        metric="$0.028",
        evidence_quote="average cost of $0.028 per cover letter",
    )
    res_ok = validate_candidate_fact(cand_ok, writeup_ok, [])
    assert res_ok.valid, res_ok.problems


def test_derived_number_rejected_with_clear_message() -> None:
    writeup = "Processed 2,829 valid jobs and 181 rejected jobs in Python."
    cand = CandidateFact(
        text="Processed 3,010 jobs in Python.",
        skills=["Python"],
        evidence_quote="Processed 2,829 valid jobs and 181 rejected jobs",
    )
    res = validate_candidate_fact(cand, writeup, ["Python"])
    assert not res.valid
    assert "number not in write-up; derived numbers must be written in the write-up" in " ".join(res.problems)


def test_unrecognised_term_matches_prefix_model_family_case_insensitively() -> None:
    writeup = "Ran local inference with qwen2.5:7b-instruct on a laptop GPU."
    assert find_unrecognised_terms(["Evaluated Qwen on local inference."], writeup, []) == []
    # Genuinely absent terms still warn
    assert "Kubernetes" in find_unrecognised_terms(["Deployed Qwen on Kubernetes."], writeup, [])


def test_metric_skips_hardware_spec_in_favor_of_result_metric() -> None:
    sent = "Evaluated 60 test cases locally on an 8 GB GPU achieving 92% accuracy."
    assert extractor.is_hardware_spec_metric("8 GB") is True
    assert extractor.pick_performance_metric(sent, preferred="8 GB") == "92%"
    assert extractor.pick_performance_metric("Evaluated 60 test cases on an 8 GB GPU.", preferred="8 GB") == "60"
    assert extractor.pick_performance_metric("Trained on 8 GB VRAM with 92% accuracy.", preferred="8 GB VRAM") == "92%"
    assert extractor.pick_performance_metric("Ran locally on an 8 GB GPU.", preferred="8 GB") is None


def test_derive_tech_stack_from_writeup() -> None:
    writeup = "Built a local pipeline in Python with FastAPI, PostgreSQL, Docker, and qwen2.5:7b-instruct."
    derived = extractor.derive_tech_stack_from_writeup(writeup)
    assert "Python" in derived
    assert "FastAPI" in derived
    assert "PostgreSQL" in derived
    assert "Docker" in derived
    assert "Qwen" in derived


def _make_client(tmp_path: Path) -> tuple[TestClient, str]:
    db_path = tmp_path / "jobhunt.sqlite3"
    conn = connect(db_path)
    apply_migrations(conn, Path(__file__).resolve().parent.parent / "migrations")
    conn.close()
    profile_dir = tmp_path / "profile"
    resumes_dir = tmp_path / "resumes"
    profile_dir.mkdir(parents=True, exist_ok=True)
    resumes_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "facts_tex.md").write_text("# Facts\n", encoding="utf-8")
    (resumes_dir / "resume_ai.tex").write_text("\\documentclass{article}\\begin{document}x\\end{document}\n", encoding="utf-8")
    cfg = load_config()
    test_cfg = dataclasses.replace(
        cfg,
        database_path=str(db_path),
        profiles=dataclasses.replace(cfg.profiles, profile_dir=str(profile_dir), resume_dir=str(resumes_dir), files={"ai": "resume_ai.tex"}),
    )
    app = create_app(test_cfg, migrate=False, extra_allowed_hosts=("testserver",))
    client = TestClient(app)
    token = app.state.csrf_token
    return client, token


def test_approve_facts_api_with_empty_and_filled_optional_fields(tmp_path: Path) -> None:
    client, token = _make_client(tmp_path)
    headers = {"X-Jobhunt-Token": token}
    writeup = (
        "Built a FastAPI pipeline in Python with 100% test coverage ($0.028 measured). "
        "Implemented SQLite caching reducing lookups by 40%."
    )

    # 1. Empty Tech stack, empty Links, empty One-liner
    r1 = client.post(
        "/api/projects",
        headers=headers,
        json={"title": "Empty Opts", "stack": [], "links": [], "one_liner": "", "detail_text": writeup},
    )
    assert r1.status_code == 200, r1.text
    p1 = r1.json()["project"]["id"]
    detail = client.get(f"/api/projects/{p1}").json()
    assert "Python" in detail["suggested_stack"] and "FastAPI" in detail["suggested_stack"]

    cands = [
        {
            "text": "Built a FastAPI pipeline in Python with 100% test coverage ($0.028 measured).",
            "skills": ["FastAPI", "Python"],
            "metric": "$0.028",
            "evidence_quote": "Built a FastAPI pipeline in Python with 100% test coverage ($0.028 measured)",
            "style_tags": ["backend"],
            "variants": [],
        },
        {
            "text": "Implemented SQLite caching reducing lookups by 40%.",
            "skills": ["SQLite"],
            "metric": "40%",
            "evidence_quote": "Implemented SQLite caching reducing lookups by 40%",
            "style_tags": ["performance"],
            "variants": [],
        },
    ]
    ap1 = client.post(
        f"/api/projects/{p1}/approve-facts",
        headers=headers,
        json={"candidates": cands, "mode": "approve_all"},
    )
    assert ap1.status_code == 200, ap1.text
    assert ap1.json()["approved_count"] == 2

    # 2. All three filled
    r2 = client.post(
        "/api/projects",
        headers=headers,
        json={
            "title": "Filled Opts",
            "stack": ["Python", "FastAPI", "SQLite"],
            "links": ["https://github.com/example/proj"],
            "one_liner": "Fast pipeline.",
            "detail_text": writeup,
        },
    )
    assert r2.status_code == 200, r2.text
    p2 = r2.json()["project"]["id"]
    ap2 = client.post(
        f"/api/projects/{p2}/approve-facts",
        headers=headers,
        json={"candidates": cands, "mode": "approve_all"},
    )
    assert ap2.status_code == 200 and ap2.json()["approved_count"] == 2

    # 3. Single candidate approve
    ap3 = client.post(
        f"/api/projects/{p2}/approve-facts",
        headers=headers,
        json={"candidates": [cands[0]], "mode": "single"},
    )
    assert ap3.status_code == 200 and ap3.json()["approved_count"] == 1
