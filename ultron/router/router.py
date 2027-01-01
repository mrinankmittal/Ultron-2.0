"""text -> Intent | None.

Pure: no clock, no I/O, no model. The same words always route the same way, so the
acceptance phrases are locked by unit tests.

Two passes. First an exact match against the phrase table (Devanagari transliterated
on both sides). Then, for text that is clearly an attempt at a command, a fuzzy match
against the slot-free phrases: Whisper's "Naya Ta Kulu" still means "naya tab kholo".
Power actions are never fuzzy-matched.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from difflib import SequenceMatcher
from typing import Any

from ultron.router.heard import repair_heard, search_from_speech
from ultron.router.hindi import squash, transliterate
from ultron.router.intents import Intent
from ultron.router.phrases import OPEN, PHRASES, Phrase
from ultron.tools.destinations import (
    canonical_destination,
    explicit_site,
    fold_unknown_destination,
    is_known_destination,
    website_url,
)
from ultron.tools.news import news_args_from_text

log = logging.getLogger(__name__)

FUZZY_RATIO = 0.75
FUZZY_MIN_CHARS = 10
FUZZY_MIN_WORDS = 2
FUZZY_EXCLUDED_TOOLS = frozenset({"power_action"})

_SLOT_PATTERNS = {
    "n": r"(?P<n>\d{1,4})",
    "name": r"(?P<name>.+?)",
    "query": r"(?P<query>.+?)",
    "text": r"(?P<text>.+?)",
    "place": r"(?P<place>.+?)",
    "origin": r"(?P<origin>.+?)",
    "voice": r"(?P<voice>.+?)",
    "contact": r"(?P<contact>.+?)",
    "when": r"(?P<when>\d{1,2}(?:[:.\s]\d{1,2})?\s*(?:am|pm)?)",
    "url": r"(?P<url>https?://\S+)",
    "path": r"(?P<path>.+?)",
}
_SLOT = re.compile(r"\{(\w+)\}")
_KEEP = set(":/.?=&%-_\\")
# Contractions must not become two tokens: "what's" -> "whats", not "what s".
_APOS = frozenset("'’`´")
_LEADERS = (
    "i want you to",
    "i need you to",
    "could you",
    "can you",
    "do a",
    "hey",
    "ok",
    "okay",
    "please",
    "kindly",
    "i said",
    "i mean",
    "hey jarvis",
    "jarvis",
    "altron",
    "eltron",
)
_TRAILERS = (" please", " kindly")
_ARTICLES = ("the ", "a ", "an ", "my ")
_URL = re.compile(r"https?://\S+", re.IGNORECASE)


def normalize(text: str, assistant_name: str = "ultron") -> str:
    """Lower-case, map punctuation to spaces, and drop a wake word or politeness prefix.

    Combining marks (Devanagari vowel signs) are kept, otherwise Hindi words fall apart.
    http(s) URLs keep their original case so YouTube ids still resolve.
    """
    held: list[str] = []

    def _hold(match: re.Match[str]) -> str:
        held.append(match.group(0).rstrip(".,);"))
        return f" __{len(held) - 1}__ "

    protected = _URL.sub(_hold, text)
    chars: list[str] = []
    for char in transliterate(protected.lower()):
        if char in _APOS:
            continue
        if char.isalnum() or char.isspace() or char in _KEEP:
            chars.append(char)
        elif unicodedata.category(char).startswith("M"):
            chars.append(char)
        else:
            chars.append(" ")
    out = re.sub(r"\s+", " ", "".join(chars)).strip().rstrip(".?")
    out = re.sub(r"([a-z])(\d)", r"\1 \2", out)
    leaders = (*_LEADERS, assistant_name.strip().lower() or "ultron")
    trimmed = True
    while trimmed and out:
        trimmed = False
        for leader in leaders:
            if out == leader or out.startswith(leader + " "):
                out = out[len(leader) :].strip()
                trimmed = True
        for trailer in _TRAILERS:
            if out.endswith(trailer):
                out = out[: -len(trailer)].strip()
                trimmed = True
    for index, url in enumerate(held):
        out = out.replace(f"__{index}__", url)
    return out


def _compile(template: str) -> re.Pattern[str]:
    template = transliterate(template.lower())
    pattern = ""
    cursor = 0
    for match in _SLOT.finditer(template):
        pattern += re.escape(template[cursor : match.start()])
        pattern += _SLOT_PATTERNS[match.group(1)]
        cursor = match.end()
    pattern += re.escape(template[cursor:])
    return re.compile(f"^{pattern}$")


def _order(phrases: tuple[Phrase, ...]) -> list[tuple[Phrase, re.Pattern[str]]]:
    # Exact templates win over slotted ones; within each group longer templates win.
    ranked = sorted(phrases, key=lambda p: ("{" in p.template, -len(p.template)))
    return [(phrase, _compile(phrase.template)) for phrase in ranked]


_TABLE = _order(PHRASES)

# Fuzzy candidates: slot-free phrases, plus phrases whose only slot is {n} (the number
# is taken from the input). Never power actions.
_FUZZY_PLAIN = [p for p in PHRASES if "{" not in p.template and p.tool not in FUZZY_EXCLUDED_TOOLS]
_FUZZY_NUMBERED = [
    p
    for p in PHRASES
    if set(_SLOT.findall(p.template)) == {"n"} and p.tool not in FUZZY_EXCLUDED_TOOLS
]


def _fill(args: Mapping[str, Any], groups: Mapping[str, str]) -> dict[str, Any]:
    filled: dict[str, Any] = {}
    for key, value in args.items():
        if isinstance(value, str) and value in ("{n}", "-{n}"):
            number = int(groups["n"])
            filled[key] = -number if value.startswith("-") else number
        elif isinstance(value, str) and _SLOT.fullmatch(value):
            filled[key] = groups[value[1:-1]].strip()
        else:
            filled[key] = value
    return filled


def _strip_article(name: str) -> str:
    for article in _ARTICLES:
        if name.startswith(article):
            return name[len(article) :].strip()
    return name


NAME_RATIO = 0.8


def _closest_name(name: str, names: AbstractSet[str]) -> str | None:
    """A known app/site name that is a near-miss of ``name`` ("notpad" -> "notepad")."""
    if len(name) < 4:
        return None
    best, best_ratio = None, 0.0
    for candidate in names:
        ratio = SequenceMatcher(None, squash(name), squash(candidate)).ratio()
        if ratio > best_ratio:
            best, best_ratio = candidate, ratio
    return best if best is not None and best_ratio >= NAME_RATIO else None


def _resolve_open(
    name: str, phrase: Phrase, normalized: str, sites: AbstractSet[str], apps: AbstractSet[str]
) -> Intent | None:
    name = _strip_article(name)
    if not name:
        return None
    if name in sites:
        return Intent("open_website", {"site": name}, phrase.template)
    if name in apps:
        return Intent("open_application", {"name": name}, phrase.template)
    # Unknown name. Before refusing, see if the whole utterance was a near-miss of another
    # command ("open a new tap"), or the name a near-miss of a known one ("open crome").
    fuzzy = _fuzzy(normalized)
    if fuzzy is not None:
        return fuzzy
    site = _closest_name(name, sites)
    if site is not None:
        log.info("fuzzy matched site %r to %r", name, site)
        return Intent("open_website", {"site": site}, phrase.template)
    app = _closest_name(name, apps)
    if app is not None:
        log.info("fuzzy matched app %r to %r", name, app)
        return Intent("open_application", {"name": app}, phrase.template)
    if website_url(name):
        return Intent("open_website", {"site": name}, phrase.template)
    # Still unknown: the tool holds the allowlist and refuses it out loud. The spoken
    # name is never turned into a command.
    return Intent("open_application", {"name": name}, phrase.template)


_ML_UNIT = re.compile(r"\bml\b|millilit")
_LITER_UNIT = re.compile(r"\blit(?:er|re)s?\b")
_GLASS_UNIT = re.compile(r"\bglasses?\b")
# A shared skeleton ("what is the … for today") must not swap these subjects.
_SUBJECTS = (
    ("time", re.compile(r"\btime\b")),
    ("news", re.compile(r"\b(news|khabar|khabrein|khabre|headlines?)\b")),
    ("weather", re.compile(r"\b(weather|mausam|temperature|tapman)\b")),
)


def _water_unit_fits(normalized: str, phrase: Phrase) -> bool:
    """Keep fuzzy water matches from turning '350 ml' into litres."""
    if phrase.tool != "log_water":
        return True
    unit = str(phrase.args.get("unit") or "ml")
    has_ml = _ML_UNIT.search(normalized) is not None
    has_liter = _LITER_UNIT.search(normalized) is not None
    has_glass = _GLASS_UNIT.search(normalized) is not None
    if has_ml and unit != "ml":
        return False
    if has_liter and not has_ml and unit != "liter":
        return False
    if has_glass and not has_ml and not has_liter and unit != "glass":
        return False
    return True


def _subjects(text: str) -> set[str]:
    return {name for name, pattern in _SUBJECTS if pattern.search(text)}


def _subject_fits(normalized: str, phrase: Phrase) -> bool:
    """Reject a fuzzy hit that changes time into news, or weather into time."""
    heard = _subjects(normalized)
    template = _subjects(phrase.template.lower())
    if not heard or not template:
        return True
    return bool(heard & template)


def _fuzzy(normalized: str) -> Intent | None:
    if len(normalized) < FUZZY_MIN_CHARS or len(normalized.split()) < FUZZY_MIN_WORDS:
        return None
    heard = squash(normalized)
    number_match = re.search(r"\d{1,4}", normalized)
    candidates: list[tuple[str, Phrase, dict[str, str]]] = [
        (transliterate(p.template.lower()), p, {}) for p in _FUZZY_PLAIN
    ]
    if number_match:
        n = number_match.group(0)
        candidates += [
            (transliterate(p.template.lower()).replace("{n}", n), p, {"n": n})
            for p in _FUZZY_NUMBERED
            if _water_unit_fits(normalized, p)
        ]
    best_ratio = 0.0
    best: tuple[str, Phrase, dict[str, str]] | None = None
    for template, phrase, groups in candidates:
        if not _subject_fits(normalized, phrase):
            continue
        ratio = SequenceMatcher(None, heard, squash(template)).ratio()
        if ratio > best_ratio:
            best_ratio, best = ratio, (template, phrase, groups)
    if best is None or best_ratio < FUZZY_RATIO:
        return None
    _template, phrase, groups = best
    log.info("fuzzy matched %r to %r (%.2f)", normalized, phrase.template, best_ratio)
    return Intent(phrase.tool, _fill(phrase.args, groups), phrase.template)


def _targets_a_site(template: str) -> bool:
    """'on nykaa' names a site. 'in delhi' is still a place unless it is a host."""
    text = template.lower()
    return (
        " on " in text
        or " pe " in text
        or " par " in text
        or " पर " in text
        or "{name} for" in text
    )


def _resolve_search(
    args: dict[str, Any],
    sites: AbstractSet[str],
    apps: AbstractSet[str],
    *,
    template: str = "",
) -> dict[str, Any]:
    """Keep a named site/app; fold 'in delhi' style leftovers back into the query."""
    dest = str(args.get("site") or "").strip()
    query = str(args.get("query") or "").strip()
    if dest == "__catalog__":
        return {"query": query or "sites", "site": "__catalog__"}
    extra = sites | apps
    if dest and not is_known_destination(dest, extra=extra):
        if explicit_site(dest) or (_targets_a_site(template) and website_url(dest)):
            return {"query": query, "site": canonical_destination(dest)}
        return {"query": fold_unknown_destination(query, dest)}
    if dest:
        return {"query": query, "site": dest}
    lead, rest = _split_leading_destination(query, extra)
    if lead and rest:
        return {"query": rest, "site": lead}
    return {"query": query}


def _split_leading_destination(query: str, extra: AbstractSet[str]) -> tuple[str, str]:
    """'youtube lofi beats' -> ('youtube', 'lofi beats') when the first word is a site."""
    words = query.split()
    if not words:
        return "", ""
    first = words[0]
    if is_known_destination(first, extra=extra):
        return canonical_destination(first), " ".join(words[1:]).strip()
    if len(words) >= 2:
        pair = f"{words[0]} {words[1]}"
        if is_known_destination(pair, extra=extra):
            return canonical_destination(pair), " ".join(words[2:]).strip()
    return "", query


def route(
    text: str,
    *,
    apps: Mapping[str, str],
    sites: Mapping[str, str],
    assistant_name: str = "ultron",
) -> Intent | None:
    """Match one command. ``None`` means "no command", never "guess"."""
    normalized = repair_heard(normalize(text, assistant_name))
    if not normalized:
        return None
    lower_sites = {name.lower() for name in sites}
    lower_apps = {name.lower() for name in apps}
    for phrase, pattern in _TABLE:
        match = pattern.match(normalized)
        if match is None:
            continue
        groups = {key: value for key, value in match.groupdict().items() if value}
        args = _fill(phrase.args, groups)
        if phrase.tool == OPEN:
            intent = _resolve_open(
                args.get("name", ""), phrase, normalized, lower_sites, lower_apps
            )
            if intent is None:
                continue
        elif phrase.tool == "search_web":
            intent = Intent(
                "search_web",
                _resolve_search(args, lower_sites, lower_apps, template=phrase.template),
                phrase.template,
            )
        else:
            intent = Intent(phrase.tool, args, phrase.template)
        log.debug("routed %r via %r -> %s %s", text, phrase.template, intent.tool, intent.args)
        return intent
    news_args = news_args_from_text(normalized)
    if news_args is not None:
        log.debug("routed %r as a news request %s", text, news_args)
        return Intent("get_news", news_args, "news")
    spoken = search_from_speech(normalized, extra=lower_sites | lower_apps)
    if spoken is not None:
        log.info("recovered spoken search %r -> %s", text[:200], spoken.args)
        return spoken
    fuzzy = _fuzzy(normalized)
    if fuzzy is not None:
        return fuzzy
    log.info("no command matched %r", text[:200])
    return None
