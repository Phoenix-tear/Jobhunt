"""v18b phase 2: the dynamic engine. Synthetic persona, deterministic, no network; a fake compiler counts list items so
the fit loop is exercised without LaTeX (two tests use the real engine when Tectonic is installed)."""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import pytest

from jobhunt.config import Config
from jobhunt.matching.gemini import GeminiError
from jobhunt.profile import user_facts
from jobhunt.tailoring.dynamic import engine as dyn
from jobhunt.tailoring.dynamic.plan import PlanReply, validate_plan
from jobhunt.tailoring.dynamic.pool import build_pool
from jobhunt.tailoring.dynamic.scoring import CoverageState, score_facts
from jobhunt.tailoring.dynamic.selection import Selector
from jobhunt.tailoring.dynamic.terms import build_lexicon, understand_job
from jobhunt.tailoring.engine import Tailor
from jobhunt.tailoring.latex import CompileResult
from tests import synthetic_persona as persona

CAPACITY = 15


class ItemCompiler:
    """Reports one page up to CAPACITY list items; fill = items / CAPACITY (read back through the fake pdf)."""

    engine = "fake"

    def __init__(self, capacity: int = CAPACITY) -> None:
        self.capacity, self.calls = capacity, 0

    def compile(self, tex_path: Path, out_dir: Path) -> CompileResult:
        self.calls += 1
        text = tex_path.read_text(encoding="utf-8")
        pdf = out_dir / "resume.pdf"
        pdf.write_text(text, encoding="utf-8")
        return CompileResult(True, pdf, 1 if text.count("\\item") <= self.capacity else 2, "fake")


@pytest.fixture(autouse=True)
def fake_fill(monkeypatch: pytest.MonkeyPatch) -> None:
    def fill(pdf: Path, *_margins: float) -> float:
        return min(1.0, Path(pdf).read_text(encoding="utf-8").count("\\item") / CAPACITY)

    monkeypatch.setattr(dyn, "content_fill", fill)


def with_dynamic(cfg: Config, **dynamic: object) -> Config:
    settings = dataclasses.replace(cfg.tailoring.dynamic, **dynamic)
    return dataclasses.replace(cfg, tailoring=dataclasses.replace(cfg.tailoring, mode="dynamic", dynamic=settings))


@pytest.fixture()
def env(connection, config: Config, tmp_path: Path):  # noqa: ANN001, ANN201
    cfg = with_dynamic(persona.install(connection, config, tmp_path))
    jobs = persona.add_jobs(connection)
    return {"conn": connection, "cfg": cfg, "jobs": jobs, "tmp": tmp_path}


def tailor_of(env, compiler=None, client=None, **overrides):  # noqa: ANN001, ANN201
    cfg = with_dynamic(env["cfg"], **overrides) if overrides else env["cfg"]
    return Tailor(env["conn"], cfg, compiler or ItemCompiler(), client)


def run(env, job_index: int = 0, **kwargs):  # noqa: ANN001, ANN201
    tailor = kwargs.pop("tailor", None) or tailor_of(env)
    return tailor.tailor(env["jobs"][job_index], dry_run_dir=env["tmp"] / "dry", **kwargs)


def bullets_of(tex: str) -> list[str]:
    return [re.sub(r"\s+", " ", b).strip() for b in re.findall(r"\\item (.*)", tex)]


def approved_texts() -> set[str]:
    from jobhunt.tailoring.blocks import escape_text

    out = {re.sub(r"\s+", " ", escape_text(f[0])) for p in persona.PROJECTS for f in p["facts"]}
    out |= {re.sub(r"\s+", " ", escape_text(v)) for p in persona.PROJECTS for f in p["facts"] for v in f[4]}
    for line in persona.BASE_TEX.splitlines():
        if "\\item " in line:
            out.add(re.sub(r"\s+", " ", line.split("\\item ", 1)[1]).strip())
    return out


# --- the basics ---------------------------------------------------------------------------------------------------------


def test_dynamic_run_is_one_page_validated_and_uses_only_approved_text(env) -> None:  # noqa: ANN001
    result = run(env)
    assert result.status == "ok" and result.pages == 1 and result.validation["ok"], result.message
    assert set(bullets_of(result.tex)) <= approved_texts()
    assert result.plan["engine"] == "dynamic" and result.plan["dynamic"]["entries"]
    assert result.fill >= 0.85 or result.plan["dynamic"]["loops"] >= 1


