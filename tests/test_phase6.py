"""Phase 6 acceptance: index a folder, cited answer, no evidence, LLM still answers."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_rag import _pdf_bytes
from ultron.config import Settings
from ultron.core.assistant import Assistant
from ultron.events import EventBus, Reply, TextInput
from ultron.llm.orchestrator import Answer
from ultron.memory.db import Database
from ultron.rag.cite import NO_EVIDENCE
from ultron.rag.embed import HashEmbedder
from ultron.rag.index import DocumentIndex
from ultron.tools.documents import document_tools
from ultron.tools.registry import Registry


class _SpyLLM:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.explained: list[str] = []

    def ask(self, text: str, cancel=None, allow_tools=None) -> Answer:  # type: ignore[no-untyped-def]
        self.asked.append(text)
        return Answer(text="Paris.", seconds=0.01)

    def explain(self, question: str, evidence: str, cancel=None) -> Answer:  # type: ignore[no-untyped-def]
        self.explained.append(evidence)
        return Answer(
            text="The reactor uses only distilled water as its coolant.",
            seconds=0.01,
        )

    @property
    def describe(self) -> str:
        return "spy"


def _run(assistant: Assistant, text: str) -> None:
    assistant.start()
    try:
        assistant.handle(TextInput(text=text))
    finally:
        assistant.stop(timeout=2)


def _docs(tmp_path: Path) -> Path:
    folder = tmp_path / "documents"
    folder.mkdir()
    (folder / "reactor-manual.pdf").write_bytes(
        _pdf_bytes(
            [
                "Cover: reactor operations manual.",
                "The reactor coolant is distilled water only.",
            ]
        )
    )
    return folder


def test_question_is_answered_with_a_citation(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    pytest.importorskip("pypdf")
    folder = _docs(tmp_path)
    settings.rag.documents_dir = folder
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, folder)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    assistant.start()
    try:
        assistant.handle(TextInput(text="index my documents"))
        assert replies and "Indexed" in replies[0]
        replies.clear()
        assistant.handle(TextInput(text="what coolant does the reactor use"))
    finally:
        assistant.stop(timeout=2)
    assert replies
    assert "distilled water" in replies[0].lower()
    assert "reactor-manual.pdf" in replies[0]
    assert "page 2" in replies[0]
    assert spy.asked == []


def test_unindexed_topic_says_no_evidence(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    pytest.importorskip("pypdf")
    folder = _docs(tmp_path)
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(folder)
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings, bus, registry=Registry(document_tools(index, folder)), documents=index
    )
    _run(assistant, "search my documents for the president of mars")
    assert replies == [NO_EVIDENCE]


def test_unrelated_world_question_still_reaches_the_model(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    pytest.importorskip("pypdf")
    folder = _docs(tmp_path)
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(folder)
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, folder)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "what is the capital of France")
    assert spy.asked == ["what is the capital of France"]
    assert replies == ["Paris."]


def test_uploaded_file_answers_a_later_question(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "documents"
    dest.mkdir()
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    name, passages = index.ingest_bytes(
        "notes.md",
        b"The workshop coolant is argon gas only.\n",
        dest,
        max_bytes=2048,
    )
    assert name == "notes.md" and passages >= 1
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, dest)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "what coolant does the workshop use")
    assert spy.asked == []
    assert replies and "argon" in replies[0].lower() and "notes.md" in replies[0]


def test_marks_question_reads_the_subject_row(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "documents"
    dest.mkdir()
    (dest / "result.md").write_text(
        "MARKS STATEMENT CUM CERTIFICATE\n"
        "301 ENGLISH CORE 54 15 69 SIXTY NINE C2\n"
        "041 MATHEMATICS 80 20 100 NINETY A1\n",
        encoding="utf-8",
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(dest)
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, dest)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "how many marks are there in english")
    assert spy.asked == []
    assert replies
    assert "english" in replies[0].lower()
    assert "69" in replies[0] or "sixty nine" in replies[0].lower()
    assert "result.md" in replies[0]


def test_what_does_the_document_say_uses_the_latest_file(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "documents"
    dest.mkdir()
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.ingest_bytes(
        "notes.md",
        b"The workshop coolant is argon gas only.\n",
        dest,
        max_bytes=2048,
    )
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, dest)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "what does the document say")
    assert spy.asked == []
    assert replies and "argon" in replies[0].lower() and "notes.md" in replies[0]


def test_mashed_topic_reads_the_matching_passage(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "documents"
    dest.mkdir()
    (dest / "preface.md").write_text(
        "This textbook covers many diseases of the eye and the visual pathway.\n",
        encoding="utf-8",
    )
    (dest / "retina.md").write_text(
        "Age-related macular degeneration is a leading cause of vision loss in older adults.\n",
        encoding="utf-8",
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(dest)
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, dest)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "tell me what is maculardegeneration")
    assert spy.asked == []
    assert replies
    assert "macular degeneration" in replies[0].lower()
    assert "retina.md" in replies[0]
    assert "textbook covers many diseases" not in replies[0].lower()
    assert "Paris" not in replies[0]


def test_more_details_stays_on_the_last_question(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "documents"
    dest.mkdir()
    (dest / "aging.md").write_text(
        "Prior to the angiography procedure, patients will be briefed on the details "
        "of the test, the benefits and risks.\n",
        encoding="utf-8",
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(dest)
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, dest)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "sure give me more details")
    assert spy.asked == ["sure give me more details"]
    assert replies == ["Paris."]
    assert "angiography" not in replies[0].lower()


def test_mention_is_not_sold_as_the_definition(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "documents"
    dest.mkdir()
    (dest / "aging.md").write_text(
        "Age-related changes may lead to diseases such as macular degeneration.\n"
        "Ginkgo may also help treat heart disease, strokes, dementia, "
        "leg cramps, macular degeneration, tinnitus, and diabetes.\n",
        encoding="utf-8",
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(dest)
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, dest)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "what is macular degeneration")
    assert spy.asked == ["what is macular degeneration"]
    assert replies == ["Paris."]
    assert "ginkgo" not in replies[0].lower()
    assert "such as macular" not in replies[0].lower()


def test_parent_question_stays_on_the_file(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "documents"
    dest.mkdir()
    (dest / "Anti-Ragging By Parent.md").write_text(
        "ONLINE AFFIDAVIT BY THE PARENT/ GUARDIAN CONCERNING "
        "REGULATIONS DIRECTIVE FOR BANNING RAGGING AND ANTI-RAGGING MEASURES\n"
        "I have perused the Regulations and am aware as to what constitutes ragging.\n"
        "My ward will not indulge in any behaviour that may be constituted as ragging.\n",
        encoding="utf-8",
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(dest)
    spy = _SpyLLM()
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(document_tools(index, dest)),
        documents=index,
        orchestrator=spy,  # type: ignore[arg-type]
    )
    _run(assistant, "what is the role of parents in this")
    assert spy.asked == []
    assert replies
    assert "affidavit" in replies[0].lower() or "parent" in replies[0].lower()
    assert "Anti-Ragging By Parent.md" in replies[0]
    assert "Paris" not in replies[0]
