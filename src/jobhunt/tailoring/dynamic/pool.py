"""The approved candidate pool of dynamic tailoring (Brief v18b, phase 2).

Everything in the pool is text you already own: bullets of the real blocks in your base `.tex`, and the approved facts
(with their approved short variants) stored in `facts_user.yaml`. Nothing is generated. Facts the v18a staleness check
flagged (the write-up changed and the quote is gone) are held out and reported, never silently used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from jobhunt.tailoring.blocks import BlockValues, Layout, RawEntry, escape_text, values_from_entry
from jobhunt.tailoring.facts import entry_slug, fact_id, normalize
from jobhunt.tailoring.texdoc import plain

PRESENT_WORDS = ("present", "current", "now", "ongoing")


@dataclass(frozen=True)
class FactVariant:
    label: str          # full | short1 | short2 | short3
    plain: str          # the text as a person reads it
    raw: str            # the LaTeX that goes on the page


@dataclass(frozen=True)
class PoolFact:
    id: str
    entry_id: str
    variants: tuple[FactVariant, ...]          # variants[0] is the full text
    tags: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    metric: str = ""
    high_priority: bool = False
    must_keep: bool = False
    source: str = "base_tex"                   # base_tex | user_added | project:<id>
    from_base: bool = False

    @property
    def text(self) -> str:
        return self.variants[0].plain

    @property
    def raw(self) -> str:
        return self.variants[0].raw

    @property
    def search_text(self) -> str:
        return " ".join([self.text, *self.keywords, self.metric])


@dataclass
class PoolEntry:
    id: str
    kind: str                                   # project | experience
    title: str
    facts: list[PoolFact] = field(default_factory=list)
    stack: tuple[str, ...] = ()
    start: str = ""
    end: str = ""
    dates_text: str = ""
    role: str = ""
    org: str = ""
    location: str = ""
    link: str = ""
    flagship: bool = False
    priority: int = 0                           # 0..3 (project priority)
    must_keep: bool = False                     # experience entries stay on the page
    raw_entry: RawEntry | None = None           # a real block of the base .tex (its header is reused verbatim)
    source: str = "base_tex"
    order: int = 0                              # position in the base document / pool

    @property
    def recency_year(self) -> int | None:
        text = f"{self.end} {self.dates_text}".lower()
        if any(word in text for word in PRESENT_WORDS):
            return date.today().year
        years = [int(y) for y in re.findall(r"(?<!\d)(19\d\d|20\d\d)(?!\d)", f"{self.end} {self.dates_text} {self.start}")]
        return max(years) if years else None

    @property
    def sort_key_date(self) -> tuple[int, int]:
        """(year, month) of the end, 'present' = now; used by reverse-chronological ordering."""
        text = f"{self.end} {self.dates_text}".lower()
        if any(word in text for word in PRESENT_WORDS):
            return (date.today().year + 1, 12)
        found = re.findall(r"(20\d\d|19\d\d)(?:[-/](\d{1,2}))?", f"{self.end} {self.dates_text}")
        if found:
            year, month = found[-1]
            return (int(year), int(month) if month else 6)
        return (0, 0)

    def values(self, bullets: list[str]) -> BlockValues:
        if self.raw_entry is not None:
            values = values_from_entry(self.raw_entry, passthrough=True)
            values.bullets = list(bullets)
            return values
        return BlockValues(title=self.title, stack=list(self.stack), start=self.start, end=self.end,
                           dates_text=self.dates_text, org=self.org, location=self.location, role=self.role,
                           link=self.link, bullets=list(bullets))


@dataclass
class Pool:
    projects: list[PoolEntry] = field(default_factory=list)
    experience: list[PoolEntry] = field(default_factory=list)
    skill_items: dict[str, list[str]] = field(default_factory=dict)       # group -> approved items in base order
    extra_skill_items: dict[str, list[str]] = field(default_factory=dict)  # group -> items only your OTHER resumes list there
    held_back: list[str] = field(default_factory=list)                   # facts kept out of the pool, with the reason

    def entries(self) -> list[PoolEntry]:
        return [*self.experience, *self.projects]

    def all_facts(self) -> list[PoolFact]:
        return [fact for entry in self.entries() for fact in entry.facts]

    def fact(self, fact_id_value: str) -> PoolFact | None:
        return next((f for f in self.all_facts() if f.id == fact_id_value), None)

    def entry_of(self, fact_id_value: str) -> PoolEntry | None:
        return next((e for e in self.entries() if any(f.id == fact_id_value for f in e.facts)), None)

    def allowed_bullets(self) -> set[str]:
        return {_squash(v.raw) for f in self.all_facts() for v in f.variants}


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("~", " ")).strip()


def _variants(text: str, shorter: list[str]) -> tuple[FactVariant, ...]:
    out = [FactVariant("full", text, escape_text(text))]
    for index, variant in enumerate(shorter, start=1):
        if variant and variant != text and all(variant != v.plain for v in out):
            out.append(FactVariant(f"short{index}", variant, escape_text(variant)))
    return tuple(out)


def _entry_title_keys(kind: str, title: str) -> set[str]:
    slug = entry_slug(title)
    return {fact_id(kind, slug), fact_id(kind, title), "P-" + slug, "E-" + slug}


def _base_entry(kind: str, raw: RawEntry, order: int, raw_to_id: dict[str, str]) -> PoolEntry:
    values = values_from_entry(raw, passthrough=False)
    entry_id = fact_id(kind, entry_slug(values.title))
    entry = PoolEntry(
        id=entry_id, kind=kind, title=values.title, stack=tuple(values.stack), dates_text=values.dates_text,
        role=values.role, org=values.org, location=values.location, link=values.link, raw_entry=raw,
        must_keep=(kind == "experience"), order=order)
    for index, bullet in enumerate(raw.bullets):
        text = plain(bullet)
        bullet_id = raw_to_id.get(bullet) or fact_id(f"{kind}_bullet", text)
        entry.facts.append(PoolFact(bullet_id, entry_id, (FactVariant("full", text, bullet),), from_base=True,
                                    must_keep=False, source="base_tex"))
    return entry


def _add_other_base_entries(pool: Pool, other_layouts: dict[str, Layout], raw_to_id: dict[str, str], ticks: dict[str, bool],
                            template_id: str) -> None:
    """The same "master pool" classic tailoring uses: projects and bullets that only exist in your OTHER base resumes.

    A project that is missing from the chosen base is added with its own header (copied verbatim). A bullet that is missing
    from a block of the same title is added to that block. Experience headers are never taken from another resume, and a
    base written in a different template is skipped (its blocks would not render in this style)."""
    known: dict[str, PoolEntry] = {}
    for entry in pool.entries():
        known.setdefault(f"{entry.kind}:{normalize(entry.title)}", entry)
    next_order = len(pool.projects)
    for name, other in other_layouts.items():
        if other.template_id != template_id or other.problems:
            pool.held_back.append(f"base '{name}': written in another template, so its projects are not used here")
            continue
        for kind in ("project", "experience"):
            shape = other.shapes.get(kind)
            for raw in (shape.entries if shape else []):
                candidate = _base_entry(kind, raw, next_order, raw_to_id)
                key = f"{kind}:{normalize(candidate.title)}"
                existing = known.get(key)
                if existing is None:
                    if kind != "project":
                        continue
                    candidate.source = f"base_tex:{name}"
                    candidate.facts = [f for f in candidate.facts if ticks.get(f.id, True)]
                    if not candidate.facts:
                        continue
                    pool.projects.append(candidate)
                    known[key] = candidate
                    next_order += 1
                    continue
                have = {normalize(f.text) for f in existing.facts}
                for fact in candidate.facts:
                    if normalize(fact.text) in have or not ticks.get(fact.id, True):
                        continue
                    existing.facts.append(PoolFact(fact.id, existing.id, fact.variants, from_base=True, source=f"base_tex:{name}"))
                    have.add(normalize(fact.text))


def build_pool(layout: Layout, store: dict[str, Any], *, raw_to_id: dict[str, str] | None = None,
               ticks: dict[str, bool] | None = None, projects: dict[str, dict[str, Any]] | None = None,
               stale_fact_ids: set[str] | None = None, skill_items: dict[str, list[str]] | None = None,
               other_layouts: dict[str, Layout] | None = None) -> Pool:
    """Pool of the base blocks plus stored facts.

    `projects` maps a project slug to its DB row (`status`, `stack`, `start`, `end`, `priority`, `flagship`, `links`).
    `stale_fact_ids` are facts whose source quote vanished from the write-up.
    `other_layouts` are your other base resumes (name -> layout): their projects and bullets join the pool."""
    raw_to_id = raw_to_id or {}
    ticks = ticks or {}
    projects = projects or {}
    stale = stale_fact_ids or set()
    pool = Pool(skill_items=dict(skill_items or {}))
    for kind in ("experience", "project"):
        shape = layout.shapes.get(kind)
        for index, raw in enumerate(shape.entries if shape else []):
            entry = _base_entry(kind, raw, index, raw_to_id)
            (pool.experience if kind == "experience" else pool.projects).append(entry)
    if other_layouts:
        _add_other_base_entries(pool, other_layouts, raw_to_id, ticks, layout.template_id)
    by_key: dict[str, PoolEntry] = {}
    for entry in pool.entries():
        for key in _entry_title_keys(entry.kind, entry.title):
            by_key.setdefault(key, entry)
        by_key.setdefault("title:" + normalize(entry.title), entry)
    entry_rows = {str(e.get("id")): e for e in store.get("entries", []) if isinstance(e, dict)}
    next_order = len(pool.projects)
    for item in store.get("facts", []):
        if not isinstance(item, dict) or item.get("archived") or item.get("section") not in {"project", "experience"}:
            continue
        fid = str(item.get("id"))
        if not ticks.get(fid, bool(item.get("ticked", True))):
            continue
        if fid in stale:
            pool.held_back.append(f"{fid}: held back, its source quote is no longer in the project write-up (stale)")
            continue
        eid = str(item.get("entry_id") or "")
        entry_row = entry_rows.get(eid, {})
        name = str(item.get("entry_name") or entry_row.get("name") or "")
        target = by_key.get(eid) or by_key.get("title:" + normalize(name))
        slug = eid[2:] if eid.startswith("P-") else ""
        meta = projects.get(slug, {})
        if target is None:
            if item.get("section") != "project" or not eid:
                continue                                    # facts for letters/answers, or an unknown parent
            if meta and meta.get("status") == "archived":
                pool.held_back.append(f"{fid}: project '{name}' is archived")
                continue
            links = meta.get("links") or entry_row.get("links") or []
            target = PoolEntry(
                id=eid, kind="project", title=name or meta.get("title", "") or eid, stack=tuple(meta.get("stack") or ()),
                start=str(meta.get("start") or ""), end=str(meta.get("end") or ""),
                dates_text="" if meta.get("start") else str(entry_row.get("dates") or ""), role=str(meta.get("role") or entry_row.get("role") or ""),
                link=str(links[0]) if links else "", flagship=bool(meta.get("flagship")),
                priority=int(meta.get("priority") or 0), source=f"project:{slug}" if slug else "user_added",
                order=next_order)
            next_order += 1
            pool.projects.append(target)
            by_key[eid] = target
            by_key["title:" + normalize(target.title)] = target
        elif meta:
            target.flagship = target.flagship or bool(meta.get("flagship"))
            target.priority = max(target.priority, int(meta.get("priority") or 0))
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        target.facts.append(PoolFact(
            fid, target.id, _variants(text, [str(v).strip() for v in item.get("variants") or []]),
            tags=tuple(str(t) for t in item.get("tags") or []), keywords=tuple(str(k) for k in item.get("keywords") or []),
            metric=str(item.get("metric") or ""), high_priority=(item.get("priority") == "high"),
            must_keep=bool(item.get("must_keep")), source=str(item.get("source") or "user_added")))
    pool.projects = [p for p in pool.projects if p.facts]
    return pool


__all__ = ["FactVariant", "Pool", "PoolEntry", "PoolFact", "build_pool"]
