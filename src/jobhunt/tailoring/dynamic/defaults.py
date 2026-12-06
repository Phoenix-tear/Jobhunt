"""Which tailoring mode a brand-new profile starts in (v18b).

The shipped default for fresh profiles is `tailoring.fresh_profile_mode` in config.yaml. It is set to `dynamic` only
when the offline evaluation gate passed (see `evaluate.py`, `scripts/eval_v18b.py`); otherwise it stays `classic`.

An existing profile is NEVER switched: the choice is made once, when the setup wizard is completed for the first time,
and only if nothing says the person has already decided or already used the app.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from jobhunt.config import Config
from jobhunt.settings.storage import read_settings_file


@dataclass(frozen=True)
class FreshDefault:
    """The outcome and the reason, so the choice can be explained and tested."""

    mode: str | None            # "dynamic" to switch, None to leave things exactly as they are
    reason: str


def decide_fresh_default(config: Config, connection: sqlite3.Connection, *, setup_was_completed: bool,
                         support: list[dict[str, Any]]) -> FreshDefault:
    """Switch a profile to dynamic only if every condition for "this is a fresh profile" holds."""
    if config.tailoring.fresh_profile_mode != "dynamic":
        return FreshDefault(None, "the shipped default for new profiles is classic")
    if setup_was_completed:
        return FreshDefault(None, "setup was completed before, so this is not a fresh profile")
    saved = read_settings_file(config.project_root, data_dir=config.data_dir)
    if "mode" in (saved.get("tailoring") or {}):
        return FreshDefault(None, "you already chose a tailoring mode")
    try:
        used = connection.execute("SELECT COUNT(*) FROM tailored_resumes").fetchone()[0]
    except sqlite3.Error:
        used = 0
    if used:
        return FreshDefault(None, "this profile already has tailored resumes")
    if not any(item.get("dynamic_ready") for item in support):
        return FreshDefault(None, "no base resume can use dynamic tailoring yet")
    return FreshDefault("dynamic", "fresh profile, evaluation gate passed, and a base resume supports dynamic tailoring")
