"""YouTube captions via yt-dlp. Same host allowlist as audio download; no extra scrape."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ultron.errors import ToolError
from ultron.media_intel.audio import allowed_media_url

log = logging.getLogger(__name__)

_TAG = re.compile(r"<[^>]+>")
_MIN_CHARS = 40


def captions_to_text(raw: str) -> str:
    """Flatten VTT or SRT into a de-duplicated paragraph."""
    lines: list[str] = []
    last = ""
    for raw_line in (raw or "").splitlines():
        line = raw_line.strip()
        if not line or line.upper().startswith("WEBVTT") or line.upper().startswith("NOTE"):
            continue
        if "-->" in line:
            continue
        if line.isdigit():
            continue
        line = _TAG.sub("", line).replace("&nbsp;", " ").strip()
        if not line or line == last:
            continue
        last = line
        lines.append(line)
    return " ".join(lines).strip()


def caption_languages(language: str) -> tuple[str, ...]:
    mode = (language or "english").strip().lower()
    if mode == "hinglish":
        return ("hi", "en-IN", "en", "en-US")
    return ("en", "en-US", "en-GB", "en-IN", "en-orig", "hi")


def fetch_youtube_captions(url: str, dest_dir: Path, *, language: str = "english") -> str:
    """Return caption text or ``""`` when the video has none. Never hits a non-YouTube host."""
    if not allowed_media_url(url):
        raise ToolError("I only download youtube.com or youtu.be links.")
    try:
        import yt_dlp
    except ImportError:
        return ""
    dest_dir.mkdir(parents=True, exist_ok=True)
    options = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": list(caption_languages(language)),
        "subtitlesformat": "vtt/srt/best",
        "outtmpl": str(dest_dir / "captions"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
    }
    try:
        with yt_dlp.YoutubeDL(options) as client:
            client.download([url])
    except Exception as exc:  # noqa: BLE001 - missing subs are normal
        log.info("youtube captions unavailable: %s", exc)
        return ""
    text = ""
    for path in sorted(dest_dir.glob("captions*")):
        if path.suffix.lower() not in {".vtt", ".srt", ".ttml"}:
            continue
        try:
            text = captions_to_text(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if len(text) >= _MIN_CHARS:
            log.info("using youtube captions from %s (%d chars)", path.name, len(text))
            return text
    return text if len(text) >= _MIN_CHARS else ""
