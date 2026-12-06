"""Job understanding for dynamic tailoring (Brief v18b, phase 2): weighted requirement terms, deterministic.

The vocabulary is the existing alias-aware concept table (`tailoring.keywords`) extended with a lexicon built from the
user's own approved facts (keywords, skills, project stacks), so a term such as Raft or Qdrant that no taxonomy knows is
still recognised when a posting names it. Weights follow the same line rules as the classic engine (a requirements list
weighs more than a responsibilities list), the title weighs most, and repeats add a small bonus.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from jobhunt.tailoring.keywords import (
    LINE_WEIGHTS, REPEAT_BONUS, TITLE_WEIGHT, _BULLET, _OPTIONAL_HEADER, _REQUIRED_HEADER, _RESPONSIBILITY_HEADER,
    concepts, job_keyword_weights,
)

STYLE_TAGS = ("backend", "frontend", "ai", "data", "devops", "systems", "performance", "security", "impact")

# which style tags a concept points at (used for the role-family / style-tag component)
CONCEPT_TAGS: dict[str, tuple[str, ...]] = {
    "rag": ("ai",), "llm": ("ai",), "genai": ("ai",), "machine learning": ("ai", "data"), "deep learning": ("ai",),
    "nlp": ("ai",), "computer vision": ("ai",), "agents": ("ai",), "embeddings": ("ai",), "vector database": ("ai", "data"),
    "pytorch": ("ai",), "tensorflow": ("ai",), "langchain": ("ai",), "openai": ("ai",), "gemini": ("ai",),
    "hugging face": ("ai",), "mlops": ("ai", "devops"), "scikit-learn": ("ai", "data"), "xgboost": ("ai", "data"),
    "prompt engineering": ("ai",), "evaluation": ("ai",),
    "postgresql": ("backend", "data"), "rest": ("backend",), "api": ("backend",), "microservices": ("backend",),
    "fastapi": ("backend",), "flask": ("backend",), "django": ("backend",), "node.js": ("backend",), "java": ("backend",),
    "spring boot": ("backend",), "redis": ("backend", "performance"), "kafka": ("backend", "systems"), "graphql": ("backend",),
    "mongodb": ("backend", "data"), "nosql": ("backend", "data"), "sql": ("backend", "data"), "mysql": ("backend", "data"),
    "oracle": ("backend", "data"), "event-driven": ("backend", "systems"), "jpa/hibernate": ("backend",),
    "react": ("frontend",), "next.js": ("frontend",), "typescript": ("frontend",), "javascript": ("frontend",),
    "html/css": ("frontend",), "tailwind": ("frontend",), "angular": ("frontend",),
    "docker": ("devops",), "kubernetes": ("devops", "systems"), "ci/cd": ("devops",), "terraform": ("devops",),
    "aws": ("devops",), "gcp": ("devops",), "infrastructure as code": ("devops",), "devops": ("devops",),
    "cloud": ("devops",), "monitoring": ("devops",), "linux": ("systems", "devops"), "unix": ("systems",),
    "multithreading": ("systems", "performance"), "c++": ("systems", "performance"),
    "pandas": ("data",), "spark": ("data",), "airflow": ("data",), "data pipelines": ("data",), "data science": ("data",),
    "statistics": ("data",), "tableau": ("data",),
    "guardrails": ("security",), "security": ("security",),
    "testing": ("backend",), "dsa": ("systems",),
}
FAMILY_TAGS: dict[str, tuple[str, ...]] = {
    "ai_ml": ("ai", "data"),
    "fullstack": ("frontend", "backend"),
    "backend": ("backend", "systems", "devops"),
    "data": ("data",),
    "devops": ("devops", "systems"),
    "systems": ("systems", "performance"),
    "security": ("security",),
}

_STOP_TERMS = frozenset("""a an and or the of in on to for with as at by from is are be it this that i we you our not no
    new old use used using work works working team teams company role roles job jobs great good best well high low
    time year years day days one two three first second more most other any all some many each every code data system
    systems software engineer engineering developer development experience experienced skills skill ability strong
    knowledge understanding build building design designed designing build""".split())


def tags_for_concepts(found: Iterable[str]) -> set[str]:
    tags: set[str] = set()
    for concept in found:
        tags.update(CONCEPT_TAGS.get(concept, ()))
    return tags


@dataclass
class TermMatcher:
    """Finds canonical concepts plus the user's lexicon terms in a text."""

    lexicon: frozenset[str] = frozenset()
    _pattern: re.Pattern[str] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        terms = sorted(self.lexicon, key=len, reverse=True)
        if terms:
            self._pattern = re.compile(
                r"(?<![a-z0-9+#.])(" + "|".join(re.escape(term) for term in terms) + r")(?![a-z0-9+#])", re.IGNORECASE)

    def find(self, text: str) -> list[str]:
        """Terms in order of appearance, with repeats."""
        found = list(concepts(text))
        if self._pattern is not None:
            found += [m.group(1).lower() for m in self._pattern.finditer(text.replace("’", "'"))]
        return found

    def covered(self, text: str) -> frozenset[str]:
        return frozenset(self.find(text))


