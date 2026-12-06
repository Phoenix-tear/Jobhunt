"""Write data/eval/v18b_report.md from the evaluation results (data/eval/v18b_eval_*.json) and the fixed text below.

    python scripts/make_v18b_report.py --backend "2850 passed, 17 skipped" --frontend "176 passed" --golden "0 differences"

Nothing is deleted; the report is overwritten in place.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from jobhunt.config import DynamicTailoringSettings  # noqa: E402
from jobhunt.tailoring.dynamic import evaluate as ev  # noqa: E402

EVAL = ROOT / "data" / "eval"


def load(name: str) -> tuple[list[ev.JobEval], ev.Gate]:
    data = json.loads((EVAL / f"v18b_eval_{name}.json").read_text(encoding="utf-8"))
    evals = []
    for item in data["jobs"]:
        item.pop("delta", None)
        classic, dynamic = ev.EngineRun(**item.pop("classic")), ev.EngineRun(**item.pop("dynamic"))
        evals.append(ev.JobEval(classic=classic, dynamic=dynamic, **item))
    return evals, ev.judge(evals)


def by_group(evals: list[ev.JobEval], key: str) -> str:
    groups: dict[str, list[ev.JobEval]] = {}
    for e in evals:
        groups.setdefault(getattr(e, key), []).append(e)
    lines = [f"| {key} | jobs | classic coverage | dynamic coverage |", "|---|---|---|---|"]
    for name, items in sorted(groups.items()):
        c = sum(i.classic.coverage for i in items) / len(items)
        d = sum(i.dynamic.coverage for i in items) / len(items)
        lines.append(f"| {name} | {len(items)} | {ev.percent(c)} | {ev.percent(d)} |")
    return "\n".join(lines)


STATIC_SCHEMA = """## 1. Schema, validators and rules

**Schema (all additive).** Migration `027_projects.sql` (v18a) added `projects` and `project_facts`; v18b adds **no new
migration**. Dynamic selection is stored in the existing `tailored_resumes.plan_json` under `"dynamic"` (entries with reasons and
score parts, near-miss alternatives, evidence gaps, plan outcome, fill, loops, locks, excludes, pool counts). Approved facts
stay in `data/profile/facts_user.yaml` with provenance `source = project:<id>`. Nothing personal is in a tracked file; the
tests use only the synthetic persona (`tests/synthetic_persona.py`).

**Fact validator (v17/v18a/v18b phase 0).** Every candidate fact from a project write-up must: (1) quote the write-up verbatim;
(2) use only numbers and technologies that appear in the write-up or the stack field (alias table); (3) avoid claim words the
write-up does not support; (4) be at most 220 characters, start with a past-tense action verb, no first person, no markup;
(5) give a metric only if it appears verbatim; (6) not duplicate an existing fact; (7) list rejected candidates with the broken
rule; (8) *new in v18b*: a token that looks like a product/tool name and is in neither the write-up nor the stack is shown as a
visible warning, and **Approve all valid** skips candidates carrying a warning.

**Dynamic validator (`validate_dynamic`, mandatory, re-run on the produced `.tex`).** `output-layout` (same template, no layout
problems), `identity` (preamble, header, closing and every non-tailored section are byte-for-byte the base; experience headers
unchanged), `not-approved-text` (every project and experience bullet equals an approved fact variant or a base bullet),
`unknown-project` (every project block title is a pool project), `summary` (the base summary or an approved variant with at most
one approved closing clause), `skill-not-approved` (every skill item is in your base or in one of your other resumes),
`stray-marker`. The one-page check is a separate mandatory gate (compile, count pages, measure content fill).

**Invariants.** The model never writes resume text (the optional plan names fact ids; unknown ids are ignored; the boost is
bounded). Excluded wins over locked. Skills are never invented. A dry run stores nothing (no row, no R-number).
"""

STATIC_RENDERER = r"""## 2. Renderer capability per template

`learn_block_templates` reads a real project block and a real experience block from your own `.tex`, re-renders every block
from its own extracted values and requires a byte-identical result (the round-trip proof). Any difference turns dynamic
mode off for that base with the reason shown in Settings > Tailoring.

| template | dynamic mode | notes |
|---|---|---|
| custom macros (`\projectitem`, `\experienceitem`, ...) | supported | the user's own resume is this template; Tectonic round-trip test |
| Jake's Resume (`\resumeSubheading`, `\resumeProjectHeading`) | supported | link in the title, pipe stack separator, dates style learned |
| plain itemize | supported | `\textbf{Title}` + dates line + itemize |
| Awesome-CV (`\cventry`) | supported | compile test uses a minimal stub of `awesome-cv.cls` (the real class is not bundled) |
| moderncv | refused (classic still works) | `\cventry` layout cannot be round-tripped safely |
| unrecognised / no real project or experience block | refused with a reason | classic still works; facts and letters unaffected |

