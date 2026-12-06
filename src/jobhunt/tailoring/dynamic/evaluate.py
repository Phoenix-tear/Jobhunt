"""Offline evaluation of dynamic tailoring against classic (the v18b gate).

Both engines are run as dry runs (nothing is stored) on the same jobs and measured with the same yardstick.
No model is called; the plan is off, so every number is deterministic and reproducible.

Gate (all must hold for fresh profiles to default to dynamic):
  * dynamic coverage >= classic coverage on at least 80% of the jobs,
  * dynamic coverage is never more than 5 percentage points below classic on any job,
  * validator pass, one-page and no-fabrication are 100%,
  * output is deterministic (a second run gives byte-identical LaTeX).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jobhunt.tailoring.blocks import analyze_layout
from jobhunt.tailoring.dynamic.engine import build_pool_for, dynamic_support, validate_dynamic
from jobhunt.tailoring.dynamic.yardstick import Yardstick
from jobhunt.tailoring.engine import job_from_db
from jobhunt.tailoring.texdoc import plain, render

if TYPE_CHECKING:
    from jobhunt.tailoring.engine import Tailor, TailorResult

COVERAGE_WIN_SHARE = 0.80          # dynamic >= classic on at least this share of jobs
MAX_COVERAGE_LOSS = 0.05           # ... and never lower by more than this on any single job
ENGINES = ("classic", "dynamic")


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("~", " ")).strip()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass
class EngineRun:
    """One engine's output for one job, measured with the shared yardstick."""

    engine: str
    status: str = "unavailable"
    message: str = ""
    pages: int = 0
    fill: float = 0.0
    validator_ok: bool = False
    coverage: float = 0.0                 # shared yardstick (classic keyword weights)
    own_coverage: float = 0.0             # the engine's own figure, for information
    bullets: int = 0
    distinct_bullets: int = 0
    projects: list[str] = field(default_factory=list)
    fabricated: list[str] = field(default_factory=list)
    revalidation: list[str] = field(default_factory=list)
    seconds: float = 0.0
    tex_hash: str = ""
    pdf: str | None = None

    @property
    def usable(self) -> bool:
        return self.status in {"ok", "cached", "fallback"} and bool(self.tex_hash)


@dataclass
class JobEval:
    job_id: int
    title: str
    family: str
    level: str
    classic: EngineRun
    dynamic: EngineRun
    deterministic: bool | None = None       # None = not checked

    @property
    def delta(self) -> float:
        return round(self.dynamic.coverage - self.classic.coverage, 3)


@dataclass
class Gate:
    jobs: int
    compared: int
    coverage_wins: float                    # share of jobs where dynamic >= classic
    worst_loss: float                       # largest shortfall (0 when none)
    worst_job: int | None
    validator_rate: float
    one_page_rate: float
    no_fabrication_rate: float
    deterministic_rate: float
    mean_coverage: dict[str, float]
    mean_fill: dict[str, float]
    mean_distinct: dict[str, float]
    mean_seconds: dict[str, float]
    failing: list[str]

    @property
    def passed(self) -> bool:
        return not self.failing


# --- measuring one run ----------------------------------------------------------------------------------------------


def extract_bullets(tex: str) -> list[str]:
    """Every project and experience bullet that is printed, exactly as written in the LaTeX source."""
    layout = analyze_layout(tex)
    out: list[str] = []
    for kind in ("project", "experience"):
        shape = layout.shapes.get(kind)
        for entry in (shape.entries if shape else []):
            out.extend(entry.bullets)
    return out


def allowed_text(tailor: "Tailor") -> tuple[set[str], dict[str, Any]]:
    """Everything the resume may print as a bullet: base resume bullets and every approved fact variant."""
    allowed: set[str] = set()
    pools: dict[str, Any] = {}
    for name, doc in tailor.bases.docs.items():
        layout = analyze_layout(render(doc))
        for kind in ("project", "experience"):
            shape = layout.shapes.get(kind)
            for entry in (shape.entries if shape else []):
                allowed.update(_squash(b) for b in entry.bullets)
        support = dynamic_support(tailor, name)
        if support.can_tailor:
            try:
                pool = build_pool_for(tailor, name, support)
            except Exception:  # noqa: BLE001 - an unsupported base simply contributes no pool
                continue
            pools[name] = (support, pool)
            allowed.update(pool.allowed_bullets())
    return allowed, pools


