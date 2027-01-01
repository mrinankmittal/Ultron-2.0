"""Title, summary, and meeting extracts via the existing Ollama ``complete`` hook."""

from __future__ import annotations

import re
from collections.abc import Callable

CompleteFn = Callable[[str, str], str]

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_TITLE = re.compile(r"(?im)^title:\s*(.+)$")

NOTES_SYSTEM = (
    "You write short meeting notes from a transcript. Use only the transcript. "
    "Do not invent names, numbers, or decisions. Be brief."
)
NOTES_USER = """Write notes from this transcript in this exact format:

Title: <short title>

Summary:
- bullet
- bullet
- bullet

Action items:
- task (owner and deadline only if named)

Key decisions:
- ...

Open questions:
- ...

If a section has none, write None.

Transcript:
{text}"""


def clean_model_text(text: str) -> str:
    return _THINK.sub("", text or "").strip()


def clip_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return (text[:cut] if cut > limit // 2 else text[:limit]).rstrip() + "…"


def parse_title_summary(raw: str) -> tuple[str, str]:
    text = clean_model_text(raw)
    title = ""
    match = _TITLE.search(text)
    if match:
        title = match.group(1).strip().strip('"').strip()
    summary = _section(text, "summary")
    if not title:
        for line in text.splitlines():
            line = line.strip().lstrip("#").strip()
            if line and not line.lower().startswith("summary"):
                title = line[:120]
                break
    return title[:120], summary


def parse_extracts(raw: str) -> tuple[str, str, str]:
    text = clean_model_text(raw)
    return (
        _section(text, "action items"),
        _section(text, "key decisions"),
        _section(text, "open questions"),
    )


def extract_notes(transcript: str, complete: CompleteFn) -> tuple[str, str, str, str, str]:
    """One ``complete`` call for title, summary, and extracts."""
    clipped = clip_text(transcript, 2500)
    notes = complete(NOTES_SYSTEM, NOTES_USER.format(text=clipped))
    title, summary = parse_title_summary(notes)
    actions, decisions, questions = parse_extracts(notes)
    return title, summary, actions, decisions, questions


def _section(text: str, heading: str) -> str:
    pattern = re.compile(
        rf"(?im)^(?:#+\s*)?{re.escape(heading)}\s*:?\s*\n?(.*?)(?=^(?:#+\s*)?"
        r"(?:title|summary|action items|key decisions|open questions)\s*:?\s*$|\Z)",
        re.DOTALL,
    )
    match = pattern.search(text)
    if not match:
        return ""
    body = match.group(1).strip()
    if body.lower() in {"none", "n/a", "-", "—"}:
        return ""
    return body