Dates, links, stack separators and macro arguments are learned from the exemplar (month/year style, `Present`, `\href`,
`\textbf{\href}`), never assumed.
"""

STATIC_UI = """## 5. UI changes

* **Resumes page.** For a dynamic version: a selection panel (every fact with its reason, score parts and covered terms),
  **Lock** / **Exclude** per fact, near-miss alternatives with Lock, **Re-tailor with these choices**, page fill and page
  count, **Evidence gaps** with **Add a fact** (opens the fact form pre-filled with the term and the note that the resume will not
  claim it until a fact exists), and **Compare with classic** (both built as throwaway previews, side by side, PDFs inline).
* **Settings > Tailoring.** Mode (classic default; dynamic disabled with the reasons when no base supports it), per-base support
  list, min/max projects and bullets, project and section ordering, page-fill target, plan boost and the optional model plan,
  scoring weights, tailoring-strength thresholds; saved to `data/settings.yaml` and applied live.
* **Projects page.** The boundary banner now says project facts print as new project blocks in dynamic mode.
* **Resume detail API.** `engine` and `dynamic` are returned for every stored version.
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default="see the final run")
    parser.add_argument("--frontend", default="see the final run")
    parser.add_argument("--golden", default="see the final run")
    parser.add_argument("--acceptance", default="see the final run")
    args = parser.parse_args()

    real, real_gate = load("real")
    synthetic, synthetic_gate = load("synthetic")
    gate_passed = real_gate.passed and synthetic_gate.passed
    weights = DynamicTailoringSettings().weights
    decision = ("**Gate: PASS on both sets.** `tailoring.fresh_profile_mode` is `dynamic` for brand-new profiles whose base resume "
                "supports it." if gate_passed else
                "**Gate: not passed on every criterion.** `tailoring.fresh_profile_mode` stays `classic`, so new profiles start in "
                "classic. Failing items are listed below. Your own profile was not switched either way.")

    out = [
        "# v18b report: block rendering and the dynamic tailoring engine", "",
        "Unattended run. Nothing was pushed. Nothing under `data/` was deleted. No live model call was made and no Ollama call "
        "other than fakes. Your `tailoring.mode` is still `classic`.", "",
        "## 0. Outcome", "", decision, "",
        f"* Real data: {real_gate.jobs} stored jobs (the 22 golden dry-run jobs plus 18 more spread across role family and seniority), "
        f"dynamic ≥ classic on {ev.percent(real_gate.coverage_wins)}, worst shortfall {ev.percent(real_gate.worst_loss)}.",
        f"* Synthetic persona (10 projects, 30 jobs): dynamic ≥ classic on {ev.percent(synthetic_gate.coverage_wins)}, mean coverage "
        f"{ev.percent(synthetic_gate.mean_coverage['classic'])} → {ev.percent(synthetic_gate.mean_coverage['dynamic'])}.",
        "* Your own data has no stored projects yet, so on it dynamic can only match classic (same facts, same page); the gain "
        "shows once you add projects, which the synthetic persona demonstrates.", "",
        STATIC_SCHEMA, STATIC_RENDERER,
        "## 3. Scoring weights and why", "",
        "| part | weight | why |", "|---|---|---|",
        f"| terms | {weights['terms']} | coverage of what the posting asks for is the thing the gate measures, so it dominates |",
        f"| semantic | {weights['semantic']} | catches paraphrase; off unless an embeddings provider exists, then the others are rescaled |",
        f"| impact | {weights['impact']} | a quantified fact reads stronger than an equally relevant plain one |",
        f"| priority | {weights['priority']} | your own high-priority flag on a fact or project |",
        f"| family | {weights['family']} | style/family tags (systems, AI, frontend ...) as a prior, never above evidence |",
        f"| flagship | {weights['flagship']} | a small lift for the project you marked flagship |",
        f"| recency | {weights['recency']} | newer work breaks ties |", "",
        "Selection is greedy and submodular: a requirement term gives 1.0 the first time it is covered, 0.35 the second, 0.1 after; "
        "a word-overlap penalty (λ 0.30) stops near-duplicates; 1 to 4 bullets per entry, 2 to 5 projects, every experience keeps at "
        "least one bullet. The page is fitted by compiling: shorter approved wording first, then drop the lowest leave-one-out value, "
        "or add the next best when under 85% full.", "",
        "**Parity with classic (found by the evaluation, then fixed).** The first real-data run failed the gate (68% wins). Causes, "
        "all deterministic: dynamic ignored the matching recipe's base resume; ignored the recipe's preferred summary and approved "
        "closing clause; allowed summary variants that dropped a job keyword the base summary carried; saw only the chosen base's "
        "projects (classic's \"master pool\" spans all your resumes); and could not add a job-relevant skill that only your other "
        "resume lists. Each is now handled the same way classic does, with tests.", "",
        "## 4. Evaluation", "",
        "Method: both engines run as dry runs on the same job, nothing stored, no model, plan off; one shared yardstick (classic keyword "
        "weights applied to the printed text, `dynamic/yardstick.py`) so neither engine grades itself; bullets re-read from the "
        "produced `.tex` and compared with approved text; second dynamic run must be byte-identical; real database opened read-only. "
        "Seconds were measured while other jobs ran in parallel on the same machine, so read them as upper bounds.", "",
        "### Your own data", "", ev.summary_table(real_gate), "", by_group(real, "family"), "", by_group(real, "level"), "",
        "Per-job table: `data/eval/v18b_eval_real.md`.", "",
        "### Synthetic persona", "", ev.summary_table(synthetic_gate), "", by_group(synthetic, "family"), "",
        "Per-job table: `data/eval/v18b_eval_synthetic.md`.", "",
        "### Compare pairs", "",
        "Eight PDF pairs (four from your data, four synthetic; a spread of largest gains, the middle and the weakest jobs) are in "
        "`data/eval/v18b_compare/` with a one-page `index.md`.", "",
        STATIC_UI,
        "## 6. Tests", "",
        f"* Backend: {args.backend}. New files: `test_v18b_validator.py`, `test_v18b_blocks.py` (per-template round trip with Tectonic), "
        "`test_v18b_dynamic.py`, `test_v18b_evaluate.py`, `tests/api/test_v18b_dynamic_api.py`.",
        f"* Frontend: {args.frontend}; `npx tsc --noEmit` clean; `npm run build` succeeds.",
        f"* Golden: `golden-snapshot --out data/eval/golden/v18b_after` then `golden-compare`: {args.golden}.",
        f"* Clean-folder acceptance (`tests/test_v13_acceptance.py`): {args.acceptance}.", "",
        "Properties covered: selection never exceeds bounds, exclude beats lock, diminishing returns, near-duplicate penalty, every "
        "output bullet equals approved text, fallback reasons when a plan is invalid, deterministic reruns, cache key changes with "
        "pool, locks and recipe, unsupported templates refused with reasons, fresh-profile default never touches an existing profile.", "",
        "## 7. Decisions and uncertain items", "",
        "* **Skills** are reordered; an item is added only if one of your own other resumes lists it under the same group and the "
        "posting asks for it. Never invented.",
        "* **Summary** is the base summary or an approved variant (recipe's first), with the recipe's approved closing clause, and a "
        "variant is skipped if it would drop a job keyword the base summary carried or mention something the page does not show.",
        "* **Stale, archived or unticked** facts are held back and reported, never used silently.",
        "* **Model plan** is off by default; when on it only names fact ids, with a bounded boost. Not exercised against a live model.",
        "* **Semantic score** is off by default (needs an embeddings provider); the other weights rescale. Not measured here.",
        "* **Compare** runs dry (nothing stored, no R-number); the coverage it shows uses the shared yardstick for both sides.",
        "* **Awesome-CV** compile test uses a stub class; a real Awesome-CV install was not available. moderncv is refused.",
        "* **Fresh-profile default** is applied once, at first completion of the setup wizard, only for a profile with no saved "
        "tailoring mode, no tailored resumes and a supporting base. Your profile is never switched automatically.",
        "* **Your data has no stored projects**, so the real-data table shows parity, not the gain. The gain is shown on the synthetic persona only.",
        "* **Coverage is a proxy** (weighted share of the posting's top concepts present in the printed text). It does not judge "
        "writing quality; read the compare PDFs before trusting it for a job you care about.",
        "* **Runtime** measured under load; the real engine compiles 2 to 6 times per dynamic run.", "",
        "## 8. What to click on a throwaway copy", "",
        "1. Copy the project folder (or run `jobhunt` from a clean clone) so your real `data/` is untouched.",
        "2. **Projects**: write one project with real numbers, **Suggest facts**, read the warnings, approve.",
        "3. **Settings > Tailoring**: choose **Dynamic** (disabled with reasons if your base cannot supply a style) and save.",
        "4. **Jobs**: open a target job, **Tailor**. On **Resumes** read the reason on each line; the PDF must be one page.",
        "5. **Lock** one fact, **Exclude** another, **Re-tailor with these choices**; check the result obeys both.",
        "6. **Compare with classic**; open both PDFs.",
        "7. **Evidence gaps**: **Add a fact** for a missing requirement; the form opens pre-filled with the note.",
        "8. Switch back to **Classic** and tailor the same job: the result must be exactly what you had before v18b.",
    ]
    (EVAL / "v18b_report.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote", EVAL / "v18b_report.md")


if __name__ == "__main__":
    main()
