"""Deep research: official sources, allowlist, writer/critic pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from ultron.errors import ProviderError, ToolError
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.research.analysts import bound_analyst_count, fallback_analysts, parse_analysts
from ultron.research.nodes import research_graph_snapshot
from ultron.research.pipeline import PipelineState, parse_score, parse_verdict, run_pipeline
from ultron.research.sources import allowed_source_url, format_hits, rss_hits, wikipedia_hits
from ultron.router.workflows import match_workflow
from ultron.tools.research import DeepResearch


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


def _rss(title: str = "New photosynthesis study") -> str:
    return (
        '<?xml version="1.0"?><rss><channel>'
        f"<item><title>{title}</title>"
        "<link>https://www.bbc.co.uk/news/science-123</link>"
        "<description>Scientists published a photosynthesis paper.</description>"
        "</item></channel></rss>"
    )


def test_allowed_source_url_rejects_unsafe_targets() -> None:
    assert allowed_source_url("https://en.wikipedia.org/wiki/X") is True
    assert allowed_source_url("https://www.bbc.co.uk/news/x") is True
    assert allowed_source_url("http://en.wikipedia.org/wiki/X") is False
    assert allowed_source_url("https://evil.example/wiki") is False
    assert allowed_source_url("https://127.0.0.1/secret") is False
    assert allowed_source_url("file:///etc/passwd") is False
    assert allowed_source_url("https://user:pw@en.wikipedia.org/wiki/X") is False


def test_wikipedia_and_rss_hits() -> None:
    wiki = wikipedia_hits("photosynthesis", _wiki_fetch)
    assert wiki and wiki[0].title == "Photosynthesis"
    assert "wikipedia.org" in wiki[0].url
    news = rss_hits("photosynthesis", lambda _url: _rss())
    assert news and "photosynthesis" in news[0].title.lower()
    assert allowed_source_url(news[0].url)
    text = format_hits(wiki + news)
    assert "Photosynthesis" in text and "bbc.co.uk" in text


def test_rss_drops_off_allowlist_links() -> None:
    xml = (
        '<?xml version="1.0"?><rss><channel><item>'
        "<title>photosynthesis leak</title>"
        "<link>https://evil.example/p</link>"
        "<description>photosynthesis</description>"
        "</item></channel></rss>"
    )
    hits = rss_hits("photosynthesis", lambda _url: xml)
    assert hits
    assert hits[0].url == ""


def test_pipeline_happy_path_does_not_call_writer_without_sources() -> None:
    called: list[str] = []

    def complete(system: str, user: str) -> str:
        called.append(system)
        if "critic" in system.lower():
            return (
                "Score: 8/10\nStrengths:\n- clear\n\n"
                "Areas to Improve:\n- more\n\nOne line verdict:\nGood."
            )
        return (
            "Introduction\n\nPhotosynthesis feeds plants.\n\n"
            "- Finding one\n- Finding two\n- Finding three\n\n"
            "Conclusion\n\nSources\nhttps://en.wikipedia.org/wiki/Photosynthesis"
        )

    stages: list[tuple[str, str]] = []
    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        fetch_text=lambda _url: _rss(),
        complete=complete,
        on_stage=lambda name, status, _detail: stages.append((name, status)),
    )
    assert state.ok
    assert "search" in state.stages and "write" in state.stages and "critic" in state.stages
    assert "analysts" in state.stages
    assert len(state.analysts) == 2
    assert "8" in state.spoken and "panel" in state.spoken
    assert "Good" in state.spoken
    assert "analyst viewpoints" in state.spoken
    assert "super-secret" not in state.spoken
    assert called and "critic" in called[-1].lower()
    assert ("search", "ok") in stages
    assert ("write", "ok") in stages
    assert ("critic", "ok") in stages


def test_pipeline_skips_writer_when_search_is_empty() -> None:
    called: list[str] = []

    def boom(_url: str) -> object:
        raise ToolError("offline")

    state = run_pipeline(
        "photosynthesis",
        fetch_json=boom,
        fetch_text=boom,
        complete=lambda _s, _u: called.append("x") or "nope",
        include_rss=True,
    )
    assert state.ok is False
    assert called == []
    assert "offline" in state.error or "reliable sources" in state.error


def test_pipeline_fails_without_a_model() -> None:
    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        fetch_text=lambda _url: _rss(),
        complete=None,
        include_rss=False,
    )
    assert state.ok is False
    assert "language model" in state.error


def test_pipeline_writer_provider_error() -> None:
    def fail(_system: str, _user: str) -> str:
        raise ProviderError("Ollama is down")

    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        complete=fail,
        include_rss=False,
    )
    assert state.ok
    assert state.source_briefing
    assert "Ollama" in state.feedback


def test_deep_research_publishes_the_full_report_for_the_panel() -> None:
    seen: list[object] = []

    def complete(system: str, _user: str) -> str:
        if "critic" in system.lower():
            return (
                "Score: 7/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\n"
                "One line verdict:\nSolid briefing."
            )
        return (
            "Introduction\n\nPhotosynthesis feeds plants from sunlight.\n\n"
            "Key Findings\n- a\n- b\n- c\n\nConclusion\nDone."
        )

    tool = DeepResearch(
        fetch_json=_wiki_fetch,
        fetch_text=lambda _url: _rss(),
        complete=complete,
        on_report=seen.append,
    )
    result = tool.run(tool.parse({"query": "photosynthesis"}))
    assert result.ok
    assert seen
    state = seen[0]
    assert getattr(state, "report", "").startswith("Introduction")
    assert "Solid briefing" in getattr(state, "feedback", "")


def test_deep_research_tool_speaks_a_briefing() -> None:
    def complete(system: str, user: str) -> str:
        if "critic" in system.lower():
            return (
                "Score: 7/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\nOne line verdict:\nOK."
            )
        assert "https://en.wikipedia.org/wiki/Photosynthesis" in user
        return "Introduction\n\nLight becomes sugar.\n\nKey Findings\n- a\n- b\n- c\n\nConclusion"

    tool = DeepResearch(
        fetch_json=_wiki_fetch,
        fetch_text=lambda _url: _rss(),
        complete=complete,
        include_rss=True,
    )
    result = tool.run(tool.parse({"query": "photosynthesis"}))
    assert result.ok
    assert "7" in result.message
    assert "sk-" not in result.message


def test_deep_research_can_save_a_note(tmp_path: Path) -> None:
    store = Store(Database(tmp_path / "ultron.db"))

    def complete(system: str, _user: str) -> str:
        if "critic" in system.lower():
            return (
                "Score: 6/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\nOne line verdict:\nOK."
            )
        return "Introduction\n\nNoted report body.\n\n- a\n- b\n- c\n\nConclusion"

    tool = DeepResearch(
        fetch_json=_wiki_fetch,
        complete=complete,
        store=store,
        include_rss=False,
    )
    result = tool.run(tool.parse({"query": "photosynthesis", "save_note": True}))
    assert result.ok
    assert "note" in result.message.lower()
    notes = store.list_notes()
    assert notes and "Noted report body" in notes[0].body


def test_note_it_workflow_does_not_steal_wikipedia_research() -> None:
    wiki = match_workflow("research photosynthesis and note it")
    assert wiki is not None and wiki[0].tool == "research_topic"
    deep = match_workflow("deep research fusion energy and note it")
    assert deep is not None and deep[0].tool == "deep_research"
    assert deep[0].args["save_note"] is True
    assert match_workflow("research report on fusion and note it")[0].tool == "deep_research"
    noted = match_workflow("deep research fusion energy with 2 analysts and note it")
    assert noted is not None and noted[0].tool == "deep_research"
    assert noted[0].args["query"] == "fusion energy"
    assert noted[0].args["max_analysts"] == 2
    assert noted[0].args["save_note"] is True


def test_deep_research_rejects_short_query() -> None:
    tool = DeepResearch(complete=lambda _s, _u: "x")
    with pytest.raises(ValidationError):
        tool.parse({"query": "x"})


@pytest.mark.parametrize(
    ("text", "score"),
    [
        ("Score: 8/10\nStrengths:\n- clear", "8"),
        ("**Score:** 7 out of 10\nVerdict: ok", "7"),
        ("Rating: 6.5/10", "6.5"),
        ("<think>Score: 1/10</think>\nScore: 8/10", "8"),
        ("no numbers here", ""),
    ],
)
def test_parse_score_accepts_common_formats(text: str, score: str) -> None:
    assert parse_score(text) == score


def test_parse_verdict_reads_the_last_line() -> None:
    feedback = "Score: 7/10\nOne line verdict:\nSolid briefing from official sources."
    assert parse_verdict(feedback) == "Solid briefing from official sources."


def test_spoken_uses_report_body_and_critic_verdict() -> None:
    def complete(system: str, _user: str) -> str:
        if "critic" in system.lower():
            return (
                "**Score:** 7 out of 10\nStrengths:\n- structured\n\n"
                "Areas to Improve:\n- thin\n\nOne line verdict:\nSolid briefing."
            )
        return (
            "# Research Report: Fusion\n## Introduction\n"
            "Fusion joins light nuclei to release energy.\n\n"
            "Key Findings\n- one\n\nConclusion\nDone."
        )

    state = run_pipeline(
        "fusion energy",
        fetch_json=_wiki_fetch,
        complete=complete,
        include_rss=False,
    )
    assert state.ok
    assert "critic" in state.stages
    assert "7" in state.spoken
    assert "Solid briefing" in state.spoken
    assert "Fusion joins" in state.spoken
    assert "Research Report" not in state.spoken


def test_empty_critic_is_marked_failed_but_report_still_stands() -> None:
    def complete(system: str, _user: str) -> str:
        if "critic" in system.lower():
            return "   "
        return "Introduction\n\nPhotosynthesis feeds plants from sunlight and air.\n"

    stages: list[tuple[str, str]] = []
    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        complete=complete,
        include_rss=False,
        on_stage=lambda name, status, _detail: stages.append((name, status)),
    )
    assert state.ok
    assert "critic" not in state.stages
    assert ("critic", "failed") in stages
    assert "empty" in state.feedback.lower()
    assert "notes on the panel" in state.spoken


def test_parse_analysts_reads_labeled_and_json() -> None:
    labeled = (
        "Name: Ada Lovelace\nRole: Mathematician\nAffiliation: Notes\nFocus: algorithms\n\n"
        "Name: Ben Field\nRole: Engineer\nAffiliation: Plant\nFocus: reactors"
    )
    parsed = parse_analysts(labeled, topic="fusion", count=2)
    assert parsed[0].name == "Ada Lovelace"
    assert parsed[1].role == "Engineer"
    json_text = (
        '[{"name": "Cara", "role": "Historian", "affiliation": "Archive", "focus": "origins"}]'
    )
    one = parse_analysts(json_text, topic="fusion", count=2)
    assert one[0].name == "Cara"
    assert len(one) == 2
    assert one[1].name == "Subject specialist"
    assert parse_analysts("nonsense", topic="fusion", count=2) == fallback_analysts("fusion", 2)
    assert bound_analyst_count(9) == 3
    assert bound_analyst_count(0) == 1


def test_pipeline_uses_stock_analysts_without_a_planner_call() -> None:
    seen: list[str] = []

    def complete(system: str, user: str) -> str:
        seen.append(system)
        if "critic" in system.lower():
            return (
                "Score: 8/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\nOne line verdict:\nGood."
            )
        assert "Subject specialist" in user
        return (
            "Introduction\n\nPhotosynthesis feeds plants from sunlight and air.\n\n"
            "Insights from Subject specialist\nNumbers help.\n\nConclusion\nDone."
        )

    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        complete=complete,
        include_rss=False,
        max_analysts=2,
    )
    assert state.ok
    assert [item.name for item in state.analysts] == [
        "Subject specialist",
        "Field practitioner",
    ]
    assert all("planner" not in item.lower() for item in seen)
    assert "critic" in seen[-1].lower()


def test_write_timeout_falls_back_to_the_sources() -> None:
    def complete(system: str, _user: str) -> str:
        if "critic" in system.lower():
            raise AssertionError("critic should not run after a source briefing")
        raise ProviderError("Ollama took too long to answer (qwen3.5:4b).")

    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        complete=complete,
        include_rss=False,
    )
    assert state.ok
    assert state.source_briefing
    assert "photosynthesis" in state.report.lower()
    assert "stalled" in state.feedback.lower()
    assert "critic" not in state.stages


def test_one_analyst_skips_the_planner_call() -> None:
    seen: list[str] = []

    def complete(system: str, _user: str) -> str:
        seen.append(system)
        if "critic" in system.lower():
            return (
                "Score: 7/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\nOne line verdict:\nOK."
            )
        return "Introduction\n\nPhotosynthesis feeds plants from sunlight and air.\n"

    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        complete=complete,
        include_rss=False,
        max_analysts=1,
    )
    assert state.ok
    assert state.analysts == ()
    assert "analysts" not in state.stages
    assert all("planner" not in item.lower() for item in seen)


def test_analyst_model_error_falls_back_and_still_writes() -> None:
    def complete(system: str, _user: str) -> str:
        if "planner" in system.lower():
            raise ProviderError("planner offline")
        if "critic" in system.lower():
            return (
                "Score: 6/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\nOne line verdict:\nOK."
            )
        return "Introduction\n\nPhotosynthesis feeds plants from sunlight and air.\n"

    state = run_pipeline(
        "photosynthesis",
        fetch_json=_wiki_fetch,
        complete=complete,
        include_rss=False,
    )
    assert state.ok
    assert state.analysts == fallback_analysts("photosynthesis", 2)


def test_deep_research_arg_can_skip_analysts() -> None:
    seen: list[object] = []

    def complete(system: str, _user: str) -> str:
        if "critic" in system.lower():
            return (
                "Score: 7/10\nStrengths:\n- a\n\nAreas to Improve:\n- b\n\nOne line verdict:\nOK."
            )
        return "Introduction\n\nPhotosynthesis feeds plants from sunlight and air.\n"

    tool = DeepResearch(
        fetch_json=_wiki_fetch,
        complete=complete,
        include_rss=False,
        max_analysts=2,
        on_report=seen.append,
    )
    result = tool.run(tool.parse({"query": "photosynthesis", "max_analysts": 1}))
    assert result.ok
    assert seen
    state = seen[0]
    assert isinstance(state, PipelineState)
    assert state.analysts == ()


def test_research_graph_snapshot_lights_the_current_node() -> None:
    nodes = research_graph_snapshot(["search", "read"], current="analysts", status="running")
    by_name = {item["name"]: item["status"] for item in nodes}
    assert by_name["search"] == "ok"
    assert by_name["read"] == "ok"
    assert by_name["analysts"] == "running"
    assert by_name["write"] == "pending"
    assert list(by_name) == ["search", "read", "analysts", "write", "critic", "finalize"]


def test_research_modules_do_not_import_langgraph() -> None:
    root = Path(__file__).resolve().parents[1] / "ultron" / "research"
    linear = "\n".join(
        (root / name).read_text(encoding="utf-8")
        for name in ("pipeline.py", "sources.py", "analysts.py")
    )
    lowered = linear.lower()
    assert "from langgraph" not in lowered
    assert "import langgraph." not in lowered
    assert "from langchain" not in lowered
    assert "import langchain" not in lowered
