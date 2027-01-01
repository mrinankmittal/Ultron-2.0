"""MediaPipe pinch tracker. Same math as the AI Hand Gesture Control sample.

Thumb tip (4) and index tip (8) give a pixel distance; that distance is divided
by the palm length so the ratio stays stable as the hand moves toward the camera.
Hysteresis keeps a pinch from flickering at the threshold.
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from ultron.errors import ServiceError
from ultron.vision.hands import HandBlob

THUMB_TIP = 4
INDEX_TIP = 8
INDEX_MCP = 5
WRIST = 0
# Start a pinch only below this; stay pinched until the ratio rises past release.
PINCH_START = 0.38
PINCH_RELEASE = 0.52
# Pinch ratio at the smallest and largest orb. Spread fingers to grow it.
_ORB_RATIO_MIN = 0.20
_ORB_RATIO_MAX = 1.15


@dataclass(frozen=True, slots=True)
class PinchResult:
    detected: bool
    pinch_active: bool
    pinch_rose: bool
    pinch_fell: bool
    x: float
    y: float
    distance_px: float
    pinch_ratio: float
    scale: float
    angle: float
    fps: float
    frame: Any
    blob: HandBlob | None


def calculate_pinch_ratio(
    hand_landmarks: Any, width: int, height: int
) -> tuple[tuple[int, int], tuple[int, int], float, float]:
    """Return thumb tip, index tip, pixel distance, and distance / palm length."""

    def pixel(index: int) -> tuple[int, int]:
        point = hand_landmarks.landmark[index]
        return int(point.x * width), int(point.y * height)

    thumb_tip = pixel(THUMB_TIP)
    index_tip = pixel(INDEX_TIP)
    raw_distance = math.hypot(thumb_tip[0] - index_tip[0], thumb_tip[1] - index_tip[1])
    wrist = pixel(WRIST)
    knuckle = pixel(INDEX_MCP)
    reference = math.hypot(wrist[0] - knuckle[0], wrist[1] - knuckle[1])
    pinch_ratio = raw_distance / reference if reference > 1.0 else 1.0
    return thumb_tip, index_tip, raw_distance, pinch_ratio


def pinch_angle(thumb_tip: tuple[int, int], index_tip: tuple[int, int]) -> float:
    """Radians of the thumb→index line. Twist that line to spin the orb."""
    return math.atan2(index_tip[1] - thumb_tip[1], index_tip[0] - thumb_tip[0])


def orb_scale_from_pinch(pinch_ratio: float) -> float:
    """Map thumb–index span to 0..1. Closed pinch shrinks the orb; open fingers grow it."""
    span = _ORB_RATIO_MAX - _ORB_RATIO_MIN
    return max(0.0, min(1.0, (float(pinch_ratio) - _ORB_RATIO_MIN) / span))


def recognize_gesture(pinch_ratio: float, pinch_active: bool) -> bool:
    """Hysteresis: a tighter ratio starts the pinch than the ratio that ends it."""
    if pinch_active:
        return pinch_ratio < PINCH_RELEASE
    return pinch_ratio < PINCH_START


def draw_dashboard(
    frame: Any,
    hand_detected: bool,
    pinch_active: bool,
    distance_px: float,
    pinch_ratio: float,
    fps: float,
    orb_scale: float = 0.0,
    angle: float = 0.0,
) -> None:
    """Status strip in the corner of the preview — the sample's dashboard."""
    try:
        import cv2
    except ImportError:
        return
    height, width = frame.shape[:2]
    box_w = min(width - 12, 260)
    overlay = frame.copy()
    cv2.rectangle(overlay, (8, 8), (8 + box_w, 154), (12, 18, 28), -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)
    lines = (
        f"Hand: {'YES' if hand_detected else 'NO'}",
        f"Pinch: {'ON' if pinch_active else 'OFF'}",
        f"Orb: {int(orb_scale * 100)}%",
        f"Twist: {math.degrees(angle):.0f} deg",
        f"Dist: {distance_px:.0f}px",
        f"Ratio: {pinch_ratio:.2f}",
        f"FPS: {fps:.0f}",
    )
    color = (80, 255, 140) if pinch_active else (180, 220, 255)
    for index, text in enumerate(lines):
        cv2.putText(
            frame,
            text,
            (16, 28 + index * 18),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            color if index == 1 else (220, 230, 240),
            1,
            cv2.LINE_AA,
        )


