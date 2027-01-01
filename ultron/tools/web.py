"""open_website, search_web, play_media: links opened in the user's own browser or app."""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote, quote_plus

from pydantic import Field

from ultron.errors import ToolError
from ultron.integrations.windows import (
    launch_with_arg,
    open_spotify_uri,
    spotify_now_playing,
    spotify_track_from_app,
    start_spotify_playback,
)
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult
from ultron.tools.browser import play_youtube_first
from ultron.tools.destinations import (
    BROWSER_SEARCH,
    SEARCH_URLS,
    build_search_url,
    cannot_search,
    canonical_destination,
    searchable_names,
    website_host,
    website_url,
)

log = logging.getLogger(__name__)

_TRACK_ID = re.compile(r"^[A-Za-z0-9]{22}$")


def open_url(url: str) -> None:
    allowed = ("http://", "https://", "ms-windows-store:", "search-ms:", "spotify:")
    if not url.startswith(allowed):
        raise ToolError("I only open http, https, Spotify, or Windows search links.")
    if os.name != "nt":
        raise ToolError("Opening links is only available on Windows.")
    try:
        os.startfile(url)  # noqa: S606 - user-chosen catalog or play URL
    except OSError as exc:
        raise ToolError(f"Windows could not open that link ({type(exc).__name__}).") from exc


class SiteArgs(ToolArgs):
    site: str = Field(min_length=1, max_length=300)


class QueryArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=200)


class PlayArgs(QueryArgs):
    site: str = Field(default="youtube", max_length=20)


class SearchArgs(QueryArgs):
    site: str = Field(default="", max_length=300)


class OpenWebsite(Tool[SiteArgs]):
    """Open a website in the user's browser. Catalogue names keep their saved URL."""

    name = "open_website"
    risk = Risk.LOCAL_ACTION
    Args = SiteArgs

    def __init__(
        self, catalogue: Mapping[str, str], opener: Callable[[str], None] = open_url
    ) -> None:
        self._catalogue = {key.lower(): value for key, value in catalogue.items()}
        self._open = opener

    def run(self, args: SiteArgs) -> ToolResult:
        site = " ".join(args.site.lower().split())
        url = self._catalogue.get(site) or website_url(args.site)
        if url is None:
            return ToolResult.failed(f"I don't have a site called {site}.")
        label = site if site in self._catalogue else (website_host(args.site) or site)
        try:
            self._open(url)
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        return ToolResult.done(f"Opening {label}.")


class SearchWeb(Tool[SearchArgs]):
    """Search Google, or a named website / browser / Windows app."""

    name = "search_web"
    risk = Risk.LOCAL_ACTION
    Args = SearchArgs

    def __init__(
        self,
        sites: Mapping[str, str] | None = None,
        apps: Mapping[str, str] | None = None,
        opener: Callable[[str], None] = open_url,
        launcher: Callable[[str, str], None] = launch_with_arg,
    ) -> None:
        self._sites = {key.lower(): value for key, value in (sites or {}).items()}
        self._apps = {key.lower(): value for key, value in (apps or {}).items()}
        self._open = opener
        self._launch = launcher

    def run(self, args: SearchArgs) -> ToolResult:
        query = " ".join(args.query.split())
        dest = canonical_destination(args.site)
        if dest == "__catalog__":
            names = ", ".join(searchable_names())
            return ToolResult.done(f"I can search {names}.")
        if dest and cannot_search(dest):
            return ToolResult.failed(f"I can open {dest}, but I cannot search inside it.")
        url = (
            build_search_url(dest, query, self._sites)
            if dest
            else "https://www.google.com/search?q=" + quote_plus(query)
        )
        if url is None:
            return ToolResult.failed(f"I don't know how to search {dest}.")
        try:
            if dest in BROWSER_SEARCH and dest in self._apps:
                self._launch(self._apps[dest], url)
            else:
                self._open(url)
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        if dest:
            return ToolResult.done(f"Searching {dest} for {query}.")
        return ToolResult.done(f"Searching the web for {query}.")


class PlayMedia(Tool[PlayArgs]):
    """Play a YouTube video in the browser, or a Spotify song in the Spotify app."""

    name = "play_media"
    risk = Risk.LOCAL_ACTION
    timeout_s = 90.0
    Args = PlayArgs

    def __init__(
        self,
        opener: Callable[[str], None] = open_url,
        session: Any = None,
        start_playback: Callable[[str], bool] | None = None,
        track_lookup: Callable[[str], str] | None = None,
    ) -> None:
        self._open = opener
        self._session = session
        self._start: Callable[[str], bool] = (
            start_playback
            if start_playback is not None
            else lambda query: start_spotify_playback(query)
        )
        self._track = track_lookup

    def run(self, args: PlayArgs) -> ToolResult:
        query = " ".join(args.query.split())
        site = canonical_destination(args.site) or args.site.lower().strip() or "youtube"
        if site in {"yt", "youtube music"}:
            site = "youtube"
        try:
            if site in {"spotify", "spotify app", "spotify web", "spotify website"}:
                return self._play_spotify(query)
            return self._play_youtube(query)
        except ToolError as exc:
            return ToolResult.failed(str(exc))

    def _play_youtube(self, query: str) -> ToolResult:
        if self._session is not None:
            try:
                return ToolResult.done(self._session.call(play_youtube_first(query), 40))
            except ToolError as exc:
                log.info("youtube click-play failed: %s", exc)
        url = SEARCH_URLS["youtube"].format(q=quote_plus(query))
        self._open(url)
        return ToolResult.done(
            f"I opened {query} on YouTube. Click the first video if it did not start."
        )

    def _play_spotify(self, query: str) -> ToolResult:
        """Play in the Spotify desktop app. Never opens the Spotify website."""
        track_id = self._spotify_track_id(query)
        uri = f"spotify:track:{track_id}" if track_id else "spotify:search:" + quote(query, safe="")
        self._hand_to_app(uri)
        if self._open is not open_url:
            if track_id or self._start(query):
                return ToolResult.done(f"Playing {query} in the Spotify app.")
            return ToolResult.done(
                f"I opened {query} in the Spotify app. Press play on the first song "
                "if it did not start."
            )
        if self._app_shows_track(uri):
            return ToolResult.done(f"Playing {query} in the Spotify app.")
        if not track_id and self._start(query) and spotify_now_playing():
            return ToolResult.done(f"Playing {query} in the Spotify app.")
        return ToolResult.done(
            f"I opened {query} in the Spotify app. Press play on the first song "
            "if it did not start."
        )

    def _hand_to_app(self, uri: str) -> None:
        if self._open is not open_url:
            self._open(uri)
            return
        open_spotify_uri(uri)

    def _app_shows_track(self, uri: str) -> bool:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if spotify_now_playing():
                return True
            time.sleep(0.4)
        log.info("spotify app did not show a track for %s", uri)
        return False

    def _spotify_track_id(self, query: str) -> str:
        if self._track is None:
            if self._open is not open_url:
                return ""
            track_id = spotify_track_from_app(query)
        else:
            try:
                track_id = self._track(query)
            except Exception as exc:  # noqa: BLE001 - a missing id still opens app search
                log.info("spotify track lookup failed: %s", exc)
                return ""
        if _TRACK_ID.fullmatch(track_id or ""):
            return track_id
        if track_id:
            log.info("spotify track lookup returned %r", track_id)
        return ""
