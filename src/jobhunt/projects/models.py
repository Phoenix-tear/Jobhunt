"""Data models for projects, write-ups, and candidate facts (Brief v18a)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Project:
    id: int
    profile_id: str
    slug: str
    title: str
    status: str
    role: str
    start: str
    end: str
    links: list[str]
    stack: list[str]
    one_liner: str
    detail_text: str
    priority: int
    flagship: bool
    created_at: str
    updated_at: str
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "profile_id": self.profile_id,
            "slug": self.slug,
            "title": self.title,
            "status": self.status,
            "role": self.role,
            "start": self.start,
            "end": self.end,
            "links": self.links,
            "stack": self.stack,
            "one_liner": self.one_liner,
            "detail_text": self.detail_text,
            "priority": self.priority,
            "flagship": self.flagship,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "content_hash": self.content_hash,
        }


@dataclass(frozen=True)
class ProjectFactLink:
    project_id: int
    fact_id: str
    source_quote: str
    stale: bool
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "fact_id": self.fact_id,
            "source_quote": self.source_quote,
            "stale": self.stale,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class CandidateFact:
    text: str
    skills: list[str] = field(default_factory=list)
    metric: str | None = None
    evidence_quote: str = ""
    style_tags: list[str] = field(default_factory=list)
    variants: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "skills": self.skills,
            "metric": self.metric,
            "evidence_quote": self.evidence_quote,
            "style_tags": self.style_tags,
            "variants": self.variants,
        }


@dataclass
class ValidatedCandidate:
    candidate: CandidateFact
    valid: bool
    problems: list[str] = field(default_factory=list)
    rule_broken: str | None = None
    is_duplicate: bool = False
    duplicate_fact_id: str | None = None
    duplicate_fact_text: str | None = None
    # Visible warnings that do NOT reject the candidate (v18b): "term not found in your write-up: X, check it".
    warnings: list[str] = field(default_factory=list)
    unrecognised_terms: list[str] = field(default_factory=list)
    # Variants dropped individually because they failed validation while the base fact passed (v24 Part C).
    dropped_variants: list[dict[str, Any]] = field(default_factory=list)

    @property
    def has_warnings(self) -> bool:
        return bool(self.warnings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": self.candidate.to_dict(),
            "valid": self.valid,
            "problems": self.problems,
            "warnings": self.warnings,
            "unrecognised_terms": self.unrecognised_terms,
            "dropped_variants": self.dropped_variants,
            "has_warnings": self.has_warnings,
            "rule_broken": self.rule_broken,
            "is_duplicate": self.is_duplicate,
            "duplicate_fact_id": self.duplicate_fact_id,
            "duplicate_fact_text": self.duplicate_fact_text,
        }

