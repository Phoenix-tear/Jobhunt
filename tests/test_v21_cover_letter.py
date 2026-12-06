"""v21 regression tests for cover letter quality rules, graduation handling, and verbatim company stats."""

from __future__ import annotations

import pytest

from jobhunt.tailoring.facts import TexFact
from jobhunt.writing.letter import format_graduation_phrase, format_graduation_value, normalise_letter, split_letter
from jobhunt.writing.letter_prompts import LETTER_EDIT_SYSTEM, LETTER_STRUCTURE, LETTER_WRITE_SYSTEM
from jobhunt.writing.quality import check_quality
from jobhunt.writing.service import profile_basics
from jobhunt.writing.validator import validate_letter

SAVED_V20_LETTER = """\
Dear HackerRank Careers Hiring Team,

I am applying for the Software Development Engineer Intern position at HackerRank Careers. Currently, I am pursuing a B.Tech Computer Science Engineering - AI & Machine Learning at Example Institute of Technology, graduating in Expected 2027. My goal is to help empower developers in a landscape where people and automation collaborate to construct software.

As an organiser for Core Web Team at CampusFest '26, I took complete ownership of shipping the event platform. I built it using Next.js, NestJS, and AWS infrastructure including EC2, S3, and CloudFront. Additionally, I coordinated cross-functional design, content, and development contributors. I managed sprint planning, reviewed PRs, and resolved risks to sustain high availability under fixed deadlines. The system handled roughly 60,000 visitors on its peak day at 99.9% uptime while processing registrations and payments. This matches your expectation for interns to push code to prod on real-world projects and sweat the small details.

Through my work on FinAgent, an AI Portfolio Agent built with Python, FastAPI, and PostgreSQL, I established a 60-case pytest evaluation suite in CI. I also fortified safety guardrails. Specifically, I applied a read-only database role, checked SQL queries, masked sensitive personal information in logs, and guarded against prompt injection. These experiences directly align with the company's focus on next-generation skills, high standards, and developer tooling.

More than 2,500 organizations rely on the platform to evaluate technical talent and build resilient software teams. The company focuses closely on tangible product value and meticulous craftsmanship. This ensures enterprise users reach their goals with tools they appreciate.

Thank you for your consideration. I would welcome the opportunity to discuss how my background fits your team for the six-month onsite internship in Bengaluru.

Sincerely,
Aarav Mehta
"""

POSTING_EXCERPT = (
    "Our platform is trusted by over 2,500 of the world's most innovative companies to build strong engineering "
    "teams ready for what's next. Software has entered an era where humans and AI build side by side. "
    "People at HackerRank care deeply about the impact of their work and sweat the small details so our "
    "customers can be wildly successful with products they genuinely love to use."
)


def test_v20_letter_fails_v21_checks_1_2_3_and_4() -> None:
    _, body, _ = split_letter(SAVED_V20_LETTER)
    report = check_quality(
        body,
        kind="cover_letter",
        posting=POSTING_EXCERPT,
        facts=[
            "Managed end-to-end delivery of CampusFest '26 platform using Next.js, NestJS, and AWS at 60k visitors and 99.9% uptime.",
            "Built FinAgent AI Portfolio Agent with Python, FastAPI, PostgreSQL and a 60-case pytest suite.",
        ],
    )
    assert not report.ok
    rules = report.rules
    # Check 1: standalone company praise paragraph 4 has no candidate fact
    assert "paragraph_without_fact" in rules
    # Check 2: posting marketing echo ("empower developers", "landscape where", "sweat the small details")
    assert "posting_marketing_copy" in rules
    # Check 3: "graduating in Expected 2027"
    assert "redundant_expected_graduation" in rules
    # Check 4: filler phrases ("I would welcome the opportunity", "my background fits", "align with the company's focus")
    assert "cliche" in rules


