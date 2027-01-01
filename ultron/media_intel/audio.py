"""Allowlisted YouTube URLs or a local recording → 16 kHz mono WAV."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from ultron.errors import ToolError

log = logging.getLogger(__name__)

YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtu.be",
    }
)
_WATCH_PREFIXES = ("/watch", "/shorts/", "/live/", "/embed/")
AUDIO_SUFFIXES = frozenset(
    {
        ".wav",
        ".mp3",
        ".m4a",
        ".aac",
        ".flac",
        ".ogg",
        ".opus",
        ".mp4",
        ".mkv",
        ".webm",
        ".mov",
        ".avi",
    }
)


def allowed_media_url(url: str) -> bool:
    """True only for https YouTube watch / short / live / embed / youtu.be links."""
    raw = (url or "").strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        return False
    path = parsed.path or ""
    if host in {"youtu.be", "www.youtu.be"}:
        return bool(path.strip("/"))
    lower = path.lower()
    if lower.startswith("/playlist") or lower.startswith("/channel/") or lower.startswith("/@"):
        return False
    return any(lower.startswith(prefix) for prefix in _WATCH_PREFIXES)


def classify_source(raw: str) -> tuple[str, str]:
    """Return ``('url', url)`` or ``('file', path)``. Raises ``ToolError`` if neither."""
    text = " ".join((raw or "").split()).strip().strip('"')
    if not text:
        raise ToolError("I need a YouTube link or a local audio or video file.")
    if "://" in text:
        if not allowed_media_url(text):
            raise ToolError("I only download youtube.com or youtu.be links.")
        return "url", text
    path = Path(text).expanduser()
    try:
        path = path.resolve()
    except OSError as exc:
        raise ToolError(f"I could not open that file ({type(exc).__name__}).") from exc
    if not path.is_file():
        raise ToolError(f"I could not find a recording at {path}.")
    if path.suffix.lower() not in AUDIO_SUFFIXES:
        raise ToolError(f"I cannot read {path.suffix or 'that'} media. Use audio or video.")
    return "file", str(path)


def ffmpeg_bin() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise ToolError(
            "I need FFmpeg on PATH to read that recording. Install FFmpeg and try again."
        )
    return path


def convert_to_wav(source: Path, dest: Path, *, max_seconds: int) -> Path:
    """Decode ``source`` to 16 kHz mono WAV. Fails if FFmpeg is missing."""
    ffmpeg = ffmpeg_bin()
    dest.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-t",
        str(max(1, max_seconds)),
        "-i",
        str(source),
        "-ac",
        "1",
        "-ar",
        "16000",
        str(dest),
    ]
    try:
        completed = subprocess.run(command, check=False, timeout=120, capture_output=True)
    except subprocess.TimeoutExpired as exc:
        raise ToolError("Converting the audio took too long.") from exc
    except OSError as exc:
        raise ToolError(f"I could not run FFmpeg ({type(exc).__name__}).") from exc
    if completed.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        detail = (completed.stderr or b"").decode("utf-8", errors="replace").strip()
        log.warning("ffmpeg failed for %s: %s", source.name, detail[:300])
        raise ToolError("I could not convert that file to audio.")
    return dest


def download_youtube(url: str, dest_dir: Path, *, max_seconds: int = 600) -> Path:
    """Download compact audio from an allowlisted YouTube URL. Requires ``yt-dlp``."""
    if not allowed_media_url(url):
        raise ToolError("I only download youtube.com or youtu.be links.")
    try:
        import yt_dlp
    except ImportError as exc:
        raise ToolError(
            "I need the media extra to download YouTube. pip install -e '.[media]'"
        ) from exc
    dest_dir.mkdir(parents=True, exist_ok=True)
    template = str(dest_dir / "source.%(ext)s")
    options = {
        "format": "worstaudio/bestaudio[abr<=64]/bestaudio/best",
        "outtmpl": template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "overwrites": True,
        "socket_timeout": 20,
        "concurrent_fragment_downloads": 4,
        "download_ranges": _clip_range(max_seconds),
        "force_keyframes_at_cuts": True,
    }
    try:
        with yt_dlp.YoutubeDL(options) as client:
            client.download([url])
    except Exception:
        options.pop("download_ranges", None)
        options.pop("force_keyframes_at_cuts", None)
        try:
            with yt_dlp.YoutubeDL(options) as client:
                client.download([url])
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001 - yt-dlp raises many types
            raise ToolError(f"I could not download that YouTube audio. {exc}") from exc
    files = sorted(dest_dir.glob("source.*"))
    if not files:
        raise ToolError("I could not download that YouTube audio.")
    return files[0]


def obtain_audio(source: str, work_dir: Path, *, max_seconds: int = 3600) -> Path:
    """Resolve ``source`` to a 16 kHz mono WAV under ``work_dir``."""
    kind, value = classify_source(source)
    work_dir.mkdir(parents=True, exist_ok=True)
    wav = work_dir / "audio.wav"
    if kind == "url":
        raw = download_youtube(value, work_dir, max_seconds=max_seconds)
        return convert_to_wav(raw, wav, max_seconds=max_seconds)
    return convert_to_wav(Path(value), wav, max_seconds=max_seconds)


def _clip_range(max_seconds: int):
    end = float(max(30, max_seconds))

    def _ranges(_info: object, _ydl: object) -> list[dict[str, float]]:
        return [{"start_time": 0.0, "end_time": end}]

    return _ranges
