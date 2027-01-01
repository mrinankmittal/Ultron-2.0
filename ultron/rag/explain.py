"""Turn retrieved passages into a spoken answer. Facts come only from the file."""

from __future__ import annotations

import re

from ultron.rag.cite import NO_EVIDENCE, clip_text
from ultron.rag.embed import query_keys, token_set, tokens
from ultron.rag.index import Hit

_EVIDENCE_CHARS = 3500
_STITCH_CHARS = 900
_SPAN_CHARS = 240
_NUMBER = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_FACT = re.compile(
    r"\b("
    r"how many|how much|kitne|kitna|"
    r"marks?|score|grade|percent|percentage|total|number|"
    r"what (is|are|was|were) the|when|date|who"
    r")\b",
    re.I,
)
_ABOUT_DOC = re.compile(
    r"\b("
    r"what does (it|this|the .{0,40} )?(document|file|pdf|affidavit) say|"
    r"what (is|does) (it|this)( actually)?( about)?|"
    r"what is this about|"
    r"(this|the|that|my) (document|file|pdf|upload|affidavit)|"
    r"(in|from|of|about) this( pdf| file| document)?"
    r"|"
    r"(uploaded|indexed) (document|file)|"
    r"explain (this|the|it)|"
    r"about this"
    r")\b",
    re.I,
)
_OVERVIEW = re.compile(
    r"\b(about|explain|what is this|what does|summar|in detail|in this pdf)\b",
    re.I,
)
_WHAT_IS = re.compile(
    r"\b(what(?:'s| is| are)|what kind of|tell me what|regarding|disease of)\b",
    re.I,
)
_DETAIL = re.compile(
    r"\b(more details|tell me more|in (more )?detail|a paragraph|explain (further|more))\b",
    re.I,
)
_FOLLOW_UP = re.compile(
    r"("
    r"\b(more details|tell me more|in (more )?detail|a paragraph|explain (further|more))\b"
    r"|^(sure|ok|okay|go on|continue|yes)\.?$"
    r")",
    re.I,
)
_SUCH_AS = re.compile(r"\b(such as|including|for example|e\.g\.)\b", re.I)
_GLOSSARY = re.compile(r"^[A-Z][A-Za-z0-9 /,'()]{2,40}\s*[—–-]")
_DETAIL_CHARS = 900
_DETAIL_SENTS = 6
_GENERIC_TOPIC = frozenset(
    {
        "document",
        "documents",
        "file",
        "files",
        "pdf",
        "upload",
        "uploaded",
        "affidavit",
        "about",
        "explain",
        "detail",
        "tell",
        "please",
        "actually",
        "really",
        "kind",
        "situation",
        "role",
        "parent",
        "guardian",
        "says",
        "book",
        "medical",
        "asking",
        "regarding",
        "disease",
        "diseases",
        "condition",
        "problem",
        "details",
        "paragraph",
    }
)
_SKIP_LINE = re.compile(
    r"(https?://|mailto:|amizone|\d{1,2}/\d{1,2}/\d{2,4})",
    re.I,
)
_WORD_NUMBER = re.compile(
    r"\b("
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
    r"eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundred"
    r")\b",
    re.I,
)


def format_evidence(hits: list[Hit]) -> str:
    """Numbered passages for the model. Truncated so the prompt stays small."""
    parts: list[str] = []
    used = 0
    for hit in hits:
        block = f"[{hit.name}, page {hit.page}]\n{hit.text.strip()}"
        if used and used + len(block) > _EVIDENCE_CHARS:
            break
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)


def stitch_paragraph(hits: list[Hit]) -> str:
    """No-model fallback: join the evidence into one paragraph plus a citation."""
    if not hits:
        return NO_EVIDENCE
    body = " ".join(clip_text(hit.text, 320) for hit in hits[:3])
    body = " ".join(body.split())
    if len(body) > _STITCH_CHARS:
        cut = body.rfind(" ", 0, _STITCH_CHARS)
        body = (body[:cut] if cut > 200 else body[:_STITCH_CHARS]).rstrip() + "…"
    return attach_citation(body, hits)


def refers_to_document(text: str) -> bool:
    """True for 'what does it say' / 'the document' — use the latest file."""
    return _ABOUT_DOC.search(" ".join(text.lower().split())) is not None


