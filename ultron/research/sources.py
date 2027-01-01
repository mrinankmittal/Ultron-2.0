"""Official sources for deep research. Wikipedia REST and publisher RSS only."""

from __future__ import annotations

import ipaddress
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html import unescape
from urllib.parse import quote, urlparse

from ultron.errors import ToolError
from ultron.tools.news import CHANNELS, _default_mix

JsonFetcher = Callable[[str], object]
TextFetcher = Callable[[str], str]

_STOP = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "into",
        "about",
        "what",
        "when",
        "where",
        "which",
        "your",
        "their",
        "have",
        "has",
        "are",
        "was",
        "were",
    }
)
_MULTI_SUFFIX = (".co.uk", ".org.uk", ".ac.uk", ".co.in", ".com.au", ".or.jp", ".co.jp")
_WIKI_ROOTS = frozenset({"wikipedia.org", "wikimedia.org"})
_EXTRA_ROOTS = frozenset(
    {
        "bbc.co.uk",
        "bbci.co.uk",
        "bbc.com",
        "ndtv.com",
        "indiatimes.com",
    }
)
_WORKERS = 6


@dataclass(frozen=True, slots=True)
class SourceHit:
    title: str
    url: str
    snippet: str
    kind: str  # wikipedia | rss


def host_root(host: str) -> str:
    """Registrable-ish root (bbc.co.uk, wikipedia.org). Used only for the allowlist."""
    name = host.lower().rstrip(".")
    for suffix in _MULTI_SUFFIX:
        if name.endswith(suffix):
            head = name[: -len(suffix)]
            label = head.rsplit(".", 1)[-1] if head else ""
            return f"{label}{suffix}" if label else name
    parts = name.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return name


def default_allowed_roots() -> frozenset[str]:
    roots = set(_WIKI_ROOTS | _EXTRA_ROOTS)
    for channel in CHANNELS:
        host = urlparse(channel.url).hostname
        if host:
            roots.add(host_root(host))
    return frozenset(roots)


def allowed_source_url(url: str, roots: frozenset[str] | None = None) -> bool:
    """True only for https URLs on Wikipedia or a catalogued publisher host."""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower()
    if not host or host in {"localhost"}:
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return False
    allowed = roots if roots is not None else default_allowed_roots()
    return host_root(host) in allowed


def wikipedia_hits(query: str, fetch: JsonFetcher, *, limit: int = 2) -> list[SourceHit]:
    """One or two Wikipedia REST summaries for ``query``."""
    page = _wikipedia_page(query, fetch)
    if page is None:
        return []
    hits = [_hit_from_page(page)]
    return [hit for hit in hits[:limit] if hit.snippet]


def rss_hits(
    query: str,
    fetch: TextFetcher,
    *,
    limit: int = 3,
    channels: Iterable[object] | None = None,
) -> list[SourceHit]:
    """Headlines whose title or description mentions a topic word."""
    needles = _topic_words(query)
    if not needles:
        return []
    selected = tuple(channels) if channels is not None else _default_mix()
    found: list[SourceHit] = []

    def work(channel: object) -> list[SourceHit]:
        url = getattr(channel, "url", "")
        spoken = getattr(channel, "spoken", "News")
        if not url:
            return []
        try:
            xml = fetch(url)
        except ToolError:
            return []
        try:
            items = _rss_items(xml)
        except ET.ParseError:
            return []
        hits: list[SourceHit] = []
        for title, link, snippet in items:
            blob = f"{title} {snippet}".lower()
            if not any(word in blob for word in needles):
                continue
            if link and not allowed_source_url(link):
                link = ""
            if not title:
                continue
            hits.append(
                SourceHit(
                    title=f"{spoken}: {title}",
                    url=link,
                    snippet=snippet or title,
                    kind="rss",
                )
            )
        return hits

    workers = min(_WORKERS, max(1, len(selected)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for batch in pool.map(work, selected):
            found.extend(batch)
            if len(found) >= limit:
                break
    return found[:limit]


def format_hits(hits: Iterable[SourceHit]) -> str:
    lines: list[str] = []
    for hit in hits:
        url = f"\nURL: {hit.url}" if hit.url else ""
        lines.append(f"Title: {hit.title}{url}\nSnippet: {hit.snippet}")
    return "\n----\n".join(lines)


def _wikipedia_page(query: str, fetch: JsonFetcher) -> dict[str, object] | None:
    title = query.replace(" ", "_")
    page = _summary(fetch, title)
    if page is not None:
        return page
    try:
        search = fetch(
            "https://en.wikipedia.org/w/api.php?action=opensearch&limit=1&namespace=0"
            f"&format=json&search={quote(query)}"
        )
    except ToolError:
        return None
    if not isinstance(search, list) or len(search) < 2 or not search[1]:
        return None
    found = str(search[1][0]).replace(" ", "_")
    return _summary(fetch, found)


def _summary(fetch: JsonFetcher, title: str) -> dict[str, object] | None:
    try:
        page = fetch(f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title, safe='_')}")
    except ToolError:
        return None
    if not isinstance(page, dict):
        return None
    if page.get("type") == "disambiguation" or not page.get("extract"):
        return None
    return page


def _hit_from_page(page: dict[str, object]) -> SourceHit:
    urls = page.get("content_urls")
    url = ""
    if isinstance(urls, dict):
        desktop = urls.get("desktop")
        if isinstance(desktop, dict):
            url = str(desktop.get("page") or "")
    if url and not allowed_source_url(url):
        url = ""
    return SourceHit(
        title=str(page.get("title") or "Wikipedia"),
        url=url,
        snippet=" ".join(str(page.get("extract") or "").split()),
        kind="wikipedia",
    )


def _topic_words(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]{4,}", query.lower())
    return [word for word in words if word not in _STOP]


def _rss_items(xml: str) -> list[tuple[str, str, str]]:
    root = ET.fromstring(xml)
    items: list[tuple[str, str, str]] = []
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}:
            continue
        title = ""
        link = ""
        snippet = ""
        for child in node:
            tag = _local(child.tag)
            if tag == "title":
                title = _clean(child.text or "")
            elif tag == "link":
                href = (child.get("href") or child.text or "").strip()
                if href:
                    link = href
            elif tag in {"description", "summary"}:
                snippet = _clean(child.text or "")[:400]
        if title:
            items.append((title, link, snippet))
    return items


def _local(tag: str) -> str:
    return tag.split("}")[-1].lower()


def _clean(text: str) -> str:
    stripped = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(stripped)).strip()