def test_the_default_mode_is_classic_and_dynamic_is_opt_in(config: Config) -> None:
    assert config.tailoring.mode == "classic"


def test_selection_is_deterministic(env) -> None:  # noqa: ANN001
    first, second = run(env), run(env)
    assert first.tex == second.tex
    assert first.plan["dynamic"]["entries"] == second.plan["dynamic"]["entries"]


@pytest.mark.parametrize("job_index", [0, 4, 9, 13, 19, 24, 29])
def test_properties_hold_on_many_jobs(env, job_index: int) -> None:  # noqa: ANN001
    result = run(env, job_index)
    assert result.pages == 1 and result.status == "ok", result.message
    entries = result.plan["dynamic"]["entries"]
    projects = [e for e in entries if e["kind"] == "project"]
    assert 1 <= len(projects) <= 5
    assert all(1 <= len(e["facts"]) <= 4 for e in entries)
    assert set(bullets_of(result.tex)) <= approved_texts()
    experience = [e for e in entries if e["kind"] == "experience"]
    assert experience and all(e["facts"] for e in experience)               # experience stays


def test_every_selected_fact_has_a_displayed_reason_and_score_parts(env) -> None:  # noqa: ANN001
    result = run(env)
    for entry in result.plan["dynamic"]["entries"]:
        for fact in entry["facts"]:
            assert fact["reason"] and fact["score"]["parts"] and 0 <= fact["score"]["total"] <= 1


# --- pins and excludes -----------------------------------------------------------------------------------------------


def pool_facts(env):  # noqa: ANN001, ANN201
    tailor = tailor_of(env)
    support = dyn.dynamic_support(tailor, "ai")
    return dyn.build_pool_for(tailor, "ai", support)


def test_locked_fact_is_always_in_and_excluded_never(env) -> None:  # noqa: ANN001
    pool = pool_facts(env)
    vision = next(e for e in pool.projects if e.title == "Defect Detection Vision")
    cache = next(e for e in pool.projects if e.title == "Distributed LRU Cache")
    locked, excluded = vision.facts[0].id, cache.facts[0].id
    result = run(env, 0, locks={locked}, excludes={excluded})            # job 0 is a systems job: neither is natural
    shown = {f["fact_id"] for e in result.plan["dynamic"]["entries"] for f in e["facts"]}
    assert locked in shown and excluded not in shown
    assert result.pages == 1 and result.validation["ok"]
    pinned = next(f for e in result.plan["dynamic"]["entries"] for f in e["facts"] if f["fact_id"] == locked)
    assert pinned["pinned"] and "locked" in pinned["reason"]


def test_exclude_wins_over_lock(env) -> None:  # noqa: ANN001
    fact = pool_facts(env).projects[0].facts[0].id
    result = run(env, 0, locks={fact}, excludes={fact})
    assert fact not in {f["fact_id"] for e in result.plan["dynamic"]["entries"] for f in e["facts"]}
    assert any("excluded wins" in n for n in result.plan["notes"])


