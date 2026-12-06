"""v18b evaluation gate: classic vs dynamic tailoring, offline, no model calls, nothing stored.

    python scripts/eval_v18b.py real        # 40 stored jobs on your own data (read-only database)
    python scripts/eval_v18b.py synthetic   # the 10-project synthetic persona and its 30 jobs
    python scripts/eval_v18b.py pairs       # copy 8 compare PDF pairs and write the one-page index

Outputs go under data/eval/ (nothing under data/ is ever deleted):
    v18b_eval_<set>.json, v18b_eval_<set>.md, v18b_compare/, v18b_work/<set>/ (scratch dry-run files)
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from jobhunt.config import load_config  # noqa: E402
from jobhunt.matching.golden import V7_22_JOB_IDS  # noqa: E402
from jobhunt.tailoring.dynamic import evaluate as ev  # noqa: E402
from jobhunt.tailoring.engine import Tailor  # noqa: E402
from jobhunt.tailoring.latex import SubprocessCompiler  # noqa: E402

EVAL_DIR = ROOT / "data" / "eval"
REAL_TOTAL = 40


def _write(name: str, evals: list[ev.JobEval], gate: ev.Gate, heading: str) -> None:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / f"v18b_eval_{name}.json").write_text(ev.to_json(evals, gate), encoding="utf-8")
    text = f"# {heading}\n\n{ev.summary_table(gate)}\n\n## Per job\n\n{ev.table(evals)}\n"
    (EVAL_DIR / f"v18b_eval_{name}.md").write_text(text, encoding="utf-8")
    print(text)


def run_real(only: list[int] | None = None) -> None:
    config = load_config()
    database = Path(config.database_file).resolve()
    connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)       # read-only: proves dry runs store nothing
    connection.row_factory = sqlite3.Row
    candidates = ev.real_candidates(connection)
    levels = {job_id: (family, level) for job_id, family, level in candidates}
    chosen = only or ev.pick_balanced(candidates, list(V7_22_JOB_IDS), REAL_TOTAL)
    for job_id in chosen:
        if job_id not in levels:
            row = connection.execute("SELECT COALESCE(role_family, 'other') f, COALESCE(seniority_level, 'unspecified') l "
                                     "FROM job_relevance WHERE job_id = ?", (job_id,)).fetchone()
            levels[job_id] = (row["f"], row["l"]) if row else ("other", "unspecified")
    tailor = Tailor(connection, config, SubprocessCompiler(ROOT), None)
    allowed, pools = ev.allowed_text(tailor)
    variants_path = config.resolve_path(config.tailoring.variants_file)
    work = EVAL_DIR / "v18b_work" / "real"
    evals = []
    for number, job_id in enumerate(chosen, start=1):
        family, level = levels[job_id]
        evals.append(ev.evaluate_job(tailor, job_id, work, allowed, pools, variants_path, family=family, level=level))
        last = evals[-1]
        print(f"[{number}/{len(chosen)}] job {job_id} {family}/{level}: classic {last.classic.coverage:.2f} dynamic "
              f"{last.dynamic.coverage:.2f} det={last.deterministic}", flush=True)
    gate = ev.judge(evals)
    if only:
        _write("real_subset", evals, gate, f"v18b evaluation: your own data, {len(only)} chosen jobs (re-check)")
    else:
        _write("real", evals, gate, "v18b evaluation: your own data (40 stored jobs, read-only)")


def run_synthetic() -> None:
    from jobhunt.db import apply_migrations, connect
    from tests import synthetic_persona as persona

    scratch = Path(tempfile.mkdtemp(prefix="v18b_eval_"))
    connection = connect(scratch / "synthetic.sqlite3")
    apply_migrations(connection, ROOT / "migrations")
    config = persona.install(connection, load_config(), scratch)
    ids = persona.add_jobs(connection)
    tailor = Tailor(connection, config, SubprocessCompiler(ROOT), None)
    allowed, pools = ev.allowed_text(tailor)
    variants_path = config.resolve_path(config.tailoring.variants_file)
    work = EVAL_DIR / "v18b_work" / "synthetic"
    evals = []
    for number, (job_id, job) in enumerate(zip(ids, persona.JOBS), start=1):
        evals.append(ev.evaluate_job(tailor, job_id, work, allowed, pools, variants_path,
                                     family=job["family"], level=job["level"]))
        last = evals[-1]
        print(f"[{number}/{len(ids)}] job {job_id} {job['family']}/{job['level']}: classic {last.classic.coverage:.2f} "
              f"dynamic {last.dynamic.coverage:.2f} det={last.deterministic}", flush=True)
    gate = ev.judge(evals)
    _write("synthetic", evals, gate, "v18b evaluation: synthetic persona (10 projects, 30 jobs)")


def _load(name: str) -> list[ev.JobEval]:
    data = json.loads((EVAL_DIR / f"v18b_eval_{name}.json").read_text(encoding="utf-8"))
    evals = []
    for item in data["jobs"]:
        item.pop("delta", None)
        classic, dynamic = ev.EngineRun(**item.pop("classic")), ev.EngineRun(**item.pop("dynamic"))
        evals.append(ev.JobEval(classic=classic, dynamic=dynamic, **item))
    return evals


def run_pairs() -> None:
    target = EVAL_DIR / "v18b_compare"
    rows = []
    for name, label in (("real", "your data"), ("synthetic", "synthetic persona")):
        for evaluation in ev.choose_pairs(_load(name), 4):
            rows.append((label, evaluation, ev.copy_pair(evaluation, target, name)))
    (target / "index.md").write_text(ev.pairs_index(rows), encoding="utf-8")
    print((target / "index.md").read_text(encoding="utf-8"))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("real", "synthetic", "pairs"))
    parser.add_argument("--jobs", default="", help="real only: comma-separated job ids to re-check (written to v18b_eval_real_subset)")
    args = parser.parse_args()
    if args.what == "real":
        run_real([int(x) for x in args.jobs.split(",") if x.strip()] or None)
    else:
        {"synthetic": run_synthetic, "pairs": run_pairs}[args.what]()


if __name__ == "__main__":
    main()
