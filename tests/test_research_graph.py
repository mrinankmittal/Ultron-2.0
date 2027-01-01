"""LangGraph Studio graph and opt-in LangSmith tracing."""

from __future__ import annotations

import json
from os import environ

import pytest

from ultron.core.packaging import project_root
from ultron.errors import ToolError
from ultron.research.graph import (
    compile_research_graph,
    graph_to_state,
    langgraph_available,
    state_to_graph,
)
from ultron.research.pipeline import PipelineState, run_pipeline
from ultron.research.tracing import enable_langsmith, langsmith_key
from ultron.tools.research import DeepResearch

needs_graph = pytest.mark.skipif(
    not langgraph_available(),
    reason="langgraph extra is not installed",
)


def _wiki_fetch(url: str) -> object:
    if "opensearch" in url:
        return [
            "photosynthesis",
            ["Photosynthesis"],
            [""],
            ["https://en.wikipedia.org/wiki/Photosynthesis"],
        ]
    if "summary" in url:
        return {
            "title": "Photosynthesis",
            "type": "standard",
            "extract": "Photosynthesis is how plants make food from light.",
            "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Photosynthesis"}},
        }
    raise ToolError("unexpected url")


def _complete(system: str, _user: str) -> str:
    if "planner" in system.lower():
        return (
            "Name: Ada Lovelace\nRole: Mathematician\nAffiliation: Notes\nFocus: algorithms\n\n"
            "Name: Ben Field\nRole: Engineer\nAffiliation: Plant\nFocus: reactors"
        )
    if "critic" in system.lower():
        return "Score: 8/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\nOne line verdict:\nGood."
    return (
        "Introduction\n\nPhotosynthesis feeds plants from sunlight and air.\n\n"
        "Insights from Ada Lovelace\nNumbers help.\n\nConclusion\nDone."
    )


@needs_graph
def test_graph_path_matches_linear_report() -> None:
    kwargs = {
        "fetch_json": _wiki_fetch,
        "complete": _complete,
        "include_rss": False,
        "max_analysts": 2,
    }
    linear = run_pipeline("photosynthesis", use_langgraph=False, **kwargs)
    graphed = run_pipeline("photosynthesis", use_langgraph=True, **kwargs)
    assert linear.ok and graphed.ok
    assert graphed.report == linear.report
    assert [item.name for item in graphed.analysts] == [
        "Subject specialist",
        "Field practitioner",
    ]
    assert "search" in graphed.stages and "write" in graphed.stages
    assert "8" in graphed.spoken


@needs_graph
def test_graph_search_failure_skips_writer() -> None:
    called: list[str] = []

    def boom(_url: str) -> object:
        raise ToolError("offline")

    def complete(system: str, _user: str) -> str:
        called.append(system)
        return "nope"

    state = run_pipeline(
        "photosynthesis",
        fetch_json=boom,
        complete=complete,
        include_rss=False,
        use_langgraph=True,
    )
    assert state.ok is False
    assert called == []
    assert "offline" in state.error or "reliable sources" in state.error


@needs_graph
def test_studio_graph_compiles_with_interrupt() -> None:
    graph = compile_research_graph(studio=True)
    assert callable(getattr(graph, "invoke", None))


@needs_graph
def test_deep_research_can_use_the_graph() -> None:
    tool = DeepResearch(
        fetch_json=_wiki_fetch,
        complete=_complete,
        include_rss=False,
        use_langgraph=True,
    )
    result = tool.run(tool.parse({"query": "photosynthesis"}))
    assert result.ok
    assert "8" in result.message


def test_state_round_trip_keeps_topic() -> None:
    restored = graph_to_state(state_to_graph(PipelineState(topic="fusion"), {"max_analysts": 2}))
    assert restored.topic == "fusion"
    assert restored.ok is False


def test_langgraph_json_points_at_studio_factory() -> None:
    payload = json.loads((project_root() / "langgraph.json").read_text(encoding="utf-8"))
    assert payload["python_version"] == "3.11"
    assert payload["graphs"]["research"].endswith("graph.py:studio_graph")


def test_enable_langsmith_is_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_TRACING",
        "LANGCHAIN_API_KEY",
        "LANGSMITH_API_KEY",
        "LANGCHAIN_PROJECT",
        "LANGSMITH_PROJECT",
    ):
        monkeypatch.delenv(name, raising=False)
    assert enable_langsmith(enabled=True, api_key="") is False
    assert langsmith_key() == ""
    secret = "lsv2-test-not-a-real-key-value"
    assert enable_langsmith(enabled=False, api_key=secret) is False
    assert enable_langsmith(enabled=True, api_key=secret, project="ultron-test") is True
    assert environ.get("LANGCHAIN_TRACING_V2") == "true"
    assert environ.get("LANGCHAIN_PROJECT") == "ultron-test"


def test_linear_fallback_when_graph_import_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ultron.research.graph.langgraph_available", lambda: False)
    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        complete=_complete,
        include_rss=False,
        use_langgraph=True,
    )
    assert state.ok
    assert state.report.startswith("Introduction")
