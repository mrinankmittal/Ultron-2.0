"""Analyze a YouTube video or local recording; ask follow-ups against that transcript."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import Field

from ultron.media_intel.pipeline import (
    CompleteFn,
    IndexFn,
    MediaState,
    MeetingSession,
    ObtainFn,
    StageFn,
    TranscribeFn,
    run_pipeline,
)
from ultron.memory.store import Store
from ultron.rag.cite import NO_EVIDENCE
from ultron.rag.explain import answer_from_documents
from ultron.rag.index import DocumentIndex
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

ReportFn = Callable[[MediaState], None]


class AnalyzeMediaArgs(ToolArgs):
    source: str = Field(min_length=3, max_length=500)
    save_note: bool = False
    language: Literal["english", "hinglish", "auto"] = "english"


class AskMeetingArgs(ToolArgs):
    query: str = Field(min_length=2, max_length=500)


class AnalyzeMedia(Tool[AnalyzeMediaArgs]):
    """Transcript, notes, and a panel report from a YouTube link or local recording."""

    name = "analyze_media"
    risk = Risk.SAFE
    timeout_s = 180.0
    Args = AnalyzeMediaArgs

    def __init__(
        self,
        *,
        work_dir: Path,
        documents_dir: Path,
        obtain: ObtainFn | None = None,
        transcribe: TranscribeFn | None = None,
        complete: CompleteFn | None = None,
        index: IndexFn | None = None,
        documents: DocumentIndex | None = None,
        store: Store | None = None,
        session: MeetingSession | None = None,
        max_seconds: int = 600,
        prefer_captions: bool = True,
        captions: Callable[[str], str] | None = None,
        on_stage: StageFn | None = None,
        on_report: ReportFn | None = None,
    ) -> None:
        self._work_dir = work_dir
        self._documents_dir = documents_dir
        self._obtain = obtain
        self._transcribe = transcribe
        self._complete = complete
        self._index = index
        self._documents = documents
        self._store = store
        self._session = session if session is not None else MeetingSession()
        self._max_seconds = max_seconds
        self._prefer_captions = prefer_captions
        self._captions = captions
        self._on_stage = on_stage
        self._on_report = on_report

    def run(self, args: AnalyzeMediaArgs) -> ToolResult:
        language = "english" if args.language == "auto" else args.language
        state = run_pipeline(
            args.source,
            work_dir=self._work_dir,
            documents_dir=self._documents_dir,
            obtain=self._obtain,
            transcribe=self._transcribe,
            complete=self._complete,
            index=self._index or self._index_path,
            language=language,
            max_seconds=self._max_seconds,
            prefer_captions=self._prefer_captions,
            captions=self._captions,
            on_stage=self._on_stage,
        )
        if not state.ok:
            return ToolResult.failed(state.error or "I could not analyze that recording.")
        if state.indexed_name:
            self._session.last_name = state.indexed_name
        if self._on_report is not None:
            self._on_report(state)
        spoken = state.spoken
        if args.save_note:
            spoken += " " + self._save(state)
        return ToolResult.done(spoken)

    def _index_path(self, path: Path) -> str:
        if self._documents is None:
            return path.name
        self._documents.index_path(path)
        return path.name

    def _save(self, state: MediaState) -> str:
        if self._store is None:
            return "I could not save a note because memory is not loaded."
        self._store.add_note(state.report[:2000])
        added = 0
        for line in _task_lines(state.action_items)[:5]:
            self._store.add_task(line[:200])
            added += 1
        if added:
            word = "task" if added == 1 else "tasks"
            return f"I saved the notes and {added} {word}."
        return "I saved the notes as a note."


class AskMeeting(Tool[AskMeetingArgs]):
    """Answer from the latest indexed meeting transcript only."""

    name = "ask_meeting"
    risk = Risk.SAFE
    Args = AskMeetingArgs

    def __init__(
        self,
        index: DocumentIndex,
        session: MeetingSession | None = None,
    ) -> None:
        self._index = index
        self._session = session if session is not None else MeetingSession()

    def run(self, args: AskMeetingArgs) -> ToolResult:
        name = self._session.last_name or self._index.latest_name()
        if not name:
            return ToolResult.failed("I have not analyzed a meeting yet.")
        query = _meeting_query(args.query)
        hits = [hit for hit in self._index.search(query) if hit.name == name]
        if not hits:
            hits = self._index.passages_for(name, limit=8)
        spoken = answer_from_documents(args.query, hits)
        return ToolResult.done(spoken or NO_EVIDENCE)


def _meeting_query(query: str) -> str:
    text = " ".join(query.lower().split())
    aliases = {
        "what did they decide": "key decisions",
        "what were the decisions": "key decisions",
        "what are the decisions": "key decisions",
        "what were the action items": "action items",
        "what are the action items": "action items",
        "action items": "action items",
    }
    return aliases.get(text, query)


def _task_lines(block: str) -> list[str]:
    found: list[str] = []
    for raw in (block or "").splitlines():
        line = raw.strip().lstrip("-*•").strip()
        if len(line) < 4 or line.lower() == "none":
            continue
        found.append(line)
    return found
