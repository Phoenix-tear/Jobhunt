"""Brief v24 Part D tests: demonyms/languages in answer validator and calibrated output-token pre-flight estimate."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from jobhunt.writing.staged_run import REALISTIC_OUTPUT_TOKENS, calibrated_output_tokens
from jobhunt.writing.validator import validate_letter, validate_text


@dataclass
class _FakeFact:
    text: str
    entry: str = ""
    kind: str = "project_bullet"


def test_demonyms_and_languages_from_location_and_posting_are_allowed() -> None:
    facts = {
        "F1": _FakeFact(
            "Built an AI agent pytest evaluation suite in GitHub Actions CI, tuned chunk sizes, and ran grounding checks "
            "to minimize unsupported figures. Fluent in English, Hindi, and Bengali."
        ),
    }
    job = {
        "company": "Karya",
        "title": "Research Engineering Intern",
        "location": "Bengaluru, India",
        "description": "Measure how models serve diverse communities across Indian languages.",
        "question": "Why do you want to work here?",
    }
    answer = (
        "Karya creates foundational data and evaluations infrastructure in global languages to measure how models "
        "serve diverse communities. This focus on building reliable evaluations aligns closely with my hands-on "
        "technical work. While building an AI agent project, I configured a pytest evaluation suite in GitHub Actions CI, "
        "tuned chunk sizes, and ran grounding checks to measure and minimize unsupported figures in model responses. "
        "Being fluent in English, Hindi, and Bengali, I appreciate the need for rigorous benchmarks across Indian languages. "
        "Joining Karya as a Research Engineering Intern would let me contribute to trustworthy model evaluations that serve "
        "people effectively."
    )
    verdict = validate_text(answer, kind="answer", cited_ids=["F1"], facts=facts, job=job)
    unknown = [v for v in verdict.violations if v["rule"] == "unknown_technology_or_name"]
    assert unknown == [], f"unexpected unknown terms: {unknown}"

    # Also Germany -> German in both validate_text and validate_letter
    de_job = {
        "company": "Acme GmbH",
        "title": "Software Engineer Intern",
        "location": "Berlin, Germany",
        "description": "Build evaluation pipelines for multilingual systems.",
        "question": "Why do you want to work here?",
    }
    de_text = "Acme GmbH builds reliable tools for German teams. I ran grounding checks with pytest."
    de_verdict = validate_text(de_text, kind="answer", cited_ids=["F1"], facts=facts, job=de_job)
    assert [v for v in de_verdict.violations if v["rule"] == "unknown_technology_or_name"] == []

    de_letter = (
        "Dear Acme GmbH Hiring Team,\n\n"
        "I am applying for the Software Engineer Intern role in Berlin, Germany. "
        "My experience with pytest evaluation checks supports German product teams.\n\n"
        "Sincerely,\nCandidate Example"
    )
    l_verdict = validate_letter(de_letter, cited_ids=["F1"], facts=facts, job=de_job)
    assert [v for v in l_verdict.violations if v["rule"] == "unknown_technology_or_name"] == []


def test_calibrated_output_tokens_uses_median_of_last_20_calls(connection: sqlite3.Connection) -> None:
    # Fewer than 3 rows -> conservative fallback
    assert calibrated_output_tokens(connection, "gemini-2.5-pro", "answer") == REALISTIC_OUTPUT_TOKENS

    for i in range(25):
        # Older 5 rows are huge (2400); newest 20 rows are realistic (~300 tokens)
        out_tok = 2400 if i < 5 else 300
        connection.execute(
            "INSERT INTO llm_usage (day, model, purpose, calls, items, input_tokens, output_tokens, estimated_usd, note, created_at) "
            "VALUES ('2026-12-20', 'gemini-2.5-pro', 'answer', 1, 1, 1200, ?, 0.007, '', '2026-12-20T10:00:00Z')",
            (out_tok,),
        )
    connection.commit()

    est = calibrated_output_tokens(connection, "gemini-2.5-pro", "answer")
    assert est == 360  # median(300) * 1.2
    assert est < REALISTIC_OUTPUT_TOKENS


def test_calibrated_output_tokens_allows_retry_under_unchanged_limit(connection: sqlite3.Connection) -> None:
    from jobhunt.config import PricingSettings
    from jobhunt.matching.budget import estimate_cost
    from datetime import date

    for _ in range(10):
        connection.execute(
            "INSERT INTO llm_usage (day, model, purpose, calls, items, input_tokens, output_tokens, estimated_usd, note, created_at) "
            "VALUES ('2026-12-20', 'gemini-2.5-pro', 'answer', 1, 1, 1200, 350, 0.0075, '', '2026-12-20T10:00:00Z')"
        )
    connection.commit()
    pricing = PricingSettings()
    limit = 0.03
    spent = 0.0244  # matches real v23 smoke run ($0.01685 letter + $0.007565 answer draft 1)
    prompt_tokens = 1400

    # With hardcoded 2500 output tokens, retry would be blocked at $0.03 limit
    old_est = estimate_cost(pricing, "gemini-2.5-pro", prompt_tokens, REALISTIC_OUTPUT_TOKENS, date(2026, 12, 20))
    assert spent + old_est > limit

    # With calibrated median estimate (~420 output tokens), retry fits comfortably under the unchanged $0.03 limit
    cal_out = calibrated_output_tokens(connection, "gemini-2.5-pro", "answer")
    new_est = estimate_cost(pricing, "gemini-2.5-pro", prompt_tokens, cal_out, date(2026, 12, 20))
    assert spent + new_est <= limit
