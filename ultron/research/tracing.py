"""Opt-in LangSmith tracing for deep research. Never logs the API key."""

from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

_TRACING_FLAGS = ("LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING")


def langsmith_key(*explicit: str) -> str:
    """First non-empty key from explicit values, then process env."""
    for value in explicit:
        text = (value or "").strip()
        if text:
            return text
    for name in ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY"):
        text = (os.environ.get(name) or "").strip()
        if text:
            return text
    return ""


def enable_langsmith(
    *,
    enabled: bool,
    api_key: str = "",
    project: str = "ultron-research",
) -> bool:
    """Turn on LangSmith only when opted in and a key is present. Returns True if live."""
    if not enabled:
        return False
    key = langsmith_key(api_key)
    if not key:
        log.warning("LangSmith is on but no API key is set; research stays local")
        return False
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = key
    os.environ["LANGSMITH_API_KEY"] = key
    name = (project or "ultron-research").strip() or "ultron-research"
    os.environ["LANGCHAIN_PROJECT"] = name
    os.environ["LANGSMITH_PROJECT"] = name
    log.info("LangSmith tracing on for project %s", name)
    return True


def enable_langsmith_from_env(project: str = "ultron-research") -> bool:
    """Studio entry: trace if a key is already in the environment."""
    if not langsmith_key():
        log.info("LangSmith key missing; Studio will run without cloud traces")
        return False
    return enable_langsmith(enabled=True, project=project)


def tracing_active() -> bool:
    return any(os.environ.get(name, "").lower() in {"true", "1", "yes"} for name in _TRACING_FLAGS)
