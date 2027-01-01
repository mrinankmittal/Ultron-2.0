"""Official search URLs for catalogued sites and a few Windows apps.

Homepages live in ``config.BUILTIN_SITES``. Search templates here use ``{q}``
(already URL-encoded). No scrape APIs — each URL is the site's own search page.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from urllib.parse import quote_plus, urlparse

# Spoken aliases -> catalog key.
ALIASES: dict[str, str] = {
    "yt": "youtube",
    "you tube": "youtube",
    "youtube music": "youtube",
    "spotfy": "spotify",
    "wiki": "wikipedia",
    "insta": "instagram",
    "ig": "instagram",
    "fb": "facebook",
    "x": "twitter",
    "twitter": "twitter",
    "gh": "github",
    "maps": "maps",
    "google maps": "maps",
    "prime": "prime",
    "prime video": "prime",
    "amazon prime": "prime",
    "hotstar": "hotstar",
    "disney plus": "hotstar",
    "jiohotstar": "hotstar",
    "jio cinema": "hotstar",
    "ms store": "store",
    "microsoft store": "store",
    "windows store": "store",
    "file explorer": "explorer",
    "files": "explorer",
    "ddg": "duckduckgo",
    "stack overflow": "stackoverflow",
    "play store": "play",
    "google play": "play",
    "toi": "timesofindia",
    "times of india": "timesofindia",
}

# Website search pages. Keys are spoken names.
SEARCH_URLS: dict[str, str] = {
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "google": "https://www.google.com/search?q={q}",
    "bing": "https://www.bing.com/search?q={q}",
    "duckduckgo": "https://duckduckgo.com/?q={q}",
    "github": "https://github.com/search?q={q}",
    "gmail": "https://mail.google.com/mail/u/0/#search/{q}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}",
    "amazon": "https://www.amazon.in/s?k={q}",
    "flipkart": "https://www.flipkart.com/search?q={q}",
    "myntra": "https://www.myntra.com/{q}",
    "instagram": "https://www.instagram.com/explore/search/keyword/?q={q}",
    "facebook": "https://www.facebook.com/search/top?q={q}",
    "twitter": "https://x.com/search?q={q}",
    "linkedin": "https://www.linkedin.com/search/results/all/?keywords={q}",
    "reddit": "https://www.reddit.com/search/?q={q}",
    "netflix": "https://www.netflix.com/search?q={q}",
    "hotstar": "https://www.hotstar.com/in/search?q={q}",
    "prime": "https://www.primevideo.com/search/?phrase={q}",
    "spotify": "https://open.spotify.com/search/{q}",
    "maps": "https://www.google.com/maps/search/{q}",
    "stackoverflow": "https://stackoverflow.com/search?q={q}",
    "quora": "https://www.quora.com/search?q={q}",
    "pinterest": "https://www.pinterest.com/search/pins/?q={q}",
    "zomato": "https://www.zomato.com/search?q={q}",
    "swiggy": "https://www.swiggy.com/search?query={q}",
    "bookmyshow": "https://in.bookmyshow.com/explore/home/{q}",
    "cricbuzz": "https://www.cricbuzz.com/search?q={q}",
    "imdb": "https://www.imdb.com/find?q={q}",
    "twitch": "https://www.twitch.tv/search?term={q}",
    "medium": "https://medium.com/search?q={q}",
    "drive": "https://drive.google.com/drive/search?q={q}",
    "play": "https://play.google.com/store/search?q={q}",
    "ndtv": "https://www.ndtv.com/search?searchtext={q}",
    "bbc": "https://www.bbc.co.uk/search?q={q}",
    "timesofindia": "https://timesofindia.indiatimes.com/topic/{q}",
}

# Windows apps that take a search protocol (opened as a URL, not a browser).
APP_SEARCH: dict[str, str] = {
    "store": "ms-windows-store://search/?query={q}",
    "explorer": "search-ms:query={q}",
}

# Browsers: launch that app with its default search engine URL.
BROWSER_SEARCH: dict[str, str] = {
    "chrome": "https://www.google.com/search?q={q}",
    "edge": "https://www.bing.com/search?q={q}",
}

_NO_SEARCH = frozenset({"notepad", "calculator", "paint", "terminal", "settings"})

# Homepages for `open {name}` — kept in sync with names people can search.
SITE_HOMEPAGES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "bing": "https://www.bing.com",
    "duckduckgo": "https://duckduckgo.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "wikipedia": "https://en.wikipedia.org",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "myntra": "https://www.myntra.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "twitter": "https://x.com",
    "linkedin": "https://www.linkedin.com",
    "reddit": "https://www.reddit.com",
    "netflix": "https://www.netflix.com",
    "hotstar": "https://www.hotstar.com",
    "prime": "https://www.primevideo.com",
    "spotify": "https://open.spotify.com",
    "maps": "https://www.google.com/maps",
    "stackoverflow": "https://stackoverflow.com",
    "quora": "https://www.quora.com",
    "pinterest": "https://www.pinterest.com",
    "zomato": "https://www.zomato.com",
    "swiggy": "https://www.swiggy.com",
    "bookmyshow": "https://in.bookmyshow.com",
    "cricbuzz": "https://www.cricbuzz.com",
    "imdb": "https://www.imdb.com",
    "twitch": "https://www.twitch.tv",
    "medium": "https://medium.com",
    "drive": "https://drive.google.com",
    "play": "https://play.google.com/store",
    "ndtv": "https://www.ndtv.com",
    "bbc": "https://www.bbc.com",
    "timesofindia": "https://timesofindia.indiatimes.com",
}


_DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
_WORD = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_NOT_A_SITE = frozenset(
    {
        "a",
        "an",
        "app",
        "application",
        "browser",
        "document",
        "documents",
        "file",
        "files",
        "folder",
        "page",
        "site",
        "the",
        "web",
        "website",
    }
)


def website_url(name: str) -> str | None:
    """https URL for a spoken site, or None when the name is not a website.

    A catalogue hit is handled by the caller. This covers ``nykaa``, ``nytimes.com``,
    and ``https://example.com/path``. It does not accept file paths or other schemes.
    """
    text = " ".join(name.strip().split())
    if not text or any(char in text for char in "\\<>\"'`|;$"):
        return None
    lower = text.lower()
    if lower.startswith(("javascript:", "data:", "file:", "vbscript:")):
        return None
    if lower.startswith(("http://", "https://")):
        parsed = urlparse(text)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
            return None
        if not host or "." not in host or host == "localhost":
            return None
        return text
    if " " in lower or "/" in lower:
        return None
    if lower.startswith("www."):
        return website_url("https://" + lower)
    if _DOMAIN.match(lower):
        return "https://" + lower
    if _WORD.match(lower) and lower not in _NOT_A_SITE:
        return "https://www." + lower + ".com"
    return None


def website_host(name: str) -> str:
    url = website_url(name)
    if not url:
        return ""
    return (urlparse(url).hostname or "").lower()


def explicit_site(name: str) -> bool:
    """True for a URL or a dotted host. A bare word may be a place, not a site."""
    text = " ".join(name.lower().split())
    return text.startswith(("http://", "https://", "www.")) or ("." in text and " " not in text)


def canonical_destination(name: str) -> str:
    key = " ".join(name.lower().split())
    return ALIASES.get(key, key)


def is_known_destination(name: str, extra: AbstractSet[str] | None = None) -> bool:
    dest = canonical_destination(name)
    extras = extra or set()
    return dest in SEARCH_URLS or dest in APP_SEARCH or dest in BROWSER_SEARCH or dest in extras


def cannot_search(name: str) -> bool:
    return canonical_destination(name) in _NO_SEARCH


def searchable_names() -> list[str]:
    names = set(SEARCH_URLS) | set(APP_SEARCH) | set(BROWSER_SEARCH)
    return sorted(names)


def build_search_url(
    dest: str,
    query: str,
    sites: Mapping[str, str] | None = None,
) -> str | None:
    """Return the official search URL for ``dest``, or a Google site: search."""
    dest = canonical_destination(dest)
    encoded = quote_plus(query)
    if dest in SEARCH_URLS:
        return SEARCH_URLS[dest].format(q=encoded)
    if dest in APP_SEARCH:
        return APP_SEARCH[dest].format(q=encoded)
    if dest in BROWSER_SEARCH:
        return BROWSER_SEARCH[dest].format(q=encoded)
    host = ""
    if sites:
        homepage = sites.get(dest) or sites.get(canonical_destination(dest))
        if homepage:
            host = urlparse(homepage).netloc
    if host:
        return "https://www.google.com/search?q=" + quote_plus(f"site:{host} {query}")
    host = website_host(dest)
    if host:
        return "https://www.google.com/search?q=" + quote_plus(f"site:{host} {query}")
    return None


def fold_unknown_destination(query: str, dest: str) -> str:
    """When 'in {name}' is a place, not a site, keep the whole phrase as the query."""
    dest = " ".join(dest.split())
    query = " ".join(query.split())
    if query and dest:
        return f"{query} in {dest}"
    return query or dest
