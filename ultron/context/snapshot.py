"""Turn a process name and window title into a storable workspace snapshot.

Sensitive windows keep the process name only. The title and any project guess
are dropped. No screenshot and no keystrokes are involved.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ultron.memory.audit import redact_text
from ultron.memory.privacy import BLOCKED

_CODE = ("code", "cursor", "devenv", "pycharm", "idea64", "idea", "sublime_text")
_TERMINAL = ("windowsterminal", "cmd", "powershell", "pwsh", "wt")
_BROWSER = ("chrome", "msedge", "firefox", "brave", "opera")
_DOCUMENT = ("winword", "powerpnt", "excel", "acrobat", "acrord32", "notepad")
_APP_MARKERS = (
    "visual studio code",
    "visual studio",
    "cursor",
    "pycharm",
    "windows terminal",
    "windows powershell",
    "command prompt",
    "google chrome",
    "microsoft edge",
    "mozilla firefox",
    "adobe acrobat",
    "notepad",
)


@dataclass(frozen=True, slots=True)
class WorkspaceView:
    process: str
    title: str
    project: str
    workflow: str

    @property
    def private(self) -> bool:
        return self.workflow == "private"


def describe(process: str, title: str, extra_blocked: Sequence[str] = ()) -> WorkspaceView | None:
    """Normalize one foreground sample. Empty input means there is no window."""
    name = _process_name(process)
    raw = " ".join(title.split())[:300]
    if not name and not raw:
        return None
    if _sensitive(name, raw, extra_blocked) or (raw and redact_text(raw) != raw):
        return WorkspaceView(name or "unknown", "[private]", "", "private")
    workflow = classify(name, raw)
    project = guess_project(raw, workflow)
    return WorkspaceView(name or "unknown", raw, project, workflow)


def classify(process: str, title: str) -> str:
    name = process.lower()
    if _matches(name, _CODE):
        return "coding"
    if _matches(name, _TERMINAL):
        return "terminal"
    if title.lower().endswith(".pdf") or ".pdf" in title.lower():
        return "reading"
    if _matches(name, _DOCUMENT):
        return "reading"
    if _matches(name, _BROWSER):
        return "browsing"
    return "other"


def guess_project(title: str, workflow: str) -> str:
    """Folder or document name from a title. Browsers and private windows stay blank."""
    if workflow not in {"coding", "terminal", "reading"}:
        return ""
    kept = [part for part in _segments(title) if not _is_app_label(part)]
    if workflow == "reading":
        for part in kept:
            if ".pdf" in part.lower():
                return part[:120]
        return kept[0][:120] if kept else ""
    if len(kept) >= 2:
        return kept[-1][:120]
    if len(kept) == 1:
        return kept[0][:120]
    return ""


def _process_name(process: str) -> str:
    name = Path(process.strip()).name
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return name[:80]


def _sensitive(process: str, title: str, extra: Sequence[str]) -> bool:
    haystack = f"{process} {title}".lower()
    fragments = [piece.strip().lower() for piece in (*BLOCKED, *extra) if piece.strip()]
    return any(fragment in haystack for fragment in fragments)


def _matches(process: str, names: tuple[str, ...]) -> bool:
    return process in names or process.startswith(tuple(f"{name}." for name in names))


def _segments(title: str) -> list[str]:
    return [part.strip() for part in re.split(r"\s[-–—|]\s", title) if part.strip()]


def _is_app_label(part: str) -> bool:
    low = part.lower()
    return any(marker in low for marker in _APP_MARKERS)
