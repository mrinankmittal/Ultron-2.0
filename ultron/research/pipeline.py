"""Search → read → analysts → write → critic. Linear by default; LangGraph optional."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ultron.errors import ProviderError, ToolError
from ultron.research.analysts import (
    Analyst,
    bound_analyst_count,
    fallback_analysts,
    format_analysts,
)
from ultron.research.sources import SourceHit, format_hits, rss_hits, wikipedia_hits

JsonFetcher = Callable[[str], object]
TextFetcher = Callable[[str], str]
CompleteFn = Callable[[str, str], str]
StageFn = Callable[[str, str, str], None]

log = logging.getLogger(__name__)

WRITER_SYSTEM = (
    "You are an expert research writer. Write clear, structured and insightful reports. "
    "Use only the research provided. Do not invent sources or facts."
)
WRITER_USER = """Write a detailed research report on the topic below.

Topic: {topic}

Research Gathered:
{research}

Structure the report as:
- Introduction
- Key Findings (minimum 3 well-explained points)
- Conclusion
- Sources (list all URLs found in the research)

Keep the whole report under 180 words. Use a blank line between sections.
Be factual and professional."""

WRITER_USER_ANALYSTS = """Write a detailed research report on the topic below.

Topic: {topic}

Analyst viewpoints to cover (one section each after the introduction):
{analysts}

Research Gathered:
{research}

Structure the report as:
- Introduction
{insight_headings}
- Conclusion
- Sources (list all URLs found in the research)

Keep the whole report under 180 words. Use a blank line between sections.
Be factual and professional. Do not invent sources."""

CRITIC_SYSTEM = (
    "You are a sharp and constructive research critic. Be honest and specific. "
    "The report was written from a short official briefing (Wikipedia and news headlines), "
    "not a journal review. Score clarity, structure, and faithfulness to those sources. "
    "Do not punish missing papers, short length, or having only one or two sources."
)
CRITIC_USER = """Review the research report below.

Report:
{report}

Scoring guide:
- 8 to 10: structured, factual, sources listed, no invented facts
- 5 to 7: usable but thin, missing a section, or slightly vague
- 1 to 4: empty, invented facts, or off-topic

Respond in this exact format:

Score: X/10

Strengths:
- ...
- ...

Areas to Improve:
- ...
- ...

