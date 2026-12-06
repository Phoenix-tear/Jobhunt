"""Base resume upload, inspection, and compilation API (Brief v12).

Endpoints:
- GET  /api/resumes/bases: list configured base resumes with file status and page counts
- POST /api/resumes/upload: upload and validate a .tex base resume file
- POST /api/resumes/validate: run sandboxed Tectonic compilation and section diagnostics
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from datetime import datetime, timezone

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel

from jobhunt.api.database import ConfigDep
from jobhunt.resumes.validator import (
    validate_and_save_upload,
    validate_resume_text,
)
from jobhunt.tailoring.latex import page_count
from jobhunt.timeutil import to_iso, utc_now

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/resumes", tags=["resumes_base"])


class ValidateRequest(BaseModel):
    base_id: str | None = None
    tex_content: str | None = None


MAX_TEX_BYTES = 2_000_000
MAX_PDF_BYTES = 12_000_000


def _resume_dir(config: Any) -> Path:
    """The folder of base resumes. It must live under the data folder: nothing outside it is ever served."""
    resume_dir = config.resolve_path(config.profiles.resume_dir).resolve()
    data_root = config.data_directory.resolve()
    if resume_dir != data_root and data_root not in resume_dir.parents:
        raise HTTPException(status_code=403, detail="Base resumes must be stored under the data folder.")
    return resume_dir


def _base_paths(config: Any, base_id: str) -> tuple[str, Path, Path]:
    """(registered file name, .tex path, .pdf path) for a REGISTERED base id. The client never sends a path."""
    filename = config.profiles.files.get(base_id)
    if not filename:
        raise HTTPException(status_code=404, detail="Unknown base resume.")
    resume_dir = _resume_dir(config)
    tex_path = (resume_dir / filename).resolve()
    if tex_path.parent != resume_dir or tex_path.suffix.lower() != ".tex":
        raise HTTPException(status_code=403, detail="That file is not a registered base resume.")
    return filename, tex_path, tex_path.with_suffix(".pdf")


def _iso_mtime(path: Path) -> str | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except OSError:
        return None


def _flag_reasons(cap: Any) -> dict[str, str]:
    """One plain sentence per capability flag."""
    return {
        "compiles": ("The LaTeX structure is coherent, so it can be compiled to a PDF." if cap.compiles
                     else "The LaTeX structure is broken (see the warnings), so it cannot be compiled."),
        "parses_facts": ("Bullets, skills and sections can be read from it as facts." if cap.parses_facts
                         else "jobhunt cannot read facts from this layout, so facts must be added by hand."),
        "can_tailor": ("jobhunt can safely reorder and select entries and bullets." if cap.can_tailor
                       else "Tailoring is off for this layout; " + (cap.reasons[0] if cap.reasons else "it is not supported yet.")),
    }


def _label_for(config: Any, base_id: str) -> str:
    try:
        from jobhunt.profile import get_profile

        profile = get_profile(config)
        for base in (profile.bases if profile else ()):
            if base.id == base_id and base.label:
                return base.label
    except Exception:  # noqa: BLE001 - a label is cosmetic
        pass
    return base_id


def _base_card(config: Any, base_id: str, *, detail: bool = False) -> dict[str, Any]:
    filename, tex_path, pdf_path = _base_paths(config, base_id)
    exists = tex_path.is_file()
    card: dict[str, Any] = {
        "id": base_id, "label": _label_for(config, base_id), "filename": filename, "exists": exists,
        "file_path": f"{config.profiles.resume_dir}/{filename}", "has_pdf": pdf_path.is_file(), "pages": 0,
        "last_modified": _iso_mtime(tex_path) if exists else None, "last_compiled": _iso_mtime(pdf_path),
        "is_authoritative": base_id == config.profiles.authoritative, "template": None, "can_tailor": False,
        "compiles": False, "parses_facts": False, "flag_reasons": {}, "facts_count": 0, "warnings": [],
        "pdf_is_stale": False,
    }
    if card["has_pdf"]:
        try:
            card["pages"] = page_count(pdf_path)
        except Exception:  # noqa: BLE001
            card["pages"] = 1
        card["pdf_is_stale"] = bool(exists and pdf_path.stat().st_mtime + 1 < tex_path.stat().st_mtime)
    if not exists:
        card["flag_reasons"] = {"compiles": "The file is missing on disk.", "parses_facts": "The file is missing on disk.",
                                "can_tailor": "The file is missing on disk."}
        return card
    try:
        from jobhunt.resumes.templates import analyze_template, extract_template_facts

        cap, doc = analyze_template(tex_path.read_text(encoding="utf-8"))
        card["template"] = {"template": cap.template, "template_id": cap.template_id, "template_name": cap.template_name,
                            "compiles": cap.compiles, "parses_facts": cap.parses_facts, "can_tailor": cap.can_tailor,
                            "reasons": list(cap.reasons)}
        card.update(can_tailor=cap.can_tailor, compiles=cap.compiles, parses_facts=cap.parses_facts,
                    flag_reasons=_flag_reasons(cap),
                    warnings=[{"line": int(w.get("line", 1)), "message": w.get("message", ""), "hint": w.get("hint", "")}
                              for w in cap.warnings])
        if cap.parses_facts and doc is not None:
            card["facts_count"] = len(extract_template_facts(base_id, doc))
    except Exception:  # noqa: BLE001 - a card must still render for a file we cannot analyze
        logger.exception("could not analyze base resume %s", base_id)
        card["warnings"] = [{"line": 1, "message": "This file could not be analyzed.", "hint": ""}]
    return card


@router.get("/bases")
def list_base_resumes(config: ConfigDep) -> dict[str, Any]:
    """Registered base resumes as cards: label, file, template, capability flags with reasons, pages, facts, times."""
    bases = [_base_card(config, base_id) for base_id in config.profiles.files]
    return {"bases": bases, "resume_dir": str(config.profiles.resume_dir)}


@router.get("/bases/{base_id}")
def get_base_resume(base_id: str, config: ConfigDep) -> dict[str, Any]:
    return _base_card(config, base_id, detail=True)


@router.get("/bases/{base_id}/tex")
def get_base_tex(base_id: str, config: ConfigDep) -> dict[str, Any]:
    """The LaTeX source as text for the read-only viewer (size-capped), with parse warnings and their line numbers."""
    filename, tex_path, _pdf = _base_paths(config, base_id)
    if not tex_path.is_file():
        raise HTTPException(status_code=404, detail="The .tex file is missing on disk.")
    if tex_path.stat().st_size > MAX_TEX_BYTES:
        raise HTTPException(status_code=413, detail="The .tex file is too large to display.")
    card = _base_card(config, base_id)
    return {"id": base_id, "filename": filename, "text": tex_path.read_text(encoding="utf-8", errors="replace"),
            "warnings": card["warnings"], "modified": card["last_modified"]}


def _file_response(path: Path, media_type: str, filename: str, *, attachment: bool, limit: int) -> Response:
    if not path.is_file():
        raise HTTPException(status_code=404, detail="That file does not exist yet.")
    if path.stat().st_size > limit:
        raise HTTPException(status_code=413, detail="The file is too large to serve.")
    disposition = "attachment" if attachment else "inline"
    return Response(content=path.read_bytes(), media_type=media_type, headers={
        "Content-Disposition": f'{disposition}; filename="{filename}"', "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox", "Cache-Control": "no-store"})


@router.get("/bases/{base_id}/pdf")
def get_base_pdf(base_id: str, config: ConfigDep, download: bool = False) -> Response:
    filename, _tex, pdf_path = _base_paths(config, base_id)
    if not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="This resume has not been compiled yet. Use 'Compile again'.")
    return _file_response(pdf_path, "application/pdf", Path(filename).with_suffix(".pdf").name,
                          attachment=download, limit=MAX_PDF_BYTES)


@router.get("/bases/{base_id}/download")
def download_base_file(base_id: str, config: ConfigDep, kind: str = "tex") -> Response:
    filename, tex_path, pdf_path = _base_paths(config, base_id)
    if kind == "tex":
        return _file_response(tex_path, "application/x-tex; charset=utf-8", filename, attachment=True, limit=MAX_TEX_BYTES)
    if kind == "pdf":
        return _file_response(pdf_path, "application/pdf", Path(filename).with_suffix(".pdf").name, attachment=True,
                              limit=MAX_PDF_BYTES)
    raise HTTPException(status_code=400, detail="kind must be 'tex' or 'pdf'.")


COMPILE_TIMEOUT_SECONDS = 180
FIRST_RUN_NOTE = ("The first compile can take a minute or two: the PDF engine (Tectonic) downloads the LaTeX packages "
                  "it needs once, then later compiles take seconds.")


@router.post("/bases/{base_id}/compile")
def compile_base_resume(base_id: str, config: ConfigDep) -> dict[str, Any]:
    """Compile on demand in the sandbox and store the PDF next to the .tex (the previous PDF goes to data/trash)."""
    import shutil
    import tempfile

    from jobhunt.tailoring.latex import compile_sandboxed

    filename, tex_path, pdf_path = _base_paths(config, base_id)
    if not tex_path.is_file():
        raise HTTPException(status_code=404, detail="The .tex file is missing on disk.")
    with tempfile.TemporaryDirectory(prefix="base_compile_") as tmp:
        result = compile_sandboxed(tex_path, Path(tmp), project_root=config.project_root, timeout=COMPILE_TIMEOUT_SECONDS)
        if not result.success or result.pdf_path is None or not Path(result.pdf_path).is_file():
            tail = (result.log or "").strip().splitlines()[-3:]
            return {"success": False, "engine": result.engine, "pages": 0, "first_run_note": FIRST_RUN_NOTE,
                    "message": "Compilation failed. " + (" ".join(tail)[:300] if tail else "No engine output."),
                    "last_compiled": _iso_mtime(pdf_path)}
        if pdf_path.is_file():
            trash = config.resolve_path("data/trash/resumes")
            trash.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pdf_path, trash / f"{pdf_path.stem}_{utc_now().strftime('%Y%m%d_%H%M%S')}.pdf")
        staged = pdf_path.with_suffix(".pdf.tmp")
        shutil.copy2(result.pdf_path, staged)
        staged.replace(pdf_path)
    return {"success": True, "engine": result.engine, "pages": result.pages, "first_run_note": FIRST_RUN_NOTE,
            "message": f"Compiled with {result.engine}: {result.pages} page(s).", "last_compiled": _iso_mtime(pdf_path)}


@router.post("/bases/{base_id}/replace")
async def replace_base_resume(base_id: str, config: ConfigDep, file: UploadFile = File(...)) -> dict[str, Any]:
    """Upload a new version of a registered base. It is stored under the base's own file name; the old version is
    copied to data/trash first (same behaviour as /upload)."""
    filename, _tex, _pdf = _base_paths(config, base_id)
    content = await file.read()
    return _store_upload(config, content, base_id, filename)


# Module-level job progress tracker for profile-build
_BUILD_PROGRESS: dict[str, dict[str, Any]] = {}


@router.get("/build-progress")
def get_build_progress(job_id: str = "default") -> dict[str, Any]:
    """Poll progress of background profile-build job."""
    progress = _BUILD_PROGRESS.get(job_id)
    if progress is None:
        return {"status": "completed", "progress": 100, "message": "No active build job", "facts_count": 0}
    return progress


@router.post("/upload")
async def upload_resume(
    config: ConfigDep,
    file: UploadFile = File(...),
    base_id: str = Form("ai"),
    label: str = Form(""),
) -> dict[str, Any]:
    """Upload a .tex resume file with 2 MB cap, content sniffing, safe trash backup, and profile-build."""
    content = await file.read()
    from jobhunt.resumes.validator import sanitize_filename
    return _store_upload(config, content, base_id, sanitize_filename(file.filename or f"resume_{base_id}.tex"))


def _store_upload(config: Any, content: bytes, base_id: str, target_filename: str) -> dict[str, Any]:
    resume_dir = config.resolve_path(config.profiles.resume_dir)
    resume_dir.mkdir(parents=True, exist_ok=True)
    dest_path = resume_dir / target_filename

    # If file already exists, move it to data/trash/ rather than silent overwrite
    if dest_path.is_file():
        trash_dir = config.resolve_path("data/trash/resumes")
        trash_dir.mkdir(parents=True, exist_ok=True)
        stamp = utc_now().strftime("%Y%m%d_%H%M%S")
        trash_target = trash_dir / f"{dest_path.stem}_{stamp}{dest_path.suffix}"
        import shutil
        shutil.copy2(dest_path, trash_target)

    try:
        dest_path, text = validate_and_save_upload(content, target_filename, resume_dir)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Run diagnostics and sandboxed compilation
    val_result = validate_resume_text(
        text,
        tex_path=dest_path,
        project_root=config.project_root,
        run_compile=True,
    )

    # Run profile-build to extract facts and populate facts_tex.md
    job_id = f"build_{base_id}_{utc_now().strftime('%H%M%S')}"
    _BUILD_PROGRESS[job_id] = {
        "status": "running",
        "progress": 25,
        "message": "Extracting facts from uploaded resume...",
        "facts_count": 0,
    }

    try:
        from jobhunt.tailoring import facts as fact_module
        from jobhunt.tailoring.texdoc import parse
        from jobhunt.resumes.templates import extract_template_facts

        doc = parse(text)
        new_facts = extract_template_facts(base_id, doc)

        profile_dir = config.resolve_path(config.profiles.profile_dir)
        profile_dir.mkdir(parents=True, exist_ok=True)
        facts_file = profile_dir / "facts_tex.md"
        json_file = profile_dir / "facts.json"

        # Merge with existing facts or initialize
        per_resume = {base_id: new_facts}
        # Also include other configured bases if they exist on disk
        for other_id, other_file in config.profiles.files.items():
            if other_id != base_id:
                other_path = resume_dir / other_file
                if other_path.is_file():
                    try:
                        per_resume[other_id] = extract_template_facts(other_id, parse(other_path.read_text(encoding="utf-8")))
                    except Exception:
                        pass

        merged = fact_module.merge(per_resume)
        existing_ticks = fact_module.read_ticks(facts_file) if facts_file.is_file() else {}
        reconciled = fact_module.reconcile(merged, facts_file, profile_dir / "review_facts.md", {}, base_id)
        # Default new facts to ticked so the user has facts ready to review
        for f in reconciled.facts:
            if f.id not in reconciled.ticked:
                reconciled.ticked[f.id] = True

        facts_file.write_text(fact_module.render_facts_md(reconciled), encoding="utf-8")
        json_file.write_text(fact_module.facts_to_json(reconciled), encoding="utf-8")

        _BUILD_PROGRESS[job_id] = {
            "status": "completed",
            "progress": 100,
            "message": f"Successfully extracted {len(reconciled.facts)} facts",
            "facts_count": len(reconciled.facts),
        }
    except Exception as exc:
        logger.warning("Could not build facts on upload: %s", exc)
        _BUILD_PROGRESS[job_id] = {
            "status": "failed",
            "progress": 100,
            "message": f"Fact extraction warning: {exc}",
            "facts_count": val_result.get("facts_count", 0),
        }

    return {
        "status": "ok",
        "base_id": base_id,
        "job_id": job_id,
        "saved_path": str(dest_path),
        "filename": dest_path.name,
        "validation": val_result,
        "facts_count": _BUILD_PROGRESS[job_id]["facts_count"],
    }


@router.post("/validate")
def validate_resume(body: ValidateRequest, config: ConfigDep) -> dict[str, Any]:
    """Run diagnostics on an existing base resume or raw LaTeX string."""
    resume_dir = config.resolve_path(config.profiles.resume_dir)
    tex_text = ""
    tex_path = None

    if body.tex_content:
        tex_text = body.tex_content
    elif body.base_id:
        filename = config.profiles.files.get(body.base_id)
        if not filename:
            raise HTTPException(status_code=404, detail=f"Base ID '{body.base_id}' not found in configuration")
        tex_path = resume_dir / filename
        if not tex_path.is_file():
            raise HTTPException(status_code=404, detail=f"File '{filename}' does not exist on disk")
        tex_text = tex_path.read_text(encoding="utf-8")
    else:
        raise HTTPException(status_code=400, detail="Provide either base_id or tex_content")

    return validate_resume_text(
        tex_text,
        tex_path=tex_path,
        project_root=config.project_root,
        run_compile=True,
    )
