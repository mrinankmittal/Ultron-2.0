"""Named multi-step flows. Each step is a real tool; nothing runs from the model."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ultron.router.intents import Intent
from ultron.router.router import normalize

_ANALYSTS_SUFFIX = re.compile(
    r"^(?P<query>.+?)\s+with\s+(?P<n>\d{1,4})\s+analysts?$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Step:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Workflow:
    name: str
    phrase: str
    steps: tuple[Step, ...]


WORKFLOWS: tuple[Workflow, ...] = (
    Workflow(
        "good_morning",
        "good morning",
        (Step("local_time"), Step("get_weather")),
    ),
    Workflow(
        "good_morning",
        "good afternoon",
        (Step("local_time"), Step("get_weather")),
    ),
    Workflow(
        "good_morning",
        "good evening",
        (Step("local_time"), Step("get_weather")),
    ),
    Workflow(
        "good_morning",
        "subah ho gai",
        (Step("local_time"), Step("get_weather")),
    ),
    Workflow(
        "good_morning",
        "suprabhat",
        (Step("local_time"), Step("get_weather")),
    ),
)


def match_workflow(text: str, *, assistant_name: str = "ultron") -> list[Intent] | None:
    """Exact phrase after normalize. Slotted research-and-note is handled separately."""
    cleaned = normalize(text, assistant_name)
    if not cleaned:
        return None
    suffix = " and note it"
    if cleaned.endswith(suffix):
        noted = _note_it(cleaned, suffix)
        if noted is not None:
            return noted
    for flow in WORKFLOWS:
        if cleaned == flow.phrase:
            intents = []
            for step in flow.steps:
                intents.append(Intent(tool=step.tool, args=dict(step.args), phrase=cleaned))
            return intents
    return None


_MEDIA_NOTE_PREFIXES = (
    "analyze this hinglish video ",
    "analyze this youtube ",
    "analyze this video ",
    "analyze this recording ",
    "analyze this meeting ",
    "analyze this file ",
    "analyze the video ",
    "analyze meeting ",
    "summarize this youtube ",
    "summarize this video ",
    "summarize this meeting ",
    "summarize this recording ",
    "video notes for ",
    "meeting notes for ",
    "is video ko analyze karo ",
    "is meeting ka summary ",
)

_RESEARCH_NOTE_PREFIXES = (
    ("deep research on ", "deep_research"),
    ("deep research ", "deep_research"),
    ("full report on ", "deep_research"),
    ("research report on ", "deep_research"),
)


def _note_it(cleaned: str, suffix: str) -> list[Intent] | None:
    body = cleaned[: -len(suffix)].strip()
    for prefix in _MEDIA_NOTE_PREFIXES:
        if body.startswith(prefix):
            source = body[len(prefix) :].strip()
            if not source:
                return None
            args: dict[str, Any] = {"source": source, "save_note": True}
            if "hinglish" in prefix:
                args["language"] = "hinglish"
            return [Intent(tool="analyze_media", args=args, phrase=cleaned)]
    for prefix, tool in _RESEARCH_NOTE_PREFIXES:
        if body.startswith(prefix):
            query = body[len(prefix) :].strip()
            if query:
                return [Intent(tool=tool, args=_research_note_args(query), phrase=cleaned)]
    wiki_prefix = "research "
    if body.startswith(wiki_prefix):
        query = body[len(wiki_prefix) :].strip()
        if query:
            return [
                Intent(tool="research_topic", args={"query": query}, phrase=cleaned),
                Intent(tool="create_note", args={"text": "{last}"}, phrase=cleaned),
            ]
    return None


def _research_note_args(query: str) -> dict[str, Any]:
    args: dict[str, Any] = {"query": query, "save_note": True}
    match = _ANALYSTS_SUFFIX.fullmatch(query)
    if match is None:
        return args
    topic = match.group("query").strip()
    if topic:
        args["query"] = topic
        args["max_analysts"] = int(match.group("n"))
    return args