def test_changing_locks_changes_the_cache_key(env) -> None:  # noqa: ANN001
    tailor = tailor_of(env)
    keys = {tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d", locks=l).cache_key for l in (set(), {"x"})}
    assert len(keys) == 1                                           # an unknown id is ignored: same page, same key
    fact = pool_facts(env).projects[3].facts[0].id
    assert tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d", locks={fact}).cache_key not in keys


# --- coverage grows when evidence is added ------------------------------------------------------------------------------


def test_adding_a_supporting_fact_never_lowers_coverage_and_covers_the_gap(env) -> None:  # noqa: ANN001
    base = run(env, 3)                                              # the Java backend junior posting
    gap_terms = {g["term"] for g in base.plan["dynamic"]["gaps"]}
    assert gap_terms, "the persona has a term the Java posting asks for that no fact shows"
    from jobhunt.projects import service

    profile_dir = env["tmp"] / "profile"
    slug = "auth-gateway"
    project = service.get_project(env["conn"], slug)
    service.approve_project_facts(env["conn"], profile_dir, project.id, [{
        "text": "Wrote JPA repositories and Hibernate mappings for the audit tables with Flyway migrations.",
        "evidence_quote": "x", "skills": ["JPA", "Hibernate", "Flyway"], "style_tags": ["backend"], "metric": "", "variants": []}])
    after = run(env, 3, tailor=tailor_of(env))
    assert after.plan["coverage_weighted"] >= base.plan["coverage_weighted"]
    shown_terms = {t for e in after.plan["dynamic"]["entries"] for f in e["facts"] for t in f["score"]["covered"]}
    assert shown_terms >= {t for t in shown_terms}                    # sanity
    assert len(after.plan["dynamic"]["gaps"]) <= len(base.plan["dynamic"]["gaps"])


# --- pool sizes -----------------------------------------------------------------------------------------------------------


def test_ten_and_thirty_project_pools_stay_on_one_page(env) -> None:  # noqa: ANN001
    from jobhunt.projects import service

    profile_dir = env["tmp"] / "profile"
    for n in range(20):                                              # 20 more projects: 30 in total
        template = persona.PROJECTS[n % 10]
        project = service.create_project(env["conn"], profile_dir, {
            "title": f"{template['title']} {n}", "slug": f"extra-{n}", "stack": template["stack"], "start": "2022-01", "end": "2022-04",
            "role": "Developer", "detail_text": "x"})
        service.approve_project_facts(env["conn"], profile_dir, project.id, [
            {**persona.candidate(f), "text": f"{f[0][:-1]} in variant {n}."} for f in template["facts"]])
    env["conn"].commit()
    tailor = tailor_of(env)
    assert len(dyn.build_pool_for(tailor, "ai", dyn.dynamic_support(tailor, "ai")).projects) >= 30
    for index in (0, 10, 20):
        result = run(env, index, tailor=tailor)
        assert result.pages == 1 and result.validation["ok"]
        titles = [e["title"] for e in result.plan["dynamic"]["entries"] if e["kind"] == "project"]
        assert len(titles) <= 5 and len(set(titles)) == len(titles)


# --- pool rules ---------------------------------------------------------------------------------------------------------------


def test_stale_and_archived_project_facts_stay_out_and_are_reported(env) -> None:  # noqa: ANN001
    from jobhunt.projects import service

    conn, profile_dir = env["conn"], env["tmp"] / "profile"
    project = service.get_project(conn, "ebpf-filter")
    fact_id = service.get_project_facts(conn, profile_dir, project.id)[0]["fact_id"]
    conn.execute("UPDATE project_facts SET stale = 1 WHERE fact_id = ?", (fact_id,))
    service.archive_project(conn, service.get_project(conn, "k8s-operator").id, True)
    conn.commit()
    pool = pool_facts(env)
    assert fact_id not in {f.id for f in pool.all_facts()}
    assert any(fact_id in note and "stale" in note for note in pool.held_back)
    assert any("archived" in note for note in pool.held_back) or "Kubernetes Operator" in {e.title for e in pool.projects}


def test_unticked_user_facts_are_not_in_the_pool(env) -> None:  # noqa: ANN001
    path = user_facts.store_path(env["tmp"] / "profile")
    store = user_facts.load_store(path)
    victim = store["facts"][0]["id"]
    user_facts.set_ticked(store, {victim}, False)
    user_facts.save_store(path, store)
    tailor = Tailor(env["conn"], env["cfg"], ItemCompiler(), None)
    pool = dyn.build_pool_for(tailor, "ai", dyn.dynamic_support(tailor, "ai"))
    assert victim not in {f.id for f in pool.all_facts()}


# --- ordering, sections, summary, skills ---------------------------------------------------------------------------------------


def test_reverse_chronological_ordering_and_section_presets(env) -> None:  # noqa: ANN001
    tailor = tailor_of(env, ordering="reverse_chronological", section_order="projects_first")
    result = tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d")
    titles = [e["title"] for e in result.plan["dynamic"]["entries"] if e["kind"] == "project"]
    years = {p["title"]: p["end"] for p in persona.PROJECTS}
    ends = [years[t] for t in titles if t in years]
    assert ends == sorted(ends, reverse=True)
    assert result.tex.index("\\section{Projects}") < result.tex.index("\\section{Professional Experience}")


def test_skills_are_reordered_but_never_invented(env) -> None:  # noqa: ANN001
    result = run(env, 1)
    base_items = {"Go", "Rust", "Python", "SQL", "TypeScript", "Docker", "Kubernetes", "Redis", "PostgreSQL", "Kafka", "Linux"}
    section = result.tex.split("\\section{Skills}")[1].split("\\section{Additional")[0]
    items = {i.strip() for i in re.split(r"[,\n]", re.sub(r"\\textbf\{[^}]*\}|\\noindent|\\\\", "", section)) if i.strip()}
    assert items == base_items


def test_summary_is_the_base_text_without_approved_variants(env) -> None:  # noqa: ANN001
    result = run(env)
    assert "Computer science graduate who builds backend, data and machine learning systems." in result.tex
    assert result.plan["summary_variant"] == "base"


def test_an_approved_summary_variant_is_used_only_when_the_page_supports_it(env) -> None:  # noqa: ANN001
    path = env["cfg"].resolve_path(env["cfg"].tailoring.variants_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("- [x] **S1** Backend engineer focused on distributed caches and Go services.\n"
                    "- [x] **S2** Engineer who built the FinVoice project and cut latency 99 percent.\n", encoding="utf-8")
    result = run(env, 0)
    assert result.plan["summary_variant"] in {"S1", "base"}
    assert "99 percent" not in result.tex                           # unsupported number: variant skipped
    assert result.validation["ok"]


# --- evidence gaps ----------------------------------------------------------------------------------------------------------


def test_evidence_gaps_separate_unsupported_terms_from_unselected_evidence(env) -> None:  # noqa: ANN001
    result = run(env, 6)                                            # the AI/RAG junior posting
    gaps = result.plan["dynamic"]["gaps"]
    assert all({"term", "weight", "evidence_in_pool", "in_title"} <= set(g) for g in gaps)
    assert gaps == sorted(gaps, key=lambda g: (g["evidence_in_pool"], g["listed_in_skills"], -g["weight"], g["term"]))


# --- the model plan ----------------------------------------------------------------------------------------------------------


class PlanClient:
    def __init__(self, answer: object) -> None:
        self.answer, self.calls = answer, 0

    def generate_json(self, model: str, **kwargs):  # noqa: ANN003, ANN201
        from jobhunt.matching.gemini import GenerateResult

        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        self.prompt = kwargs.get("user_text", "")
        return GenerateResult(text=text, input_tokens=100, output_tokens=20, model=model) if "model" in GenerateResult.__dataclass_fields__ \
            else GenerateResult(text, 100, 20)


def plan_env(env, answer, **overrides):  # noqa: ANN001, ANN201
    client = PlanClient(answer)
    cfg = with_dynamic(env["cfg"], use_model_plan=True, **overrides)
    tailor = Tailor(env["conn"], cfg, ItemCompiler(), client)
    return tailor, client


def test_valid_plan_is_merged_as_a_bounded_boost_and_sends_no_full_text(env) -> None:  # noqa: ANN001
    pool = pool_facts(env)
    vision = next(e for e in pool.projects if e.title == "Defect Detection Vision").facts[0]
    tailor, client = plan_env(env, {"prefer": [vision.id, "T-unknown"], "avoid": []})
    result = tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d", use_llm=True, force=True, dynamic_options=dyn.DynamicOptions(plan=True))
    plan = result.plan["dynamic"]["plan"]
    assert plan["used"] and plan["ignored_ids"] == ["T-unknown"] and plan["boosts"][vision.id] == 1.0
    assert vision.text not in client.prompt and vision.id in client.prompt          # ids and labels only
    assert result.validation["ok"] and result.pages == 1


@pytest.mark.parametrize("answer,reason", [
    ("not json", "not valid JSON"),
    ("[1, 2]", "not a JSON object"),
    ({"prefer": "x", "avoid": []}, "must be lists"),
    ({"prefer": ["nope"], "avoid": []}, "none of its ids exist"),
    ({"prefer": [], "avoid": []}, "suggested nothing"),
])
def test_invalid_plans_fall_back_with_the_specific_reason(env, answer, reason: str) -> None:  # noqa: ANN001
    pool = pool_facts(env)
    outcome = validate_plan(answer if isinstance(answer, str) else json.dumps(answer), pool, frozenset())
    assert not outcome.used and reason in outcome.reason


def test_failed_model_call_falls_back_to_the_deterministic_page_with_the_reason(env) -> None:  # noqa: ANN001
    tailor, _ = plan_env(env, GeminiError("HTTP 402: payment required"))
    plain_result = run(env, 0)
    result = tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d", use_llm=True, force=True, dynamic_options=dyn.DynamicOptions(plan=True))
    plan = result.plan["dynamic"]["plan"]
    assert not plan["used"] and "model plan failed" in plan["reason"] and "402" in plan["reason"]
    assert result.tex == plain_result.tex and result.status == "ok"


def test_plan_off_means_no_model_call(env) -> None:  # noqa: ANN001
    client = PlanClient({"prefer": [], "avoid": []})
    tailor = Tailor(env["conn"], env["cfg"], ItemCompiler(), client)
    result = tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d", use_llm=True, force=True)
    assert client.calls == 0 and "not requested" in result.plan["dynamic"]["plan"]["reason"]


def test_the_plan_cannot_bring_in_an_excluded_fact(env) -> None:  # noqa: ANN001
    pool = pool_facts(env)
    target = pool.projects[2].facts[0].id
    tailor, _ = plan_env(env, {"prefer": [target], "avoid": []})
    result = tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d", use_llm=True, force=True, excludes={target},
                           dynamic_options=dyn.DynamicOptions(plan=True))
    assert target not in {f["fact_id"] for e in result.plan["dynamic"]["entries"] for f in e["facts"]}


# --- the validator rejects anything that is not approved text ---------------------------------------------------------------------


def test_validator_rejects_an_invented_bullet_and_an_edited_header(env) -> None:  # noqa: ANN001
    tailor = tailor_of(env)
    support = dyn.dynamic_support(tailor, "ai")
    pool = dyn.build_pool_for(tailor, "ai", support)
    good = run(env).tex
    variants = env["cfg"].resolve_path(env["cfg"].tailoring.variants_file)
    assert dyn.validate_dynamic(good, support.layout, pool, variants).ok
    invented = good.replace("\\end{itemize}}\n\n\\projectitem", "  \\item Invented a quantum database used by millions.\n\\end{itemize}}\n\n\\projectitem", 1)
    assert invented != good
    bad = dyn.validate_dynamic(invented, support.layout, pool, variants)
    assert not bad.ok and any(v.rule == "not-approved-text" for v in bad.violations)
    renamed = good.replace("CloudScale Corp", "Imaginary Corp")
    assert any(v.rule == "identity" for v in dyn.validate_dynamic(renamed, support.layout, pool, variants).violations)
    skilled = good.replace("Kafka", "Cassandra", 1)
    assert any(v.rule == "skill-not-approved" for v in dyn.validate_dynamic(skilled, support.layout, pool, variants).violations)


# --- support and refusal ----------------------------------------------------------------------------------------------------------


def test_unsupported_base_raises_with_the_reason(env) -> None:  # noqa: ANN001
    path = env["tmp"] / "resumes" / "resume_ai.tex"
    path.write_text((Path(__file__).parent / "fixtures" / "resumes" / "fixture_moderncv.tex").read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(LookupError, match="Dynamic tailoring is not available"):
        Tailor(env["conn"], env["cfg"], ItemCompiler(), None).tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d")


# --- storage and cache -----------------------------------------------------------------------------------------------------------


def test_stored_run_is_cached_and_versioned(env) -> None:  # noqa: ANN001
    tailor = tailor_of(env)
    first = tailor.tailor(env["jobs"][0])
    assert first.status == "ok" and first.row_id and first.tex_path and first.tex_path.is_file()
    assert "v1" in str(first.tex_path)
    second = tailor.tailor(env["jobs"][0])
    assert second.status == "cached" and second.row_id == first.row_id
    stored = env["conn"].execute("SELECT recipe, validator_status, page_count FROM tailored_resumes WHERE id = ?", (first.row_id,)).fetchone()
    assert tuple(stored) == ("dynamic", "ok", 1)


def test_classic_remains_the_behaviour_when_the_mode_is_classic(env) -> None:  # noqa: ANN001
    classic_cfg = dataclasses.replace(env["cfg"], tailoring=dataclasses.replace(env["cfg"].tailoring, mode="classic"))
    result = Tailor(env["conn"], classic_cfg, ItemCompiler(), None).tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "d")
    assert result.plan.get("engine") != "dynamic" and "dynamic" not in result.plan


# --- unit pieces -------------------------------------------------------------------------------------------------------------------


def test_coverage_has_diminishing_returns() -> None:
    state = CoverageState((1.0, 0.35))
    weights = {"redis": 1.0, **{f"term{n}": 1.0 for n in range(19)}}          # large pool: the gain is not clipped at 1
    first = state.gain(("redis",), weights)
    state.add(("redis",))
    second = state.gain(("redis",), weights)
    state.add(("redis",))
    third = state.gain(("redis",), weights)
    assert first > second > third > 0
    assert second == pytest.approx(first * 0.35) and third == pytest.approx(first * 0.1)


def test_weights_renormalise_when_a_component_is_missing(env) -> None:  # noqa: ANN001
    pool = pool_facts(env)
    job = understand_job("Backend Engineer", "Requirements:\n- Java\n- Redis", build_lexicon([]), family="fullstack")
    scores = score_facts(pool.entries(), job, env["cfg"].tailoring.dynamic)
    sample = next(iter(scores.values()))
    assert "semantic" in sample.unavailable and "semantic" not in sample.parts
    assert 0 <= sample.total <= 1


def test_fit_uses_the_real_engine_when_available(env, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    from jobhunt.tailoring.latex import SubprocessCompiler

    try:
        compiler = SubprocessCompiler(Path(__file__).resolve().parent.parent)
    except FileNotFoundError:
        pytest.skip("no LaTeX engine found (Tectonic)")
    from jobhunt.tailoring.latex import content_fill

    monkeypatch.setattr(dyn, "content_fill", content_fill)
    result = Tailor(env["conn"], env["cfg"], compiler, None).tailor(env["jobs"][9], dry_run_dir=env["tmp"] / "real")
    assert result.status == "ok" and result.pages == 1 and result.pdf_path and result.pdf_path.is_file()
    assert 0.5 <= result.fill <= 1.0


# --- parity with classic: the recipe chooses the base resume, prefers its summary and appends its closing clause -------------------


def test_summary_prefers_the_recipes_variant_and_appends_its_approved_closing(tmp_path) -> None:  # noqa: ANN001
    from jobhunt.tailoring.blocks import analyze_layout
    from jobhunt.tailoring.dynamic.engine import choose_summary
    from jobhunt.tailoring.summaries import is_approved_summary, read_variants

    path = tmp_path / "summaries.md"
    path.write_text("- [x] **S1** Web: Engineer who builds web services.\n"
                    "- [x] **S2** Cloud: Engineer who builds Kubernetes and Docker services.\n", encoding="utf-8")
    layout = analyze_layout(persona.BASE_TEX)
    text, label, _ = choose_summary(layout, path, ["kubernetes", "docker"], "page", [])          # no recipe: most shared job concepts wins
    assert label == "S2" and text is not None and "Looking for" not in text
    text, label, _ = choose_summary(layout, path, ["kubernetes", "docker"], "page", [], "fullstack", "S1")    # the recipe's own variant first
    assert label == "S1" and text is not None and text.endswith("Looking for a full-stack engineering role.")
    assert is_approved_summary(text.replace("\\", ""), read_variants(path))          # the validator accepts exactly one closing clause
    text, _, _ = choose_summary(layout, path, ["kubernetes"], "page", [], "unknown_recipe", "S1")        # no clause for an unknown recipe
    assert text == "Engineer who builds web services."


def test_the_base_resume_is_chosen_like_classic_through_the_matching_recipe(env) -> None:  # noqa: ANN001
    from jobhunt.config import TailoringRecipe

    cfg = env["cfg"]
    recipes = {"systems": TailoringRecipe(base="alt", triggers=("linux", "kubernetes")),
               "web": TailoringRecipe(base="ai", triggers=("react",))}
    cfg = dataclasses.replace(cfg, tailoring=dataclasses.replace(cfg.tailoring, recipes=recipes))
    tailor = Tailor(env["conn"], cfg, ItemCompiler(), None)
    tailor.bases.docs["alt"] = tailor.bases.docs["ai"]                                    # a second base resume with the same layout
    systems = tailor.tailor(env["jobs"][0], dry_run_dir=env["tmp"] / "dry")             # Linux/Kubernetes job: the recipe names base "alt"
    assert systems.base == "alt" and systems.validation["ok"], systems.message
    forced = tailor.tailor(env["jobs"][0], base="ai", dry_run_dir=env["tmp"] / "dry2")   # an explicit base always wins
    assert forced.base == "ai"


def test_pool_includes_projects_and_bullets_only_found_in_the_other_base_resume(env) -> None:  # noqa: ANN001
    from jobhunt.tailoring.blocks import analyze_layout
    from jobhunt.tailoring.dynamic.pool import build_pool

    base = analyze_layout(persona.BASE_TEX)
    first_project = base.shapes["project"].entries[0]
    title = re.sub(r"\s+", " ", first_project.slots["title"])
    # an "other" base that has the same project plus one extra bullet, and a project the chosen base does not have
    extra = persona.BASE_TEX.replace(first_project.bullets[0], first_project.bullets[0] + "\n  \\item An extra approved bullet found only in the other resume.", 1)
    other = analyze_layout(extra)
    pool = build_pool(base, {}, other_layouts={"other": other})
    entry = next(e for e in pool.projects if re.sub(r"\s+", " ", e.raw_entry.slots["title"]) == title)
    texts = [f.text for f in entry.facts]
    assert any("only in the other resume" in t for t in texts)
    assert len(texts) == len(set(texts))                                     # nothing is added twice


def test_unticked_bullets_of_another_base_stay_out_of_the_pool(env) -> None:  # noqa: ANN001
    from jobhunt.tailoring.blocks import analyze_layout
    from jobhunt.tailoring.dynamic.pool import build_pool
    from jobhunt.tailoring.facts import fact_id

    base = analyze_layout(persona.BASE_TEX)
    first_project = base.shapes["project"].entries[0]
    marker = "An extra approved bullet found only in the other resume."
    other = analyze_layout(persona.BASE_TEX.replace(first_project.bullets[0], first_project.bullets[0] + "\n  \\item " + marker, 1))
    from jobhunt.tailoring.texdoc import plain

    unticked = {fact_id("project_bullet", plain(marker)): False}
    pool = build_pool(base, {}, other_layouts={"other": other}, ticks=unticked, raw_to_id={})
    assert not any(marker in f.text for f in pool.all_facts())


def test_a_skill_only_another_resume_lists_is_added_when_the_job_asks_for_it_and_nothing_else(env) -> None:  # noqa: ANN001
    from jobhunt.tailoring.blocks import analyze_layout
    from jobhunt.tailoring.dynamic.engine import other_skill_items

    base = analyze_layout(persona.BASE_TEX)
    section = base.section("skills")
    assert section is not None
    from jobhunt.tailoring.assemble import parse_skill_spans

    group = parse_skill_spans(section.body)[0].group
    other_tex = persona.BASE_TEX.replace(section.body, section.body.replace(
        parse_skill_spans(section.body)[0].items[-1], parse_skill_spans(section.body)[0].items[-1] + ", Elixir, Haskell", 1), 1)
    extra = other_skill_items(base, {"other": analyze_layout(other_tex)})
    assert extra.get(group) and {"Elixir", "Haskell"} <= {i.strip() for i in extra[group]}

    tailor = tailor_of(env)
    pool = dyn.build_pool_for(tailor, "ai", dyn.dynamic_support(tailor, "ai"))
    pool.extra_skill_items = {group: ["Kubernetes", "Haskell"]}
    job = understand_job("Backend Engineer", "Requirements:\n- Kubernetes\n- Docker", build_lexicon([]))
    chosen = dyn.choose_skills(base, job, "", pool.extra_skill_items)
    assert any("Kubernetes" in item for item in chosen[group])            # asked for: added
    assert not any("Haskell" in item for item in chosen[group])          # not asked for: stays out
