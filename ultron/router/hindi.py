"""Rough Devanagari -> Latin transliteration so Hindi script matches Hinglish phrases.

Whisper writes Hindi in Devanagari when it decides the language is Hindi; the phrase
table is written the way people type Hinglish. This maps one to the other closely
enough for the fuzzy matcher: "नया टैब खोलो" -> "naya taib kholo".
"""

from __future__ import annotations

import re

_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}  # fmt: skip
_SIGNS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
}  # fmt: skip
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "ळ": "l",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}  # fmt: skip
_VIRAMA = "्"
_NUKTA = "़"
_NASAL = {"ं": "n", "ँ": "n", "ः": "h"}
_DIGITS = {chr(0x0966 + i): str(i) for i in range(10)}
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def has_devanagari(text: str) -> bool:
    return _DEVANAGARI.search(text) is not None


def transliterate(text: str) -> str:
    """Latin approximation of any Devanagari in ``text``; other characters pass through."""
    if not has_devanagari(text):
        return text
    out: list[str] = []
    chars = [c for c in text if c != _NUKTA]
    i = 0
    while i < len(chars):
        char = chars[i]
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if char in _CONSONANTS:
            out.append(_CONSONANTS[char])
            if nxt in _SIGNS:
                out.append(_SIGNS[nxt])
                i += 2
                continue
            if nxt == _VIRAMA:
                i += 2
                continue
            # inherent "a" is spoken between consonants, dropped at the end of a word
            if nxt in _CONSONANTS or nxt in _NASAL:
                out.append("a")
            i += 1
            continue
        if char in _VOWELS:
            out.append(_VOWELS[char])
        elif char in _SIGNS:
            out.append(_SIGNS[char])
        elif char in _NASAL:
            out.append(_NASAL[char])
        elif char in _DIGITS:
            out.append(_DIGITS[char])
        elif char == "।":
            out.append(" ")
        elif char != _VIRAMA:
            out.append(char)
        i += 1
    return "".join(out)


_SQUASH = (
    ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"),
    ("w", "v"), ("ph", "f"), ("z", "j"), ("q", "k"),
)  # fmt: skip


def squash(text: str) -> str:
    """Collapse spellings that Hinglish writers and Whisper use interchangeably."""
    for old, new in _SQUASH:
        text = text.replace(old, new)
    return text
