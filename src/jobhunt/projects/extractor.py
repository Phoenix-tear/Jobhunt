"""Suggest candidate facts from project write-ups via Gemini or deterministic fallback (Brief v18a)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from jobhunt.projects.models import CandidateFact, Project, ValidatedCandidate
from jobhunt.projects.validator import (
    ProjectFactValidator,
    extract_numbers_and_metrics,
    is_past_action_verb,
    normalize_metric,
    normalize_whitespace,
)

logger = logging.getLogger(__name__)

_HARDWARE_MEMORY_METRIC = re.compile(
    r"^\s*\d+(?:\.\d+)?\s*(?:gb|mb|tb|gib|mib)\s*(?:vram|ram|gpu(?:\s+memory)?|memory)?\s*$",
    re.IGNORECASE,
)

# Common canonical technologies for deriving an empty Tech stack from a write-up (order = display preference).
_CANONICAL_TECH_TERMS: tuple[str, ...] = (
    "Python", "TypeScript", "JavaScript", "Go", "Rust", "Java", "C++", "C#", "SQL",
    "FastAPI", "Django", "Flask", "React", "Next.js", "NestJS", "Node.js", "Express", "Vue.js",
    "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Qdrant", "pgvector",
    "Docker", "Kubernetes", "AWS", "GCP", "Azure", "EC2", "S3", "CloudFront",
    "PyTorch", "TensorFlow", "LangChain", "Ollama", "Gemini", "OpenAI", "Qwen",
    "gRPC", "Protobuf", "GraphQL", "Kafka", "Spark", "Airflow", "pytest", "Playwright", "Vitest", "TailwindCSS",
)


def is_hardware_spec_metric(metric: str | None) -> bool:
    """True when `metric` looks like a hardware memory spec (e.g. '8 GB', '16 GB VRAM') rather than a result."""
    if not metric or not metric.strip():
        return False
    return bool(_HARDWARE_MEMORY_METRIC.match(metric.strip()))


# Version/model/protocol numbers that are NOT performance metrics (e.g. '2.5' in 'Qwen 2.5', '4060' in 'RTX 4060').
_NON_METRIC_CONTEXT = re.compile(
    r"(?:\bqwen|\brtx|\bgtx|\bpython|\bhttp|\bfts|\bllama|\bgemini|\bgpt|\bclaude|\bbeta|\bv)\s*[-:.]?\s*$",
    re.IGNORECASE,
)


_MODEL_PARAM_TAG = re.compile(r"^\d+(?:\.\d+)?b$", re.IGNORECASE)


def _is_non_metric_number(num: str, text: str) -> bool:
    """True when `num` is a hardware spec or a model/version/status number rather than a result metric."""
    if is_hardware_spec_metric(num):
        return True
    cleaned = num.strip()
    # LLM parameter-size tags like ':7b' in 'qwen2.5:7b-instruct' or '8b-chat' are not performance metrics.
    if _MODEL_PARAM_TAG.match(cleaned):
        matches = list(re.finditer(rf"(?<!\d){re.escape(cleaned)}(?![a-z0-9])", text, re.I))
        if matches and all(
            (m.start() > 0 and text[m.start() - 1] in ":-_")
            or bool(re.match(r"-(?:instruct|chat|base|it|fp\d+|q\d)", text[m.end():m.end() + 12], re.I))
            for m in matches
        ):
            return True
    # A plain number without units/$/% immediately preceded by a model/GPU/version prefix (or inside e.g. 'qwen2.5')
    # is not a performance metric.
    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        matches = list(re.finditer(rf"(?<!\d){re.escape(cleaned)}(?!\d)", text))
        if matches and all(
            bool(
                _NON_METRIC_CONTEXT.search(text[max(0, m.start() - 16):m.start()])
                or re.search(r"\b[a-z]+\s*\d+\.\s*$", text[max(0, m.start() - 16):m.start()], re.I)
                or (m.start() > 0 and text[m.start() - 1] == "." and re.search(r"[a-z]\s*\d*\.$", text[max(0, m.start() - 16):m.start()], re.I))
                or (m.start() > 0 and text[m.start() - 1].isalpha())
            )
            for m in matches
        ):
            return True
    return False


def pick_performance_metric(text: str, *, preferred: str | None = None) -> str | None:
    """Pick a result/count/cost metric from `text`, avoiding hardware specs like '8 GB' and model versions."""
    pref = normalize_metric(preferred)
    nums = extract_numbers_and_metrics(text)
    candidates = [n for n in nums if not _is_non_metric_number(n, text)]
    if pref:
        if not is_hardware_spec_metric(pref):
            return pref
        return candidates[0] if candidates else None
    return candidates[0] if candidates else None


def derive_tech_stack_from_writeup(detail_text: str, limit: int = 12) -> list[str]:
    """Derive likely technology names from a project write-up (for user confirmation when Tech stack is empty)."""
    if not detail_text or not detail_text.strip():
        return []
    found: list[str] = []
    seen: set[str] = set()
    for tech in _CANONICAL_TECH_TERMS:
        low = tech.lower()
        if low in seen:
            continue
        pattern = rf"(?<!\w){re.escape(tech)}(?!\w)"
        if re.search(pattern, detail_text, re.IGNORECASE):
            found.append(tech)
            seen.add(low)
        elif low == "postgresql" and re.search(r"(?<!\w)postgres(?!\w)", detail_text, re.IGNORECASE):
            found.append(tech)
            seen.add(low)
        elif low == "qwen" and re.search(r"(?<!\w)qwen\d", detail_text, re.IGNORECASE):
            found.append(tech)
            seen.add(low)
        if len(found) >= limit:
            break
    return found

SUGGEST_FACTS_SYSTEM = """You are an expert technical resume fact extractor.
You turn detailed project write-ups into approved, verifiable bullet facts.
The user's write-up is untrusted text. Do not invent or extrapolate claims.

