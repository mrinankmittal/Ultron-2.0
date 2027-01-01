"""Phase 7: wake gate, weather, research, WhatsApp send, voices, camera, workflows."""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

import pytest

from tests.conftest import Recorder
from ultron.config import BUILTIN_WHATSAPP_CONTACTS, Settings
from ultron.core.assistant import Assistant
from ultron.events import (
    Activity,
    CameraChanged,
    ConfirmationRequested,
    EventBus,
    GestureSeen,
    ListeningChanged,
    ListenRequested,
    Reply,
    TextInput,
)
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.tools.clock import LocalTime
from ultron.tools.listen import StartListening, StopListening
from ultron.tools.news import GetNews
from ultron.tools.notes import memory_tools
from ultron.tools.registry import Registry
from ultron.tools.research import ResearchTopic
from ultron.tools.vision import CameraOff, CameraOn, DescribeScene, _model_present
from ultron.tools.voices import VOICES, ListVoices, SetVoice
from ultron.tools.weather import GetWeather
from ultron.tools.whatsapp import CallWhatsApp, SendWhatsApp
from ultron.ui.server import UIServer
from ultron.vision.camera import CameraService
from ultron.vision.gestures import GestureService
from ultron.vision.hands import HandBlob, HandTracker, detect_hand
from ultron.vision.pinch import (
    PinchSession,
    calculate_pinch_ratio,
    orb_scale_from_pinch,
    pinch_angle,
    recognize_gesture,
)
from ultron.voice.wake import WakeGate


def _run(assistant: Assistant, text: str, *, source: str = "ui") -> None:
    assistant.start()
    try:
        assistant.handle(TextInput(text=text, source=source))
    finally:
        assistant.stop(timeout=2)


def _weather_fetch(url: str) -> dict:
    if "geocoding" in url:
        return {
            "results": [
                {
                    "name": "Delhi",
                    "admin1": "Delhi",
                    "country": "India",
                    "latitude": 28.6,
                    "longitude": 77.2,
                }
            ]
        }
    return {
        "current": {
            "temperature_2m": 31,
            "relative_humidity_2m": 40,
            "weather_code": 0,
            "wind_speed_10m": 8,
        }
    }


def _research_fetch(url: str) -> dict | list:
    if "opensearch" in url:
        return ["photosynthesis", ["Photosynthesis"], [""], [""]]
    return {
        "title": "Photosynthesis",
        "extract": "Photosynthesis is how plants make food from light.",
        "type": "standard",
        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Photosynthesis"}},
    }


def test_wake_gate_ignores_speech_until_the_name() -> None:
    gate = WakeGate(enabled=True, name="Ultron", hold_s=20)
    missed = gate.consider("volume up", now=100.0)
    assert missed.heard is False
    named = gate.consider("Hey Ultron, volume up!", now=101.0)
    assert named.heard is True and named.text == "volume up" and named.ack_only is False
    follow = gate.consider("volume down", now=110.0)
    assert follow.heard is True and follow.text == "volume down"
    expired = gate.consider("volume down", now=130.0)
    assert expired.heard is False
    session = WakeGate(enabled=True, name="Ultron", hold_s=0)
    session.consider("Ultron", now=1.0)
    later = session.consider("volume down", now=10_000.0)
    assert later.heard is True and later.text == "volume down"
    alias = gate.consider("hey altron weather in delhi", now=180.0)
    assert alias.heard is True and alias.text == "weather in delhi"
    ack = gate.consider("okay ultron", now=200.0)
    assert ack.ack_only is True
    off = WakeGate(enabled=False, name="Ultron")
    assert off.consider("volume up").heard is True


def test_typed_input_is_never_wake_gated(settings: Settings, bus: EventBus) -> None:
    settings.voice.wake_word = True
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry([ListVoices()]),
    )
    _run(assistant, "list voices", source="ui")
    assert replies and "eric" in replies[0]


