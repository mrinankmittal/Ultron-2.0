"""OpenCV hand blob + swipe tracker. No MediaPipe; works on the existing camera frame."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ultron.errors import ServiceError

_MIN_AREA = 0.008
_MAX_AREA = 0.42
_SWIPE_DX = 0.32
_SWIPE_S = 0.48
_HOLD_S = 0.45
_COOLDOWN_S = 1.6
_STILL_S = 0.22
_STILL_STEP = 0.038
_GRACE_MISSES = 4
_SMOOTH = 0.42


@dataclass(frozen=True, slots=True)
class HandBlob:
    x: float
    y: float
    area: float
    circularity: float
    fingers: int = 0


@dataclass(frozen=True, slots=True)
class Gesture:
    name: str
    x: float
    y: float
    size: float
    angle: float = 0.0


def decode_bgr(jpeg: bytes) -> Any:
    """JPEG bytes -> BGR array. Raises ``ServiceError`` when OpenCV cannot decode."""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise ServiceError("The vision extra is not installed.") from exc
    array = np.frombuffer(jpeg, dtype=np.uint8)
    frame = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if frame is None:
        raise ServiceError("The camera frame was not readable.")
    return frame


def detect_hand(frame: Any) -> HandBlob | None:
    """Largest skin-coloured blob that looks like a hand, or None.

    Faces (large, high, oval blobs) are ignored so a seated user is not treated as a hand.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    height, width = frame.shape[:2]
    if height < 16 or width < 16:
        return None
    work_w = 320
    work_h = max(16, int(round(320 * height / width)))
    work = cv2.resize(frame, (work_w, work_h), interpolation=cv2.INTER_AREA)
    ycrcb = cv2.cvtColor(work, cv2.COLOR_BGR2YCrCb)
    hsv = cv2.cvtColor(work, cv2.COLOR_BGR2HSV)
    mask_y = cv2.inRange(
        ycrcb, np.array((0, 125, 70), np.uint8), np.array((255, 180, 135), np.uint8)
    )
    mask_h = cv2.bitwise_or(
        cv2.inRange(hsv, np.array((0, 20, 40), np.uint8), np.array((28, 200, 255), np.uint8)),
        cv2.inRange(hsv, np.array((158, 20, 40), np.uint8), np.array((180, 200, 255), np.uint8)),
    )
    mask = cv2.bitwise_or(mask_y, mask_h)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best: HandBlob | None = None
    best_score = 0.0
    frame_area = float(work_h * work_w)
    for contour in contours:
        raw_area = float(cv2.contourArea(contour))
        area = raw_area / frame_area
        if area < _MIN_AREA or area > _MAX_AREA:
            continue
        peri = float(cv2.arcLength(contour, True))
        if peri < 8:
            continue
        _x, _y, box_w, box_h = cv2.boundingRect(contour)
        aspect = box_w / max(1.0, float(box_h))
        if aspect < 0.28 or aspect > 2.6:
            continue
        moments = cv2.moments(contour)
        if moments["m00"] <= 1:
            continue
        img_x = (moments["m10"] / moments["m00"]) / work_w
        img_y = (moments["m01"] / moments["m00"]) / work_h
        if _looks_like_face(img_x, img_y, area, aspect):
            continue
        circularity = min(1.0, (4.0 * math.pi * raw_area) / (peri * peri))
        fingers = _finger_gaps(contour, peri)
        # Mirror X so the user's right is the orb's right.
        cx = 1.0 - float(img_x)
        cy = float(img_y)
        score = area * (1.25 if cy > 0.40 else 0.45) * (1.1 if fingers >= 2 else 1.0)
        if score > best_score:
            best_score = score
            best = HandBlob(
                x=cx,
                y=cy,
                area=float(area),
                circularity=circularity,
                fingers=fingers,
            )
    return best