def is_factoid(text: str) -> bool:
    return _FACT.search(text) is not None


def is_overview(text: str) -> bool:
    return _OVERVIEW.search(text) is not None


def is_topical(text: str) -> bool:
    """True when the question names a subject (macular, english, coolant), not just 'this file'."""
    atoms, pairs = query_keys(text)
    if pairs:
        return True
    return any(len(token) >= 5 and token not in _GENERIC_TOPIC for token in atoms)


def is_definition_question(text: str) -> bool:
    """True for 'what is X' / 'the disease of X' — not 'what does this file say'."""
    if refers_to_document(text):
        return False
    return _WHAT_IS.search(" ".join(text.lower().split())) is not None


def wants_detail(text: str) -> bool:
    return _DETAIL.search(" ".join(text.lower().split())) is not None


def wants_explanation(text: str) -> bool:
    """True when the user wants a full answer, not a one-line fact."""
    if refers_to_document(text):
        return False
    return is_definition_question(text) or wants_detail(text)


def is_follow_up(text: str) -> bool:
    """True for 'more details' / 'sure' with no new subject — stay on the last topic."""
    compact = " ".join(text.lower().split())
    if not _FOLLOW_UP.search(compact):
        return False
    return not topic_terms(text)


def topic_terms(text: str) -> set[str]:
    """Distinctive subject words, not 'disease' / 'regarding'."""
    atoms, pairs = query_keys(text)
    terms = {token for token in atoms if token not in _GENERIC_TOPIC and len(token) >= 5}
    for left, right in pairs:
        if left not in _GENERIC_TOPIC:
            terms.add(left)
        if right not in _GENERIC_TOPIC:
            terms.add(right)
    return terms


def is_mere_mention(span: str, question: str) -> bool:
    """True when the line names the topic but does not say what it is."""
    topics = topic_terms(question)
    if not topics:
        return False
    found = token_set(span)
    if not topics.intersection(found):
        return True
    if _SUCH_AS.search(span):
        return True
    low = span.lower()
    if span.count(",") >= 2 and any(topic in low for topic in topics):
        return True
    return not defines_topic(span, question)


def defines_topic(span: str, question: str) -> bool:
    """True when the span defines the subject (Jaundice—A condition / X is a …)."""
    topics = sorted(topic_terms(question), key=len, reverse=True)
    if not topics:
        return False
    low = " ".join(span.lower().split())
    for topic in topics:
        if topic not in low:
            continue
        if re.search(rf"\b{re.escape(topic)}\b\s*[—–\-]\s*(a|an|the)\b", low):
            return True
        # "Sebaceous glands—Tiny structures…" keeps a word between the topic and the dash.
        if re.search(
            rf"\b{re.escape(topic)}\b(?:\s+[a-z0-9]+){{0,4}}\s*[—–\-]\s*[a-z]",
            low,
        ):
            return True
        if re.search(
            rf"\b{re.escape(topic)}\b(?:\s*\([^)]+\))?\s+(is|are)\s+(a|an)\b",
            low,
        ):
            return True
        if re.search(rf"\b{re.escape(topic)}\b\s+(means|refers to|is defined as)\b", low):
            return True
    return False


def definition_rank(passage: str, question: str) -> int:
    """2 when one sentence defines every subject word, 1 for a partial definition."""
    best = 0
    for span in _spans(passage):
        best = max(best, _definition_strength(span, question))
        if best == 2:
            break
    return best


def _definition_strength(span: str, question: str) -> int:
    if not defines_topic(span, question):
        return 0
    topics = topic_terms(question)
    if not topics:
        return 1
    low = " ".join(span.lower().split())
    head = re.split(r"[—–\-]", low, maxsplit=1)[0]
    if all(topic in head for topic in topics):
        return 2
    return 1


def answer_from_documents(
    question: str, hits: list[Hit], ordered: list[Hit] | None = None
) -> str | None:
    """Speak a passage that answers the question. Mentions-only definition questions return None."""
    if wants_explanation(question):
        picked = defining_span(question, hits)
        if picked is None:
            return None
        body = expand_from_hits(question, picked[0], picked[1], hits)
        return attach_citation(body, [picked[0]])
    extractive = extractive_answer(question, hits)
    if extractive:
        return extractive
    if ordered and refers_to_document(question) and not is_topical(question):
        return overview_answer(ordered)
    return stitch_paragraph(hits)


