"""Hand-control loop. MediaPipe pinch when available; OpenCV outline otherwise."""

from __future__ import annotations

import base64
import logging
import math
import threading
import time
from collections.abc import Callable

from ultron.config import Settings
from ultron.events import (
    Activity,
    CameraFrame,
    EventBus,
    GestureSeen,
    ListeningChanged,
    ListenRequested,
)
from ultron.vision.camera import CameraService
from ultron.vision.hands import Gesture, HandBlob, HandTracker, detect_hand, preview_jpeg
from ultron.vision.pinch import PinchResult, PinchSession

log = logging.getLogger(__name__)

DetectFn = Callable[[], HandBlob | None]
NudgeFn = Callable[[int], None]
ClockFn = Callable[[], float]
# Size the orb with a held pinch. A quick pinch-release is the only pinch that
# toggles the mic, so spreading fingers to grow the orb does not keep opening it.
_CLICK_S = 0.45
_COMMANDS = frozenset({"open_palm", "fist", "swipe_left", "swipe_right", "pinch_click"})
_HINTS = {
    "none": "Hold one hand up — spread to grow, pinch to shrink, twist to spin",
    "present": "Spread to grow · pinch to shrink · twist to spin · quick pinch to talk",
    "pinch": "Sizing the orb — twist the fingers to spin. Quick pinch-release toggles the mic",
    "pinch_click": "Microphone toggled",
    "open_palm": "Palm — microphone on",
    "fist": "Fist — microphone off",
    "swipe_right": "Volume up",
    "swipe_left": "Volume down",
}


