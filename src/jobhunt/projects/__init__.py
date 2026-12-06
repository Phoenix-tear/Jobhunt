"""Projects section: turns detailed project write-ups into approved facts (Brief v18a)."""

from __future__ import annotations

from jobhunt.projects.models import (
    CandidateFact,
    Project,
    ProjectFactLink,
    ValidatedCandidate,
)
from jobhunt.projects.validator import (
    ProjectFactValidator,
    validate_candidate_fact,
)

__all__ = [
    "CandidateFact",
    "Project",
    "ProjectFactLink",
    "ProjectFactValidator",
    "ValidatedCandidate",
    "validate_candidate_fact",
]

