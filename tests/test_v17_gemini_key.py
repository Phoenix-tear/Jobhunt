"""v17: the Gemini key survives save -> refresh -> restart, one precedence everywhere, a working key test.

Regression for: the Settings page asked `GET /api/settings/secrets-status` (a route that did not exist, so after a
refresh the page showed "Not configured"), `GeminiClient.list_models` did not exist ("Test Stored Key" crashed), and
a key left in `.env` / the environment shadowed the key saved in Settings for the CLI and scheduled tasks.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.config import Config
from jobhunt.db import apply_migrations, connect
from jobhunt.envfile import load_secrets
from jobhunt.matching.gemini import GeminiClient, GeminiSettings, explain_gemini_error
from jobhunt.settings.secrets import (
    gemini_key_status,
    remove_gemini_key_from_env_file,
    resolve_gemini_key,
    set_gemini_key,
)

NEW_KEY = "AIzaSy" + "NEWkeyNEWkeyNEWkeyNEWkeyNEWkey1111"
OLD_KEY = "AIzaSy" + "OLDkeyOLDkeyOLDkeyOLDkeyOLDkey2222"


@pytest.fixture()
def project(config: Config, tmp_path: Path) -> Config:
    root = tmp_path / "project"
    root.mkdir()
    custom = dataclasses.replace(config, project_root=root, data_dir=root / "data",
                                 migrations_dir=str(config.migrations_directory), database_path="data/jobhunt.sqlite3")
    custom.database_file.parent.mkdir(parents=True)
    connection = connect(custom.database_file)
    apply_migrations(connection, custom.migrations_directory)
    connection.close()
    return custom


def make_client(config: Config, handler=None) -> TestClient:
    """A brand-new app (= a restarted server) and a new HTTP client (= a refreshed page)."""
    app = create_app(config, extra_allowed_hosts=("testserver",))
    if handler is not None:
        app.state.test_gemini_transport = httpx.MockTransport(handler)
    client = TestClient(app)
    client.headers["x-jobhunt-token"] = app.state.csrf_token
    return client


@pytest.fixture(autouse=True)
def no_ambient_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def models_handler(models: list[dict], status: int = 200, error: dict | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"]             # the key is in a header...
        assert "key=" not in str(request.url)                # ...never in the URL
        if status != 200:
            return httpx.Response(status, json={"error": error or {"status": "X", "message": "m"}})
        token = request.url.params.get("pageToken")
        if request.url.path.endswith("/models") and not token and len(models) > 1:
            return httpx.Response(200, json={"models": models[:1], "nextPageToken": "page2"})
        return httpx.Response(200, json={"models": models[1:] if token else models})
    return handler


def model(name: str, methods: tuple[str, ...] = ("generateContent",)) -> dict:
    return {"name": f"models/{name}", "supportedGenerationMethods": list(methods)}


# --- save / refresh / restart -------------------------------------------------------------------------------------


def test_saved_key_is_still_reported_after_refresh_and_restart(project: Config) -> None:
    first = make_client(project)
    saved = first.post("/api/settings/gemini-key", json={"key": NEW_KEY})
    assert saved.status_code == 200
    assert saved.json()["present"] is True and saved.json()["last4"].endswith("1111")
    assert NEW_KEY not in saved.text

    refreshed = make_client(project)                                  # new app + new client
    status = refreshed.get("/api/settings/secrets-status")
    assert status.status_code == 200, "the page's status route must exist"
    body = status.json()["gemini_key"]
    assert body["present"] and body["source"] == "saved in Settings" and body["last4"].endswith("1111")
    assert NEW_KEY not in status.text
    assert refreshed.get("/api/settings").json()["secrets"]["gemini_key"]["last4"].endswith("1111")
    assert (project.project_root / ".secrets" / "gemini_api_key").read_text(encoding="utf-8") == NEW_KEY


def test_invalid_pasted_key_is_rejected_and_the_old_one_kept(project: Config) -> None:
    client = make_client(project)
    client.post("/api/settings/gemini-key", json={"key": NEW_KEY})
    bad = client.post("/api/settings/gemini-key", json={"key": "has spaces inside it"})
    assert bad.status_code == 422
    assert gemini_key_status(project.project_root)["last4"].endswith("1111")


def test_pasted_quotes_and_newline_are_stripped(project: Config) -> None:
    set_gemini_key(f'"{NEW_KEY}"\r\n', project.project_root)
    assert resolve_gemini_key(project.project_root, {}).key == NEW_KEY


# --- one precedence for the server, the CLI and scheduled tasks --------------------------------------------------


def test_saved_key_beats_env_file_and_environment(project: Config) -> None:
    root = project.project_root
    (root / ".env").write_text(f"OTHER=1\nGEMINI_API_KEY={OLD_KEY}\n", encoding="utf-8")
    set_gemini_key(NEW_KEY, root)
    env = {"GEMINI_API_KEY": "AIzaSy" + "ENVkeyENVkeyENVkeyENVkeyENVkey3333"}

    resolved = resolve_gemini_key(root, env)
    assert resolved.key == NEW_KEY and resolved.source == "saved in Settings"
    assert load_secrets(root, env)["GEMINI_API_KEY"] == NEW_KEY          # what the CLI / scheduled task reads

    status = gemini_key_status(root, env)
    assert [(s["source"], s["last4"][-4:]) for s in status["shadowed_keys"]] == [
        ("environment variable", "3333"), (".env", "2222")]
    assert NEW_KEY not in json.dumps(status) and OLD_KEY not in json.dumps(status)


def test_same_key_in_two_places_is_not_a_shadow_warning(project: Config) -> None:
    root = project.project_root
    (root / ".env").write_text(f"GEMINI_API_KEY={NEW_KEY}\n", encoding="utf-8")
    set_gemini_key(NEW_KEY, root)
    assert gemini_key_status(root, {})["shadowed_keys"] == []


def test_without_a_saved_key_the_old_order_still_works(project: Config) -> None:
    root = project.project_root
    (root / ".env").write_text(f"GEMINI_API_KEY={OLD_KEY}\n", encoding="utf-8")
    assert resolve_gemini_key(root, {}).source == ".env"
    assert resolve_gemini_key(root, {"GEMINI_API_KEY": NEW_KEY}).source == "environment variable"


def test_remove_old_key_from_env_needs_confirmation_and_makes_a_backup(project: Config) -> None:
    root = project.project_root
    original = f"# comment\nOTHER=keep\nGEMINI_API_KEY={OLD_KEY}\nLAST=1\n"
    (root / ".env").write_text(original, encoding="utf-8")
    client = make_client(project)

    assert client.post("/api/settings/gemini-key/remove-from-env", json={"confirm": False}).status_code == 400
    assert (root / ".env").read_text(encoding="utf-8") == original            # untouched without the click

    done = client.post("/api/settings/gemini-key/remove-from-env", json={"confirm": True})
    assert done.status_code == 200 and done.json()["removed"] is True
    assert (root / ".env.bak").read_text(encoding="utf-8") == original
    assert (root / ".env").read_text(encoding="utf-8") == "# comment\nOTHER=keep\nLAST=1\n"
    assert remove_gemini_key_from_env_file(root)["removed"] is False


# --- the key test --------------------------------------------------------------------------------------------------


def test_client_has_list_models_with_pagination_and_header_auth() -> None:
    handler = models_handler([model("gemini-a"), model("gemini-b"), model("text-embedding", ("embedContent",))])
    with GeminiClient(NEW_KEY, GeminiSettings(), transport=httpx.MockTransport(handler)) as client:
        assert client.list_models() == ["gemini-a", "gemini-b", "text-embedding"]
        assert [i.name for i in client.list_model_infos() if i.can_generate] == ["gemini-a", "gemini-b"]


def test_test_stored_key_checks_every_task_model(project: Config) -> None:
    set_gemini_key(NEW_KEY, project.project_root)
    available = [model(project.models.score), model(project.models.classify), model(project.tailoring.model, ("embedContent",))]
    client = make_client(project, models_handler(available))
    result = client.post("/api/settings/test-gemini-key", json={"key": ""}).json()
    assert result["success"] is True and result["tested"] == "stored key"
    by_task = {line["task"]: line for line in result["task_models"]}
    assert by_task["score"]["ok"] and by_task["classify"]["ok"]
    assert not by_task["tailoring"]["ok"] and "cannot write text" in by_task["tailoring"]["message"]
    assert not by_task["writing"]["ok"] and project.writing.model in by_task["writing"]["message"]


@pytest.mark.parametrize(("status", "error", "code", "words"), [
    (400, {"status": "INVALID_ARGUMENT", "message": "API key not valid. Please pass a valid API key."}, "bad_request", "rejected"),
    (401, {"status": "UNAUTHENTICATED", "message": "API key not valid"}, "invalid_key", "rejected this key"),
    (403, {"status": "PERMISSION_DENIED", "message": "denied"}, "no_permission", "not allowed"),
    (402, {"status": "RESOURCE_EXHAUSTED", "message": "Your prepayment credits are depleted."}, "billing", "no prepaid credit"),
    (404, {"status": "NOT_FOUND", "message": "gone"}, "model_not_found", "does not exist"),
])
def test_failures_are_explained_in_plain_language(project: Config, status: int, error: dict, code: str, words: str) -> None:
    set_gemini_key(NEW_KEY, project.project_root)
    client = make_client(project, models_handler([], status=status, error=error))
    result = client.post("/api/settings/test-gemini-key", json={"key": ""}).json()
    assert result["success"] is False
    assert result["code"] == code or (status == 400 and result["code"] in {"bad_request", "invalid_key"})
    assert "Traceback" not in result["error"] and "Error(" not in result["error"] and "AttributeError" not in result["error"]
    assert NEW_KEY not in json.dumps(result)


def test_network_failure_is_explained(project: Config) -> None:
    set_gemini_key(NEW_KEY, project.project_root)

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    client = make_client(project, boom)
    app_settings = dataclasses.replace(project.gemini, max_retries=0)
    client.app.state.config = dataclasses.replace(project, gemini=app_settings)
    result = client.post("/api/settings/test-gemini-key", json={"key": ""}).json()
    assert result["success"] is False and result["code"] in {"network", "unknown"}


def test_explain_error_has_no_python_text() -> None:
    from jobhunt.matching.gemini import GeminiBadRequest

    code, text = explain_gemini_error(GeminiBadRequest("models/x: HTTP 402 RESOURCE_EXHAUSTED: Your prepayment credits ar", status=402))
    assert code == "billing" and "credit" in text


def test_models_route_reports_a_missing_configured_model(project: Config) -> None:
    set_gemini_key(NEW_KEY, project.project_root)
    client = make_client(project, models_handler([model(project.models.score)]))
    body = client.get("/api/settings/models").json()
    assert project.models.score in body["available_models"]
    assert "classify" in body["warnings"] and project.models.classify in body["warnings"]["classify"]


# --- the optional one-call test ---------------------------------------------------------------------------------


def test_ping_estimate_then_one_call_through_the_budget_guard(project: Config) -> None:
    set_gemini_key(NEW_KEY, project.project_root)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{\"status\":\"ok\"}"}]}}],
                                         "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4}})

    client = make_client(project, handler)
    estimate = client.get("/api/settings/gemini-ping/estimate").json()
    assert estimate["calls"] == 1 and estimate["input_tokens"] > 0 and "1 Gemini call" in estimate["message"]
    sent = client.post("/api/settings/gemini-ping").json()
    assert sent["ok"] is True and len(calls) == 1
    connection = connect(project.database_file)
    try:
        rows = connection.execute("SELECT purpose, calls FROM llm_usage").fetchall()
    finally:
        connection.close()
    assert [(r["purpose"], r["calls"]) for r in rows] == [("experiment", 1)]


def test_ping_is_blocked_by_the_interactive_budget(project: Config) -> None:
    set_gemini_key(NEW_KEY, project.project_root)
    blocked_config = dataclasses.replace(project, budget=dataclasses.replace(project.budget, interactive_daily_calls=0))
    calls: list[str] = []
    client = make_client(blocked_config, lambda request: calls.append("x") or httpx.Response(500))
    result = client.post("/api/settings/gemini-ping").json()
    assert result["ok"] is False and result["code"] == "budget" and calls == []


# --- the frontend/backend contract ------------------------------------------------------------------------------


def test_every_route_the_frontend_calls_exists() -> None:
    import importlib.util

    script = Path(__file__).resolve().parent.parent / "scripts" / "contract_check.py"
    spec = importlib.util.spec_from_file_location("contract_check", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls, routes = module.frontend_calls(), module.backend_routes()
    missing = sorted(key for key in calls if key not in routes)
    assert missing == [], f"frontend calls routes that do not exist: {missing}"