def draw_pinch_overlay(
    frame: Any,
    thumb_tip: tuple[int, int],
    index_tip: tuple[int, int],
    pinch_active: bool,
) -> None:
    try:
        import cv2
    except ImportError:
        return
    cv2.circle(frame, thumb_tip, 10, (255, 0, 255), cv2.FILLED)
    cv2.circle(frame, index_tip, 10, (255, 0, 255), cv2.FILLED)
    line_color = (0, 255, 0) if pinch_active else (255, 180, 0)
    cv2.line(frame, thumb_tip, index_tip, line_color, 3)


class PinchSession:
    """One MediaPipe Hands instance plus the pinch / FPS / overlay state."""

    def __init__(self, hands: Any | None = None) -> None:
        self._hands = hands
        self._owns_hands = hands is None
        self.pinch_active = False
        self.distance_history: deque[float] = deque(maxlen=5)
        self.fps = 0.0
        self._previous_frame_time = 0.0

    @staticmethod
    def try_create() -> PinchSession | None:
        try:
            import mediapipe as mp
        except ImportError:
            return None
        hands = mp.solutions.hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            model_complexity=1,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.5,
        )
        return PinchSession(hands)

    def close(self) -> None:
        if self._owns_hands and self._hands is not None:
            closer = getattr(self._hands, "close", None)
            if callable(closer):
                closer()
        self._hands = None

    def process(self, frame: Any) -> PinchResult:
        try:
            import cv2
        except ImportError as exc:
            raise ServiceError("OpenCV is required for pinch tracking.") from exc
        if self._hands is None:
            raise ServiceError("MediaPipe Hands is not loaded.")
        height, width = frame.shape[:2]
        work_w = 640
        work_h = max(16, int(round(640 * height / width)))
        work = cv2.resize(frame, (work_w, work_h), interpolation=cv2.INTER_AREA)
        view = cv2.flip(work, 1)
        rgb = cv2.cvtColor(view, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        result = self._hands.process(rgb)
        landmarks = None
        if result.multi_hand_landmarks:
            landmarks = result.multi_hand_landmarks[0]
        return self.apply_landmarks(view, landmarks)

    def apply_landmarks(self, frame: Any, hand_landmarks: Any | None) -> PinchResult:
        """Classify one already-mirrored frame. Tests inject landmarks here."""
        height, width = frame.shape[:2]
        was = self.pinch_active
        self._tick_fps()
        if hand_landmarks is None:
            self.distance_history.clear()
            self.pinch_active = False
            draw_dashboard(frame, False, False, 0.0, 0.0, self.fps)
            return PinchResult(
                detected=False,
                pinch_active=False,
                pinch_rose=False,
                pinch_fell=was,
                x=0.5,
                y=0.5,
                distance_px=0.0,
                pinch_ratio=0.0,
                scale=0.0,
                angle=0.0,
                fps=self.fps,
                frame=frame,
                blob=None,
            )
        thumb_tip, index_tip, raw_distance, pinch_ratio = calculate_pinch_ratio(
            hand_landmarks, width, height
        )
        self.distance_history.append(raw_distance)
        distance_px = sum(self.distance_history) / len(self.distance_history)
        self.pinch_active = recognize_gesture(pinch_ratio, self.pinch_active)
        scale = orb_scale_from_pinch(pinch_ratio)
        angle = pinch_angle(thumb_tip, index_tip)
        draw_pinch_overlay(frame, thumb_tip, index_tip, self.pinch_active)
        draw_dashboard(
            frame, True, self.pinch_active, distance_px, pinch_ratio, self.fps, scale, angle
        )
        palm_x = (hand_landmarks.landmark[WRIST].x + hand_landmarks.landmark[INDEX_MCP].x) / 2.0
        palm_y = (hand_landmarks.landmark[WRIST].y + hand_landmarks.landmark[INDEX_MCP].y) / 2.0
        # Frame is already mirrored; landmark x is also on that image.
        blob = HandBlob(
            x=float(palm_x),
            y=float(palm_y),
            area=0.03,
            circularity=0.5,
            fingers=2,
        )
        return PinchResult(
            detected=True,
            pinch_active=self.pinch_active,
            pinch_rose=self.pinch_active and not was,
            pinch_fell=(not self.pinch_active) and was,
            x=blob.x,
            y=blob.y,
            distance_px=distance_px,
            pinch_ratio=pinch_ratio,
            scale=scale,
            angle=angle,
            fps=self.fps,
            frame=frame,
            blob=blob,
        )

    def _tick_fps(self) -> None:
        now = time.perf_counter()
        if self._previous_frame_time > 0:
            elapsed = now - self._previous_frame_time
            if elapsed > 0:
                current = 1.0 / elapsed
                self.fps = current if self.fps == 0 else 0.8 * self.fps + 0.2 * current
        self._previous_frame_time = now
