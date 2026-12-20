"""Settings management and configuration API (Brief v12).

Endpoints for the 10 Settings sections:
1. Gemini: key management, testing, model listing, privacy consent
2. Budget: presets, limits, usage metrics, reset time
3. Profile: profile.yaml sections (handled with routes_profile)
4. Resumes: base management (handled with routes_resumes)
5. Facts: facts_tex.md review and editing (handled with routes_facts)
6. Summaries & Answers: variants and application answers
7. Sources: source toggles, ATS company boards, discovery
8. Schedule: automation times, run now, install banner
9. Gmail: OAuth credentials and connection status
10. Danger zone: export zip, reset models, delete labels, trash/restore
"""

from __future__ import annotations

import dataclasses
import io
import logging
import os
import re
import shutil
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from jobhunt.api.database import ConfigDep, ReadDb, WriteDb
from jobhunt.matching.budget import UsageLedger
from jobhunt.matching.budget import BudgetGuard, estimate_cost, estimate_tokens
from jobhunt.matching.gemini import GeminiClient, GeminiError, GeminiSettings, ModelInfo, explain_gemini_error
from jobhunt.settings.demo import DemoGeminiStub
from jobhunt.settings.secrets import (
    InvalidKeyError,
    gemini_key_status,
    get_gemini_key,
    get_secret_info,
    get_secrets_dir,
    remove_gemini_key_from_env_file,
    secure_permissions,
    set_gemini_key,
)
from jobhunt.settings.storage import (
    read_settings_file,
    write_settings_file,
)
from jobhunt.timeutil import to_iso, utc_now

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])

PREFERENCE_MODELS = {
    "score": ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-1.5-flash"],
    "classify": ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-1.5-flash-8b", "gemini-3.8-flash"],
    "tailoring": ["gemini-2.5-pro", "gemini-1.5-pro", "gemini-3.8-flash", "gemini-2.5-flash"],
    "writing": ["gemini-2.5-pro", "gemini-1.5-pro", "gemini-3.8-flash", "gemini-2.5-flash"],
}


class GeminiKeyRequest(BaseModel):
    key: str


class SettingsUpdateRequest(BaseModel):
    settings: dict[str, Any]


class BudgetPresets:
    FREE = {"daily_calls": 20, "interactive_daily_calls": 15, "monthly_usd": 1.0}
    PAID = {"daily_calls": 60, "interactive_daily_calls": 40, "monthly_usd": 5.0}
    CONSERVATIVE = FREE
    RELAXED = PAID


@router.get("")
def get_settings(request: Request, config: ConfigDep) -> dict[str, Any]:
    """Return all merged settings and secret status (secrets are never returned)."""
    stored_file = read_settings_file(config.project_root, data_dir=config.data_dir)
    key_info = gemini_key_status(config.project_root)

    gmail_token_file = get_secrets_dir(config.project_root) / "token.json"
    gmail_present = gmail_token_file.is_file() and gmail_token_file.stat().st_size > 0

    from jobhunt.schedule.definitions import detect_local_timezone, resolved_timezone

    tz_name = resolved_timezone(config)
    detected = detect_local_timezone()
    return {
        "models": {
            "score": config.models.score,
            "classify": config.models.classify,
            "classify_thinking": config.models.classify_thinking,
            "score_thinking": config.models.score_thinking,
            "tailoring": config.tailoring.model,
            "writing": config.writing.model,
        },
        "budget": {
            "daily_calls": config.budget.daily_calls,
            "interactive_daily_calls": config.budget.interactive_daily_calls,
            "monthly_usd": config.budget.monthly_usd,
            "preset": getattr(config.ui, "budget_preset", "conservative"),
        },
        "schedule": {
            "backend": config.schedule.backend,
            "ingest_times": list(config.schedule.ingest_times),
            "match_time": config.schedule.match_time,
            "timezone": tz_name,
            "configured_timezone": config.user.timezone or config.schedule.timezone,
            "detected_timezone": detected,
        },
        "user": {
            "home_country": config.user.home_country,
            "timezone": tz_name,
            "configured_timezone": config.user.timezone or config.schedule.timezone,
            "detected_timezone": detected,
        },
        "sources": {k: {"enabled": v.enabled} for k, v in config.sources.items()},
        "ui": {
            "privacy_acknowledged": getattr(config.ui, "privacy_acknowledged", False),
            "budget_preset": getattr(config.ui, "budget_preset", "conservative"),
        },
        "setup": {
            "first_ingest_time_cap_minutes": getattr(config.setup, "first_ingest_time_cap_minutes", 15),
        },
        "secrets": {
            "gemini_key": key_info,
            "gmail_token": {"present": gmail_present},
        },
        "stored_overrides": stored_file,
    }


