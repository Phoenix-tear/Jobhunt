"""Facts review, editing and management API (Brief v12, extended in v17).

Two sources, merged in every answer:
* `base_tex`: facts parsed from your `.tex` resumes and stored in `data/profile/facts_tex.md` (the file stays the
  persistent format; ticking and in-place edits rewrite only that file, as before);
* `user_added`: facts you add in Settings, stored in `data/profile/facts_user.yaml` (see `profile/user_facts.py`).

Nothing is ever hard-deleted: "archive" hides a fact and unticks it, "restore" brings it back.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from jobhunt.api.database import ConfigDep
from jobhunt.profile import user_facts as uf
from jobhunt.tailoring.facts import fact_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/facts", tags=["facts"])

_FACT_LINE = re.compile(
    r"^- \[(?P<box>[ xX])\] \*\*(?P<id>T-[0-9a-f]{8})\*\* `(?P<kind>[^`]+)` (?P<text>.*?)"
    r"(?:  _\[(?P<sources>[^\]]*)\]_)?(?:\s*\((?P<edited>edited by you)\))?$"
)

KIND_TO_SECTION = {
    "experience": "experience", "experience_bullet": "experience", "project": "project", "project_bullet": "project",
    "education": "education", "skill": "skill", "skill_group": "skill", "achievement": "achievement",
    "certification": "certification",
}


class FactItem(BaseModel):
    id: str
    kind: str
    text: str
    sources: list[str]
    ticked: bool
    edited: bool = False


class TickRequest(BaseModel):
    fact_ids: list[str]
    ticked: bool


class EditFactRequest(BaseModel):
    fact_id: str
    text: str


class BulkTickRequest(BaseModel):
    ticked: bool
    kind: str | None = None


class NewEntry(BaseModel):
    name: str
    role: str = ""
    dates: str = ""
    links: list[str] = Field(default_factory=list)


class FactForm(BaseModel):
    text: str = ""
    section: str = ""
    entry_id: str | None = None
    new_entry: NewEntry | None = None
    keywords: list[str] = Field(default_factory=list)
    metric: str = ""
    tags: list[str] = Field(default_factory=list)
    priority: str = "normal"
    must_keep: bool = False
    variants: list[str] = Field(default_factory=list)
    confirm_duplicate: bool = False


class UpdateFactRequest(FactForm):
    fact_id: str


class ArchiveRequest(BaseModel):
    fact_id: str
    archived: bool = True


def get_facts_file(config: ConfigDep) -> Path:
    profile_dir = config.resolve_path(config.profiles.profile_dir)
    return profile_dir / "facts_tex.md"


def get_user_store_path(config: ConfigDep) -> Path:
    return uf.store_path(config.resolve_path(config.profiles.profile_dir))


def parse_facts_lines(content: str) -> list[dict[str, Any]]:
    facts = []
    for line in content.splitlines():
        m = _FACT_LINE.match(line.strip())
        if m:
            sources_str = m.group("sources") or ""
            sources = [s.strip() for s in sources_str.split(",") if s.strip()]
            facts.append({
                "id": m.group("id"),
                "kind": m.group("kind"),
                "text": m.group("text").strip(),
                "sources": sources,
                "ticked": m.group("box").lower() == "x",
                "edited": bool(m.group("edited")),
            })
    return facts


def compute_facts_hash(lines: list[str]) -> str:
    """Deterministic hash of facts and their tick statuses."""
    content = "\n".join(lines).strip()
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def combined_facts_hash(config: ConfigDep) -> str:
    """Hash of `facts_tex.md` and, when it exists, `facts_user.yaml`. Without user facts it equals the old hash."""
    facts_file = get_facts_file(config)
    lines = facts_file.read_text(encoding="utf-8").splitlines() if facts_file.is_file() else []
    user_path = get_user_store_path(config)
    store = uf.load_store(user_path)
    if store["facts"] or store["entries"]:
        lines = [*lines, "--user--", *user_path.read_text(encoding="utf-8").splitlines()]
    return compute_facts_hash(lines) if lines else "0000000000000000"


def sync_facts_json(config: ConfigDep, facts: list[dict[str, Any]]) -> None:
    profile_dir = config.resolve_path(config.profiles.profile_dir)
    json_path = profile_dir / "facts.json"
    try:
        json_path.write_text(json.dumps(facts, indent=2), encoding="utf-8")
    except Exception:
        pass


def _used_counts(config: ConfigDep, ids: list[str]) -> dict[str, int]:
    """How many tailored resumes mention each fact id in their stored plan (read-only; 0 when there is no database)."""
    counts = {fid: 0 for fid in ids}
    try:
        database = config.database_file
        if not database.is_file():
            return counts
        connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
        try:
            for (plan,) in connection.execute("SELECT plan_json FROM tailored_resumes WHERE plan_json IS NOT NULL"):
                for fid in set(re.findall(r"[TU]-[0-9a-f]{8}", plan or "")):
                    if fid in counts:
                        counts[fid] += 1
        finally:
            connection.close()
    except sqlite3.Error:
        pass
    return counts


def _base_facts(config: ConfigDep) -> list[dict[str, Any]]:
    facts_file = get_facts_file(config)
    return parse_facts_lines(facts_file.read_text(encoding="utf-8")) if facts_file.is_file() else []


def _describe(item: dict[str, Any], store: dict[str, Any], used: dict[str, int]) -> dict[str, Any]:
    """One fact in the shape the UI wants, for either source."""
    archived_base = store.get("archived_base") or {}
    if item.get("source") == uf.SOURCE_USER or str(item.get("source", "")).startswith("project:") or "section" in item:
        item_source = item.get("source") or uf.SOURCE_USER
        return {
            "id": item["id"], "kind": f"user_{item['section']}", "text": item["text"], "sources": [item_source],
            "ticked": bool(item.get("ticked", True)) and not item.get("archived"), "edited": bool(item.get("history")),
            "source": item_source, "section": item["section"], "entry_id": item.get("entry_id", ""),
            "entry_name": item.get("entry_name", ""), "keywords": item.get("keywords", []), "metric": item.get("metric", ""),
            "tags": item.get("tags", []), "priority": item.get("priority", "normal"), "must_keep": bool(item.get("must_keep")),
            "variants": item.get("variants", []), "history": item.get("history", []),
            "archived": bool(item.get("archived")), "created_at": item.get("created_at"), "used_in": used.get(item["id"], 0),
        }
    base_edits = store.get("base_edits") or []
    history = [{"at": e["at"], "text": e["old_text"]} for e in base_edits if e.get("new_id") == item["id"]]
    return {
        **item, "source": uf.SOURCE_BASE, "section": KIND_TO_SECTION.get(item["kind"], "other"), "entry_id": "",
        "entry_name": "", "keywords": [], "metric": "", "tags": [], "priority": "normal", "must_keep": False,
        "variants": [], "history": history, "archived": item["id"] in archived_base, "used_in": used.get(item["id"], 0),
    }


def _matches(fact: dict[str, Any], section: str, entry: str, tag: str, used: str, source: str, query: str,
             resume: str = "") -> bool:
    if resume and resume not in fact.get("sources", []):
        return False
    if section and fact["section"] != section:
        return False
    if entry and entry.lower() not in (fact["entry_name"] or "").lower() and entry != fact["entry_id"]:
        return False
    if tag and tag.lower() not in {t.lower() for t in [*fact["tags"], *fact["keywords"]]}:
        return False
    if used == "used" and not fact["used_in"]:
        return False
    if used == "unused" and fact["used_in"]:
        return False
    if source and fact["source"] != source:
        return False
    if query and query.lower() not in fact["text"].lower():
        return False
    return True


@router.get("")
def list_facts(config: ConfigDep, include_archived: bool = False, section: str = "", entry: str = "", tag: str = "",
               used: str = "", source: str = "", q: str = "", resume: str = "") -> dict[str, Any]:
    """Facts from both sources with usage counts, filters and the combined facts hash."""
    base = _base_facts(config)
    store = uf.load_store(get_user_store_path(config))
    ids = [f["id"] for f in base] + [f["id"] for f in store["facts"]]
    counts = _used_counts(config, ids)
    everything = [_describe(f, store, counts) for f in base] + [_describe(f, store, counts) for f in store["facts"]]
    facts = [f for f in everything if (include_archived or not f["archived"])
             and _matches(f, section, entry, tag, used, source, q, resume)]

    grouped: dict[str, list[dict[str, Any]]] = {}
    for f in facts:
        grouped.setdefault(f["kind"], []).append(f)
    active = [f for f in everything if not f["archived"]]
    ticked_count = sum(1 for f in active if f["ticked"])
    entries = [{"id": fid, "name": name} for fid, name in uf.existing_entry_names(base, store).items()]
    return {
        "facts": facts,
        "grouped": grouped,
        "total_count": len(active),
        "ticked_count": ticked_count,
        "unticked_count": len(active) - ticked_count,
        "used_count": ticked_count,
        "unused_count": len(active) - ticked_count,
        "archived_count": sum(1 for f in everything if f["archived"]),
        "user_added_count": sum(1 for f in everything if f["source"] == uf.SOURCE_USER and not f["archived"]),
        "facts_hash": combined_facts_hash(config),
        "entries": entries,
        "sections": list(uf.SECTIONS),
        "limits": {"max_text": uf.MAX_TEXT},
    }


def _rewrite_file_ticks(config: ConfigDep, target_ids: set[str] | None, kind: str | None, ticked: bool) -> int:
    """Set boxes in `facts_tex.md` for given ids (or every fact / every fact of a kind). Returns lines changed."""
    facts_file = get_facts_file(config)
    if not facts_file.is_file():
        return 0
    box = "x" if ticked else " "
    updated: list[str] = []
    affected = 0
    for line in facts_file.read_text(encoding="utf-8").splitlines():
        m = _FACT_LINE.match(line.strip())
        hit = bool(m) and ((target_ids is not None and m.group("id") in target_ids)
                           or (target_ids is None and (kind is None or m.group("kind") == kind)))
        if hit:
            updated.append(re.sub(r"^- \[[ xX]\]", f"- [{box}]", line))
            affected += 1
        else:
            updated.append(line)
    text_content = "\n".join(updated) + "\n"
    facts_file.write_text(text_content, encoding="utf-8")
    sync_facts_json(config, parse_facts_lines(text_content))
    return affected


def _counts_after(config: ConfigDep) -> dict[str, Any]:
    base = _base_facts(config)
    store = uf.load_store(get_user_store_path(config))
    archived = store.get("archived_base") or {}
    active = [f["ticked"] for f in base if f["id"] not in archived] + \
             [bool(f.get("ticked", True)) for f in store["facts"] if not f.get("archived")]
    return {"facts_hash": combined_facts_hash(config), "used_count": sum(active), "unused_count": len(active) - sum(active)}


@router.post("/tick")
def update_fact_ticks(body: TickRequest, config: ConfigDep) -> dict[str, Any]:
    """Tick or untick specific facts by ID (either source) and update the facts hash."""
    target_ids = set(body.fact_ids)
    user_path = get_user_store_path(config)
    store = uf.load_store(user_path)
    user_ids = {f["id"] for f in store["facts"]}
    changed_user = uf.set_ticked(store, target_ids & user_ids, body.ticked)
    if changed_user:
        uf.save_store(user_path, store)
    if not get_facts_file(config).is_file() and not changed_user:
        raise HTTPException(status_code=404, detail="facts_tex.md does not exist")
    _rewrite_file_ticks(config, target_ids - user_ids, None, body.ticked)
    return {"status": "ok", "updated_count": len(target_ids), **_counts_after(config)}


@router.post("/bulk-tick")
def bulk_tick_facts(body: BulkTickRequest, config: ConfigDep) -> dict[str, Any]:
    """Tick or untick all facts, or all facts of a specific kind."""
    if not get_facts_file(config).is_file():
        raise HTTPException(status_code=404, detail="facts_tex.md does not exist")
    affected = _rewrite_file_ticks(config, None, body.kind, body.ticked)
    user_path = get_user_store_path(config)
    store = uf.load_store(user_path)
    if store["facts"] and (body.kind is None or body.kind.startswith("user_")):
        for fact in store["facts"]:
            if body.kind is None or body.kind == f"user_{fact['section']}":
                fact["ticked"] = body.ticked
                affected += 1
        uf.save_store(user_path, store)
    return {"status": "ok", "affected_count": affected, **_counts_after(config)}


@router.post("/edit")
def edit_fact(body: EditFactRequest, config: ConfigDep) -> dict[str, Any]:
    """Edit a fact parsed from the .tex in place (new stable id, marked as edited); the old text is kept in the history."""
    facts_file = get_facts_file(config)
    if not facts_file.is_file():
        raise HTTPException(status_code=404, detail="facts_tex.md does not exist")

    lines = facts_file.read_text(encoding="utf-8").splitlines()
    new_text = body.text.strip()
    old_id = body.fact_id

    found = False
    new_id = ""
    old_text = ""
    updated_lines = []

    for line in lines:
        m = _FACT_LINE.match(line.strip())
        if m and m.group("id") == old_id:
            found = True
            kind = m.group("kind")
            old_text = m.group("text").strip()
            new_id = fact_id(kind, new_text)
            sources = m.group("sources") or ""
            sources_part = f"  _[{sources}]_" if sources else ""
            new_line = f"- [x] **{new_id}** `{kind}` {new_text}{sources_part} (edited by you)"
            updated_lines.append(new_line)
        else:
            updated_lines.append(line)

    if not found:
        raise HTTPException(status_code=404, detail=f"Fact with ID '{old_id}' not found")

    text_content = "\n".join(updated_lines) + "\n"
    facts_file.write_text(text_content, encoding="utf-8")
    sync_facts_json(config, parse_facts_lines(text_content))

    user_path = get_user_store_path(config)                 # edit history (additive)
    store = uf.load_store(user_path)
    store.setdefault("base_edits", []).append({"at": uf.now_iso(), "old_id": old_id, "new_id": new_id,
                                               "old_text": old_text, "new_text": new_text})
    uf.save_store(user_path, store)
    return {"status": "ok", "old_id": old_id, "new_id": new_id, "text": new_text, **_counts_after(config)}


# --- v17: add / update / archive / restore / live validation ------------------------------------------------------------


def _form_fields(body: FactForm) -> dict[str, Any]:
    return body.model_dump(exclude={"new_entry", "confirm_duplicate"})


def _entry_names(config: ConfigDep, store: dict[str, Any]) -> dict[str, str]:
    return uf.existing_entry_names(_base_facts(config), store)


def _validate(body: FactForm, config: ConfigDep, store: dict[str, Any], *, exclude_id: str = "") -> dict[str, Any]:
    """The checks shared by the live preview, add and update. Never writes."""
    text = uf.clean_text(body.text)
    problems = uf.check_text(text) if body.text.strip() else []
    base = _base_facts(config)
    pool = [{"id": f["id"], "text": f["text"]} for f in store["facts"] if not f.get("archived") and f["id"] != exclude_id]
    pool += [{"id": f["id"], "text": f["text"]} for f in base]
    return {
        "cleaned_text": text, "characters": len(text), "max": uf.MAX_TEXT, "line_hint": uf.line_hint(text) if text else 0,
        "problems": problems, "duplicate": uf.nearest_duplicate(text, pool) if text else None,
        "suggested_keywords": uf.suggest_keywords(text),
    }


@router.post("/validate")
def validate_fact(body: FactForm, config: ConfigDep) -> dict[str, Any]:
    """Live feedback while typing: cleaned text, counter, line hint, problems, nearest duplicate, keyword suggestions."""
    return _validate(body, config, uf.load_store(get_user_store_path(config)))


def _resolve_entry(body: FactForm, store: dict[str, Any]) -> dict[str, Any]:
    """Create the new parent entry when asked (it is saved with the fact) and return the form fields."""
    fields = _form_fields(body)
    if body.new_entry is not None:
        entry = uf.new_entry(body.new_entry.model_dump())
        if not any(e["id"] == entry["id"] for e in store["entries"]):
            store["entries"].append(entry)
        fields["entry_id"] = entry["id"]
    return fields


@router.post("/add")
def add_fact(body: FactForm, config: ConfigDep) -> dict[str, Any]:
    """Add a fact of your own. Text is cleaned of LaTeX; a near-duplicate needs `confirm_duplicate`."""
    user_path = get_user_store_path(config)
    store = uf.load_store(user_path)
    try:
        fields = _resolve_entry(body, store)
        record = uf.build_fact(fields, _entry_names(config, store))
        stored = uf.add_fact(store, record, base_facts=_base_facts(config), confirm_duplicate=body.confirm_duplicate)
    except uf.FactValidationError as error:
        raise HTTPException(status_code=422, detail={"problems": error.problems}) from error
    except uf.DuplicateFactError as error:
        raise HTTPException(status_code=409, detail={"duplicate": error.nearest,
                                                     "message": "A very similar fact already exists. Confirm to add it anyway."}) from error
    uf.save_store(user_path, store)
    counts = _used_counts(config, [stored["id"]])
    return {"status": "ok", "fact": _describe(stored, store, counts), **_counts_after(config)}


@router.post("/update")
def update_user_fact(body: UpdateFactRequest, config: ConfigDep) -> dict[str, Any]:
    """Edit a fact you added (history keeps the earlier wording with a timestamp)."""
    user_path = get_user_store_path(config)
    store = uf.load_store(user_path)
    if uf.find_fact(store, body.fact_id) is None:
        raise HTTPException(status_code=404, detail="That fact was not added by you (edit parsed facts with /edit).")
    try:
        fields = _resolve_entry(body, store)
        record = uf.build_fact(fields, _entry_names(config, store))
        pool = [{"id": f["id"], "text": f["text"]} for f in _base_facts(config)] + \
               [{"id": f["id"], "text": f["text"]} for f in store["facts"] if f["id"] != body.fact_id and not f.get("archived")]
        duplicate = uf.nearest_duplicate(record["text"], pool)
        if duplicate and not body.confirm_duplicate:
            raise uf.DuplicateFactError(duplicate)
        updated = uf.edit_fact(store, body.fact_id, record)
    except uf.FactValidationError as error:
        raise HTTPException(status_code=422, detail={"problems": error.problems}) from error
    except uf.DuplicateFactError as error:
        raise HTTPException(status_code=409, detail={"duplicate": error.nearest,
                                                     "message": "A very similar fact already exists. Confirm to save anyway."}) from error
    uf.save_store(user_path, store)
    return {"status": "ok", "fact": _describe(updated, store, _used_counts(config, [updated["id"]])), **_counts_after(config)}


@router.post("/archive")
def archive_fact(body: ArchiveRequest, config: ConfigDep) -> dict[str, Any]:
    """Archive (hide + untick) or restore a fact of either source. Nothing is deleted."""
    user_path = get_user_store_path(config)
    store = uf.load_store(user_path)
    if uf.find_fact(store, body.fact_id) is not None:
        uf.set_archived(store, body.fact_id, body.archived)
    else:
        base = {f["id"]: f for f in _base_facts(config)}
        if body.fact_id not in base:
            raise HTTPException(status_code=404, detail=f"Fact with ID '{body.fact_id}' not found")
        archived = store.setdefault("archived_base", {})
        if body.archived:
            archived[body.fact_id] = {"at": uf.now_iso(), "was_ticked": base[body.fact_id]["ticked"]}
            _rewrite_file_ticks(config, {body.fact_id}, None, False)
        else:
            previous = archived.pop(body.fact_id, {})
            if previous.get("was_ticked"):
                _rewrite_file_ticks(config, {body.fact_id}, None, True)
    uf.save_store(user_path, store)
    return {"status": "ok", "fact_id": body.fact_id, "archived": body.archived, **_counts_after(config)}
