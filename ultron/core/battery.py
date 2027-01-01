"""Battery alerts: one spoken warning and a toast per discharge below the threshold."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import psutil

from ultron.errors import ServiceError
from ultron.events import Activity, EventBus, SpeakRequest
from ultron.integrations.notify import toast

log = logging.getLogger(__name__)

RECOVERY_MARGIN = 5  # percent above the threshold before a new alert is armed


def read_battery_percent() -> int | None:
    battery = psutil.sensors_battery()
    if battery is None:
        return None
    return round(battery.percent)


class BatteryWatch:
    name = "battery"

    def __init__(
        self,
        bus: EventBus,
        *,
        threshold: int = 20,
        interval_s: float = 60.0,
        reader: Callable[[], int | None] = read_battery_percent,
        notifier: Callable[[str, str], bool] = toast,
    ) -> None:
        self._bus = bus
        self._threshold = threshold
        self._interval = interval_s
        self._read = reader
        self._notify = notifier
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.alerted = False

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="battery", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise ServiceError("battery watch did not stop in time")
            self._thread = None

    def check_once(self) -> None:
        try:
            percent = self._read()
        except Exception:  # noqa: BLE001 - keep polling; log the cause
            log.exception("battery read failed")
            return
        if percent is None:
            return
        if percent > self._threshold + RECOVERY_MARGIN:
            self.alerted = False
        elif percent <= self._threshold and not self.alerted:
            self.alerted = True
            message = f"Battery is at {percent} percent. Please plug in."
            log.info(message)
            self._bus.publish(Activity(kind="battery", message=message, status="running"))
            self._bus.publish(SpeakRequest(text=message))
            self._notify("ULTRON", message)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.check_once()
            self._stop.wait(self._interval)
