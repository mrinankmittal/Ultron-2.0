"""Extraction, chunking, hashing retrieval, and grounded citations."""

from __future__ import annotations

from pathlib import Path

import pytest

from ultron.memory.db import Database
from ultron.rag.chunk import chunk_pages
from ultron.rag.cite import NO_EVIDENCE, grounded_answer
from ultron.rag.embed import HashEmbedder, content_overlap, query_keys
from ultron.rag.explain import (
    answer_from_documents,
    attach_citation,
    extractive_answer,
    is_follow_up,
    is_grounded,
    is_mere_mention,
    refers_to_document,
)
from ultron.rag.extract import extract, tidy_text
from ultron.rag.index import DocumentIndex, Hit
from ultron.rag.ingest import safe_filename, write_upload
from ultron.tools.documents import IndexDocuments, SearchDocuments, UploadDocuments


def _pdf_bytes(pages: list[str]) -> bytes:
    """Minimal multi-page PDF whose text pypdf can read."""

    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    kids = " ".join(f"{3 + i} 0 R" for i in range(len(pages)))
    font_id = 3 + 2 * len(pages)
    objects = [
        "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>\nendobj\n",
    ]
    for i, text in enumerate(pages):
        page_id = 3 + i
        content_id = 3 + len(pages) + i
        stream = f"BT /F1 12 Tf 72 720 Td ({esc(text)}) Tj ET"
        objects.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>\n"
            "endobj\n"
        )
        objects.append(
            f"{content_id} 0 obj\n<< /Length {len(stream.encode('latin-1'))} >>\n"
            f"stream\n{stream}\nendstream\nendobj\n"
        )
    objects.append(
        f"{font_id} 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )
    body = "%PDF-1.1\n" + "".join(objects)
    offsets = [0]
    cursor = len("%PDF-1.1\n")
    for obj in objects:
        offsets.append(cursor)
        cursor += len(obj)
    xref = ["xref\n", f"0 {len(offsets)}\n", "0000000000 65535 f \n"]
    xref.extend(f"{off:010d} 00000 n \n" for off in offsets[1:])
    xref_pos = cursor
    tail = (
        "".join(xref)
        + f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    )
    return (body + tail).encode("latin-1")


def _index(tmp_path: Path) -> tuple[DocumentIndex, Path]:
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "notes.md").write_text(
        "Workshop checklist: bring the spare badge.\n", encoding="utf-8"
    )
    (folder / "reactor-manual.pdf").write_bytes(
        _pdf_bytes(
            [
                "Cover: reactor operations manual.",
                "The reactor coolant is distilled water only.",
            ]
        )
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    files, passages = index.index_folder(folder)
    assert files == 2 and passages >= 2
    return index, folder


def test_docx_extraction(tmp_path: Path) -> None:
    docx = pytest.importorskip("docx")
    path = tmp_path / "note.docx"
    document = docx.Document()
    document.add_paragraph("The spare badge is in drawer three.")
    table = document.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Subject"
    table.rows[0].cells[1].text = "Marks"
    table.rows[1].cells[0].text = "English Core"
    table.rows[1].cells[1].text = "69"
    document.save(path)
    pages = extract(path)
    assert pages and "drawer three" in pages[0][1]
    assert "English Core" in pages[0][1] and "69" in pages[0][1]


def test_plain_and_pdf_extraction(tmp_path: Path) -> None:
    text_path = tmp_path / "a.md"
    text_path.write_text("hello from markdown", encoding="utf-8")
    assert extract(text_path) == [(1, "hello from markdown")]
    pdf_path = tmp_path / "b.pdf"
    pdf_path.write_bytes(_pdf_bytes(["page one text", "page two coolant"]))
    pypdf = pytest.importorskip("pypdf")
    pages = extract(pdf_path)
    assert pypdf is not None
    assert len(pages) == 2
    assert pages[0][0] == 1 and "page one" in pages[0][1].lower()
    assert pages[1][0] == 2 and "coolant" in pages[1][1].lower()


def test_chunking_keeps_the_page_number() -> None:
    pages = [(2, "word " * 200)]
    chunks = chunk_pages(pages, size=80, overlap=10)
    assert len(chunks) > 1
    assert all(page == 2 for page, _text in chunks)


def test_chunking_keeps_a_table_row() -> None:
    page = "301 ENGLISH CORE 54 15 69 SIXTY NINE C2\n041 MATHEMATICS 80 20 100 NINETY A1\n" + (
        "note " * 80
    )
    chunks = chunk_pages([(1, page)], size=120, overlap=20)
    assert any("ENGLISH CORE" in text and "69" in text for _page, text in chunks)


def test_search_finds_a_mashed_topic_word(tmp_path: Path) -> None:
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "preface.md").write_text(
        "This textbook covers many diseases of the eye and the visual pathway.\n",
        encoding="utf-8",
    )
    (folder / "retina.md").write_text(
        "Age-related macular degeneration is a leading cause of vision loss in older adults.\n",
        encoding="utf-8",
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(folder)
    hits = index.search("tell me what is maculardegeneration")
    assert hits
    assert "macular degeneration" in hits[0].text.lower()
    assert hits[0].name == "retina.md"


def test_index_answers_with_file_and_page(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    index, _folder = _index(tmp_path)
    hits = index.search("what coolant does the reactor use")
    assert hits
    assert hits[0].name == "reactor-manual.pdf"
    assert hits[0].page == 2
    assert "distilled water" in hits[0].text.lower()
    spoken = grounded_answer(hits)
    assert "reactor-manual.pdf" in spoken
    assert "page 2" in spoken
    assert "distilled water" in spoken.lower()


def test_unrelated_query_is_no_evidence(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    index, folder = _index(tmp_path)
    assert index.search("who is the president of mars") == []
    result = SearchDocuments(index).run(SearchDocuments.Args(query="president of mars"))
    assert result.ok and result.message == NO_EVIDENCE
    listed = IndexDocuments(index, folder).run(IndexDocuments.Args())
    assert listed.ok and "2 files" in listed.message


def test_content_overlap_requires_a_real_word() -> None:
    assert content_overlap("reactor coolant", "The reactor coolant is distilled water")
    assert not content_overlap("president of mars", "The reactor coolant is distilled water")
    assert content_overlap("role of parents", "ONLINE AFFIDAVIT BY THE PARENT / GUARDIAN")
    assert content_overlap(
        "tell me what is maculardegeneration",
        "Age-related macular degeneration is a leading cause of vision loss.",
    )
    atoms, pairs = query_keys("maculardegeneration")
    assert ("macular", "degeneration") in pairs or any(
        left == "macular" and right == "degeneration" for left, right in pairs
    )


def test_tidy_text_rejoins_wrapped_pdf_lines() -> None:
    text = tidy_text(
        "REGULATIONS DIRECTIVE FOR BANNING RAGGING AND ANTI-\n"
        "RAGGING MEASURES\n"
        "301 ENGLISH CORE 54 15 69 SIXTY NINE C2\n"
        "041 MATHEMATICS 80 20 100 NINETY A1\n"
    )
    assert "ANTI-RAGGING MEASURES" in text
    assert "ENGLISH CORE" in text
    english = next(line for line in text.splitlines() if "ENGLISH" in line)
    assert "MATHEMATICS" not in english


def test_upload_is_copied_chunked_and_searchable(tmp_path: Path) -> None:
    dest = tmp_path / "documents"
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    name, passages = index.ingest_bytes(
        r"..\..\secret.md",
        b"The workshop coolant is argon gas only.\n",
        dest,
        max_bytes=1024,
    )
    assert name == "secret.md"
    assert passages >= 1
    assert (dest / "secret.md").is_file()
    assert not (tmp_path / "secret.md").exists()
    hits = index.search("what coolant does the workshop use")
    assert hits and "argon" in hits[0].text.lower()


def test_a_file_missing_embeddings_is_indexed_again(tmp_path: Path) -> None:
    dest = tmp_path / "documents"
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.ingest_bytes(
        "notes.md",
        b"The reactor coolant is distilled water.\n",
        dest,
        max_bytes=1024,
    )
    index.db.execute("DELETE FROM embeddings")
    name, passages = index.ingest_path(dest / "notes.md", dest, max_bytes=1024)
    chunks = index.db.fetchone("SELECT COUNT(*) FROM chunks")
    embeddings = index.db.fetchone("SELECT COUNT(*) FROM embeddings")
    assert name == "notes.md" and passages >= 1
    assert chunks is not None and embeddings is not None
    assert int(chunks[0]) == int(embeddings[0]) == passages


def test_upload_rejects_an_unsupported_type(tmp_path: Path) -> None:
    dest = tmp_path / "documents"
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    try:
        index.ingest_bytes("payload.exe", b"MZ", dest, max_bytes=1024)
    except ValueError as exc:
        assert "cannot read" in str(exc).lower() or ".exe" in str(exc)
    else:
        raise AssertionError("exe upload should fail")
    assert safe_filename(r"C:\tmp\notes.PDF") == "notes.pdf"
    try:
        write_upload(dest, "empty.md", b"", max_bytes=1024)
    except ValueError as exc:
        assert "empty" in str(exc)
    else:
        raise AssertionError("empty upload should fail")


def test_upload_tool_indexes_a_picked_file(tmp_path: Path) -> None:
    dest = tmp_path / "documents"
    source = tmp_path / "outside" / "manual.md"
    source.parent.mkdir()
    source.write_text("The reactor coolant is distilled water only.\n", encoding="utf-8")
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    tool = UploadDocuments(index, dest, max_bytes=1024, picker=lambda: [source])
    result = tool.run(tool.parse({}))
    assert result.ok
    assert "Indexed" in result.message and "manual.md" in result.message
    assert "ask me about it" in result.message.lower()
    assert (dest / "manual.md").read_text(encoding="utf-8").startswith("The reactor")
    assert index.search("reactor coolant")


def test_passing_mention_is_not_a_definition() -> None:
    mention = "Age-related changes may lead to diseases such as macular degeneration."
    listing = (
        "It may also help treat heart disease, strokes, dementia, Raynaud’s disease, "
        "head injuries, leg cramps, macular degeneration, tinnitus, and diabetes."
    )
    assert is_mere_mention(mention, "what is macular degeneration")
    assert is_mere_mention(listing, "what is macular disease")
    assert not is_mere_mention(
        "Age-related macular degeneration is a leading cause of vision loss in older adults.",
        "what is macular degeneration",
    )
    spoken = answer_from_documents(
        "what is macular degeneration",
        [
            Hit("Medical_Book.pdf", "x", 83, mention, 0.8),
            Hit("Medical_Book.pdf", "x", 85, listing, 0.7),
        ],
    )
    assert spoken is None
    assert is_mere_mention("Jaundice is the first symptom in 90% of patients.", "what is Jaundice")
    assert is_follow_up("sure give me more details")
    assert is_follow_up("sure")
    assert not is_follow_up("Give a paragraph for jaundice")


def test_definition_is_spoken_ahead_of_a_mention() -> None:
    mention = Hit(
        "Medical_Book.pdf",
        "x",
        15,
        "Abnormal growths—tumors, cysts, abscesses, scar tissue and accessory organs—can be found.",
        0.9,
    )
    definition = Hit(
        "Medical_Book.pdf",
        "x",
        26,
        "An abscess is an enclosed collection of liquefied tissue, known as pus, "
        "somewhere in the body.",
        0.4,
    )
    spoken = answer_from_documents("what is Abscess", [mention, definition])
    assert spoken is not None
    assert "enclosed collection" in spoken.lower()
    assert "scar tissue" not in spoken.lower()
    follicles = Hit(
        "Medical_Book.pdf",
        "x",
        40,
        "Sebaceous follicles —A structure found within the skin that houses the "
        "oil-producing glands and hair follicles, where pimples form.",
        0.9,
    )
    glands = Hit(
        "Medical_Book.pdf",
        "x",
        28,
        "Sebaceous glands—Tiny structures in the skin that produce oil (sebum). "
        "If they become plugged, sebum collects inside.",
        0.4,
    )
    spoken = answer_from_documents("what is Sebaceous Glands", [follicles, glands])
    assert spoken is not None
    assert "produce oil" in spoken.lower()
    assert "pimples" not in spoken.lower()


def test_search_returns_the_definition_before_a_mention(tmp_path: Path) -> None:
    folder = tmp_path / "documents"
    folder.mkdir()
    (folder / "mention.md").write_text(
        "Abnormal growths, tumors, cysts, abscesses, and scar tissue can be found on the scan.\n",
        encoding="utf-8",
    )
    (folder / "define.md").write_text(
        "An abscess is an enclosed collection of liquefied tissue, known as pus, "
        "somewhere in the body.\n",
        encoding="utf-8",
    )
    index = DocumentIndex(Database(tmp_path / "ultron.db"), HashEmbedder())
    index.index_folder(folder)
    hits = index.search("what is abscess")
    assert hits
    assert "enclosed collection" in hits[0].text.lower()


def test_glossary_definition_is_read_as_a_paragraph() -> None:
    glossary = Hit(
        "Medical_Book.pdf",
        "x",
        17,
        "Jaundice—A condition that results in a yellow tint to the skin, eyes and body fluids. "
        "Bile retention in the liver, gallbladder and pancreas is the immediate cause. "
        "Calculus —Any type of hard concretion in the body.",
        0.4,
    )
    symptom = Hit(
        "Medical_Book.pdf",
        "x",
        492,
        "Jaundice is the first symptom in 90% of patients.",
        0.9,
    )
    spoken = answer_from_documents("what is Jaundice", [symptom, glossary])
    assert spoken is not None
    assert "yellow tint" in spoken.lower()
    assert "bile retention" in spoken.lower()
    assert "first symptom" not in spoken.lower()
    assert "Calculus" not in spoken
    assert "page 17" in spoken


def test_topic_question_does_not_read_the_book_preface() -> None:
    preface = Hit(
        "Medical_Book.pdf",
        "x",
        1,
        "This textbook covers many diseases of the eye and the visual pathway.",
        0.2,
    )
    topic = Hit(
        "Medical_Book.pdf",
        "x",
        214,
        "Age-related macular degeneration is a leading cause of vision loss in older adults.",
        0.9,
    )
    spoken = answer_from_documents("tell me what is maculardegeneration", [topic, preface])
    assert "macular degeneration" in spoken.lower()
    assert "textbook covers many diseases" not in spoken.lower()
    assert "page 214" in spoken


def test_overview_uses_the_opening_of_the_file_not_a_clipped_header() -> None:
    text = (
        "ONLINE AFFIDAVIT BY THE PARENT/ GUARDIAN CONCERNING "
        "REGULATIONS DIRECTIVE FOR BANNING RAGGING AND ANTI-RAGGING MEASURES\n"
        "I have perused the Regulations and am aware as to what constitutes ragging.\n"
        "My ward will not indulge in any behaviour that may be constituted as ragging.\n"
        "Pradesh Prohibition of Ragging leftover wrap.\n"
    )
    hits = [Hit("Anti-Ragging By Parent.pdf", "x", 1, text, 0.8)]
    spoken = answer_from_documents("what is this anti-ragging by parent about", hits)
    assert spoken is not None
    assert spoken.lower().startswith("online affidavit")
    assert "ragging" in spoken.lower()
    assert "pradesh prohibition" not in spoken.lower()
    assert "Anti-Ragging By Parent.pdf" in spoken
    assert refers_to_document("what is the role of parents in this")
    assert refers_to_document("what is it actually about")
    assert refers_to_document("explain the ragging in this pdf")


def test_extractive_answer_picks_the_subject_row() -> None:
    hits = [
        Hit("result.pdf", "x", 1, "MARKS STATEMENT CUM CERTIFICATE", 0.4),
        Hit(
            "result.pdf",
            "x",
            1,
            "301 ENGLISH CORE 54 15 69 SIXTY NINE C2\n041 MATHEMATICS 80 20 100 NINETY A1",
            0.5,
        ),
    ]
    spoken = extractive_answer("how many marks are there in english", hits)
    assert spoken is not None
    assert "ENGLISH" in spoken.upper()
    assert "69" in spoken or "SIXTY NINE" in spoken.upper()
    assert "MATHEMATICS" not in spoken.upper()
    assert "result.pdf" in spoken
    evidence = "301 ENGLISH CORE 54 15 69 SIXTY NINE C2"
    assert is_grounded("English Core is 69, sixty nine.", evidence, "how many marks in english")
    assert not is_grounded(
        "English is usually scored out of one hundred and most students do well.",
        evidence,
        "how many marks in english",
    )


def test_model_preamble_is_stripped_from_the_paragraph() -> None:
    hits = [Hit("notes.md", "x", 1, "The coolant is distilled water.", 1.0)]
    raw = (
        'Okay, here is a spoken paragraph: "The coolant used is distilled water '
        'and operators check it every hour."'
    )
    spoken = attach_citation(raw, hits)
    assert spoken.startswith("The coolant used")
    assert "Okay" not in spoken
    assert "notes.md" in spoken


def test_grounded_answer_empty() -> None:
    assert grounded_answer([]) == NO_EVIDENCE
    assert "notes.md" in grounded_answer([Hit("notes.md", "x", 1, "Bring the spare badge.", 0.9)])
