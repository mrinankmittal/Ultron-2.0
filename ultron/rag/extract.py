"""Turn a file into (page, text) pairs. Page numbers are 1-based."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SUPPORTED = {".txt", ".md", ".markdown", ".pdf", ".docx"}

_HAS_WORD = re.compile(r"[A-Za-z]{3,}")
_HAS_DIGIT = re.compile(r"\d")


def extract(path: Path) -> list[tuple[int, str]]:
    """Read one file. Missing optional readers skip that type with a log line."""
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md", ".markdown"}:
        return _plain(path)
    if suffix == ".pdf":
        return _pdf(path)
    if suffix == ".docx":
        return _docx(path)
    raise ValueError(f"unsupported document type {path.suffix!r}")


def _plain(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    return [(1, text)] if text else []


def tidy_text(text: str) -> str:
    """Rejoin lines that a PDF wrapped in the middle of a sentence or hyphen."""
    lines = [" ".join(raw.split()) for raw in text.splitlines() if raw.strip()]
    if not lines:
        return ""
    out = [lines[0]]
    for line in lines[1:]:
        prev = out[-1]
        if _should_join(prev, line):
            out[-1] = prev + line if prev.endswith("-") else f"{prev} {line}"
        else:
            out.append(line)
    return "\n".join(out)


def _should_join(prev: str, line: str) -> bool:
    if prev.endswith("-") and line[:1].isalpha():
        return True
    if prev.endswith((".", "?", "!", ":")):
        return False
    if re.match(r"^(\d+\.|[a-z]\.|[-•])\s", line):
        return False
    if re.match(r"^\d{2,}\s+[A-Z]", line):
        return False
    if line[:1].islower():
        return True
    if len(prev) >= 50:
        return True
    return prev.isupper() and line[:1].isupper() and len(prev) < 80


def _pdf(path: Path) -> list[tuple[int, str]]:
    try:
        from pypdf import PdfReader
    except ImportError:
        log.warning("pypdf is not installed; skipping %s", path.name)
        return []
    pages: list[tuple[int, str]] = []
    reader = PdfReader(str(path))
    for index, page in enumerate(reader.pages, start=1):
        text = _pdf_page(page)
        if text:
            pages.append((index, text))
    return pages


def _pdf_page(page: Any) -> str:
    """Prefer layout text when it keeps table cells on the same line."""
    extract_text = page.extract_text
    default = str(extract_text() or "").strip()
    layout = ""
    try:
        layout = str(extract_text(extraction_mode="layout") or "").strip()
    except TypeError:
        layout = ""
    if _table_rows(layout) > _table_rows(default):
        chosen = layout
    elif layout.count("\n") > default.count("\n") and len(layout) >= int(len(default) * 0.8):
        chosen = layout
    else:
        chosen = default or layout
    return tidy_text(chosen)


def _table_rows(text: str) -> int:
    """Lines that mix a word and a number — typical of a marks or data row."""
    return sum(
        1 for line in text.splitlines() if _HAS_WORD.search(line) and _HAS_DIGIT.search(line)
    )


def _docx(path: Path) -> list[tuple[int, str]]:
    try:
        from docx import Document
    except ImportError:
        log.warning("python-docx is not installed; skipping %s", path.name)
        return []
    document = Document(str(path))
    parts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [" ".join(cell.text.split()) for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    if not parts:
        return []
    return [(1, tidy_text("\n".join(parts)))]
