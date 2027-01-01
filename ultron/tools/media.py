"""media_control: media keys for play/pause/next/previous, arrow keys for seeking.

Media keys are global and safe to send any time. Arrow keys go to whatever window is
in front, so they are sent only when that window looks like a media player.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import Field

from ultron.errors import ToolError
from ultron.integrations.windows import (
    VK_MEDIA_NEXT_TRACK,
    VK_MEDIA_PLAY_PAUSE,
    VK_MEDIA_PREV_TRACK,
    foreground_window_title,
    tap_media_key,
)
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

SEEK_STEP_S = 5  # YouTube, VLC and most players jump 5 s per arrow press

_MEDIA_KEYS = {
    "play_pause": VK_MEDIA_PLAY_PAUSE,
    "next": VK_MEDIA_NEXT_TRACK,
    "previous": VK_MEDIA_PREV_TRACK,
}


def press_arrow(key: str) -> None:
    try:
        import pyautogui
    except ImportError as exc:
        raise ToolError("Seeking needs the tools extra (pyautogui).") from exc
    pyautogui.FAILSAFE = True
    pyautogui.press(key)


class MediaArgs(ToolArgs):
    action: Literal["play_pause", "next", "previous", "seek"]
    seconds: int = Field(default=SEEK_STEP_S, ge=-600, le=600)


class MediaControl(Tool[MediaArgs]):
    """Play, pause, skip, or seek the media player in front."""

    name = "media_control"
    risk = Risk.LOCAL_ACTION
    Args = MediaArgs

    def __init__(
        self,
        player_titles: Sequence[str],
        media_key: Callable[[int], None] = tap_media_key,
        arrow: Callable[[str], None] = press_arrow,
        front_title: Callable[[], str] = foreground_window_title,
    ) -> None:
        self._titles = tuple(title.lower() for title in player_titles)
        self._media_key = media_key
        self._arrow = arrow
        self._front_title = front_title

    def player_in_front(self) -> bool:
        title = self._front_title().lower()
        return any(fragment in title for fragment in self._titles)

    def run(self, args: MediaArgs) -> ToolResult:
        try:
            if args.action == "seek":
                return self._seek(args.seconds)
            self._media_key(_MEDIA_KEYS[args.action])
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        labels = {
            "play_pause": "Play, pause.",
            "next": "Next track.",
            "previous": "Previous track.",
        }
        return ToolResult.done(labels[args.action])

    def _seek(self, seconds: int) -> ToolResult:
        if seconds == 0:
            return ToolResult.failed("Seek by how many seconds?")
        if not self.player_in_front():
            return ToolResult.failed("No media player is in front, so I didn't press anything.")
        presses = max(1, round(abs(seconds) / SEEK_STEP_S))
        key = "right" if seconds > 0 else "left"
        for _ in range(presses):
            self._arrow(key)
        direction = "forward" if seconds > 0 else "back"
        return ToolResult.done(f"{abs(seconds)} seconds {direction}.")