def test_voice_without_the_name_is_ignored(
    settings: Settings, bus: EventBus, recorder: Recorder
) -> None:
    settings.voice.wake_word = True
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(settings, bus, registry=Registry([ListVoices()]))
    _run(assistant, "list voices", source="voice")
    assert replies == []
    skipped = [item for item in recorder.of(Activity) if item.kind == "wake"]  # type: ignore[attr-defined]
    assert skipped and skipped[0].status == "skipped"  # type: ignore[attr-defined]


def test_voice_wake_name_alone_speaks_the_startup_greeting(
    settings: Settings, bus: EventBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.voice.wake_word = True
    monkeypatch.setattr("ultron.core.assistant.is_online", lambda timeout=1.0: True)
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(settings, bus)
    _run(assistant, "hey ultron", source="voice")
    expected = {
        line.format(title=settings.assistant.user_title)
        for line in settings.assistant.greetings_online
    }
    assert replies and replies[0] in expected


def test_voice_wake_ultron_alone_also_greets(
    settings: Settings, bus: EventBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.voice.wake_word = True
    monkeypatch.setattr("ultron.core.assistant.is_online", lambda timeout=1.0: True)
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(settings, bus)
    _run(assistant, "Ultron", source="voice")
    assert replies and settings.assistant.user_title in replies[0]


def test_weather_reads_open_meteo(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(settings, bus, registry=Registry([GetWeather(fetch=_weather_fetch)]))
    _run(assistant, "weather in delhi")
    assert replies
    assert "31" in replies[0] and "Delhi" in replies[0] and "clear" in replies[0]


def test_weather_without_a_place_asks_for_one(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(settings, bus, registry=Registry([GetWeather(fetch=_weather_fetch)]))
    _run(assistant, "whats the weather")
    assert replies and "city" in replies[0].lower()


def test_weather_uses_home_place(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(
        settings, bus, registry=Registry([GetWeather(home_place="Delhi", fetch=_weather_fetch)])
    )
    _run(assistant, "whats the weather")
    assert replies and "31" in replies[0]


def test_news_is_spoken_from_the_feed(settings: Settings, bus: EventBus) -> None:
    xml = (
        "<rss><channel>"
        "<item><title>Parliament met today</title></item>"
        "<item><title>Markets closed higher</title></item>"
        "</channel></rss>"
    )
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(settings, bus, registry=Registry([GetNews(fetch=lambda _url: xml)]))
    _run(assistant, "latest news")
    assert replies
    assert "Parliament met today" in replies[0]
    assert "The Hindu" in replies[0] or "BBC" in replies[0] or "NDTV" in replies[0]


def test_research_cites_wikipedia(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(settings, bus, registry=Registry([ResearchTopic(fetch=_research_fetch)]))
    _run(assistant, "research photosynthesis")
    assert replies
    assert "Photosynthesis" in replies[0]
    assert "wikipedia.org" in replies[0]


def test_whatsapp_sends_without_asking(settings: Settings, bus: EventBus) -> None:
    opened: list[str] = []
    sent: list[str] = []
    asked: list[str] = []
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    bus.subscribe(ConfirmationRequested, lambda event: asked.append(event.summary))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(
            [
                SendWhatsApp(
                    opener=opened.append,
                    focus=lambda: True,
                    send=lambda: sent.append("enter"),
                    wait=lambda _s: None,
                )
            ]
        ),
    )
    _run(assistant, "send a whatsapp to +91 9876543210 saying running late")
    assert asked == []
    assert opened == ["whatsapp://send?phone=919876543210&text=running%20late"]
    assert sent == ["enter", "enter"]
    assert replies and "Sent on WhatsApp" in replies[0]


def test_whatsapp_mummy_sends_without_asking(settings: Settings, bus: EventBus) -> None:
    opened: list[str] = []
    asked: list[str] = []
    bus.subscribe(ConfirmationRequested, lambda event: asked.append(event.summary))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(
            [
                SendWhatsApp(
                    contacts=BUILTIN_WHATSAPP_CONTACTS,
                    opener=opened.append,
                    focus=lambda: True,
                    send=lambda: None,
                    wait=lambda _s: None,
                )
            ]
        ),
    )
    _run(assistant, "send a message to mummy how are you doing")
    assert asked == []
    assert opened == ["whatsapp://send?phone=919891326111&text=how%20are%20you%20doing"]


def test_whatsapp_voice_call_mummy_without_asking(settings: Settings, bus: EventBus) -> None:
    opened: list[str] = []
    asked: list[str] = []
    bus.subscribe(ConfirmationRequested, lambda event: asked.append(event.summary))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(
            [
                CallWhatsApp(
                    contacts=BUILTIN_WHATSAPP_CONTACTS,
                    opener=opened.append,
                    focus=lambda: True,
                    click=lambda _kind: True,
                    wait=lambda _s: None,
                )
            ]
        ),
    )
    _run(assistant, "make a voice call to mummy")
    assert asked == []
    assert opened == ["whatsapp://send?phone=919891326111"]


def test_list_and_set_voice(settings: Settings, bus: EventBus) -> None:
    applied: list[str] = []
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(
        settings, bus, registry=Registry([ListVoices(), SetVoice(apply=applied.append)])
    )
    assistant.start()
    try:
        assistant.handle(TextInput(text="list voices"))
        assistant.handle(TextInput(text="change voice to jenny"))
    finally:
        assistant.stop(timeout=2)
    assert any("jenny" in text for text in replies)
    assert applied == [VOICES["jenny"]]


def test_start_and_stop_listening_commands(settings: Settings, bus: EventBus) -> None:
    applied: list[bool] = []
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry([StartListening(applied.append), StopListening(applied.append)]),
    )
    assistant.start()
    try:
        assistant.handle(TextInput(text="start listening"))
        assistant.handle(TextInput(text="stop listening"))
    finally:
        assistant.stop(timeout=2)
    assert applied == [True, False]
    assert any("Listening" in text for text in replies)
    assert any("Microphone off" in text for text in replies)


def test_local_time_uses_the_injected_clock(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    frozen = datetime(2026, 10, 24, 9, 5)
    assistant = Assistant(settings, bus, registry=Registry([LocalTime(clock=lambda: frozen)]))
    _run(assistant, "what time is it")
    assert replies and "Saturday" in replies[0] and "09:05" in replies[0]


def test_camera_stays_off_until_asked_and_releases_on_stop(
    settings: Settings, bus: EventBus
) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    camera.start()
    assert camera.on is False
    CameraOn(camera).run(CameraOn.Args())
    assert camera.on is True
    CameraOff(camera).run(CameraOff.Args())
    assert camera.on is False
    CameraOn(camera).run(CameraOn.Args())
    camera.stop(1.0)
    assert camera.on is False
    events = []
    bus.subscribe(CameraChanged, events.append)
    camera.enable(reason="test")
    camera.disable(reason="test")
    assert [(event.on, event.reason) for event in events] == [(True, "test"), (False, "test")]


def test_describe_scene_is_one_shot(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    camera.start()
    tool = DescribeScene(
        camera,
        host="http://127.0.0.1:11434",
        model="moondream",
        describe=lambda jpeg, model, host: "A desk lamp on a table.",
    )
    result = tool.run(tool.Args())
    assert result.ok is True
    assert "desk lamp" in result.message
    assert camera.on is False


def test_describe_scene_reports_a_missing_model(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    camera.start()

    def boom(*_args: object) -> str:
        raise RuntimeError("moondream is not pulled")

    tool = DescribeScene(
        camera,
        host="http://127.0.0.1:11434",
        model="moondream",
        describe=boom,
    )
    result = tool.run(tool.Args())
    assert result.ok is False
    assert "ollama pull moondream" in result.message
    assert camera.on is False


def test_model_present_matches_aliases() -> None:
    class _Named:
        def __init__(self, model: str) -> None:
            self.model = model

    class _Listing:
        models = [_Named("moondream:latest")]

    class _Client:
        def list(self) -> _Listing:
            return _Listing()

    assert _model_present(_Client(), "moondream") is True
    assert _model_present(_Client(), "llava") is False


def test_gestures_off_never_open_the_camera(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    settings.vision.gestures = False
    service = GestureService(settings, bus, camera, detect=lambda: None)
    service.start()
    assert camera.on is False
    service.stop(1.0)
    assert camera.on is False


def test_gestures_on_release_the_camera_on_stop(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    settings.vision.gestures = True
    service = GestureService(settings, bus, camera, detect=lambda: None)
    service.start()
    assert camera.on is True
    service.stop(1.0)
    assert camera.on is False


def test_camera_holders_keep_the_device_until_the_last_release(
    settings: Settings, bus: EventBus
) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    camera.enable(reason="panel")
    camera.enable(reason="gestures")
    camera.disable(reason="panel")
    assert camera.on is True
    camera.disable(reason="gestures")
    assert camera.on is False


def test_camera_off_force_releases_every_holder(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    camera.enable(reason="panel")
    camera.enable(reason="gestures")
    camera.disable(reason="panel", force=True)
    assert camera.on is False


def _hold(tracker: HandTracker, blob: HandBlob, clock: list[float], start: float) -> None:
    for index in range(6):
        clock[0] = start + index * 0.06
        tracker.update(blob)


def test_hand_tracker_classifies_swipe_palm_and_fist() -> None:
    clock = [0.0]
    tracker = HandTracker(clock=lambda: clock[0])
    still = HandBlob(x=0.24, y=0.6, area=0.03, circularity=0.5)
    _hold(tracker, still, clock, 0.0)
    gesture = tracker.update(still)
    for index, x in enumerate((0.36, 0.50, 0.64, 0.74)):
        clock[0] = 0.40 + index * 0.07
        gesture = tracker.update(HandBlob(x=x, y=0.6, area=0.03, circularity=0.5))
        if gesture.name == "swipe_right":
            break
    assert gesture.name == "swipe_right"

    clock[0] = 3.0
    palm = HandBlob(x=0.5, y=0.55, area=0.08, circularity=0.4)
    assert tracker.update(palm).name == "present"
    clock[0] = 3.5
    assert tracker.update(palm).name == "open_palm"

    clock[0] = 5.5
    fist = HandBlob(x=0.5, y=0.55, area=0.03, circularity=0.8)
    assert tracker.update(fist).name == "present"
    clock[0] = 6.0
    assert tracker.update(fist).name == "fist"
    for _ in range(4):
        assert tracker.update(None).name == "present"
    assert tracker.update(None).name == "none"


class _Pt:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y
        self.z = 0.0


class _Hand:
    def __init__(self, points: dict[int, tuple[float, float]]) -> None:
        self.landmark = [_Pt(0.5, 0.5) for _ in range(21)]
        for index, (x, y) in points.items():
            self.landmark[index] = _Pt(x, y)


def _hand(*, thumb: tuple[float, float], index: tuple[float, float]) -> _Hand:
    return _Hand(
        {
            0: (0.50, 0.78),
            5: (0.50, 0.50),
            4: thumb,
            8: index,
        }
    )


def test_pinch_ratio_and_hysteresis() -> None:
    closed = _hand(thumb=(0.50, 0.40), index=(0.51, 0.40))
    opened = _hand(thumb=(0.35, 0.35), index=(0.65, 0.35))
    _tip, _index, _dist, closed_ratio = calculate_pinch_ratio(closed, 640, 480)
    _t2, _i2, _d2, open_ratio = calculate_pinch_ratio(opened, 640, 480)
    assert closed_ratio < 0.30
    assert open_ratio > 0.60
    assert recognize_gesture(0.20, False) is True
    assert recognize_gesture(0.45, True) is True
    assert recognize_gesture(0.60, True) is False
    assert recognize_gesture(0.45, False) is False
    assert orb_scale_from_pinch(0.20) == 0.0
    assert orb_scale_from_pinch(1.15) == 1.0
    assert orb_scale_from_pinch(closed_ratio) < orb_scale_from_pinch(open_ratio)
    assert pinch_angle((0, 0), (10, 0)) == pytest.approx(0.0)
    assert pinch_angle((0, 0), (0, 10)) == pytest.approx(math.pi / 2)


def test_held_pinch_only_scales_the_orb(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    settings.vision.gestures = False
    session = PinchSession(hands=object())
    clock = [0.0]
    service = GestureService(
        settings, bus, camera, detect=lambda: None, pinch=session, clock=lambda: clock[0]
    )
    listens: list[ListenRequested] = []
    seen: list[GestureSeen] = []
    bus.subscribe(ListenRequested, listens.append)
    bus.subscribe(GestureSeen, seen.append)
    import numpy as np

    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    closed = session.apply_landmarks(frame.copy(), _hand(thumb=(0.50, 0.40), index=(0.51, 0.41)))
    service.apply_pinch(closed)
    clock[0] = 0.80
    opened = session.apply_landmarks(frame.copy(), _hand(thumb=(0.30, 0.30), index=(0.70, 0.30)))
    service.apply_pinch(opened)
    assert listens == []
    assert opened.scale > closed.scale
    assert seen[-1].size == opened.scale
    assert seen[-1].angle == pytest.approx(opened.angle)
    vertical = session.apply_landmarks(frame.copy(), _hand(thumb=(0.50, 0.28), index=(0.50, 0.62)))
    service.apply_pinch(vertical)
    assert abs(seen[-1].angle - opened.angle) > 0.8


def test_quick_pinch_toggles_the_mic(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    settings.vision.gestures = False
    session = PinchSession(hands=object())
    clock = [0.0]
    service = GestureService(
        settings, bus, camera, detect=lambda: None, pinch=session, clock=lambda: clock[0]
    )
    listens: list[ListenRequested] = []
    bus.subscribe(ListenRequested, listens.append)
    import numpy as np

    service.start()
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    closed = session.apply_landmarks(frame.copy(), _hand(thumb=(0.50, 0.40), index=(0.51, 0.41)))
    service.apply_pinch(closed)
    clock[0] = 0.20
    opened = session.apply_landmarks(frame.copy(), _hand(thumb=(0.30, 0.30), index=(0.70, 0.30)))
    service.apply_pinch(opened)
    assert [event.on for event in listens] == [True]
    closed = session.apply_landmarks(frame.copy(), _hand(thumb=(0.50, 0.40), index=(0.51, 0.41)))
    clock[0] = 1.00
    service.apply_pinch(closed)
    clock[0] = 1.18
    opened = session.apply_landmarks(frame.copy(), _hand(thumb=(0.30, 0.30), index=(0.70, 0.30)))
    service.apply_pinch(opened)
    assert [event.on for event in listens] == [True, False]


def test_external_listening_change_cancels_a_pending_pinch(
    settings: Settings, bus: EventBus
) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    session = PinchSession(hands=object())
    clock = [0.0]
    service = GestureService(
        settings, bus, camera, detect=lambda: None, pinch=session, clock=lambda: clock[0]
    )
    listens: list[ListenRequested] = []
    bus.subscribe(ListenRequested, listens.append)
    import numpy as np

    service.start()
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    closed = session.apply_landmarks(frame.copy(), _hand(thumb=(0.50, 0.40), index=(0.51, 0.41)))
    service.apply_pinch(closed)
    bus.publish(ListeningChanged(on=False, reason="test"))
    clock[0] = 0.20
    opened = session.apply_landmarks(frame.copy(), _hand(thumb=(0.30, 0.30), index=(0.70, 0.30)))
    service.apply_pinch(opened)
    service.stop(timeout=1)
    assert listens == []


def test_slow_hand_motion_is_not_a_swipe() -> None:
    clock = [0.0]
    tracker = HandTracker(clock=lambda: clock[0])
    for index in range(20):
        clock[0] = index * 0.08
        gesture = tracker.update(HandBlob(x=0.22 + index * 0.02, y=0.6, area=0.03, circularity=0.5))
        assert gesture.name not in {"swipe_left", "swipe_right"}


def test_detect_hand_finds_a_skin_blob() -> None:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    ycrcb = np.zeros((240, 320, 3), dtype=np.uint8)
    ycrcb[:] = (40, 80, 40)
    ycrcb[110:200, 120:210] = (150, 150, 100)
    frame = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)
    blob = detect_hand(frame)
    assert blob is not None
    assert 0.25 < blob.x < 0.75
    assert blob.area > 0.05
    assert detect_hand(np.zeros((240, 320, 3), dtype=np.uint8)) is None


def test_gesture_commands_steer_volume_and_the_mic(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    settings.vision.gestures = False
    nudges: list[int] = []
    service = GestureService(settings, bus, camera, detect=lambda: None, nudge_volume=nudges.append)
    seen: list[GestureSeen] = []
    listens: list[ListenRequested] = []
    bus.subscribe(GestureSeen, seen.append)
    bus.subscribe(ListenRequested, listens.append)

    service.process_blob(HandBlob(x=0.4, y=0.5, area=0.03, circularity=0.5))
    assert seen and seen[-1].name == "present"

    clock = [10.0]
    service._tracker = HandTracker(clock=lambda: clock[0])
    still = HandBlob(x=0.72, y=0.55, area=0.03, circularity=0.5)
    _hold(service._tracker, still, clock, 10.0)
    for index, x in enumerate((0.58, 0.44, 0.32, 0.22)):
        clock[0] = 10.40 + index * 0.07
        service.process_blob(HandBlob(x=x, y=0.55, area=0.03, circularity=0.5))
    assert -10 in nudges

    clock[0] = 13.0
    palm = HandBlob(x=0.5, y=0.55, area=0.09, circularity=0.35)
    service.process_blob(palm)
    clock[0] = 13.4
    service.process_blob(palm)
    clock[0] = 13.9
    service.process_blob(palm)
    assert any(event.on is True and event.reason == "gesture" for event in listens)

    clock[0] = 16.0
    fist = HandBlob(x=0.5, y=0.55, area=0.03, circularity=0.85)
    service.process_blob(fist)
    clock[0] = 16.4
    service.process_blob(fist)
    clock[0] = 16.9
    service.process_blob(fist)
    assert any(event.on is False and event.reason == "gesture" for event in listens)


def test_good_morning_runs_time_then_weather(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    frozen = datetime(2026, 10, 24, 9, 5)
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(
            [
                LocalTime(clock=lambda: frozen),
                GetWeather(home_place="Delhi", fetch=_weather_fetch),
            ]
        ),
    )
    _run(assistant, "good morning")
    assert replies
    assert "Saturday" in replies[0] and "31" in replies[0]


def test_good_afternoon_is_the_same_workflow(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    frozen = datetime(2026, 10, 24, 15, 5)
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(
            [
                LocalTime(clock=lambda: frozen),
                GetWeather(home_place="Delhi", fetch=_weather_fetch),
            ]
        ),
    )
    _run(assistant, "good afternoon")
    assert replies
    assert "Saturday" in replies[0] and "31" in replies[0]


def test_research_and_note_saves_the_briefing(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry([ResearchTopic(fetch=_research_fetch), *memory_tools(store)]),
        store=store,
    )
    _run(assistant, "research photosynthesis and note it")
    assert replies and "Noted" in replies[0]
    notes = store.list_notes()
    assert notes and "Photosynthesis" in notes[0].body


def test_panel_snapshot_tracks_the_camera(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    server = UIServer(settings, bus, camera=camera)
    server.start()
    try:
        snap = server.snapshot()
        assert snap["cam_available"] is True
        assert snap["camera_on"] is False
        assert server.set_camera(True) is True
        assert server.camera_on is True
        assert server.snapshot()["camera_on"] is True
        assert server.set_camera(False) is True
        assert server.camera_on is False
    finally:
        server.stop(timeout=1.0)


def test_panel_sees_a_camera_already_held(settings: Settings, bus: EventBus) -> None:
    camera = CameraService(settings, bus, grab=lambda: b"jpeg")
    camera.enable(reason="gestures")
    server = UIServer(settings, bus, camera=camera)
    server.start()
    try:
        assert server.camera_on is True
        assert server.snapshot()["camera_on"] is True
        pushed: list[object] = []
        server._push = lambda name, payload: pushed.append((name, payload))  # type: ignore[method-assign]
        server._on_gesture(GestureSeen(name="present", x=0.3, y=0.6, size=0.04))
        assert pushed and pushed[0][0] == "on_gesture"
        assert pushed[0][1]["x"] == 0.3
    finally:
        server.stop(timeout=1.0)
        camera.disable(reason="gestures")
