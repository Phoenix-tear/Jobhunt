"""Secure storage and masking for secrets (Brief v12).

Secrets (Gemini key, Gmail tokens/OAuth JSON) live under `.secrets/` with owner-only
permissions (Windows ACL via icacls, chmod 600 on POSIX).
Secrets are never written to data/settings.yaml, the database, logs, or browser storage.
The API only ever returns `{present: true, last4: "…1234"}`.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

GEMINI_KEY_FILENAME = "gemini_api_key"
_API_KEY_REGEX = re.compile(r"AIza[0-9A-Za-z\-_]{35}")


def get_secrets_dir(project_root: Path | None = None) -> Path:
    root = project_root or Path.cwd()
    return root / ".secrets"


def secure_permissions(path: Path) -> None:
    """Enforce owner-only permissions on a directory or file where supported."""
    try:
        if os.name == "nt":
            username = os.environ.get("USERNAME")
            if username:
                perm = f"{username}:(OI)(CI)F" if path.is_dir() else f"{username}:F"
                subprocess.run(
                    ["icacls", str(path), "/inheritance:r", "/grant:r", perm],
                    capture_output=True,
                    check=False,
                )
        else:
            if path.is_dir():
                os.chmod(path, 0o700)
            elif path.is_file():
                os.chmod(path, 0o600)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not set strict file permissions on %s: %s", path, exc)


from dataclasses import dataclass


SOURCE_SAVED = "saved"
SOURCE_ENVIRONMENT = "environment"
SOURCE_DOTENV = "dotenv"
SOURCE_LOCAL_CONFIG = "local_config"
SOURCE_TRACKED_CONFIG = "tracked_config"

# Human labels shown in the UI, the doctor and reports (never contain a key).
SOURCE_LABELS: dict[str, str] = {
    SOURCE_SAVED: "saved in Settings",
    SOURCE_ENVIRONMENT: "environment variable",
    SOURCE_DOTENV: ".env",
    SOURCE_LOCAL_CONFIG: "config.local.yaml",
    SOURCE_TRACKED_CONFIG: "config.yaml",
}


@dataclass(frozen=True)
class ResolvedSecret:
    key: str
    source: str
    source_path: Path | None = None
    is_safe: bool = True
    warning: str | None = None
    source_id: str = ""


@dataclass(frozen=True)
class KeyCandidate:
    """One place a Gemini key was found. `key` is the secret: never serialise this object."""

    source_id: str
    label: str
    key: str
    path: Path | None = None
    is_safe: bool = True


def clean_key(raw: str) -> str:
    """Trim whitespace, a BOM and one pair of surrounding quotes (a pasted key often has them)."""
    value = raw.replace("﻿", "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    return value


def gather_gemini_keys(project_root: Path | None = None, environ: Mapping[str, str] | None = None) -> list[KeyCandidate]:
    """Every Gemini key found, in PRECEDENCE order (first wins).

    1. `.secrets/gemini_api_key`: the key saved through Settings. It is the most deliberate action and wins,
       so an older key left in `.env` or in a shell variable can never shadow a fresh save.
    2. environment variable GEMINI_API_KEY
    3. `.env` (GEMINI_API_KEY=...)
    4. `config.local.yaml` (gemini.api_key)
    5. `config.yaml` (gemini.api_key): a tracked file, flagged unsafe.
    """
    root = project_root or Path.cwd()
    env = os.environ if environ is None else environ
    found: list[KeyCandidate] = []

    key_file = get_secrets_dir(root) / GEMINI_KEY_FILENAME
    if key_file.is_file():
        try:
            content = clean_key(key_file.read_text(encoding="utf-8"))
        except OSError:
            content = ""
        if content:
            found.append(KeyCandidate(SOURCE_SAVED, SOURCE_LABELS[SOURCE_SAVED], content, key_file))

    env_val = clean_key(env.get("GEMINI_API_KEY", ""))
    if env_val:
        found.append(KeyCandidate(SOURCE_ENVIRONMENT, SOURCE_LABELS[SOURCE_ENVIRONMENT], env_val))

    env_path = root / ".env"
    if env_path.is_file():
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].lstrip()
                name, _sep, value = line.partition("=")
                if name.strip() == "GEMINI_API_KEY":
                    value = value.strip()
                    if not (len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'"):
                        value = value.split(" #", 1)[0].rstrip()
                    value = clean_key(value)
                    if value:
                        found.append(KeyCandidate(SOURCE_DOTENV, SOURCE_LABELS[SOURCE_DOTENV], value, env_path))
                        break
        except OSError:
            pass

    for source_id, filename, safe in ((SOURCE_LOCAL_CONFIG, "config.local.yaml", True),
                                      (SOURCE_TRACKED_CONFIG, "config.yaml", False)):
        path = root / filename
        if not path.is_file():
            continue
        try:
            import yaml

            parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - an unreadable config file must not break key lookup
            continue
        section = parsed.get("gemini", {}) if isinstance(parsed, dict) else {}
        value = clean_key(str(section.get("api_key", ""))) if isinstance(section, dict) and section.get("api_key") else ""
        if value and not value.startswith("${"):
            found.append(KeyCandidate(source_id, SOURCE_LABELS[source_id], value, path, is_safe=safe))
    return found


def resolve_gemini_key(project_root: Path | None = None, environ: Mapping[str, str] | None = None) -> ResolvedSecret:
    """The one Gemini key every part of the app uses (web server, CLI, scheduled tasks, doctor).

    See `gather_gemini_keys` for the precedence. Returns the key, a label for where it came from (never the
    value), and an `is_safe` flag (False for the tracked `config.yaml`).
    """
    found = gather_gemini_keys(project_root, environ)
    if not found:
        return ResolvedSecret(key="", source="none", source_path=None, is_safe=True)
    first = found[0]
    warning = None if first.is_safe else "Gemini API key found in tracked file config.yaml! Move it to .secrets/ or .env."
    return ResolvedSecret(key=first.key, source=first.label, source_path=first.path, is_safe=first.is_safe,
                          warning=warning, source_id=first.source_id)


def gemini_key_status(project_root: Path | None = None, environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Masked status for the UI: present, source label, last4, mtime and `shadowed_keys: [{source, source_id, last4}]`.

    `shadowed_keys` lists a lower-priority key that DIFFERS from the winning one (the same key repeated in two
    places is not a problem and is not listed). Only labels and the last 4 characters are ever returned.
    """
    found = gather_gemini_keys(project_root, environ)
    if not found:
        return {"present": False, "source": "none", "source_id": "none", "last4": "", "mtime": None,
                "shadowed_keys": [], "is_safe": True}
    winner = found[0]
    mtime = None
    if winner.path is not None:
        try:
            mtime = datetime.fromtimestamp(winner.path.stat().st_mtime, tz=timezone.utc).isoformat()
        except OSError:
            mtime = None
    shadowed = [{"source": c.label, "source_id": c.source_id, "last4": get_secret_info(c.key)["last4"]}
                for c in found[1:] if c.key != winner.key]
    return {"present": True, "source": winner.label, "source_id": winner.source_id,
            "last4": get_secret_info(winner.key)["last4"], "mtime": mtime, "shadowed_keys": shadowed,
            "is_safe": winner.is_safe}