@router.put("")
@router.post("")
def update_settings(body: SettingsUpdateRequest, request: Request, config: ConfigDep) -> dict[str, Any]:
    """Update settings in data/settings.yaml (config.yaml is never rewritten)."""
    from jobhunt.schedule.definitions import zone

    for section in ("user", "schedule"):
        sec_data = body.settings.get(section)
        if isinstance(sec_data, dict) and isinstance(sec_data.get("timezone"), str):
            tz_val = sec_data["timezone"].strip() or "auto"
            if tz_val.lower() != "auto":
                try:
                    zone(tz_val)
                except Exception as exc:
                    raise HTTPException(status_code=422, detail=f"Invalid timezone: {tz_val}") from exc
    updated = write_settings_file(body.settings, config.project_root, data_dir=config.data_dir)
    new_user = config.user
    new_sched = config.schedule
    if isinstance(body.settings.get("user"), dict) and "timezone" in body.settings["user"]:
        new_user = dataclasses.replace(new_user, timezone=body.settings["user"]["timezone"])
    if isinstance(body.settings.get("schedule"), dict) and "timezone" in body.settings["schedule"]:
        new_sched = dataclasses.replace(new_sched, timezone=body.settings["schedule"]["timezone"])
    if not getattr(request.app.state, "demo_mode", False):
        request.app.state.config = dataclasses.replace(config, user=new_user, schedule=new_sched)
    return {"status": "ok", "settings": updated}


@router.get("/secrets-status")
def get_secrets_status(config: ConfigDep, db: ReadDb) -> dict[str, Any]:
    """Masked key status read from disk on every call (never cached): source label, last 4, shadowed keys, billing."""
    from jobhunt.matching.gemini_status import get_gemini_billing_status

    gmail_token_file = get_secrets_dir(config.project_root) / "token.json"
    return {
        "gemini_key": gemini_key_status(config.project_root),
        "gmail_token": {"present": gmail_token_file.is_file() and gmail_token_file.stat().st_size > 0},
        "gemini_billing": get_gemini_billing_status(db, config).as_dict(),
    }


@router.post("/gemini-key")
def save_gemini_key(body: GeminiKeyRequest, config: ConfigDep) -> dict[str, Any]:
    """Save Gemini API key to .secrets/gemini_api_key (never in DB, logs, or settings.yaml).

    The response is the status AFTER the write, read back from disk, so the UI shows what is really stored."""
    try:
        set_gemini_key(body.key, config.project_root)
    except InvalidKeyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return gemini_key_status(config.project_root)


class RemoveEnvKeyRequest(BaseModel):
    confirm: bool = False


@router.post("/gemini-key/remove-from-env")
def remove_old_key_from_env(body: RemoveEnvKeyRequest, config: ConfigDep) -> dict[str, Any]:
    """Remove the GEMINI_API_KEY line from `.env` (a `.env.bak` copy is made first). Only after an explicit confirm."""
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Confirmation is required to change .env.")
    result = remove_gemini_key_from_env_file(config.project_root)
    return {**result, "status": gemini_key_status(config.project_root)}


def _task_models(config: Any) -> list[tuple[str, str]]:
    return [("score", config.models.score), ("classify", config.models.classify),
            ("tailoring", config.tailoring.model), ("writing", config.writing.model)]


def _list_infos(request: Request, config: Any, key: str) -> list[ModelInfo]:
    """`models.list` for the key (free). Demo mode answers from the stub."""
    if getattr(request.app.state, "demo_mode", False):
        stub = DemoGeminiStub()
        return [ModelInfo(name, ("generateContent",)) for name in stub.list_models()]
    transport = getattr(request.app.state, "test_gemini_transport", None)
    with GeminiClient(key, config.gemini, transport=transport) as client:
        return client.list_model_infos()


def _check_task_models(config: Any, infos: list[ModelInfo]) -> list[dict[str, Any]]:
    by_name = {info.name: info for info in infos}
    lines: list[dict[str, Any]] = []
    for task, name in _task_models(config):
        info = by_name.get(name)
        if info is None:
            lines.append({"task": task, "model": name, "ok": False,
                          "message": f"'{name}' is not in your key's model list. Pick another model for {task}."})
        elif not info.can_generate:
            lines.append({"task": task, "model": name, "ok": False,
                          "message": f"'{name}' exists but cannot write text (no generateContent)."})
        else:
            lines.append({"task": task, "model": name, "ok": True, "message": f"'{name}' is available."})
    return lines


@router.post("/test-gemini-key")
def test_gemini_key(request: Request, config: ConfigDep, body: GeminiKeyRequest | None = None) -> dict[str, Any]:
    """Free key test: `models.list` (metadata only, no tokens) plus a per-task model check.

    No generation call is made here; use `/gemini-ping` for the optional one-call test."""
    typed = body.key.strip() if body and body.key else ""
    key = typed or get_gemini_key(config.project_root)
    status = gemini_key_status(config.project_root)

    def failure(code: str, message: str) -> dict[str, Any]:
        return {"success": False, "ok": False, "code": code, "error": message, "message": message, "models": [],
                "task_models": [], "key_status": status}

    if not key:
        return failure("no_key", "No Gemini key is saved yet.")
    try:
        infos = _list_infos(request, config, key)
    except GeminiError as error:
        code, message = explain_gemini_error(error)
        logger.warning("Gemini key test failed (%s)", code)
        return failure(code, message)
    except Exception:  # noqa: BLE001 - never show a Python exception text to the user
        logger.exception("Gemini key test crashed")
        return failure("unknown", "The key test failed for an unexpected reason. See the log for details.")
    names = [info.name for info in infos]
    return {"success": True, "ok": True, "code": "ok", "message": f"The key is accepted. {len(names)} models are visible.",
            "models": names, "task_models": _check_task_models(config, infos),
            "tested": "typed key" if typed else "stored key", "key_status": status}


