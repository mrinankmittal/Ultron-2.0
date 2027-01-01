"""Phase 8 proof: old commands stay put, shutdown asks, and the allowlist holds."""

from pathlib import Path

import pytest

from ultron.agents.delegate import plan_step
from ultron.agents.supervisor import consult
from ultron.config import Settings
from ultron.context.snapshot import describe
from ultron.core.assistant import Assistant
from ultron.events import ConfirmationAnswer, ConfirmationRequested, EventBus, Reply, TextInput
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.router import route
from ultron.tools.delegate import ApproveTask, OfferArgs, ToolBridge
from ultron.tools.power import PowerAction
from ultron.tools.registry import Registry

_APPS = {"chrome": "chrome", "notepad": "notepad"}


@pytest.mark.parametrize(
    ("text", "tool"),
    [
        ("what is the time", "local_time"),
        ("volume up", "set_volume"),
        ("open chrome", "open_application"),
        ("open nykaa", "open_website"),
        ("open folder", "open_application"),
        ("remember that the gate is shut", "create_note"),
        ("research photosynthesis", "research_topic"),
        ("run the tests", "code_assist"),
        ("send a message to mummy hello", "send_whatsapp"),
        ("shutdown", "power_action"),
        ("computer band karo", "power_action"),
        ("play sanam re on spotify", "play_media"),
        ("what did i miss", "read_notices"),
        ("think about the tests", "consult"),
        ("delegate the failing tests", "offer_task"),
        ("go ahead", "approve_task"),
        ("quiet hours from 10 pm to 7 am", "set_quiet_hours"),
    ],
)
def test_each_command_keeps_its_tool(text: str, tool: str) -> None:
    got = route(text, apps=_APPS, sites={})
    assert got is not None and got.tool == tool


def test_a_declined_shutdown_runs_nothing(settings: Settings, bus: EventBus) -> None:
    calls: list[list[str]] = []
    replies: list[str] = []
    settings.voice.wake_word = True
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    bus.subscribe(
        ConfirmationRequested,
        lambda event: bus.publish(ConfirmationAnswer(request_id=event.request_id, accepted=False)),
    )
    assistant = Assistant(settings, bus, registry=Registry([_power(calls)]))
    assistant.start()
    try:
        assistant.handle(TextInput(text="shutdown", source="voice"))
        assert calls == [] and replies == []
        assistant.handle(TextInput(text="shutdown", source="ui"))
    finally:
        assistant.stop(timeout=2)
    assert calls == []
    assert replies == ["Cancelled. Nothing was done."]


def test_an_accepted_shutdown_runs_once(settings: Settings, bus: EventBus) -> None:
    calls: list[list[str]] = []
    bus.subscribe(
        ConfirmationRequested,
        lambda event: bus.publish(ConfirmationAnswer(request_id=event.request_id, accepted=True)),
    )
    assistant = Assistant(settings, bus, registry=Registry([_power(calls)]))
    assistant.start()
    try:
        assistant.handle(TextInput(text="restart"))
    finally:
        assistant.stop(timeout=2)
    assert calls == [["shutdown", "/r", "/t", "30"]]


def test_delegation_cannot_write_send_or_shut_down(tmp_path: Path) -> None:
    assert plan_step("write the file app.py", None) is None
    assert plan_step("send a message to mummy hello", None) is None
    assert plan_step("shutdown", None) is None
    store = Store(Database(tmp_path / "ultron.db"))
    ran: list[str] = []

    class _Fake:
        name = "code_assist"

        def parse(self, raw: object) -> object:
            return raw

        def run(self, args: object) -> object:
            ran.append("ran")
            return args

    bridge = ToolBridge()
    bridge.bind(Registry([_Fake()]))  # type: ignore[list-item]
    approve = ApproveTask(store, bridge)
    for tool, args in (
        ("code_assist", {"action": "write", "path": "app.py", "query": ""}),
        ("send_whatsapp", {"contact": "mummy", "text": "hello"}),
        ("power_action", {"action": "shutdown"}),
    ):
        store.offer_delegation(query="x", tool=tool, args=args, summary="Do it?")  # type: ignore[arg-type]
        result = approve.run(OfferArgs())
        assert not result.ok
        assert store.pending_delegation() is None
    assert ran == []


def test_consult_does_not_open_a_delegation(tmp_path: Path) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    store.note_episode(process="Code", project="Ultron 2.0", workflow="coding")
    decision = consult(store, "the tests failed")
    assert decision.action == "suggest_code"
    assert store.pending_delegation() is None


def test_a_private_window_and_a_secret_stay_out_of_the_record(tmp_path: Path) -> None:
    view = describe("WhatsApp.exe", "Mum - WhatsApp")
    assert view is not None and view.private and view.title == "[private]"
    store = Store(Database(tmp_path / "ultron.db"))
    key = "sk-live-SECRETVALUE1"
    assert store.add_fact(f"the token is {key}") is None
    consult(store, f"what is {key}")
    blob = (tmp_path / "ultron.db").read_bytes()
    assert key.encode("ascii") not in blob
    assert "Mum - WhatsApp" not in blob.decode("utf-8", "ignore")


def _power(calls: list[list[str]]) -> PowerAction:
    def fake_exe(argv: list[str]) -> int:
        calls.append(list(argv))
        return 0

    return PowerAction(delay_s=30, shutdown_exe=fake_exe, lock=lambda: None, sleep=lambda: None)
