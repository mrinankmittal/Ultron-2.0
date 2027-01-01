"""Turn spoken clock phrases into a local datetime. No network, no locale names."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

# Whisper often writes 10:13 as "10.13" or "10.6" (dropped zero). Colons, dots and
# spaces are all accepted; am/pm is optional.
_CLOCK = re.compile(
    r"^\s*(?P<h>\d{1,2})(?:[:.\s](?P<m>\d{1,2}))?\s*(?P<ap>am|pm)?\s*$",
    re.I,
)


def parse_clock(text: str) -> tuple[int, int] | None:
    """``7:30 am``, ``10.13 am``, ``19:30`` or ``7 pm`` → (hour, minute). None if invalid."""
    match = _CLOCK.match(text.strip())
    if match is None:
        return None
    hour = int(match.group("h"))
    minute = int(match.group("m") or 0)
    if minute > 59:
        return None
    ap = match.group("ap")
    if ap:
        if hour < 1 or hour > 12:
            return None
        if ap.lower() == "pm" and hour != 12:
            hour += 12
        if ap.lower() == "am" and hour == 12:
            hour = 0
        return hour, minute
    if hour > 23:
        return None
    return hour, minute


def resolve_fire_at(
    now: datetime,
    *,
    seconds: int | None = None,
    minutes: int | None = None,
    hours: int | None = None,
    when: str = "",
) -> datetime:
    """The next instant this reminder should fire. Relative offsets win over ``when``."""
    if seconds is not None:
        return now + timedelta(seconds=int(seconds))
    if minutes is not None:
        return now + timedelta(minutes=int(minutes))
    if hours is not None:
        return now + timedelta(hours=int(hours))
    parsed = parse_clock(when)
    if parsed is None:
        raise ValueError(f"I could not read a time in {when!r}.")
    hour, minute = parsed
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def spoken_when(when: datetime, now: datetime) -> str:
    """Short phrase for the reply: 'in 2 minutes' or 'at 7:30 AM'."""
    delta = when - now
    total = max(0, int(delta.total_seconds()))
    if total < 90:
        return f"in {max(1, total)} seconds"
    if total < 90 * 60:
        return f"in {max(1, round(total / 60))} minutes"
    stamp = when.strftime("%I:%M %p").lstrip("0")
    if when.date() == now.date():
        return f"at {stamp}"
    return f"tomorrow at {stamp}"
