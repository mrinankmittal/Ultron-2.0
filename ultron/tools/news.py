"""Latest headlines from official publisher RSS feeds. No scrape, no API key."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html import unescape
from typing import Literal

from pydantic import Field

from ultron.errors import ToolError
from ultron.integrations.http import get_text
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult
from ultron.tools.places import (
    INDIA_PLACES,
    india_snapshot_requested,
    place_key,
    world_snapshot_requested,
)

Fetcher = Callable[[str], str]

INDIA_FEED = "https://feeds.bbci.co.uk/news/world/asia/india/rss.xml"
WORLD_FEED = "https://feeds.bbci.co.uk/news/world/rss.xml"

_HEADLINES_ONE = 5
_HEADLINES_GROUP = 3
_HEADLINES_MIX = 1
_FETCH_S = 6.0
_WORKERS = 8


@dataclass(frozen=True, slots=True)
class Channel:
    key: str
    spoken: str
    region: Literal["india", "world"]
    url: str
    aliases: tuple[str, ...]
    briefing: bool = False
    country: str = "world"


CHANNELS: tuple[Channel, ...] = (
    Channel(
        "bbc india",
        "BBC",
        "india",
        INDIA_FEED,
        (),
        briefing=True,
        country="india",
    ),
    Channel(
        "the hindu",
        "The Hindu",
        "india",
        "https://www.thehindu.com/news/national/feeder/default.rss",
        ("hindu",),
        briefing=True,
        country="india",
    ),
    Channel(
        "indian express",
        "Indian Express",
        "india",
        "https://indianexpress.com/section/india/feed/",
        ("the indian express",),
        briefing=True,
        country="india",
    ),
    Channel(
        "ndtv",
        "NDTV",
        "india",
        "https://feeds.feedburner.com/ndtvnews-india-news",
        (),
        briefing=True,
        country="india",
    ),
    Channel(
        "times of india",
        "Times of India",
        "india",
        "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        ("toi",),
        country="india",
    ),
    Channel(
        "hindustan times",
        "Hindustan Times",
        "india",
        "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml",
        ("ht",),
        country="india",
    ),
    Channel(
        "india today",
        "India Today",
        "india",
        "https://www.indiatoday.in/rss/home",
        (),
        country="india",
    ),
    Channel(
        "economic times",
        "Economic Times",
        "india",
        "https://economictimes.indiatimes.com/rssfeedstopstories.cms",
        ("et",),
        country="india",
    ),
    Channel(
        "zee news",
        "Zee News",
        "india",
        "https://zeenews.india.com/rss/india-national-news.xml",
        ("zee",),
        country="india",
    ),
    Channel(
        "aaj tak",
        "Aaj Tak",
        "india",
        "https://www.aajtak.in/rss",
        ("aajtak",),
        briefing=True,
        country="india",
    ),
    Channel(
        "india tv",
        "India TV",
        "india",
        "https://www.indiatvnews.com/rssnews/topstory.xml",
        ("indiatv",),
        country="india",
    ),
    Channel(
        "livemint",
        "LiveMint",
        "india",
        "https://www.livemint.com/rss/news",
        ("live mint",),
        country="india",
    ),
    Channel(
        "bbc world",
        "BBC",
        "world",
        WORLD_FEED,
        (),
        briefing=True,
    ),
    Channel(
        "al jazeera",
        "Al Jazeera",
        "world",
        "https://www.aljazeera.com/xml/rss/all.xml",
        ("aljazeera",),
        briefing=True,
    ),
    Channel(
        "the guardian",
        "The Guardian",
        "world",
        "https://www.theguardian.com/world/rss",
        ("guardian",),
        briefing=True,
        country="united kingdom",
    ),
    Channel(
        "npr",
        "NPR",
        "world",
        "https://feeds.npr.org/1004/rss.xml",
        (),
        briefing=True,
    ),
    Channel(
        "france 24",
        "France 24",
        "world",
        "https://www.france24.com/en/rss",
        ("france24",),
        country="france",
    ),
    Channel(
        "deutsche welle",
        "Deutsche Welle",
        "world",
        "https://rss.dw.com/rdf/rss-en-world",
        ("dw",),
    ),
    Channel(
        "abc news",
        "ABC News",
        "world",
        "https://abcnews.go.com/abcnews/internationalheadlines",
        (),
        country="united states",
    ),
    Channel(
        "the hindu world",
        "The Hindu",
        "world",
        "https://www.thehindu.com/news/international/feeder/default.rss",
        ("hindu world",),
    ),
    Channel(
        "bbc uk",
        "BBC",
        "world",
        "https://feeds.bbci.co.uk/news/uk/rss.xml",
        (),
        country="united kingdom",
    ),
    Channel(
        "bbc us",
        "BBC",
        "world",
        "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml",
        ("bbc america",),
        country="united states",
    ),
    Channel(
        "deutsche welle germany",
        "Deutsche Welle",
        "world",
        "https://rss.dw.com/rdf/rss-en-ger",
        ("dw germany",),
        country="germany",
    ),
    Channel(
        "nhk",
        "NHK",
        "world",
        "https://www.nhk.or.jp/rss/news/cat0.xml",
        (),
        country="japan",
    ),
    Channel(
        "channel news asia",
        "Channel News Asia",
        "world",
        "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml",
        ("cna", "channel newsasia"),
        country="singapore",
    ),
    Channel(
        "south china morning post",
        "South China Morning Post",
        "world",
        "https://www.scmp.com/rss/91/feed",
        ("scmp",),
        country="china",
    ),
    Channel(
        "kathmandu post",
        "Kathmandu Post",
        "world",
        "https://kathmandupost.com/rss",
        (),
        country="nepal",
    ),
)

# Spoken names that mean more than one feed.
_GROUPS: dict[str, tuple[str, ...]] = {
    "bbc": ("bbc india", "bbc world"),
    "bbc news": ("bbc india", "bbc world"),
}

_RESERVED = frozenset(
    {
        "india",
        "indian",
        "world",
        "latest",
        "today",
        "todays",
        "the latest",
        "news",
        "headlines",
    }
)

COUNTRY_ALIASES: dict[str, tuple[str, ...]] = {
    "india": ("india", "bharat", "hindustan", "indian"),
    "world": (
        "world",
        "worldwide",
        "globe",
        "earth",
        "duniya",
        "international",
        "abroad",
        "around the world",
    ),
    "united states": ("united states", "usa", "america", "american"),
    "united kingdom": ("united kingdom", "uk", "britain", "england", "british"),
    "japan": ("japan", "japanese", "tokyo"),
    "germany": ("germany", "german", "berlin"),
    "france": ("france", "french", "paris"),
    "singapore": ("singapore", "cna"),
    "china": ("china", "chinese", "beijing"),
    "nepal": ("nepal", "nepali", "kathmandu"),
}

COUNTRY_LABELS: dict[str, str] = {
    "india": "India",
    "world": "World",
    "united states": "United States",
    "united kingdom": "United Kingdom",
    "japan": "Japan",
    "germany": "Germany",
    "france": "France",
    "singapore": "Singapore",
    "china": "China",
    "nepal": "Nepal",
}

_DEFAULT_COUNTRIES = (
    "india",
    "united states",
    "united kingdom",
    "france",
    "germany",
    "world",
)

_NEWS_MARKERS = ("news", "headline", "headlines", "khabar", "khabrein", "khabre")
_NEWS_FILLER = frozenset(
    {
        "what",
        "whats",
        "is",
        "the",
        "latest",
        "for",
        "today",
        "todays",
        "tell",
        "me",
        "about",
        "of",
        "in",
        "from",
        "around",
        "please",
        "current",
        "give",
        "read",
        "some",
        "any",
        "a",
        "an",
        "to",
        "and",
        "update",
        "updates",
        "happening",
        "especially",
        "different",
        "countries",
        "country",
        "now",
    }
)


class NewsArgs(ToolArgs):
    region: Literal["world", "india", "both"] = "both"
    channel: str = Field(default="", max_length=40)
    place: str = Field(default="", max_length=80)


class GetNews(Tool[NewsArgs]):
    """Speak the latest headlines from catalogued official news feeds."""

    name = "get_news"
    risk = Risk.SAFE
    timeout_s = 25.0
    Args = NewsArgs

    def __init__(self, fetch: Fetcher | None = None) -> None:
        self._fetch = fetch or _default_fetch

    def run(self, args: NewsArgs) -> ToolResult:
        if _key(args.channel) in {"list", "channels"}:
            return ToolResult.done(_list_speech())
        try:
            selected, mode = _select(args)
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        if mode == "channel" and len(selected) == 1:
            limit = _HEADLINES_ONE
        elif mode in {"channel", "country"}:
            limit = _HEADLINES_GROUP
        elif mode == "india":
            limit = 2
        else:
            limit = _HEADLINES_MIX
        pulled = self._pull(selected, limit)
        if not pulled:
            if mode in {"channel", "country"}:
                return ToolResult.failed("That news channel had no headlines.")
            return ToolResult.failed("I could not reach any news channel.")
        return ToolResult.done(_briefing(pulled, named=mode == "channel" and len(selected) == 1))

    def _pull(self, channels: Sequence[Channel], limit: int) -> list[tuple[Channel, list[str]]]:
        def work(channel: Channel) -> tuple[str, list[str]]:
            try:
                return channel.key, self._headlines(channel.url)[:limit]
            except ToolError:
                return channel.key, []

        found: dict[str, list[str]] = {}
        workers = min(_WORKERS, max(1, len(channels)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for key, titles in pool.map(work, channels):
                if titles:
                    found[key] = titles
        return [(channel, found[channel.key]) for channel in channels if channel.key in found]

    def _headlines(self, url: str) -> list[str]:
        try:
            titles = _titles(self._fetch(url))
        except ET.ParseError as exc:
            raise ToolError("The news feed was not readable.") from exc
        except ToolError:
            raise
        if not titles:
            raise ToolError("The news feed had no headlines.")
        return titles


def _default_fetch(url: str) -> str:
    return get_text(url, timeout=_FETCH_S)


def _key(text: str) -> str:
    cleaned = text.lower().replace("&", " and ").replace("-", " ")
    cleaned = re.sub(r"[^a-z0-9 ]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _by_key() -> dict[str, Channel]:
    return {channel.key: channel for channel in CHANNELS}


def _alias_map() -> dict[str, str]:
    out: dict[str, str] = {}
    for channel in CHANNELS:
        out[_key(channel.key)] = channel.key
        for alias in channel.aliases:
            out[_key(alias)] = channel.key
    return out


def resolve_channels(name: str) -> tuple[Channel, ...] | None:
    """One or more catalogued feeds for a spoken channel name."""
    key = _key(name)
    if not key:
        return None
    if key in _GROUPS:
        table = _by_key()
        return tuple(table[item] for item in _GROUPS[key])
    mapped = _alias_map().get(key)
    if mapped is None:
        return None
    return (_by_key()[mapped],)


def resolve_news_place(place: str) -> str | None:
    """Country key for a spoken place, or None when it is not a news region."""
    key = _key(place)
    if key.startswith("the "):
        key = key[4:]
    if not key:
        return None
    if india_snapshot_requested(place) or (len(key) > 2 and place_key(place) in INDIA_PLACES):
        return "india"
    if world_snapshot_requested(place):
        return "world"
    for country, aliases in COUNTRY_ALIASES.items():
        if key == country or key in aliases:
            return country
    return None


def _channels_for_country(country: str) -> tuple[Channel, ...]:
    return tuple(channel for channel in CHANNELS if channel.country == country)


def _default_mix() -> tuple[Channel, ...]:
    chosen: list[Channel] = []
    seen: set[str] = set()
    for country in _DEFAULT_COUNTRIES:
        if country == "india":
            chosen.extend(
                channel for channel in CHANNELS if channel.country == "india" and channel.briefing
            )
            seen.add("india")
            continue
        if country == "world":
            chosen.extend(
                channel for channel in CHANNELS if channel.country == "world" and channel.briefing
            )
            continue
        for channel in CHANNELS:
            if channel.country == country and channel.country not in seen:
                chosen.append(channel)
                seen.add(country)
                break
    return tuple(chosen)


def _select(args: NewsArgs) -> tuple[tuple[Channel, ...], str]:
    name = _key(args.channel)
    if name in {"all", "every", "all channels", "every channel"}:
        if args.region == "india":
            return _channels_for_country("india"), "india"
        if args.region == "world":
            return tuple(channel for channel in CHANNELS if channel.country != "india"), "world"
        return CHANNELS, "mix"
    if name:
        found = resolve_channels(name)
        if found is None:
            raise ToolError(
                f"I don't have a news channel called {args.channel.strip()}. {_list_speech()}"
            )
        return found, "channel"
    country = resolve_news_place(args.place) if args.place.strip() else None
    if country is None and args.place.strip():
        raise ToolError(
            f"I don't have news for {args.place.strip()}. I can read India, "
            f"{', '.join(COUNTRY_LABELS[key] for key in _DEFAULT_COUNTRIES if key != 'world')}, "
            "and world headlines."
        )
    if country == "india" or (country is None and args.region == "india"):
        return _channels_for_country("india"), "india"
    if country == "world" or (country is None and args.region == "world"):
        return tuple(channel for channel in CHANNELS if channel.country != "india"), "world"
    if country is not None:
        found = _channels_for_country(country)
        if not found:
            raise ToolError(f"I don't have a news feed for {COUNTRY_LABELS.get(country, country)}.")
        return found, "country"
    return _default_mix(), "mix"


def _looks_like_news(normalized: str) -> bool:
    if "search for" in normalized or normalized.startswith("google "):
        return False
    return any(marker in normalized for marker in _NEWS_MARKERS)


def _countries_in_text(normalized: str) -> list[str]:
    found: list[str] = []
    pairs: list[tuple[str, str]] = []
    for country, aliases in COUNTRY_ALIASES.items():
        for alias in aliases:
            pairs.append((alias, country))
    pairs.sort(key=lambda item: -len(item[0]))
    used: set[str] = set()
    for alias, country in pairs:
        if country in used:
            continue
        if re.search(rf"(^|\s){re.escape(alias)}(\s|$)", normalized):
            found.append(country)
            used.add(country)
    return found


def news_args_from_text(normalized: str) -> dict[str, str] | None:
    """Args for a free-form news request, or None when this is not about news."""
    if not _looks_like_news(normalized):
        return None
    leftover = " ".join(
        word
        for word in normalized.split()
        if word not in _NEWS_FILLER and word not in _NEWS_MARKERS
    )
    if leftover and resolve_channels(leftover) is not None:
        return {"channel": leftover}
    countries = _countries_in_text(normalized)
    if "india" in countries and any(item != "india" for item in countries):
        return {}
    if len(countries) == 1:
        return {"place": countries[0]}
    if leftover and resolve_news_place(leftover) is not None:
        return {"place": leftover}
    if leftover and len(place_key(leftover)) > 2 and place_key(leftover) in INDIA_PLACES:
        return {"place": leftover}
    return {}


def extra_news_phrases() -> tuple[tuple[str, dict[str, str]], ...]:
    """Exact templates for each catalogued channel. None of these are 'india news'."""
    rows: list[tuple[str, dict[str, str]]] = [
        ("list news channels", {"channel": "list"}),
        ("what news channels do you have", {"channel": "list"}),
        ("which news channels do you have", {"channel": "list"}),
        ("news channels", {"channel": "list"}),
        ("news from all channels", {"channel": "all"}),
        ("latest news from all channels", {"channel": "all"}),
        ("all channel news", {"channel": "all"}),
        ("all news channels", {"channel": "all"}),
        ("bbc news", {"channel": "bbc"}),
        ("bbc headlines", {"channel": "bbc"}),
    ]
    seen = {template for template, _args in rows}
    for channel in CHANNELS:
        for alias in (channel.key, *channel.aliases):
            label = _key(alias)
            if label.endswith(" news"):
                label = label[: -len(" news")]
            if not label or label in _RESERVED or label in _GROUPS:
                continue
            for template in (
                f"{label} news",
                f"{label} headlines",
                f"news from {label}",
                f"{label} ki news",
            ):
                if template in seen or _key(template) in _RESERVED:
                    continue
                seen.add(template)
                rows.append((template, {"channel": channel.key}))
    return tuple(rows)


def _list_speech() -> str:
    india = ", ".join(_unique_spoken("india"))
    countries = ", ".join(
        COUNTRY_LABELS[key] for key in _DEFAULT_COUNTRIES if key not in {"india", "world"}
    )
    return (
        f"I follow {india} for India, plus official feeds for {countries} and world headlines. "
        "Say latest news, news in India, or news in a country."
    )


def _unique_spoken(region: Literal["india", "world"]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for channel in CHANNELS:
        if channel.region != region or channel.spoken in seen:
            continue
        seen.add(channel.spoken)
        names.append(channel.spoken)
    return names


def _local(tag: str) -> str:
    return tag.split("}")[-1].lower()


def _clean(text: str) -> str:
    stripped = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(stripped)).strip()


def _titles(xml: str) -> list[str]:
    root = ET.fromstring(xml)
    out: list[str] = []
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}:
            continue
        for child in node:
            if _local(child.tag) != "title":
                continue
            title = _clean(child.text or "")
            if title:
                out.append(title)
            break
    return out


def _speak(titles: list[str]) -> str:
    if not titles:
        return "No headlines."
    if len(titles) == 1:
        return titles[0] + "."
    lead = ". ".join(titles[:-1])
    return f"{lead}. And {titles[-1]}."


def _briefing(pulled: Sequence[tuple[Channel, list[str]]], *, named: bool) -> str:
    if named and len(pulled) == 1:
        channel, titles = pulled[0]
        return f"From {channel.spoken}. {_speak(titles)}"
    seen: set[str] = set()
    grouped: dict[str, list[str]] = {}
    order: list[str] = []
    for channel, titles in pulled:
        label = COUNTRY_LABELS.get(channel.country, channel.country.title())
        if label not in grouped:
            grouped[label] = []
            order.append(label)
        for title in titles:
            stamp = title.lower()
            if stamp in seen:
                continue
            seen.add(stamp)
            grouped[label].append(f"{channel.spoken}: {title}.")
    if "India" in order:
        order = ["India", *[label for label in order if label != "India"]]
    parts = [f"{label}. " + " ".join(grouped[label]) for label in order if grouped[label]]
    return " ".join(parts) or "The news feeds had no headlines."
