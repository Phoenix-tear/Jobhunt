"""Running build identity and stale-process detection (Brief v24 Part A).

Compares the git commit captured when the server process started against the commit currently on disk.
Never crashes when git is unavailable or the server is not running.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobhunt import __version__


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_git_commit(project_root: Path | None = None) -> str | None:
    """Return short HEAD commit SHA from git, or None if unavailable."""
    cmd = ["git"]
    if project_root is not None:
        cmd.extend(["-C", str(project_root)])
    cmd.extend(["rev-parse", "--short", "HEAD"])
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode == 0:
            sha = res.stdout.strip()
            return sha or None
    except Exception:  # noqa: BLE001 - best-effort diagnostic only
        pass
    return None


def restart_instructions() -> str:
    if os.name == "nt":
        return "Press Ctrl+C in the server terminal (or stop the python.exe running `jobhunt serve`), then run: .\\scripts\\start.ps1"
    return "Press Ctrl+C in the server terminal (or stop `jobhunt serve`), then run: ./scripts/start.sh"


# Captured once when this module is imported by the running process.
PROCESS_STARTED_AT: str = _utc_now_iso()
RUNNING_COMMIT: str | None = read_git_commit(Path(__file__).resolve().parents[2])
RUNNING_VERSION: str = __version__


@dataclass(frozen=True)
class BuildInfo:
    running_commit: str | None
    disk_commit: str | None
    version: str
    started_at: str
    stale: bool
    message: str
    restart_hint: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def get_build_info(
    project_root: Path,
    *,
    running_commit: str | None = RUNNING_COMMIT,
    version: str = RUNNING_VERSION,
    started_at: str = PROCESS_STARTED_AT,
    read_disk_commit: Callable[[Path], str | None] = read_git_commit,
) -> BuildInfo:
    """Compare the running process's commit against the current HEAD on disk."""
    disk = read_disk_commit(project_root)
    stale = bool(running_commit and disk and running_commit != disk)
    hint = restart_instructions()
    if stale:
        message = (
            f"The app is running old code: restart it "
            f"(running {running_commit}, on disk {disk}; started {started_at}). {hint}"
        )
    else:
        message = (
            f"Running {version} ({running_commit or 'unknown commit'}), "
            f"on disk {disk or 'unknown'}, started {started_at}."
        )
    return BuildInfo(
        running_commit=running_commit,
        disk_commit=disk,
        version=version,
        started_at=started_at,
        stale=stale,
        message=message,
        restart_hint=hint,
    )


def check_live_server_build(
    project_root: Path,
    *,
    ports: tuple[int, ...] = (8000, 8001, 8002),
    fetch_health: Callable[[str], dict[str, Any] | None] | None = None,
    read_disk_commit: Callable[[Path], str | None] = read_git_commit,
) -> tuple[bool, str | None]:
    """Query a local running `jobhunt serve` instance (if any) and detect if it runs older code than disk.

    Returns `(is_stale, message)`. If no server responds, returns `(False, None)`.
    """
    disk = read_disk_commit(project_root)
    if not disk:
        return False, None

    def _default_fetch(url: str) -> dict[str, Any] | None:
        import json
        import urllib.request

        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001 - server may not be running
            return None
        return None

    fetcher = fetch_health or _default_fetch
    for port in ports:
        data = fetcher(f"http://127.0.0.1:{port}/api/health")
        if not data:
            continue
        build = data.get("build")
        if isinstance(build, dict):
            running = build.get("running_commit")
            if running and running != disk:
                hint = restart_instructions()
                return True, (
                    f"The app is running old code on port {port}: restart it "
                    f"(running {running}, on disk {disk}). {hint}"
                )
            return False, None
        # Server answered /api/health without a `build` field -> pre-v24 stale process!
        hint = restart_instructions()
        return True, (
            f"The app is running old code on port {port} (pre-v24 server without build info; on disk {disk}): "
            f"restart it. {hint}"
        )
    return False, None


__all__ = [
    "BuildInfo",
    "PROCESS_STARTED_AT",
    "RUNNING_COMMIT",
    "RUNNING_VERSION",
    "check_live_server_build",
    "get_build_info",
    "read_git_commit",
    "restart_instructions",
]