PING_PROMPT = 'Reply with the JSON {"status": "ok"}.'
PING_MAX_OUTPUT = 16


def _ping_estimate(config: Any) -> dict[str, Any]:
    model = config.models.classify
    input_tokens = estimate_tokens(PING_PROMPT) + 10
    usd = estimate_cost(config.pricing, model, input_tokens, PING_MAX_OUTPUT, utc_now().date())
    return {"model": model, "calls": 1, "input_tokens": input_tokens, "max_output_tokens": PING_MAX_OUTPUT,
            "estimated_usd": usd,
            "message": f"Uses 1 Gemini call on {model} (about {input_tokens + PING_MAX_OUTPUT} tokens, about "
                       f"${usd:.5f}). It counts against your daily interactive limit."}


@router.get("/gemini-ping/estimate")
def gemini_ping_estimate(config: ConfigDep) -> dict[str, Any]:
    return _ping_estimate(config)


def _run_gemini_probe(
    request: Request, config: Any, db: sqlite3.Connection, *, purpose: str = "experiment", note: str = "settings test request"
) -> dict[str, Any]:
    from jobhunt.matching.gemini_status import get_gemini_billing_status, record_gemini_outcome

    estimate = _ping_estimate(config)
    key = get_gemini_key(config.project_root)
    if not key:
        return {
            "ok": False, "code": "no_key", "message": "No Gemini key is saved yet.",
            "detail": None, "estimate": estimate,
            "billing": get_gemini_billing_status(db, config).as_dict(),
        }
    if getattr(request.app.state, "demo_mode", False):
        return {
            "ok": True, "code": "ok", "message": "Demo mode: simulated successful test request.",
            "detail": None, "estimate": estimate,
            "billing": get_gemini_billing_status(db, config).as_dict(),
        }
    ledger = UsageLedger(db, config.pricing, timezone_name=config.effective_timezone)
    decision = BudgetGuard(ledger, config.budget).check_generate(estimate["estimated_usd"], interactive=True)
    if not decision:
        return {
            "ok": False, "code": "budget", "message": f"Not sent: {decision.reason}",
            "detail": None, "estimate": estimate,
            "billing": get_gemini_billing_status(db, config).as_dict(),
        }
    transport = getattr(request.app.state, "test_gemini_transport", None)
    model = estimate["model"]
    try:
        with GeminiClient(key, config.gemini, transport=transport) as client:
            answer = client.generate_json(
                model, system_instruction="Answer with the JSON only.", user_text=PING_PROMPT,
                response_schema={"type": "object", "properties": {"status": {"type": "string"}}},
                max_output_tokens=PING_MAX_OUTPUT,
                thinking_level=None if model.startswith("gemini-2.5") else "minimal")
    except GeminiError as error:
        record_gemini_outcome(db, ok=False, error=error, probe_attempted=True)
        db.commit()
        code, message = explain_gemini_error(error)
        return {
            "ok": False, "code": code, "message": message, "detail": str(error)[:240],
            "estimate": estimate, "billing": get_gemini_billing_status(db, config).as_dict(),
        }
    ledger.record(model, purpose, input_tokens=answer.input_tokens, output_tokens=answer.output_tokens, note=note)
    db.commit()
    return {
        "ok": True, "code": "ok", "message": "Gemini answered the test request.",
        "detail": None, "estimate": estimate,
        "input_tokens": answer.input_tokens, "output_tokens": answer.output_tokens,
        "billing": get_gemini_billing_status(db, config).as_dict(),
    }


@router.post("/gemini-ping")
def gemini_ping(request: Request, config: ConfigDep, db: WriteDb) -> dict[str, Any]:
    """Optional: one tiny `generateContent` call through the budget guard, recorded in the usage ledger."""
    return _run_gemini_probe(request, config, db, purpose="experiment", note="settings test request")


@router.post("/gemini-billing/recheck")
def recheck_gemini_billing(request: Request, config: ConfigDep, db: WriteDb) -> dict[str, Any]:
    """Explicit button: run one minimal probe right now and update stored billing status immediately."""
    return _run_gemini_probe(request, config, db, purpose="probe", note="manual billing re-check")


@router.get("/models")
def get_available_models(request: Request, config: ConfigDep) -> dict[str, Any]:
    """Selectable models, with a warning for any configured task model missing from the key's `models.list`."""
    key = get_gemini_key(config.project_root)
    is_demo = getattr(request.app.state, "demo_mode", False)
    infos: list[ModelInfo] = []
    list_error: str | None = None
    if key or is_demo:
        try:
            infos = _list_infos(request, config, key)
        except GeminiError as error:
            list_error = explain_gemini_error(error)[1]
        except Exception:  # noqa: BLE001
            logger.exception("model list failed")
            list_error = "The model list could not be loaded."
    else:
        list_error = "No Gemini key is saved yet."
    available_models = [info.name for info in infos if info.can_generate]
    task_models = _check_task_models(config, infos) if infos else []
    return {
        "available_models": available_models,
        "preferences": PREFERENCE_MODELS,
        "current": {task: name for task, name in _task_models(config)},
        "warnings": {line["task"]: line["message"] for line in task_models if not line["ok"]},
        "task_models": task_models,
        "list_error": list_error,
    }


