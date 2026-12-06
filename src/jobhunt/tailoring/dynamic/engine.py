"""Dynamic tailoring run (Brief v18b, phase 2): pool -> terms -> scores -> selection -> blocks -> compile-verified fit.

The model never writes resume text. Every bullet is the exact text of an approved fact variant (or a bullet of your own
`.tex`), blocks are rendered in the template's own style, the page is compiled to verify it, and the dynamic validator
re-reads the produced document and rejects anything that is not approved text.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jobhunt.config import DynamicTailoringSettings
from jobhunt.tailoring.assemble import assemble_document, parse_skill_spans
from jobhunt.tailoring.blocks import DynamicSupport, Layout, analyze_layout, learn_block_templates, render_block
from jobhunt.tailoring.dynamic import plan as plan_module
from jobhunt.tailoring.dynamic.pool import Pool, build_pool
from jobhunt.tailoring.dynamic.scoring import SemanticScorer, score_facts
from jobhunt.tailoring.dynamic.selection import Pick, Selection, Selector, evidence_gaps
from jobhunt.tailoring.dynamic.terms import JobTerms, build_lexicon, understand_job
from jobhunt.tailoring.keywords import concepts, weighted_coverage
from jobhunt.tailoring.latex import CompileResult, content_fill
from jobhunt.tailoring.plan import Validation
from jobhunt.tailoring.summaries import (
    is_approved_summary, rank_variants, read_variants, unsupported_mentions, with_closing,
)
from jobhunt.tailoring.texdoc import escape_latex, plain, render

if TYPE_CHECKING:
    from jobhunt.tailoring.engine import JobInput, Tailor, TailorResult

logger = logging.getLogger(__name__)

DYNAMIC_VERSION = "dynamic-v1"
SECTION_PRESETS: dict[str, list[str]] = {
    "default": [],
    "projects_first": ["projects", "experience"],
    "experience_first": ["experience", "projects"],
}
STRAY_MARKERS = ("{{", "}}", "\x00", "<<<", ">>>", "TODO", "%(", "None")


@dataclass
class DynamicOptions:
    locks: frozenset[str] = frozenset()
    excludes: frozenset[str] = frozenset()
    plan: bool | None = None                      # None = the setting decides
    settings: DynamicTailoringSettings | None = None
    semantic: SemanticScorer | None = None
    recipe_name: str = ""                         # the matching classic recipe: its summary preference and closing clause
    recipe_variant: str = ""


# --- unavailable-reason helpers -------------------------------------------------------------------


_UNIT_PT = {"in": 72.0, "cm": 28.3465, "mm": 2.83465, "pt": 1.0, "bp": 1.00375}


def page_margins(head: str) -> tuple[float, float]:
    """(top, bottom) margin in points from the geometry package options of the preamble (defaults: the author's template)."""
    top, bottom = 21.6, 25.2
    match = re.search(r"\\usepackage\[([^\]]*)\]\{geometry\}", head)
    if match is None:
        return top, bottom

    def points(value: str) -> float | None:
        parsed = re.fullmatch(r"\s*([\d.]+)\s*(in|cm|mm|pt|bp)\s*", value)
        return float(parsed.group(1)) * _UNIT_PT[parsed.group(2)] if parsed else None

    for part in match.group(1).split(","):
        key, _, value = part.partition("=")
        key, amount = key.strip(), points(value)
        if amount is None:
            continue
        if key in {"margin", "vmargin"}:
            top = bottom = amount
        elif key == "top":
            top = amount
        elif key == "bottom":
            bottom = amount
    return top, bottom


def dynamic_support(tailor: "Tailor", base_name: str) -> DynamicSupport:
    return learn_block_templates(render(tailor.bases.docs[base_name]))


def _projects_meta(tailor: "Tailor") -> tuple[dict[str, dict[str, Any]], set[str]]:
    meta: dict[str, dict[str, Any]] = {}
    stale: set[str] = set()
    try:
        for row in tailor.connection.execute("SELECT * FROM projects").fetchall():
            item = dict(row)
            for key in ("stack", "links"):
                try:
                    item[key] = json.loads(item.get(key) or "[]")
                except ValueError:
                    item[key] = []
            item["flagship"] = bool(item.get("flagship"))
            meta[str(item["slug"])] = item
        stale = {str(r["fact_id"]) for r in tailor.connection.execute(
            "SELECT fact_id FROM project_facts WHERE stale = 1").fetchall()}
    except Exception:  # noqa: BLE001 - projects tables are optional (older databases)
        logger.debug("projects tables not available", exc_info=True)
    return meta, stale


def build_pool_for(tailor: "Tailor", base_name: str, support: DynamicSupport) -> Pool:
    from jobhunt.profile import user_facts

    config = tailor.config
    profile_dir = config.resolve_path(config.profiles.profile_dir)
    store = user_facts.load_store(user_facts.store_path(profile_dir))
    layout = support.layout
    assert layout is not None
    meta, stale = _projects_meta(tailor)
    skills: dict[str, list[str]] = {}
    section = layout.section("skills")
    if section is not None:
        for span in parse_skill_spans(section.body):
            skills.setdefault(span.group, []).extend(plain(i) for i in span.items)
    others = {name: analyze_layout(render(doc)) for name, doc in tailor.bases.docs.items() if name != base_name}
    pool = build_pool(layout, store, raw_to_id={f.raw: f.id for f in tailor.bases.merged}, ticks=tailor.bases.ticked,
                      projects=meta, stale_fact_ids=stale, skill_items=skills, other_layouts=others)
    pool.extra_skill_items = other_skill_items(layout, others)
    return pool


def other_skill_items(layout: Layout, others: dict[str, Layout]) -> dict[str, list[str]]:
    """Skill items that your other resumes list under the same group name but the chosen base does not (raw, source order).

    These are your own words from your own resumes (what classic tailoring also draws on); a group that only exists in another
    resume is not copied, and nothing here is used unless the posting asks for it."""
    section = layout.section("skills")
    if section is None:
        return {}
    have = {span.group: {_squash(plain(i)).lower() for i in span.items} for span in parse_skill_spans(section.body)}
    extra: dict[str, list[str]] = {}
    for other in others.values():
        other_section = other.section("skills")
        if other.template_id != layout.template_id or other_section is None:
            continue
        for span in parse_skill_spans(other_section.body):
            known = have.get(span.group)
            if known is None:
                continue
            for raw in span.items:
                key = _squash(plain(raw)).lower()
                if key not in known:
                    known.add(key)
                    extra.setdefault(span.group, []).append(raw)
    return extra


def pool_signature(pool: Pool) -> str:
    material = "|".join(
        f"{e.id}:{e.title}:{e.start}:{e.end}:{e.flagship}:{e.priority}:" + ",".join(
            f"{f.id}/{len(f.variants)}/{'+'.join(v.plain for v in f.variants)}" for f in e.facts) for e in pool.entries())
    material += "|" + json.dumps(pool.extra_skill_items, sort_keys=True)
    return hashlib.sha256(material.encode()).hexdigest()[:16]


def job_context(tailor: "Tailor", job: "JobInput", pool: Pool, settings: DynamicTailoringSettings) -> JobTerms:
    level = None
    family = job.family
    try:
        row = tailor.connection.execute(
            "SELECT role_family, seniority_level FROM job_relevance WHERE job_id = ?", (job.job_id,)).fetchone()
        if row is not None:
            family = family or row["role_family"]
            level = row["seniority_level"]
    except Exception:  # noqa: BLE001
        pass
    phrases: list[str] = []
    for entry in pool.entries():
        phrases += list(entry.stack)
        for fact in entry.facts:
            phrases += list(fact.keywords)
    for items in pool.skill_items.values():
        phrases += items
    return understand_job(job.title, job.description, build_lexicon(phrases), family=family, level=level,
                          top_n=settings.top_terms)


# --- skills, summary, order --------------------------------------------------------------------------


def wanted_terms(job: JobTerms, raw: str) -> set[str]:
    """Job requirements that one skill item names."""
    return {t for t in job.matcher.covered(plain(raw).lower()) if t in job.top}


def choose_skills(layout: Layout, job: JobTerms, shown_text: str,
                  extra: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    """Each skills line keeps every item of your base resume (the approved core skills); items the posting asks for or that a
    shown fact evidences move to the front. None is dropped. An item that only your OTHER resumes list under the same group is
    added only when the posting asks for it (the same rule classic follows), never otherwise."""
    section = layout.section("skills")
    if section is None:
        return {}
    wanted = job.top
    shown = job.matcher.covered(shown_text)
    lowered = shown_text.lower()
    chosen: dict[str, list[str]] = {}
    for span in parse_skill_spans(section.body):
        def rank(index_item: tuple[int, str]) -> tuple[float, int]:
            index, raw = index_item
            text = plain(raw).lower()
            terms = job.matcher.covered(text)
            asked = sum(wanted[t] for t in terms if t in wanted)
            evidenced = 1.0 if (terms & shown) or text in lowered else 0.0
            return (-(asked * 10 + evidenced), index)

        ordered = [raw for _, raw in sorted(enumerate(span.items), key=rank)]
        for raw in (extra or {}).get(span.group, []):
            if wanted_terms(job, raw):
                ordered.insert(sum(1 for r in ordered if wanted_terms(job, r)), raw)
        chosen.setdefault(span.group, ordered)
    return chosen


def choose_summary(layout: Layout, variants_path: Path, keywords: list[str], page_plain: str, headings: list[str],
                   recipe_name: str = "", recipe_variant: str = "") -> tuple[str | None, str, list[str]]:
    """(raw summary text or None to keep, label, notes). An approved variant the page supports, else the base summary.

    Same preference order as classic: the recipe's own variant first, then by shared job concepts; the recipe's approved
    closing clause (if it has one) is appended exactly as classic does."""
    section = layout.section("summary")
    if section is None:
        return None, "none", []
    candidates = rank_variants(read_variants(variants_path), "", recipe_variant, keywords)
    notes: list[str] = []
    base_concepts = set(concepts(plain(section.body)))
    on_page = set(concepts(page_plain))
    for variant in candidates:
        missing = unsupported_mentions(variant.text, page_plain, headings)
        # coverage may never fall below the base: a variant must keep every job keyword the base summary carried
        kept = set(concepts(variant.text)) | on_page
        lost = [k for k in keywords if k in base_concepts and k not in kept]
        if lost:
            missing = [*missing, f"keyword {lost[0]}"]
        if not missing:
            return escape_latex(with_closing(variant.text, recipe_name)), variant.id, notes
        notes.append(f"summary {variant.id} skipped: needs {', '.join(missing[:2])}")
    return None, "base", notes


def section_order_for(settings: DynamicTailoringSettings, family: str | None) -> list[str]:
    preset = settings.section_order
    if preset == "by_family":
        preset = "projects_first" if family in {"ai_ml", "fullstack"} else "default"
    return SECTION_PRESETS.get(preset, [])


# --- composing the document -------------------------------------------------------------------------


@dataclass
class Composer:
    support: DynamicSupport
    pool: Pool
    selector: Selector
    job: JobTerms
    variants_path: Path
    settings: DynamicTailoringSettings
    notes: list[str] = field(default_factory=list)
    summary_label: str = "base"
    recipe_name: str = ""
    recipe_variant: str = ""

    def compose(self, selection: Selection) -> str:
        layout = self.support.layout
        assert layout is not None and self.support.project is not None
        per = selection.per_entry()
        _experience, projects = self.selector.ordered_entries(selection)

        def bullets(entry_id: str) -> list[str]:
            return [self.selector.fact(p.fact_id).variants[p.variant].raw for p in self.selector.order_picks(selection, entry_id)]

        project_blocks = [render_block(self.support.project, entry.values(bullets(entry.id))) for entry in projects]
        experience_blocks: list[str] | None = None
        if self.support.experience is not None and self.pool.experience:
            experience_blocks = [
                render_block(self.support.experience, entry.values(bullets(entry.id) if entry.id in per else
                                                                  list(entry.raw_entry.bullets if entry.raw_entry else [])))
                for entry in self.pool.experience]
        shown = " ".join(self.selector.fact(p.fact_id).search_text for p in selection.picks)
        skills = choose_skills(layout, self.job, shown, self.pool.extra_skill_items)
        order = section_order_for(self.settings, self.job.family)
        first = assemble_document(layout, project_blocks=project_blocks, experience_blocks=experience_blocks,
                                  skills=skills, section_order=order or None)
        summary, label, notes = choose_summary(
            layout, self.variants_path, list(self.job.top), plain(_without_summary(first, layout)),
            [e.title for e in projects], self.recipe_name, self.recipe_variant)
        self.summary_label, self.notes = label, notes
        if summary is None:
            return first
        return assemble_document(layout, project_blocks=project_blocks, experience_blocks=experience_blocks,
                                 summary=summary, skills=skills, section_order=order or None)


def _without_summary(tex: str, layout: Layout) -> str:
    section = layout.section("summary")
    if section is None or section.body not in tex:
        return tex
    return tex.replace(section.body, "\n", 1)


# --- validation ---------------------------------------------------------------------------------------


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("~", " ")).strip()


def validate_dynamic(tex: str, base_layout: Layout, pool: Pool, variants_path: Path) -> Validation:
    """The dynamic validator: the produced document is re-read and checked against what you approved."""
    out = Validation()
    layout = analyze_layout(tex)
    if layout.template_id != base_layout.template_id or layout.problems:
        out.add("output-layout", "; ".join(layout.problems) or f"template changed to {layout.template_id}")
        return out
    if layout.head != base_layout.head or layout.tail != base_layout.tail:
        out.add("identity", "the preamble, header or closing changed")
    base_sections = {s.key: s.body for s in base_layout.sections}
    for section in layout.sections:
        if section.key in {"projects", "experience", "summary", "skills"}:
            continue
        if section.key in base_sections and _squash(section.body) != _squash(base_sections[section.key]):
            out.add("identity", f"section '{section.key}' differs from your base resume")
    allowed = pool.allowed_bullets()
    for kind in ("project", "experience"):
        shape = layout.shapes.get(kind)
        for entry in (shape.entries if shape else []):
            for bullet in entry.bullets:
                if _squash(bullet) not in allowed:
                    out.add("not-approved-text", _squash(bullet)[:120], entry.slots.get("title", ""))
    base_experience = [{k: _squash(v) for k, v in e.slots.items()}
                       for e in (base_layout.shapes["experience"].entries if "experience" in base_layout.shapes else [])]
    new_experience = [{k: _squash(v) for k, v in e.slots.items()}
                      for e in (layout.shapes["experience"].entries if "experience" in layout.shapes else [])]
    if base_experience != new_experience:
        out.add("identity", "experience headers (title, organisation, dates) differ from your base resume")
    titles = {_squash(plain(e.title)) for e in pool.projects}
    for entry in (layout.shapes["project"].entries if "project" in layout.shapes else []):
        title = _squash(plain(entry.slots.get("title", "")))
        stack = _squash(plain(entry.slots.get("stack", "")))
        if title and title not in titles and not any(title in t or t in title for t in titles):
            out.add("unknown-project", title[:80])
        _ = stack
    summary_section = layout.section("summary")
    base_summary = base_layout.section("summary")
    if summary_section is not None and base_summary is not None:
        text = _squash(summary_section.body)
        if text != _squash(base_summary.body) and not is_approved_summary(plain(text), read_variants(variants_path)) \
                and not any(_squash(escape_latex(v.text)) == text for v in read_variants(variants_path) if v.approved):
            out.add("summary", "the summary is neither your base summary nor an approved variant", text[:80])
    skills_section, base_skills = layout.section("skills"), base_layout.section("skills")
    if skills_section is not None and base_skills is not None:
        allowed_items = {_squash(i) for s in parse_skill_spans(base_skills.body) for i in s.items}
        allowed_items |= {_squash(i) for items in pool.extra_skill_items.values() for i in items}
        for span in parse_skill_spans(skills_section.body):
            for item in span.items:
                if _squash(item) not in allowed_items:
                    out.add("skill-not-approved", _squash(item)[:60], span.group)
    for marker in STRAY_MARKERS:
        if marker in tex and marker not in "".join(s.body for s in base_layout.sections) + base_layout.head:
            out.add("stray-marker", marker)
    return out


# --- the run ---------------------------------------------------------------------------------------------


def _estimate_budget(selector: Selector, pool: Pool, settings: DynamicTailoringSettings) -> int:
    """Lines left for entries: a page minus the fixed lines (header, education, skills, summary), judged from the base."""
    base = Selection()
    for entry in pool.entries():
        for fact in entry.facts[: len(entry.raw_entry.bullets) if entry.raw_entry else 0]:
            base.picks.append(Pick(fact.id, entry.id))
    base_lines = selector.estimate_lines(base)
    fixed = max(8, int(settings.page_lines * 0.94) - base_lines)
    return max(10, settings.page_lines - fixed)


def run_dynamic(tailor: "Tailor", job: "JobInput", base_name: str, options: DynamicOptions, *, use_llm: bool,
                folder: Path, version: int, support: DynamicSupport | None = None, pool: Pool | None = None) -> "TailorResult":
    from jobhunt.tailoring.engine import TailorResult

    config = tailor.config
    settings = options.settings or config.tailoring.dynamic
    support = support or dynamic_support(tailor, base_name)
    if not support.can_tailor:
        raise LookupError(f"Dynamic tailoring is not available for '{base_name}': " + "; ".join(support.reasons[:3]))
    layout = support.layout
    assert layout is not None
    pool = pool or build_pool_for(tailor, base_name, support)
    job_terms = job_context(tailor, job, pool, settings)
    scores = score_facts(pool.entries(), job_terms, settings, options.semantic)
    pinned = frozenset(f for f in options.locks if pool.fact(f) is not None)
    selector = Selector(pool, job_terms, scores, settings, pins=pinned, excludes=frozenset(options.excludes),
                        pinned_entries=frozenset(e.id for f in pinned if (e := pool.entry_of(f)) is not None))
    want_plan = settings.use_model_plan if options.plan is None else options.plan
    outcome = plan_module.request_plan(
        _plan_call(tailor, job) if (use_llm or options.plan) and want_plan else None, pool, job_terms, title=job.title,
        company=job.company, description=job.compact, excludes=frozenset(options.excludes),
        enabled=bool(want_plan and (use_llm or options.plan)))
    if outcome.used:
        selector.boosts = {**{f: -1.0 for f in outcome.avoid}, **outcome.boosts}
    variants_path = config.resolve_path(config.tailoring.variants_file)
    composer = Composer(support, pool, selector, job_terms, variants_path, settings,
                        recipe_name=options.recipe_name, recipe_variant=options.recipe_variant)
    selection = selector.build(_estimate_budget(selector, pool, settings))
    result = TailorResult(job.job_id, base_name, "deterministic", "", "ok", version=version,
                          model=tailor._model_name() if outcome.used else "")
    result.input_tokens, result.output_tokens, result.cost_usd = outcome.input_tokens, outcome.output_tokens, outcome.cost_usd
    tex_path = folder / "resume.tex"
    result.tex_path = tex_path
    dropped: list[str] = []
    shortened: list[str] = []
    compiled: CompileResult | None = None
    fill = 0.0
    loops = 0
    margins = page_margins(layout.head)

    def compile_now() -> CompileResult | None:
        tex = composer.compose(selection)
        tex_path.write_text(tex, encoding="utf-8")
        return tailor.compiler.compile(tex_path, folder) if tailor.compiler is not None else None

    if tailor.compiler is None:
        tex = composer.compose(selection)
        tex_path.write_text(tex, encoding="utf-8")
        result.message = "no LaTeX engine: .tex written, PDF not compiled"
    else:
        while loops < settings.fit_loops:
            loops += 1
            compiled = compile_now()
            if compiled is None or not compiled.success:
                break
            if compiled.pages > 1:
                moved = False
                for _ in range(1 + loops // 2):
                    victim = selector.shorten(selection)
                    if victim is not None:
                        shortened.append(victim.fact_id)
                        moved = True
                        continue
                    gone = selector.drop_lowest(selection)
                    if gone is None:
                        break
                    dropped.append(gone.fact_id)
                    moved = True
                if not moved:
                    break
                continue
            fill = content_fill(compiled.pdf_path, *margins)       # type: ignore[arg-type]
            if fill >= settings.fill_target_min:
                break
            snapshot = len(selection.picks)
            if not selector.add_next(selection):
                break
            trial = compile_now()
            loops += 1
            if trial is not None and trial.success and trial.pages == 1:
                compiled = trial
                fill = content_fill(trial.pdf_path, *margins)      # type: ignore[arg-type]
                continue
            rejected = selection.picks.pop()
            selector.blocked.add(rejected.fact_id)
            if len(selection.picks) != snapshot:
                break
        # the last compile may have been a rejected trial: make the files match the final selection
        compiled = compile_now()
        if compiled is not None and compiled.success and compiled.pages == 1:
            fill = content_fill(compiled.pdf_path, *margins)       # type: ignore[arg-type]
    tex = tex_path.read_text(encoding="utf-8")
    validation = validate_dynamic(tex, layout, pool, variants_path)
    result.tex, result.fill, result.dropped = tex, fill, [f"{pool.fact(f).text[:70]}" for f in dropped if pool.fact(f)]
    result.validation = validation.as_dict()
    result.plan = _explain(tailor, job, job_terms, pool, selector, selection, composer, outcome, support, fill, loops,
                           shortened, dropped, tex)
    if compiled is not None:
        result.pages = compiled.pages
    if compiled is not None and not compiled.success:
        result.status, result.message = "failed", f"compile failed: {compiled.log[-300:]}"
    elif compiled is not None and compiled.pages > 1:
        result.status, result.message = "failed", "does not fit on one page after trimming"
    elif not validation.ok:
        result.status = "failed"
        result.message = ("validator: " + "; ".join(v.rule for v in validation.violations[:4])).strip()
    if compiled is not None and compiled.success and result.status != "failed":
        result.pdf_path = compiled.pdf_path
    if not outcome.used and outcome.reason and "not requested" not in outcome.reason:
        result.message = (result.message + " " + outcome.reason).strip()
    return result


def _plan_call(tailor: "Tailor", job: "JobInput"):
    if tailor.client is None:
        return None
    from jobhunt.matching.budget import estimate_cost, estimate_tokens
    from jobhunt.matching.gemini import GeminiError
    from jobhunt.matching.gemini_status import billing_probe_gate, record_gemini_outcome

    def call(system: str, user: str, schema: dict[str, Any]) -> plan_module.PlanReply:
        model = tailor._model_name()
        settings = tailor.config.tailoring
        allowed, _, cooldown_reason = billing_probe_gate(tailor.connection, now=tailor.clock())
        if not allowed:
            raise RuntimeError(cooldown_reason)
        if tailor.guard is not None:
            estimate = estimate_cost(tailor.config.pricing, model, estimate_tokens(system) + estimate_tokens(user), 1200,
                                     tailor.clock().date())
            decision = tailor.guard.check_generate(estimate, interactive=True)
            if not decision:
                raise RuntimeError(f"budget: {decision.reason}")
        thinking = None if model.startswith(("gemini-2.5", "claude")) else tailor.config.models.score_thinking
        try:
            answer = tailor.client.generate_json(model, system_instruction=system, user_text=user, response_schema=schema,
                                                 thinking_level=thinking, max_output_tokens=settings.max_output_tokens,
                                                 temperature=0.0)
        except GeminiError as error:
            record_gemini_outcome(tailor.connection, ok=False, error=error, now=tailor.clock(), probe_attempted=True)
            raise
        cost = 0.0
        if tailor.ledger is not None:
            cost = tailor.ledger.record(model, "tailor", input_tokens=answer.input_tokens,
                                        output_tokens=answer.output_tokens, note=f"job {job.job_id} dynamic plan")
        else:
            record_gemini_outcome(tailor.connection, ok=True, now=tailor.clock())
        return plan_module.PlanReply(answer.text, answer.input_tokens, answer.output_tokens, cost)

    return call


def _explain(tailor: "Tailor", job: "JobInput", terms: JobTerms, pool: Pool, selector: Selector, selection: Selection,
             composer: Composer, outcome: plan_module.PlanOutcome, support: DynamicSupport, fill: float, loops: int,
             shortened: list[str], dropped: list[str], tex: str) -> dict[str, Any]:
    experience, projects = selector.ordered_entries(selection)
    entries = []
    for entry in (*projects, *experience):
        facts = []
        for pick in selector.order_picks(selection, entry.id):
            fact = selector.fact(pick.fact_id)
            score = selector.scores[pick.fact_id]
            facts.append({"fact_id": fact.id, "text": fact.variants[pick.variant].plain, "variant": fact.variants[pick.variant].label,
                          "pinned": pick.pinned, "reason": pick.why, "score": score.as_dict(), "gain": pick.gain,
                          "has_shorter": pick.variant + 1 < len(fact.variants)})
        entries.append({"entry_id": entry.id, "kind": entry.kind, "title": entry.title, "flagship": entry.flagship,
                        "source": entry.source, "facts": facts})
    plain_page = plain(tex)
    covered = terms.matcher.covered(plain_page)
    top = terms.top
    weights = {k: float(v) for k, v in top.items()}
    keywords = list(top)[:16]
    fact_texts = {f.id: f.text for f in pool.all_facts()}
    matched = []
    for term in keywords:
        holder = next((p.fact_id for p in selection.picks if term in selector.scores[p.fact_id].covered), None)
        if holder:
            matched.append({"keyword": term, "fact": holder, "fact_text": fact_texts.get(holder, "")[:140]})
    unavailable = sorted({u for s in selector.scores.values() for u in s.unavailable})
    gaps = evidence_gaps(pool, terms, selection, selector)
    return {
        "recipe": "dynamic", "engine": "dynamic", "engine_version": DYNAMIC_VERSION, "summary_variant": composer.summary_label,
        "keywords": keywords, "matched": matched, "missing": [k for k in keywords if k not in covered],
        "base_coverage": [], "output_coverage": sorted(k for k in keywords if k in covered),
        "fill": round(fill, 3), "notes": [*composer.notes, *selection.notes],
        "advice": {}, "projects_shown": [p.title for p in projects],
        "bullets_base": sum(len(e.facts) for e in pool.entries()), "bullets_output": len(selection.picks),
        "weights": weights, "coverage_weighted": round(weighted_coverage(plain_page, weights), 3),
        "coverage_weighted_base": 0.0, "closing": "",
        "dynamic": {
            "entries": entries, "alternatives": selector.alternatives(selection), "gaps": gaps,
            "plan": outcome.as_dict(), "fill": round(fill, 3), "loops": loops, "shortened": shortened,
            "dropped": [{"fact_id": f, "text": (pool.fact(f).text if pool.fact(f) else "")[:100]} for f in dropped],
            "weights_used": {k: v for k, v in selector.settings.weights.items() if v > 0},
            "unavailable_parts": unavailable, "ordering": selector.settings.ordering,
            "section_order": selector.settings.section_order, "family": terms.family, "level": terms.level,
            "title_terms": sorted(terms.title_terms), "pool": {"projects": len(pool.projects), "facts": len(pool.all_facts()),
                                                               "held_back": pool.held_back},
            "locks": sorted(selector.pins), "excludes": sorted(selector.excludes), "support": support.as_dict(),
            "limits": {"min_projects": selector.settings.min_projects, "max_projects": selector.settings.max_projects,
                       "max_bullets_per_entry": selector.settings.max_bullets_per_entry},
        },
    }


def cache_key(tailor: "Tailor", job: "JobInput", base_name: str, pool: Pool, options: DynamicOptions, use_llm: bool) -> str:
    settings = options.settings or tailor.config.tailoring.dynamic
    plan_on = bool((settings.use_model_plan if options.plan is None else options.plan) and use_llm and tailor.client is not None)
    from jobhunt.tailoring.engine import ticks_hash

    material = "|".join([
        str(job.job_id), job.description_hash, ticks_hash(tailor.bases), base_name, DYNAMIC_VERSION, pool_signature(pool),
        json.dumps(asdict(settings), sort_keys=True, default=str),
        ",".join(sorted(f for f in options.locks if pool.fact(f))), ",".join(sorted(f for f in options.excludes if pool.fact(f))), str(plan_on), plan_module.PLAN_VERSION if plan_on else "-",
        options.recipe_name, options.recipe_variant,
        json.dumps([(v.id, v.approved, v.text) for v in read_variants(tailor.config.resolve_path(tailor.config.tailoring.variants_file))])])
    return hashlib.sha256(material.encode()).hexdigest()[:24]


def preview_gaps(tailor: "Tailor", job: "JobInput", base_name: str, options: DynamicOptions | None = None) -> dict[str, Any]:
    """Evidence gaps for one job without compiling: the same pool, terms and selection as a real run (line estimate only)."""
    options = options or DynamicOptions()
    settings = options.settings or tailor.config.tailoring.dynamic
    support = dynamic_support(tailor, base_name)
    if not support.can_tailor:
        return {"ready": False, "reasons": support.reasons, "gaps": []}
    pool = build_pool_for(tailor, base_name, support)
    terms = job_context(tailor, job, pool, settings)
    scores = score_facts(pool.entries(), terms, settings, options.semantic)
    selector = Selector(pool, terms, scores, settings, pins=frozenset(options.locks), excludes=frozenset(options.excludes))
    selection = selector.build(_estimate_budget(selector, pool, settings))
    return {"ready": True, "reasons": [], "gaps": evidence_gaps(pool, terms, selection, selector, limit=12),
            "terms": list(terms.top)[:12], "pool": {"projects": len(pool.projects), "facts": len(pool.all_facts())}}


def support_report(tailor: "Tailor") -> list[dict[str, Any]]:
    """Per base resume: can dynamic mode use it, and if not, why (shown in Settings and in the tailor view)."""
    return [{"base": name, **dynamic_support(tailor, name).as_dict()} for name in tailor.bases.docs]


__all__ = ["DYNAMIC_VERSION", "DynamicOptions", "SECTION_PRESETS", "build_pool_for", "cache_key", "choose_skills",
           "choose_summary", "dynamic_support", "preview_gaps", "run_dynamic", "support_report", "validate_dynamic"]
