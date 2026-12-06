"""Which approved facts go on the page (Brief v18b, phase 2): deterministic greedy selection with diminishing returns.

Marginal value of adding a fact F to the set S:
    ( sum of the non-term score parts * their weights  +  w_terms * coverage_gain(F | S) ) / sum of weights
    + bounded plan boost  -  mmr_lambda * (word overlap of F with its most similar fact already in S)
`coverage_gain` is submodular: a requirement term earns full weight the first time it is covered, 0.35 the second time,
0.1 afterwards. Ties are broken by fact id, so the same input always gives the same page.
Hard rules: pinned facts always in, excluded never; experience entries stay (at least one bullet); 1..max bullets per
entry; min..max projects. The engine adds or drops items one at a time (`add_next`, `drop_lowest`) to fit the page.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from jobhunt.config import DynamicTailoringSettings
from jobhunt.tailoring.dynamic.pool import Pool, PoolEntry, PoolFact
from jobhunt.tailoring.dynamic.scoring import CoverageState, FactScore, jaccard
from jobhunt.tailoring.dynamic.terms import JobTerms

HEADER_LINES = 2           # an entry's heading takes about two lines (title + stack, or role + dates)
SECTION_LINES = 2


@dataclass
class Pick:
    fact_id: str
    entry_id: str
    variant: int = 0                    # index into PoolFact.variants (0 = full text)
    pinned: bool = False
    why: str = ""                       # the displayed reason
    gain: float = 0.0                   # marginal value when it was added


@dataclass
class Selection:
    picks: list[Pick] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def ids(self) -> list[str]:
        return [p.fact_id for p in self.picks]

    def has(self, fact_id: str) -> bool:
        return any(p.fact_id == fact_id for p in self.picks)

    def per_entry(self) -> dict[str, list[Pick]]:
        out: dict[str, list[Pick]] = {}
        for pick in self.picks:
            out.setdefault(pick.entry_id, []).append(pick)
        return out


@dataclass
class Selector:
    pool: Pool
    job: JobTerms
    scores: dict[str, FactScore]
    settings: DynamicTailoringSettings
    pins: frozenset[str] = frozenset()
    excludes: frozenset[str] = frozenset()
    boosts: dict[str, float] = field(default_factory=dict)        # fact id -> boost in -1..1 (already validated)
    pinned_entries: frozenset[str] = frozenset()                  # entry ids whose facts were pinned (entry stays)
    blocked: set[str] = field(default_factory=set)                # facts the page could not take (tried, did not fit)

    def __post_init__(self) -> None:
        self._facts: dict[str, tuple[PoolEntry, PoolFact]] = {
            fact.id: (entry, fact) for entry in self.pool.entries() for fact in entry.facts}
        self._weights = {k: float(v) for k, v in self.settings.weights.items() if float(v) > 0}
        self._top = self.job.top
        self._order = {fid: i for i, fid in enumerate(self._facts)}

    # -- values -------------------------------------------------------------------------------------

    def entry_of(self, fact_id: str) -> PoolEntry:
        return self._facts[fact_id][0]

    def fact(self, fact_id: str) -> PoolFact:
        return self._facts[fact_id][1]

    def lines_of(self, fact: PoolFact, variant: int = 0) -> int:
        text = fact.variants[min(variant, len(fact.variants) - 1)].plain
        return max(1, math.ceil(len(text) / max(20, self.settings.chars_per_line)))

    def estimate_lines(self, selection: Selection) -> int:
        per_entry = selection.per_entry()
        total = 0
        for entry_id, picks in per_entry.items():
            total += HEADER_LINES + sum(self.lines_of(self.fact(p.fact_id), p.variant) for p in picks)
        if any(self.entry_of(p.fact_id).kind == "project" for p in selection.picks):
            total += SECTION_LINES
        return total

    def _state(self, selection: Selection, skip: str | None = None) -> CoverageState:
        state = CoverageState(tuple(self.settings.diminishing))
        for pick in selection.picks:
            if pick.fact_id != skip:
                state.add(self.scores[pick.fact_id].covered)
        return state

    def marginal(self, fact_id: str, selection: Selection, *, skip: str | None = None) -> float:
        score = self.scores[fact_id]
        state = self._state(selection, skip)
        used = {k for k in score.parts if k in self._weights}
        norm = sum(self._weights[k] for k in used)
        if not norm:
            return 0.0
        terms_gain = state.gain(score.covered, self._top) if "terms" in used else 0.0
        value = sum(self._weights[k] * (terms_gain if k == "terms" else score.parts[k]) for k in used) / norm
        value += min(max(self.boosts.get(fact_id, 0.0), -1.0), 1.0) * self.settings.plan_boost
        text = self.fact(fact_id).text
        overlap = max((jaccard(text, self.fact(p.fact_id).text) for p in selection.picks
                       if p.fact_id != fact_id and p.fact_id != skip), default=0.0)
        return value - self.settings.mmr_lambda * overlap

    # -- rules --------------------------------------------------------------------------------------

    def _projects_in(self, selection: Selection) -> set[str]:
        return {p.entry_id for p in selection.picks if self.entry_of(p.fact_id).kind == "project"}

    def can_add(self, fact_id: str, selection: Selection) -> bool:
        if fact_id in self.excludes or fact_id in self.blocked or selection.has(fact_id):
            return False
        entry = self.entry_of(fact_id)
        in_entry = sum(1 for p in selection.picks if p.entry_id == entry.id)
        if in_entry >= self.settings.max_bullets_per_entry:
            return False
        if entry.kind == "project" and in_entry == 0 and len(self._projects_in(selection)) >= self.settings.max_projects:
            return False
        return True

    def candidates(self, selection: Selection) -> list[str]:
        return [fid for fid in self._facts if self.can_add(fid, selection)]

    def best(self, selection: Selection, candidates: list[str] | None = None, *, room: int | None = None) -> tuple[str, float] | None:
        used = self.estimate_lines(selection)
        best: tuple[float, str] | None = None
        for fid in (candidates if candidates is not None else self.candidates(selection)):
            if room is not None:
                entry = self.entry_of(fid)
                extra = self.lines_of(self.fact(fid)) + (HEADER_LINES if not any(p.entry_id == entry.id for p in selection.picks) else 0)
                extra += SECTION_LINES if entry.kind == "project" and not self._projects_in(selection) else 0
                if used + extra > room:
                    continue
            value = self.marginal(fid, selection)
            key = (-value, fid)
            if best is None or key < (-best[0], best[1]):
                best = (value, fid)
        return (best[1], best[0]) if best else None

    # -- building -----------------------------------------------------------------------------------

    def describe(self, fact_id: str) -> str:
        score = self.scores[fact_id]
        entry = self.entry_of(fact_id)
        bits = []
        if score.covered:
            bits.append("covers " + ", ".join(score.covered[:4]))
        if score.parts.get("impact", 0) >= 1.0:
            bits.append("has a metric")
        if score.parts.get("recency", 0) >= 0.8:
            bits.append("recent")
        if entry.flagship:
            bits.append("flagship project")
        if self.fact(fact_id).high_priority:
            bits.append("marked high priority")
        if score.parts.get("family", 0) >= 0.5:
            bits.append("fits the role family")
        if self.boosts.get(fact_id, 0) > 0:
            bits.append("suggested by the plan")
        return "; ".join(bits) or "best remaining by score"

    def _push(self, selection: Selection, fact_id: str, *, pinned: bool = False, why: str = "") -> None:
        gain = self.marginal(fact_id, selection)
        selection.picks.append(Pick(fact_id, self.entry_of(fact_id).id, 0, pinned, why or self.describe(fact_id), round(gain, 4)))

    def build(self, budget_lines: int) -> Selection:
        selection = Selection()
        for fid in sorted(self.pins):
            if fid in self._facts and fid not in self.excludes and self.can_add(fid, selection):
                self._push(selection, fid, pinned=True, why="locked by you")
            elif fid in self.excludes:
                selection.notes.append(f"{fid} is both locked and excluded: excluded wins")
        for entry in self.pool.experience:                          # experience stays: at least its best bullet
            if entry.must_keep and not any(p.entry_id == entry.id for p in selection.picks):
                found = self.best(selection, [f.id for f in entry.facts if self.can_add(f.id, selection)])
                if found:
                    self._push(selection, found[0], why="experience entry kept; " + self.describe(found[0]))
        while len(self._projects_in(selection)) < min(self.settings.min_projects, len(self.pool.projects)):
            pending = [f.id for e in self.pool.projects if e.id not in self._projects_in(selection)
                       for f in e.facts if self.can_add(f.id, selection)]
            found = self.best(selection, pending)
            if not found:
                break
            self._push(selection, found[0], why="project minimum; " + self.describe(found[0]))
        while True:
            found = self.best(selection, room=budget_lines)
            if not found or found[1] <= 0.0:
                break
            self._push(selection, found[0])
        return selection

    def add_next(self, selection: Selection, room: int | None = None) -> bool:
        found = self.best(selection, room=room)
        if not found:
            return False
        self._push(selection, found[0])
        return True

    def droppable(self, selection: Selection) -> list[Pick]:
        per_entry = selection.per_entry()
        projects = self._projects_in(selection)
        out = []
        for pick in selection.picks:
            if pick.pinned:
                continue
            entry = self.entry_of(pick.fact_id)
            remaining = len(per_entry[entry.id])
            if remaining == 1:
                if entry.kind == "experience" and entry.must_keep:
                    continue
                if entry.kind == "project" and len(projects) <= min(self.settings.min_projects, len(self.pool.projects)) \
                        and entry.id not in self.pinned_entries:
                    continue
            out.append(pick)
        return out

    def drop_lowest(self, selection: Selection) -> Pick | None:
        """Remove the pick with the lowest marginal value given all the others (ties: highest id first)."""
        options = self.droppable(selection)
        if not options:
            return None
        scored = sorted(options, key=lambda p: (round(self.marginal(p.fact_id, selection, skip=p.fact_id), 6), p.fact_id),
                        reverse=False)
        victim = scored[0]
        selection.picks.remove(victim)
        return victim

    def shorten(self, selection: Selection) -> Pick | None:
        """Swap the longest full-text pick for a shorter approved variant (still exactly an approved variant)."""
        best: tuple[int, str, Pick] | None = None
        for pick in selection.picks:
            fact = self.fact(pick.fact_id)
            if pick.variant + 1 < len(fact.variants):
                saved = self.lines_of(fact, pick.variant) - self.lines_of(fact, pick.variant + 1)
                if saved > 0 and (best is None or (saved, pick.fact_id) > (best[0], best[1])):
                    best = (saved, pick.fact_id, pick)
        if best is None:
            return None
        best[2].variant += 1
        return best[2]

    # -- ordering and explanation ---------------------------------------------------------------

    def ordered_entries(self, selection: Selection) -> tuple[list[PoolEntry], list[PoolEntry]]:
        per_entry = selection.per_entry()
        experience = [e for e in self.pool.experience if e.id in per_entry]
        projects = [e for e in self.pool.projects if e.id in per_entry]
        if self.settings.ordering == "reverse_chronological":
            projects.sort(key=lambda e: (tuple(-x for x in e.sort_key_date), e.id))
        else:
            projects.sort(key=lambda e: (-sum(self.scores[p.fact_id].total for p in per_entry[e.id]) / len(per_entry[e.id]),
                                         -len(per_entry[e.id]), e.id))
        return experience, projects

    def order_picks(self, selection: Selection, entry_id: str) -> list[Pick]:
        picks = [p for p in selection.picks if p.entry_id == entry_id]
        return sorted(picks, key=lambda p: (-self.scores[p.fact_id].total, self._order[p.fact_id], p.fact_id))

    def alternatives(self, selection: Selection, limit: int = 6) -> list[dict[str, Any]]:
        """Near misses: the best facts left out, with the reason each was not used."""
        used = self.estimate_lines(selection)
        out: list[tuple[float, str, str]] = []
        for fid in self._facts:
            if selection.has(fid):
                continue
            entry = self.entry_of(fid)
            if fid in self.excludes:
                reason = "excluded by you"
            elif sum(1 for p in selection.picks if p.entry_id == entry.id) >= self.settings.max_bullets_per_entry:
                reason = f"{entry.title} already has {self.settings.max_bullets_per_entry} bullets (the maximum)"
            elif entry.kind == "project" and entry.id not in self._projects_in(selection) \
                    and len(self._projects_in(selection)) >= self.settings.max_projects:
                reason = f"the project limit ({self.settings.max_projects}) is reached"
            else:
                reason = "it did not fit the page" if used + self.lines_of(self.fact(fid)) > self.settings.page_lines \
                    else "lower value than what was chosen"
            out.append((self.marginal(fid, selection), fid, reason))
        out.sort(key=lambda item: (-item[0], item[1]))
        return [{"fact_id": fid, "entry": self.entry_of(fid).title, "text": self.fact(fid).text,
                 "value": round(value, 3), "covered": list(self.scores[fid].covered[:5]), "reason": reason}
                for value, fid, reason in out[:limit]]


def evidence_gaps(pool: Pool, job: JobTerms, selection: Selection, selector: Selector, limit: int = 8) -> list[dict[str, Any]]:
    """Requirement terms the page does not show. `supported` terms have approved evidence that was not selected;
    the others have none (the resume will not claim them until a fact exists)."""
    shown = job.matcher.covered(" ".join(selector.fact(p.fact_id).search_text for p in selection.picks))
    pool_text = job.matcher.covered(" ".join(f.search_text for f in pool.all_facts()))
    base_text = job.matcher.covered(" ".join(" ".join(items) for items in pool.skill_items.values()))
    gaps = []
    for term, weight in job.top.items():
        if term in shown:
            continue
        gaps.append({"term": term, "weight": round(weight, 2), "in_title": term in job.title_terms,
                     "evidence_in_pool": term in pool_text, "listed_in_skills": term in base_text})
    gaps.sort(key=lambda g: (g["evidence_in_pool"], g["listed_in_skills"], -g["weight"], g["term"]))
    return gaps[:limit]


__all__ = ["HEADER_LINES", "Pick", "SECTION_LINES", "Selection", "Selector", "evidence_gaps"]
