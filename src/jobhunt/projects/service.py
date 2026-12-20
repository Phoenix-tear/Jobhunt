"""CRUD operations and fact store synchronization for projects (Brief v18a)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobhunt.profile import user_facts as uf
from jobhunt.projects.models import Project, ProjectFactLink
from jobhunt.projects.validator import normalize_whitespace

logger = logging.getLogger(__name__)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_content_hash(detail_text: str) -> str:
    """Deterministic hash of the project detail write-up."""
    return hashlib.sha256(detail_text.strip().encode("utf-8")).hexdigest()[:16]


def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48]
    return s or "project"


def row_to_project(row: sqlite3.Row) -> Project:
    links = json.loads(row["links"]) if row["links"] else []
    stack = json.loads(row["stack"]) if row["stack"] else []
    return Project(
        id=int(row["id"]),
        profile_id=str(row["profile_id"]),
        slug=str(row["slug"]),
        title=str(row["title"]),
        status=str(row["status"]),
        role=str(row["role"]),
        start=str(row["start"]),
        end=str(row["end"]),
        links=links if isinstance(links, list) else [],
        stack=stack if isinstance(stack, list) else [],
        one_liner=str(row["one_liner"]),
        detail_text=str(row["detail_text"]),
        priority=int(row["priority"]),
        flagship=bool(row["flagship"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        content_hash=str(row["content_hash"]),
    )


def ensure_project_entry_in_user_store(
    store: dict[str, Any],
    project: Project,
) -> None:
    """Ensure parent entry exists in facts_user.yaml entries list."""
    entry_id = f"P-{project.slug}"
    date_str = f"{project.start} - {project.end}".strip(" -")
    for entry in store.get("entries", []):
        if entry.get("id") == entry_id:
            entry["name"] = project.title
            entry["role"] = project.role
            entry["dates"] = date_str
            entry["links"] = project.links
            return

    store.setdefault("entries", []).append({
        "id": entry_id,
        "name": project.title,
        "role": project.role,
        "dates": date_str,
        "links": project.links,
    })


def list_projects(
    conn: sqlite3.Connection,
    profile_id: str = "default",
    search: str = "",
    status: str = "active",
    stack_filter: str = "",
    flagship: bool | None = None,
) -> list[dict[str, Any]]:
    """List projects matching query filters with their fact counts."""
    query = """
        SELECT p.*,
               COUNT(pf.fact_id) AS total_facts,
               SUM(CASE WHEN pf.stale = 1 THEN 1 ELSE 0 END) AS stale_facts
        FROM projects p
        LEFT JOIN project_facts pf ON p.id = pf.project_id
        WHERE p.profile_id = ?
    """
    params: list[Any] = [profile_id]

    if status in {"active", "archived"}:
        query += " AND p.status = ?"
        params.append(status)

    if flagship is not None:
        query += " AND p.flagship = ?"
        params.append(1 if flagship else 0)

    if stack_filter:
        query += " AND p.stack LIKE ?"
        params.append(f"%{stack_filter}%")

    if search.strip():
        term = f"%{search.strip().lower()}%"
        query += " AND (LOWER(p.title) LIKE ? OR LOWER(p.one_liner) LIKE ? OR LOWER(p.stack) LIKE ? OR LOWER(p.role) LIKE ?)"
        params.extend([term, term, term, term])

    query += " GROUP BY p.id ORDER BY p.flagship DESC, p.priority DESC, p.updated_at DESC"

    rows = conn.execute(query, params).fetchall()
    results: list[dict[str, Any]] = []
    for r in rows:
        proj = row_to_project(r)
        d = proj.to_dict()
        d["facts_approved"] = int(r["total_facts"] or 0)
        d["facts_stale"] = int(r["stale_facts"] or 0)
        d["candidates"] = 0
        results.append(d)
    return results


def get_project(
    conn: sqlite3.Connection,
    id_or_slug: int | str,
    profile_id: str = "default",
) -> Project | None:
    """Retrieve a project by numeric ID or unique slug."""
    if isinstance(id_or_slug, int) or (isinstance(id_or_slug, str) and id_or_slug.isdigit()):
        row = conn.execute(
            "SELECT * FROM projects WHERE id = ? AND profile_id = ?",
            (int(id_or_slug), profile_id),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM projects WHERE slug = ? AND profile_id = ?",
            (str(id_or_slug), profile_id),
        ).fetchone()
    return row_to_project(row) if row else None


def create_project(
    conn: sqlite3.Connection,
    profile_dir: Path,
    data: dict[str, Any],
    profile_id: str = "default",
) -> Project:
    """Create a new project record and register its parent entry in facts_user.yaml."""
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Project title is required.")

    base_slug = slugify(str(data.get("slug") or title))
    slug = base_slug
    counter = 1
    while conn.execute("SELECT 1 FROM projects WHERE profile_id = ? AND slug = ?", (profile_id, slug)).fetchone():
        counter += 1
        slug = f"{base_slug}-{counter}"

    detail_text = str(data.get("detail_text", ""))
    content_hash = compute_content_hash(detail_text)
    links = [str(lnk).strip() for lnk in data.get("links", []) if str(lnk).strip()]
    stack = [str(stk).strip() for stk in data.get("stack", []) if str(stk).strip()]
    priority = max(0, min(3, int(data.get("priority", 0))))
    flagship = 1 if data.get("flagship") else 0
    now = now_iso()

    cursor = conn.execute(
        """
        INSERT INTO projects (
            profile_id, slug, title, status, role, start, end,
            links, stack, one_liner, detail_text, priority, flagship,
            created_at, updated_at, content_hash
        ) VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            profile_id,
            slug,
            title,
            str(data.get("role", "")).strip(),
            str(data.get("start", "")).strip(),
            str(data.get("end", "")).strip(),
            json.dumps(links),
            json.dumps(stack),
            str(data.get("one_liner", "")).strip(),
            detail_text,
            priority,
            flagship,
            now,
            now,
            content_hash,
        ),
    )
    new_id = cursor.lastrowid
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (new_id,)).fetchone()
    project = row_to_project(row)

    # Sync to facts_user.yaml parent entry
    store_file = uf.store_path(profile_dir)
    store = uf.load_store(store_file)
    ensure_project_entry_in_user_store(store, project)
    uf.save_store(store_file, store)

    return project


