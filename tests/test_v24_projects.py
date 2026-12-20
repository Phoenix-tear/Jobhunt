"""Brief v24 Part C tests: null metrics, per-variant validation, quotes/symbols, hardware metric fix, relabel API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.config import Config
from jobhunt.projects import extractor, service
from jobhunt.projects.models import CandidateFact
from jobhunt.projects.validator import validate_candidate_fact

CI_WRITEUP = (
    "Engineering practice: it runs 2,829 backend tests and 181 frontend tests "
    "on GitHub Actions across Windows, macOS and Ubuntu with Python 3.12 and 3.13 (6 jobs)."
)
COST_WRITEUP = (
    'A classic mode and a dynamic mode exist, with a "Compare with classic" view. '
    "A full cover letter costs about 3 cents (measured at $0.028 each). "
    "Achieved 100% pass rate on R&D C# checks."
)
CASCADE_WRITEUP = (
    "A local model (qwen2.5:7b-instruct on an RTX 4060 with 8 GB) triages the shortlist "
    "and must quote the posting to support each verdict."
)


@pytest.mark.parametrize("bad_metric", ["null", "NULL", "none", "None", "n/a", "N/A", "na", ""])
def test_null_like_metric_treated_as_no_metric(bad_metric: str) -> None:
    cand = CandidateFact(
        text="Engineered multi-source ingestion pipelines with retry backoff.",
        metric=bad_metric,
        evidence_quote="multi-source ingestion pipelines",
    )
    res = validate_candidate_fact(cand, "Built multi-source ingestion pipelines with retry backoff.")
    assert res.valid is True, res.problems
    assert res.candidate.metric is None


def test_bad_variant_dropped_without_rejecting_valid_base_fact() -> None:
    cand = CandidateFact(
        text="Maintained comprehensive CI testing running 2,829 backend tests and 181 frontend tests on GitHub Actions.",
        skills=["GitHub Actions"],
        metric="2,829 backend tests",
        evidence_quote="it runs 2,829 backend tests and 181 frontend tests on GitHub Actions",
        variants=[
            "Automated 2,829 backend tests across Python 3.12 and 3.13.",
            "Maintained CI/CD pipeline executing 3,000 automated tests across platforms.",
        ],
    )
    res = validate_candidate_fact(cand, CI_WRITEUP)
    assert res.valid is True, res.problems
    assert len(res.candidate.variants) == 1
    assert "2,829" in res.candidate.variants[0]
    assert len(res.dropped_variants) == 1
    dropped = res.dropped_variants[0]
    assert dropped["rule_broken"] == "invented_number"
    assert "3,000" in " ".join(dropped["problems"])
    assert "CI/CD" in dropped["unrecognised_terms"]
    assert any("Variant 2 dropped" in w for w in res.warnings)


def test_cicd_remains_unsupported_warning_when_only_github_actions_present() -> None:
    cand = CandidateFact(
        text="Maintained automated testing running 2,829 backend tests on GitHub Actions.",
        evidence_quote="it runs 2,829 backend tests and 181 frontend tests on GitHub Actions",
        variants=["Maintained CI/CD running 2,829 backend tests on GitHub Actions."],
    )
    res = validate_candidate_fact(cand, CI_WRITEUP)
    assert res.valid is True
    assert "CI/CD" in res.unrecognised_terms


def test_invalid_base_fact_still_rejects_whole_candidate() -> None:
    cand = CandidateFact(
        text="Maintained 3,000 tests on GitHub Actions.",
        evidence_quote="it runs 2,829 backend tests",
    )
    res = validate_candidate_fact(cand, CI_WRITEUP)
    assert res.valid is False
    assert res.rule_broken == "invented_number"


def test_plain_symbols_accepted_in_base_and_variants_markup_still_rejected() -> None:
    cand = CandidateFact(
        text="Built a resume and cover letter generator costing $0.028 each with 100% pass rate on R&D C# checks.",
        skills=["C#"],
        metric="$0.028",
        evidence_quote="A full cover letter costs about 3 cents (measured at $0.028 each).",
        variants=[
            "Automated R&D C# checks achieving 100% pass rate at $0.028 each.",
        ],
    )
    res = validate_candidate_fact(cand, COST_WRITEUP)
    assert res.valid is True, res.problems

    # Real markup in base still fails
    bad = CandidateFact(
        text="Built a **resume** generator with `Python`.",
        evidence_quote="A full cover letter costs about 3 cents",
    )
    bad_res = validate_candidate_fact(bad, COST_WRITEUP)
    assert bad_res.valid is False
    assert bad_res.rule_broken == "markup_not_allowed"


def test_evidence_quote_normalizes_smart_quotes_and_whitespace() -> None:
    cand = CandidateFact(
        text="Built a comparison workflow for classic and dynamic resume modes.",
        evidence_quote="a \u201cCompare  with   classic\u201d view",
    )
    res = validate_candidate_fact(cand, COST_WRITEUP)
    assert res.valid is True, res.problems


def test_hardware_spec_metric_returns_none_instead_of_model_version() -> None:
    cascade_text = (
        "Designed a cascaded matching engine using Ollama embeddings, local Qwen 2.5 on an RTX 4060 "
        "for quoted triage, and Gemini for scoring with strict budget controls."
    )
    assert extractor.pick_performance_metric(f"{cascade_text} {CASCADE_WRITEUP}", preferred="8 GB") is None
    assert extractor.pick_performance_metric(CASCADE_WRITEUP, preferred="8 GB") is None


def test_relabel_metric_api_updates_and_clears_approved_fact(
    config: Config, tmp_path: Path,
) -> None:
    import dataclasses
    from jobhunt.db import apply_migrations, connect

    db_path = tmp_path / "test.sqlite3"
    profile_dir = tmp_path / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    cfg = dataclasses.replace(
        config,
        database_path=str(db_path),
        profiles=dataclasses.replace(config.profiles, profile_dir=str(profile_dir)),
    )
    conn = connect(db_path)
    apply_migrations(conn, Path(__file__).resolve().parents[1] / "migrations")
    project = service.create_project(
        conn,
        profile_dir,
        {
            "title": "Cascade App",
            "detail_text": CASCADE_WRITEUP + " Enforces 40 interactive calls per day.",
        },
    )
    stored = service.approve_project_facts(
        conn,
        profile_dir,
        project.id,
        [
            {
                "text": "Designed local Qwen 2.5 triage on an RTX 4060 with 8 GB and budget limits.",
                "metric": "8 GB",
                "evidence_quote": CASCADE_WRITEUP,
            }
        ],
    )
    conn.commit()
    conn.close()
    fact_id = stored[0]["id"]

    app = create_app(cfg, extra_allowed_hosts=("testserver",))
    with TestClient(app) as client:
        headers = {"X-Jobhunt-Token": app.state.csrf_token}
        # Reject metric not grounded in write-up/fact text
        r_bad = client.patch(
            f"/api/projects/{project.id}/facts/{fact_id}/metric",
            json={"metric": "999% faster"},
            headers=headers,
        )
        assert r_bad.status_code == 422

        # Relabel to grounded metric
        r_ok = client.patch(
            f"/api/projects/{project.id}/facts/{fact_id}/metric",
            json={"metric": "40 interactive calls per day"},
            headers=headers,
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["metric"] == "40 interactive calls per day"

        # Clear metric
        r_clear = client.patch(
            f"/api/projects/{project.id}/facts/{fact_id}/metric",
            json={"metric": ""},
            headers=headers,
        )
        assert r_clear.status_code == 200
        assert r_clear.json()["metric"] == ""
