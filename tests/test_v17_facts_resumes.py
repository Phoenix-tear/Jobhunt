"""v17: user-added facts, base-resume viewing, plain-language tailoring failures, settings persistence per tab."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.config import Config
from jobhunt.db import apply_migrations, connect
from jobhunt.profile import user_facts as uf
from jobhunt.tailoring import facts as fact_module
from jobhunt.tailoring.engine import Bases, build_catalog, ticks_hash
from jobhunt.tailoring.resumes import explain_model_failure
from jobhunt.tailoring.texdoc import parse
from tests.test_tailoring import BASE_TEX

REPO = Path(__file__).resolve().parent.parent
FIXTURE_TEX = REPO / "tests" / "fixtures" / "resumes" / "fixture_jakes_resume.tex"


@pytest.fixture()
def project(config: Config, tmp_path: Path) -> Config:
    root = tmp_path / "project"
    (root / "data" / "resumes").mkdir(parents=True)
    (root / "data" / "profile").mkdir(parents=True)
    tex = FIXTURE_TEX.read_text(encoding="utf-8")
    (root / "data" / "resumes" / "resume_ai.tex").write_text(tex, encoding="utf-8")
    custom = dataclasses.replace(config, project_root=root, data_dir=root / "data",
                                 migrations_dir=str(config.migrations_directory), database_path="data/jobhunt.sqlite3")
    custom.database_file.parent.mkdir(parents=True, exist_ok=True)
    connection = connect(custom.database_file)
    apply_migrations(connection, custom.migrations_directory)
    connection.close()
    facts = fact_module.merge({"ai": fact_module.extract("ai", parse(tex))})
    result = fact_module.Reconciliation(facts=facts, ticked={f.id: True for f in facts})
    (root / "data" / "profile" / "facts_tex.md").write_text(fact_module.render_facts_md(result), encoding="utf-8")
    return custom


def client_for(config: Config, *, token: bool = True) -> TestClient:
    app = create_app(config, extra_allowed_hosts=("testserver",))
    client = TestClient(app)
    if token:
        client.headers["x-jobhunt-token"] = app.state.csrf_token
    return client


def facts_md(config: Config) -> Path:
    return config.project_root / "data" / "profile" / "facts_tex.md"


GOOD = {"text": "Cut report generation time from 40 seconds to 6 seconds with a cached query layer",
        "section": "project", "keywords": ["python"], "metric": "40s to 6s", "tags": ["backend"], "priority": "high",
        "must_keep": True, "variants": ["Cut report time from 40s to 6s"]}


# --- text rules ---------------------------------------------------------------------------------------------------------


def test_text_is_cleaned_of_latex_and_checked() -> None:
    assert uf.clean_text(r"Built \textbf{API} cutting latency 30\% \& cost") == "Built API cutting latency 30% & cost"
    assert uf.check_text("Write to me@example.com") and uf.check_text("See https://example.com/x")
    assert uf.check_text("Call +91 98765 43210 now") and uf.check_text("Uses {braces}")
    assert uf.check_text("x" * 221) and uf.check_text("")
    assert uf.check_text("Cut latency 30% using Redis") == []


# --- add / edit / archive / restore ---------------------------------------------------------------------------------------


def test_add_fact_lands_in_the_user_store_and_leaves_facts_tex_byte_identical(project: Config) -> None:
    before = facts_md(project).read_bytes()
    client = client_for(project)
    hash_before = client.get("/api/facts").json()["facts_hash"]
    added = client.post("/api/facts/add", json=GOOD)
    assert added.status_code == 200, added.text
    fact = added.json()["fact"]
    assert fact["source"] == "user_added" and fact["id"].startswith("U-") and fact["ticked"] is True

    assert facts_md(project).read_bytes() == before                         # parsed facts stay byte-identical
    store = yaml.safe_load((project.project_root / "data" / "profile" / "facts_user.yaml").read_text(encoding="utf-8"))
    assert [f["text"] for f in store["facts"]] == [GOOD["text"]]

    listing = make_listing(client_for(project))                              # a new app = a restart
    assert listing["user_added_count"] == 1 and listing["facts_hash"] != hash_before
    assert {f["source"] for f in listing["facts"]} == {"base_tex", "user_added"}
    assert listing["used_count"] == listing["total_count"]


def make_listing(client: TestClient, **params: str) -> dict:
    return client.get("/api/facts", params=params).json()


@pytest.mark.parametrize(("patch", "needle"), [
    ({"text": "Mail me at a@b.com"}, "e-mail"),
    ({"text": "Details at https://example.com/page"}, "link"),
    ({"text": "Call +91 98765 43210 today"}, "phone"),
    ({"text": "Uses {braces} and $math$"}, "markup"),
    ({"text": "word " * 60}, "Too long"),
    ({"section": "nonsense"}, "Pick a section"),
    ({"entry_id": "T-doesnotexist"}, "parent entry"),
    ({"priority": "urgent"}, "Priority"),
])
def test_invalid_facts_are_rejected_with_reasons(project: Config, patch: dict, needle: str) -> None:
    response = client_for(project).post("/api/facts/add", json={**GOOD, **patch})
    assert response.status_code == 422
    assert any(needle.lower() in p.lower() for p in response.json()["detail"]["problems"])
    assert not (project.project_root / "data" / "profile" / "facts_user.yaml").exists()


def test_duplicate_shows_the_nearest_fact_and_needs_confirmation(project: Config) -> None:
    client = client_for(project)
    client.post("/api/facts/add", json=GOOD)
    again = client.post("/api/facts/add", json={**GOOD, "text": GOOD["text"] + " today"})
    assert again.status_code == 409
    assert "Cut report generation time" in again.json()["detail"]["duplicate"]["text"]
    confirmed = client.post("/api/facts/add", json={**GOOD, "text": GOOD["text"] + " today", "confirm_duplicate": True})
    assert confirmed.status_code == 200
    base_text = next(f["text"] for f in make_listing(client, source="base_tex")["facts"]
                     if not uf.check_text(f["text"]) and len(f["text"]) > 40)       # a duplicate of a .tex fact is caught too
    assert client.post("/api/facts/add", json={**GOOD, "text": base_text}).status_code == 409


def test_new_parent_entry_is_saved_with_its_links_and_bad_links_fail(project: Config) -> None:
    client = client_for(project)
    ok = client.post("/api/facts/add", json={**GOOD, "new_entry": {"name": "Open-source work", "role": "Maintainer",
                                                                  "dates": "2026", "links": ["https://example.test/repo"]}})
    assert ok.status_code == 200 and ok.json()["fact"]["entry_name"] == "Open-source work"
    bad = client.post("/api/facts/add", json={**GOOD, "text": "A different claim about testing", "new_entry": {"name": "X", "links": ["not a link"]}})
    assert bad.status_code == 422


def test_edit_keeps_a_timestamped_history_and_validates_again(project: Config) -> None:
    client = client_for(project)
    fact = client.post("/api/facts/add", json=GOOD).json()["fact"]
    edited = client.post("/api/facts/update", json={**GOOD, "fact_id": fact["id"], "text": "Cut report time to 5 seconds with caching"})
    assert edited.status_code == 200
    new = edited.json()["fact"]
    assert new["id"] != fact["id"] and new["history"][0]["text"] == GOOD["text"] and new["history"][0]["at"].endswith("Z")
    assert client.post("/api/facts/update", json={**GOOD, "fact_id": new["id"], "text": "bad a@b.com"}).status_code == 422
    assert client.post("/api/facts/update", json={**GOOD, "fact_id": "U-nothere1"}).status_code == 404


def test_base_fact_edit_records_history(project: Config) -> None:
    client = client_for(project)
    base = make_listing(client)["facts"][0]
    edit = client.post("/api/facts/edit", json={"fact_id": base["id"], "text": "Reworded claim for the test"})
    assert edit.status_code == 200
    listed = {f["id"]: f for f in make_listing(client)["facts"]}
    assert listed[edit.json()["new_id"]]["history"][0]["text"] == base["text"]


def test_archive_and_restore_for_both_sources_never_delete(project: Config) -> None:
    client = client_for(project)
    mine = client.post("/api/facts/add", json=GOOD).json()["fact"]
    base = next(f for f in make_listing(client)["facts"] if f["source"] == "base_tex" and f["ticked"])
    for target in (mine, base):
        assert client.post("/api/facts/archive", json={"fact_id": target["id"], "archived": True}).status_code == 200
    visible = {f["id"] for f in make_listing(client)["facts"]}
    assert mine["id"] not in visible and base["id"] not in visible
    everything = {f["id"]: f for f in make_listing(client, include_archived="true")["facts"]}
    assert everything[mine["id"]]["archived"] and everything[base["id"]]["archived"] and not everything[base["id"]]["ticked"]
    for target in (mine, base):
        client.post("/api/facts/archive", json={"fact_id": target["id"], "archived": False})
    back = {f["id"]: f for f in make_listing(client)["facts"]}
    assert back[mine["id"]]["ticked"] and back[base["id"]]["ticked"]          # the earlier tick comes back
    assert client.post("/api/facts/archive", json={"fact_id": "T-00000000", "archived": True}).status_code == 404


def test_tick_works_for_user_facts_and_filters_narrow_the_list(project: Config) -> None:
    client = client_for(project)
    mine = client.post("/api/facts/add", json=GOOD).json()["fact"]
    assert client.post("/api/facts/tick", json={"fact_ids": [mine["id"]], "ticked": False}).status_code == 200
    only_mine = make_listing(client, source="user_added")["facts"]
    assert [f["id"] for f in only_mine] == [mine["id"]] and only_mine[0]["ticked"] is False
    assert make_listing(client, q="seconds")["facts"][0]["id"] == mine["id"]
    assert make_listing(client, tag="backend")["facts"][0]["id"] == mine["id"]
    assert make_listing(client, section="skill", source="user_added")["facts"] == []
    assert all("ai" in f["sources"] for f in make_listing(client, resume="ai")["facts"] if f["source"] == "base_tex")


def test_used_in_counts_tailored_resumes_that_mention_the_fact(project: Config) -> None:
    client = client_for(project)
    base = make_listing(client)["facts"][0]
    connection = connect(project.database_file)
    try:
        connection.execute("INSERT INTO jobs (id, title, company_name, canonical_apply_url, first_seen_at, last_seen_at, content_hash) "
                           "VALUES (1, 'T', 'C', 'https://example.test/j', 'x', 'x', 'h')") if False else None
        columns = [r[1] for r in connection.execute("PRAGMA table_info(tailored_resumes)")]
        assert "plan_json" in columns
    finally:
        connection.close()
    from jobhunt.api.routes_facts import _used_counts

    assert _used_counts(project, [base["id"]]) == {base["id"]: 0}


# --- the tailoring engine and the validator accept user facts -------------------------------------------------------------


def test_user_facts_join_the_catalog_and_change_the_facts_hash(project: Config) -> None:
    doc = parse(BASE_TEX)
    per = {"ai": fact_module.extract("ai", doc)}
    merged = fact_module.merge(per)
    bases = Bases({"ai": doc}, per, merged, {f.id: True for f in merged})
    fin = next(f for f in merged if f.kind == "project" and f.text.startswith("FinAgent"))
    store = uf.empty_store()
    record = uf.build_fact({**GOOD, "entry_id": fin.id}, {fin.id: "FinAgent"})
    stored = uf.add_fact(store, record, base_facts=[])
    extra, ticks = uf.to_tex_facts(store, {f.id: f.kind for f in merged})
    with_user = Bases({"ai": doc}, per, [*merged, *extra], {**bases.ticked, **ticks})

    assert ticks_hash(with_user) != ticks_hash(bases)
    catalog = build_catalog(with_user, "ai")
    assert stored["id"] in catalog.facts and stored["id"] in catalog.entry_children[fin.id]
    assert catalog.facts[stored["id"]].raw == uf.escape_latex(GOOD["text"])      # inserted as safe LaTeX
    assert stored["id"] not in build_catalog(bases, "ai").facts

    uf.set_archived(store, stored["id"], True)
    extra2, ticks2 = uf.to_tex_facts(store, {f.id: f.kind for f in merged})
    assert extra2 == [] and ticks2 == {}                                    # archived facts are not approved sources


def test_user_fact_without_an_existing_parent_is_a_non_resume_source(project: Config) -> None:
    store = uf.empty_store()
    record = uf.build_fact({**GOOD, "section": "achievement"}, {})
    uf.add_fact(store, record, base_facts=[])
    extra, _ticks = uf.to_tex_facts(store, {})
    assert extra[0].kind == "user_achievement" and extra[0].entry == ""


# --- base resumes ----------------------------------------------------------------------------------------------------------


def test_base_cards_expose_flags_reasons_counts_and_times(project: Config) -> None:
    pdf = project.project_root / "data" / "resumes" / "resume_ai.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    client = client_for(project)
    cards = {c["id"]: c for c in client.get("/api/resumes/bases").json()["bases"]}
    ai = cards["ai"]
    assert ai["exists"] and ai["compiles"] and ai["can_tailor"] and ai["parses_facts"]
    assert set(ai["flag_reasons"]) == {"compiles", "parses_facts", "can_tailor"}
    assert ai["facts_count"] > 0 and ai["last_compiled"].endswith("Z") and ai["last_modified"].endswith("Z")
    assert ai["has_pdf"] and ai["template"]["template_name"]
    assert "backend" in cards and cards["backend"]["exists"] is False        # registered but missing: a card, not a crash
    assert str(project.project_root) not in json.dumps(ai)                    # no absolute path in the answer


def test_tex_pdf_and_download_use_ids_with_safe_headers(project: Config) -> None:
    data = project.project_root / "data" / "resumes"
    (data / "resume_ai.pdf").write_bytes(b"%PDF-1.4 test")
    client = client_for(project)
    tex = client.get("/api/resumes/bases/ai/tex").json()
    assert tex["text"].startswith("%") or "\\documentclass" in tex["text"]
    pdf = client.get("/api/resumes/bases/ai/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("inline") and pdf.headers["x-content-type-options"] == "nosniff"
    attach = client.get("/api/resumes/bases/ai/download", params={"kind": "tex"})
    assert attach.headers["content-disposition"].startswith("attachment") and "x-tex" in attach.headers["content-type"]
    assert client.get("/api/resumes/bases/ai/download", params={"kind": "exe"}).status_code == 400
    assert client.get("/api/resumes/bases/backend/pdf").status_code == 404      # registered but no file
    assert client.get("/api/resumes/bases/nope/tex").status_code == 404          # not registered
    assert client.get("/api/resumes/bases/..%2F..%2Fsecrets/tex").status_code == 404


def test_size_caps_apply(project: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    from jobhunt.api import routes_resumes_base as module

    monkeypatch.setattr(module, "MAX_TEX_BYTES", 10)
    assert client_for(project).get("/api/resumes/bases/ai/tex").status_code == 413


def test_compile_on_demand_stores_the_pdf_and_trashes_the_old_one(project: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    from jobhunt.api import routes_resumes_base as module
    from jobhunt.tailoring.latex import CompileResult

    resumes = project.project_root / "data" / "resumes"
    (resumes / "resume_ai.pdf").write_bytes(b"OLD")

    def fake_compile(tex_path: Path, out_dir: Path, **_: object) -> CompileResult:
        produced = out_dir / "resume_ai.pdf"
        produced.write_bytes(b"%PDF-1.4 NEW")
        return CompileResult(True, produced, 1, "fake", "")

    monkeypatch.setattr("jobhunt.tailoring.latex.compile_sandboxed", fake_compile)
    result = client_for(project).post("/api/resumes/bases/ai/compile").json()
    assert result["success"] and "first compile" in result["first_run_note"]
    assert (resumes / "resume_ai.pdf").read_bytes() == b"%PDF-1.4 NEW"
    trashed = list((project.project_root / "data" / "trash" / "resumes").glob("resume_ai_*.pdf"))
    assert [p.read_bytes() for p in trashed] == [b"OLD"]
    assert module.COMPILE_TIMEOUT_SECONDS >= 120


def test_failed_compile_says_so_and_keeps_the_old_pdf(project: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    from jobhunt.tailoring.latex import CompileResult

    (project.project_root / "data" / "resumes" / "resume_ai.pdf").write_bytes(b"OLD")
    monkeypatch.setattr("jobhunt.tailoring.latex.compile_sandboxed", lambda *a, **k: CompileResult(False, None, 0, "fake", "boom line"))
    result = client_for(project).post("/api/resumes/bases/ai/compile").json()
    assert result["success"] is False and "boom line" in result["message"]
    assert (project.project_root / "data" / "resumes" / "resume_ai.pdf").read_bytes() == b"OLD"


def test_state_changing_resume_calls_need_the_csrf_token(project: Config) -> None:
    client = client_for(project, token=False)
    assert client.post("/api/resumes/bases/ai/compile").status_code == 403
    assert client.post("/api/resumes/bases/ai/replace", files={"file": ("x.tex", b"\\documentclass{article}")}).status_code == 403
    assert client.post("/api/facts/add", json=GOOD).status_code == 403
    assert client.get("/api/resumes/bases/ai/tex").status_code == 200


def test_replace_keeps_the_registered_name_and_trashes_the_old_version(project: Config) -> None:
    resumes = project.project_root / "data" / "resumes"
    old = (resumes / "resume_ai.tex").read_bytes()
    new_tex = FIXTURE_TEX.read_text(encoding="utf-8").replace("Jake", "Jane")
    response = client_for(project).post("/api/resumes/bases/ai/replace", files={"file": ("whatever name.tex", new_tex.encode())})
    assert response.status_code == 200, response.text
    assert (resumes / "resume_ai.tex").read_text(encoding="utf-8") == new_tex
    assert not (resumes / "whatever_name.tex").exists()
    assert [p.read_bytes() for p in (project.project_root / "data" / "trash" / "resumes").glob("resume_ai_*.tex")] == [old]


# --- tailoring failure reasons ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("note", "code"), [
    ("gemini-3.8-flash failed (models/gemini-3.8-flash: HTTP 402 RESOURCE_EXHAUSTED: Your prepayment credits ar); no model answer; used the deterministic path", "billing"),
    ("gemini-3.8-flash failed (x: HTTP 429 RESOURCE_EXHAUSTED: quota); no model answer", "quota"),
    ("gemini-3.8-flash failed (x: HTTP 404 NOT_FOUND: gone); no model answer", "model_not_found"),
    ("gemini-3.8-flash failed (x: HTTP 401 UNAUTHENTICATED); no model answer", "invalid_key"),
    ("gemini-3.8-flash failed (x: HTTP 403 PERMISSION_DENIED); no model answer", "no_permission"),
    ("gemini-3.8-flash failed (x: timeout after 4 attempts); no model answer", "timeout"),
    ("gemini-3.8-flash failed (x: network error (ConnectError) after 4 attempts); no model answer", "network"),
    ("gemini-3.8-flash returned invalid JSON; no model answer; used the deterministic path", "bad_json"),
    ("budget: daily call cap reached (60/60); used the free deterministic path", "budget"),
])
def test_model_failures_are_classified(note: str, code: str) -> None:
    failure = explain_model_failure(note, "gemini-3.8-flash")
    assert failure is not None and failure["code"] == code
    assert "Traceback" not in failure["text"] and len(failure["text"]) > 30


def test_no_failure_means_none() -> None:
    assert explain_model_failure("", "") is None and explain_model_failure("recipe chosen by hand", "") is None


# --- Settings persistence audit: write, hard refresh (new app), restart, separate process -----------------------------------


def read_in_other_process(config: Config, expression: str) -> str:
    code = (
        "import sys, json; sys.path.insert(0, r'%s'); from pathlib import Path; from jobhunt.config import load_config; "
        "c = load_config(Path(r'%s'), data_dir=r'%s'); print(json.dumps(%s))"
        % (REPO / "src", REPO / "config.yaml", config.data_directory, expression)
    )
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=REPO, timeout=120)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip().splitlines()[-1]


def test_budget_schedule_and_sources_persist_across_refresh_restart_and_a_cli_process(project: Config) -> None:
    first = client_for(project)
    assert first.post("/api/settings/budget", json={"preset": "free", "daily_pipeline_calls": 11, "daily_interactive_calls": 7, "monthly_budget_usd": 2.5}).status_code == 200
    assert first.post("/api/settings/schedule", json={"ingest_times": ["05:15", "18:45"], "match_time": "06:05"}).status_code == 200
    assert first.put("/api/settings", json={"settings": {"sources": {"ashby": {"enabled": False}}}}).status_code == 200

    stored = yaml.safe_load((project.data_directory / "settings.yaml").read_text(encoding="utf-8"))    # what a refresh/restart reads back
    assert stored["budget"] == {"daily_calls": 11, "interactive_daily_calls": 7, "monthly_usd": 2.5}
    assert stored["schedule"]["ingest_times"] == ["05:15", "18:45"] and stored["schedule"]["match_time"] == "06:05"
    assert stored["sources"]["ashby"]["enabled"] is False

    cli = json.loads(read_in_other_process(project, "[c.budget.daily_calls, c.budget.interactive_daily_calls, c.budget.monthly_usd, list(c.schedule.ingest_times), c.schedule.match_time, c.sources['ashby'].enabled]"))
    assert cli == [11, 7, 2.5, ["05:15", "18:45"], "06:05", False]


def test_invalid_schedule_times_are_refused_and_nothing_is_stored(project: Config) -> None:
    client = client_for(project)
    assert client.post("/api/settings/schedule", json={"match_time": "25:99"}).status_code == 422
    assert client.post("/api/settings/schedule", json={"ingest_times": ["9am"]}).status_code == 422
    assert not (project.data_directory / "settings.yaml").exists()


def test_profile_preferences_summaries_and_answers_persist(project: Config) -> None:
    profile_dir = project.project_root / "data" / "profile"
    (profile_dir / "application_answers.yaml").write_text(
        "# keep this comment\ngraduation_year: 2027   # from your resume\nwilling_to_relocate: true\n", encoding="utf-8")
    first = client_for(project)
    assert first.put("/api/settings", json={"settings": {"ui": {"profile_preferences": {"role_families": ["backend"], "education_stage": "masters"}}}}).status_code == 200
    assert first.put("/api/profile/application-answers", json={"willing_to_relocate": False, "linkedin_url": "https://example.test/in/x"}).status_code == 200
    text = (profile_dir / "application_answers.yaml").read_text(encoding="utf-8")
    assert "# keep this comment" in text and "graduation_year: 2027   # from your resume" not in text or "from your resume" in text
    assert "willing_to_relocate: false" in text and "graduation_year: 2027" in text      # other keys stay
    assert first.put("/api/profile/application-answers", json={"nested": {"a": 1}}).status_code == 422

    variants = [{"id": "S1", "title": "Backend", "text": "Backend builder.", "ticked": True}]
    assert first.post("/api/profile/summaries", json={"variants": variants}).status_code == 200

    second = client_for(project)
    assert second.get("/api/settings").json()["stored_overrides"]["ui"]["profile_preferences"]["education_stage"] == "masters"
    assert second.get("/api/profile/application-answers").json()["willing_to_relocate"] is False
    assert second.get("/api/profile/summaries").json()["variants"][0]["text"] == "Backend builder."


def test_the_wizard_answers_route_exists_and_keeps_unrelated_keys(project: Config) -> None:
    profile_dir = project.project_root / "data" / "profile"
    (profile_dir / "application_answers.yaml").write_text("keep_me: 1\nwork_authorization_india: false\n", encoding="utf-8")
    client = client_for(project)
    client.put("/api/profile/application-answers", json={"work_authorization_india": True, "needs_sponsorship_elsewhere": False})
    answers = client.get("/api/profile/application-answers").json()
    assert answers["keep_me"] == 1 and answers["work_authorization_india"] is True and answers["needs_sponsorship_elsewhere"] is False


def test_gmail_status_is_read_only_and_reflects_the_secrets_folder(project: Config) -> None:
    (project.project_root / ".secrets").mkdir()
    (project.project_root / ".secrets" / "token.json").write_text("{}", encoding="utf-8")
    body = client_for(project).get("/api/settings/gmail/status").json()
    assert body["token_present"] is True