def update_project(
    conn: sqlite3.Connection,
    profile_dir: Path,
    project_id: int,
    data: dict[str, Any],
    profile_id: str = "default",
) -> Project:
    """Update project details. If detail_text changes, recalculate hash and mark stale facts."""
    existing = get_project(conn, project_id, profile_id)
    if existing is None:
        raise KeyError(f"Project with ID {project_id} not found.")

    title = str(data["title"]).strip() if data.get("title") is not None else existing.title
    if not title:
        raise ValueError("Project title is required.")

    detail_text = str(data["detail_text"]) if data.get("detail_text") is not None else existing.detail_text
    content_hash = compute_content_hash(detail_text)
    detail_changed = detail_text != existing.detail_text

    links = [str(lnk).strip() for lnk in data["links"] if str(lnk).strip()] if data.get("links") is not None else existing.links
    stack = [str(stk).strip() for stk in data["stack"] if str(stk).strip()] if data.get("stack") is not None else existing.stack
    priority = max(0, min(3, int(data["priority"]))) if data.get("priority") is not None else existing.priority
    flagship = (1 if data["flagship"] else 0) if data.get("flagship") is not None else (1 if existing.flagship else 0)
    role = str(data["role"]).strip() if data.get("role") is not None else existing.role
    start = str(data["start"]).strip() if data.get("start") is not None else existing.start
    end = str(data["end"]).strip() if data.get("end") is not None else existing.end
    one_liner = str(data["one_liner"]).strip() if data.get("one_liner") is not None else existing.one_liner
    now = now_iso()

    conn.execute(
        """
        UPDATE projects SET
            title = ?, role = ?, start = ?, end = ?,
            links = ?, stack = ?, one_liner = ?, detail_text = ?,
            priority = ?, flagship = ?, updated_at = ?, content_hash = ?
        WHERE id = ?
        """,
        (
            title, role, start, end,
            json.dumps(links), json.dumps(stack), one_liner, detail_text,
            priority, flagship, now, content_hash,
            project_id,
        ),
    )

    # If write-up changed, mark facts whose source quote no longer exists as stale
    if detail_changed:
        norm_writeup = normalize_whitespace(detail_text).lower()
        pf_rows = conn.execute(
            "SELECT fact_id, source_quote FROM project_facts WHERE project_id = ?",
            (project_id,),
        ).fetchall()
        for pf in pf_rows:
            fid = pf["fact_id"]
            quote = normalize_whitespace(str(pf["source_quote"])).lower()
            is_stale = 0 if (quote and quote in norm_writeup) else 1
            conn.execute(
                "UPDATE project_facts SET stale = ?, updated_at = ? WHERE project_id = ? AND fact_id = ?",
                (is_stale, now, project_id, fid),
            )

    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    project = row_to_project(row)

    # Update parent entry in facts_user.yaml
    store_file = uf.store_path(profile_dir)
    store = uf.load_store(store_file)
    ensure_project_entry_in_user_store(store, project)
    uf.save_store(store_file, store)

    return project


def archive_project(
    conn: sqlite3.Connection,
    project_id: int,
    archived: bool,
    profile_id: str = "default",
) -> Project:
    """Archive or restore a project record."""
    status = "archived" if archived else "active"
    now = now_iso()
    conn.execute(
        "UPDATE projects SET status = ?, updated_at = ? WHERE id = ? AND profile_id = ?",
        (status, now, project_id, profile_id),
    )
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise KeyError(f"Project with ID {project_id} not found.")
    return row_to_project(row)


