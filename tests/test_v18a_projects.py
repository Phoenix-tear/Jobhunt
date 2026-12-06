"""Tests for Brief v18a: Projects, detailed write-ups, deterministic validation, and approved facts.

Covers:
- Migration 027 (projects & project_facts tables)
- Project CRUD and archiving
- Deterministic validator: passing and failing cases for EVERY rule
  (evidence quote, invented numbers, invented technologies, aliases,
   unsupported claim words, length, first-person, markup, action verb, near duplicates)
- Stale fact handling upon write-up changes
- API endpoints with CSRF protection
- Sentence splitter fallback
- 10-project fixture scalability
- Approved facts feeding cover letters, answers, and summaries
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.config import Config, load_config
from jobhunt.db import apply_migrations, connect
from jobhunt.profile import user_facts as uf
from jobhunt.projects import extractor, service
from jobhunt.projects.models import CandidateFact, Project
from jobhunt.projects.validator import (
    ProjectFactValidator,
    validate_candidate_fact,
)
from jobhunt.tailoring.engine import load_bases
from jobhunt.writing.service import usable_facts


SAMPLE_WRITEUP = """
Engineered a distributed in-memory LRU cache in Go to prevent cascading database overloads during peak traffic spikes.
Implemented the Raft consensus algorithm from scratch for leader election and state machine replication across a 5-node cluster.
Built custom gRPC streaming endpoints with Protobuf serialization, achieving 50,000 ops/sec throughput with sub-2ms p99 latency.
Designed concurrent read-write locks with striped mutexes to reduce thread contention by 35% during heavy cache invalidation cycles.
Containerized the multi-node test harness using Docker Compose and verified automated failover and zero data corruption.
"""


@pytest.fixture()
def test_env(tmp_path: Path):
    db_path = tmp_path / "jobhunt.sqlite3"
    conn = connect(db_path)
    migrations_dir = Path(__file__).resolve().parent.parent / "migrations"
    apply_migrations(conn, migrations_dir)

    profile_dir = tmp_path / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir(parents=True, exist_ok=True)

    # Seed an existing resume fact in facts_tex.md
    facts_tex = profile_dir / "facts_tex.md"
    facts_tex.write_text(
        "# Facts\n- [x] **T-aaaaaaaa** `project_bullet` Built an existing caching layer with Redis.\n",
        encoding="utf-8",
    )

    # Base resume
    (resumes_dir / "resume_systems.tex").write_text(
        r"""\documentclass{article}
