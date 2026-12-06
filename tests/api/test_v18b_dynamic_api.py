"""v18b API: dynamic tailoring through /api/jobs/{id}/tailor, compare, evidence gaps, dynamic-support and Settings > Tailoring."""

from __future__ import annotations

import dataclasses
import shutil
import sqlite3
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from jobhunt.api import routes_tailor
from jobhunt.config import Config
from jobhunt.tailoring import service as tailor_service
from jobhunt.tailoring.engine import Tailor
from tests import synthetic_persona as persona
from tests.test_v18b_dynamic import ItemCompiler, fake_fill  # noqa: F401  (autouse fixture)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture()
def dyn_client(make_client, api_config: Config, db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN001, ANN201
    config = persona.install(db, api_config, tmp_path)
    config = dataclasses.replace(config, database_path=str(api_config.database_file),
                                 migrations_dir=str(api_config.migrations_directory))
    shutil.copy(PROJECT_ROOT / "config.yaml", tmp_path / "config.yaml")
    jobs = persona.add_jobs(db)

    def fake_make_tailor(connection: sqlite3.Connection, cfg: Config, *, use_llm: bool = True):  # noqa: ANN202
        return Tailor(connection, cfg, ItemCompiler(), None), None

    monkeypatch.setattr(routes_tailor, "make_tailor", fake_make_tailor)
    monkeypatch.setattr(tailor_service, "make_tailor", fake_make_tailor)
    client = make_client(config)
    client.job_ids = jobs                       # type: ignore[attr-defined]
    client.tmp = tmp_path                       # type: ignore[attr-defined]
    return client


def test_tailor_with_mode_dynamic_returns_the_selection_and_stores_it(dyn_client: TestClient) -> None:
    job = dyn_client.job_ids[0]                 # type: ignore[attr-defined]
    response = dyn_client.post(f"/api/jobs/{job}/tailor", json={"use_llm": False, "mode": "dynamic"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok" and body["pages"] == 1 and body["validation"]["ok"]
    assert body["info"]["engine"] == "dynamic"
    entries = body["info"]["dynamic"]["entries"]
    assert entries and all(f["reason"] for e in entries for f in e["facts"])
    assert body["has_tex"] and body["has_pdf"]


def test_locks_and_excludes_travel_through_the_api(dyn_client: TestClient) -> None:
    job = dyn_client.job_ids[0]                 # type: ignore[attr-defined]
    first = dyn_client.post(f"/api/jobs/{job}/tailor", json={"use_llm": False, "mode": "dynamic"}).json()
    shown = [f["fact_id"] for e in first["info"]["dynamic"]["entries"] for f in e["facts"]]
    alternative = first["info"]["dynamic"]["alternatives"][0]["fact_id"]
    again = dyn_client.post(f"/api/jobs/{job}/tailor", json={
        "use_llm": False, "mode": "dynamic", "locks": [alternative], "excludes": [shown[0]], "force": True}).json()
    shown_again = {f["fact_id"] for e in again["info"]["dynamic"]["entries"] for f in e["facts"]}
    assert alternative in shown_again and shown[0] not in shown_again
    assert again["info"]["dynamic"]["locks"] == [alternative] and again["info"]["dynamic"]["excludes"] == [shown[0]]


def test_unknown_mode_is_rejected(dyn_client: TestClient) -> None:
    job = dyn_client.job_ids[0]                 # type: ignore[attr-defined]
    assert dyn_client.post(f"/api/jobs/{job}/tailor", json={"mode": "wild"}).status_code == 422


def test_dynamic_support_lists_each_base_with_reasons(dyn_client: TestClient) -> None:
    body = dyn_client.get("/api/tailoring/dynamic-support").json()
    assert body["mode"] == "classic"
    assert body["bases"][0]["base"] == "ai" and body["bases"][0]["dynamic_ready"] is True and body["bases"][0]["reasons"] == []


def test_unsupported_base_is_reported_and_tailor_says_why(dyn_client: TestClient) -> None:
    path = dyn_client.tmp / "resumes" / "resume_ai.tex"          # type: ignore[attr-defined]
    path.write_text((PROJECT_ROOT / "tests/fixtures/resumes/fixture_moderncv.tex").read_text(encoding="utf-8"), encoding="utf-8")
    support = dyn_client.get("/api/tailoring/dynamic-support").json()["bases"][0]
    assert support["dynamic_ready"] is False and support["reasons"]
    job = dyn_client.job_ids[0]                 # type: ignore[attr-defined]
    response = dyn_client.post(f"/api/jobs/{job}/tailor", json={"use_llm": False, "mode": "dynamic"})
    assert response.status_code == 422 and "Dynamic tailoring is not available" in response.json()["detail"]


def test_evidence_gaps_endpoint_explains_the_rule(dyn_client: TestClient) -> None:
    job = dyn_client.job_ids[3]                 # type: ignore[attr-defined]
    body = dyn_client.get(f"/api/jobs/{job}/evidence-gaps").json()
    assert body["ready"] is True and "will not claim" in body["note"]
    assert body["gaps"] and {"term", "weight", "in_title", "evidence_in_pool"} <= set(body["gaps"][0])
    assert dyn_client.get("/api/jobs/999999/evidence-gaps").status_code == 404


def test_compare_builds_both_sides_without_storing_anything(dyn_client: TestClient, db: sqlite3.Connection) -> None:
    job = dyn_client.job_ids[0]                 # type: ignore[attr-defined]
    before = db.execute("SELECT COUNT(*) FROM tailored_resumes").fetchone()[0]
    body = dyn_client.post(f"/api/jobs/{job}/tailor/compare", json={}).json()
    assert {"classic", "dynamic"} <= set(body)
    assert body["dynamic"]["validator_ok"] and body["dynamic"]["pages"] == 1 and body["dynamic"]["pdf"]
    assert body["classic"]["engine"] == "classic" and "status" in body["classic"]
    assert db.execute("SELECT COUNT(*) FROM tailored_resumes").fetchone()[0] == before
    pdf = dyn_client.get(body["dynamic"]["pdf"])
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert dyn_client.get(f"/api/tailoring/compare/{job}/classic/pdf").status_code in {200, 404}


# --- Settings > Tailoring ------------------------------------------------------------------------------------------------


def test_tailoring_settings_read_and_write(dyn_client: TestClient) -> None:
    view = dyn_client.get("/api/settings/tailoring").json()
    assert view["mode"] == "classic" and view["dynamic"]["max_projects"] == 5
    assert view["support"][0]["dynamic_ready"] is True
    saved = dyn_client.put("/api/settings/tailoring", json={
        "mode": "dynamic", "dynamic": {"max_projects": 4, "ordering": "reverse_chronological", "section_order": "projects_first",
                                       "plan_boost": 0.2, "weights": {"terms": 0.5}}}).json()
    assert saved["status"] == "ok" and saved["mode"] == "dynamic" and saved["dynamic"]["max_projects"] == 4
    assert saved["dynamic"]["weights"]["terms"] == 0.5 and saved["dynamic"]["weights"]["recency"] > 0
    stored = yaml.safe_load((dyn_client.tmp / "data" / "settings.yaml").read_text(encoding="utf-8"))      # type: ignore[attr-defined]
    assert stored["tailoring"]["mode"] == "dynamic" and stored["tailoring"]["dynamic"]["ordering"] == "reverse_chronological"
    assert dyn_client.get("/api/settings/tailoring").json()["dynamic"]["section_order"] == "projects_first"


@pytest.mark.parametrize("payload", [
    {"mode": "turbo"},
    {"dynamic": {"min_projects": 6, "max_projects": 3}},
    {"dynamic": {"ordering": "random"}},
    {"dynamic": {"section_order": "alphabetical"}},
    {"dynamic": {"weights": {"magic": 1.0}}},
    {"dynamic": {"weights": {"terms": -1.0}}},
    {"dynamic": {"plan_boost": 3}},
    {"dynamic": {"min_bullets_per_entry": 5, "max_bullets_per_entry": 2}},
    {"strength_low_below": 0.9, "strength_high_from": 0.2},
    {"unknown": 1},
])
def test_invalid_tailoring_settings_are_rejected(dyn_client: TestClient, payload: dict) -> None:
    assert dyn_client.put("/api/settings/tailoring", json=payload).status_code == 422


def test_resume_detail_carries_the_engine_and_the_stored_selection(dyn_client: TestClient) -> None:
    job = dyn_client.job_ids[0]                 # type: ignore[attr-defined]
    stored = dyn_client.post(f"/api/jobs/{job}/tailor", json={"use_llm": False, "mode": "dynamic"}).json()
    resume_id = stored["id"]
    detail = dyn_client.get(f"/api/resumes/{resume_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["engine"] == "dynamic"
    assert body["dynamic"]["entries"] and body["dynamic"]["fill"] > 0
    assert all(fact["reason"] for entry in body["dynamic"]["entries"] for fact in entry["facts"])


# --- the fresh-profile default (only ever after the evaluation gate; never for an existing profile) -----------------------------


def _fresh_default_on(client: TestClient) -> None:
    config = client.app.state.config                                    # type: ignore[attr-defined]
    client.app.state.config = dataclasses.replace(                     # type: ignore[attr-defined]
        config, tailoring=dataclasses.replace(config.tailoring, fresh_profile_mode="dynamic"))


def _mode(client: TestClient) -> str:
    return client.get("/api/settings/tailoring").json()["mode"]


def test_the_shipped_default_follows_the_evaluation_gate_and_can_be_opted_out(dyn_client: TestClient) -> None:
    shipped = yaml.safe_load((PROJECT_ROOT / "config.yaml").read_text(encoding="utf-8"))["tailoring"]
    assert shipped["mode"] == "classic"                                 # an existing or unconfigured profile stays classic
    assert shipped["fresh_profile_mode"] == "dynamic"                   # the gate passed (data/eval/v18b_report.md)
    config = dyn_client.app.state.config                                # type: ignore[attr-defined]
    dyn_client.app.state.config = dataclasses.replace(                  # type: ignore[attr-defined]
        config, tailoring=dataclasses.replace(config.tailoring, fresh_profile_mode="classic"))
    assert dyn_client.post("/api/setup/complete").status_code == 200
    assert _mode(dyn_client) == "classic"                               # opted out: nothing changes


def test_a_fresh_profile_starts_in_dynamic_when_the_gate_passed_and_a_base_supports_it(dyn_client: TestClient) -> None:
    _fresh_default_on(dyn_client)
    assert dyn_client.post("/api/setup/complete").status_code == 200
    assert _mode(dyn_client) == "dynamic"
    saved = yaml.safe_load((dyn_client.tmp / "data" / "settings.yaml").read_text(encoding="utf-8"))    # type: ignore[attr-defined]
    assert saved["tailoring"]["mode"] == "dynamic"


def test_an_explicit_choice_is_never_overridden(dyn_client: TestClient) -> None:
    _fresh_default_on(dyn_client)
    assert dyn_client.put("/api/settings/tailoring", json={"mode": "classic"}).status_code == 200
    dyn_client.post("/api/setup/complete")
    assert _mode(dyn_client) == "classic"


def test_an_existing_profile_is_never_switched(dyn_client: TestClient, db: sqlite3.Connection) -> None:
    from jobhunt.settings.setup_state import set_setup_state

    _fresh_default_on(dyn_client)
    set_setup_state(db, completed=True, step="done")                    # setup was finished long ago
    dyn_client.post("/api/setup/complete")
    assert _mode(dyn_client) == "classic"


def test_a_profile_that_already_tailored_resumes_is_never_switched(dyn_client: TestClient) -> None:
    _fresh_default_on(dyn_client)
    job = dyn_client.job_ids[0]                                         # type: ignore[attr-defined]
    assert dyn_client.post(f"/api/jobs/{job}/tailor", json={"use_llm": False, "mode": "classic"}).status_code == 200
    dyn_client.post("/api/setup/complete")
    assert _mode(dyn_client) == "classic"