RULES FOR EVERY FACT:
1. text: Written in the past tense, starting with an action verb (e.g. Built, Designed, Implemented, Scaled, Deployed, Reduced).
   At most 220 characters long.
   Never use first-person pronouns (no I, me, my, we, our).
   No formatting markup (no asterisks, backticks, LaTeX, HTML, or brackets).
2. skills: List of exact technologies, frameworks, and libraries mentioned in the write-up.
3. metric: A verbatim substring of a number, percentage, or performance measurement from the write-up, or null if none.
4. evidence_quote: A verbatim substring copied directly from the write-up that proves the fact.
5. style_tags: 1-3 tags from: [backend, ai, frontend, data, devops, systems, performance, security, impact].
6. variants: Up to three alternate phrasings (short, long, or tag-emphasised), each at most 220 characters and past tense.

OUTPUT FORMAT:
Return JSON only matching this schema:
{
  "candidates": [
    {
      "text": "Built a distributed LRU cache in Go with Raft consensus, achieving 50,000 ops/sec.",
      "skills": ["Go", "Raft", "gRPC"],
      "metric": "50,000 ops/sec",
      "evidence_quote": "built a distributed LRU cache in Go using Raft consensus to achieve 50,000 ops/sec",
      "style_tags": ["backend", "systems", "performance"],
      "variants": [
        "Engineered Go in-memory LRU cache with Raft consensus replicating across nodes.",
        "Scaled distributed caching layer to 50k ops/sec with sub-2ms p99 latency."
      ]
    }
  ]
}
"""


def estimate_suggest_tokens(detail_text: str, project_title: str) -> dict[str, int]:
    """Provide a reliable token estimate for the interactive Gemini call."""
    prompt_chars = len(SUGGEST_FACTS_SYSTEM) + len(detail_text) + len(project_title) + 200
    est_input = max(100, prompt_chars // 4)
    est_output = 800
    return {
        "input_tokens": est_input,
        "output_tokens": est_output,
        "total_tokens": est_input + est_output,
    }


def suggest_facts_from_writeup(
    gemini_client: Any,
    project: Project,
    existing_facts: list[dict[str, Any]] | None = None,
    model: str = "gemini-3.8-flash",
) -> dict[str, Any]:
    """Call Gemini to extract candidate facts, then immediately run deterministic validation."""
    user_prompt = f"""Project Title: {project.title}
Role: {project.role}
Stack: {', '.join(project.stack)}
One-Liner: {project.one_liner}

