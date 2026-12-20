"""Tests for Brief v23 Part E: letter signing (no surviving placeholders), cliché/repeat fixer, retry cap, why-here & stat overlap."""

from __future__ import annotations

import re

from jobhunt.tailoring.facts import TexFact
from jobhunt.writing.letter import sign_letter
from jobhunt.writing.quality import check_quality, fix_cliches_and_repeats, number_overlap_share
from jobhunt.writing.validator import validate_letter


def _sample_facts() -> dict[str, TexFact]:
    return {
        "P-1": TexFact(
            id="P-1", kind="project", raw="EvalHarness", sources=("base.tex",),
            entry="P-1", text="EvalHarness | Python, pytest | 60-case suite achieving 92% accuracy",
        ),
        "P-2": TexFact(
            id="P-2", kind="project_bullet", raw="Built 60-case pytest suite.", sources=("base.tex",),
            entry="P-1", text="Built a 60-case pytest suite achieving 92% accuracy and 99.9% uptime.",
        ),
    }


def test_sign_letter_replaces_every_signature_placeholder() -> None:
    for placeholder in ("[Your Name]", "[Name]", "[Candidate Name]", "[Full Name]"):
        raw = f"Dear Karya Hiring Team,\n\nI built EvalHarness.\n\nSincerely,\n{placeholder}"
        signed = sign_letter(raw, "Alex Chen")
        assert placeholder not in signed
        assert not re.search(r"\[[^\]]+\]", signed)
        assert signed.endswith("Sincerely,\nAlex Chen")


def test_validate_letter_rejects_any_square_bracket_placeholder_by_default() -> None:
    facts = _sample_facts()
    job = {"title": "Research Intern", "company": "Karya", "description": "AI evaluations in Bengaluru.", "location": "Bengaluru"}
    for placeholder in ("[Your Name]", "[Name]", "[Candidate Name]", "[Company]"):
        letter = (
            "Dear Karya Hiring Team,\n\n"
            "I am applying for the Research Intern role at Karya. "
            "I built a 60-case pytest suite achieving 92% accuracy.\n\n"
            f"Sincerely,\n{placeholder}"
        )
        verdict = validate_letter(letter, cited_ids=["P-1", "P-2"], facts=facts, job=job)
        assert not verdict.ok
        assert any(v["rule"] == "placeholder_left_in" for v in verdict.violations), (placeholder, verdict.violations)

    signed = (
        "Dear Karya Hiring Team,\n\n"
        "I am applying for the Research Intern role at Karya. "
        "I built a 60-case pytest suite achieving 92% accuracy.\n\n"
        "Sincerely,\nAlex Chen"
    )
    assert validate_letter(signed, cited_ids=["P-1", "P-2"], facts=facts, job=job).ok


def test_fix_cliches_and_repeats_removes_leverage_and_excess_repeats() -> None:
    raw = (
        "I want to leverage Python to improve evaluation workflows. "
        "My evaluation harness ran evaluation checks across each evaluation dataset."
    )
    fixed = fix_cliches_and_repeats(raw)
    assert "leverage" not in fixed.lower()
    assert len(re.findall(r"\bevaluation\b", fixed, re.IGNORECASE)) <= 2


def test_why_here_check_and_stat_overlap_between_letter_and_answer() -> None:
    bad_ans = "I built a 60-case pytest suite with 92% accuracy and 99.9% uptime."
    letter = "I built EvalHarness with a 60-case pytest suite reaching 92% accuracy and 99.9% uptime at scale."
    rep = check_quality(
        bad_ans, kind="answer", question="Why do you want to work here?",
        company="Karya", role="Research Engineering Intern, AI Evaluations", other_text=letter,
    )
    assert "why_here_missing_company_or_role" in rep.rules
    assert "answer_repeats_letter_stats" in rep.rules
    share, _ = number_overlap_share(bad_ans, letter)
    assert share > 0.5

    good_ans = (
        "Karya's focus on measuring AI performance across real-world Indian contexts draws me to this role. "
        "Testing edge cases matters deeply to reliable model benchmarks."
    )
    rep_ok = check_quality(
        good_ans, kind="answer", question="Why do you want to work here?",
        company="Karya", role="Research Engineering Intern, AI Evaluations", other_text=letter,
    )
    assert "why_here_missing_company_or_role" not in rep_ok.rules
    assert "answer_repeats_letter_stats" not in rep_ok.rules


def test_org_after_does_not_bleed_across_period() -> None:
    from jobhunt.writing.validator import _ORG_AFTER
    sample = "I study at Example Institute of Science and Technology. My focus is AI evaluation."
    hits = [m.group(1) for m in _ORG_AFTER.finditer(sample)]
    assert hits == ["Example Institute of Science and Technology"]
