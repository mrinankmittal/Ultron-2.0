"""Wake-word gate. Phrase-based; no extra model required.

When enabled, spoken turns are ignored until the assistant's name (or "hey <name>")
is heard once after start. After that the session stays armed so later commands do
not need the name again. A positive ``hold_s`` restores the old expire window.
Typed panel input is never gated.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher

_PUNCT = re.compile(r"[^a-z0-9\s]+")
_WAKE_FUZZY_MIN = 0.72


@dataclass(frozen=True, slots=True)
class WakeVerdict:
    heard: bool
    text: str
    ack_only: bool = False


class WakeGate:
    def __init__(self, *, enabled: bool, name: str = "ultron", hold_s: float = 0.0) -> None:
        self.enabled = enabled
        self._name = (name or "ultron").strip().lower() or "ultron"
        self._hold_s = hold_s
        self._armed_until = 0.0

    def consider(self, text: str, *, now: float | None = None) -> WakeVerdict:
        cleaned = " ".join(_PUNCT.sub(" ", text.lower()).split())
        if not self.enabled:
            return WakeVerdict(True, text.strip())
        at = time.monotonic() if now is None else now
        rest = _strip_wake(cleaned, self._name)
        if rest is not None:
            self._armed_until = float("inf") if self._hold_s <= 0 else at + self._hold_s
            if not rest:
                return WakeVerdict(True, "", ack_only=True)
            return WakeVerdict(True, rest)
        if at <= self._armed_until:
            return WakeVerdict(True, text.strip())
        return WakeVerdict(False, text.strip())


def _wake_prefixes(name: str) -> tuple[str, ...]:
    names = [name]
    if name == "ultron":
        names.extend(("altron", "eltron"))
    prefixes: list[str] = []
    for spoken in names:
        prefixes.extend((f"hey {spoken}", f"ok {spoken}", f"okay {spoken}", spoken))
    if name == "ultron":
        prefixes.extend(("hey ultra", "ok ultra", "okay ultra"))
    return tuple(prefixes)


def _strip_wake(text: str, name: str) -> str | None:
    """Return the remainder after a wake phrase, or None if the name was not said."""
    for prefix in _wake_prefixes(name):
        if text == prefix:
            return ""
        if text.startswith(prefix + " "):
            return text[len(prefix) :].strip()
    words = text.split()
    if not words:
        return None
    for index in range(min(3, len(words))):
        candidate = " ".join(words[: index + 1])
        for prefix in _wake_prefixes(name):
            prefix_words = prefix.split()
            if len(prefix_words) != index + 1:
                continue
            ratio = SequenceMatcher(None, candidate, prefix).ratio()
            if ratio >= _WAKE_FUZZY_MIN:
                return " ".join(words[index + 1 :]).strip()
    return None
