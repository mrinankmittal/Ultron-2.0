"""Due reminders and alarms. One thread, woken by Event.wait or kick() after an insert."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from ultron.errors import ServiceError
from ultron.events import Activity, EventBus, SpeakRequest
from ultron.integrations.notify import toast
from ultron.memory.store import Reminder, Store

log = logging.getLogger(__name__)

_IDLE_WAIT_S = 3600.0
_MIN_WAIT_S = 0.05


class Scheduler:
    name = "scheduler"

    def __init__(
        self,
        store: Store,
        bus: EventBus,
        *,
        clock: Callable[[], float] = time.time,
        notifier: Callable[[str, str], bool] = toast,
    ) -> None:
        self._store = store
        self._bus = bus
        self._clock = clock
        self._notify = notifier
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self._wake.clear()
        self._thread = threading.Thread(target=self._run, name="scheduler", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        self._stop.set()
        self.kick()
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise ServiceError("scheduler did not stop in time")
            self._thread = None

    def kick(self) -> None:
        """Wake the wait so a newly inserted reminder is picked up immediately."""
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            now = self._clock()
            self._fire_due(now)
            nxt = self._store.next_fire_at()
            if nxt is None:
                timeout = _IDLE_WAIT_S
            else:
                timeout = max(_MIN_WAIT_S, nxt - now)
            self._wake.wait(timeout)
            self._wake.clear()

    def _fire_due(self, now: float) -> None:
        for reminder in self._store.due_reminders(now):
            if not self._store.mark_fired(reminder.id, now):
                continue
            self._announce(reminder)

    def _announce(self, reminder: Reminder) -> None:
        label = "Alarm" if reminder.kind == "alarm" else "Reminder"
        spoken = f"{label}: {reminder.text}"
        log.info("firing %s %s", reminder.kind, reminder.id)
        self._bus.publish(SpeakRequest(text=spoken))
        self._bus.publish(Activity(kind=reminder.kind, message=spoken, status="ok"))
        try:
            self._notify(label, reminder.text)
        except Exception:  # noqa: BLE001 - a toast failure must not skip later reminders
            log.exception("reminder toast failed for %s", reminder.id)
