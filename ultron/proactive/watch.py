"""Queue a break or a task-switch note from workspace episodes.

The watch does not read the screen or the keyboard. Speech is off unless
`proactive.speak` is true, focus mode is off, and quiet hours are not active.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from ultron.errors import ServiceError
from ultron.events import Activity, EventBus, SpeakRequest
from ultron.memory.store import Store

log = logging.getLogger(__name__)

FOCUS_KEY = "proactive_focus"
LONG_SESSION = "Possible elevated workload after a long stretch. A short break is optional."
SWITCHING = "You have switched tasks several times. Routine notices can wait."


class ProactiveWatch:
    name = "proactive"

    def __init__(
        self,
        bus: EventBus,
        store: Store,
        *,
        enabled: bool = False,
        speak: bool = False,
        sample_s: float = 60.0,
        long_session_min: int = 90,
        switch_window_min: int = 10,
        switch_count: int = 4,
        clock: Callable[[], float] | None = None,
        allow_speech: Callable[[], bool] | None = None,
    ) -> None:
        self._bus = bus
        self._store = store
        self._enabled = enabled
        self._speak = speak
        self._interval = sample_s
        self._long_min = long_session_min
        self._window_s = switch_window_min * 60
        self._switch_count = switch_count
        self._clock = clock or time.time
        self._allow_speech = allow_speech
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not self._enabled:
            log.info("proactive watch is off")
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="proactive", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        self._stop.set()
        if self._thread is None:
            return
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise ServiceError("proactive watch did not stop in time")
        self._thread = None

    def check_once(self) -> list[str]:
        """Queue new notices. Return the summaries that were just added."""
        if not self._enabled:
            return []
        now = self._clock()
        added: list[str] = []
        open_episode = self._store.open_episode()
        if open_episode is not None:
            episode_id, started, _process, _project, workflow = open_episode
            minutes = (now - started) / 60
            if workflow in {"coding", "reading"} and minutes >= self._long_min:
                if self._queue("long_session", f"long_session:{episode_id}", "P3", LONG_SESSION):
                    added.append(LONG_SESSION)
        since = now - self._window_s
        if self._store.episode_starts_since(since) >= self._switch_count:
            bucket = int(now // self._window_s)
            if self._queue("switching", f"switching:{bucket}", "P3", SWITCHING):
                added.append(SWITCHING)
        return added

    def _queue(self, kind: str, marker: str, priority: str, summary: str) -> bool:
        if not self._store.enqueue_notice(
            kind=kind, marker=marker, priority=priority, summary=summary
        ):
            return False
        log.info("queued %s notice", kind)
        if self._focus_on():
            return True
        self._bus.publish(Activity(kind="proactive", message=summary, status="queued"))
        if self._speak and self._may_speak():
            self._bus.publish(SpeakRequest(text=summary))
        elif self._speak:
            log.info("quiet hours, %s notice stays queued", kind)
        return True

    def _may_speak(self) -> bool:
        if self._allow_speech is None:
            return True
        try:
            return bool(self._allow_speech())
        except Exception:  # noqa: BLE001 - a clock failure must not speak a routine notice
            log.exception("quiet-hours check failed")
            return False

    def _focus_on(self) -> bool:
        return (self._store.pref_get(FOCUS_KEY) or "").lower() == "on"

    def _run(self) -> None:
        while not self._stop.is_set():
            self.check_once()
            self._stop.wait(self._interval)
