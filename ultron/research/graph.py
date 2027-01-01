"""LangGraph wrapper around the existing research stages.

Voice and the Eel panel still call ``run_pipeline``. This module is the graph
LangGraph Studio inspects and the path LangSmith traces when a key is set.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypedDict

try:
    from langchain_core.runnables import RunnableConfig
except ImportError:  # extra not installed; compile() will refuse later
    RunnableConfig = dict[str, Any]  # type: ignore[misc,assignment]

from ultron.errors import ProviderError
from ultron.research.analysts import Analyst
from ultron.research.pipeline import (
    CompleteFn,
    JsonFetcher,
    PipelineState,
    StageFn,
    TextFetcher,
    run_analysts_stage,
    run_critic_stage,
    run_finalize_stage,
    run_read_stage,
    run_search_stage,
    run_write_stage,
)
from ultron.research.sources import SourceHit
from ultron.research.tracing import enable_langsmith


class ResearchGraphState(TypedDict, total=False):
    topic: str
    max_analysts: int
    max_sources: int
    include_rss: bool
    search_results: str
    scraped_content: str
    sources: list[dict[str, str]]
    analysts: list[dict[str, str]]
    report: str
    feedback: str
    spoken: str
    error: str
    source_briefing: bool
    stages: list[str]


def langgraph_available() -> bool:
    try:
        import langgraph.graph  # noqa: F401
    except ImportError:
        return False
    return True


def run_graph_pipeline(
    topic: str,
    *,
    fetch_json: JsonFetcher,
    fetch_text: TextFetcher | None = None,
    complete: CompleteFn | None = None,
    include_rss: bool = True,
    max_sources: int = 5,
    max_analysts: int = 2,
    on_stage: StageFn | None = None,
    langsmith: bool = False,
    langsmith_api_key: str = "",
    langsmith_project: str = "ultron-research",
) -> PipelineState:
    """Same stages as the linear path, executed as a compiled LangGraph."""
    enable_langsmith(
        enabled=langsmith,
        api_key=langsmith_api_key,
        project=langsmith_project,
    )
    graph = compile_research_graph(studio=False)
    raw = graph.invoke(
        {
            "topic": topic,
            "max_analysts": max_analysts,
            "max_sources": max_sources,
            "include_rss": include_rss,
            "stages": [],
        },
        config={
            "configurable": {
                "fetch_json": fetch_json,
                "fetch_text": fetch_text,
                "complete": complete,
                "on_stage": on_stage,
            },
            "recursion_limit": 20,
        },
    )
    return graph_to_state(raw if isinstance(raw, dict) else {})


def compile_research_graph(*, studio: bool = False) -> Any:
    """Compiled graph. ``studio=True`` pauses after analysts for LangGraph Studio."""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise RuntimeError(
            "LangGraph is not installed. pip install -e '.[graph]' then retry."
        ) from exc

    builder: Any = StateGraph(ResearchGraphState)
    builder.add_node("search", _search_node)
    builder.add_node("read", _read_node)
    builder.add_node("analysts", _analysts_node)
    builder.add_node("write", _write_node)
    builder.add_node("critic", _critic_node)
    builder.add_node("finalize", _finalize_node)
    builder.add_edge(START, "search")
    builder.add_conditional_edges("search", _after_search, {"read": "read", "finalize": "finalize"})
    builder.add_edge("read", "analysts")
    if studio:
        builder.add_node("human_feedback", _human_feedback_node)
        builder.add_edge("analysts", "human_feedback")
        builder.add_conditional_edges(
            "human_feedback",
            _after_feedback,
            {"analysts": "analysts", "write": "write", "finalize": "finalize"},
        )
    else:
        builder.add_conditional_edges(
            "analysts", _after_analysts, {"write": "write", "finalize": "finalize"}
        )
    builder.add_conditional_edges(
        "write", _after_write, {"critic": "critic", "finalize": "finalize"}
    )
    builder.add_edge("critic", "finalize")
    builder.add_edge("finalize", END)
    if studio:
        from langgraph.checkpoint.memory import MemorySaver

        return builder.compile(
            checkpointer=MemorySaver(),
            interrupt_before=["human_feedback"],
        )
    return builder.compile()


def studio_graph(_config: dict[str, Any] | None = None) -> Any:
    """Factory for ``langgraph.json``. Pauses after analysts so Studio can inspect them."""
    from ultron.research.tracing import enable_langsmith_from_env

    enable_langsmith_from_env()
    return compile_research_graph(studio=True)


def state_to_graph(
    state: PipelineState, extra: Mapping[str, Any] | None = None
) -> ResearchGraphState:
    payload: ResearchGraphState = {
        "topic": state.topic,
        "search_results": state.search_results,
        "scraped_content": state.scraped_content,
        "sources": [
            {"title": item.title, "url": item.url, "snippet": item.snippet, "kind": item.kind}
            for item in state.sources
        ],
        "analysts": [
            {
                "name": item.name,
                "role": item.role,
                "affiliation": item.affiliation,
                "description": item.description,
            }
            for item in state.analysts
        ],
        "report": state.report,
        "feedback": state.feedback,
        "spoken": state.spoken,
        "error": state.error,
        "source_briefing": state.source_briefing,
        "stages": list(state.stages),
    }
    if extra:
        for key, value in extra.items():
            payload[key] = value  # type: ignore[literal-required]
    return payload


def graph_to_state(data: Mapping[str, Any]) -> PipelineState:
    sources = tuple(
        SourceHit(
            title=str(item.get("title") or ""),
            url=str(item.get("url") or ""),
            snippet=str(item.get("snippet") or ""),
            kind=str(item.get("kind") or "wikipedia"),
        )
        for item in data.get("sources") or []
        if isinstance(item, dict)
    )
    analysts = tuple(
        Analyst(
            name=str(item.get("name") or ""),
            role=str(item.get("role") or ""),
            affiliation=str(item.get("affiliation") or ""),
            description=str(item.get("description") or ""),
        )
        for item in data.get("analysts") or []
        if isinstance(item, dict) and item.get("name") and item.get("role")
    )
    stages = [str(item) for item in data.get("stages") or []]
    return PipelineState(
        topic=str(data.get("topic") or "").strip(),
        sources=sources,
        search_results=str(data.get("search_results") or ""),
        scraped_content=str(data.get("scraped_content") or ""),
        analysts=analysts,
        report=str(data.get("report") or ""),
        feedback=str(data.get("feedback") or ""),
        spoken=str(data.get("spoken") or ""),
        error=str(data.get("error") or ""),
        source_briefing=bool(data.get("source_briefing")),
        stages=stages,
    )


def _runtime(config: RunnableConfig | Mapping[str, Any] | None) -> dict[str, Any]:
    block = {}
    if isinstance(config, Mapping):
        raw = config.get("configurable")
        if isinstance(raw, Mapping):
            block = dict(raw)
    return block


def _int(data: Mapping[str, Any], key: str, default: int) -> int:
    try:
        return int(data.get(key, default))
    except (TypeError, ValueError):
        return default


def _search_node(data: ResearchGraphState, config: RunnableConfig) -> ResearchGraphState:
    runtime = _runtime(config)
    state = graph_to_state(data)
    run_search_stage(
        state,
        fetch_json=runtime.get("fetch_json") or _default_fetch_json,
        fetch_text=runtime.get("fetch_text") or _default_fetch_text,
        include_rss=bool(data.get("include_rss", True)),
        max_sources=_int(data, "max_sources", 5),
        on_stage=runtime.get("on_stage"),
    )
    return state_to_graph(
        state,
        {
            "max_analysts": _int(data, "max_analysts", 2),
            "max_sources": _int(data, "max_sources", 5),
            "include_rss": bool(data.get("include_rss", True)),
        },
    )


def _read_node(data: ResearchGraphState, config: RunnableConfig) -> ResearchGraphState:
    state = graph_to_state(data)
    run_read_stage(state, on_stage=_runtime(config).get("on_stage"))
    return state_to_graph(state, _keep_counts(data))


def _analysts_node(data: ResearchGraphState, config: RunnableConfig) -> ResearchGraphState:
    runtime = _runtime(config)
    state = graph_to_state(data)
    complete = runtime["complete"] if "complete" in runtime else _studio_complete
    run_analysts_stage(
        state,
        complete=complete,
        max_analysts=_int(data, "max_analysts", 2),
        on_stage=runtime.get("on_stage"),
    )
    return state_to_graph(state, _keep_counts(data))


def _human_feedback_node(data: ResearchGraphState) -> ResearchGraphState:
    """No-op. Studio edits state here, then resumes."""
    return data


def _write_node(data: ResearchGraphState, config: RunnableConfig) -> ResearchGraphState:
    runtime = _runtime(config)
    state = graph_to_state(data)
    run_write_stage(
        state,
        complete=runtime["complete"] if "complete" in runtime else _studio_complete,
        on_stage=runtime.get("on_stage"),
    )
    return state_to_graph(state, _keep_counts(data))


def _critic_node(data: ResearchGraphState, config: RunnableConfig) -> ResearchGraphState:
    runtime = _runtime(config)
    state = graph_to_state(data)
    run_critic_stage(
        state,
        complete=runtime["complete"] if "complete" in runtime else _studio_complete,
        on_stage=runtime.get("on_stage"),
    )
    return state_to_graph(state, _keep_counts(data))


def _finalize_node(data: ResearchGraphState, config: RunnableConfig) -> ResearchGraphState:
    state = graph_to_state(data)
    run_finalize_stage(state, on_stage=_runtime(config).get("on_stage"))
    return state_to_graph(state, _keep_counts(data))


def _after_search(data: ResearchGraphState) -> str:
    return "finalize" if data.get("error") else "read"


def _after_analysts(data: ResearchGraphState) -> str:
    return "finalize" if data.get("error") else "write"


def _after_write(data: ResearchGraphState) -> str:
    if data.get("error") or data.get("source_briefing"):
        return "finalize"
    return "critic"


def _after_feedback(data: ResearchGraphState) -> str:
    if data.get("error"):
        return "finalize"
    if str(data.get("human_feedback") or "").strip().lower() in {"revise", "retry", "again"}:
        return "analysts"
    return "write"


def _keep_counts(data: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "max_analysts": _int(data, "max_analysts", 2),
        "max_sources": _int(data, "max_sources", 5),
        "include_rss": bool(data.get("include_rss", True)),
    }


def _default_fetch_json(url: str) -> object:
    from ultron.integrations.http import get_json

    return get_json(url)


def _default_fetch_text(url: str) -> str:
    from ultron.integrations.http import get_text

    return get_text(url)


def _studio_complete(system: str, user: str) -> str:
    from ultron.config import load_settings
    from ultron.llm.factory import build_provider

    settings = load_settings()
    provider = build_provider(settings)
    if provider is None:
        raise ProviderError("the language-model extra is not installed")
    response = provider.chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        [],
        max(settings.llm.timeout_s, settings.research.complete_timeout_s),
    )
    text = (response.text or "").strip()
    if not text:
        raise ProviderError("The model gave me nothing to say.")
    return text
