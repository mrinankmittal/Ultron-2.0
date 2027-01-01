"""Analyst personas for deep research. Local complete() only; no LangGraph."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

log = logging.getLogger(__name__)

MIN_ANALYSTS = 1
MAX_ANALYSTS = 3
DEFAULT_ANALYSTS = 2

ANALYST_SYSTEM = (
    "You are a research planner. Invent distinct expert personas for a briefing. "
    "Do not write the report. Do not invent sources or URLs."
)
ANALYST_USER = """Propose {count} expert personas who would interview sources about this topic.

Topic: {topic}

Research (for context only; do not cite new URLs):
{research}

Respond in this exact format for each persona:

Name: ...
Role: ...
Affiliation: ...
Focus: ...
"""

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_LABELED = re.compile(
    r"name\s*:\s*(.+?)\s*"
    r"role\s*:\s*(.+?)\s*"
    r"(?:affiliation\s*:\s*(.+?)\s*)?"
    r"(?:focus|description)\s*:\s*(.+?)(?=\n\s*name\s*:|\Z)",
    re.IGNORECASE | re.DOTALL,
)
_JSON_ARRAY = re.compile(r"\[.*\]", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Analyst:
    name: str
    role: str
    affiliation: str = ""
    description: str = ""

    def one_line(self) -> str:
        tail = self.affiliation or self.description
        if tail:
            return f"{self.name} ({self.role}) — {tail}"
        return f"{self.name} ({self.role})"


def bound_analyst_count(value: int | None, default: int = DEFAULT_ANALYSTS) -> int:
    if value is None:
        value = default
    return max(MIN_ANALYSTS, min(MAX_ANALYSTS, int(value)))


def fallback_analysts(topic: str, count: int) -> tuple[Analyst, ...]:
    """Rule personas when the model output cannot be parsed."""
    subject = " ".join(topic.split())[:80] or "this topic"
    stock = (
        Analyst(
            name="Subject specialist",
            role="Academic researcher",
            affiliation="University briefing desk",
            description=f"What established sources say about {subject}.",
        ),
        Analyst(
            name="Field practitioner",
            role="Industry engineer",
            affiliation="Applied practice",
            description=f"How {subject} is used in the real world.",
        ),
        Analyst(
            name="Independent reviewer",
            role="Policy analyst",
            affiliation="Briefing desk",
            description=f"Limits, risks, and open questions on {subject}.",
        ),
    )
    return stock[: bound_analyst_count(count)]


def parse_analysts(text: str, *, topic: str, count: int) -> tuple[Analyst, ...]:
    """Read labeled or JSON personas. Always returns ``count`` items (padded)."""
    want = bound_analyst_count(count)
    cleaned = _THINK.sub("", text or "").strip()
    found = _from_json(cleaned) or _from_labeled(cleaned)
    unique: list[Analyst] = []
    seen: set[str] = set()
    for item in found:
        key = item.name.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= want:
            break
    if len(unique) < want:
        log.info("analyst parse kept %s of %s; padding fallbacks", len(unique), want)
        for extra in fallback_analysts(topic, want):
            if extra.name.casefold() in seen:
                continue
            unique.append(extra)
            if len(unique) >= want:
                break
    return tuple(unique[:want])


def format_analysts(analysts: tuple[Analyst, ...] | list[Analyst]) -> str:
    return "\n".join(f"- {item.one_line()}" for item in analysts)


def _from_labeled(text: str) -> list[Analyst]:
    out: list[Analyst] = []
    for match in _LABELED.finditer(text):
        item = _analyst(match.group(1), match.group(2), match.group(3), match.group(4))
        if item is not None:
            out.append(item)
    return out


def _from_json(text: str) -> list[Analyst]:
    blob = _JSON_ARRAY.search(text)
    if blob is None:
        return []
    try:
        raw = json.loads(blob.group(0))
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    out: list[Analyst] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        item = _analyst(
            row.get("name"),
            row.get("role"),
            row.get("affiliation"),
            row.get("focus") or row.get("description"),
        )
        if item is not None:
            out.append(item)
    return out


def _analyst(
    name: object,
    role: object,
    affiliation: object = None,
    description: object = None,
) -> Analyst | None:
    cleaned_name = _field(name)
    cleaned_role = _field(role)
    if not cleaned_name or not cleaned_role:
        return None
    return Analyst(
        name=cleaned_name,
        role=cleaned_role,
        affiliation=_field(affiliation),
        description=_field(description, limit=220),
    )


def _field(value: object, limit: int = 80) -> str:
    text = " ".join(str(value or "").replace("**", "").split())
    if not text or text in {":", "-", "…", "..."}:
        return ""
    if len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        text = (text[:cut] if cut > limit // 2 else text[:limit]).rstrip(" ,;:")
    return text
