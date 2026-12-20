"""Brief v24 Part E tests: new-profile battery default, Adzuna disabled without keys, schedule toggle API."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from fastapi.testclient import TestClient

from jobhunt.api.app import create_app
from jobhunt.config import Config, SourceSettings
from jobhunt.db import apply_migrations, connect
from jobhunt.settings.storage import read_settings_file


def test_fresh_profile_wizard_sets_battery_skip_and_disables_adzuna_without_keys(
    config: Config, tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    db_path = tmp_path / "fresh.sqlite3"
    migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
    conn = connect(db_path)
    apply_migrations(conn, migrations_dir)
    conn.close()

    cfg = dataclasses.replace(
        config,
        database_path=str(db_path),
        migrations_dir=str(migrations_dir),
        data_dir=tmp_path,
        project_root=tmp_path,
        sources={**config.sources, "adzuna": SourceSettings(enabled=True)},
    )
    app = create_app(cfg, extra_allowed_hosts=("testserver",))
    with TestClient(app) as client:
        headers = {"X-Jobhunt-Token": app.state.csrf_token}
        resp = client.post("/api/setup/complete", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["completed"] is True

        saved = read_settings_file(tmp_path, data_dir=tmp_path)
        assert saved["schedule"]["skip_heavy_on_battery"] is True
        assert saved["sources"]["adzuna"]["enabled"] is False
        assert app.state.config.schedule.skip_heavy_on_battery is True
        assert app.state.config.sources["adzuna"].enabled is False


def test_schedule_api_exposes_and_updates_skip_heavy_on_battery(
    config: Config, tmp_path: Path,
) -> None:
    db_path = tmp_path / "sched.sqlite3"
    migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
    conn = connect(db_path)
    apply_migrations(conn, migrations_dir)
    conn.close()

    cfg = dataclasses.replace(
        config,
        database_path=str(db_path),
        migrations_dir=str(migrations_dir),
        data_dir=tmp_path,
        project_root=tmp_path,
    )
    app = create_app(cfg, extra_allowed_hosts=("testserver",))
    with TestClient(app) as client:
        headers = {"X-Jobhunt-Token": app.state.csrf_token}
        initial = client.get("/api/settings/schedule").json()
        assert initial["skip_heavy_on_battery"] is False

        upd = client.post(
            "/api/settings/schedule",
            json={"skip_heavy_on_battery": True},
            headers=headers,
        )
        assert upd.status_code == 200
        assert client.get("/api/settings/schedule").json()["skip_heavy_on_battery"] is True


def test_config_local_example_ships_safe_laptop_defaults() -> None:
    example = Path(__file__).resolve().parents[1] / "config.local.example.yaml"
    text = example.read_text(encoding="utf-8")
    assert "skip_heavy_on_battery: true" in text
    assert "adzuna:" in text and "enabled: false" in text
