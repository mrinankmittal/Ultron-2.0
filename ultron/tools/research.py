"""Look up a topic on Wikipedia's official REST API and speak a short briefing."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from pydantic import Field

from ultron.errors import ToolError
from ultron.integrations.http import get_json, get_text
from ultron.memory.store import Store
from ultron.research.analysts import bound_analyst_count
from ultron.research.pipeline import CompleteFn, PipelineState, run_pipeline
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

Fetcher = Callable[[str], Any]
TextFetcher = Callable[[str], str]
StageFn = Callable[[str, str, str], None]
ReportFn = Callable[[PipelineState], None]


class ResearchArgs(ToolArgs):
    query: str = Field(min_length=2, max_length=200)


class ResearchTopic(Tool[ResearchArgs]):
    """A spoken briefing from Wikipedia, with the source named."""

    name = "research_topic"
    risk = Risk.SAFE
    timeout_s = 15.0
    Args = ResearchArgs

    def __init__(self, fetch: Fetcher | None = None) -> None:
        self._fetch = fetch or get_json

    def run(self, args: ResearchArgs) -> ToolResult:
        query = " ".join(args.query.split())
        try:
            page = self._page(query)
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        if page is None:
            return ToolResult.failed(f"I could not find a reliable page for {query}.")
        extract = " ".join(str(page.get("extract") or "").split())
        if not extract:
            return ToolResult.failed(f"The page for {query} had no summary.")
        if len(extract) > 900:
            cut = extract.rfind(" ", 0, 900)
            extract = (extract[:cut] if cut > 400 else extract[:900]).rstrip() + "."
        title = str(page.get("title") or query)
        url = str((page.get("content_urls") or {}).get("desktop", {}).get("page") or "")
        source = f" Source: {url}." if url else " Source: Wikipedia."
        return ToolResult.done(f"{title}. {extract}{source}")

    def _page(self, query: str) -> dict[str, Any] | None:
        title = query.replace(" ", "_")
        try:
            page = self._fetch(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title, safe='_')}"
            )
        except ToolError:
            page = None
        if isinstance(page, dict) and page.get("extract") and page.get("type") != "disambiguation":
            return page
        search = self._fetch(
            "https://en.wikipedia.org/w/api.php?action=opensearch&limit=1&namespace=0"
            f"&format=json&search={quote(query)}"
        )
        if not isinstance(search, list) or len(search) < 2 or not search[1]:
            return None
        found = str(search[1][0]).replace(" ", "_")
        page = self._fetch(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(found, safe='_')}"
        )
        return page if isinstance(page, dict) and page.get("extract") else None


class DeepResearchArgs(ToolArgs):
    query: str = Field(min_length=2, max_length=200)
    save_note: bool = False
    max_analysts: int | None = None


class DeepResearch(Tool[DeepResearchArgs]):
    """Official-source report with analyst viewpoints, then a critic score."""

    name = "deep_research"
    risk = Risk.SAFE
    timeout_s = 180.0
    Args = DeepResearchArgs

    def __init__(
        self,
        *,
        fetch_json: Fetcher | None = None,
        fetch_text: TextFetcher | None = None,
        complete: CompleteFn | None = None,
        store: Store | None = None,
        include_rss: bool = True,
        max_sources: int = 5,
        max_analysts: int = 2,
        use_langgraph: bool = False,
        langsmith: bool = False,
        langsmith_api_key: str = "",
        langsmith_project: str = "ultron-research",
        on_stage: StageFn | None = None,
        on_report: ReportFn | None = None,
    ) -> None:
        self._fetch_json = fetch_json or get_json
        self._fetch_text = fetch_text or get_text
        self._complete = complete
        self._store = store
        self._include_rss = include_rss
        self._max_sources = max_sources
        self._max_analysts = max_analysts
        self._use_langgraph = use_langgraph
        self._langsmith = langsmith
        self._langsmith_api_key = langsmith_api_key
        self._langsmith_project = langsmith_project
        self._on_stage = on_stage
        self._on_report = on_report

    def run(self, args: DeepResearchArgs) -> ToolResult:
        topic = " ".join(args.query.split())
        state = run_pipeline(
            topic,
            fetch_json=self._fetch_json,
            fetch_text=self._fetch_text,
            complete=self._complete,
            include_rss=self._include_rss,
            max_sources=self._max_sources,
            max_analysts=bound_analyst_count(
                args.max_analysts,
                default=self._max_analysts,
            ),
            on_stage=self._on_stage,
            use_langgraph=self._use_langgraph,
            langsmith=self._langsmith,
            langsmith_api_key=self._langsmith_api_key,
            langsmith_project=self._langsmith_project,
        )
        if not state.ok:
            return ToolResult.failed(state.error or f"I could not finish the report on {topic}.")
        if self._on_report is not None:
            self._on_report(state)
        spoken = state.spoken
        if args.save_note:
            if self._store is None:
                spoken += " I could not save a note because memory is not loaded."
            else:
                self._store.add_note(state.report[:2000])
                spoken += " I saved the report as a note."
        return ToolResult.done(spoken)
