"""Live end-to-end Gemini smoke test runner (`jobhunt live-smoke --cap-usd 0.40`).

Exercises every Gemini feature once under a strict dollar cap (purpose `experiment`),
aborting immediately at the cap or on the first HTTP 402 / 403 / 429 response, with at most
one retry per call. Never modifies `tailored_resumes`, `applications`, or user project data.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jobhunt.config import Config
from jobhunt.matching.budget import BudgetGuard, UsageLedger, estimate_cost, estimate_tokens
from jobhunt.matching.gemini import GeminiClient, GeminiError, is_billing_error
from jobhunt.matching.gemini_status import is_quota_error, record_gemini_outcome
from jobhunt.matching.scoring import run_score
from jobhunt.matching.triage import TriageJudge
from jobhunt.matching.triage_run import gemini_queue_jobs
from jobhunt.projects import extractor
from jobhunt.projects.models import CandidateFact, Project
from jobhunt.projects.validator import ProjectFactValidator
from jobhunt.settings.secrets import resolve_gemini_key
from jobhunt.tailoring.dynamic.engine import DynamicOptions
from jobhunt.tailoring.engine import Tailor
from jobhunt.tailoring.latex import SubprocessCompiler
from jobhunt.timeutil import to_iso, utc_now
from jobhunt.writing.letter import split_letter, with_name
from jobhunt.writing.quality import check_quality
from jobhunt.writing.service import WritingService, candidate_name, usable_facts

logger = logging.getLogger(__name__)

BOILERPLATE_PHRASES: tuple[str, ...] = (
    "I am writing to express my interest",
    "I am excited to apply",
    "I believe I would be a great fit",
    "passionate about",
    "dynamic team",
)


class SmokeAbortError(RuntimeError):
    """Raised when live-smoke hits the dollar cap or an HTTP 402/403/429 error."""


@dataclass
class StepOutcome:
    step: int
    name: str
    passed: bool
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    summary: str = ""
    problems: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "name": self.name,
            "passed": self.passed,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost_usd, 6),
            "summary": self.summary,
            "problems": self.problems,
            "details": self.details,
        }


@dataclass
class LiveSmokeReport:
    cap_usd: float
    steps: list[StepOutcome] = field(default_factory=list)
    aborted_reason: str | None = None
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cost_usd: float = 0.0
    cover_letter_path: str | None = None

    @property
    def all_passed(self) -> bool:
        return self.aborted_reason is None and len(self.steps) == 7 and all(s.passed for s in self.steps)

    def as_dict(self) -> dict[str, Any]:
        return {
            "cap_usd": self.cap_usd,
            "all_passed": self.all_passed,
            "aborted_reason": self.aborted_reason,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "cover_letter_path": self.cover_letter_path,
            "steps": [s.as_dict() for s in self.steps],
        }


class _SmokeClientProxy:
    """Wraps a Gemini client to enforce hard dollar cap + immediate abort on 402/403/429."""

    def __init__(self, inner: Any, connection: sqlite3.Connection, cap_usd: float, pricing: Any) -> None:
        self._inner = inner
        self._conn = connection
        self._cap_usd = cap_usd
        self._pricing = pricing
        self.spent_usd: float = 0.0
        self.aborted_reason: str | None = None

    def _guard_abort(self) -> None:
        if self.aborted_reason:
            raise SmokeAbortError(self.aborted_reason)
        if self.spent_usd >= self._cap_usd:
            self.aborted_reason = f"reached live-smoke spend cap (${self.spent_usd:.4f} >= ${self._cap_usd:.2f})"
            raise SmokeAbortError(self.aborted_reason)

    def _check_error(self, error: BaseException) -> None:
        status = getattr(error, "status", None)
        if status in (402, 403, 429) or is_billing_error(error, status) or is_quota_error(error, status):
            record_gemini_outcome(self._conn, ok=False, error=error, probe_attempted=True)
            self._conn.commit()
            self.aborted_reason = f"HTTP {status or '?'} returned by Gemini: {str(error)[:160]}"
            raise SmokeAbortError(self.aborted_reason) from error

    def list_model_infos(self, *args: Any, **kwargs: Any) -> Any:
        self._guard_abort()
        try:
            return self._inner.list_model_infos(*args, **kwargs)
        except GeminiError as error:
            self._check_error(error)
            raise

    def list_models(self) -> list[str]:
        return [info.name for info in self.list_model_infos()]

    def generate_json(self, model: str, **kwargs: Any) -> Any:
        self._guard_abort()
        try:
            res = self._inner.generate_json(model, **kwargs)
        except GeminiError as error:
            self._check_error(error)
            raise
        call_cost = estimate_cost(
            self._pricing,
            model,
            int(getattr(res, "input_tokens", 0) or 0),
            int(getattr(res, "output_tokens", 0) or 0),
            utc_now().date(),
        )
        self.spent_usd += call_cost
        return res


def _pick_target_job_id(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        """SELECT j.id FROM jobs j
           JOIN job_relevance r ON r.job_id = j.id
           WHERE j.status = 'open' AND r.gate_status = 'target'
             AND COALESCE(j.description_text, '') != ''
             AND length(j.description_text) >= 250
             AND COALESCE(r.location_fit, 'unknown') IN ('india', 'remote_open_to_india', 'remote_unclear', 'unknown')
           ORDER BY COALESCE(r.final_score, r.local_rank_score, 0) DESC, j.id DESC
           LIMIT 1"""
    ).fetchone()
    if row is None:
        row = connection.execute(
            "SELECT id FROM jobs WHERE status = 'open' AND COALESCE(description_text, '') != '' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        raise RuntimeError("No open target jobs available in database")
    return int(row[0])


def _render_markdown(report: LiveSmokeReport) -> str:
    lines = [
        "# Live Smoke Report (`jobhunt live-smoke`)",
        "",
        f"- **Timestamp (UTC):** `{to_iso(utc_now())}`",
        f"- **Hard Cap:** `${report.cap_usd:.2f}` (`purpose = experiment`)",
        f"- **Overall Result:** `{'PASS' if report.all_passed else 'FAIL / ABORTED'}`",
        f"- **Total Tokens:** `{report.total_input_tokens:,}` in / `{report.total_output_tokens:,}` out",
        f"- **Total Estimated Cost:** `${report.total_cost_usd:.6f}`",
    ]
    if report.cover_letter_path:
        lines.append(f"- **Cover Letter Path:** `{report.cover_letter_path}`")
    if report.aborted_reason:
        lines.append(f"- **Aborted Reason:** {report.aborted_reason}")
    lines.extend(["", "## Per-Step Results", ""])
    lines.append("| Step | Name | Result | Tokens (in / out) | Cost (USD) | Summary / Problems |")
    lines.append("|---:|---|---|---:|---:|---|")
    for s in report.steps:
        res = "PASS" if s.passed else "FAIL"
        prob = ("; ".join(s.problems)) if s.problems else ""
        note = f"{s.summary}" + (f" **Problems:** {prob}" if prob else "")
        lines.append(f"| {s.step} | {s.name} | **{res}** | {s.input_tokens:,} / {s.output_tokens:,} | ${s.cost_usd:.6f} | {note} |")
    return "\n".join(lines) + "\n"


def _step_usage_delta(connection: sqlite3.Connection, since_id: int) -> tuple[int, int, float]:
    row = connection.execute(
        """SELECT COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0), COALESCE(SUM(estimated_usd), 0.0)
           FROM llm_usage WHERE id > ? AND purpose = 'experiment'""",
        (since_id,),
    ).fetchone()
    return int(row[0]), int(row[1]), float(row[2])


def run_live_smoke(
    connection: sqlite3.Connection,
    config: Config,
    *,
    cap_usd: float = 0.40,
    client: Any | None = None,
    compiler: Any | None = None,
    artifact_dir: Path | None = None,
    report_path: Path | None = None,
) -> LiveSmokeReport:
    """Execute Steps 1–7 of the Gemini live smoke test cleanly within `cap_usd`."""
    out_dir = artifact_dir or config.resolve_path("data/eval/live_smoke")
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = report_path or config.resolve_path("data/eval/v19_live_smoke.md")
    md_path.parent.mkdir(parents=True, exist_ok=True)

    report = LiveSmokeReport(cap_usd=cap_usd)
    own_client = None
    if client is None:
        resolved = resolve_gemini_key(config.project_root)
        if not resolved or not resolved.key:
            report.aborted_reason = "No Gemini API key configured"
            md_path.write_text(_render_markdown(report), encoding="utf-8")
            return report
        limited_gemini = dataclasses.replace(config.gemini, max_retries=1)
        own_client = GeminiClient(resolved.key, limited_gemini)
        raw_client = own_client
    else:
        raw_client = client

    proxy = _SmokeClientProxy(raw_client, connection, cap_usd, config.pricing)

    # Configure a run-local Config with experiment cap & llm_enabled=True (never persisted to disk)
    base_ledger = UsageLedger(connection, config.pricing, timezone_name=config.effective_timezone)
    month_spent_before = base_ledger.summary().usd_month
    capped_budget = dataclasses.replace(
        config.budget,
        monthly_usd=min(config.budget.monthly_usd, month_spent_before + cap_usd),
    )
    smoke_cfg = dataclasses.replace(
        config,
        budget=capped_budget,
        gemini=dataclasses.replace(config.gemini, max_retries=1),
        llm=dataclasses.replace(config.llm, classify_enabled=False, workplace_enabled=False, remote_enabled=False),
        tailoring=dataclasses.replace(
            config.tailoring,
            llm_enabled=True,
            dynamic=dataclasses.replace(config.tailoring.dynamic, use_model_plan=True),
        ),
    )
    smoke_ledger = UsageLedger(connection, smoke_cfg.pricing, purpose_override="experiment", timezone_name=smoke_cfg.effective_timezone)
    smoke_guard = BudgetGuard(smoke_ledger, smoke_cfg.budget)
    if compiler is not None:
        latex = compiler
    else:
        try:
            latex = SubprocessCompiler(smoke_cfg.project_root)
        except FileNotFoundError:
            latex = None

    def _max_usage_id() -> int:
        r = connection.execute("SELECT COALESCE(MAX(id), 0) FROM llm_usage").fetchone()
        return int(r[0]) if r else 0

    try:
        # Step 1: models.list
        try:
            infos = proxy.list_model_infos()
            names = [i.name for i in infos]
            can_gen = {i.name for i in infos if i.can_generate}
            needed = {
                "score": smoke_cfg.models.score,
                "classify": smoke_cfg.models.classify,
                "tailoring": smoke_cfg.tailoring.model,
                "writing": smoke_cfg.writing.model,
            }
            missing = [f"{role}={m}" for role, m in needed.items() if m and m not in can_gen]
            step1 = StepOutcome(
                1, "models.list",
                passed=bool(names) and not missing,
                summary=f"{len(names)} models visible; task models ok={len(needed) - len(missing)}/{len(needed)}",
                problems=[f"unavailable task model: {', '.join(missing)}"] if missing else [],
                details={"count": len(names), "missing": missing, "sample": names[:10]},
            )
        except SmokeAbortError:
            raise
        except Exception as exc:  # noqa: BLE001
            step1 = StepOutcome(1, "models.list", passed=False, problems=[f"{type(exc).__name__}: {exc}"])
        report.steps.append(step1)
        (out_dir / "step1_models.json").write_text(json.dumps(step1.as_dict(), indent=2), encoding="utf-8")

        # Step 2: score one stored open job via production scorer
        u_before = _max_usage_id()
        try:
            already_scored = {
                int(r[0]) for r in connection.execute("SELECT job_id FROM job_relevance WHERE llm_status = 'scored'").fetchall()
            }
            stats = run_score(connection, smoke_cfg, proxy, smoke_ledger, smoke_guard, k=1, workers=1)
            now_scored = [
                int(r[0]) for r in connection.execute("SELECT job_id FROM job_relevance WHERE llm_status = 'scored'").fetchall()
                if int(r[0]) not in already_scored
            ]
            tin, tout, usd = _step_usage_delta(connection, u_before)
            problems: list[str] = []
            if stats.stopped_reason:
                problems.append(stats.stopped_reason)
            if stats.scored < 1 or not now_scored:
                problems.append(f"expected scored>=1, got scored={stats.scored} failed={stats.failed}")
            else:
                row = connection.execute(
                    "SELECT llm_score, llm_reason, best_profile FROM job_relevance WHERE job_id = ?", (now_scored[0],)
                ).fetchone()
                if row is None or row["llm_score"] is None or not (0 <= float(row["llm_score"]) <= 100) or not row["llm_reason"]:
                    problems.append("stored scored row missing valid llm_score/llm_reason")
            step2 = StepOutcome(
                2, "score_open_job",
                passed=not problems,
                input_tokens=tin, output_tokens=tout, cost_usd=usd,
                summary=f"scored={stats.scored} job_ids={now_scored}",
                problems=problems,
                details={"job_ids": now_scored, "calls": stats.calls, "stopped_reason": stats.stopped_reason},
            )
        except SmokeAbortError:
            raise
        except Exception as exc:  # noqa: BLE001
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step2 = StepOutcome(2, "score_open_job", passed=False, input_tokens=tin, output_tokens=tout, cost_usd=usd,
                                problems=[f"{type(exc).__name__}: {exc}"])
        report.steps.append(step2)
        (out_dir / "step2_score.json").write_text(json.dumps(step2.as_dict(), indent=2), encoding="utf-8")
        if proxy.spent_usd >= cap_usd:
            raise SmokeAbortError(f"reached live-smoke spend cap (${proxy.spent_usd:.4f} >= ${cap_usd:.2f})")

        # Step 3: one triage batch of 5 unjudged relevant jobs with quote verification
        u_before = _max_usage_id()
        try:
            judge = TriageJudge(connection, smoke_cfg, proxy, smoke_ledger, smoke_guard)
            queue = gemini_queue_jobs(connection, smoke_cfg, judge)[:5]
            problems = []
            if len(queue) < 5:
                # Fall back to any unjudged open target/maybe jobs with descriptions
                extra = [
                    int(r[0]) for r in connection.execute(
                        """SELECT j.id FROM jobs j JOIN job_relevance r ON r.job_id=j.id
                           WHERE j.status='open' AND r.gate_status IN ('target','maybe')
                             AND COALESCE(j.description_text,'') != ''
                             AND j.id NOT IN (SELECT job_id FROM job_llm_verdicts WHERE source='gemini')
                           LIMIT 5"""
                    ).fetchall()
                ]
                queue = list(dict.fromkeys([*queue, *extra]))[:5]
            if not queue:
                problems.append("no unjudged relevant jobs found")
                t_run = None
            else:
                remaining_cap = max(0.0, cap_usd - proxy.spent_usd)
                t_run = judge.judge(queue, max_calls=1, max_usd=remaining_cap, enforce_daily=False)
                if t_run.stopped:
                    problems.append(t_run.stopped)
                if t_run.judged < len(queue):
                    problems.append(f"judged {t_run.judged} of {len(queue)}")
                # Verify quote verification enforced: every retained non-trivial field must have a verified quote
                # and at least one claimed field (if any were made) verified cleanly.
                for jid in queue:
                    vrow = connection.execute(
                        "SELECT verified_json FROM job_llm_verdicts WHERE job_id = ? AND source = 'gemini' ORDER BY id DESC LIMIT 1",
                        (jid,),
                    ).fetchone()
                    if vrow is None:
                        problems.append(f"missing gemini verdict row for job_id={jid}")
                        continue
                    vdata = json.loads(vrow["verified_json"])
                    checks = (
                        ("level", vdata.get("level", "unknown") != "unknown", vdata.get("level_quote", "")),
                        ("required_years_min", vdata.get("required_years_min") is not None, vdata.get("years_quote", "")),
                        ("india_eligible", vdata.get("india_eligible", "unclear") != "unclear", vdata.get("india_quote", "")),
                        ("eligibility_blockers", bool(vdata.get("eligibility_blockers")), vdata.get("blocker_quote", "")),
                    )
                    for fname, non_trivial, quote in checks:
                        if non_trivial and not str(quote or "").strip():
                            problems.append(f"job_id={jid} kept non-trivial {fname} without verified quote")
                if t_run.claimed_fields > 0 and t_run.hallucinated_fields >= t_run.claimed_fields:
                    problems.append(f"all {t_run.claimed_fields} claimed triage fields failed quote verification")
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step3 = StepOutcome(
                3, "triage_batch_5",
                passed=not problems,
                input_tokens=tin, output_tokens=tout, cost_usd=usd,
                summary=(
                    f"judged={t_run.judged if t_run else 0}/{len(queue)} claimed={t_run.claimed_fields if t_run else 0} "
                    f"hallucinated={t_run.hallucinated_fields if t_run else 0}"
                ),
                problems=problems,
                details={"job_ids": queue, "claimed_fields": t_run.claimed_fields if t_run else 0,
                         "hallucinated_fields": t_run.hallucinated_fields if t_run else 0},
            )
        except SmokeAbortError:
            raise
        except Exception as exc:  # noqa: BLE001
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step3 = StepOutcome(3, "triage_batch_5", passed=False, input_tokens=tin, output_tokens=tout, cost_usd=usd,
                                problems=[f"{type(exc).__name__}: {exc}"])
        report.steps.append(step3)
        (out_dir / "step3_triage.json").write_text(json.dumps(step3.as_dict(), indent=2), encoding="utf-8")
        if proxy.spent_usd >= cap_usd:
            raise SmokeAbortError(f"reached live-smoke spend cap (${proxy.spent_usd:.4f} >= ${cap_usd:.2f})")

        # Step 4: tailoring with optional model plan ON as dry run in dynamic mode + classic parity check
        u_before = _max_usage_id()
        try:
            target_job_id = _pick_target_job_id(connection)
            tailor_count_before = int(connection.execute("SELECT COUNT(*) FROM tailored_resumes").fetchone()[0])
            tailor = Tailor(connection, smoke_cfg, latex, proxy, ledger=smoke_ledger, guard=smoke_guard)
            chosen_base = (
                smoke_cfg.profiles.authoritative
                if smoke_cfg.profiles.authoritative in tailor.bases.docs
                else next(iter(tailor.bases.docs))
            )
            problems = []
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                classic_before = tailor.tailor(
                    target_job_id, base=chosen_base, use_llm=False, dry_run_dir=td_path / "classic_before", mode="classic"
                )
                dyn_res = tailor.tailor(
                    target_job_id,
                    base=chosen_base,
                    use_llm=True,
                    dry_run_dir=td_path / "dynamic_dry",
                    mode="dynamic",
                    dynamic_options=DynamicOptions(plan=True),
                )
                classic_after = tailor.tailor(
                    target_job_id, base=chosen_base, use_llm=False, dry_run_dir=td_path / "classic_after", mode="classic"
                )
            tailor_count_after = int(connection.execute("SELECT COUNT(*) FROM tailored_resumes").fetchone()[0])
            tin, tout, usd = _step_usage_delta(connection, u_before)
            if tailor_count_after != tailor_count_before:
                problems.append(f"tailored_resumes row count changed ({tailor_count_before} -> {tailor_count_after})")
            if not dyn_res.validation.get("ok"):
                problems.append(f"dynamic validator failed: {dyn_res.validation}")
            if dyn_res.pages != 1:
                problems.append(f"dynamic resume pages={dyn_res.pages}, expected 1")
            dyn_entries = ((dyn_res.plan or {}).get("dynamic") or {}).get("entries") or []
            if not dyn_entries or not any(f.get("reason") for e in dyn_entries for f in e.get("facts") or []):
                problems.append("dynamic plan missing bullet/project reasons")
            if classic_before.tex != classic_after.tex:
                problems.append("classic mode output differed after dynamic dry run")
            step4 = StepOutcome(
                4, "tailor_dynamic_dry_and_classic_parity",
                passed=not problems,
                input_tokens=tin, output_tokens=tout, cost_usd=usd,
                summary=f"job={target_job_id} pages={dyn_res.pages} fill={dyn_res.fill:.2f} classic_parity=True",
                problems=problems,
                details={"job_id": target_job_id, "pages": dyn_res.pages, "fill": dyn_res.fill,
                         "validator_ok": bool(dyn_res.validation.get("ok")), "plan_note": dyn_res.message},
            )
        except SmokeAbortError:
            raise
        except Exception as exc:  # noqa: BLE001
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step4 = StepOutcome(4, "tailor_dynamic_dry_and_classic_parity", passed=False,
                                input_tokens=tin, output_tokens=tout, cost_usd=usd, problems=[f"{type(exc).__name__}: {exc}"])
        report.steps.append(step4)
        (out_dir / "step4_tailoring.json").write_text(json.dumps(step4.as_dict(), indent=2), encoding="utf-8")
        if proxy.spent_usd >= cap_usd:
            raise SmokeAbortError(f"reached live-smoke spend cap (${proxy.spent_usd:.4f} >= ${cap_usd:.2f})")

        # Step 5: full cover letter pipeline (plan, write, edit), not stored in tracker, saved to file
        u_before = _max_usage_id()
        try:
            letter_job_id = _pick_target_job_id(connection)
            job_row = connection.execute("SELECT title, company_name, description_text FROM jobs WHERE id = ?", (letter_job_id,)).fetchone()
            staged_cfg = dataclasses.replace(smoke_cfg, writing=dataclasses.replace(smoke_cfg.writing, pipeline="staged", edit_enabled=True))
            tailor_w = Tailor(connection, staged_cfg, latex, proxy, ledger=smoke_ledger, guard=smoke_guard)
            writer = WritingService(connection, staged_cfg, tailor_w, compiler=latex)
            apps_before = int(connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0])
            res_letter = writer.cover_letter(letter_job_id, regenerate=True, store=False)
            apps_after = int(connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0])

            exported_letter = with_name(res_letter.text, candidate_name(tailor_w)) if res_letter.text else ""
            letter_file = out_dir / f"cover_letter_{letter_job_id}.md"
            if res_letter.source == "model" and exported_letter.strip():
                letter_file.write_text(exported_letter, encoding="utf-8")
                report.cover_letter_path = str(letter_file)
            else:
                fallback_file = out_dir / f"cover_letter_{letter_job_id}_fallback.md"
                fallback_file.write_text(exported_letter, encoding="utf-8")
                report.cover_letter_path = str(letter_file if letter_file.is_file() else fallback_file)

            problems = []
            if apps_after != apps_before:
                problems.append("applications table modified during cover letter smoke step")
            if res_letter.source != "model" or not res_letter.text.strip():
                problems.append(f"model did not produce cover letter (source={res_letter.source}, msg={res_letter.message})")
            if not (res_letter.validation or {}).get("ok"):
                problems.append(f"grounding validator failed: {res_letter.validation}")
            approved_facts = usable_facts(tailor_w)
            approved = set(approved_facts.keys())
            untraced = [fid for fid in (res_letter.cited or []) if fid not in approved]
            if untraced:
                problems.append(f"cited unknown fact ids: {untraced}")
            _, letter_body, _ = split_letter(exported_letter)
            q = check_quality(
                letter_body or exported_letter, kind="cover_letter", extra_banned=BOILERPLATE_PHRASES,
                posting=str(job_row["description_text"] or ""),
                facts=[approved_facts[fid].text for fid in (res_letter.cited or []) if fid in approved_facts],
            )
            critical_quality = [
                w.as_dict() for w in q.warnings
                if w.rule in {
                    "empty_text", "placeholder_left_in", "cliche", "filler_opener", "filler_closer",
                    "sentence_without_verb", "unfinished_sentence", "redundant_expected_graduation",
                    "paragraph_without_fact", "copied_run_from_posting", "posting_marketing_copy",
                }
            ]
            if critical_quality:
                problems.append(f"quality check warnings: {critical_quality}")
            # Verify boilerplate blacklist fails when injected
            for phrase in BOILERPLATE_PHRASES:
                if check_quality(f"{phrase}. I work on systems.", kind="cover_letter", extra_banned=BOILERPLATE_PHRASES).ok:
                    problems.append(f"boilerplate blacklist did not fail on '{phrase}'")
            # Posting specificity check: company name or title keyword appears
            comp = str(job_row["company_name"] or "").strip()
            comp_tokens = [t.lower() for t in comp.split() if len(t) >= 3]
            title_tokens = [t.lower().strip(",()/-") for t in str(job_row["title"] or "").split() if len(t) >= 4]
            lowered_letter = res_letter.text.lower()
            specific_match = any(tok in lowered_letter for tok in [*comp_tokens, *title_tokens])
            if not specific_match:
                problems.append(f"letter lacks specific mention of company ({comp}) or role ({job_row['title']})")

            tin, tout, usd = _step_usage_delta(connection, u_before)
            step5 = StepOutcome(
                5, "cover_letter_pipeline",
                passed=not problems,
                input_tokens=tin, output_tokens=tout, cost_usd=usd,
                summary=f"job={letter_job_id} ({job_row['company_name']}) words={res_letter.words} path={letter_file}",
                problems=problems,
                details={"job_id": letter_job_id, "words": res_letter.words, "cited": res_letter.cited,
                         "stages": len(res_letter.stages), "quality": q.as_dict()},
            )
        except SmokeAbortError:
            raise
        except Exception as exc:  # noqa: BLE001
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step5 = StepOutcome(5, "cover_letter_pipeline", passed=False,
                                input_tokens=tin, output_tokens=tout, cost_usd=usd, problems=[f"{type(exc).__name__}: {exc}"])
        report.steps.append(step5)
        (out_dir / "step5_cover_letter.json").write_text(json.dumps(step5.as_dict(), indent=2), encoding="utf-8")
        if proxy.spent_usd >= cap_usd:
            raise SmokeAbortError(f"reached live-smoke spend cap (${proxy.spent_usd:.4f} >= ${cap_usd:.2f})")

        # Step 6: one application answer ("Why do you want to work here?")
        u_before = _max_usage_id()
        try:
            ans_job_id = _pick_target_job_id(connection)
            staged_cfg = dataclasses.replace(smoke_cfg, writing=dataclasses.replace(smoke_cfg.writing, pipeline="staged"))
            tailor_a = Tailor(connection, staged_cfg, latex, proxy, ledger=smoke_ledger, guard=smoke_guard)
            writer_a = WritingService(connection, staged_cfg, tailor_a, compiler=latex)
            ans_res = writer_a.answer(ans_job_id, "Why do you want to work here?", regenerate=True, store=False)
            if ans_res.source == "model" and ans_res.text.strip():
                (out_dir / f"answer_{ans_job_id}.md").write_text(ans_res.text, encoding="utf-8")
            else:
                (out_dir / f"answer_{ans_job_id}_fallback.md").write_text(ans_res.text, encoding="utf-8")
            problems = []
            if ans_res.source != "model" or not ans_res.text.strip():
                problems.append(f"answer not produced by model (source={ans_res.source}, msg={ans_res.message})")
            if not (ans_res.validation or {}).get("ok"):
                problems.append(f"answer validator failed: {ans_res.validation}")
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step6 = StepOutcome(
                6, "application_answer",
                passed=not problems,
                input_tokens=tin, output_tokens=tout, cost_usd=usd,
                summary=f"job={ans_job_id} words={ans_res.words} source={ans_res.source}",
                problems=problems,
                details={"job_id": ans_job_id, "words": ans_res.words, "cited": ans_res.cited},
            )
        except SmokeAbortError:
            raise
        except Exception as exc:  # noqa: BLE001
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step6 = StepOutcome(6, "application_answer", passed=False,
                                input_tokens=tin, output_tokens=tout, cost_usd=usd, problems=[f"{type(exc).__name__}: {exc}"])
        report.steps.append(step6)
        (out_dir / "step6_answer.json").write_text(json.dumps(step6.as_dict(), indent=2), encoding="utf-8")
        if proxy.spent_usd >= cap_usd:
            raise SmokeAbortError(f"reached live-smoke spend cap (${proxy.spent_usd:.4f} >= ${cap_usd:.2f})")

        # Step 7: Suggest facts on synthetic demo project (not user's data)
        u_before = _max_usage_id()
        try:
            demo_projects = json.loads((config.project_root / "tests" / "fixtures" / "persona_demo" / "projects.json").read_text(encoding="utf-8"))
            raw_p = demo_projects[0]
            now_iso = to_iso(utc_now())
            demo_project = Project(
                id=1, profile_id="demo", slug=raw_p["slug"], title=raw_p["title"], role=raw_p["role"],
                start=raw_p["start"], end=raw_p["end"], links=raw_p["links"], stack=raw_p["stack"],
                one_liner=raw_p["one_liner"], detail_text=raw_p["detail_text"],
                priority=int(raw_p.get("priority", 2)), flagship=bool(raw_p.get("flagship", False)),
                status="active", created_at=now_iso, updated_at=now_iso, content_hash="demo-live-smoke",
            )
            model_name = smoke_cfg.tailoring.fallback_model or smoke_cfg.models.classify
            est = extractor.estimate_suggest_tokens(demo_project.detail_text, demo_project.title)
            est_usd = estimate_cost(smoke_cfg.pricing, model_name, est["input_tokens"], est["output_tokens"], utc_now().date())
            decision = smoke_guard.check_generate(est_usd, interactive=True)
            if not decision:
                raise SmokeAbortError(f"budget: {decision.reason}")
            extracted = extractor.suggest_facts_from_writeup(proxy, demo_project, existing_facts=[], model=model_name)
            smoke_ledger.record(
                model_name, "experiment",
                input_tokens=int(extracted["input_tokens"]), output_tokens=int(extracted["output_tokens"]),
                note="live-smoke suggest-facts demo",
            )
            connection.commit()

            rejected = extracted["rejected_candidates"]
            rej_rules = [str(r.get("rule_broken") or "unknown") for r in rejected]
            problems = []
            # Validator sanity checks: obviously valid sentence accepted; invented number/tool caught
            val = ProjectFactValidator(existing_facts=[])
            good = val.validate(
                CandidateFact(
                    text="Built custom gRPC streaming endpoints with benchmark throughput of 50,000 ops/sec at sub-2ms latency.",
                    skills=["gRPC", "Protobuf"],
                    evidence_quote="Built custom gRPC streaming endpoints with Protobuf serialization, achieving 50,000 ops/sec throughput under synthetic benchmark loads with sub-2ms p99 latency.",
                ),
                demo_project.detail_text, demo_project.stack,
            )
            bad_num = val.validate(
                CandidateFact(
                    text="Built custom gRPC streaming endpoints achieving 99,999 ops/sec throughput.",
                    skills=["gRPC"],
                    evidence_quote="Built custom gRPC streaming endpoints with Protobuf serialization",
                ),
                demo_project.detail_text, demo_project.stack,
            )
            bad_tool = val.validate(
                CandidateFact(
                    text="Built custom gRPC streaming endpoints with Snowflake pipelines.",
                    skills=["Snowflake"],
                    evidence_quote="Built custom gRPC streaming endpoints with Protobuf serialization",
                ),
                demo_project.detail_text, demo_project.stack,
            )
            if not good.valid:
                problems.append(f"validator rejected obviously valid sentence: {good.problems}")
            if bad_num.valid:
                problems.append("validator accepted invented number 99,999")
            if bad_tool.valid:
                problems.append("validator accepted invented skill Snowflake")

            tin, tout, usd = _step_usage_delta(connection, u_before)
            step7 = StepOutcome(
                7, "suggest_facts_demo",
                passed=not problems and (extracted["valid_count"] + extracted["rejected_count"]) > 0,
                input_tokens=tin, output_tokens=tout, cost_usd=usd,
                summary=(
                    f"produced={extracted['valid_count'] + extracted['rejected_count']} "
                    f"accepted={extracted['valid_count']} rejected={extracted['rejected_count']} rules={rej_rules}"
                ),
                problems=problems,
                details={
                    "valid_count": extracted["valid_count"],
                    "rejected_count": extracted["rejected_count"],
                    "rejected_rules": rej_rules,
                },
            )
        except SmokeAbortError:
            raise
        except Exception as exc:  # noqa: BLE001
            tin, tout, usd = _step_usage_delta(connection, u_before)
            step7 = StepOutcome(7, "suggest_facts_demo", passed=False,
                                input_tokens=tin, output_tokens=tout, cost_usd=usd, problems=[f"{type(exc).__name__}: {exc}"])
        report.steps.append(step7)
        (out_dir / "step7_suggest_facts.json").write_text(json.dumps(step7.as_dict(), indent=2), encoding="utf-8")

    except SmokeAbortError as abort_exc:
        report.aborted_reason = str(abort_exc)
    finally:
        if own_client is not None:
            own_client.close()
        report.total_input_tokens = sum(s.input_tokens for s in report.steps)
        report.total_output_tokens = sum(s.output_tokens for s in report.steps)
        report.total_cost_usd = sum(s.cost_usd for s in report.steps)
        (out_dir / "summary.json").write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")
        md_path.write_text(_render_markdown(report), encoding="utf-8")

    return report