One line verdict:
..."""

_SCORE = re.compile(
    r"(?:score|rating)\s*[:\-]?\s*(?:\*\*)?\s*(\d+(?:\.\d+)?)\s*(?:\*\*)?\s*"
    r"(?:/\s*10|out of\s*10)",
    re.IGNORECASE,
)
_VERDICT = re.compile(r"(?:one[\s-]*line\s+)?verdict\s*:\s*(.+)", re.IGNORECASE)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_HEADING_MARK = re.compile(r"#{1,6}\s*")
_SECTION_TITLES = frozenset(
    {
        "introduction",
        "key findings",
        "conclusion",
        "sources",
        "research report",
        "analysts",
        "analyst viewpoints",
    }
)


@dataclass(slots=True)
class PipelineState:
    topic: str
    sources: tuple[SourceHit, ...] = ()
    search_results: str = ""
    scraped_content: str = ""
    analysts: tuple[Analyst, ...] = ()
    report: str = ""
    feedback: str = ""
    spoken: str = ""
    error: str = ""
    source_briefing: bool = False
    stages: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.report) and not self.error


def run_pipeline(
    topic: str,
    *,
    fetch_json: JsonFetcher,
    fetch_text: TextFetcher | None = None,
    complete: CompleteFn | None = None,
    include_rss: bool = True,
    max_sources: int = 5,
    max_analysts: int = 2,
    on_stage: StageFn | None = None,
    use_langgraph: bool = False,
    langsmith: bool = False,
    langsmith_api_key: str = "",
    langsmith_project: str = "ultron-research",
) -> PipelineState:
    """Run search → read → optional analysts → write → critic. ``complete`` must not run tools."""
    state = PipelineState(topic=topic.strip())
    if len(state.topic) < 2:
        state.error = "I need a longer topic to research."
        return state
    if use_langgraph:
        from ultron.research.graph import langgraph_available, run_graph_pipeline

        if langgraph_available():
            return run_graph_pipeline(
                state.topic,
                fetch_json=fetch_json,
                fetch_text=fetch_text,
                complete=complete,
                include_rss=include_rss,
                max_sources=max_sources,
                max_analysts=max_analysts,
                on_stage=on_stage,
                langsmith=langsmith,
                langsmith_api_key=langsmith_api_key,
                langsmith_project=langsmith_project,
            )
        log.info("LangGraph extra is not installed; using the linear research path")

    if not run_search_stage(
        state,
        fetch_json=fetch_json,
        fetch_text=fetch_text,
        include_rss=include_rss,
        max_sources=max_sources,
        on_stage=on_stage,
    ):
        return state
    run_read_stage(state, on_stage=on_stage)
    run_analysts_stage(state, complete=complete, max_analysts=max_analysts, on_stage=on_stage)
    if not run_write_stage(state, complete=complete, on_stage=on_stage):
        return state
    if not state.source_briefing:
        run_critic_stage(state, complete=complete, on_stage=on_stage)
    run_finalize_stage(state, on_stage=on_stage)
    return state


def run_search_stage(
    state: PipelineState,
    *,
    fetch_json: JsonFetcher,
    fetch_text: TextFetcher | None,
    include_rss: bool,
    max_sources: int,
    on_stage: StageFn | None,
) -> bool:
    _emit(on_stage, "search", "running", state.topic)
    try:
        wiki = wikipedia_hits(state.topic, fetch_json, limit=1)
        news: list[SourceHit] = []
        if include_rss and fetch_text is not None:
            news = rss_hits(state.topic, fetch_text, limit=max(0, max_sources - len(wiki)))
        sources = (wiki + news)[:max_sources]
    except ToolError as exc:
        state.error = str(exc)
        _emit(on_stage, "search", "failed", state.error)
        return False
    if not sources:
        state.error = f"I could not find reliable sources for {state.topic}."
        _emit(on_stage, "search", "failed", state.error)
        return False
    state.sources = tuple(sources)
    state.search_results = format_hits(sources)
    state.stages.append("search")
    _emit(on_stage, "search", "ok", f"{len(sources)} source(s)")
    return True


def run_read_stage(state: PipelineState, *, on_stage: StageFn | None) -> None:
    _emit(on_stage, "read", "running", "official extracts")
    state.scraped_content = _reader_block(state.sources)
    state.stages.append("read")
    _emit(on_stage, "read", "ok", "Wikipedia and official RSS")


def research_block(state: PipelineState) -> str:
    return _clip(
        f"SEARCH RESULTS:\n{state.search_results}\n\n"
        f"DETAILED SOURCE CONTENT:\n{state.scraped_content}",
        1800,
    )


def run_analysts_stage(
    state: PipelineState,
    *,
    complete: CompleteFn | None,
    max_analysts: int,
    on_stage: StageFn | None,
) -> None:
    _ = complete
    _choose_analysts(state, max_analysts, on_stage)


def run_write_stage(
    state: PipelineState,
    *,
    complete: CompleteFn | None,
    on_stage: StageFn | None,
) -> bool:
    if complete is None:
        state.error = (
            "I can't write a research report without the language model. "
            "Install .[llm] and start Ollama."
        )
        _emit(on_stage, "write", "failed", state.error)
        return False
    _emit(on_stage, "write", "running", "drafting")
    try:
        state.report = complete(
            WRITER_SYSTEM, _writer_user(state.topic, research_block(state), state.analysts)
        )
    except (ProviderError, ToolError) as exc:
        if state.sources:
            state.report = _fallback_report(state)
            state.feedback = f"I wrote this from the sources because the model stalled ({exc})."
            state.source_briefing = True
            state.stages.append("write")
            _emit(on_stage, "write", "ok", "source briefing")
            log.warning("research writer fell back to sources: %s", exc)
            return True
        state.error = _write_error(exc)
        _emit(on_stage, "write", "failed", state.error)
        return False
    if not state.report.strip():
        if state.sources:
            state.report = _fallback_report(state)
            state.feedback = "The model gave an empty draft, so I used the sources."
            state.source_briefing = True
            state.stages.append("write")
            _emit(on_stage, "write", "ok", "source briefing")
            return True
        state.error = "The model gave me an empty report."
        _emit(on_stage, "write", "failed", state.error)
        return False
    state.stages.append("write")
    _emit(on_stage, "write", "ok", state.report)
    return True


def run_critic_stage(
    state: PipelineState,
    *,
    complete: CompleteFn | None,
    on_stage: StageFn | None,
) -> None:
    if complete is None:
        return
    _emit(on_stage, "critic", "running", "reviewing")
    try:
        raw = complete(CRITIC_SYSTEM, CRITIC_USER.format(report=state.report))
    except (ProviderError, ToolError) as exc:
        state.feedback = f"The critic could not run ({exc})."
        _emit(on_stage, "critic", "failed", state.feedback)
        return
    state.feedback = _clean_model_text(raw)
    if not state.feedback:
        state.feedback = "The critic returned an empty review."
        _emit(on_stage, "critic", "failed", state.feedback)
        return
    state.stages.append("critic")
    _emit(on_stage, "critic", "ok", state.feedback)


def run_finalize_stage(state: PipelineState, *, on_stage: StageFn | None = None) -> None:
    if state.report and not state.spoken:
        state.spoken = _spoken(state)
    status = "ok" if state.ok else "failed"
    detail = "report ready" if state.ok else (state.error or "stopped")
    if "finalize" not in state.stages:
        state.stages.append("finalize")
    _emit(on_stage, "finalize", status, detail)


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return (text[:cut] if cut > limit // 2 else text[:limit]).rstrip() + "…"


def _reader_block(sources: Sequence[SourceHit]) -> str:
    """The 'read' stage: official extracts already in the hits. No HTML scrape."""
    parts: list[str] = []
    for hit in sources:
        header = hit.title
        if hit.url:
            header += f" ({hit.url})"
        parts.append(f"{header}\n{hit.snippet}")
    return "\n\n".join(parts)


def _spoken(state: PipelineState) -> str:
    lead = _first_paragraph(state.report) or f"I finished a research report on {state.topic}."
    parts = [lead.rstrip(" .")]
    score = parse_score(state.feedback)
    verdict = parse_verdict(state.feedback)
    if score:
        parts.append(f"Critic score: {score} out of 10")
    if verdict:
        parts.append(verdict.rstrip(" .")[:100])
    elif state.feedback and not score:
        parts.append("The critic left notes on the panel")
    if len(state.analysts) >= 2:
        parts.append(f"{len(state.analysts)} analyst viewpoints")
    parts.append("The full report is on the panel")
    return ". ".join(parts) + "."


def parse_score(feedback: str) -> str:
    match = _SCORE.search(_clean_model_text(feedback))
    return match.group(1) if match else ""


def parse_verdict(feedback: str) -> str:
    match = _VERDICT.search(_clean_model_text(feedback))
    if not match:
        return ""
    line = match.group(1).strip().strip("*").strip()
    return line.splitlines()[0].strip()[:220]


def _clean_model_text(text: str) -> str:
    return _THINK.sub("", text or "").strip()


def _first_paragraph(report: str) -> str:
    text = _HEADING_MARK.sub("", _clean_model_text(report)).replace("**", "")
    if not text:
        return ""
    picked = ""
    for raw in text.splitlines():
        line = " ".join(raw.split()).strip().rstrip(":")
        if not line:
            if picked:
                break
            continue
        lower = line.lower()
        if lower in _SECTION_TITLES or lower.startswith("research report"):
            continue
        for title in (
            "introduction ",
            "key findings ",
            "insights from ",
            "conclusion ",
            "sources ",
        ):
            if lower.startswith(title):
                line = line[len(title) :].lstrip(":- ").strip()
                break
        if len(line) < 24:
            continue
        picked = line
        break
    if len(picked) > 420:
        cut = picked.rfind(" ", 0, 420)
        picked = (picked[:cut] if cut > 200 else picked[:420]).rstrip(" ,;:") + "."
    return picked


def _choose_analysts(
    state: PipelineState,
    max_analysts: int,
    on_stage: StageFn | None,
) -> None:
    count = bound_analyst_count(max_analysts)
    if count < 2:
        return
    _emit(on_stage, "analysts", "running", f"{count} viewpoints")
    # Stock personas only — a planner model call was starving the writer on this GPU.
    state.analysts = fallback_analysts(state.topic, count)
    _emit(on_stage, "analysts", "ok", ", ".join(item.name for item in state.analysts))
    state.stages.append("analysts")


def _write_error(exc: BaseException) -> str:
    text = str(exc).strip()
    lowered = text.lower()
    if "took too long" in lowered or "timeout" in lowered:
        return text or "Ollama took too long to write the report."
    if "not running" in lowered:
        return text
    return f"I can't reach the language model right now. {text}".strip()


def _fallback_report(state: PipelineState) -> str:
    findings: list[str] = []
    for hit in state.sources[:4]:
        snippet = _clip(" ".join(hit.snippet.split()), 220)
        findings.append(f"- {hit.title}: {snippet}")
    intro = " ".join((state.sources[0].snippet if state.sources else state.topic).split())
    urls = [hit.url for hit in state.sources if hit.url]
    return (
        f"Introduction\n\n{_clip(intro, 360)}\n\n"
        f"Key Findings\n\n"
        + ("\n".join(findings) or f"- Official sources on {state.topic}.")
        + "\n\nConclusion\n\n"
        "This briefing uses Wikipedia and official news extracts only. "
        "The local model did not finish a full draft.\n\n"
        "Sources\n\n" + ("\n".join(urls) if urls else "Wikipedia")
    )


def _writer_user(topic: str, research: str, analysts: Sequence[Analyst]) -> str:
    if not analysts:
        return WRITER_USER.format(topic=topic, research=research)
    headings = "\n".join(f"- Insights from {item.name} ({item.role})" for item in analysts)
    return WRITER_USER_ANALYSTS.format(
        topic=topic,
        research=research,
        analysts=format_analysts(tuple(analysts)),
        insight_headings=headings,
    )


def _emit(on_stage: StageFn | None, name: str, status: str, detail: str) -> None:
    if on_stage is not None:
        on_stage(name, status, detail)