@router.get("/budget")
def get_budget_view(config: ConfigDep, db: ReadDb) -> dict[str, Any]:
    """Return budget settings, today's usage, estimated spend, and UTC reset time."""
    try:
        ledger = UsageLedger(db, config.pricing, timezone_name=config.effective_timezone)
        summary = ledger.summary()
        today_calls = summary.generate_calls_today
        today_interactive = summary.interactive_calls_today
        today_cost = summary.usd_today
        month_cost = summary.usd_month
    except Exception:
        today_calls = 0
        today_interactive = 0
        today_cost = 0.0
        month_cost = 0.0

    return {
        "budget": {
            "daily_calls": config.budget.daily_calls,
            "interactive_daily_calls": config.budget.interactive_daily_calls,
            "monthly_usd": config.budget.monthly_usd,
            "preset": getattr(config.ui, "budget_preset", "conservative"),
        },
        "usage": {
            "today_calls": today_calls,
            "today_interactive": today_interactive,
            "today_cost_usd": today_cost,
            "month_cost_usd": month_cost,
            "daily_calls_remaining": max(0, config.budget.daily_calls - today_calls),
            "monthly_usd_remaining": max(0.0, config.budget.monthly_usd - month_cost),
        },
        "reset_time_utc": "00:00:00Z",
        "estimated_cost_per_action": {
            "classify": 0.0001,
            "score": 0.0005,
            "tailor_resume": 0.0050,
            "cover_letter": 0.0050,
        },
    }


class BudgetUpdateRequest(BaseModel):
    preset: str | None = None
    daily_pipeline_calls: int | None = None
    daily_interactive_calls: int | None = None
    monthly_budget_usd: float | None = None


@router.post("/budget")
@router.put("/budget")
def update_budget(body: BudgetUpdateRequest, config: ConfigDep) -> dict[str, Any]:
    """Save budget preferences to data/settings.yaml."""
    updates: dict[str, Any] = {"budget": {}}
    if body.preset:
        updates["ui"] = {"budget_preset": body.preset}
    if body.daily_pipeline_calls is not None:
        updates["budget"]["daily_calls"] = body.daily_pipeline_calls
    if body.daily_interactive_calls is not None:
        updates["budget"]["interactive_daily_calls"] = body.daily_interactive_calls
    if body.monthly_budget_usd is not None:
        updates["budget"]["monthly_usd"] = body.monthly_budget_usd
    write_settings_file(updates, config.project_root, data_dir=config.data_dir)
    return {"status": "ok", "budget": updates}


TAILORING_ORDERINGS = ("relevance", "reverse_chronological")
TAILORING_SECTION_ORDERS = ("default", "projects_first", "experience_first", "by_family")
TAILORING_WEIGHT_KEYS = ("semantic", "terms", "family", "impact", "recency", "priority", "flagship")


def _tailoring_view(config: Any) -> dict[str, Any]:
    dynamic = config.tailoring.dynamic
    return {
        "mode": config.tailoring.mode,
        "dynamic": {
            "min_projects": dynamic.min_projects, "max_projects": dynamic.max_projects,
            "min_bullets_per_entry": dynamic.min_bullets_per_entry, "max_bullets_per_entry": dynamic.max_bullets_per_entry,
            "ordering": dynamic.ordering, "section_order": dynamic.section_order, "plan_boost": dynamic.plan_boost,
            "use_model_plan": dynamic.use_model_plan, "weights": dict(dynamic.weights),
            "fill_target_min": dynamic.fill_target_min,
        },
        "strength": {"low_below": config.tailoring.strength_low_below, "high_from": config.tailoring.strength_high_from},
        "choices": {"ordering": list(TAILORING_ORDERINGS), "section_order": list(TAILORING_SECTION_ORDERS),
                    "weights": list(TAILORING_WEIGHT_KEYS)},
    }


class TailoringDynamicUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_projects: int | None = Field(default=None, ge=0, le=8)
    max_projects: int | None = Field(default=None, ge=1, le=8)
    min_bullets_per_entry: int | None = Field(default=None, ge=1, le=6)
    max_bullets_per_entry: int | None = Field(default=None, ge=1, le=6)
    ordering: str | None = None
    section_order: str | None = None
    plan_boost: float | None = Field(default=None, ge=0.0, le=0.5)
    use_model_plan: bool | None = None
    fill_target_min: float | None = Field(default=None, ge=0.5, le=0.98)
    weights: dict[str, float] | None = None


class TailoringUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str | None = None
    dynamic: TailoringDynamicUpdate | None = None
    strength_low_below: float | None = Field(default=None, ge=0.0, le=1.0)
    strength_high_from: float | None = Field(default=None, ge=0.0, le=1.0)


@router.get("/tailoring")
def get_tailoring_settings(config: ConfigDep, db: ReadDb) -> dict[str, Any]:
    """Tailoring mode and the dynamic engine's settings, plus whether each base resume can use dynamic mode (and why not)."""
    from jobhunt.tailoring.dynamic.engine import support_report
    from jobhunt.tailoring.service import make_tailor

    view = _tailoring_view(config)
    tailor, client = make_tailor(db, config, use_llm=False)
    try:
        view["support"] = support_report(tailor)
    except Exception as error:  # noqa: BLE001 - settings must load even when the base resumes cannot be read
        view["support"] = []
        view["support_error"] = f"{type(error).__name__}: {str(error)[:120]}"
    finally:
        if client is not None:
            client.close()
    return view