def get_gemini_key(project_root: Path | None = None) -> str:
    """Read Gemini API key from the single canonical resolution hierarchy."""
    return resolve_gemini_key(project_root).key


class InvalidKeyError(ValueError):
    """The text the user pasted cannot be a Gemini key (spaces inside, absurd length)."""


def set_gemini_key(key: str, project_root: Path | None = None) -> None:
    """Write the Gemini API key to `.secrets/gemini_api_key` (atomic replace, owner-only permissions).

    An empty string removes the saved key. The file is written to a temporary name first and renamed, so a crash
    never leaves a half-written key; permissions are tightened on the temporary file before the rename.
    """
    secrets_dir = get_secrets_dir(project_root)
    secrets_dir.mkdir(parents=True, exist_ok=True)
    secure_permissions(secrets_dir)

    key_file = secrets_dir / GEMINI_KEY_FILENAME
    stripped = clean_key(key)
    if not stripped:
        if key_file.is_file():
            key_file.unlink()
        return
    if re.search(r"\s", stripped) or not 8 <= len(stripped) <= 200:
        raise InvalidKeyError("That does not look like a Gemini API key (it should be one line without spaces).")

    temporary = key_file.with_name(GEMINI_KEY_FILENAME + ".tmp")
    temporary.write_text(stripped, encoding="utf-8")
    secure_permissions(temporary)
    os.replace(temporary, key_file)
    register_secret(stripped)


