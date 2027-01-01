"""Pack page text into overlapping passages. Each passage keeps its starting page."""

from __future__ import annotations


def chunk_pages(
    pages: list[tuple[int, str]],
    size: int = 800,
    overlap: int = 100,
) -> list[tuple[int, str]]:
    """``pages`` is (1-based page, text). Returns (page, passage).

    Newlines are kept so a table row (subject + marks) stays on one line. Long
    lines still split on word boundaries.
    """
    if size < 1:
        raise ValueError("chunk size must be positive")
    overlap = max(0, min(overlap, size - 1))
    out: list[tuple[int, str]] = []
    for page, text in pages:
        for piece in _pack(_lines(text), size, overlap):
            out.append((page, piece))
    return out


def _lines(text: str) -> list[str]:
    lines = [" ".join(raw.split()) for raw in text.splitlines()]
    lines = [line for line in lines if line]
    if lines:
        return lines
    cleaned = " ".join(text.split())
    return [cleaned] if cleaned else []


def _pack(lines: list[str], size: int, overlap: int) -> list[str]:
    pieces: list[str] = []
    buf: list[str] = []
    used = 0

    def flush() -> None:
        nonlocal buf, used
        if not buf:
            return
        pieces.append("\n".join(buf))
        if overlap == 0:
            buf, used = [], 0
            return
        keep: list[str] = []
        kept = 0
        for line in reversed(buf):
            extra = len(line) + (1 if keep else 0)
            if keep and kept + extra > overlap:
                break
            keep.append(line)
            kept += extra
        buf = list(reversed(keep))
        used = sum(len(line) for line in buf) + max(0, len(buf) - 1)

    for line in lines:
        if len(line) > size:
            if buf:
                flush()
                buf, used = [], 0
            pieces.extend(_split_long(line, size, overlap))
            continue
        extra = len(line) + (1 if buf else 0)
        if buf and used + extra > size:
            flush()
            extra = len(line) + (1 if buf else 0)
            if buf and used + extra > size:
                buf, used = [], 0
                extra = len(line)
        buf.append(line)
        used += extra
    if buf:
        pieces.append("\n".join(buf))
    return pieces


def _split_long(text: str, size: int, overlap: int) -> list[str]:
    out: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind(" ", start, end)
            if cut > start + size // 2:
                end = cut
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return out
