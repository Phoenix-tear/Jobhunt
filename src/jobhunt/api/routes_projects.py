"""Projects and project-derived facts API (Brief v18a).

Manages detailed project write-ups, fact extraction via Gemini (or deterministic fallback),
deterministic candidate validation, and approval into the shared facts catalog.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from jobhunt.api.database import ConfigDep, ReadDb, WriteDb
from jobhunt.api import routes_facts
from jobhunt.matching.gemini import GeminiClient
from jobhunt.profile import user_facts as uf
from jobhunt.projects import extractor, service
from jobhunt.projects.models import CandidateFact
from jobhunt.projects.validator import ProjectFactValidator
from jobhunt.settings.demo import DemoGeminiStub
from jobhunt.settings.secrets import resolve_gemini_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=60)
    role: str = Field(default="", max_length=100)
    start: str = Field(default="", max_length=40)
    end: str = Field(default="", max_length=40)
    links: list[str] = Field(default_factory=list)
    stack: list[str] = Field(default_factory=list)
    one_liner: str = Field(default="", max_length=300)
    detail_text: str = Field(default="", max_length=30000)
    priority: int = Field(default=0, ge=0, le=3)
    flagship: bool = False


class ProjectUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, max_length=100)
    start: str | None = Field(default=None, max_length=40)
    end: str | None = Field(default=None, max_length=40)
    links: list[str] | None = None
    stack: list[str] | None = None
    one_liner: str | None = Field(default=None, max_length=300)
    detail_text: str | None = Field(default=None, max_length=30000)
    priority: int | None = Field(default=None, ge=0, le=3)
    flagship: bool | None = None


class ArchiveProjectRequest(BaseModel):
    archived: bool = True


class CandidateFactInput(BaseModel):
    text: str
    skills: list[str] = Field(default_factory=list)
    metric: str | None = None
    evidence_quote: str = ""
    style_tags: list[str] = Field(default_factory=list)
    variants: list[str] = Field(default_factory=list)
    priority: str = "normal"
    must_keep: bool = False


class ApproveFactsRequest(BaseModel):
    candidates: list[CandidateFactInput]
    # "single": the user approved these one by one (a warning was already visible to them).
    # "approve_all": the bulk button. The server re-validates every candidate and skips any that carry a warning.
    mode: str = Field(default="single", pattern="^(single|approve_all)$")


def _profile_dir(config: ConfigDep) -> Path:
    return config.resolve_path(config.profiles.profile_dir)


@router.get("")
def list_projects_endpoint(
    db: ReadDb,
    search: str = Query("", description="Search term across title, stack, role, one_liner"),
    status: str = Query("active", description="Status filter: active, archived, or all"),
    stack: str = Query("", description="Filter by technology in stack"),
    flagship: bool | None = Query(None, description="Filter flagship projects"),
) -> dict[str, Any]:
    """List projects with facts counts, search, and filters."""
    items = service.list_projects(
        db,
        profile_id="default",
        search=search,
        status=status,
        stack_filter=stack,
        flagship=flagship,
    )

    # Collect stack facets across all projects
    all_projects = service.list_projects(db, profile_id="default", status="all")
    all_stacks: set[str] = set()
    for p in all_projects:
        for s in p.get("stack", []):
            if s:
                all_stacks.add(s)

    total_approved = sum(p.get("facts_approved", 0) for p in all_projects)
    total_stale = sum(p.get("facts_stale", 0) for p in all_projects)

    return {
        "projects": items,
        "total": len(items),
        "facets": {
            "stacks": sorted(all_stacks),
            "active_count": sum(1 for p in all_projects if p.get("status") == "active"),
            "archived_count": sum(1 for p in all_projects if p.get("status") == "archived"),
            "flagship_count": sum(1 for p in all_projects if p.get("flagship")),
            "facts_approved_total": total_approved,
            "facts_stale_total": total_stale,
        },
    }


@router.post("")
def create_project_endpoint(
    body: ProjectCreateRequest,
    db: WriteDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """Create a new project record and register its parent entry in the user facts store."""
    try:
        project = service.create_project(
            db,
            _profile_dir(config),
            body.model_dump(),
            profile_id="default",
        )
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err

    d = project.to_dict()
    d["facts_approved"] = 0
    d["facts_stale"] = 0
    d["candidates"] = 0
    return {"status": "ok", "project": d}


@router.get("/{id_or_slug}")
def get_project_endpoint(
    id_or_slug: str,
    db: ReadDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """Get project details and its linked approved facts."""
    project = service.get_project(db, id_or_slug, profile_id="default")
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{id_or_slug}' not found.")

    facts = service.get_project_facts(db, _profile_dir(config), project.id)
    d = project.to_dict()
    d["facts_approved"] = len(facts)
    d["facts_stale"] = sum(1 for f in facts if f.get("stale"))
    d["candidates"] = 0

    return {
        "status": "ok",
        "project": d,
        "facts": facts,
        "suggested_stack": [] if project.stack else extractor.derive_tech_stack_from_writeup(project.detail_text),
    }


@router.put("/{project_id}")
def update_project_endpoint(
    project_id: int,
    body: ProjectUpdateRequest,
    db: WriteDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """Update project details. Automatically detects and flags stale facts if write-up changed."""
    try:
        project = service.update_project(
            db,
            _profile_dir(config),
            project_id,
            body.model_dump(),
            profile_id="default",
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err

    facts = service.get_project_facts(db, _profile_dir(config), project.id)
    d = project.to_dict()
    d["facts_approved"] = len(facts)
    d["facts_stale"] = sum(1 for f in facts if f.get("stale"))
    d["candidates"] = 0

    return {
        "status": "ok",
        "project": d,
        "facts": facts,
        "suggested_stack": [] if project.stack else extractor.derive_tech_stack_from_writeup(project.detail_text),
    }


@router.post("/{project_id}/archive")
def archive_project_endpoint(
    project_id: int,
    body: ArchiveProjectRequest,
    db: WriteDb,
) -> dict[str, Any]:
    """Archive or restore a project."""
    try:
        project = service.archive_project(db, project_id, body.archived)
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err

    return {"status": "ok", "project": project.to_dict()}


@router.get("/{project_id}/suggest-facts/estimate")
def estimate_suggest_facts_endpoint(
    project_id: int,
    db: ReadDb,
) -> dict[str, Any]:
    """Token estimate and interactive note before calling Gemini."""
    project = service.get_project(db, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found.")

    est = extractor.estimate_suggest_tokens(project.detail_text, project.title)
    return {
        "status": "ok",
        "project_id": project.id,
        "project_title": project.title,
        "interactive_call": True,
        "pricing_note": "This counts as 1 interactive Gemini call against your daily interactive budget.",
        **est,
    }


@router.post("/{project_id}/suggest-facts")
def suggest_facts_endpoint(
    project_id: int,
    request: Request,
    db: ReadDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """Use Gemini to extract candidate facts from the write-up with strict deterministic verification."""
    project = service.get_project(db, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found.")

    if not project.detail_text.strip():
        raise HTTPException(status_code=400, detail="Project has no detail write-up to extract facts from.")

    # Load existing facts pool for near-duplicate suppression
    store_file = uf.store_path(_profile_dir(config))
    user_store = uf.load_store(store_file)
    base_facts = routes_facts._base_facts(config)
    existing_pool = [
        {"id": f["id"], "text": f["text"]} for f in user_store.get("facts", []) if not f.get("archived")
    ] + [{"id": f["id"], "text": f["text"]} for f in base_facts]

    is_demo = getattr(request.app.state, "demo_mode", False)
    resolved = resolve_gemini_key(config.project_root)
    key = resolved.key if resolved else None

    # Check for custom mock client or transport set in app.state for testing
    mock_client = getattr(request.app.state, "gemini_client", None)
    if mock_client is not None:
        client = mock_client
        res = extractor.suggest_facts_from_writeup(
            client,
            project,
            existing_facts=existing_pool,
            model=config.tailoring.fallback_model or "gemini-3.8-flash",
        )
        return res

    if is_demo or not key or key.startswith("test-") or "PYTEST_CURRENT_TEST" in os.environ:
        client = DemoGeminiStub()
        res = extractor.suggest_facts_from_writeup(
            client,
            project,
            existing_facts=existing_pool,
            model="gemini-3.8-flash",
        )
        return res

    transport = getattr(request.app.state, "test_gemini_transport", None)
    model = config.tailoring.fallback_model or "gemini-3.8-flash"
    with GeminiClient(key, config.gemini, transport=transport) as client:
        res = extractor.suggest_facts_from_writeup(
            client,
            project,
            existing_facts=existing_pool,
            model=model,
        )
        return res


@router.post("/{project_id}/split-sentences")
def split_sentences_endpoint(
    project_id: int,
    db: ReadDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """Deterministic fallback without Gemini: proposes sentences from the write-up for approval."""
    project = service.get_project(db, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found.")

    if not project.detail_text.strip():
        raise HTTPException(status_code=400, detail="Project has no detail write-up to split.")

    store_file = uf.store_path(_profile_dir(config))
    user_store = uf.load_store(store_file)
    base_facts = routes_facts._base_facts(config)
    existing_pool = [
        {"id": f["id"], "text": f["text"]} for f in user_store.get("facts", []) if not f.get("archived")
    ] + [{"id": f["id"], "text": f["text"]} for f in base_facts]

    return extractor.split_into_sentences(
        project.detail_text,
        stack=project.stack,
        existing_facts=existing_pool,
    )


@router.post("/{project_id}/approve-facts")
def approve_facts_endpoint(
    project_id: int,
    body: ApproveFactsRequest,
    db: WriteDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """Store approved candidate facts into the fact store and link in project_facts."""
    if not body.candidates:
        raise HTTPException(status_code=400, detail="No candidates provided to approve.")

    base_facts = routes_facts._base_facts(config)
    skipped: list[dict[str, Any]] = []
    candidates_data = [c.model_dump() for c in body.candidates]
    if body.mode == "approve_all":
        project = service.get_project(db, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project with ID {project_id} not found.")
        validator = ProjectFactValidator()
        approved_now: list[dict[str, Any]] = []
        for item in candidates_data:
            checked = validator.validate(
                CandidateFact(
                    text=str(item.get("text", "")),
                    skills=list(item.get("skills", [])),
                    metric=item.get("metric"),
                    evidence_quote=str(item.get("evidence_quote", "")),
                    style_tags=list(item.get("style_tags", [])),
                    variants=list(item.get("variants", [])),
                ),
                project.detail_text,
                project.stack,
            )
            if checked.has_warnings or not checked.valid:
                skipped.append({"text": item.get("text", ""), "warnings": checked.warnings, "problems": checked.problems})
            else:
                approved_now.append(item)
        candidates_data = approved_now
    if not candidates_data:
        return {"status": "ok", "approved_count": 0, "skipped": skipped, "skipped_count": len(skipped),
                "facts": service.get_project_facts(db, _profile_dir(config), project_id),
                "facts_hash": routes_facts.combined_facts_hash(config)}
    try:
        stored = service.approve_project_facts(
            db,
            _profile_dir(config),
            project_id,
            candidates_data,
            base_facts=base_facts,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err

    facts = service.get_project_facts(db, _profile_dir(config), project_id)
    return {
        "status": "ok",
        "approved_count": len(stored),
        "skipped": skipped,
        "skipped_count": len(skipped),
        "facts": facts,
        "facts_hash": routes_facts.combined_facts_hash(config),
    }


class RelabelMetricRequest(BaseModel):
    metric: str | None = Field(default=None, max_length=120)


@router.patch("/{project_id}/facts/{fact_id}/metric")
def relabel_project_fact_metric_endpoint(
    project_id: int,
    fact_id: str,
    body: RelabelMetricRequest,
    db: WriteDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """Re-label or clear the metric on an approved project fact."""
    try:
        updated = service.relabel_project_fact_metric(
            db,
            _profile_dir(config),
            project_id,
            fact_id,
            body.metric,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    facts = service.get_project_facts(db, _profile_dir(config), project_id)
    return {"status": "ok", **updated, "facts": facts, "facts_hash": routes_facts.combined_facts_hash(config)}


@router.get("/{project_id}/facts")
def get_project_facts_endpoint(
    project_id: int,
    db: ReadDb,
    config: ConfigDep,
) -> dict[str, Any]:
    """List all approved facts linked to this project."""
    project = service.get_project(db, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found.")

    facts = service.get_project_facts(db, _profile_dir(config), project.id)
    return {
        "status": "ok",
        "project_id": project.id,
        "facts": facts,
    }