def build_lexicon(phrases: Iterable[str]) -> frozenset[str]:
    """Terms from the user's approved facts that the concept table does not already know."""
    lexicon: set[str] = set()
    for phrase in phrases:
        term = re.sub(r"\s+", " ", str(phrase).strip().lower())
        if len(term) < 2 or len(term) > 32 or term in _STOP_TERMS or concepts(term):
            continue
        if re.fullmatch(r"[\d.%,+x ]+", term):
            continue
        lexicon.add(term)
    return frozenset(lexicon)


@dataclass
class JobTerms:
    weights: dict[str, float]                 # term -> weight, best first
    title_terms: frozenset[str]
    matcher: TermMatcher
    family: str | None = None
    level: str | None = None
    tags: dict[str, float] = field(default_factory=dict)
    top_n: int = 24

    @property
    def top(self) -> dict[str, float]:
        return dict(list(self.weights.items())[: self.top_n])

    @property
    def total(self) -> float:
        return sum(self.top.values())

    def share(self, text: str) -> float:
        """Weighted share (0..1) of the top requirement terms a text covers."""
        wanted = self.top
        if not wanted:
            return 0.0
        present = self.matcher.covered(text)
        return sum(w for term, w in wanted.items() if term in present) / sum(wanted.values())


def understand_job(title: str, description: str, lexicon: frozenset[str] = frozenset(), *, family: str | None = None,
                   level: str | None = None, top_n: int = 24) -> JobTerms:
    """Weighted requirement terms of one posting (deterministic)."""
    weights = dict(job_keyword_weights(title, description))
    matcher = TermMatcher(lexicon)
    if lexicon:
        best: dict[str, float] = {}
        repeats: dict[str, int] = {}
        title_hits = set(matcher.find(title)) - set(concepts(title))
        for term in title_hits:
            best[term] = TITLE_WEIGHT
        state = "base"
        for raw in re.split(r"\n+", description):
            line = raw.strip()
            if not line:
                continue
            bullet = bool(_BULLET.match(line))
            if _OPTIONAL_HEADER.search(line) and (not bullet or len(line) < 80):
                state = "optional" if not bullet else state
            elif _REQUIRED_HEADER.search(line) and not bullet:
                state = "required"
            elif _RESPONSIBILITY_HEADER.search(line) and not bullet:
                state = "responsibility"
            elif not bullet and len(line) > 140:
                state = "base"
            weight = LINE_WEIGHTS[state]
            if _OPTIONAL_HEADER.search(line):
                weight = min(weight, LINE_WEIGHTS["optional"])
            elif not bullet and _REQUIRED_HEADER.search(line):
                weight = max(weight, 2.0)
            for term in set(matcher.find(line)) - set(concepts(line)):
                if term in best:
                    repeats[term] = repeats.get(term, 0) + 1
                best[term] = max(best.get(term, 0.0), weight)
        for term, value in best.items():
            weights[term] = round(value + REPEAT_BONUS * min(repeats.get(term, 0), 3), 3)
        weights = dict(sorted(weights.items(), key=lambda item: (-item[1], item[0])))
    found = {c for c in concepts(f"{title} {description}")}
    tag_weight: dict[str, float] = {}
    for term, weight in list(weights.items())[: top_n]:
        for tag in CONCEPT_TAGS.get(term, ()):
            tag_weight[tag] = tag_weight.get(tag, 0.0) + weight
    for tag in FAMILY_TAGS.get(family or "", ()):
        tag_weight[tag] = tag_weight.get(tag, 0.0) + 1.0
    top_tag = max(tag_weight.values(), default=0.0)
    tags = {tag: round(value / top_tag, 3) for tag, value in sorted(tag_weight.items())} if top_tag else {}
    _ = found
    return JobTerms(weights, frozenset(set(concepts(title)) | (set(matcher.find(title)))), matcher, family, level, tags, top_n)


__all__ = ["CONCEPT_TAGS", "FAMILY_TAGS", "JobTerms", "STYLE_TAGS", "TermMatcher", "build_lexicon", "tags_for_concepts",
           "understand_job"]