def expand_from_hits(question: str, hit: Hit, span: str, hits: list[Hit]) -> str:
    """The defining sentence plus the next lines of the same entry, not the next chapter."""
    topics = topic_terms(question)
    start = " ".join(span.split())
    rest = [item for item in hits if item is not hit]
    rest.sort(key=lambda item: (item.name != hit.name, item.page))
    parts: list[str] = []
    used = 0
    started = False
    for item in (hit, *rest):
        if parts and item.name != hit.name:
            break
        if parts and item.page < hit.page:
            continue
        if parts and item.page > hit.page + 1:
            break
        for piece in _spans(item.text):
            clean = " ".join(piece.split())
            if not clean or _running_header(clean):
                continue
            if not started:
                if clean == start or start in clean or defines_topic(clean, question):
                    started = True
                else:
                    continue
            if parts and _new_glossary_term(clean, topics):
                break
            if clean in parts:
                continue
            extra = len(clean) + (1 if parts else 0)
            if parts and (used + extra > _DETAIL_CHARS or len(parts) >= _DETAIL_SENTS):
                break
            parts.append(clean)
            used += extra
        if parts and (used >= _DETAIL_CHARS or len(parts) >= _DETAIL_SENTS):
            break
    return " ".join(parts) if parts else start


def _new_glossary_term(span: str, topics: set[str]) -> bool:
    if not _GLOSSARY.match(span):
        return False
    head = re.split(r"[—–-]", span, maxsplit=1)[0].lower()
    return not any(topic in head for topic in topics)


def overview_answer(hits: list[Hit]) -> str:
    """First complete sentences of the file, skipping letterhead and URLs."""
    if not hits:
        return NO_EVIDENCE
    parts: list[str] = []
    used = 0
    for hit in hits:
        for span in _spans(hit.text):
            if not _usable_span(span) or _SKIP_LINE.search(span):
                continue
            text = " ".join(span.split())
            if text in parts:
                continue
            extra = len(text) + (1 if parts else 0)
            if parts and used + extra > 480:
                break
            parts.append(text)
            used += extra
            if len(parts) >= 3:
                break
        if len(parts) >= 3:
            break
    if not parts:
        return stitch_paragraph(hits)
    return attach_citation(" ".join(parts), hits)


def extractive_answer(question: str, hits: list[Hit]) -> str | None:
    """The matching line or sentence, not a generated paragraph."""
    picked = best_span(question, hits)
    if picked is None:
        return None
    hit, span = picked
    return attach_citation(" ".join(span.split()), [hit])


def defining_span(question: str, hits: list[Hit]) -> tuple[Hit, str] | None:
    """Prefer the entry whose heading contains every subject word."""
    best: tuple[int, Hit, str] | None = None
    for hit in hits:
        for span in _spans(hit.text):
            if not _usable_span(span):
                continue
            rank = _definition_strength(span, question)
            if rank == 0:
                continue
            if best is None or rank > best[0]:
                best = (rank, hit, span)
            if rank == 2:
                return hit, span
    if best is None:
        return None
    return best[1], best[2]


def best_span(question: str, hits: list[Hit]) -> tuple[Hit, str] | None:
    atoms, pairs = query_keys(question)
    if (not atoms and not pairs) or not hits:
        return None
    want_number = bool(
        re.search(r"\b(how many|how much|kitne|kitna|marks?|score|total|number)\b", question, re.I)
    )
    best: tuple[float, Hit, str] | None = None
    for hit in hits:
        for span in _spans(hit.text):
            if not _usable_span(span) and not want_number:
                continue
            found = token_set(span)
            shared = [tok for tok in atoms if tok in found]
            pair_hit = any(left in found and right in found for left, right in pairs)
            if not shared and not pair_hit:
                continue
            score = float(sum(len(tok) for tok in shared)) + 0.4 * hit.score
            if pair_hit:
                score += 12.0
            if defines_topic(span, question):
                score += 16.0
            if want_number and _NUMBER.search(span):
                score += 8.0
            if want_number and _WORD_NUMBER.search(span):
                score += 4.0
            if _usable_span(span):
                score += 2.0
            if best is None or score > best[0]:
                best = (score, hit, span)
    if best is None or best[0] < 5:
        return None
    span = best[2]
    if len(span) > _SPAN_CHARS and not _usable_span(span):
        span = _clip_around(span, list(atoms))
    return best[1], span