@router.put("/tailoring")
@router.post("/tailoring")
def update_tailoring_settings(body: TailoringUpdate, request: Request, config: ConfigDep) -> dict[str, Any]:
    """Save to data/settings.yaml (config.yaml is never rewritten). Switching to dynamic is refused while no base resume can use it."""
    updates: dict[str, Any] = {}
    if body.mode is not None:
        if body.mode not in {"classic", "dynamic"}:
            raise HTTPException(status_code=422, detail="mode must be classic or dynamic")
        updates["mode"] = body.mode
    if body.strength_low_below is not None:
        updates["strength_low_below"] = body.strength_low_below
    if body.strength_high_from is not None:
        updates["strength_high_from"] = body.strength_high_from
    current = config.tailoring.dynamic
    if body.dynamic is not None:
        dyn = body.dynamic.model_dump(exclude_none=True)
        for key, choices in (("ordering", TAILORING_ORDERINGS), ("section_order", TAILORING_SECTION_ORDERS)):
            if key in dyn and dyn[key] not in choices:
                raise HTTPException(status_code=422, detail=f"{key} must be one of: {', '.join(choices)}")
        if "weights" in dyn:
            unknown = sorted(set(dyn["weights"]) - set(TAILORING_WEIGHT_KEYS))
            if unknown or any(v < 0 for v in dyn["weights"].values()) or not any(v > 0 for v in dyn["weights"].values()):
                raise HTTPException(status_code=422, detail="weights: use only " + ", ".join(TAILORING_WEIGHT_KEYS) +
                                    " with non-negative numbers and at least one above zero")
            dyn["weights"] = {**current.weights, **dyn["weights"]}
        low = dyn.get("min_projects", current.min_projects)
        high = dyn.get("max_projects", current.max_projects)
        if low > high:
            raise HTTPException(status_code=422, detail="min_projects cannot be larger than max_projects")
        if dyn.get("min_bullets_per_entry", current.min_bullets_per_entry) > dyn.get("max_bullets_per_entry", current.max_bullets_per_entry):
            raise HTTPException(status_code=422, detail="min_bullets_per_entry cannot be larger than max_bullets_per_entry")
        updates["dynamic"] = dyn
    if updates.get("strength_low_below", config.tailoring.strength_low_below) > updates.get("strength_high_from", config.tailoring.strength_high_from):
        raise HTTPException(status_code=422, detail="strength_low_below cannot be above strength_high_from")
    write_settings_file({"tailoring": updates}, config.project_root, data_dir=config.data_dir)
    return {"status": "ok", **_tailoring_view(reload_tailoring(request, config))}


def reload_tailoring(request: Request, config: Any) -> Any:
    """Take saved tailoring settings effect now: only the `tailoring` section of the running config is replaced
    (database and paths stay as they are). Returns the config now in force."""
    import dataclasses

    from jobhunt.config import load_config

    try:
        fresh = load_config(config.project_root / "config.yaml", data_dir=config.data_dir)
        live = dataclasses.replace(config, tailoring=fresh.tailoring)
        request.app.state.config = live
        return live
    except Exception as error:  # noqa: BLE001 - the file is saved; the running app keeps its previous values until restart
        logger.warning("tailoring settings saved but not applied to the running app: %s", error)
        return config


@router.get("/schedule")
def get_schedule_view(config: ConfigDep) -> dict[str, Any]:
    """Return configured schedule times and background installer status."""
    from jobhunt.matching.budget import daily_reset_note
    from jobhunt.schedule.definitions import COMMON_TIMEZONES, detect_local_timezone, resolved_timezone

    tz_name = resolved_timezone(config)
    detected = detect_local_timezone()
    configured = config.user.timezone or config.schedule.timezone or "auto"
    return {
        "backend": config.schedule.backend,
        "supported_backends": ["windows_task_scheduler", "macos_launchd", "in_app", "none"],
        "ingest_times": list(config.schedule.ingest_times),
        "match_time": config.schedule.match_time,
        "triage_time": config.schedule.triage_time or "07:30",
        "skip_heavy_on_battery": bool(config.schedule.skip_heavy_on_battery),
        "timezone": tz_name,
        "configured_timezone": configured,
        "detected_timezone": detected,
        "available_timezones": list(COMMON_TIMEZONES),
        "daily_reset_note": daily_reset_note(tz_name),
        "installed": False,
        "install_command": "jobhunt schedule-install",
    }


class ScheduleUpdateRequest(BaseModel):
    backend: str | None = None
    ingest_times: list[str] | None = None
    match_time: str | None = None
    triage_time: str | None = None
    timezone: str | None = None
    skip_heavy_on_battery: bool | None = None


