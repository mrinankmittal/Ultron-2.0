"""Phase 8: leak-free start/stop cycles, process profile, snapshot polish."""

from __future__ import annotations

from ultron.app import Supervisor
from ultron.config import Settings
from ultron.core.assistant import Assistant
from ultron.core.lifecycle import (
    cycle_is_clean,
    format_profile,
    leftover_workers,
    profile_process,
)
from ultron.events import EventBus
from ultron.ui.server import UIServer
from ultron.vision.camera import CameraService
from ultron.vision.gestures import GestureService


def test_profile_process_reports_rss() -> None:
    profile = profile_process(cpu_interval_s=0.05)
    assert profile.rss_mb > 0
    assert profile.threads >= 1
    text = format_profile(profile)
    assert "rss" in text and "cpu" in text


def test_cycle_is_clean_flags_leaks() -> None:
    ok, detail = cycle_is_clean(leftover=[])
    assert ok is True
    assert detail == "clean"
    assert cycle_is_clean(leftover=[], camera_on=True)[0] is False
    assert cycle_is_clean(leftover=[], listening=True)[0] is False
    assert cycle_is_clean(leftover=["assistant"])[0] is False


def test_five_start_stop_cycles_leave_no_workers(settings: Settings, bus: EventBus) -> None:
    settings.vision.gestures = True
    before = set(leftover_workers())
    for _ in range(5):
        camera = CameraService(settings, bus, grab=lambda: b"jpeg")
        gestures = GestureService(settings, bus, camera, detect=lambda: None)
        assistant = Assistant(settings, bus)
        supervisor = Supervisor(bus)
        supervisor.add(camera)
        supervisor.add(gestures)
        supervisor.add(assistant)
        supervisor.start()
        assert camera.on is True
        reports = supervisor.stop()
        supervisor.close()
        ok, detail = cycle_is_clean(
            camera_on=camera.on,
            leftover=[name for name in leftover_workers() if name not in before],
            reports=reports,
        )
        assert ok, detail
        assert camera.on is False
    leftover = [name for name in leftover_workers() if name not in before]
    assert leftover == []


def test_snapshot_exposes_wake_and_live_mic(settings: Settings, bus: EventBus) -> None:
    settings.voice.wake_word = True
    settings.voice.auto_listen = True

    class _Mic:
        listening = True

    server = UIServer(settings, bus, microphone=_Mic())  # type: ignore[arg-type]
    server.start()
    try:
        snap = server.snapshot()
        assert snap["listening"] is True
        assert snap["system"]["wake_word"] is True
        assert snap["system"]["auto_listen"] is True
    finally:
        server.stop(timeout=1.0)