def preview_jpeg(frame: Any, blob: HandBlob | None, *, flip: bool = True) -> bytes:
    """Small JPEG for the panel preview. ``flip`` mirrors a raw camera frame."""
    try:
        import cv2
    except ImportError as exc:
        raise ServiceError("OpenCV is required to encode a preview.") from exc
    height, width = frame.shape[:2]
    work_w = 320
    work_h = max(16, int(round(320 * height / width)))
    work = cv2.resize(frame, (work_w, work_h), interpolation=cv2.INTER_AREA)
    view = cv2.flip(work, 1) if flip else work
    if blob is not None:
        px = int(max(4, min(work_w - 5, blob.x * work_w)))
        py = int(max(4, min(work_h - 5, blob.y * work_h)))
        radius = max(12, int(math.sqrt(blob.area) * work_w * 0.55))
        cv2.circle(view, (px, py), radius, (80, 220, 255), 2)
        cv2.circle(view, (px, py), 4, (220, 250, 255), -1)
    ok, encoded = cv2.imencode(".jpg", view, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
    if not ok:
        raise ServiceError("I could not encode the camera preview.")
    return bytes(encoded)


class HandTracker:
    """Turn a stream of blobs into present / palm / fist / swipe gestures.

    Swipes only fire after the hand has been still, then flicked sideways. Slow
    motion that steers the orb does not count.
    """

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._path: deque[tuple[float, float, float]] = deque(maxlen=16)
        self._palm_since = 0.0
        self._fist_since = 0.0
        self._cool_until = 0.0
        self._smooth_x = 0.5
        self._smooth_y = 0.5
        self._misses = 0
        self._still_for = 0.0
        self._armed = False
        self._origin = (0.5, 0.5)
        self._move_started = 0.0
        self._last_raw: tuple[float, float] | None = None
        self._last = Gesture(name="none", x=0.5, y=0.5, size=0.0)

    def update(self, blob: HandBlob | None) -> Gesture:
        now = self._clock()
        if blob is None:
            self._misses += 1
            if self._misses <= _GRACE_MISSES and self._last.name != "none":
                faded = Gesture(
                    name="present",
                    x=self._smooth_x,
                    y=self._smooth_y,
                    size=self._last.size * 0.85,
                )
                self._last = faded
                return faded
            self._reset_motion()
            self._last = Gesture(name="none", x=self._last.x, y=self._last.y, size=0.0)
            return self._last
        self._misses = 0
        raw_x, raw_y = blob.x, blob.y
        if self._last.name == "none" or self._last_raw is None:
            self._smooth_x, self._smooth_y = raw_x, raw_y
            step = 0.0
            dt = 0.05
        else:
            self._smooth_x += _SMOOTH * (raw_x - self._smooth_x)
            self._smooth_y += _SMOOTH * (raw_y - self._smooth_y)
            step = math.hypot(raw_x - self._last_raw[0], raw_y - self._last_raw[1])
            prev_t = self._path[-1][2] if self._path else now
            dt = max(0.0, now - prev_t)
        self._last_raw = (raw_x, raw_y)
        self._path.append((raw_x, raw_y, now))
        out_x, out_y = self._smooth_x, self._smooth_y
        swipe = self._swipe(raw_x, raw_y, step, dt, now)
        if swipe is not None and now >= self._cool_until:
            self._cool_until = now + _COOLDOWN_S
            self._reset_motion(keep_smooth=True)
            self._last = Gesture(name=swipe, x=out_x, y=out_y, size=blob.area)
            return self._last
        if step >= _STILL_STEP:
            self._palm_since = 0.0
            self._fist_since = 0.0
            self._last = Gesture(name="present", x=out_x, y=out_y, size=blob.area)
            return self._last
        shape = _shape(blob)
        if shape == "open_palm":
            self._palm_since = self._palm_since or now
            self._fist_since = 0.0
            if now - self._palm_since >= _HOLD_S and now >= self._cool_until:
                self._cool_until = now + _COOLDOWN_S
                self._palm_since = 0.0
                self._last = Gesture(name="open_palm", x=out_x, y=out_y, size=blob.area)
                return self._last
        elif shape == "fist":
            self._fist_since = self._fist_since or now
            self._palm_since = 0.0
            if now - self._fist_since >= _HOLD_S and now >= self._cool_until:
                self._cool_until = now + _COOLDOWN_S
                self._fist_since = 0.0
                self._last = Gesture(name="fist", x=out_x, y=out_y, size=blob.area)
                return self._last
        else:
            self._palm_since = 0.0
            self._fist_since = 0.0
        self._last = Gesture(name="present", x=out_x, y=out_y, size=blob.area)
        return self._last

    def _swipe(self, x: float, y: float, step: float, dt: float, now: float) -> str | None:
        if step < _STILL_STEP:
            self._still_for += max(dt, 0.0)
            if self._still_for >= _STILL_S:
                self._armed = True
                self._origin = (x, y)
            self._move_started = 0.0
            return None
        self._still_for = 0.0
        if not self._armed:
            return None
        if self._move_started == 0.0:
            self._move_started = now
        elapsed = now - self._move_started
        if elapsed > _SWIPE_S:
            self._armed = False
            self._move_started = 0.0
            return None
        dx = x - self._origin[0]
        dy = y - self._origin[1]
        if abs(dx) < _SWIPE_DX or abs(dy) > 0.18:
            return None
        self._armed = False
        self._move_started = 0.0
        return "swipe_right" if dx > 0 else "swipe_left"

    def _reset_motion(self, *, keep_smooth: bool = False) -> None:
        self._path.clear()
        self._palm_since = 0.0
        self._fist_since = 0.0
        self._still_for = 0.0
        self._armed = False
        self._move_started = 0.0
        self._misses = 0
        self._last_raw = None
        if not keep_smooth:
            self._smooth_x = 0.5
            self._smooth_y = 0.5


def _shape(blob: HandBlob) -> str:
    if blob.fingers >= 3 or (blob.area >= 0.045 and blob.circularity <= 0.64):
        return "open_palm"
    if blob.fingers <= 1 and blob.area <= 0.055 and blob.circularity >= 0.58:
        return "fist"
    return "present"


def _looks_like_face(img_x: float, img_y: float, area: float, aspect: float) -> bool:
    if img_y < 0.42 and 0.62 < aspect < 1.45 and area > 0.07:
        return True
    if img_y < 0.50 and area > 0.20:
        return True
    if img_y < 0.22 and 0.35 < img_x < 0.65:
        return True
    return False


def _finger_gaps(contour: Any, peri: float) -> int:
    try:
        import cv2
        import numpy as np
    except ImportError:
        return 0
    if peri < 20 or len(contour) < 12:
        return 0
    points = np.asarray(contour, dtype=np.int32)
    hull = cv2.convexHull(points, returnPoints=False)
    if hull is None or len(hull) < 4:
        return 0
    try:
        defects = cv2.convexityDefects(points, hull)
    except cv2.error:
        return 0
    if defects is None:
        return 0
    gaps = 0
    floor = max(12.0, peri * 0.04) * 256.0
    rows = np.asarray(defects).reshape(-1, 4)
    for _s, _e, _f, depth in rows:
        if float(depth) > floor:
            gaps += 1
    if gaps == 0:
        return 0
    return min(5, gaps + 1)
