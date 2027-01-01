"""Meeting / video notes: allowlist, pipeline fakes, tool, router, no tutorial stack."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from ultron.errors import ProviderError, ToolError
from ultron.media_intel.audio import allowed_media_url, classify_source
from ultron.media_intel.captions import captions_to_text
from ultron.media_intel.extract import extract_notes, parse_extracts, parse_title_summary
from ultron.media_intel.pipeline import MediaState, MeetingSession, run_pipeline
from ultron.media_intel.transcribe import transcribe_media
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.rag.index import DocumentIndex
from ultron.router.workflows import match_workflow
from ultron.tools.media_intel import AnalyzeMedia, AskMeeting


def _obtain(_source: str, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    wav = dest / "audio.wav"
    wav.write_bytes(b"RIFF")
    return wav


def _transcript(_path: Path, _language: str) -> str:
    return (
        "We will ship Friday. Alice owns the docs. "
        "Should we invite legal? Bob will send the agenda."
    )


def _complete(_system: str, _user: str) -> str:
    return (
        "Title: Friday ship\n\nSummary:\n- Ship on Friday\n- Alice owns the docs\n\n"
        "Action items:\n- Alice writes the docs\n- Bob will send the agenda\n\n"
        "Key decisions:\n- Ship Friday\n\n"
        "Open questions:\n- Should we invite legal?"
    )


def test_allowed_media_url_rejects_unsafe_targets() -> None:
    assert allowed_media_url("https://youtu.be/dQw4w9WgXcQ") is True
    assert allowed_media_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is True
    assert allowed_media_url("https://www.youtube.com/shorts/abc") is True
    assert allowed_media_url("https://m.youtube.com/watch?v=abc") is True
    assert allowed_media_url("http://youtu.be/abc") is False
    assert allowed_media_url("https://evil.example/x.mp3") is False
    assert allowed_media_url("https://www.youtube.com/playlist?list=PLxx") is False
    assert allowed_media_url("https://www.youtube.com/@someone") is False
    assert allowed_media_url("https://user:pw@youtu.be/abc") is False
    assert allowed_media_url("file:///etc/passwd") is False
    assert allowed_media_url("https://127.0.0.1/secret") is False


def test_classify_source_rejects_missing_local_file(tmp_path: Path) -> None:
    missing = tmp_path / "nope.mp4"
    with pytest.raises(ToolError, match="could not find"):
        classify_source(str(missing))


def test_classify_source_accepts_existing_local_file(tmp_path: Path) -> None:
    path = tmp_path / "standup.wav"
    path.write_bytes(b"x")
    kind, value = classify_source(str(path))
    assert kind == "file"
    assert Path(value) == path.resolve()


def test_pipeline_happy_path_indexes_and_speaks_short(tmp_path: Path) -> None:
    indexed: list[str] = []

    def index(path: Path) -> str:
        indexed.append(path.name)
        assert "Transcript" in path.read_text(encoding="utf-8")
        return path.name

    stages: list[tuple[str, str]] = []
    state = run_pipeline(
        "https://youtu.be/dQw4w9WgXcQ",
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        obtain=_obtain,
        transcribe=_transcript,
        complete=_complete,
        index=index,
        on_stage=lambda name, status, _detail: stages.append((name, status)),
    )
    assert state.ok
    assert "audio" in state.stages and "transcribe" in state.stages
    assert "extract" in state.stages and "index" in state.stages
    assert state.title == "Friday ship"
    assert "Ship Friday" in state.decisions
    assert "panel" in state.spoken
    assert "super-secret" not in state.spoken
    assert len(state.spoken) < len(state.report)
    assert indexed and indexed[0].startswith("meeting-")
    assert ("audio", "ok") in stages
    assert ("extract", "ok") in stages
    assert list((tmp_path / "work").iterdir()) == []


def test_pipeline_fails_on_empty_transcript(tmp_path: Path) -> None:
    called: list[str] = []

    state = run_pipeline(
        "https://youtu.be/dQw4w9WgXcQ",
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        obtain=_obtain,
        transcribe=lambda *_a: "",
        complete=lambda s, u: called.append(s) or "nope",
    )
    assert state.ok is False
    assert called == []
    assert "speech" in state.error.lower()


def test_pipeline_keeps_transcript_when_model_is_down(tmp_path: Path) -> None:
    state = run_pipeline(
        "https://youtu.be/dQw4w9WgXcQ",
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        obtain=_obtain,
        transcribe=_transcript,
        complete=None,
        index=lambda path: path.name,
    )
    assert state.ok
    assert state.transcript
    assert "extract" not in state.stages
    assert "incomplete" in state.spoken
    assert "panel" in state.spoken


def test_pipeline_writer_provider_error_still_indexes(tmp_path: Path) -> None:
    def fail(_system: str, _user: str) -> str:
        raise ProviderError("Ollama is down")

    state = run_pipeline(
        "https://youtu.be/dQw4w9WgXcQ",
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        obtain=_obtain,
        transcribe=_transcript,
        complete=fail,
        index=lambda path: path.name,
    )
    assert state.ok
    assert state.indexed_name
    assert "incomplete" in state.spoken


def test_analyze_media_publishes_report_and_can_save_note(tmp_path: Path) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    seen: list[object] = []

    tool = AnalyzeMedia(
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        obtain=_obtain,
        transcribe=_transcript,
        complete=_complete,
        index=lambda path: path.name,
        store=store,
        on_report=seen.append,
    )
    result = tool.run(tool.parse({"source": "https://youtu.be/dQw4w9WgXcQ", "save_note": True}))
    assert result.ok
    assert seen
    state = seen[0]
    assert isinstance(state, MediaState)
    assert state.report.startswith("# Friday ship")
    notes = store.list_notes()
    assert notes and "Friday ship" in notes[0].body
    tasks = store.list_tasks()
    assert any("Alice" in task.title for task in tasks)


def test_analyze_media_skips_note_when_not_asked(tmp_path: Path) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    tool = AnalyzeMedia(
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        obtain=_obtain,
        transcribe=_transcript,
        complete=_complete,
        index=lambda path: path.name,
        store=store,
    )
    result = tool.run(tool.parse({"source": "https://youtu.be/dQw4w9WgXcQ"}))
    assert result.ok
    assert store.list_notes() == []
    assert store.list_tasks() == []


def test_analyze_media_rejects_short_source() -> None:
    tool = AnalyzeMedia(work_dir=Path("."), documents_dir=Path("."))
    with pytest.raises(ValidationError):
        tool.parse({"source": "ab"})


def test_hinglish_without_key_fails() -> None:
    with pytest.raises(ToolError, match="SARVAM_API_KEY"):
        transcribe_media(Path("missing.wav"), language="hinglish", sarvam_key="")


def test_note_it_workflow_routes_video_and_research() -> None:
    media = match_workflow("analyze this video https://youtu.be/dQw4w9WgXcQ and note it")
    assert media is not None and media[0].tool == "analyze_media"
    assert media[0].args["save_note"] is True
    assert "youtu.be/dQw4w9WgXcQ" in media[0].args["source"]
    deep = match_workflow("deep research fusion energy and note it")
    assert deep is not None and deep[0].tool == "deep_research"
    wiki = match_workflow("research photosynthesis and note it")
    assert wiki is not None and wiki[0].tool == "research_topic"


def test_ask_meeting_answers_from_indexed_notes(tmp_path: Path) -> None:
    index = DocumentIndex(Database(tmp_path / "ultron.db"))
    docs = tmp_path / "docs"
    docs.mkdir()
    path = docs / "meeting-friday-ship.md"
    path.write_text(
        "# Friday ship\n\n## Key decisions\n- Ship Friday\n\n## Transcript\nWe will ship Friday.\n",
        encoding="utf-8",
    )
    index.index_path(path)
    session = MeetingSession(last_name=path.name)
    tool = AskMeeting(index, session)
    result = tool.run(tool.parse({"query": "what did they decide"}))
    assert result.ok
    assert "Friday" in result.message


def test_ask_meeting_without_notes_fails(tmp_path: Path) -> None:
    tool = AskMeeting(DocumentIndex(Database(tmp_path / "ultron.db")))
    result = tool.run(tool.parse({"query": "what did they decide"}))
    assert result.ok is False
    assert "meeting" in result.message.lower()


def test_captions_skip_download_and_whisper(tmp_path: Path) -> None:
    def boom(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("should not download or transcribe")

    state = run_pipeline(
        "https://youtu.be/dQw4w9WgXcQ",
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        captions=lambda _url: (
            "We will ship Friday. Alice owns the docs and Bob will send the agenda."
        ),
        obtain=boom,  # type: ignore[arg-type]
        transcribe=boom,  # type: ignore[arg-type]
        complete=_complete,
        index=lambda path: path.name,
    )
    assert state.ok
    assert state.via == "captions"
    assert "captions" in state.stages
    assert "audio" not in state.stages
    assert "from the video captions" in state.spoken
    assert state.title == "Friday ship"


def test_empty_captions_fall_back_to_audio(tmp_path: Path) -> None:
    state = run_pipeline(
        "https://youtu.be/dQw4w9WgXcQ",
        work_dir=tmp_path / "work",
        documents_dir=tmp_path / "docs",
        captions=lambda _url: "",
        obtain=_obtain,
        transcribe=_transcript,
        complete=_complete,
        index=lambda path: path.name,
    )
    assert state.ok
    assert "audio" in state.stages
    assert state.via == "whisper"


def test_captions_to_text_dedupes_vtt() -> None:
    raw = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:03.000\nHello there\n\n"
        "00:00:03.000 --> 00:00:05.000\nHello there\n\n"
        "00:00:05.000 --> 00:00:07.000\n<c>We ship Friday</c>\n"
    )
    assert captions_to_text(raw) == "Hello there We ship Friday"


def test_extract_notes_is_one_model_call() -> None:
    calls: list[str] = []

    def complete(system: str, user: str) -> str:
        calls.append(system)
        return _complete(system, user)

    title, summary, actions, decisions, questions = extract_notes(
        "long enough transcript", complete
    )
    assert len(calls) == 1
    assert title == "Friday ship"
    assert "Alice" in actions
    assert "Ship Friday" in decisions
    assert "legal" in questions
    assert "Friday" in summary


def test_parse_notes_and_extracts() -> None:
    title, summary = parse_title_summary(
        "<think>x</think>\nTitle: Stand-up\n\nSummary:\n- One point\n- Two points"
    )
    assert title == "Stand-up"
    assert "One point" in summary
    actions, decisions, questions = parse_extracts(
        "Action items:\n- Alice writes\n\nKey decisions:\n- Ship\n\nOpen questions:\nNone"
    )
    assert "Alice" in actions
    assert "Ship" in decisions
    assert questions == ""


def test_file_stt_uses_the_fast_long_path(tmp_path: Path) -> None:
    import struct
    import wave

    from ultron.media_intel.transcribe import transcribe_wav
    from ultron.voice.stt import TranscriptResult

    path = tmp_path / "clip.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(struct.pack("<h", 0) * 1600)

    class Fast:
        def transcribe_long(self, _samples: object, _rate: int, language: str = "en") -> object:
            assert language == "en"
            return TranscriptResult(text="fast path")

        def transcribe(self, _samples: object, _rate: int) -> object:
            raise AssertionError("utterance path should not run")

    assert transcribe_wav(path, Fast()) == "fast path"


def test_media_intel_source_has_no_tutorial_stack() -> None:
    root = Path(__file__).resolve().parents[1] / "ultron"
    forbidden = ("langchain", "streamlit", "chromadb", "mistralai", "openai-whisper")
    files = (
        *(root / "media_intel").rglob("*.py"),
        root / "tools" / "media_intel.py",
    )
    for path in files:
        text = path.read_text(encoding="utf-8")
        for name in forbidden:
            assert name not in text, f"{path} mentions {name}"
