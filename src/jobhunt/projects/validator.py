"""Deterministic validator for candidate project facts (Brief v18a).

Rules (deterministic validation before anything is shown):
1. The evidence quote must occur verbatim (whitespace-normalised) in the write-up.
2. Every number, percentage, money value, and every technology or product name in the text
   and variants must appear in the write-up or in the project's stack field
   (case-insensitive, with an alias table such as Node/Node.js, Postgres/PostgreSQL).
3. No claim words the write-up does not support ('led', 'managed N people', 'founded',
   'reduced by', 'production', 'users' with numbers) unless present in the source.
4. Length limits: at most 220 characters; starts with a past-tense action verb;
   no first person; no markup.
5. If a metric is given, it must appear verbatim from the write-up or be null.
6. Near-duplicate suppression against existing facts (show the existing one instead).
7. Rejected candidates are listed with the rule they broke, never silently dropped.
8. (v18b) Unrecognised-term check: a token that looks like a product or tool name and occurs neither in the write-up
   nor in the stack field is reported as a visible WARNING ("term not found in your write-up: X, check it"). It does
   not reject the candidate, but "Approve all valid" skips candidates that carry it.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from jobhunt.projects.lexicon import MEASUREMENT_TOKENS, ORDINARY_WORDS
from jobhunt.projects.models import CandidateFact, ValidatedCandidate
from jobhunt.tailoring.facts import normalize

MAX_FACT_LENGTH = 220
DUPLICATE_RATIO = 0.82

# Aliases for technology and product names (bidirectional lowercase canonical mapping)
_TECH_ALIASES_RAW: list[list[str]] = [
    ["node", "node.js", "nodejs"],
    ["postgres", "postgresql", "psql"],
    ["react", "react.js", "reactjs"],
    ["vue", "vue.js", "vuejs"],
    ["angular", "angularjs", "angular.js"],
    ["mongo", "mongodb"],
    ["k8s", "kubernetes"],
    ["ts", "typescript"],
    ["js", "javascript"],
    ["py", "python"],
    ["go", "golang"],
    ["rust", "rustlang"],
    ["cpp", "c++"],
    ["csharp", "c#", ".net", "dotnet"],
    ["aws", "amazon web services"],
    ["gcp", "google cloud", "google cloud platform"],
    ["azure", "microsoft azure"],
    ["next", "next.js", "nextjs"],
    ["tailwind", "tailwindcss"],
    ["tf", "tensorflow"],
    ["torch", "pytorch"],
    ["es", "elasticsearch"],
    ["kafka", "apache kafka"],
    ["spark", "apache spark"],
    ["flink", "apache flink"],
    ["airflow", "apache airflow"],
    ["redis", "redis cache"],
    ["grpc", "protobuf", "protocol buffers"],
]

TECH_ALIASES: dict[str, set[str]] = {}
for _group in _TECH_ALIASES_RAW:
    _s = {item.lower() for item in _group}
    for item in _group:
        TECH_ALIASES[item.lower()] = _s

_FIRST_PERSON = re.compile(r"\b(i|me|my|myself|we|us|our|ourselves)\b", re.IGNORECASE)
# Allow plain characters such as $, %, &, # (escaped safely by the LaTeX renderer);
# reject backslashes, braces, HTML tags, markdown bold/code/links.
_MARKUP = re.compile(r"[{}\\]|\*\*|`|\[[^\]]*\]\([^)]*\)|<[^>]+>")

# Common past-tense action verbs allowed at the start of a fact
_PAST_ACTION_VERBS = frozenset({
    "built", "engineered", "developed", "designed", "implemented", "created",
    "architected", "deployed", "migrated", "optimized", "refactored", "scaled",
    "automated", "configured", "reduced", "increased", "accelerated", "trained",
    "fine-tuned", "evaluated", "integrated", "authored", "launched", "benchmarked",
    "profiled", "secured", "monitored", "orchestrated", "established", "standardized",
    "delivered", "spearheaded", "containerized", "provisioned", "streamlined",
    "simplified", "decoupled", "parallelized", "maintained", "instrumented",
    "resolved", "audited", "tested", "verified", "generated", "synthesized",
    "scraped", "parsed", "indexed", "published", "pioneered", "constructed",
    "led", "managed", "founded", "shipped", "executed", "prototyped", "structured",
    "conducted", "formulated", "spearheaded", "spearheaded", "revamped",
})

# Claim words that require direct source ground
_CLAIM_WORDS = (
    (re.compile(r"\bled\b", re.I), "led", re.compile(r"\bled\b", re.I)),
    (re.compile(r"\bmanaged(?:\s+\d+\s+people)?\b", re.I), "managed", re.compile(r"\bmanaged\b", re.I)),
    (re.compile(r"\bfounded\b", re.I), "founded", re.compile(r"\bfounded\b", re.I)),
    (re.compile(r"\breduced\s+by\b", re.I), "reduced by", re.compile(r"\breduced\s+by\b", re.I)),
    (re.compile(r"\bproduction\b", re.I), "production", re.compile(r"\bproduction\b", re.I)),
    (re.compile(r"\baverag(?:e|ed|ing)\b", re.I), "average/averaging", re.compile(r"\b(?:average|avg|mean)\b", re.I)),
    (re.compile(r"\b\d+(?:[kKmM+]|\s*(?:k|m|million|thousand))?\s+users\b", re.I), "users with numbers", re.compile(r"\b\d+(?:[kKmM+]|\s*(?:k|m|million|thousand))?\s+users\b", re.I)),
)


_NULL_METRIC_VALUES = frozenset({"", "null", "none", "n/a", "na", "nil"})
_QUOTE_TRANSLATION = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u2032": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2033": '"',
})


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_quotes(text: str) -> str:
    """Normalize curly/smart quotes to ASCII equivalents for verbatim evidence comparison."""
    return text.translate(_QUOTE_TRANSLATION)


def normalize_metric(metric: str | None) -> str | None:
    """Treat 'null', 'none', 'n/a', 'na', or empty string as no metric."""
    if metric is None:
        return None
    cleaned = metric.strip()
    if cleaned.lower() in _NULL_METRIC_VALUES:
        return None
    return cleaned


def extract_numbers_and_metrics(text: str) -> list[str]:
    """Find numeric tokens, percentages, money values, and multipliers (e.g. 50k, 10x, 99.9%, $5,000, 2ms)."""
    # Exclude single digits like '1' or '2' if purely syntactic, but keep numbers >= 10 or with units
    tokens: list[str] = []
    # Money
    for m in re.finditer(r"\$\s*\d+(?:,\d{3})*(?:\.\d+)?(?:\s*[kKmMbB])?\b", text):
        tokens.append(m.group(0).strip())
    # Percentages
    for m in re.finditer(r"\b\d+(?:\.\d+)?%", text):
        tokens.append(m.group(0).strip())
    # Multipliers & measurements (10x, 50k, 50,000, 2ms, 500ms, 10M)
    for m in re.finditer(r"\b\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:k|m|b|x|ms|s|gb|mb|kb|tb|ops/sec|qps|rpm))?\b", text, re.I):
        val = m.group(0).strip()
        if val and any(c.isdigit() for c in val):
            tokens.append(val)
    return tokens


def _number_matches(needle: str, haystack: str) -> bool:
    """Check if a number/metric needle exists in haystack, accounting for 50k vs 50,000 vs 50000."""
    needle_norm = needle.lower().replace(",", "").replace(" ", "")
    hay_norm = haystack.lower().replace(",", "").replace(" ", "")
    if needle_norm in hay_norm:
        return True

    # Check k -> 000
    m_k = re.match(r"^(\d+(?:\.\d+)?)k$", needle_norm)
    if m_k:
        num = float(m_k.group(1))
        alt = str(int(num * 1000))
        if alt in hay_norm:
            return True

    # Check m -> 000000
    m_m = re.match(r"^(\d+(?:\.\d+)?)m$", needle_norm)
    if m_m:
        num = float(m_m.group(1))
        alt = str(int(num * 1000000))
        if alt in hay_norm:
            return True

    return False


def _tech_matches(tech: str, text: str, stack: list[str]) -> bool:
    """Check if technology or its aliases appear in write-up or project stack."""
    clean_tech = tech.lower().strip()
    if not clean_tech:
        return True

    # Direct match in stack
    stack_lowered = [s.lower().strip() for s in stack]
    if clean_tech in stack_lowered:
        return True

    # Regex word match in text
    pattern = rf"(?<!\w){re.escape(clean_tech)}(?!\w)"
    if re.search(pattern, text, re.I):
        return True

    # Check alias table
    aliases = TECH_ALIASES.get(clean_tech, {clean_tech})
    for alias in aliases:
        if alias in stack_lowered:
            return True
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text, re.I):
            return True

    return False


_TERM_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+#]*(?:[./_-][A-Za-z0-9+#]+)*")
_NON_ALNUM = re.compile(r"[^a-z0-9+#]+")
_WORD_ONLY = re.compile(r"[A-Za-z][A-Za-z0-9]*")
UNRECOGNISED_TERM_WARNING = "term not found in your write-up: {term}, check it"


def _squash(text: str) -> str:
    """Lower-case and drop every separator, so 'Node.js', 'node js' and 'node-js' compare equal."""
    return _NON_ALNUM.sub("", text.lower())


def _strip_possessive(token: str) -> str:
    return token[:-2] if token.lower().endswith(("'s", "’s")) else token


def _looks_like_tool_name(token: str, *, sentence_start: bool, known_words: frozenset[str]) -> bool:
    """CamelCase, digits, an inner dot or hyphen, an ALL-CAPS acronym of 2 to 6 letters, or a capitalised word in the
    middle of a sentence that is not an ordinary English word."""
    low = token.lower()
    if low in MEASUREMENT_TOKENS or len(token) < 2:
        return False
    if re.fullmatch(r"[a-z]+-\d[\d.,]*[a-z%]*", low):          # sub-2ms, under-5s: a measurement, checked by Rule 2
        return False
    if any(ch.isdigit() for ch in token):                      # S3, k8s, Python3, x86-64
        return True
    if "." in token or "_" in token:                           # Node.js, scikit.learn
        return True
    if "-" in token:                                           # scikit-learn, but not real-time or fault-tolerant
        parts = [p.lower() for p in token.split("-") if p]
        return not all(p in ORDINARY_WORDS or p in known_words for p in parts)
    if token.isupper():                                        # API, REST, SQL
        return 2 <= len(token) <= 6
    if re.search(r"[a-z][A-Z]", token[1:]) or re.search(r"[A-Z]{2,}[a-z]", token):      # FastAPI, gRPC, LangChain
        return True
    if token[0].isupper() and not sentence_start and low not in ORDINARY_WORDS and low not in known_words:
        return True
    return False


def find_unrecognised_terms(texts: list[str], detail_text: str, stack: list[str] | None = None) -> list[str]:
    """Tool-like tokens in the candidate texts that occur neither in the write-up nor in the stack field.

    The comparison ignores case and separators and uses the alias table, so Node/Node.js and Postgres/PostgreSQL do not
    warn. The result is in order of first appearance and has no duplicates.
    """
    stack = stack or []
    writeup_words = frozenset(w.lower() for w in _WORD_ONLY.findall(detail_text))
    stack_words = frozenset(w.lower() for item in stack for w in _WORD_ONLY.findall(item))
    known_words = writeup_words | stack_words
    stack_squashed = {_squash(item) for item in stack if item.strip()}
    writeup_tokens = {_squash(_strip_possessive(m.group(0))) for m in _TERM_TOKEN.finditer(detail_text)}
    present_pool = stack_squashed | writeup_tokens
    writeup_squashed = _squash(detail_text)

    def present(term: str) -> bool:
        key = _squash(term)
        if not key:
            return True
        variants = {key}
        for alias in TECH_ALIASES.get(term.lower(), ()):
            variants.add(_squash(alias))
        if key.endswith("s") and len(key) > 3:
            variants.add(key[:-1])
        if variants & present_pool:
            return True
        # 'low-latency' written as 'low latency', 'Node.js' as 'node js': a squashed substring that starts and ends
        # on a word boundary of the original write-up.
        lowered = detail_text.lower()
        for variant in variants:
            if len(variant) >= 3 and variant in writeup_squashed:
                loose = r"[\W_]*".join(re.escape(ch) for ch in variant)
                if re.search(r"(?<![a-z0-9])" + loose + r"(?![a-z0-9])", lowered):
                    return True
        # Prefix / model-family match (case-insensitive): e.g. "Qwen" vs "qwen2.5:7b-instruct", "Llama" vs "llama3.1:8b"
        raw_low = term.lower().strip()
        if len(raw_low) >= 3 and raw_low.isalpha():
            if re.search(rf"(?<![a-z0-9]){re.escape(raw_low)}(?=\d|[-_.:/])", lowered):
                return True
        for pool_tok in present_pool:
            if len(key) >= 3 and pool_tok.startswith(key):
                suffix = pool_tok[len(key):]
                if suffix and (suffix[0].isdigit() or len(key) >= 5):
                    return True
        return False

    found: list[str] = []
    seen: set[str] = set()
    for text in texts:
        cleaned = normalize_whitespace(text)
        for match in _TERM_TOKEN.finditer(cleaned):
            token = _strip_possessive(match.group(0)).rstrip(".-/_")
            before = cleaned[: match.start()].rstrip()
            sentence_start = not before or before[-1] in ".!?:;•-"
            if not token or not _looks_like_tool_name(token, sentence_start=sentence_start, known_words=known_words):
                continue
            key = token.lower()
            if key in seen:
                continue
            seen.add(key)
            if not present(token):
                found.append(token)
    return found


def is_past_action_verb(word: str) -> bool:
    """Check if a word is an acceptable past-tense action verb."""
    w = word.lower().strip(".,:;!?-")
    if w in _PAST_ACTION_VERBS:
        return True
    if len(w) >= 4 and w.endswith("ed") and not w.endswith("eed"):
        return True
    return False


class ProjectFactValidator:
    """Deterministic validator verifying that candidate facts strictly adhere to write-up evidence."""

    def __init__(self, existing_facts: list[dict[str, Any]] | None = None) -> None:
        self.existing_facts = existing_facts or []

    def _validate_single_text(
        self,
        txt: str,
        label: str,
        detail_text: str,
        norm_writeup: str,
    ) -> tuple[list[str], str | None]:
        """Validate form, numbers, and claim words for a single fact or variant text."""
        problems: list[str] = []
        rule_broken: str | None = None
        cleaned = normalize_whitespace(txt)
        lower_label = label.lower()

        if not cleaned:
            problems.append(f"{label} is empty.")
            return problems, "empty_text"

        if len(cleaned) > MAX_FACT_LENGTH:
            problems.append(f"{label} exceeds {MAX_FACT_LENGTH} characters ({len(cleaned)} chars).")
            rule_broken = rule_broken or "length_exceeded"

        if _FIRST_PERSON.search(cleaned):
            problems.append(f"{label} contains first-person pronouns (I, me, my, we, our).")
            rule_broken = rule_broken or "first_person_pronoun"

        if _MARKUP.search(cleaned):
            problems.append(f"{label} contains forbidden markup characters.")
            rule_broken = rule_broken or "markup_not_allowed"

        first_word = cleaned.split()[0] if cleaned.split() else ""
        if not is_past_action_verb(first_word):
            problems.append(
                f"{label} must start with a past-tense action verb (e.g. Built, Designed, Implemented); found '{first_word}'."
            )
            rule_broken = rule_broken or "action_verb_required"

        for num in extract_numbers_and_metrics(cleaned):
            if num in {"1", "2", "3"} and num not in norm_writeup:
                continue
            if not _number_matches(num, detail_text):
                problems.append(
                    f"Contains number/metric '{num}' in {lower_label}: number not in write-up; derived numbers must be written in the write-up."
                )
                rule_broken = rule_broken or "invented_number"

        for pattern, claim_name, source_pattern in _CLAIM_WORDS:
            if pattern.search(cleaned) and not source_pattern.search(detail_text):
                problems.append(
                    f"Claims '{claim_name}' in {lower_label} which is not supported by the write-up."
                )
                rule_broken = rule_broken or "unsupported_claim_word"

        return problems, rule_broken

    def validate(
        self,
        candidate: CandidateFact,
        detail_text: str,
        stack: list[str] | None = None,
    ) -> ValidatedCandidate:
        stack = stack or []
        problems: list[str] = []
        rule_broken: str | None = None
        dropped_variants: list[dict[str, Any]] = []

        norm_writeup = normalize_whitespace(detail_text)
        norm_writeup_low = norm_writeup.lower()
        norm_writeup_quote = normalize_whitespace(normalize_quotes(detail_text)).lower()

        # Rule 1: Evidence quote must occur verbatim (whitespace and quote-style normalised) in the write-up
        if not candidate.evidence_quote or not candidate.evidence_quote.strip():
            problems.append("Candidate fact is missing an evidence quote.")
            rule_broken = rule_broken or "missing_evidence_quote"
        else:
            norm_quote = normalize_whitespace(normalize_quotes(candidate.evidence_quote)).lower()
            if norm_quote not in norm_writeup_quote:
                problems.append("Evidence quote does not appear verbatim in the write-up.")
                rule_broken = rule_broken or "evidence_quote_not_verbatim"

        # Rules 2, 3, 4 on the base fact text (rejects the whole candidate if broken)
        base_problems, base_rule = self._validate_single_text(
            candidate.text, "Fact text", detail_text, norm_writeup
        )
        problems.extend(base_problems)
        rule_broken = rule_broken or base_rule

        # Rules 2, 3, 4 on each variant separately (v24 Part C: bad variants are dropped, never kill a valid base fact)
        kept_variants: list[str] = []
        variant_drop_warnings: list[str] = []
        for idx, variant in enumerate(candidate.variants, start=1):
            v_problems, v_rule = self._validate_single_text(
                variant, f"Variant {idx}", detail_text, norm_writeup
            )
            v_unrec = find_unrecognised_terms([variant], detail_text, stack)
            if v_problems:
                dropped_variants.append({
                    "variant": variant,
                    "rule_broken": v_rule,
                    "problems": v_problems,
                    "unrecognised_terms": v_unrec,
                })
                variant_drop_warnings.append(
                    f"Variant {idx} dropped ({v_rule}): {v_problems[0]}"
                )
            else:
                kept_variants.append(variant)

        # Rule 2b: Technology or product names must appear in write-up or stack
        for skill in candidate.skills:
            if not _tech_matches(skill, detail_text, stack):
                problems.append(f"Contains technology/skill '{skill}' not found in write-up or project stack.")
                rule_broken = rule_broken or "invented_technology"

        # Rule 5: Metric grounding ('null', 'none', 'n/a', '' mean no metric)
        clean_metric = normalize_metric(candidate.metric)
        if clean_metric:
            norm_metric = normalize_whitespace(clean_metric).lower()
            if norm_metric not in norm_writeup_low:
                problems.append(f"Metric '{clean_metric}' does not appear verbatim in the write-up.")
                rule_broken = rule_broken or "unsupported_metric"

        # Rule 6: Near-duplicate suppression against existing facts
        is_dup = False
        dup_id: str | None = None
        dup_text: str | None = None
        target_norm = normalize(candidate.text)
        if target_norm:
            best_ratio = 0.0
            for item in self.existing_facts:
                other_norm = normalize(str(item.get("text", "")))
                if not other_norm:
                    continue
                ratio = 1.0 if other_norm == target_norm else difflib.SequenceMatcher(None, target_norm, other_norm).ratio()
                if ratio >= DUPLICATE_RATIO and ratio > best_ratio:
                    best_ratio = ratio
                    dup_id = str(item.get("id"))
                    dup_text = str(item.get("text"))
                    is_dup = True

            if is_dup and dup_id and dup_text:
                problems.append(
                    f"Near-duplicate of existing fact {dup_id} (similarity {round(best_ratio, 2)}): '{dup_text[:60]}...'"
                )
                rule_broken = rule_broken or "near_duplicate"

        # Rule 8 (v18b): tool-like terms in base + kept variants that appear nowhere in the write-up or stack
        surviving_texts = [candidate.text, *kept_variants]
        unrecognised = find_unrecognised_terms(surviving_texts, detail_text, stack)
        warnings = [UNRECOGNISED_TERM_WARNING.format(term=term) for term in unrecognised]
        warnings.extend(variant_drop_warnings)

        # Build output candidate with normalized metric and surviving variants only
        cleaned_candidate = CandidateFact(
            text=candidate.text,
            skills=list(candidate.skills),
            metric=clean_metric,
            evidence_quote=candidate.evidence_quote,
            style_tags=list(candidate.style_tags),
            variants=kept_variants,
        )

        is_valid = len(problems) == 0
        return ValidatedCandidate(
            candidate=cleaned_candidate,
            valid=is_valid,
            problems=problems,
            warnings=warnings,
            unrecognised_terms=unrecognised,
            dropped_variants=dropped_variants,
            rule_broken=rule_broken,
            is_duplicate=is_dup,
            duplicate_fact_id=dup_id,
            duplicate_fact_text=dup_text,
        )


def validate_candidate_fact(
    candidate: CandidateFact,
    detail_text: str,
    stack: list[str] | None = None,
    existing_facts: list[dict[str, Any]] | None = None,
) -> ValidatedCandidate:
    """Convenience helper to run all deterministic validations on a candidate fact."""
    validator = ProjectFactValidator(existing_facts=existing_facts)
    return validator.validate(candidate, detail_text, stack)
