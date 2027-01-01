"""Choose one allowed next step. Nothing here runs the step."""

from __future__ import annotations

import re
from dataclasses import dataclass

_TEST = re.compile(r"\b(test|tests|pytest|fail|failed|failure)\b", re.I)
_RESEARCH = re.compile(r"\b(what is|who is|explain|research|look up)\b", re.I)
_REVIEW = re.compile(r"\b(review|read)\b", re.I)
_PATH = re.compile(r"[\w./\\-]+\.(?:py|md|txt|toml)")


@dataclass(frozen=True, slots=True)
class PlannedStep:
    tool: str
    args: dict[str, str]
    summary: str


def plan_step(query: str, session: tuple[str, str, str] | None) -> PlannedStep | None:
    """Map a request and the current workspace onto one allowlisted tool call."""
    text = " ".join(query.split())
    workflow = session[2] if session else ""
    project = session[1] if session else ""
    path = _PATH.search(text)
    if _REVIEW.search(text) and path is not None:
        name = path.group(0)
        return PlannedStep(
            "code_assist",
            {"action": "review", "path": name, "query": text[:500]},
            f"Review {name}? I will not change the file.",
        )
    if _TEST.search(text) or (not text and workflow == "coding"):
        return PlannedStep(
            "code_assist",
            {"action": "test", "path": "", "query": text[:500]},
            "Run pytest for the offered check? I will not change files.",
        )
    if _RESEARCH.search(text):
        topic = _topic(text) or project
        if topic:
            return PlannedStep(
                "research_topic",
                {"query": topic[:200]},
                f"Look up {topic}? I will use the usual research source.",
            )
    if not text and workflow == "reading" and project:
        return PlannedStep(
            "research_topic",
            {"query": project[:200]},
            f"Look up {project}? I will use the usual research source.",
        )
    return None


def _topic(text: str) -> str:
    cleaned = _RESEARCH.sub("", text)
    return " ".join(cleaned.split()).strip(" ?.")
