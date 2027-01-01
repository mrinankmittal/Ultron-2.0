"""File transcription: local faster-whisper, or optional Sarvam for Hinglish."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
import uuid
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ultron.errors import ProviderError, ToolError

log = logging.getLogger(__name__)

SARVAM_URL = "https://api.sarvam.ai/speech-to-text-translate"
SARVAM_MODEL = "saaras:v2.5"
SARVAM_PIECE_S = 25

SendPiece = Callable[[Path], str]


def read_wav_f32(path: Path) -> tuple[Any, int]:
    """Load a WAV as float32 mono samples. Requires numpy (voice extra)."""
    try:
        import numpy as np
    except ImportError as exc:
        raise ToolError("I need the voice extra to transcribe a recording.") from exc
    try:
        with wave.open(str(path), "rb") as handle:
            rate = handle.getframerate()
            channels = handle.getnchannels()
            width = handle.getsampwidth()
            raw = handle.readframes(handle.getnframes())
    except (OSError, wave.Error) as exc:
        raise ToolError("I could not read the converted audio.") from exc
    if width == 2:
        pcm = np.frombuffer(raw, dtype=np.int16)
    elif width == 1:
        pcm = (np.frombuffer(raw, dtype=np.uint8).astype(np.int16) - 128) * 256
    else:
        raise ToolError("I need 8-bit or 16-bit WAV audio.")
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1).astype(np.int16)
    samples = pcm.astype(np.float32) / 32768.0
    return samples, rate


def transcribe_wav(path: Path, provider: Any, *, chunk_s: int = 600) -> str:
    """Run an already-loaded STT provider on ``path`` in ``chunk_s`` slices."""
    if provider is None:
        raise ToolError("Speech recognition is off, so I cannot transcribe that recording.")
    transcribe_long = getattr(provider, "transcribe_long", None)
    transcribe = getattr(provider, "transcribe", None)
    if not callable(transcribe_long) and not callable(transcribe):
        raise ToolError("Speech recognition is not ready.")
    samples, rate = read_wav_f32(path)
    width = max(rate, int(rate * max(30, chunk_s)))
    parts: list[str] = []
    for start in range(0, len(samples), width):
        piece = samples[start : start + width]
        try:
            if callable(transcribe_long):
                result = transcribe_long(piece, rate, language="en")
            elif callable(transcribe):
                result = transcribe(piece, rate)
            else:
                raise ToolError("Speech recognition is not ready.")
        except ProviderError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Transcription failed ({type(exc).__name__}).") from exc
        text = (getattr(result, "text", None) or "").strip()
        if text:
            parts.append(text)
    joined = " ".join(parts).strip()
    if not joined:
        raise ToolError("I could not hear any speech in that recording.")
    return joined


def _write_wav_piece(source: Path, dest: Path, start_frame: int, frames: int) -> None:
    with wave.open(str(source), "rb") as src:
        params = src.getparams()
        src.setpos(start_frame)
        data = src.readframes(frames)
    with wave.open(str(dest), "wb") as dst:
        dst.setparams(params)
        dst.writeframes(data)


def post_sarvam_piece(path: Path, api_key: str, *, timeout_s: float = 120.0) -> str:
    """POST one ≤30 s WAV to Sarvam STT-translate. Audio leaves this machine."""
    boundary = uuid.uuid4().hex
    payload = path.read_bytes()
    filename = path.name.replace('"', "")
    chunks = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode(),
        payload,
        (
            f"\r\n--{boundary}\r\n"
            f'Content-Disposition: form-data; name="model"\r\n\r\n'
            f"{SARVAM_MODEL}\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="with_diarization"\r\n\r\n'
            f"false\r\n"
            f"--{boundary}--\r\n"
        ).encode(),
    ]
    body = b"".join(chunks)
    request = urllib.request.Request(
        SARVAM_URL,
        data=body,
        method="POST",
        headers={
            "api-subscription-key": api_key,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "ULTRON/2.0 (local desktop assistant)",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            payload_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise ToolError(f"Sarvam returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ToolError(f"I could not reach Sarvam ({type(exc).__name__}).") from exc
    try:
        data = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        raise ToolError("Sarvam returned something I could not read.") from exc
    text = str(data.get("transcript") or "").strip()
    if not text:
        raise ToolError("Sarvam returned an empty transcript.")
    return text


def transcribe_sarvam(
    path: Path,
    api_key: str,
    *,
    send: SendPiece | None = None,
    piece_s: int = SARVAM_PIECE_S,
) -> str:
    """Split ``path`` into ≤25 s pieces and STT-translate each (official Sarvam limit)."""
    key = (api_key or "").strip()
    if not key:
        raise ToolError(
            "Hinglish mode needs SARVAM_API_KEY in .env. English analysis stays on this machine."
        )
    try:
        with wave.open(str(path), "rb") as handle:
            rate = handle.getframerate()
            total = handle.getnframes()
    except (OSError, wave.Error) as exc:
        raise ToolError("I could not read the converted audio.") from exc
    width = max(1, int(rate * max(5, piece_s)))
    poster = send or (lambda piece: post_sarvam_piece(piece, key))
    parts: list[str] = []
    for start in range(0, total, width):
        piece = path.with_name(f"{path.stem}_sv_{start}.wav")
        try:
            _write_wav_piece(path, piece, start, min(width, total - start))
            parts.append(poster(piece))
        finally:
            piece.unlink(missing_ok=True)
    joined = " ".join(part for part in parts if part).strip()
    if not joined:
        raise ToolError("Sarvam returned an empty transcript.")
    return joined


def transcribe_media(
    path: Path,
    *,
    provider: Any = None,
    ready: Any = None,
    language: str = "english",
    sarvam_key: str = "",
    chunk_s: int = 600,
    send: SendPiece | None = None,
) -> str:
    """English / auto → local Whisper. ``hinglish`` → Sarvam only when a key is set."""
    mode = (language or "english").strip().lower() or "english"
    if mode == "hinglish":
        return transcribe_sarvam(path, sarvam_key, send=send)
    if ready is not None:
        wait = getattr(ready, "wait", None)
        if callable(wait) and not wait(30):
            raise ToolError("The speech model is still loading. Try again in a moment.")
    return transcribe_wav(path, provider, chunk_s=chunk_s)
