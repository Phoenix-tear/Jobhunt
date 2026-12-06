"""Facts you add yourself (Settings > Facts > Add), stored beside, never inside, the facts parsed from your `.tex`.

`data/profile/facts_tex.md` stays the source for facts parsed from the resume files and is never touched here.
User-added facts live in `data/profile/facts_user.yaml` (git-ignored under `data/`), a small additive store:

    version: 1
    entries:  [{id, name, role, dates, links}]          # parent entries that are not in any template
    facts:    [{id, text, section, entry_id, entry_name, keywords, metric, tags, priority, must_keep, variants,
                ticked, archived, source: user_added, created_at, history: [{at, text}]}]

The loader (`tailoring.engine.load_bases`) merges both; because the merged ids and ticks feed `ticks_hash`, adding,
editing or archiving a user fact changes the facts content hash. Without the file nothing changes at all.

What a user-added fact can do today (see docs/OPERATIONS.md):
* cover letters, answers and summaries: it is an approved source (it is in the catalog like any ticked fact);
* resume bullets: only when it hangs under a parent entry that already exists in the template
  (`section` experience / project with an existing `entry_id`); entries that exist only here need the v18 block renderer.
"""

from __future__ import annotations

import difflib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from jobhunt.tailoring.facts import TexFact, fact_id, normalize
from jobhunt.tailoring.texdoc import escape_latex

STORE_VERSION = 1
SECTIONS = ("experience", "project", "education", "skill", "achievement", "certification", "other")
PRIORITIES = ("normal", "high")
MAX_TEXT = 220
DUPLICATE_RATIO = 0.82
SOURCE_BASE = "base_tex"
SOURCE_USER = "user_added"
USER_ID_PREFIX = "U-"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|org|net|io|dev|app|ai|in|co)(?:/\S*)?\b", re.I)
_LATEX_COMMAND = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{([^{}]*)\})?")
_MARKUP = re.compile(r"[{}\\$<>]|\*\*|`|\[[^\]]*\]\([^)]*\)")


class FactValidationError(ValueError):
    """The fact text or fields cannot be saved; `problems` lists plain-language reasons."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def store_path(profile_dir: Path) -> Path:
    return profile_dir / "facts_user.yaml"


def empty_store() -> dict[str, Any]:
    return {"version": STORE_VERSION, "entries": [], "facts": []}


def load_store(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return empty_store()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return empty_store()
    if not isinstance(data, dict):
        return empty_store()
    data.setdefault("version", STORE_VERSION)
    data["entries"] = [e for e in data.get("entries") or [] if isinstance(e, dict)]
    data["facts"] = [f for f in data.get("facts") or [] if isinstance(f, dict)]
    return data


def save_store(path: Path, store: dict[str, Any]) -> None:
    """Atomic write: temporary file in the same folder, then replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".yaml.tmp")
    temporary.write_text(yaml.safe_dump(store, sort_keys=False, allow_unicode=True), encoding="utf-8")
    temporary.replace(path)


def clean_text(text: str) -> str:
    """Plain text: LaTeX commands unwrapped (`\\textbf{x}` -> `x`), `\\%` -> `%`, whitespace collapsed."""
    value = text.replace("\\%", "%").replace("\\&", "&").replace("\\_", "_").replace("\\#", "#").replace("\\$", "$")
    previous = None
    while previous != value:
        previous = value
        value = _LATEX_COMMAND.sub(lambda m: m.group(1) or "", value)
    value = value.replace("~", " ").replace("**", "")
    return re.sub(r"\s+", " ", value).strip()


def check_text(text: str) -> list[str]:
    """Problems with an already-cleaned fact text (empty list = fine)."""
    problems: list[str] = []
    if not text:
        return ["The fact is empty."]
    if len(text) > MAX_TEXT:
        problems.append(f"Too long: {len(text)} characters (the limit is {MAX_TEXT}).")
    if _EMAIL.search(text):
        problems.append("Remove the e-mail address; contact details do not belong in a fact.")
    if _URL.search(text):
        problems.append("Remove the link; put URLs in the entry's links instead.")
    if _PHONE.search(text):
        problems.append("Remove the phone number; contact details do not belong in a fact.")
    if _MARKUP.search(text):
        problems.append("Remove the leftover markup characters ({ } \\ $ < > ** `).")
    return problems