class GestureService:
    """Classifies a hand on the open camera and steers the orb.

    The camera stays off until Cam / ``camera on`` / ``vision.gestures``. Detection
    starts as soon as the device is open, so the panel button is the usual opt-in.
    """

    name = "gestures"

    def __init__(
        self,
        settings: Settings,
        bus: EventBus,
        camera: CameraService,
        *,
        detect: DetectFn | None = None,
        tracker: HandTracker | None = None,
        nudge_volume: NudgeFn | None = None,
        pinch: PinchSession | None = None,
        clock: ClockFn | None = None,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._camera = camera
        self._detect = detect
        self._tracker = tracker or HandTracker()
        self._nudge_volume = nudge_volume
        self._pinch = pinch
        self._pinch_owned = pinch is None
        self._pinch_ready = pinch is not None
        self._clock = clock or time.monotonic
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_name = "none"
        self._last_x = 0.5
        self._last_y = 0.5
        self._last_size = 0.0
        self._last_angle = 0.0
        self._last_push = 0.0
        self._last_preview = 0.0
        self._pinch_down_at: float | None = None
        self._listening = False
        self._unsub_listen: Callable[[], None] | None = None

    def start(self) -> None:
        self._stop.clear()
        if self._unsub_listen is None:
            self._unsub_listen = self._bus.subscribe(ListeningChanged, self._sync_listen)
        if self._settings.vision.gestures:
            try:
                self._camera.enable(reason="gestures")
            except Exception as exc:  # noqa: BLE001 - stay ready for a later Cam on
                log.info("gesture camera not opened at start: %s", exc)
                self._bus.publish(
                    Activity(
                        kind="gestures",
                        message=f"camera did not open: {exc}",
                        status="failed",
                    )
                )
            else:
                self._bus.publish(
                    Activity(kind="gestures", message="gesture control on", status="ok")
                )
        else:
            self._bus.publish(
                Activity(
                    kind="gestures",
                    message="gesture control ready — turn Cam on and pinch",
                    status="ok",
                )
            )
        self._thread = threading.Thread(target=self._loop, name="gestures", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None
        if self._pinch is not None and self._pinch_owned:
            self._pinch.close()
            self._pinch = None
        if self._unsub_listen is not None:
            self._unsub_listen()
            self._unsub_listen = None
        self._camera.disable(reason="gestures")

    def _sync_listen(self, event: ListeningChanged) -> None:
        self._listening = event.on
        self._pinch_down_at = None

    def _ensure_pinch(self) -> None:
        if self._detect is not None or self._pinch_ready:
            return
        self._pinch_ready = True
        self._bus.publish(
            Activity(kind="gestures", message="loading MediaPipe Hands", status="running")
        )
        self._pinch = PinchSession.try_create()
        self._pinch_owned = self._pinch is not None
        if self._pinch is not None:
            self._bus.publish(
                Activity(kind="gestures", message="MediaPipe pinch tracking on", status="ok")
            )
        else:
            self._bus.publish(
                Activity(
                    kind="gestures",
                    message="MediaPipe not installed — using outline tracker",
                    status="skipped",
                )
            )

    def process_blob(self, blob: HandBlob | None) -> Gesture:
        """Classify one observation and publish any orb / command events."""
        gesture = self._tracker.update(blob)
        self._emit(gesture)
        return gesture

    def apply_pinch(self, result: PinchResult) -> Gesture:
        """Map one MediaPipe pinch frame onto the orb / mic / volume path.

        Thumb–index span is always the orb scale. A held pinch only resizes.
        A pinch that opens again within ``_CLICK_S`` toggles the microphone once.
        """
        now = self._clock()
        scale = result.scale
        if result.pinch_rose:
            self._pinch_down_at = now
        elif result.pinch_fell and self._pinch_down_at is not None:
            held = now - self._pinch_down_at
            self._pinch_down_at = None
            if 0.0 <= held <= _CLICK_S:
                self._listening = not self._listening
                click = Gesture(
                    name="pinch_click",
                    x=result.x,
                    y=result.y,
                    size=scale,
                    angle=result.angle,
                )
                self._emit(click)
        if not result.detected:
            self._pinch_down_at = None
            return self.process_blob(None)
        if result.pinch_active:
            gesture = Gesture(name="pinch", x=result.x, y=result.y, size=scale, angle=result.angle)
            self._emit(gesture)
            return gesture
        tracked = self._tracker.update(result.blob)
        if tracked.name in _COMMANDS:
            gesture = Gesture(
                name=tracked.name,
                x=tracked.x,
                y=tracked.y,
                size=scale,
                angle=result.angle,
            )
            self._emit(gesture)
            return gesture
        gesture = Gesture(name="present", x=result.x, y=result.y, size=scale, angle=result.angle)
        self._emit(gesture)
        return gesture

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not self._camera.on:
                if self._last_name != "none":
                    self.process_blob(None)
                self._stop.wait(0.15)
                continue
            try:
                self._ensure_pinch()
                if self._detect is not None:
                    self.process_blob(self._detect())
                elif self._pinch is not None:
                    frame = self._camera.read_bgr()
                    result = self._pinch.process(frame)
                    gesture = self.apply_pinch(result)
                    self._preview_frame(result.frame, gesture)
                else:
                    frame = self._camera.read_bgr()
                    blob = detect_hand(frame)
                    gesture = self.process_blob(blob)
                    self._preview(frame, blob, gesture)
            except Exception as exc:  # noqa: BLE001 - keep the loop alive until stop
                log.info("gesture frame skipped: %s", exc)
                self._stop.wait(0.4)
                continue
            self._stop.wait(0.03)

    def _preview(self, frame: object, blob: HandBlob | None, gesture: Gesture) -> None:
        now = time.monotonic()
        if now - self._last_preview < 0.12:
            return
        self._last_preview = now
        jpeg = preview_jpeg(frame, blob)
        self._push_preview(jpeg, gesture)

    def _preview_frame(self, frame: object, gesture: Gesture) -> None:
        now = time.monotonic()
        if now - self._last_preview < 0.12:
            return
        self._last_preview = now
        jpeg = preview_jpeg(frame, None, flip=False)
        self._push_preview(jpeg, gesture)

    def _push_preview(self, jpeg: bytes, gesture: Gesture) -> None:
        self._bus.publish(
            CameraFrame(
                jpeg_b64=base64.b64encode(jpeg).decode("ascii"),
                hint=_hint_for(gesture),
                name=gesture.name,
            )
        )

    def _emit(self, gesture: Gesture) -> None:
        now = time.monotonic()
        changed = gesture.name != self._last_name
        moved = abs(gesture.x - self._last_x) > 0.012 or abs(gesture.y - self._last_y) > 0.012
        sized = abs(gesture.size - self._last_size) > 0.02
        turned = abs(_angle_delta(gesture.angle, self._last_angle)) > 0.035
        command = gesture.name in _COMMANDS and changed
        if (
            not command
            and not changed
            and not (gesture.name in {"present", "pinch"} and (moved or sized or turned))
        ):
            return
        if not command and now - self._last_push < 0.05 and not changed and not turned:
            return
        self._last_name = gesture.name
        self._last_x = gesture.x
        self._last_y = gesture.y
        self._last_size = gesture.size
        self._last_angle = gesture.angle
        self._last_push = now
        self._bus.publish(
            GestureSeen(
                name=gesture.name,
                x=gesture.x,
                y=gesture.y,
                size=gesture.size,
                angle=gesture.angle,
            )
        )
        if command:
            self._act(gesture)
        elif changed and gesture.name == "present":
            self._bus.publish(Activity(kind="gestures", message="hand seen", status="ok"))

    def _act(self, gesture: Gesture) -> None:
        if gesture.name == "swipe_right":
            self._volume(10, "swipe right — volume up")
        elif gesture.name == "swipe_left":
            self._volume(-10, "swipe left — volume down")
        elif gesture.name == "pinch_click":
            on = self._listening
            label = "quick pinch — listening on" if on else "quick pinch — listening off"
            self._bus.publish(Activity(kind="gestures", message=label, status="ok"))
            self._bus.publish(ListenRequested(on=on, reason="gesture"))
        elif gesture.name == "open_palm":
            self._bus.publish(
                Activity(kind="gestures", message="open palm — listening on", status="ok")
            )
            self._bus.publish(ListenRequested(on=True, reason="gesture"))
        elif gesture.name == "fist":
            self._bus.publish(
                Activity(kind="gestures", message="fist — listening off", status="ok")
            )
            self._bus.publish(ListenRequested(on=False, reason="gesture"))

    def _volume(self, delta: int, message: str) -> None:
        if self._nudge_volume is not None:
            self._nudge_volume(delta)
            self._bus.publish(Activity(kind="gestures", message=message, status="ok"))
            return
        try:
            from ultron.tools.volume import SetVolume

            result = SetVolume().run(SetVolume.Args(delta=delta))
            text = f"{message} ({result.message})" if result.message else message
            status = "ok" if result.ok else "failed"
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            text, status = f"{message}: {exc}", "failed"
        self._bus.publish(Activity(kind="gestures", message=text, status=status))


def _angle_delta(now: float, previous: float) -> float:
    delta = now - previous
    while delta > math.pi:
        delta -= math.tau
    while delta < -math.pi:
        delta += math.tau
    return delta


def _hint_for(gesture: Gesture) -> str:
    base = _HINTS.get(gesture.name, _HINTS["none"])
    if gesture.name in {"none"}:
        return base
    if gesture.name in {"present", "pinch"}:
        twist = int(math.degrees(gesture.angle))
        return f"{base} · orb {int(gesture.size * 100)}% · twist {twist}°"
    return f"{base} · orb {int(gesture.size * 100)}%"