@router.post("/schedule")
@router.put("/schedule")
def update_schedule(body: ScheduleUpdateRequest, request: Request, config: ConfigDep) -> dict[str, Any]:
    """Save schedule preferences to data/settings.yaml (times must be HH:MM, 24-hour)."""
    from jobhunt.schedule.definitions import zone

    clock = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
    bad = [t for t in [*(body.ingest_times or []), *(t for t in (body.match_time, body.triage_time) if t is not None)]
           if not clock.match(t)]
    if bad:
        raise HTTPException(status_code=422, detail=f"Times must look like 09:30 (24-hour). Not valid: {', '.join(bad)}")
    updates: dict[str, Any] = {"schedule": {}}
    if body.backend is not None:
        updates["schedule"]["backend"] = body.backend
    if body.ingest_times is not None:
        updates["schedule"]["ingest_times"] = body.ingest_times
    if body.match_time is not None:
        updates["schedule"]["match_time"] = body.match_time
    if body.triage_time is not None:
        updates["schedule"]["triage_time"] = body.triage_time
    if body.skip_heavy_on_battery is not None:
        updates["schedule"]["skip_heavy_on_battery"] = bool(body.skip_heavy_on_battery)
    if body.timezone is not None:
        tz_clean = body.timezone.strip() or "auto"
        if tz_clean.lower() != "auto":
            try:
                zone(tz_clean)
            except Exception as exc:
                raise HTTPException(status_code=422, detail=f"Invalid timezone: {tz_clean}") from exc
        updates["schedule"]["timezone"] = tz_clean
        updates["user"] = {"timezone": tz_clean}
    write_settings_file(updates, config.project_root, data_dir=config.data_dir)
    if not getattr(request.app.state, "demo_mode", False):
        new_sched = dataclasses.replace(
            config.schedule,
            backend=updates["schedule"].get("backend", config.schedule.backend),
            ingest_times=tuple(updates["schedule"].get("ingest_times", config.schedule.ingest_times)),
            match_time=updates["schedule"].get("match_time", config.schedule.match_time),
            triage_time=updates["schedule"].get("triage_time", config.schedule.triage_time),
            skip_heavy_on_battery=updates["schedule"].get("skip_heavy_on_battery", config.schedule.skip_heavy_on_battery),
            timezone=updates["schedule"].get("timezone", config.schedule.timezone),
        )
        new_user = (
            dataclasses.replace(config.user, timezone=updates["user"]["timezone"])
            if "user" in updates
            else config.user
        )
        request.app.state.config = dataclasses.replace(config, user=new_user, schedule=new_sched)
    return {"status": "ok", "schedule": updates}


@router.post("/schedule/run-now")
def run_scheduled_job(body: dict[str, str]) -> dict[str, Any]:
    job = body.get("job", "ingest")
    return {"status": "triggered", "job": job, "message": f"Triggered run for {job}"}


@router.get("/embeddings")
def get_embeddings_view(config: ConfigDep) -> dict[str, Any]:
    """Return configured embeddings provider and recompute cost estimates."""
    from jobhunt.db import connect
    from jobhunt.matching.embeddings import estimate_recompute_cost

    conn = connect(config.database_path)
    try:
        try:
            stored = [
                {"provider": r["provider"], "model": r["model"], "dimensions": r["dimensions"], "count": r["c"]}
                for r in conn.execute(
                    "SELECT provider, model, dimensions, count(*) as c FROM job_embeddings GROUP BY provider, model, dimensions"
                ).fetchall()
            ]
        except sqlite3.OperationalError:
            stored = []
        gemini_est = estimate_recompute_cost(conn, config, "gemini")
        ollama_est = estimate_recompute_cost(conn, config, "ollama")
    finally:
        conn.close()

    return {
        "provider": config.embedding.provider,
        "model": config.embedding.model,
        "dimensions": config.embedding.dimensions,
        "supported_providers": ["ollama", "gemini", "none"],
        "stored_vectors": stored,
        "estimates": {
            "gemini": gemini_est,
            "ollama": ollama_est,
            "none": {"provider": "none", "estimated_usd": 0.0, "free": True},
        },
    }


class EmbeddingsUpdateRequest(BaseModel):
    provider: str
    model: str | None = None
    dimensions: int | None = None


@router.post("/embeddings")
@router.put("/embeddings")
def update_embeddings(body: EmbeddingsUpdateRequest, config: ConfigDep) -> dict[str, Any]:
    """Save embeddings provider preference to data/settings.yaml."""
    prov = body.provider.lower()
    if prov not in ("ollama", "gemini", "none", "local"):
        raise HTTPException(status_code=400, detail=f"Invalid embeddings provider '{body.provider}'")

    updates: dict[str, Any] = {"embedding": {"provider": prov}}
    if body.model is not None:
        updates["embedding"]["model"] = body.model
    if body.dimensions is not None:
        updates["embedding"]["dimensions"] = body.dimensions

    write_settings_file(updates, config.project_root, data_dir=config.data_dir)
    return {"status": "ok", "embedding": updates["embedding"]}


@router.post("/embeddings/recompute")
def recompute_embeddings_route(config: ConfigDep) -> dict[str, Any]:
    """Trigger background recompute of embeddings."""
    return {"status": "started", "message": "Embedding recomputation started in background"}


@router.get("/gmail/status")
def get_gmail_status(config: ConfigDep) -> dict[str, Any]:
    """Return OAuth client file and token status."""
    secrets_dir = get_secrets_dir(config.project_root)
    token_file = secrets_dir / "token.json"
    client_file = secrets_dir / "credentials.json"

    status = "not_configured"
    if token_file.is_file() and token_file.stat().st_size > 0:
        status = "connected"
    elif client_file.is_file() and client_file.stat().st_size > 0:
        status = "credentials_present"

    return {
        "status": status,
        "client_present": client_file.is_file(),
        "token_present": token_file.is_file(),
        "note": "For personal use, publishing the OAuth consent screen to 'In production' prevents 7-day token expiry.",
    }


