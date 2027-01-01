"""Turn retrieved passages into a spoken answer. The text comes only from the file."""

from __future__ import annotations

from ultron.rag.index import Hit

NO_EVIDENCE = "No evidence found in your documents."


def grounded_answer(hits: list[Hit]) -> str:
    """Best passage plus file and page. Empty hits → the no-evidence sentence."""
    if not hits:
        return NO_EVIDENCE
    best = hits[0]
    snippet = clip_text(best.text, 280)
    return f"{snippet} ({best.name}, page {best.page})"


def clip_text(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return (text[:cut] if cut > limit // 2 else text[:limit]).rstrip() + "…"
