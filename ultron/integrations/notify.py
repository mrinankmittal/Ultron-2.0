"""Windows toast notifications."""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

APP_ID = "ULTRON 2.0"


def toast(title: str, message: str = "", icon: Path | None = None) -> bool:
    """Show a toast. Returns False (and logs) when notifications are unavailable."""
    try:
        from winotify import Notification, audio
    except ImportError:
        log.warning("winotify is not installed; toast skipped: %s", title)
        return False
    try:
        note = Notification(
            app_id=APP_ID,
            title=title,
            msg=message,
            duration="short",
            icon=str(icon) if icon and icon.exists() else "",
        )
        note.set_audio(audio.Default, loop=False)
        note.show()
        return True
    except Exception:  # noqa: BLE001 - a failed toast must never take the assistant down
        log.exception("toast failed: %s", title)
        return False
