"""Camera service. Off until enable(); always released on stop."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from ultron.config import Settings
from ultron.errors import ServiceError
from ultron.events import Activity, CameraChanged, EventBus

log = logging.getLogger(__name__)

Grabber = Callable[[], bytes]


class CameraService:
    name = "camera"

    def __init__(
        self,
        settings: Settings,
        bus: EventBus,
        *,
        grab: Grabber | None = None,
        opener: Callable[[int], Any] | None = None,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._grab = grab
        self._opener = opener
        self._capture: Any = None
        self._holders: set[str] = set()
        self._lock = threading.Lock()
        self.on = False

    def start(self) -> None:
        self._bus.publish(Activity(kind="camera", message="camera off until you ask", status="ok"))

    def stop(self, timeout: float) -> None:
        self.disable(reason="stop", force=True)

    def enable(self, *, reason: str = "user") -> None:
        opened = False
        with self._lock:
            if self.on:
                self._holders.add(reason)
                return
            if self._grab is None and self._opener is None:
                try:
                    import cv2
                except ImportError as exc:
                    raise ServiceError(
                        "The vision extra is not installed (pip install -e '.[vision]')."
                    ) from exc
                self._opener = cv2.VideoCapture
            if self._grab is None:
                handle = self._opener(self._settings.vision.device_index)  # type: ignore[misc]
                if handle is None or not getattr(handle, "isOpened", lambda: True)():
                    if handle is not None:
                        _release(handle)
                    raise ServiceError("I could not open the camera.")
                self._capture = handle
            self._holders.add(reason)
            self.on = True
            opened = True
        if opened:
            self._bus.publish(CameraChanged(on=True, reason=reason))
            self._bus.publish(Activity(kind="camera", message="camera on", status="ok"))

    def disable(self, *, reason: str = "user", force: bool = False) -> None:
        handle: Any = None
        was_on = False
        with self._lock:
            if force:
                self._holders.clear()
            else:
                self._holders.discard(reason)
            if self._holders:
                return
            handle, self._capture = self._capture, None
            was_on = self.on
            self.on = False
        if handle is not None:
            _release(handle)
        if was_on:
            self._bus.publish(CameraChanged(on=False, reason=reason))
            self._bus.publish(Activity(kind="camera", message="camera off", status="ok"))

    def capture(self) -> bytes:
        if self._grab is not None:
            data = self._grab()
            if not data:
                raise ServiceError("The camera returned an empty frame.")
            return data
        frame = self._read_raw()
        try:
            import cv2
        except ImportError as exc:
            raise ServiceError("OpenCV is required to encode a frame.") from exc
        ok, encoded = cv2.imencode(".jpg", frame)
        if not ok:
            raise ServiceError("I could not encode the camera frame.")
        return bytes(encoded)

    def read_bgr(self) -> Any:
        """Latest BGR frame. Uses the live handle when open, otherwise decodes ``grab``."""
        if self._grab is not None:
            from ultron.vision.hands import decode_bgr

            return decode_bgr(self.capture())
        return self._read_raw()

    def _read_raw(self) -> Any:
        with self._lock:
            if not self.on or self._capture is None:
                raise ServiceError("The camera is off.")
            ok, frame = self._capture.read()
        if not ok or frame is None:
            raise ServiceError("The camera did not return a frame.")
        return frame


def _release(handle: Any) -> None:
    release = getattr(handle, "release", None)
    if callable(release):
        release()
