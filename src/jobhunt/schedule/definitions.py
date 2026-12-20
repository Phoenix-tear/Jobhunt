"""What runs when. Pure data and date arithmetic: no Windows calls, no database (so it is easy to test).

Every task is a short list of steps. A step is either a CLI command (`("ingest",)` runs `python -m jobhunt ingest`)
or an internal action (`"internal:ollama-ensure"`, `"internal:gmail-check"`). Times are written in the configured
time zone (IST); `local_time` converts them to the machine's clock for Task Scheduler.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jobhunt.config import ScheduleSettings

EMAIL_ANCHOR = "00:20"          # the 4-hourly e-mail run repeats from here (00:20, 04:20, ...)
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

Step = tuple[str, ...]


@dataclass(frozen=True)
class Trigger:
    kind: str                        # daily | every_hours | weekly
    times: tuple[str, ...] = ()      # "HH:MM" in the schedule's time zone (anchor time for every_hours)
    every_hours: int = 0
    weekday: str = ""


@dataclass(frozen=True)
class TaskSpec:
    key: str                         # "ingest"; the Windows task is `<prefix><key>`
    description: str
    heavy: bool                      # heavy tasks do not start on battery and may wait long for the lock
    triggers: tuple[Trigger, ...]
    steps: tuple[Step, ...]
    order: int = 5                   # catch-up order when several tasks start together: lower runs first
    uses_lock: bool = True           # False: harmless next to other tasks (no database writes beyond its own row)
    queued: bool = False             # waits behind the run lock for `queued_lock_wait_minutes` instead of skipping

    def lock_wait_minutes(self, settings: ScheduleSettings) -> int:
        if self.queued:
            return settings.queued_lock_wait_minutes
        return settings.heavy_lock_wait_minutes if self.heavy else settings.light_lock_wait_minutes

    def time_limit_hours(self, settings: ScheduleSettings) -> int:
        if self.queued:
            return max(settings.execution_limit_hours, settings.queued_execution_limit_hours)
        return settings.execution_limit_hours

    def task_name(self, prefix: str) -> str:
        return f"{prefix}{self.key}"


def build_task_specs(settings: ScheduleSettings) -> dict[str, TaskSpec]:
    specs = [
        TaskSpec("ingest", "Fetch new jobs from every enabled source, then apply the relevance gate.", True,
                 (Trigger("daily", settings.ingest_times),), (("ingest",), ("relevance-run",)), order=1),
        TaskSpec("ollama-ensure", "Start Ollama if it is not running and wait until it answers (before match).", False,
                 (Trigger("daily", (settings.ollama_ensure_time,)),), (("internal:ollama-ensure",),), order=0, uses_lock=False),
        TaskSpec("match", "Nightly matching: backfill-remote, relevance, embeddings, local ranker, Gemini scoring.", True,
                 (Trigger("daily", (settings.match_time,)),), (("internal:ollama-ensure",), ("match",)), queued=True, order=2),
        TaskSpec("ingest-email", f"Read job-alert e-mails of the last {settings.email_since_days} days "
                 "(skipped, not failed, when the Gmail token expired).", False,
                 (Trigger("every_hours", (EMAIL_ANCHOR,), every_hours=settings.email_every_hours),),
                 (("internal:gmail-check",), ("ingest-email", "--since-days", str(settings.email_since_days))),
                 queued=True, order=3),
        TaskSpec("discover", "Weekly discovery of new company boards (Common Crawl off).", True,
                 (Trigger("weekly", (settings.discover_time,), weekday=settings.discover_day),),
                 (("discover", "--no-common-crawl"),), order=4),
    ]
    triage_time = getattr(settings, "triage_time", None)
    if triage_time:
        specs.append(
            TaskSpec("triage", "Local-LLM-first triage: main reader of postings with high-stakes confirmation.", True,
                     (Trigger("daily", (triage_time,)),),
                     (("internal:ollama-ensure",), ("triage-llm-run", "--apply")), queued=True, order=3)
        )
    morning_check_time = getattr(settings, "morning_check_time", None)
    if morning_check_time:
        specs.append(
            TaskSpec("morning-check", "Daily morning system check, pipeline health, and budget forecast.", False,
                     (Trigger("daily", (morning_check_time,)),),
                     (("morning-check",),), order=5, uses_lock=False)
        )
    return {spec.key: spec for spec in specs}


# Windows has no IANA database unless the `tzdata` package is installed; provide accurate built-in fallbacks
# for fixed-offset and major DST zones so local detection and cross-timezone operations never crash on Windows.
_FIXED_OFFSETS: dict[str, tuple[int, str]] = {
    "Asia/Kolkata": (330, "IST"),
    "Asia/Calcutta": (330, "IST"),
    "UTC": (0, "UTC"),
    "Etc/UTC": (0, "UTC"),
    "GMT": (0, "GMT"),
    "Etc/GMT": (0, "GMT"),
    "Asia/Tokyo": (540, "JST"),
    "Asia/Singapore": (480, "SGT"),
}

_WINDOWS_TO_IANA: dict[str, str] = {
    "India Standard Time": "Asia/Kolkata",
    "UTC": "UTC",
    "Coordinated Universal Time": "UTC",
    "GMT Standard Time": "Europe/London",
    "Greenwich Standard Time": "UTC",
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Berlin",
    "Eastern Standard Time": "America/New_York",
    "Eastern Daylight Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Central Daylight Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Mountain Daylight Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "Pacific Daylight Time": "America/Los_Angeles",
    "Tokyo Standard Time": "Asia/Tokyo",
    "Singapore Standard Time": "Asia/Singapore",
}

COMMON_TIMEZONES: tuple[str, ...] = (
    "auto",
    "Asia/Kolkata",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "Europe/London",
    "Europe/Berlin",
    "Asia/Singapore",
    "Asia/Tokyo",
    "UTC",
)


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> int:
    first_wd = datetime(year, month, 1).weekday()
    return 1 + (weekday - first_wd) % 7 + (nth - 1) * 7


def _last_sunday(year: int, month: int) -> int:
    last_day = 31
    d = datetime(year, month, last_day)
    return last_day - (d.weekday() + 1) % 7


class _RuleDstTz(tzinfo):
    """Lightweight DST fallback tzinfo when Windows lacks `tzdata`."""

    def __init__(self, key: str, std_minutes: int, std_abbr: str, dst_abbr: str, rule: str) -> None:
        self._key = key
        self._std = timedelta(minutes=std_minutes)
        self._dst = timedelta(hours=1)
        self._std_abbr = std_abbr
        self._dst_abbr = dst_abbr
        self._rule = rule  # "us" | "eu"

    @property
    def key(self) -> str:
        return self._key

    def _is_dst(self, dt: datetime | None) -> bool:
        if dt is None:
            return False
        year = dt.year
        if self._rule == "us":
            # US DST: 2nd Sunday in March 02:00 local std -> 1st Sunday in November 02:00 local dst
            mar_day = _nth_weekday(year, 3, 6, 2)
            nov_day = _nth_weekday(year, 11, 6, 1)
            start_utc = datetime(year, 3, mar_day, 2) - self._std
            end_utc = datetime(year, 11, nov_day, 2) - (self._std + self._dst)
        else:
            # EU DST: last Sunday in March 01:00 UTC -> last Sunday in October 01:00 UTC
            mar_day = _last_sunday(year, 3)
            oct_day = _last_sunday(year, 10)
            start_utc = datetime(year, 3, mar_day, 1, 0)
            end_utc = datetime(year, 10, oct_day, 1, 0)
        naive = dt.replace(tzinfo=None)
        if dt.tzinfo is self or dt.tzinfo is None:
            # Assume wall-clock for naive/self
            return (start_utc + self._std) <= naive < (end_utc + self._std + self._dst)
        utc_naive = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return start_utc <= utc_naive < end_utc

    def utcoffset(self, dt: datetime | None) -> timedelta:
        return self._std + (self._dst if self._is_dst(dt) else timedelta(0))

    def dst(self, dt: datetime | None) -> timedelta:
        return self._dst if self._is_dst(dt) else timedelta(0)

    def tzname(self, dt: datetime | None) -> str:
        return self._dst_abbr if self._is_dst(dt) else self._std_abbr

    def __repr__(self) -> str:
        return f"_RuleDstTz({self._key!r})"


_DST_FALLBACKS: dict[str, _RuleDstTz] = {
    "America/New_York": _RuleDstTz("America/New_York", -300, "EST", "EDT", "us"),
    "America/Chicago": _RuleDstTz("America/Chicago", -360, "CST", "CDT", "us"),
    "America/Denver": _RuleDstTz("America/Denver", -420, "MST", "MDT", "us"),
    "America/Los_Angeles": _RuleDstTz("America/Los_Angeles", -480, "PST", "PDT", "us"),
    "Europe/London": _RuleDstTz("Europe/London", 0, "GMT", "BST", "eu"),
    "Europe/Berlin": _RuleDstTz("Europe/Berlin", 60, "CET", "CEST", "eu"),
}


def detect_local_timezone() -> str:
    """Best-effort IANA timezone name for this machine, falling back safely to 'UTC'."""
    try:
        local_dt = datetime.now().astimezone()
        info = local_dt.tzinfo
        key = getattr(info, "key", None)
        if isinstance(key, str) and key:
            zone(key)
            return key
    except Exception:
        pass

    # Windows registry check (canonical TimeZoneKeyName even during DST)
    if __import__("os").name == "nt":
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation",
            ) as reg_key:
                win_name, _ = winreg.QueryValueEx(reg_key, "TimeZoneKeyName")
            if isinstance(win_name, str) and win_name in _WINDOWS_TO_IANA:
                mapped = _WINDOWS_TO_IANA[win_name]
                zone(mapped)
                return mapped
        except Exception:
            pass

    try:
        local_dt = datetime.now().astimezone()
        tz_label = local_dt.tzname() or ""
        if tz_label in _WINDOWS_TO_IANA:
            mapped = _WINDOWS_TO_IANA[tz_label]
            zone(mapped)
            return mapped
        offset = local_dt.utcoffset()
        if offset is not None:
            mins = round(offset.total_seconds() / 60)
            if mins == 330:
                return "Asia/Kolkata"
            if mins == 0:
                return "UTC"
            if mins == -300 or (mins == -240 and "eastern" in tz_label.lower()):
                return "America/New_York"
    except Exception:
        pass
    return "UTC"


def _normalize_zone_name(name: str | None) -> str:
    cleaned = (name or "").strip()
    if not cleaned or cleaned.lower() == "auto":
        return detect_local_timezone()
    return cleaned


def zone(name: str) -> tzinfo:
    target = _normalize_zone_name(name)
    try:
        return ZoneInfo(target)
    except (ZoneInfoNotFoundError, ValueError):
        if target in _FIXED_OFFSETS:
            mins, abbr = _FIXED_OFFSETS[target]
            return timezone(timedelta(minutes=mins), abbr)
        if target in _DST_FALLBACKS:
            return _DST_FALLBACKS[target]
        raise


def resolved_timezone(config_or_name: Any = None) -> str:
    """Resolve effective IANA timezone from config (`user.timezone` -> `schedule.timezone` -> local -> UTC)."""
    if isinstance(config_or_name, str):
        candidate = config_or_name.strip()
        if not candidate or candidate.lower() == "auto":
            return detect_local_timezone()
        try:
            zone(candidate)
            return candidate
        except Exception:
            return "UTC"
    if config_or_name is not None:
        user_tz = getattr(getattr(config_or_name, "user", None), "timezone", None)
        if isinstance(user_tz, str) and user_tz.strip() and user_tz.strip().lower() != "auto":
            return resolved_timezone(user_tz)
        sched_tz = getattr(getattr(config_or_name, "schedule", None), "timezone", None)
        if isinstance(sched_tz, str) and sched_tz.strip() and sched_tz.strip().lower() != "auto":
            return resolved_timezone(sched_tz)
    return detect_local_timezone()


def format_utc_reset_in_tz(
    tz_name: str | None, *, utc_hour: int = 0, utc_minute: int = 0, on: datetime | None = None
) -> str:
    """Format daily 00:00 UTC quota reset time in `tz_name` (e.g. '05:30 IST', '19:00 EST', '00:00 UTC')."""
    resolved = resolved_timezone(tz_name)
    tz = zone(resolved)
    ref = (on or datetime.now(timezone.utc)).astimezone(timezone.utc)
    utc_reset = datetime(ref.year, ref.month, ref.day, utc_hour, utc_minute, tzinfo=timezone.utc)
    local_reset = utc_reset.astimezone(tz)
    label = local_reset.tzname() or resolved
    return f"{local_reset.strftime('%H:%M')} {label}"


def local_time(hhmm: str, zone_name: str, *, on: datetime | None = None) -> tuple[str, int]:
    """(HH:MM on this machine's clock, day shift) for a time given in `zone_name`. Day shift is -1/0/+1."""
    hour, minute = (int(part) for part in hhmm.split(":"))
    tz = zone(zone_name)
    base = (on or datetime.now(tz)).astimezone(tz)
    source = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    local = source.astimezone()
    return local.strftime("%H:%M"), (local.date() - source.date()).days


def occurrences(spec: TaskSpec, start: datetime, end: datetime, zone_name: str) -> list[datetime]:
    """Every time the task is due in the half-open window (start, end] (timezone-aware datetimes)."""
    tz = zone(zone_name)
    start_l, end_l = start.astimezone(tz), end.astimezone(tz)
    found: list[datetime] = []
    day = start_l.date() - timedelta(days=1)
    while day <= end_l.date():
        for trigger in spec.triggers:
            if trigger.kind == "weekly" and WEEKDAYS[day.weekday()].lower() != trigger.weekday.lower():
                continue
            for hhmm in trigger.times:
                hour, minute = (int(p) for p in hhmm.split(":"))
                first = datetime.combine(day, time(hour, minute), tzinfo=tz)
                if trigger.kind == "every_hours":
                    step = max(1, trigger.every_hours)
                    moment = first
                    while moment.date() == day:
                        found.append(moment)
                        moment += timedelta(hours=step)
                else:
                    found.append(first)
        day += timedelta(days=1)
    return sorted({m for m in found if start_l < m <= end_l})


def next_occurrence(spec: TaskSpec, now: datetime, zone_name: str) -> datetime | None:
    window_end = now + timedelta(days=8)
    upcoming = occurrences(spec, now, window_end, zone_name)
    return upcoming[0] if upcoming else None


DEFAULT_MISSED_WINDOW_DAYS = 7
DEFAULT_MISSED_CAP = 14


def count_missed_runs(
    spec: TaskSpec,
    last_ok_at: datetime | str | None,
    now: datetime,
    zone_name: str,
    *,
    max_days: int = DEFAULT_MISSED_WINDOW_DAYS,
    cap: int = DEFAULT_MISSED_CAP,
    skipped_reason: str | None = None,
) -> int:
    """Single canonical definition of missed runs used by Health, schedule-status, doctor, and morning check.

    Counts due occurrences strictly after `max(last_ok_at, now - max_days)` up to `now`, capped at `cap`.
    When `skipped_reason` is non-empty (e.g. Gmail not configured or auth expired), returns 0.
    If the task has never succeeded (`last_ok_at is None`), returns 0.
    """
    if skipped_reason:
        return 0
    if last_ok_at is None:
        return 0
    if isinstance(last_ok_at, str):
        from jobhunt.timeutil import parse_iso
        last_ok_dt = parse_iso(last_ok_at)
    else:
        last_ok_dt = last_ok_at
    window_start = now - timedelta(days=max_days)
    if last_ok_dt >= window_start:
        # The due time right after the last success is not "missed" until a full interval has passed.
        raw = max(0, len(occurrences(spec, last_ok_dt, now, zone_name)) - 1)
    else:
        raw = len(occurrences(spec, window_start, now, zone_name))
    return min(raw, cap)


def describe_triggers(spec: TaskSpec, zone_name: str) -> str:
    resolved = resolved_timezone(zone_name)
    parts = []
    for trigger in spec.triggers:
        if trigger.kind == "daily":
            parts.append("daily at " + ", ".join(trigger.times))
        elif trigger.kind == "weekly":
            parts.append(f"every {trigger.weekday} at {', '.join(trigger.times)}")
        else:
            parts.append(f"every {trigger.every_hours} h from {trigger.times[0]}")
    return "; ".join(parts) + f" ({resolved})"


__all__ = [
    "COMMON_TIMEZONES", "DEFAULT_MISSED_CAP", "DEFAULT_MISSED_WINDOW_DAYS", "EMAIL_ANCHOR", "Step", "TaskSpec",
    "Trigger", "WEEKDAYS", "build_task_specs", "count_missed_runs", "describe_triggers", "detect_local_timezone",
    "format_utc_reset_in_tz", "local_time", "next_occurrence", "occurrences", "resolved_timezone", "zone",
]
