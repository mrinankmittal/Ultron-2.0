"""Quiet hours for routine spoken notices.

A reply to something the user just said is not held here. Reminders and the
battery warning use their own speech path.
"""

from __future__ import annotations

import re
from datetime import datetime

from ultron.config import Settings
from ultron.memory.store import Store
from ultron.memory.when import parse_clock

QUIET_KEY = "quiet_hours"
_SPAN = re.compile(r"\s+to\s+", re.I)


def normalize_quiet_clock(value: str) -> str:
    """``10 pm`` or ``22:00`` becomes ``HH:MM``. An empty value stays empty."""
    text = value.strip()
    if not text:
        return ""
    parsed = parse_clock(text)
    if parsed is None:
        raise ValueError("quiet hours need a time such as 22:00 or 10 pm")
    hour, minute = parsed
    return f"{hour:02d}:{minute:02d}"


def parse_quiet_span(text: str) -> tuple[str, str] | None:
    """``10 pm to 7 am`` → ``("22:00", "07:00")``."""
    parts = _SPAN.split(text.strip(), maxsplit=1)
    if len(parts) != 2:
        return None
    try:
        start = normalize_quiet_clock(parts[0])
        end = normalize_quiet_clock(parts[1])
    except ValueError:
        return None
    if not start or not end or start == end:
        return None
    return start, end


def in_quiet_hours(start: str, end: str, now: datetime) -> bool:
    """True when ``now`` sits inside the window, including a window past midnight."""
    try:
        start_at = normalize_quiet_clock(start)
        end_at = normalize_quiet_clock(end)
    except ValueError:
        return False
    if not start_at or not end_at or start_at == end_at:
        return False
    start_m = _minutes(start_at)
    end_m = _minutes(end_at)
    minute = now.hour * 60 + now.minute
    if start_m < end_m:
        return start_m <= minute < end_m
    return minute >= start_m or minute < end_m


def speech_allowed(store: Store, settings: Settings, *, now: datetime | None = None) -> bool:
    """False when routine proactive speech should stay in the queue."""
    span = _span(store, settings)
    if span is None:
        return True
    return not in_quiet_hours(span[0], span[1], now or datetime.now())


def _span(store: Store, settings: Settings) -> tuple[str, str] | None:
    raw = (store.pref_get(QUIET_KEY) or "").strip()
    if raw.lower() == "off":
        return None
    if "-" in raw:
        start, end = raw.split("-", 1)
        if parse_clock(start) and parse_clock(end) and start != end:
            return start, end
    start = settings.voice.quiet_start.strip()
    end = settings.voice.quiet_end.strip()
    if start and end and start != end:
        return start, end
    return None


def _minutes(stamp: str) -> int:
    hour, minute = stamp.split(":", 1)
    return int(hour) * 60 + int(minute)
