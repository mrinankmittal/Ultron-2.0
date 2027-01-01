"""Linear obtain → transcribe → extract → index pipeline (no LangChain)."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from ultron.errors import ProviderError, ToolError
from ultron.media_intel.audio import classify_source, obtain_audio
from ultron.media_intel.captions import fetch_youtube_captions
from ultron.media_intel.extract import clean_model_text, extract_notes
from ultron.rag.ingest import safe_filename

log = logging.getLogger(__name__)

CompleteFn = Callable[[str, str], str]
ObtainFn = Callable[[str, Path], Path]
TranscribeFn = Callable[[Path, str], str]
IndexFn = Callable[[Path], str]
StageFn = Callable[[str, str, str], None]
CaptionsFn = Callable[[str], str]


@dataclass(slots=True)
class MediaState:
    source: str
    language: str = "english"
    kind: str = ""
    title: str = ""
    transcript: str = ""
    summary: str = ""
    action_items: str = ""
    decisions: str = ""
    questions: str = ""
    report: str = ""
    spoken: str = ""
    error: str = ""
    indexed_name: str = ""
    via: str = ""
    truncated: bool = False
    max_seconds: int = 600
    stages: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.transcript) and not self.error


@dataclass(slots=True)
class MeetingSession:
    """In-process pointer to the last indexed transcript file name."""

    last_name: str = ""


def run_pipeline(
    source: str,
    *,
    work_dir: Path,
    documents_dir: Path,
    obtain: ObtainFn | None = None,
    transcribe: TranscribeFn | None = None,
    complete: CompleteFn | None = None,
    index: IndexFn | None = None,
    language: str = "english",
    max_seconds: int = 600,
    prefer_captions: bool = True,
    captions: CaptionsFn | None = None,
    on_stage: StageFn | None = None,
) -> MediaState:
    """Run the six tutorial *roles* on Ultron services. Temp audio is deleted after."""
    state = MediaState(
        source=source.strip(),
        language=language.strip().lower() or "english",
        max_seconds=max_seconds,
    )
    if len(state.source) < 3:
        state.error = "I need a YouTube link or a local audio or video file."
        return state

    job_dir = work_dir / datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    try:
        _run(
            state,
            job_dir,
            documents_dir,
            obtain,
            transcribe,
            complete,
            index,
            max_seconds,
            prefer_captions,
            captions,
            on_stage,
        )
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
    return state


def format_report(state: MediaState) -> str:
    parts = [f"# {state.title or 'Meeting notes'}"]
    if state.kind == "url":
        parts.append(f"Source: {state.source}")
    elif state.kind == "file":
        parts.append(f"Source: {Path(state.source).name}")
    parts.extend(
        [
            "",
            "## Summary",
            state.summary or "None",
            "",
            "## Action items",
            state.action_items or "None",
            "",
            "## Key decisions",
            state.decisions or "None",
            "",
            "## Open questions",
            state.questions or "None",
        ]
    )
    return "\n".join(parts).strip() + "\n"


def format_index_markdown(state: MediaState) -> str:
    return format_report(state) + "\n## Transcript\n\n" + state.transcript.strip() + "\n"


def _run(
    state: MediaState,
    job_dir: Path,
    documents_dir: Path,
    obtain: ObtainFn | None,
    transcribe: TranscribeFn | None,
    complete: CompleteFn | None,
    index: IndexFn | None,
    max_seconds: int,
    prefer_captions: bool,
    captions: CaptionsFn | None,
    on_stage: StageFn | None,
) -> None:
    try:
        state.kind, resolved = classify_source(state.source)
        state.source = resolved
    except ToolError as exc:
        state.error = str(exc)
        _emit(on_stage, "audio", "failed", state.error)
        return

    if _try_captions(state, job_dir, prefer_captions, captions, obtain, on_stage):
        _finish(state, documents_dir, complete, index, on_stage)
        return

    _emit(on_stage, "audio", "running", state.kind)
    getter = obtain or (lambda src, dest: obtain_audio(src, dest, max_seconds=max_seconds))
    try:
        wav = getter(state.source, job_dir)
    except ToolError as exc:
        state.error = str(exc)
        _emit(on_stage, "audio", "failed", state.error)
        return
    state.stages.append("audio")
    state.via = "whisper"
    state.truncated = state.kind == "url"
    _emit(on_stage, "audio", "ok", f"{state.kind}, first {max_seconds}s")

    if transcribe is None:
        state.error = "Speech recognition is off, so I cannot transcribe that recording."
        _emit(on_stage, "transcribe", "failed", state.error)
        return

    _emit(on_stage, "transcribe", "running", state.language)
    try:
        state.transcript = transcribe(Path(wav), state.language)
    except ToolError as exc:
        state.error = str(exc)
        _emit(on_stage, "transcribe", "failed", state.error)
        return
    if not state.transcript.strip():
        state.error = "I could not hear any speech in that recording."
        _emit(on_stage, "transcribe", "failed", state.error)
        return
    state.stages.append("transcribe")
    _emit(on_stage, "transcribe", "ok", f"{len(state.transcript)} characters")

    _finish(state, documents_dir, complete, index, on_stage)


def _try_captions(
    state: MediaState,
    job_dir: Path,
    prefer_captions: bool,
    captions: CaptionsFn | None,
    obtain: ObtainFn | None,
    on_stage: StageFn | None,
) -> bool:
    if not prefer_captions or state.kind != "url":
        return False
    getter = captions
    if getter is None:
        if obtain is not None:
            return False

        def getter(url: str) -> str:
            return fetch_youtube_captions(url, job_dir, language=state.language)

    _emit(on_stage, "captions", "running", state.source)
    try:
        text = getter(state.source)
    except ToolError as exc:
        log.info("captions skipped: %s", exc)
        _emit(on_stage, "captions", "failed", str(exc))
        return False
    if not (text or "").strip():
        _emit(on_stage, "captions", "failed", "none")
        return False
    state.transcript = text.strip()
    state.via = "captions"
    state.stages.append("captions")
    _emit(on_stage, "captions", "ok", f"{len(state.transcript)} characters")
    return True


def _finish(
    state: MediaState,
    documents_dir: Path,
    complete: CompleteFn | None,
    index: IndexFn | None,
    on_stage: StageFn | None,
) -> None:
    if complete is None:
        state.title = _fallback_title(state)
        _emit(on_stage, "extract", "failed", "language model unavailable")
    else:
        _emit(on_stage, "extract", "running", "notes")
        try:
            title, summary, actions, decisions, questions = extract_notes(
                state.transcript, complete
            )
        except (ProviderError, ToolError) as exc:
            state.title = _fallback_title(state)
            _emit(on_stage, "extract", "failed", str(exc))
        else:
            state.title = title or _fallback_title(state)
            state.summary = summary
            state.action_items = actions
            state.decisions = decisions
            state.questions = questions
            if not summary and not actions and not decisions:
                _emit(on_stage, "extract", "failed", "empty notes")
            else:
                state.stages.append("extract")
                _emit(on_stage, "extract", "ok", state.title)

    state.report = format_report(state)
    _emit(on_stage, "index", "running", "transcript")
    try:
        state.indexed_name = _write_and_index(state, documents_dir, index)
    except (OSError, ValueError, ToolError) as exc:
        log.warning("could not index meeting notes: %s", exc)
        _emit(on_stage, "index", "failed", str(exc))
    else:
        if state.indexed_name:
            state.stages.append("index")
            _emit(on_stage, "index", "ok", state.indexed_name)
        else:
            _emit(on_stage, "index", "failed", "not indexed")

    state.spoken = _spoken(state)


def _write_and_index(state: MediaState, documents_dir: Path, index: IndexFn | None) -> str:
    documents_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_filename(f"meeting-{_slug(state.title or 'notes')}.md")
    path = documents_dir / stem
    if path.exists():
        path = documents_dir / safe_filename(
            f"meeting-{_slug(state.title or 'notes')}-{datetime.now(UTC):%H%M%S}.md"
        )
    path.write_text(format_index_markdown(state), encoding="utf-8")
    if index is None:
        return path.name
    return index(path) or path.name


def _fallback_title(state: MediaState) -> str:
    if state.kind == "file":
        return (
            Path(state.source).stem.replace("_", " ").replace("-", " ").strip() or "Meeting notes"
        )
    return "Meeting notes"


def _slug(title: str) -> str:
    chars = [char.lower() if char.isalnum() else "-" for char in title.strip()]
    slug = "".join(chars).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return (slug or "notes")[:60]


def _spoken(state: MediaState) -> str:
    title = clean_model_text(state.title) or "Meeting notes"
    bullets = _first_bullets(state.summary, 2)
    parts = [title.rstrip(" .")]
    if bullets:
        parts.append(bullets)
    if state.via == "captions":
        parts.append("from the video captions")
    elif state.truncated and state.max_seconds:
        minutes = max(1, int(state.max_seconds) // 60)
        parts.append(f"I used the first {minutes} minutes")
    if "extract" not in state.stages:
        parts.append("I saved the transcript; notes are incomplete")
    parts.append("The full notes are on the panel")
    return ". ".join(parts) + "."


def _first_bullets(summary: str, limit: int) -> str:
    found: list[str] = []
    for raw in (summary or "").splitlines():
        line = raw.strip().lstrip("-*•").strip()
        if len(line) < 8:
            continue
        found.append(line[:160].rstrip(" ."))
        if len(found) >= limit:
            break
    return "; ".join(found)


def _emit(on_stage: StageFn | None, name: str, status: str, detail: str) -> None:
    if on_stage is not None:
        on_stage(name, status, detail)