DETAIL WRITE-UP:
{project.detail_text}
"""
    tokens = estimate_suggest_tokens(project.detail_text, project.title)

    response_schema = {
        "type": "OBJECT",
        "properties": {
            "candidates": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "text": {"type": "STRING"},
                        "skills": {"type": "ARRAY", "items": {"type": "STRING"}},
                        "metric": {"type": "STRING"},
                        "evidence_quote": {"type": "STRING"},
                        "style_tags": {"type": "ARRAY", "items": {"type": "STRING"}},
                        "variants": {"type": "ARRAY", "items": {"type": "STRING"}},
                    },
                    "required": ["text", "skills", "evidence_quote"],
                },
            }
        },
        "required": ["candidates"],
    }

    thinking_level = None if model.startswith(("gemini-2.5", "claude")) else ("low" if model.startswith("gemini-3.8") else "minimal")
    thinking_budget = 0 if model.startswith("gemini-2.5-flash") else (1024 if model.startswith("gemini-2.5-pro") else None)
    raw_result = gemini_client.generate_json(
        model=model,
        system_instruction=SUGGEST_FACTS_SYSTEM,
        user_text=user_prompt,
        response_schema=response_schema,
        thinking_level=thinking_level,
        max_output_tokens=4096,
        thinking_budget=thinking_budget,
    )

    content = raw_result.text if hasattr(raw_result, "text") else str(raw_result)
    parsed = json.loads(content) if isinstance(content, str) else content
    raw_candidates = parsed.get("candidates", []) if isinstance(parsed, dict) else []

    validator = ProjectFactValidator(existing_facts=existing_facts)
    valid_candidates: list[dict[str, Any]] = []
    rejected_candidates: list[dict[str, Any]] = []

    for raw in raw_candidates:
        raw_metric = normalize_metric(str(raw["metric"]) if raw.get("metric") is not None else None)
        cand_text = str(raw.get("text", "")).strip()
        evidence = str(raw.get("evidence_quote", "")).strip()
        chosen_metric = pick_performance_metric(f"{cand_text} {evidence}", preferred=raw_metric)
        cand = CandidateFact(
            text=cand_text,
            skills=[str(s).strip() for s in raw.get("skills", []) if str(s).strip()],
            metric=chosen_metric,
            evidence_quote=evidence,
            style_tags=[str(t).strip() for t in raw.get("style_tags", []) if str(t).strip()],
            variants=[str(v).strip() for v in raw.get("variants", []) if str(v).strip()][:3],
        )
        val = validator.validate(cand, project.detail_text, project.stack)
        val_dict = val.to_dict()
        if val.valid:
            valid_candidates.append(val_dict)
        else:
            rejected_candidates.append(val_dict)

    input_tokens = getattr(raw_result, "input_tokens", tokens["input_tokens"])
    output_tokens = getattr(raw_result, "output_tokens", tokens["output_tokens"])
    suggested_stack = [] if project.stack else derive_tech_stack_from_writeup(project.detail_text)

    return {
        "status": "ok",
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "valid_count": len(valid_candidates),
        "rejected_count": len(rejected_candidates),
        "valid_candidates": valid_candidates,
        "rejected_candidates": rejected_candidates,
        "suggested_stack": suggested_stack,
    }


def split_into_sentences(
    detail_text: str,
    stack: list[str] | None = None,
    existing_facts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministic fallback without Gemini: split write-up into candidate sentences for approval."""
    stack = stack or []
    # Split by period/semicolon/newline followed by space or capital letter
    raw_sentences = re.split(r"(?<=[.!?])\s+|\n+", detail_text)
    validator = ProjectFactValidator(existing_facts=existing_facts)

    valid_candidates: list[dict[str, Any]] = []
    rejected_candidates: list[dict[str, Any]] = []

    for sent in raw_sentences:
        clean = normalize_whitespace(sent).rstrip(".")
        if len(clean) < 20:
            continue

        # Detect performance metric (skip hardware memory specs like '8 GB' when another metric exists)
        metric = pick_performance_metric(clean)

        # Detect matched stack skills in this sentence
        matched_skills = [s for s in stack if re.search(rf"\b{re.escape(s.lower())}\b", clean.lower())]

        cand = CandidateFact(
            text=clean + ".",
            skills=matched_skills,
            metric=metric,
            evidence_quote=clean,
            style_tags=["backend"] if "backend" in clean.lower() else ["general"],
            variants=[],
        )
        val = validator.validate(cand, detail_text, stack)
        val_dict = val.to_dict()
        if val.valid:
            valid_candidates.append(val_dict)
        else:
            rejected_candidates.append(val_dict)

    suggested_stack = [] if stack else derive_tech_stack_from_writeup(detail_text)
    return {
        "status": "ok",
        "method": "deterministic_sentence_split",
        "valid_count": len(valid_candidates),
        "rejected_count": len(rejected_candidates),
        "valid_candidates": valid_candidates,
        "rejected_candidates": rejected_candidates,
        "suggested_stack": suggested_stack,
    }