def approve_project_facts(
    conn: sqlite3.Connection,
    profile_dir: Path,
    project_id: int,
    candidates: list[dict[str, Any]],
    base_facts: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Save approved candidate facts into facts_user.yaml and link in project_facts table."""
    base_facts = base_facts or []
    project = get_project(conn, project_id)
    if project is None:
        raise KeyError(f"Project with ID {project_id} not found.")

    store_file = uf.store_path(profile_dir)
    store = uf.load_store(store_file)
    ensure_project_entry_in_user_store(store, project)
    entry_id = f"P-{project.slug}"
    now = now_iso()

    stored_facts: list[dict[str, Any]] = []

    for item in candidates:
        text = uf.clean_text(str(item.get("text", "")))
        if not text:
            continue
        quote = str(item.get("evidence_quote", "")).strip() or text
        skills = [str(s).strip() for s in item.get("skills", []) if str(s).strip()]
        style_tags = [str(t).strip() for t in item.get("style_tags", []) if str(t).strip()]
        metric = str(item.get("metric", "")).strip() if item.get("metric") else ""
        variants = [uf.clean_text(str(v)) for v in item.get("variants", []) if str(v).strip()][:3]

        record = {
            "text": text,
            "section": "project",
            "entry_id": entry_id,
            "entry_name": project.title,
            "keywords": skills or project.stack[:8],
            "metric": metric,
            "tags": style_tags or ["backend"],
            "priority": "normal",
            "must_keep": False,
            "variants": variants,
            "source": f"project:{project.id}",
        }

        # Check if already in store
        target_id = uf.user_fact_id("project", text)
        existing = uf.find_fact(store, target_id)
        if existing:
            # Re-activate and update if needed
            existing["archived"] = False
            existing["ticked"] = True
            stored = existing
        else:
            stored = uf.add_fact(store, record, base_facts=base_facts, confirm_duplicate=True)

        # Upsert link in project_facts
        conn.execute(
            """
            INSERT INTO project_facts (project_id, fact_id, source_quote, stale, created_at, updated_at)
            VALUES (?, ?, ?, 0, ?, ?)
            ON CONFLICT(project_id, fact_id) DO UPDATE SET
                source_quote = excluded.source_quote,
                stale = 0,
                updated_at = excluded.updated_at
            """,
            (project.id, stored["id"], quote, now, now),
        )
        stored_facts.append(stored)

    uf.save_store(store_file, store)
    return stored_facts


def get_project_facts(
    conn: sqlite3.Connection,
    profile_dir: Path,
    project_id: int,
) -> list[dict[str, Any]]:
    """Retrieve all facts linked to this project, including stale flags and details."""
    links = conn.execute(
        "SELECT fact_id, source_quote, stale, created_at, updated_at FROM project_facts WHERE project_id = ?",
        (project_id,),
    ).fetchall()

    store_file = uf.store_path(profile_dir)
    store = uf.load_store(store_file)
    fact_map = {f["id"]: f for f in store.get("facts", [])}

    results: list[dict[str, Any]] = []
    for link in links:
        fid = link["fact_id"]
        f_data = fact_map.get(fid, {})
        results.append({
            "fact_id": fid,
            "text": f_data.get("text", ""),
            "source_quote": link["source_quote"],
            "stale": bool(link["stale"]),
            "metric": f_data.get("metric", ""),
            "tags": f_data.get("tags", []),
            "keywords": f_data.get("keywords", []),
            "variants": f_data.get("variants", []),
            "ticked": bool(f_data.get("ticked", True)),
            "archived": bool(f_data.get("archived", False)),
            "created_at": link["created_at"],
            "updated_at": link["updated_at"],
        })
    return results


def relabel_project_fact_metric(
    conn: sqlite3.Connection,
    profile_dir: Path,
    project_id: int,
    fact_id: str,
    metric: str | None,
) -> dict[str, Any]:
    """Update or clear the metric label on an approved fact linked to `project_id`."""
    from jobhunt.projects.validator import normalize_metric

    project = get_project(conn, project_id)
    if project is None:
        raise KeyError(f"Project with ID {project_id} not found.")
    link = conn.execute(
        "SELECT 1 FROM project_facts WHERE project_id = ? AND fact_id = ?",
        (project_id, fact_id),
    ).fetchone()
    if link is None:
        raise KeyError(f"Fact '{fact_id}' is not linked to project {project_id}.")

    clean_metric = normalize_metric(metric) or ""
    if clean_metric:
        norm_metric = normalize_whitespace(clean_metric).lower()
        store_file = uf.store_path(profile_dir)
        store = uf.load_store(store_file)
        fact = uf.find_fact(store, fact_id)
        if fact is None:
            raise KeyError(f"Fact '{fact_id}' not found in user facts store.")
        haystack = normalize_whitespace(f"{project.detail_text} {fact.get('text', '')}").lower()
        if norm_metric not in haystack:
            raise ValueError(f"Metric '{clean_metric}' does not appear in the project write-up or fact text.")
    else:
        store_file = uf.store_path(profile_dir)
        store = uf.load_store(store_file)
        fact = uf.find_fact(store, fact_id)
        if fact is None:
            raise KeyError(f"Fact '{fact_id}' not found in user facts store.")

    fact["metric"] = clean_metric
    uf.save_store(store_file, store)
    now = now_iso()
    conn.execute(
        "UPDATE project_facts SET updated_at = ? WHERE project_id = ? AND fact_id = ?",
        (now, project_id, fact_id),
    )
    return {"fact_id": fact_id, "metric": clean_metric, "updated_at": now}
