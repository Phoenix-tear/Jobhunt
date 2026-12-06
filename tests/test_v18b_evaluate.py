"""v18b evaluation library: the shared yardstick, balanced job choice, the gate rules and the compare-pair spread."""

from __future__ import annotations

from jobhunt.tailoring.dynamic import evaluate as ev
from jobhunt.tailoring.dynamic.yardstick import Yardstick, document_text, shared_coverage

DESCRIPTION = "Requirements:\n- Python\n- Kubernetes\n- Docker\nNice to have:\n- Rust"


def _tex(*bullets: str) -> str:
    items = "".join(f"\\item {b}\n" for b in bullets)
    return "\\documentclass{article}\n\\usepackage{kubernetes}\n\\begin{document}\n" + items + "\\end{document}\n"


def test_yardstick_ignores_the_preamble_and_scores_only_printed_text() -> None:
    stick = Yardstick.for_job("Platform Engineer", DESCRIPTION)
    assert stick.coverage(_tex("Built services in Python")) < stick.coverage(_tex("Built services in Python on Kubernetes with Docker"))
    assert "kubernetes" not in document_text(_tex("Plain bullet")).lower()


def test_same_weights_for_both_resumes_of_one_job() -> None:
    a = shared_coverage(_tex("Python and Docker"), "Platform Engineer", DESCRIPTION)
    b = shared_coverage(_tex("Python and Docker"), "Platform Engineer", DESCRIPTION)
    assert a == b and 0 < a < 1
    assert shared_coverage("", "t", DESCRIPTION) is None


def test_balanced_choice_keeps_fixed_jobs_and_evens_the_cells() -> None:
    candidates = [(i, "ai", "junior") for i in range(1, 200)] + [(i, "web", "junior") for i in range(300, 500)] \
        + [(i, "web", "unspecified") for i in range(600, 800)]
    chosen = ev.pick_balanced(candidates, [1, 2, 3, 4], 30)
    assert chosen[:4] == [1, 2, 3, 4] and len(chosen) == 30 and len(set(chosen)) == 30
    counts = {cell: 0 for cell in (("ai", "junior"), ("web", "junior"), ("web", "unspecified"))}
    lookup = {i: (f, lv) for i, f, lv in candidates}
    for job_id in chosen:
        counts[lookup[job_id]] += 1
    assert max(counts.values()) - min(counts.values()) <= 4                 # the 4 fixed jobs all sit in one cell
    assert ev.pick_balanced(candidates, [1, 2, 3, 4], 30) == chosen        # no randomness


def _run(engine: str, coverage: float, *, ok: bool = True, pages: int = 1, fabricated: list[str] | None = None) -> ev.EngineRun:
    return ev.EngineRun(engine=engine, status="ok", pages=pages, fill=0.9, validator_ok=ok, coverage=coverage, bullets=6,
                        distinct_bullets=6, fabricated=fabricated or [], tex_hash="abc", seconds=1.0, pdf=f"{engine}.pdf")


def _job(job_id: int, classic: float, dynamic: float, **kwargs) -> ev.JobEval:  # noqa: ANN003
    return ev.JobEval(job_id=job_id, title="t", family="f", level="l", classic=_run("classic", classic),
                      dynamic=_run("dynamic", dynamic, **kwargs), deterministic=True)


def test_gate_passes_when_dynamic_is_at_least_as_good_and_clean() -> None:
    gate = ev.judge([_job(i, 0.5, 0.6) for i in range(10)])
    assert gate.passed and gate.coverage_wins == 1.0 and gate.failing == []


def test_gate_fails_on_a_big_single_job_loss() -> None:
    gate = ev.judge([*[_job(i, 0.5, 0.6) for i in range(9)], _job(99, 0.8, 0.7)])
    assert not gate.passed and gate.worst_job == 99
    assert any("job 99" in item for item in gate.failing)


def test_gate_tolerates_a_small_loss_but_needs_eighty_percent_wins() -> None:
    mostly = [*[_job(i, 0.5, 0.5) for i in range(8)], _job(50, 0.6, 0.57), _job(51, 0.6, 0.57)]
    assert ev.judge(mostly).passed                                   # 80% >=, losses of 3 points are within 5
    weak = [*[_job(i, 0.5, 0.5) for i in range(7)], _job(50, 0.6, 0.57), _job(51, 0.6, 0.57), _job(52, 0.6, 0.57)]
    assert not ev.judge(weak).passed                                 # only 70% >=


def test_gate_requires_validator_one_page_no_fabrication_and_determinism() -> None:
    assert not ev.judge([_job(1, 0.5, 0.6, ok=False)]).passed
    assert not ev.judge([_job(1, 0.5, 0.6, pages=2)]).passed
    assert not ev.judge([_job(1, 0.5, 0.6, fabricated=["made up bullet"])]).passed
    flaky = _job(1, 0.5, 0.6)
    flaky.deterministic = False
    assert not ev.judge([flaky]).passed


def test_a_job_where_dynamic_cannot_run_counts_against_the_gate() -> None:
    unavailable = ev.JobEval(job_id=7, title="t", family="f", level="l", classic=_run("classic", 0.5),
                             dynamic=ev.EngineRun(engine="dynamic", status="unavailable", message="no project block"))
    gate = ev.judge([_job(1, 0.5, 0.6), unavailable])
    assert not gate.passed and any("could not run" in item for item in gate.failing)


def test_pairs_are_a_spread_and_need_both_pdfs() -> None:
    evals = [_job(i, 0.5, 0.5 + i / 100) for i in range(1, 21)]
    evals[3].dynamic.pdf = None
    picks = ev.choose_pairs(evals, 4)
    assert len(picks) == 4 and all(p.classic.pdf and p.dynamic.pdf for p in picks)
    deltas = [p.delta for p in picks]
    assert max(deltas) == max(e.delta for e in evals if e.dynamic.pdf)        # includes the best gain
    assert min(deltas) == min(e.delta for e in evals if e.dynamic.pdf)        # and the weakest job


def test_extract_bullets_reads_every_printed_bullet() -> None:
    from tests import synthetic_persona as persona

    bullets = ev.extract_bullets(persona.BASE_TEX)
    assert bullets and all(isinstance(b, str) and b for b in bullets)