def line_hint(text: str, line_width: int = 95) -> int:
    """About how many resume lines the text takes (one resume bullet line is roughly `line_width` characters)."""
    return max(1, -(-len(text) // line_width))


def nearest_duplicate(text: str, existing: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The most similar existing fact when it is close enough to be a duplicate, else None."""
    target = normalize(text)
    best: tuple[float, dict[str, Any]] | None = None
    for item in existing:
        other = normalize(str(item.get("text", "")))
        if not other:
            continue
        ratio = 1.0 if other == target else difflib.SequenceMatcher(None, target, other).ratio()
        if ratio >= DUPLICATE_RATIO and (best is None or ratio > best[0]):
            best = (ratio, item)
    if best is None:
        return None
    return {"id": best[1].get("id"), "text": best[1].get("text"), "ratio": round(best[0], 2)}


def suggest_keywords(text: str, limit: int = 8) -> list[str]:
    from jobhunt.tailoring.keywords import concepts

    seen: list[str] = []
    for concept in concepts(text):
        if concept not in seen:
            seen.append(concept)
    return seen[:limit]


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:48]


def user_fact_id(section: str, text: str) -> str:
    return USER_ID_PREFIX + fact_id("user|" + section, text)[2:]


def _clean_list(values: Any, limit: int = 20, width: int = 40) -> list[str]:
    out: list[str] = []
    for value in values or []:
        item = re.sub(r"\s+", " ", str(value)).strip()[:width]
        if item and item.lower() not in {o.lower() for o in out}:
            out.append(item)
    return out[:limit]


def build_fact(fields: dict[str, Any], existing_entries: dict[str, str]) -> dict[str, Any]:
    """Validate the form fields and return the stored record (without id / timestamps). Raises FactValidationError."""
    problems: list[str] = []
    text = clean_text(str(fields.get("text", "")))
    problems += check_text(text)
    section = str(fields.get("section", "")).strip().lower()
    if section not in SECTIONS:
        problems.append(f"Pick a section: {', '.join(SECTIONS)}.")
    priority = str(fields.get("priority", "normal")).strip().lower() or "normal"
    if priority not in PRIORITIES:
        problems.append("Priority must be normal or high.")
    entry_id = str(fields.get("entry_id") or "").strip()
    entry_name = ""
    if entry_id:
        if entry_id not in existing_entries:
            problems.append("The parent entry does not exist.")
        else:
            entry_name = existing_entries[entry_id]
    metric = re.sub(r"\s+", " ", str(fields.get("metric") or "")).strip()[:60]
    if metric and (_URL.search(metric) or _EMAIL.search(metric)):
        problems.append("The metric must not contain links or e-mail addresses.")
    variants = [clean_text(str(v)) for v in (fields.get("variants") or []) if str(v).strip()][:3]
    for variant in variants:
        problems += [f"Short variant: {p}" for p in check_text(variant)]
    if problems:
        raise FactValidationError(problems)
    return {
        "text": text, "section": section, "entry_id": entry_id, "entry_name": entry_name,
        "keywords": _clean_list(fields.get("keywords")), "metric": metric,
        "tags": _clean_list(fields.get("tags"), width=30), "priority": priority,
        "must_keep": bool(fields.get("must_keep", False)), "variants": variants,
    }


def new_entry(fields: dict[str, Any]) -> dict[str, Any]:
    name = re.sub(r"\s+", " ", str(fields.get("name", ""))).strip()[:80]
    if not name:
        raise FactValidationError(["The new entry needs a name."])
    links = [str(link).strip() for link in fields.get("links") or [] if str(link).strip()][:5]
    for link in links:
        if not re.match(r"^https?://\S+$", link):
            raise FactValidationError([f"'{link[:40]}' is not a valid link (use https://...)."])
    return {"id": "E-" + _slug(name), "name": name, "role": str(fields.get("role", "")).strip()[:80],
            "dates": str(fields.get("dates", "")).strip()[:40], "links": links}


def existing_entry_names(base_facts: list[dict[str, Any]], store: dict[str, Any]) -> dict[str, str]:
    """{entry id: display name}: experience / project / education headers parsed from the .tex, plus entries made here."""
    names: dict[str, str] = {}
    for fact in base_facts:
        if fact["kind"] in {"experience", "project", "education"}:
            names[fact["id"]] = fact["text"].split(" | ")[0]
    for entry in store["entries"]:
        names[entry["id"]] = entry["name"]
    return names


def add_fact(store: dict[str, Any], record: dict[str, Any], *, base_facts: list[dict[str, Any]],
             confirm_duplicate: bool = False) -> dict[str, Any]:
    """Append a user fact. A near-duplicate of any existing fact needs `confirm_duplicate=True`."""
    active = [f for f in store["facts"] if not f.get("archived")]
    pool = [{"id": f["id"], "text": f["text"]} for f in active] + [{"id": f["id"], "text": f["text"]} for f in base_facts]
    duplicate = nearest_duplicate(record["text"], pool)
    if duplicate and not confirm_duplicate:
        raise DuplicateFactError(duplicate)
    new_id = user_fact_id(record["section"], record["text"])
    if any(f["id"] == new_id for f in store["facts"]):
        raise FactValidationError(["You already added this exact fact (it may be archived)."])
    source_value = record.get("source") or SOURCE_USER
    stored = {"id": new_id, **record, "ticked": True, "archived": False, "source": source_value,
              "created_at": now_iso(), "history": []}
    store["facts"].append(stored)
    return stored


class DuplicateFactError(Exception):
    def __init__(self, nearest: dict[str, Any]) -> None:
        super().__init__("near-duplicate fact")
        self.nearest = nearest


def find_fact(store: dict[str, Any], fact_id_value: str) -> dict[str, Any] | None:
    return next((f for f in store["facts"] if f["id"] == fact_id_value), None)


def edit_fact(store: dict[str, Any], fact_id_value: str, record: dict[str, Any]) -> dict[str, Any]:
    """Replace the fields; the id is re-derived from the new text, the old text goes to `history` with a timestamp."""
    current = find_fact(store, fact_id_value)
    if current is None:
        raise KeyError(fact_id_value)
    if record["text"] != current["text"]:
        current["history"].append({"at": now_iso(), "text": current["text"]})
        current["id"] = user_fact_id(record["section"], record["text"])
    else:
        current["history"].append({"at": now_iso(), "text": current["text"], "note": "other fields changed"})
    for key, value in record.items():
        current[key] = value
    current["edited_at"] = now_iso()
    return current


def set_archived(store: dict[str, Any], fact_id_value: str, archived: bool) -> dict[str, Any]:
    current = find_fact(store, fact_id_value)
    if current is None:
        raise KeyError(fact_id_value)
    current["archived"] = archived
    current["archived_at"] = now_iso() if archived else None
    return current


def set_ticked(store: dict[str, Any], fact_ids: set[str], ticked: bool) -> int:
    count = 0
    for fact in store["facts"]:
        if fact["id"] in fact_ids:
            fact["ticked"] = ticked
            count += 1
    return count


def to_tex_facts(store: dict[str, Any], base_entry_kinds: dict[str, str]) -> tuple[list[TexFact], dict[str, bool]]:
    """Active user facts as `TexFact`s for the tailoring catalog, and their ticks.

    A fact under an existing experience / project entry becomes `experience_bullet` / `project_bullet` (the engine may
    place it as a bullet there). Everything else becomes `user_<section>`: an approved source for letters, answers and
    summaries that no resume block renderer touches."""
    facts: list[TexFact] = []
    ticks: dict[str, bool] = {}
    for item in store["facts"]:
        if item.get("archived"):
            continue
        entry_kind = base_entry_kinds.get(item.get("entry_id") or "")
        if item["section"] in {"experience", "project"} and entry_kind in {"experience", "project"}:
            kind, entry = f"{entry_kind}_bullet", item["entry_id"]
        else:
            kind, entry = f"user_{item['section']}", ""
        fact_source = item.get("source") or SOURCE_USER
        facts.append(TexFact(item["id"], kind, item["text"], escape_latex(item["text"]), (fact_source,), entry=entry))
        ticks[item["id"]] = bool(item.get("ticked", True))
    return facts, ticks