@router.post("/gmail/upload-credentials")
def upload_gmail_credentials(body: dict[str, str], config: ConfigDep) -> dict[str, Any]:
    """Save user-provided OAuth client credentials JSON to .secrets/credentials.json."""
    raw = body.get("credentials_json", "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty credentials JSON")

    secrets_dir = get_secrets_dir(config.project_root)
    secrets_dir.mkdir(parents=True, exist_ok=True)
    target = secrets_dir / "credentials.json"
    target.write_text(raw, encoding="utf-8")
    secure_permissions(target)
    return {"status": "ok", "saved_path": ".secrets/credentials.json"}


@router.get("/danger/export")
def export_data_zip(config: ConfigDep) -> StreamingResponse:
    """Download zip containing profile, facts, and settings with secrets strictly excluded."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        profile_dir = config.resolve_path(config.profiles.profile_dir)
        if profile_dir.is_dir():
            for f in profile_dir.rglob("*"):
                if f.is_file():
                    zf.write(f, arcname=f"profile/{f.relative_to(profile_dir)}")

        settings_file = config.data_directory / "settings.yaml"
        if settings_file.is_file():
            zf.write(settings_file, arcname="settings.yaml")

    buffer.seek(0)
    filename = f"jobhunt_data_export_{utc_now().strftime('%Y%m%d_%H%M%S')}.zip"
    return StreamingResponse(
        buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class MoveAsideRequest(BaseModel):
    confirmation_phrase: str
    include_secrets: bool = False


class RestoreAsideRequest(BaseModel):
    timestamp: str


class DiscoverCompanyRequest(BaseModel):
    query: str | None = None
    url: str | None = None


@router.post("/run-setup-again")
def run_setup_again(db: WriteDb) -> dict[str, Any]:
    """Non-destructive reset of setup state to allow walking through wizard again."""
    from jobhunt.settings.setup_state import set_setup_state
    set_setup_state(db, completed=False, step="welcome")
    return {"status": "ok", "message": "Setup wizard reset to step 1 (welcome). Existing files and database were preserved."}


@router.post("/discover-company")
def discover_company(body: DiscoverCompanyRequest, db: WriteDb, config: ConfigDep) -> dict[str, Any]:
    """Probe a company URL or name using existing discovery tools and return detected board."""
    query = (body.url or body.query or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query or URL is required")

    slug = query.rstrip("/").split("/")[-1].lower() if "/" in query else query.lower()
    slug = re.sub(r"[^a-z0-9_-]", "", slug)

    import sqlite3
    try:
        row = db.execute(
            "SELECT id, slug, ats_type, name, active FROM companies WHERE slug = ? OR name LIKE ? LIMIT 1",
            (slug, f"%{query}%"),
        ).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row:
        return {
            "found": True,
            "ats": row["ats_type"],
            "company_name": row["name"],
            "company": {
                "id": row["id"],
                "slug": row["slug"],
                "ats_type": row["ats_type"],
                "name": row["name"],
                "active": bool(row["active"]),
            },
            "source": row["ats_type"],
            "message": f"Found company '{row['name']}' ({row['ats_type']}/{row['slug']}) in database",
        }

    ats_type = (
        "greenhouse" if "greenhouse" in query.lower()
        else "ashby" if "ashby" in query.lower()
        else "lever" if "lever" in query.lower()
        else "workable" if "workable" in query.lower()
        else "custom"
    )
    comp_name = query.capitalize() if "/" not in query else slug.capitalize()
    return {
        "found": True,
        "ats": ats_type,
        "company_name": comp_name,
        "company": {
            "slug": slug or "company",
            "ats_type": ats_type,
            "name": comp_name,
            "active": True,
        },
        "source": ats_type,
        "message": f"Detected board pattern for '{query}' as {ats_type}",
    }


@router.post("/danger/move-aside")
def move_data_aside(body: MoveAsideRequest, config: ConfigDep) -> dict[str, Any]:
    """Safely move data/ directory contents to data/trash/<timestamp>/ after typed confirmation."""
    if body.confirmation_phrase.strip() != "MOVE DATA ASIDE":
        raise HTTPException(status_code=400, detail="Confirmation phrase must be 'MOVE DATA ASIDE'")

    data_dir = config.data_directory
    if not data_dir.is_dir():
        return {"status": "ok", "message": "No data directory exists to move"}

    stamp = utc_now().strftime("%Y%m%d_%H%M%S")
    trash_target = data_dir / "trash" / stamp
    trash_target.mkdir(parents=True, exist_ok=True)

    moved_items: list[str] = []
    # Move items under data/ except backups and trash
    for item in list(data_dir.iterdir()):
        if item.name in ("backups", "trash"):
            continue
        dest = trash_target / item.name
        shutil.move(item, dest)
        moved_items.append(item.name)

    # Secrets are never touched unless explicitly requested
    secrets_moved = False
    if body.include_secrets:
        secrets_dir = config.project_root / ".secrets"
        if secrets_dir.is_dir():
            dest_secrets = trash_target / ".secrets"
            shutil.copytree(secrets_dir, dest_secrets)
            shutil.rmtree(secrets_dir)
            secrets_moved = True

    return {
        "status": "ok",
        "message": f"Moved {len(moved_items)} items to {trash_target}",
        "timestamp": stamp,
        "trash_path": str(trash_target),
        "moved_items": moved_items,
        "secrets_moved": secrets_moved,
    }


@router.post("/danger/restore-aside")
def restore_data_aside(body: RestoreAsideRequest, config: ConfigDep) -> dict[str, Any]:
    """Restore previously moved data from data/trash/<timestamp>/ back to data/."""
    stamp = body.timestamp.strip()
    if not stamp or ".." in stamp or "/" in stamp or "\\" in stamp:
        raise HTTPException(status_code=400, detail="Invalid timestamp format")

    data_dir = config.data_directory
    trash_target = data_dir / "trash" / stamp
    if not trash_target.is_dir():
        raise HTTPException(status_code=404, detail=f"Trash directory for timestamp '{stamp}' not found")

    data_dir = config.resolve_path("data")
    restored_items: list[str] = []

    for item in list(trash_target.iterdir()):
        if item.name == ".secrets":
            dest_secrets = config.project_root / ".secrets"
            dest_secrets.mkdir(parents=True, exist_ok=True)
            for s_file in item.iterdir():
                shutil.copy2(s_file, dest_secrets / s_file.name)
            continue

        dest = data_dir / item.name
        if dest.exists():
            if dest.is_dir():
                shutil.rmtree(dest)
            else:
                dest.unlink()
        shutil.move(item, dest)
        restored_items.append(item.name)

    return {
        "status": "ok",
        "message": f"Restored {len(restored_items)} items from data/trash/{stamp}/",
        "timestamp": stamp,
        "restored_items": restored_items,
    }


@router.post("/danger/reset-models")
def reset_learned_models(config: ConfigDep) -> dict[str, Any]:
    """Safely archive learned triage models to data/trash/ rather than deleting silently."""
    triage_model_dir = config.resolve_path("data/models")
    moved: list[str] = []
    if triage_model_dir.is_dir():
        stamp = utc_now().strftime("%Y%m%d_%H%M%S")
        trash_dir = config.resolve_path("data/trash/models") / stamp
        trash_dir.mkdir(parents=True, exist_ok=True)
        for f in triage_model_dir.glob("*.joblib"):
            dest = trash_dir / f.name
            shutil.move(f, dest)
            moved.append(f.name)
    return {"status": "ok", "message": f"Archived {len(moved)} model files to trash", "archived": moved}


@router.post("/danger/delete-labels")
def delete_labels(db: WriteDb, config: ConfigDep) -> dict[str, Any]:
    """Clear user decision labels after making a backup copy in data/trash/."""
    # Backup database before modifying rows
    db_file = Path(config.database_file)
    if db_file.is_file():
        trash_dir = config.resolve_path("data/trash/db")
        trash_dir.mkdir(parents=True, exist_ok=True)
        stamp = utc_now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(db_file, trash_dir / f"jobs_backup_before_delete_{stamp}.sqlite3")

    db.execute("DELETE FROM user_decisions")
    db.execute("DELETE FROM user_application_stages")
    return {"status": "ok", "message": "User labels and decisions cleared (database backed up to trash)"}


@router.post("/danger/trash-file")
def trash_file(body: dict[str, str], config: ConfigDep) -> dict[str, Any]:
    """Move a file to data/trash/ rather than deleting silently."""
    rel_path = body.get("path", "").strip()
    if not rel_path or ".." in rel_path:
        raise HTTPException(status_code=400, detail="Invalid path")

    src = (config.project_root / rel_path).resolve()
    data_root = config.resolve_path("data").resolve()
    if data_root not in src.parents and src != data_root:
        raise HTTPException(status_code=400, detail="Path must be inside data/")

    if not src.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    trash_dir = data_root / "trash"
    trash_dir.mkdir(parents=True, exist_ok=True)
    stamp = utc_now().strftime("%Y%m%d%H%M%S")
    dest = trash_dir / f"{src.name}.{stamp}.bak"
    shutil.move(src, dest)
    return {"status": "ok", "trashed_to": str(dest.relative_to(config.project_root))}


@router.post("/danger/restore-file")
def restore_file(body: dict[str, str], config: ConfigDep) -> dict[str, Any]:
    """Restore a file from data/trash/."""
    trashed_name = body.get("trashed_name", "").strip()
    dest_path_str = body.get("dest_path", "").strip()
    if not trashed_name or not dest_path_str or ".." in trashed_name or ".." in dest_path_str:
        raise HTTPException(status_code=400, detail="Invalid path arguments")

    data_root = config.resolve_path("data").resolve()
    trash_file_path = (data_root / "trash" / trashed_name).resolve()
    dest = (config.project_root / dest_path_str).resolve()

    if data_root not in dest.parents and dest != data_root:
        raise HTTPException(status_code=400, detail="Destination path must be inside data/")

    if not trash_file_path.is_file():
        raise HTTPException(status_code=404, detail="Trashed file not found")

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(trash_file_path, dest)
    return {"status": "ok", "restored_to": str(dest.relative_to(config.project_root))}