\begin{document}
\section{Projects}
\subsection{Distributed Cache}
\begin{itemize}
\item Built an existing caching layer with Redis.
\end{itemize}
\end{document}
""",
        encoding="utf-8",
    )

    cfg = load_config()
    import dataclasses
    profiles_cfg = dataclasses.replace(
        cfg.profiles,
        profile_dir=str(profile_dir),
        resume_dir=str(resumes_dir),
        files={"ai": "resume_systems.tex"},
    )
    test_cfg = dataclasses.replace(
        cfg,
        database_path=str(db_path),
        profiles=profiles_cfg,
    )

    return {
        "conn": conn,
        "config": test_cfg,
        "profile_dir": profile_dir,
        "db_path": db_path,
    }


# =============================================================================
# 1. Migration & Schema Tests
# =============================================================================

def test_migration_027_tables_and_indexes(test_env):
    conn = test_env["conn"]
    # Check projects table
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(projects)").fetchall()}
    expected_cols = {
        "id", "profile_id", "slug", "title", "status", "role", "start", "end",
        "links", "stack", "one_liner", "detail_text", "priority", "flagship",
        "created_at", "updated_at", "content_hash",
    }
    assert expected_cols.issubset(cols)

    # Check project_facts table
    pf_cols = {row["name"] for row in conn.execute("PRAGMA table_info(project_facts)").fetchall()}
    expected_pf = {"project_id", "fact_id", "source_quote", "stale", "created_at", "updated_at"}
    assert expected_pf.issubset(pf_cols)


# =============================================================================
# 2. CRUD & Archiving Tests
# =============================================================================

def test_project_crud_and_archiving(test_env):
    conn = test_env["conn"]
    p_dir = test_env["profile_dir"]

    # Create
    data = {
        "title": "Distributed LRU Cache",
        "role": "Lead Developer",
        "start": "2024-01",
        "end": "2024-05",
        "links": ["https://github.com/test/dist-cache"],
        "stack": ["Go", "Raft", "gRPC", "Docker"],
        "one_liner": "In-memory distributed cache.",
        "detail_text": SAMPLE_WRITEUP,
        "priority": 3,
        "flagship": True,
    }
    proj = service.create_project(conn, p_dir, data)
    assert proj.id is not None
    assert proj.slug == "distributed-lru-cache"
    assert proj.flagship is True
    assert proj.content_hash == service.compute_content_hash(SAMPLE_WRITEUP)

    # Parent entry created in facts_user.yaml
    store = uf.load_store(uf.store_path(p_dir))
    entries = [e for e in store["entries"] if e["id"] == f"P-{proj.slug}"]
    assert len(entries) == 1
    assert entries[0]["name"] == "Distributed LRU Cache"

    # Read
    fetched = service.get_project(conn, proj.id)
    assert fetched is not None
    assert fetched.title == "Distributed LRU Cache"

    fetched_slug = service.get_project(conn, "distributed-lru-cache")
    assert fetched_slug is not None
    assert fetched_slug.id == proj.id

    # List & Filter
    listed = service.list_projects(conn, status="active", stack_filter="Go", flagship=True)
    assert len(listed) == 1
    assert listed[0]["id"] == proj.id

    # Update
    updated = service.update_project(conn, p_dir, proj.id, {
        "title": "Distributed LRU Cache v2",
        "role": "Principal Engineer",
        "priority": 2,
    })
    assert updated.title == "Distributed LRU Cache v2"
    assert updated.priority == 2

    # Archive instead of delete
    archived = service.archive_project(conn, proj.id, archived=True)
    assert archived.status == "archived"

    active_list = service.list_projects(conn, status="active")
    assert len(active_list) == 0

    all_list = service.list_projects(conn, status="all")
    assert len(all_list) == 1

    # Restore
    restored = service.archive_project(conn, proj.id, archived=False)
    assert restored.status == "active"
    assert len(service.list_projects(conn, status="active")) == 1


# =============================================================================
# 3. Deterministic Validator Tests (Passing & Failing for EVERY Rule)
# =============================================================================

def test_validator_passing_case():
    cand = CandidateFact(
        text="Built a distributed in-memory LRU cache in Go with Raft consensus, achieving 50,000 ops/sec.",
        skills=["Go", "Raft"],
        metric="50,000 ops/sec",
        evidence_quote="achieving 50,000 ops/sec throughput with sub-2ms p99 latency",
        style_tags=["backend", "performance"],
        variants=["Engineered Go distributed LRU cache with Raft consensus, reaching 50,000 ops/sec."],
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go", "Raft", "Docker"])
    assert val.valid is True
    assert val.problems == []
    assert val.rule_broken is None


def test_validator_fails_missing_or_non_verbatim_evidence_quote():
    cand = CandidateFact(
        text="Built a distributed LRU cache in Go.",
        skills=["Go"],
        evidence_quote="This quote was fabricated and never appears in the text.",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "evidence_quote_not_verbatim"
    assert any("does not appear verbatim" in p for p in val.problems)


def test_validator_fails_invented_number():
    cand = CandidateFact(
        text="Built a distributed LRU cache in Go, raising query throughput by 75%.",
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "invented_number"
    assert any("75%" in p for p in val.problems)


def test_validator_fails_invented_technology():
    cand = CandidateFact(
        text="Built a distributed LRU cache in Go with Rust and Kubernetes.",
        skills=["Rust", "Kubernetes"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "invented_technology"
    assert any("Rust" in p or "Kubernetes" in p for p in val.problems)


def test_validator_passes_tech_aliases():
    # Writeup mentions Go and Docker Compose. Stack has Node.js and PostgreSQL.
    cand = CandidateFact(
        text="Built containerized test harness with Docker and Node.",
        skills=["Docker", "Node"],
        evidence_quote="Containerized the multi-node test harness using Docker Compose",
    )
    # Stack has "Node.js" which aliases "Node"
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go", "Node.js"])
    assert val.valid is True


@pytest.mark.parametrize(
    "claim_text,claim_name",
    [
        ("Led a team of engineers to build the caching layer.", "led"),
        ("Managed 5 people building the distributed system.", "managed"),
        ("Founded a new cloud initiative for distributed caching.", "founded"),
        ("Reduced by total infrastructure expenditure during peak traffic.", "reduced by"),
        ("Deployed distributed caching nodes to production environments.", "production"),
        ("Supported 50,000 users with zero caching downtime.", "users with numbers"),
    ],
)
def test_validator_fails_unsupported_claim_words(claim_text: str, claim_name: str):
    cand = CandidateFact(
        text=claim_text,
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert any(claim_name in p for p in val.problems)


def test_validator_fails_length_exceeded():
    long_text = "Built " + ("distributed cache " * 18) + "with Raft consensus and Docker."
    assert len(long_text) > 220
    cand = CandidateFact(
        text=long_text,
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "length_exceeded"
    assert any("exceeds 220 characters" in p for p in val.problems)


def test_validator_fails_first_person_pronouns():
    cand = CandidateFact(
        text="Built our distributed LRU cache in Go to solve my team database issues.",
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "first_person_pronoun"
    assert any("first-person" in p for p in val.problems)


def test_validator_fails_forbidden_markup():
    cand = CandidateFact(
        text="Built a **distributed** cache in Go with `Raft` <protocol>.",
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "markup_not_allowed"
    assert any("forbidden markup" in p for p in val.problems)


def test_validator_fails_non_action_verb():
    cand = CandidateFact(
        text="The distributed caching system was built in Go with Raft.",
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "action_verb_required"
    assert any("past-tense action verb" in p for p in val.problems)


def test_validator_fails_unsupported_metric():
    cand = CandidateFact(
        text="Built a distributed LRU cache in Go.",
        skills=["Go"],
        metric="99.999% uptime",
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Go"])
    assert val.valid is False
    assert val.rule_broken == "unsupported_metric"


def test_validator_suppresses_near_duplicates():
    existing = [
        {"id": "U-11223344", "text": "Built an existing caching layer with Redis."},
    ]
    cand = CandidateFact(
        text="Built an existing caching layer with Redis.",
        skills=["Redis"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    val = validate_candidate_fact(cand, SAMPLE_WRITEUP, stack=["Redis"], existing_facts=existing)
    assert val.valid is False
    assert val.is_duplicate is True
    assert val.duplicate_fact_id == "U-11223344"
    assert val.rule_broken == "near_duplicate"


# =============================================================================
# 4. Stale Fact Handling Upon Write-Up Changes
# =============================================================================

def test_stale_fact_detection_when_writeup_changes(test_env):
    conn = test_env["conn"]
    p_dir = test_env["profile_dir"]

    # 1. Create project
    proj = service.create_project(conn, p_dir, {
        "title": "Cache Project",
        "detail_text": SAMPLE_WRITEUP,
        "stack": ["Go", "Raft"],
    })

    # 2. Approve a fact with quote
    quote = "achieving 50,000 ops/sec throughput with sub-2ms p99 latency"
    approved = service.approve_project_facts(conn, p_dir, proj.id, [
        {
            "text": "Built custom gRPC streaming endpoints in Go, reaching 50,000 ops/sec.",
            "evidence_quote": quote,
            "skills": ["Go", "gRPC"],
            "metric": "50,000 ops/sec",
        }
    ])
    assert len(approved) == 1
    fid = approved[0]["id"]

    facts = service.get_project_facts(conn, p_dir, proj.id)
    assert len(facts) == 1
    assert facts[0]["stale"] is False

    # 3. Update write-up to remove the quote entirely
    modified_writeup = "Rewrote everything. Now a completely different project in Java with Kafka."
    service.update_project(conn, p_dir, proj.id, {"detail_text": modified_writeup})

    # Fact must now be marked stale
    facts_after = service.get_project_facts(conn, p_dir, proj.id)
    assert len(facts_after) == 1
    assert facts_after[0]["stale"] is True

    # 4. Restore the quote in writeup
    restored_writeup = modified_writeup + "\n" + quote
    service.update_project(conn, p_dir, proj.id, {"detail_text": restored_writeup})

    facts_restored = service.get_project_facts(conn, p_dir, proj.id)
    assert len(facts_restored) == 1
    assert facts_restored[0]["stale"] is False


# =============================================================================
# 5. API Endpoints with CSRF Protection
# =============================================================================

def test_api_csrf_protection_and_crud(test_env):
    cfg = test_env["config"]
    app = create_app(cfg, migrate=False)
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    token = app.state.csrf_token
    auth_headers = {"x-jobhunt-token": token}

    # 1. POST without CSRF header must be rejected with 403
    no_csrf = client.post("/api/projects", json={"title": "Unauthorized Project"})
    assert no_csrf.status_code == 403

    # 2. POST with CSRF header succeeds
    res = client.post(
        "/api/projects",
        json={"title": "API Test Project", "detail_text": SAMPLE_WRITEUP, "stack": ["Go", "Raft"]},
        headers=auth_headers,
    )
    assert res.status_code == 200
    p_data = res.json()["project"]
    pid = p_data["id"]

    # 3. GET /api/projects
    list_res = client.get("/api/projects")
    assert list_res.status_code == 200
    assert any(p["id"] == pid for p in list_res.json()["projects"])

    # 4. PUT with CSRF
    put_res = client.put(
        f"/api/projects/{pid}",
        json={"title": "API Test Project Updated", "priority": 1},
        headers=auth_headers,
    )
    assert put_res.status_code == 200
    assert put_res.json()["project"]["title"] == "API Test Project Updated"

    # 5. Token estimate endpoint
    est_res = client.get(f"/api/projects/{pid}/suggest-facts/estimate")
    assert est_res.status_code == 200
    assert est_res.json()["interactive_call"] is True

    # 6. Sentence splitter fallback
    split_res = client.post(f"/api/projects/{pid}/split-sentences", headers=auth_headers)
    assert split_res.status_code == 200
    split_data = split_res.json()
    assert "valid_candidates" in split_data
    assert len(split_data["valid_candidates"]) > 0

    # 7. Approve facts endpoint
    cand_to_approve = split_data["valid_candidates"][0]["candidate"]
    appr_res = client.post(
        f"/api/projects/{pid}/approve-facts",
        json={"candidates": [cand_to_approve]},
        headers=auth_headers,
    )
    assert appr_res.status_code == 200
    assert appr_res.json()["approved_count"] == 1
    assert "facts_hash" in appr_res.json()

    # 8. Archive endpoint
    arch_res = client.post(
        f"/api/projects/{pid}/archive",
        json={"archived": True},
        headers=auth_headers,
    )
    assert arch_res.status_code == 200
    assert arch_res.json()["project"]["status"] == "archived"


# =============================================================================
# 6. 10-Project Fixture Scalability Test
# =============================================================================

def test_ten_projects_scalability(test_env):
    conn = test_env["conn"]
    p_dir = test_env["profile_dir"]

    for i in range(1, 11):
        data = {
            "title": f"Project Scale Test {i}",
            "role": f"Engineer {i}",
            "stack": ["Python", f"Tech{i}"],
            "one_liner": f"Summary for project {i}",
            "detail_text": f"Engineered system {i} to process {i*10},000 events/sec with automated test harness.",
            "priority": i % 4,
            "flagship": (i % 3 == 0),
        }
        proj = service.create_project(conn, p_dir, data)
        assert proj.id is not None

    projects = service.list_projects(conn, status="all")
    assert len(projects) >= 10

    # Ensure search and stack filtering work smoothly across 10 projects
    filtered = service.list_projects(conn, stack_filter="Tech5")
    assert len(filtered) == 1
    assert filtered[0]["title"] == "Project Scale Test 5"


# =============================================================================
# 7. Approved Facts Feed Cover Letters, Answers, and Summaries
# =============================================================================

def test_approved_project_facts_feed_writing_and_catalog(test_env):
    conn = test_env["conn"]
    cfg = test_env["config"]
    p_dir = test_env["profile_dir"]

    # 1. Create project & approve fact
    proj = service.create_project(conn, p_dir, {
        "title": "FinVoice AI",
        "detail_text": SAMPLE_WRITEUP,
        "stack": ["Go", "Raft"],
    })
    approved = service.approve_project_facts(conn, p_dir, proj.id, [
        {
            "text": "Engineered distributed caching layer in Go achieving 50,000 ops/sec.",
            "evidence_quote": "achieving 50,000 ops/sec throughput with sub-2ms p99 latency",
            "skills": ["Go", "Raft"],
            "metric": "50,000 ops/sec",
        }
    ])
    fact_id = approved[0]["id"]

    # 2. Verify fact is present in load_bases() catalog
    bases = load_bases(cfg)
    fact_ids_in_catalog = {f.id for f in bases.merged}
    assert fact_id in fact_ids_in_catalog
    assert bases.ticked.get(fact_id) is True

    # 3. Verify usable_facts for writing pipeline includes this fact
    tailor_mock = MagicMock()
    tailor_mock.bases = bases
    writing_facts = usable_facts(tailor_mock)
    assert fact_id in writing_facts
    assert writing_facts[fact_id].text == "Engineered distributed caching layer in Go achieving 50,000 ops/sec."
