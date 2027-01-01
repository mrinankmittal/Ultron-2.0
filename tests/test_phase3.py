"""End-to-end through the assistant: confirmation, audit, activity feed, battery, panel."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from ultron.config import Settings
from ultron.core.assistant import Assistant
from ultron.core.battery import BatteryWatch
from ultron.events import (
    Activity,
    ConfirmationAnswer,
    ConfirmationClosed,
    ConfirmationRequested,
    EventBus,
    Reply,
    SpeakRequest,
    TextInput,
)
from ultron.memory.audit import AuditLog, redact
from ultron.tools.apps import OpenApplication
from ultron.tools.power import PowerAction
from ultron.tools.registry import Registry
from ultron.tools.system import SystemSnapshot, SystemStatus
from ultron.ui.server import UIServer


def _power(calls: list[list[str]]) -> PowerAction:
    def fake_exe(argv):  # type: ignore[no-untyped-def]
        calls.append(list(argv))
        return 0

    return PowerAction(delay_s=30, shutdown_exe=fake_exe, lock=lambda: None, sleep=lambda: None)


def _run_turn(assistant: Assistant, text: str) -> None:
    assistant.start()
    try:
        assistant.handle(TextInput(text=text))
    finally:
        assistant.stop(timeout=2)


def _answer(bus: EventBus, accepted: bool) -> None:
    bus.subscribe(
        ConfirmationRequested,
        lambda e: bus.publish(ConfirmationAnswer(request_id=e.request_id, accepted=accepted)),
    )


def test_cancel_runs_nothing_and_is_audited(settings: Settings, bus: EventBus) -> None:
    calls: list[list[str]] = []
    audit = AuditLog(settings.paths.db_path)
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    _answer(bus, accepted=False)
    _run_turn(Assistant(settings, bus, registry=Registry([_power(calls)]), audit=audit), "shutdown")
    assert calls == []
    assert replies == ["Cancelled. Nothing was done."]
    row = audit.recent(1)[0]
    assert (row["tool"], row["status"], row["message"]) == (
        "power_action",
        "skipped",
        "not confirmed",
    )


def test_accept_runs_the_delayed_shutdown(settings: Settings, bus: EventBus) -> None:
    calls: list[list[str]] = []
    _answer(bus, accepted=True)
    _run_turn(Assistant(settings, bus, registry=Registry([_power(calls)])), "computer band karo")
    assert calls == [["shutdown", "/s", "/t", "30"]]


def test_wrong_request_id_is_ignored_and_timeout_means_no(
    settings: Settings, bus: EventBus
) -> None:
    settings.tools.confirm_timeout_s = 0.3
    calls: list[list[str]] = []
    bus.subscribe(
        ConfirmationRequested,
        lambda e: bus.publish(ConfirmationAnswer(request_id="someone-else", accepted=True)),
    )
    began = time.perf_counter()
    _run_turn(Assistant(settings, bus, registry=Registry([_power(calls)])), "restart")
    assert calls == []
    assert time.perf_counter() - began < 2


def test_stop_interrupts_a_pending_confirmation(settings: Settings, bus: EventBus) -> None:
    calls: list[list[str]] = []
    assistant = Assistant(settings, bus, registry=Registry([_power(calls)]))
    asked = threading.Event()
    closed: list[str] = []
    bus.subscribe(ConfirmationRequested, lambda e: asked.set())
    bus.subscribe(ConfirmationClosed, lambda e: closed.append(e.request_id))
    assistant.start()
    bus.publish(TextInput(text="shutdown"))
    assert asked.wait(2)
    began = time.perf_counter()
    assistant.stop(timeout=3)
    assert time.perf_counter() - began < 1.5
    assert calls == [] and len(closed) == 1


def test_unknown_app_gets_a_spoken_refusal(settings: Settings, bus: EventBus) -> None:
    launched: list[str] = []
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    registry = Registry([OpenApplication({"notepad": "notepad"}, launcher=launched.append)])
    _run_turn(Assistant(settings, bus, registry=registry), "open folder")
    assert launched == []
    assert replies == ["folder is not on my app list, so I won't open it."]


def test_unmatched_text_is_answered_honestly(settings: Settings, bus: EventBus) -> None:
    replies: list[str] = []
    activity: list[Activity] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    bus.subscribe(Activity, activity.append)
    _run_turn(Assistant(settings, bus), "what is the capital of France")
    assert len(replies) == 1 and "don't have a command" in replies[0]
    assert "capital of France" in replies[0]
    assert activity[0].kind == "router" and activity[0].status == "skipped"


def test_tool_result_reaches_reply_activity_and_audit(settings: Settings, bus: EventBus) -> None:
    audit = AuditLog(settings.paths.db_path)
    replies: list[str] = []
    activity: list[Activity] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    bus.subscribe(Activity, activity.append)
    snap = SystemSnapshot(cpu_percent=3, memory_percent=4, battery_percent=None, plugged_in=None)
    registry = Registry([SystemStatus(reader=lambda: snap)])
    _run_turn(Assistant(settings, bus, registry=registry, audit=audit), "system status")
    assert replies == ["CPU 3 percent, memory 4 percent."]
    assert (activity[-1].kind, activity[-1].status) == ("system_status", "ok")
    row = audit.recent(1)[0]
    assert row["tool"] == "system_status" and row["status"] == "ok" and row["duration_ms"] >= 0


def test_audit_redacts_secret_shaped_values(tmp_path: Path) -> None:
    cleaned = redact({"query": "cats", "api_key": "sk-live-123", "note": "Bearer abcdef"})
    assert cleaned == {"query": "cats", "api_key": "***", "note": "***"}
    log = AuditLog(tmp_path / "ultron.db")
    log.record(tool="t", args={"token": "x"}, status="ok", duration_ms=1, message="m")
    assert log.recent()[0]["args"] == {"token": "***"}


def test_battery_alerts_once_per_discharge(bus: EventBus) -> None:
    level = {"percent": 15}
    notes: list[str] = []
    spoken: list[str] = []
    bus.subscribe(SpeakRequest, lambda e: spoken.append(e.text))
    watch = BatteryWatch(
        bus,
        threshold=20,
        reader=lambda: level["percent"],
        notifier=lambda t, m: notes.append(m) or True,
    )
    watch.check_once()
    watch.check_once()
    assert len(notes) == 1 and len(spoken) == 1 and "15 percent" in spoken[0]
    level["percent"] = 23  # above threshold but inside the margin: still armed off
    watch.check_once()
    level["percent"] = 18
    watch.check_once()
    assert len(notes) == 1
    level["percent"] = 60
    watch.check_once()
    level["percent"] = 10
    watch.check_once()
    assert len(notes) == 2


def test_battery_without_a_battery_is_quiet_and_stops_fast(bus: EventBus) -> None:
    notes: list[str] = []
    watch = BatteryWatch(bus, reader=lambda: None, notifier=lambda t, m: notes.append(m) or True)
    watch.start()
    began = time.perf_counter()
    watch.stop(timeout=1)
    assert time.perf_counter() - began < 1 and notes == []


def test_panel_queues_the_dialog_and_tracks_pending(settings: Settings, bus: EventBus) -> None:
    server = UIServer(settings, bus)
    server.start()
    try:
        bus.publish(
            ConfirmationRequested(request_id="r1", tool="power_action", summary="Shut down?")
        )
        assert server.snapshot()["pending_confirmation"]["summary"] == "Shut down?"
        bus.publish(ConfirmationClosed(request_id="r1"))
        assert server.snapshot()["pending_confirmation"] is None
    finally:
        server.stop(timeout=1)
    names = []
    while not server._outbox.empty():
        names.append(server._outbox.get_nowait()[0])
    assert names == ["ask_confirmation", "close_confirmation"]