def measure(result: "TailorResult", engine: str, seconds: float, yardstick: Yardstick, allowed: set[str],
            pools: dict[str, Any], variants_path: Path | None) -> EngineRun:
    run = EngineRun(engine=engine, status=result.status, message=(result.message or "")[:200], pages=result.pages,
                    fill=round(result.fill, 3), validator_ok=bool((result.validation or {}).get("ok")), seconds=round(seconds, 2))
    plan = result.plan or {}
    run.own_coverage = float(plan.get("coverage_weighted") or 0.0)
    run.projects = list(plan.get("projects_shown", []))
    run.pdf = str(result.pdf_path) if result.pdf_path and Path(result.pdf_path).is_file() else None
    if not result.tex:
        return run
    run.tex_hash = _sha(result.tex)
    run.coverage = round(yardstick.coverage(result.tex), 3)
    bullets = [_squash(b) for b in extract_bullets(result.tex)]
    run.bullets = len(bullets)
    run.distinct_bullets = len(set(bullets))
    run.fabricated = [b[:100] for b in bullets if b not in allowed]
    if engine == "dynamic" and result.base in pools:
        support, pool = pools[result.base]
        verdict = validate_dynamic(result.tex, support.layout, pool, variants_path or Path("."))
        run.revalidation = [f"{v.rule}: {v.offending}"[:120] for v in verdict.violations]
    return run


def run_engine(tailor: "Tailor", job_id: int, engine: str, folder: Path, yardstick: Yardstick, allowed: set[str],
               pools: dict[str, Any], variants_path: Path | None) -> tuple[EngineRun, "TailorResult | None"]:
    folder.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    try:
        result = tailor.tailor(job_id, use_llm=False, dry_run_dir=folder, mode=engine)
    except LookupError as error:
        return EngineRun(engine=engine, status="unavailable", message=str(error)[:200]), None
    return measure(result, engine, time.perf_counter() - start, yardstick, allowed, pools, variants_path), result


def evaluate_job(tailor: "Tailor", job_id: int, work: Path, allowed: set[str], pools: dict[str, Any],
                 variants_path: Path | None, *, check_determinism: bool = True, family: str = "", level: str = "") -> JobEval:
    job = job_from_db(tailor.connection, job_id)
    yardstick = Yardstick.for_job(job.title, job.description)
    classic, _ = run_engine(tailor, job_id, "classic", work / str(job_id) / "classic", yardstick, allowed, pools, variants_path)
    dynamic, dyn_result = run_engine(tailor, job_id, "dynamic", work / str(job_id) / "dynamic", yardstick, allowed, pools, variants_path)
    deterministic: bool | None = None
    if check_determinism and dyn_result is not None:
        again, _ = run_engine(tailor, job_id, "dynamic", work / str(job_id) / "dynamic_repeat", yardstick, allowed, pools, variants_path)
        deterministic = again.tex_hash == dynamic.tex_hash and bool(dynamic.tex_hash)
    return JobEval(job_id=job_id, title=job.title, family=family, level=level, classic=classic, dynamic=dynamic,
                   deterministic=deterministic)


# --- the gate -------------------------------------------------------------------------------------------------------


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 3) if values else 0.0


def _rate(flags: list[bool]) -> float:
    return round(sum(1 for f in flags if f) / len(flags), 3) if flags else 0.0


def judge(evals: list[JobEval]) -> Gate:
    """Apply the pass criteria. A job where dynamic could not run counts against it."""
    dyn = [e.dynamic for e in evals]
    comparable = [e for e in evals if e.classic.usable and e.dynamic.usable]
    wins = [e.dynamic.coverage + 1e-9 >= e.classic.coverage for e in comparable]
    losses = [(round(e.classic.coverage - e.dynamic.coverage, 3), e.job_id) for e in comparable]
    worst_loss, worst_job = max(losses, default=(0.0, None))
    worst_loss = max(worst_loss, 0.0)
    checked = [e.deterministic for e in evals if e.deterministic is not None]
    gate = Gate(
        jobs=len(evals), compared=len(comparable), coverage_wins=_rate(wins), worst_loss=worst_loss,
        worst_job=worst_job if worst_loss > 0 else None,
        validator_rate=_rate([d.validator_ok and not d.revalidation for d in dyn]),
        one_page_rate=_rate([d.pages == 1 for d in dyn]),
        no_fabrication_rate=_rate([d.usable and not d.fabricated for d in dyn]),
        deterministic_rate=_rate([bool(c) for c in checked]) if checked else 0.0,
        mean_coverage={"classic": _mean([e.classic.coverage for e in comparable]), "dynamic": _mean([e.dynamic.coverage for e in comparable])},
        mean_fill={"classic": _mean([e.classic.fill for e in comparable]), "dynamic": _mean([e.dynamic.fill for e in comparable])},
        mean_distinct={"classic": _mean([e.classic.distinct_bullets for e in comparable]),
                       "dynamic": _mean([e.dynamic.distinct_bullets for e in comparable])},
        mean_seconds={"classic": _mean([e.classic.seconds for e in evals]), "dynamic": _mean([e.dynamic.seconds for e in evals])},
        failing=[],
    )
    if len(comparable) < len(evals):
        gate.failing.append(f"dynamic or classic could not run on {len(evals) - len(comparable)} job(s): "
                            + ", ".join(str(e.job_id) for e in evals if e not in comparable))
    if comparable and gate.coverage_wins < COVERAGE_WIN_SHARE:
        gate.failing.append(f"dynamic coverage >= classic on {gate.coverage_wins:.0%} of jobs (needs {COVERAGE_WIN_SHARE:.0%})")
    if gate.worst_loss > MAX_COVERAGE_LOSS + 1e-9:
        gate.failing.append(f"job {gate.worst_job}: dynamic coverage {gate.worst_loss:.0%} below classic (limit {MAX_COVERAGE_LOSS:.0%})")
    for label, rate in (("validator pass", gate.validator_rate), ("one page", gate.one_page_rate),
                        ("no fabrication", gate.no_fabrication_rate)):
        if rate < 1.0:
            bad = [str(e.job_id) for e in evals if _failed(e.dynamic, label)]
            gate.failing.append(f"{label} {rate:.0%} (needs 100%); jobs: {', '.join(bad)}")
    if gate.deterministic_rate < 1.0:
        gate.failing.append(f"determinism {gate.deterministic_rate:.0%} (needs 100%)")
    return gate


