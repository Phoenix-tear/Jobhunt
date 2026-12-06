"""One shared measuring stick for classic and dynamic output.

Each engine reports coverage against its own job weights, which makes the two numbers incomparable. The
yardstick scores *any* resume text with the same job weights, taken from the classic keyword extractor
(independent of the dynamic engine's term table, so it cannot favour dynamic by construction).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from jobhunt.tailoring.keywords import job_keyword_weights, weighted_coverage
from jobhunt.tailoring.texdoc import plain

_BODY = re.compile(r"\\begin\{document\}(.*)\\end\{document\}", re.DOTALL)

# Top concepts of the posting that count towards coverage (the classic engine uses the same limit).
YARDSTICK_TOP = 16


def document_text(tex: str) -> str:
    """Readable text of the part of the LaTeX source that is printed (preamble excluded)."""
    match = _BODY.search(tex)
    return plain(match.group(1) if match else tex)


@dataclass(frozen=True)
class Yardstick:
    """Job weights fixed once, so every resume of a job is measured the same way."""

    weights: dict[str, float]

    @classmethod
    def for_job(cls, title: str, description: str) -> "Yardstick":
        return cls(dict(list(job_keyword_weights(title, description).items())[:YARDSTICK_TOP]))

    def coverage(self, tex: str) -> float:
        """Weighted share (0..1) of the posting's top concepts that the printed resume mentions."""
        return weighted_coverage(document_text(tex), self.weights, top=YARDSTICK_TOP)


def shared_coverage(tex: str | None, title: str, description: str) -> float | None:
    """Coverage of `tex` against the posting, or None when there is no text to measure."""
    if not tex:
        return None
    return round(Yardstick.for_job(title, description).coverage(tex), 3)
