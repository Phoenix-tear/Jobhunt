"""Score of one fact for one job (Brief v18b, phase 2). Every part is 0..1 and shown to the user.

parts: semantic (embeddings, optional), terms (weighted requirement overlap), family (style tags vs the role family and
posting), impact (a metric or number), recency (how recent the entry is), priority (fact + project priority),
flagship (project flag). A part that cannot be computed is left out and the remaining weights are renormalised.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from jobhunt.config import DynamicTailoringSettings
from jobhunt.tailoring.dynamic.pool import PoolEntry, PoolFact
from jobhunt.tailoring.dynamic.terms import CONCEPT_TAGS, JobTerms

PART_NAMES = ("semantic", "terms", "family", "impact", "recency", "priority", "flagship")
TERM_SATURATION = 0.25            # covering a quarter of the weighted requirement terms is a full terms score


class SemanticScorer(Protocol):
    """Embeddings provider. Returns one similarity (0..1) per text, or None when it is not available."""

    def similarities(self, job_text: str, texts: list[str]) -> list[float] | None: ...


@dataclass
class FactScore:
    fact_id: str
    parts: dict[str, float]
    total: float
    covered: tuple[str, ...]               # requirement terms the fact itself covers (top terms, best first)
    unavailable: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {"fact_id": self.fact_id, "parts": {k: round(v, 3) for k, v in self.parts.items()},
                "total": round(self.total, 3), "covered": list(self.covered), "unavailable": list(self.unavailable)}


_NUMBER = re.compile(r"\d")


def fact_tags(fact: PoolFact) -> set[str]:
    tags = {t.lower() for t in fact.tags}
    from jobhunt.tailoring.keywords import concepts

    for concept in concepts(fact.search_text):
        tags.update(CONCEPT_TAGS.get(concept, ()))
    return tags


def covered_terms(fact: PoolFact, job: JobTerms) -> tuple[str, ...]:
    present = job.matcher.covered(fact.search_text)
    top = job.top
    return tuple(t for t in top if t in present)


def recency_part(entry: PoolEntry) -> float | None:
    year = entry.recency_year
    if year is None:
        return None
    return max(0.0, 1.0 - max(0, date.today().year - year) / 8.0)


def score_facts(entries: list[PoolEntry], job: JobTerms, settings: DynamicTailoringSettings,
                semantic: SemanticScorer | None = None) -> dict[str, FactScore]:
    """Deterministic scores for every fact in the given entries (keys are fact ids)."""
    weights = {k: float(v) for k, v in settings.weights.items() if k in PART_NAMES and float(v) > 0}
    facts = [(entry, fact) for entry in entries for fact in entry.facts]
    sims: list[float] | None = None
    if semantic is not None and settings.use_embeddings and "semantic" in weights and facts:
        sims = semantic.similarities(f"{job.family or ''} " + " ".join(job.top), [f.search_text for _, f in facts])
        if sims is not None and len(sims) != len(facts):
            sims = None
    top_total = sum(job.top.values())
    scores: dict[str, FactScore] = {}
    for index, (entry, fact) in enumerate(facts):
        covered = covered_terms(fact, job)
        share = (sum(job.top[t] for t in covered) / top_total) if top_total else 0.0
        parts: dict[str, float | None] = {
            "semantic": None if sims is None else max(0.0, min(1.0, sims[index])),
            "terms": min(1.0, share / TERM_SATURATION) if top_total else None,
            "family": None,
            "impact": 1.0 if fact.metric.strip() else (0.6 if _NUMBER.search(fact.text) else 0.0),
            "recency": recency_part(entry),
            "priority": min(1.0, 0.6 * (1.0 if fact.high_priority else 0.0) + 0.4 * (entry.priority / 3.0)),
            "flagship": 1.0 if entry.flagship else 0.0 if entry.kind == "project" else None,
        }
        if job.tags:
            tags = fact_tags(fact)
            parts["family"] = min(1.0, sum(job.tags.get(t, 0.0) for t in tags) / max(1.0, sum(sorted(job.tags.values(), reverse=True)[:2])))
        used = {k: v for k, v in parts.items() if v is not None and k in weights}
        norm = sum(weights[k] for k in used)
        total = sum(weights[k] * v for k, v in used.items()) / norm if norm else 0.0
        scores[fact.id] = FactScore(fact.id, {k: float(v) for k, v in used.items()}, total, covered,
                                    tuple(k for k in PART_NAMES if k in weights and k not in used))
    return scores


def jaccard(a: str, b: str) -> float:
    left = set(re.findall(r"[a-z0-9+#.]{3,}", a.lower()))
    right = set(re.findall(r"[a-z0-9+#.]{3,}", b.lower()))
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


@dataclass
class CoverageState:
    """Diminishing returns: the first fact to cover a term earns full weight, the second a fraction, later ones little."""

    diminishing: tuple[float, float] = (1.0, 0.35)
    tail: float = 0.1
    counts: dict[str, int] = field(default_factory=dict)

    def factor(self, term: str) -> float:
        n = self.counts.get(term, 0)
        return self.diminishing[n] if n < len(self.diminishing) else self.tail

    def gain(self, terms: tuple[str, ...], weights: dict[str, float]) -> float:
        total = sum(weights.values())
        if not total:
            return 0.0
        return min(1.0, sum(weights[t] * self.factor(t) for t in terms if t in weights) / (total * TERM_SATURATION))

    def add(self, terms: tuple[str, ...]) -> None:
        for term in terms:
            self.counts[term] = self.counts.get(term, 0) + 1

    def remove(self, terms: tuple[str, ...]) -> None:
        for term in terms:
            if self.counts.get(term, 0) > 0:
                self.counts[term] -= 1

    def copy(self) -> "CoverageState":
        return CoverageState(self.diminishing, self.tail, dict(self.counts))


__all__ = ["CoverageState", "FactScore", "PART_NAMES", "SemanticScorer", "TERM_SATURATION", "covered_terms", "fact_tags",
           "jaccard", "recency_part", "score_facts"]