def remove_gemini_key_from_env_file(project_root: Path | None = None) -> dict[str, Any]:
    """Delete the GEMINI_API_KEY line from `.env` after copying the file to `.env.bak`. Called only by an explicit click."""
    env_path = (project_root or Path.cwd()) / ".env"
    if not env_path.is_file():
        return {"removed": False, "backup": None}
    original = env_path.read_text(encoding="utf-8")
    kept: list[str] = []
    removed = False
    for raw_line in original.splitlines(keepends=True):
        stripped = raw_line.strip()
        if stripped.startswith("export "):
            stripped = stripped[len("export "):].lstrip()
        if not stripped.startswith("#") and stripped.partition("=")[0].strip() == "GEMINI_API_KEY":
            removed = True
            continue
        kept.append(raw_line)
    if not removed:
        return {"removed": False, "backup": None}
    backup = env_path.with_name(".env.bak")
    backup.write_text(original, encoding="utf-8")
    secure_permissions(backup)
    env_path.write_text("".join(kept), encoding="utf-8")
    return {"removed": True, "backup": backup.name}


def get_secret_info(key: str | None) -> dict[str, Any]:
    """Return safe public representation of a secret: {present: bool, last4: str}."""
    if not key or not key.strip():
        return {"present": False, "last4": ""}
    k = key.strip()
    last4 = f"…{k[-4:]}" if len(k) >= 4 else "…"
    return {"present": True, "last4": last4}


_KNOWN_SECRETS: set[str] = set()


def register_secret(secret: str) -> None:
    """Register a secret for log masking."""
    s = secret.strip()
    if s and len(s) >= 4:
        _KNOWN_SECRETS.add(s)


def mask_secret_text(text: str) -> str:
    """Replace known secrets and Google API key patterns with masked representations."""
    if not text:
        return text
    # Mask registered secrets
    for secret in sorted(_KNOWN_SECRETS, key=len, reverse=True):
        if secret in text:
            last4 = f"…{secret[-4:]}" if len(secret) >= 4 else "…"
            text = text.replace(secret, last4)
    # Mask any Google/Gemini API key patterns
    text = _API_KEY_REGEX.sub("[REDACTED_API_KEY]", text)
    return text


class SecretMaskingFilter(logging.Filter):
    """Logging filter that ensures API keys never leak into log output."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_secret_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: mask_secret_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    mask_secret_text(v) if isinstance(v, str) else v
                    for v in record.args
                )
        return True


_installed_filter: SecretMaskingFilter | None = None


def install_secret_masking(
    secrets: list[str] | Path | None = None,
    project_root: Path | None = None,
) -> SecretMaskingFilter:
    """Install SecretMaskingFilter on root logger and all existing handlers."""
    global _installed_filter
    root_path = project_root
    if isinstance(secrets, Path):
        root_path = secrets
        secrets = None
    elif secrets:
        for s in secrets:
            register_secret(s)
    # Also register current Gemini key if present
    current_key = get_gemini_key(root_path)
    if current_key:
        register_secret(current_key)

    if _installed_filter is None:
        _installed_filter = SecretMaskingFilter()
        root = logging.getLogger()
        root.addFilter(_installed_filter)
        for handler in root.handlers:
            handler.addFilter(_installed_filter)
    return _installed_filter