def _failed(run: EngineRun, label: str) -> bool:
    if label == "validator pass":
        return not (run.validator_ok and not run.revalidation)
    if label == "one page":
        return run.pages != 1
    return not run.usable or bool(run.fabricated)


# --- balanced job choice --------------------------------------------------------------------------------------------


def pick_balanced(candidates: list[tuple[int, str, str]], fixed: list[int], total: int) -> list[int]:
    """`fixed` jobs first, then fill to `total` so every (family, level) cell is as even as possible.

    `candidates` are (job_id, family, level), already ordered; ties are broken by an even stride through each
    cell's list so the choice is spread across the data and never depends on chance.
    """
    by_cell: dict[tuple[str, str], list[int]] = {}
    cell_of: dict[int, tuple[str, str]] = {}
    for job_id, family, level in candidates:
        by_cell.setdefault((family, level), []).append(job_id)
        cell_of[job_id] = (family, level)
    chosen = list(dict.fromkeys(fixed))
    counts = {cell: 0 for cell in by_cell}
    for job_id in chosen:
        if job_id in cell_of:
            counts[cell_of[job_id]] += 1
    cursor = {cell: 0 for cell in by_cell}
    for cell, ids in by_cell.items():
        stride = max(1, len(ids) // 40)
        by_cell[cell] = [i for i in ids[::stride] if i not in chosen] or [i for i in ids if i not in chosen]
    while len(chosen) < total:
        open_cells = [c for c in by_cell if cursor[c] < len(by_cell[c])]
        if not open_cells:
            break
        cell = min(open_cells, key=lambda c: (counts[c], c))
        chosen.append(by_cell[cell][cursor[cell]])
        cursor[cell] += 1
        counts[cell] += 1
    return chosen


def real_candidates(connection: sqlite3.Connection, limit_per_cell: int = 400) -> list[tuple[int, str, str]]:
    """Open, described jobs of the families and levels the profile targets, ordered by id."""
    rows = connection.execute(
        """SELECT j.id AS id, COALESCE(r.role_family, 'other') AS family, COALESCE(r.seniority_level, 'unspecified') AS level
           FROM jobs j JOIN job_relevance r ON r.job_id = j.id
           WHERE length(COALESCE(j.description_text, '')) >= 600 AND r.gate_status IN ('target', 'maybe')
           ORDER BY j.id""").fetchall()
    seen: dict[tuple[str, str], int] = {}
    out: list[tuple[int, str, str]] = []
    for row in rows:
        cell = (row["family"], row["level"])
        seen[cell] = seen.get(cell, 0) + 1
        if seen[cell] <= limit_per_cell * 10:
            out.append((int(row["id"]), row["family"], row["level"]))
    return out


# --- reports --------------------------------------------------------------------------------------------------------


def percent(value: float) -> str:
    return f"{value * 100:.0f}%"


def table(evals: list[JobEval]) -> str:
    lines = ["| job | family | level | classic cov | dynamic cov | Δ | classic facts | dynamic facts | fill c/d | pages c/d | valid | secs c/d |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in evals:
        c, d = e.classic, e.dynamic
        lines.append(
            f"| {e.job_id} | {e.family} | {e.level} | {percent(c.coverage)} | {percent(d.coverage)} | {e.delta * 100:+.0f} | "
            f"{c.distinct_bullets} | {d.distinct_bullets} | {c.fill:.2f}/{d.fill:.2f} | {c.pages}/{d.pages} | "
            f"{'yes' if d.validator_ok and not d.revalidation else 'NO'} | {c.seconds:.1f}/{d.seconds:.1f} |")
    return "\n".join(lines)


def summary_table(gate: Gate) -> str:
    rows = [
        ("Jobs measured", f"{gate.jobs} ({gate.compared} comparable)"),
        ("Dynamic coverage ≥ classic", f"{percent(gate.coverage_wins)} of jobs (needs ≥ 80%)"),
        ("Worst single-job shortfall", f"{percent(gate.worst_loss)} (limit 5%)"),
        ("Mean coverage classic → dynamic", f"{percent(gate.mean_coverage['classic'])} → {percent(gate.mean_coverage['dynamic'])}"),
        ("Mean distinct facts classic → dynamic", f"{gate.mean_distinct['classic']:.1f} → {gate.mean_distinct['dynamic']:.1f}"),
        ("Mean page fill classic → dynamic", f"{gate.mean_fill['classic']:.2f} → {gate.mean_fill['dynamic']:.2f}"),
        ("Validator pass (dynamic, re-checked)", percent(gate.validator_rate)),
        ("One page (dynamic)", percent(gate.one_page_rate)),
        ("No fabrication (dynamic)", percent(gate.no_fabrication_rate)),
        ("Deterministic (byte-identical rerun)", percent(gate.deterministic_rate)),
        ("Mean seconds per job classic / dynamic", f"{gate.mean_seconds['classic']:.1f} / {gate.mean_seconds['dynamic']:.1f}"),
        ("Gate", "PASS" if gate.passed else "FAIL"),
    ]
    out = ["| measure | result |", "|---|---|", *[f"| {a} | {b} |" for a, b in rows]]
    if gate.failing:
        out += ["", "Failing:", *[f"- {item}" for item in gate.failing]]
    return "\n".join(out)


def to_json(evals: list[JobEval], gate: Gate) -> str:
    return json.dumps({"gate": {**asdict(gate), "passed": gate.passed}, "jobs": [asdict(e) | {"delta": e.delta} for e in evals]},
                      indent=2, sort_keys=True)


def choose_pairs(evals: list[JobEval], count: int) -> list[JobEval]:
    """A spread, not a cherry-pick: the biggest gains, the middle, and the weakest jobs."""
    usable = [e for e in evals if e.classic.pdf and e.dynamic.pdf]
    ranked = sorted(usable, key=lambda e: (-e.delta, e.job_id))
    if len(ranked) <= count:
        return ranked
    gains = count // 2
    low = max(1, count // 4)
    middle_count = count - gains - low
    middle_start = (len(ranked) - middle_count) // 2
    picks = ranked[:gains] + ranked[middle_start:middle_start + middle_count] + ranked[-low:]
    unique = {e.job_id: e for e in picks}
    return list(unique.values())[:count]


def copy_pair(evaluation: JobEval, target: Path, prefix: str) -> tuple[str, str]:
    target.mkdir(parents=True, exist_ok=True)
    names = []
    for run in (evaluation.classic, evaluation.dynamic):
        name = f"{prefix}_{evaluation.job_id}_{run.engine}.pdf"
        shutil.copyfile(run.pdf, target / name)          # type: ignore[arg-type]
        names.append(name)
    return names[0], names[1]


def pairs_index(rows: list[tuple[str, JobEval, tuple[str, str]]]) -> str:
    lines = ["# v18b compare pairs", "",
             "Each pair is the same job built by classic and by dynamic from the same approved facts. The set is a spread "
             "(largest gains, a middle slice, weakest jobs), not a hand-pick.", "",
             "| set | job | family | level | classic coverage | dynamic coverage | classic PDF | dynamic PDF | projects shown by dynamic |",
             "|---|---|---|---|---|---|---|---|---|"]
    for label, e, (classic_pdf, dynamic_pdf) in rows:
        projects = "; ".join(e.dynamic.projects) or "none"
        lines.append(f"| {label} | {e.job_id} | {e.family} | {e.level} | {percent(e.classic.coverage)} | {percent(e.dynamic.coverage)} | "
                     f"[{classic_pdf}]({classic_pdf}) | [{dynamic_pdf}]({dynamic_pdf}) | {projects} |")
    return "\n".join(lines) + "\n"