def test_eight_consecutive_words_from_posting_is_rejected() -> None:
    text = (
        "I built backend APIs in Python. People at HackerRank care deeply about the impact of their work "
        "in real systems."
    )
    report = check_quality(text, kind="cover_letter", posting=POSTING_EXCERPT)
    assert not report.ok
    assert "copied_run_from_posting" in report.rules


def test_filler_closer_blacklist_and_sole_thank_you_sentence() -> None:
    sole = "I built backend APIs in Python.\n\nThank you for your consideration."
    r1 = check_quality(sole, kind="cover_letter")
    assert not r1.ok and "filler_closer" in r1.rules

    for phrase in (
        "I would welcome the opportunity to talk.",
        "I believe my background fits this team.",
        "My projects align with the company's focus on scale.",
        "This aligns with the company's focus.",
    ):
        r = check_quality(f"I built backend APIs in Python.\n\n{phrase}", kind="cover_letter")
        assert not r.ok and "cliche" in r.rules, f"Expected failure on: {phrase}"


@pytest.mark.parametrize(
    ("raw", "expected_val", "expected_phrase"),
    [
        ("Expected 2027", "Expected 2027", "expected to graduate in 2027"),
        ("2027", "Expected 2027", "expected to graduate in 2027"),
        ("May 2027", "Expected May 2027", "expected to graduate in May 2027"),
    ],
)
def test_graduation_formatting_and_normalisation(raw: str, expected_val: str, expected_phrase: str) -> None:
    assert format_graduation_value(raw) == expected_val
    assert format_graduation_phrase(raw) == expected_phrase
    facts = {
        "ED-1": TexFact(
            id="ED-1", kind="education", raw=f"Dates: {raw}", sources=("base.tex",), entry="ED", text=f"Dates: {raw}",
        ),
    }
    basics = profile_basics(facts)
    assert expected_phrase in basics
    assert "expected graduation: Expected" not in basics

    fixed = normalise_letter(
        "Dear Acme Hiring Team,\n\nI am graduating in Expected 2027.\n\nSincerely,\n[Your Name]",
        "Dear Acme Hiring Team,",
    )
    assert "Expected 2027" not in fixed
    assert "graduating in 2027" in fixed


def test_company_statistics_must_appear_verbatim_in_posting() -> None:
    facts = {
        "F-1": TexFact(
            id="F-1", kind="project_bullet", raw="FinAgent", sources=("base.tex",), entry="P-1",
            text="Built FinAgent in Python with 60 test cases.",
        ),
        "P-1": TexFact(
            id="P-1", kind="project", raw="FinAgent", sources=("base.tex",), entry="P-1", text="FinAgent",
        ),
    }
    job = {
        "title": "Software Engineer",
        "company": "Acme",
        "location": "Bengaluru",
        "description": "Our platform is trusted by over 2,500 companies worldwide.",
    }
    ok_letter = (
        "Dear Acme Hiring Team,\n\n"
        "I built FinAgent in Python with 60 test cases for engineering teams. Over 2,500 companies trust Acme's platform.\n\n"
        "Sincerely,\n[Your Name]"
    )
    assert validate_letter(ok_letter, cited_ids=["F-1"], facts=facts, job=job).ok

    bad_stat_letter = ok_letter.replace("2,500", "2500")
    verdict = validate_letter(bad_stat_letter, cited_ids=["F-1"], facts=facts, job=job)
    assert not verdict.ok
    assert any(v["rule"] == "number_not_in_evidence" and "2500" in v["offending"] for v in verdict.violations)


def test_prompts_enforce_relevance_thesis_and_no_company_only_paragraph() -> None:
    assert "strongest facts is most relevant" in LETTER_WRITE_SYSTEM
    assert "NEVER write a standalone paragraph about the company" in LETTER_STRUCTURE
    assert "standalone company-praise paragraph" in LETTER_EDIT_SYSTEM
    assert "I would welcome the opportunity" in LETTER_WRITE_SYSTEM