def _running_header(span: str) -> bool:
    """Skip the encyclopedia's running title, which is glued onto the next sentence."""
    if re.search(r"\bGALE ENCYCLOPEDIA\b|\bGEM\s+-", span, re.I):
        return True
    letters = [char for char in span if char.isalpha()]
    return len(letters) >= 16 and sum(char.isupper() for char in letters) / len(letters) > 0.75


def _usable_span(span: str) -> bool:
    text = span.strip()
    if len(text) < 28:
        return False
    if text[0].islower() and not re.match(r"^[a-z]\.\s", text):
        return False
    return True


def focused_hits(question: str, hits: list[Hit], *, limit: int = 4) -> list[Hit]:
    """Hits trimmed to the lines that actually mention the question."""
    picked = best_span(question, hits)
    if picked is None:
        return hits
    hit, span = picked
    focused = [Hit(hit.name, hit.path, hit.page, span, hit.score)]
    for extra in hits:
        if extra is hit or extra.text == hit.text:
            continue
        if any(tok in set(tokens(extra.text)) for tok in tokens(question)):
            focused.append(extra)
        if len(focused) >= limit:
            break
    return focused


def is_grounded(answer: str, evidence: str, question: str) -> bool:
    """False when the model ignored the file (no shared facts or invented numbers)."""
    if not answer.strip() or not evidence.strip():
        return False
    shared = [tok for tok in tokens(answer) if tok in set(tokens(evidence))]
    if not shared:
        return False
    if is_factoid(question):
        ev_nums = set(_NUMBER.findall(evidence))
        ans_nums = set(_NUMBER.findall(answer))
        word_hit = any(word in evidence.lower() for word in _WORD_NUMBER.findall(answer))
        if ev_nums and not (ans_nums & ev_nums) and not word_hit:
            return False
    return len(shared) >= 2 or max(len(tok) for tok in shared) >= 5


def attach_citation(text: str, hits: list[Hit]) -> str:
    """Append (file, page) when the model did not already name the file."""
    text = _strip_preamble(" ".join(text.split()).strip())
    if not text:
        return stitch_paragraph(hits)
    if not hits:
        return text
    if hits[0].name.lower() in text.lower():
        return text
    return f"{text} ({hits[0].name}, page {hits[0].page})"


def _spans(text: str) -> list[str]:
    parts = [part.strip() for part in _SENT_SPLIT.split(text) if part.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _clip_around(span: str, qtoks: list[str], limit: int = _SPAN_CHARS) -> str:
    span = " ".join(span.split())
    if len(span) <= limit:
        return span
    low = span.lower()
    pos = -1
    for tok in sorted(qtoks, key=len, reverse=True):
        pos = low.find(tok)
        if pos >= 0:
            break
    if pos < 0:
        return clip_text(span, limit)
    start = max(0, pos - limit // 4)
    if start:
        space = span.rfind(" ", 0, start)
        start = space + 1 if space >= 0 else start
    end = min(len(span), start + limit)
    if end < len(span):
        space = span.find(" ", end)
        if space >= 0 and space - start < limit + 40:
            end = space
    piece = span[start:end].strip()
    if start:
        piece = "…" + piece
    if end < len(span):
        piece = piece + "…"
    return piece


def _quoted_body(text: str) -> str | None:
    for left, right in (("“", "”"), ('"', '"'), ("'", "'")):
        start = text.find(left)
        end = text.rfind(right)
        if start >= 0 and end > start + 1:
            body = text[start + 1 : end].strip()
            if len(body) >= 40:
                return body
    return None


_LEAD = (
    "okay, ",
    "sure, ",
    "here is ",
    "here's ",
    "here is a spoken paragraph",
    "this document ",
)


def _strip_preamble(text: str) -> str:
    quoted = _quoted_body(text)
    if quoted:
        return quoted
    lower = text.lower()
    for prefix in _LEAD:
        if lower.startswith(prefix):
            text = text[len(prefix) :].lstrip(" ,:—-")
            lower = text.lower()
    text = text.strip().strip("\"'")
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text
