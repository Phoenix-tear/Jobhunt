"""v18b phase 0: the "unrecognised term" check of the project-fact validator."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.projects.models import CandidateFact
from jobhunt.projects.validator import (
    UNRECOGNISED_TERM_WARNING,
    ProjectFactValidator,
    find_unrecognised_terms,
)

WRITEUP = (
    "Engineered a distributed in-memory LRU cache in Go using Raft consensus. Built gRPC streaming endpoints with "
    "Protobuf, low latency reads, 50,000 ops/sec p99. Used Node.js and PostgreSQL with Docker Compose on AWS."
)
STACK = ["Go", "Raft", "gRPC", "Docker"]


def terms(text: str, writeup: str = WRITEUP, stack: list[str] | None = None) -> list[str]:
    return find_unrecognised_terms([text], writeup, STACK if stack is None else stack)


@pytest.mark.parametrize("text, expected", [
    ("Built a cache with Redis behind the service.", ["Redis"]),                      # invented product
    ("Deployed the service on Kubernetes.", ["Kubernetes"]),
    ("Built a FastAPI service for the cache.", ["FastAPI"]),                          # CamelCase
    ("Built a LangChain wrapper around the cache.", ["LangChain"]),
    ("Stored blobs in S3 behind the cache.", ["S3"]),                                 # digits
    ("Ran the cache on k8s.", ["k8s"]),
    ("Wrote a scikit-learn model for eviction.", ["scikit-learn"]),                   # hyphen inside a word
    ("Added a Vue.js dashboard for the cache.", ["Vue.js"]),                          # dot inside a word
    ("Cached results in GCP buckets.", ["GCP"]),                                      # acronym
    ("Exposed the cache over REST.", ["REST"]),
    ("Ran the cache beside Terraform scripts.", ["Terraform"]),                       # capitalised mid-sentence
])
def test_invented_tool_names_are_reported(text: str, expected: list[str]) -> None:
    assert terms(text) == expected


@pytest.mark.parametrize("text", [
    "Built an LRU cache in Go using Raft consensus.",
    "Built gRPC streaming endpoints with Protobuf.",
    "Used Node and Postgres with Docker Compose on AWS.",              # aliases of write-up terms
    "Used Node.js and PostgreSQL on AWS.",
    "Reduced p99 latency to sub-2ms under load.",                      # percentile tokens are not tools
    "Built low-latency reads for the cache.",                          # hyphen vs space in the write-up
    "Built the distributed in-memory cache.",
    "Designed a real-time cache.",                                     # ordinary English compound
    "Engineered the cache. Then Monitored the Cluster closely.",       # ordinary capitalised words
    "Scaled the Raft cluster to 5 nodes.",
])
def test_legitimate_sentences_have_no_warning(text: str) -> None:
    assert terms(text) == []


def test_term_from_stack_field_counts_as_present() -> None:
    assert terms("Built a Kafka consumer for the cache.", stack=["Go", "Kafka"]) == []
    assert terms("Built a Kafka consumer for the cache.", stack=["Go"]) == ["Kafka"]


def test_each_term_is_reported_once_and_in_order() -> None:
    assert terms("Built Redis and Redis again, then Kubernetes, then Redis.") == ["Redis", "Kubernetes"]


def test_first_word_of_a_sentence_is_not_treated_as_a_name() -> None:
    assert terms("Optimised the cache and measured results.") == []
    assert terms("Cache hits were measured. Results improved.") == []


def test_possessive_forms_are_matched() -> None:
    assert find_unrecognised_terms(["Built the Raft's log."], "A Raft log.", []) == []


def test_warning_text_and_flags_on_validated_candidate() -> None:
    candidate = CandidateFact(
        text="Built a Go cache backed by Redis.",
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go",
    )
    result = ProjectFactValidator().validate(candidate, WRITEUP, STACK)
    assert result.valid, result.problems                       # a warning is not a rejection
    assert result.warnings == [UNRECOGNISED_TERM_WARNING.format(term="Redis")]
    assert result.warnings == ["term not found in your write-up: Redis, check it"]
    assert result.unrecognised_terms == ["Redis"]
    payload = result.to_dict()
    assert payload["has_warnings"] is True
    assert payload["warnings"] == result.warnings


def test_clean_candidate_has_no_warning() -> None:
    candidate = CandidateFact(
        text="Engineered a distributed LRU cache in Go using Raft consensus.",
        skills=["Go", "Raft"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go using Raft consensus",
    )
    result = ProjectFactValidator().validate(candidate, WRITEUP, STACK)
    assert result.valid and result.warnings == [] and result.to_dict()["has_warnings"] is False


def test_variants_are_checked_too() -> None:
    candidate = CandidateFact(
        text="Engineered a distributed LRU cache in Go using Raft consensus.",
        skills=["Go"],
        evidence_quote="Engineered a distributed in-memory LRU cache in Go using Raft consensus",
        variants=["Built an LRU cache in Go and shipped it to Heroku."],
    )
    result = ProjectFactValidator().validate(candidate, WRITEUP, STACK)
    assert result.unrecognised_terms == ["Heroku"]


from tests.test_v18a_projects import test_env  # noqa: E402,F401  (reuse the v18a throwaway-environment fixture)


# --- the server-side guard behind "Approve all valid" ------------------------------------------------------------


def test_approve_all_skips_candidates_with_warnings(test_env) -> None:  # noqa: F811
    app = create_app(test_env["config"], migrate=False)
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    headers = {"x-jobhunt-token": app.state.csrf_token}
    created = client.post("/api/projects", json={
        "title": "Cache", "stack": STACK, "detail_text": WRITEUP,
    }, headers=headers)
    assert created.status_code == 200, created.text
    project_id = created.json()["project"]["id"]
    good = {"text": "Engineered a distributed LRU cache in Go using Raft consensus.", "skills": ["Go"],
            "evidence_quote": "Engineered a distributed in-memory LRU cache in Go using Raft consensus",
            "style_tags": ["systems"], "variants": []}
    warned = {"text": "Built a Go cache backed by Redis.", "skills": ["Go"],
              "evidence_quote": "Engineered a distributed in-memory LRU cache in Go", "style_tags": [], "variants": []}
    bulk = client.post(f"/api/projects/{project_id}/approve-facts",
                       json={"candidates": [good, warned], "mode": "approve_all"}, headers=headers)
    assert bulk.status_code == 200, bulk.text
    body = bulk.json()
    assert body["approved_count"] == 1
    assert body["skipped_count"] == 1
    assert "Redis" in body["skipped"][0]["warnings"][0]
    # the user approving the warned one by hand (single mode) still works: it is their informed decision
    single = client.post(f"/api/projects/{project_id}/approve-facts",
                         json={"candidates": [warned], "mode": "single"}, headers=headers)
    assert single.status_code == 200 and single.json()["approved_count"] == 1
