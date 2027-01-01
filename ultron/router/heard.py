"""Repair what Whisper actually writes so spoken search still routes.

Hinglish "search YouTube for …" often lands as Devanagari ``सर्ज यौट्टव …``.
After transliteration those tokens are rewritten to catalog names.
"""

from __future__ import annotations

import re
from collections.abc import Set as AbstractSet

from ultron.router.intents import Intent
from ultron.tools.destinations import canonical_destination, is_known_destination

_UNIT_SPACE = re.compile(
    r"(?i)(\d)[\s]*(ml|milliliters|millilitres|liters|litres|liter|litre|glasses|glass)\b"
)
_WATER_HINT = re.compile(r"(?i)\b(ml|millilit|water|pani|glass|hydrat)")
_DRAG = re.compile(r"(?i)\bi drag\b")

# Single tokens Whisper (or transliteration) produces instead of the real word.
TOKEN_FIX: dict[str, str] = {
    "sarj": "search",
    "serj": "search",
    "serch": "search",
    "sarch": "search",
    "sarche": "search",
    "serche": "search",
    "yauttav": "youtube",
    "yautub": "youtube",
    "yotub": "youtube",
    "yotube": "youtube",
    "youtub": "youtube",
    "youtu": "youtube",
    "utube": "youtube",
    "yutub": "youtube",
    "yutube": "youtube",
    "spotfy": "spotify",
    "spotifiy": "spotify",
    "spotfiy": "spotify",
    "flipcart": "flipkart",
    "phlipkart": "flipkart",
    "amajon": "amazon",
    "amazan": "amazon",
    "gugal": "google",
    "googel": "google",
    "crome": "chrome",
    "krom": "chrome",
    "wikpedia": "wikipedia",
    "vedio": "video",
    "vido": "video",
    "mummins": "mummy",
    "mummi": "mummy",
    "mumbin": "mummy",
    "mummiin": "mummy",
    "wether": "weather",
    "wheather": "weather",
    "newz": "news",
    "reserch": "research",
    "reasearch": "research",
    "analize": "analyze",
    "summrize": "summarize",
    "sumarize": "summarize",
    "meating": "meeting",
    "drunk": "drank",
    "hidration": "hydration",
    "itinary": "itinerary",
    "itenerary": "itinerary",
    "hotle": "hotel",
    "fligt": "flight",
    "fligh": "flight",
    "explane": "explain",
    "reviw": "review",
    "pytests": "pytest",
    "deligate": "delegate",
    "delegat": "delegate",
    "notises": "notices",
    "aproove": "approve",
    "ahed": "ahead",
}

_SEARCH_VERBS = frozenset({"search", "google", "dhoondo", "dhoondho", "khojo", "khoj", "find"})
_SKIP = frozenset({"for", "on", "in", "the", "a", "an", "pe", "par", "mein", "me", "to"})


def repair_heard(text: str) -> str:
    """Replace known Whisper/transliteration misses. Unknown words stay as they are."""
    text = text.replace("callto", "call to")
    text = text.replace("what s ", "whats ")
    text = text.replace("that s ", "thats ")
    text = _UNIT_SPACE.sub(r"\1 \2", text)
    if _WATER_HINT.search(text):
        text = _DRAG.sub("i drank", text)
    words = [TOKEN_FIX.get(word, word) for word in text.split()]
    if words[:3] == ["and", "a", "message"]:
        words[0] = "send"
    return " ".join(word for word in words if word)


def search_from_speech(text: str, extra: AbstractSet[str]) -> Intent | None:
    """If the utterance is a search (maybe messy), pull out the site and the query."""
    words = repair_heard(text).split()
    if not words or not any(word in _SEARCH_VERBS for word in words):
        return None
    dest = ""
    dest_index = -1
    for index, word in enumerate(words):
        if word in _SEARCH_VERBS or word in _SKIP:
            continue
        if is_known_destination(word, extra=extra):
            dest = canonical_destination(word)
            dest_index = index
            break
    query_words = [
        word
        for index, word in enumerate(words)
        if word not in _SEARCH_VERBS and word not in _SKIP and index != dest_index
    ]
    query = " ".join(query_words).strip()
    if dest and query:
        return Intent("search_web", {"query": query, "site": dest}, "speech-search")
    if dest:
        return Intent("search_web", {"query": dest, "site": dest}, "speech-search")
    if query:
        return Intent("search_web", {"query": query}, "speech-search")
    return None
