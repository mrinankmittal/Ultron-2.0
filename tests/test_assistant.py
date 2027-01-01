import threading

from tests.conftest import Recorder
from ultron.config import Settings
from ultron.core.assistant import Assistant
from ultron.core.state import AssistantState
from ultron.events import (
    Activity,
    EventBus,
    ListeningChanged,
    Reply,
    SpeakRequest,
    StateChanged,
    TextInput,
)
from ultron.llm.orchestrator import Answer, ProposedTool
from ultron.tools.apps import OpenApplication
from ultron.tools.registry import Registry


class FakeSpeaker:
    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.spoken: list[str] = []
        self.cancelled = False

    def speak(self, text: str, on_level=None) -> bool:
        self.spoken.append(text)
        return True

    def cancel(self) -> None:
        self.cancelled = True


class FakeAgent:
    describe = "fake agent"

    def __init__(self) -> None:
        self.calls: list[str] = []
        self._outcomes = [
            ProposedTool("open_application", {"name": "chrome"}, "", 0.0),
            Answer("Chrome is open.", 0.0),
        ]

    def ask(self, text, **_kwargs):
        self.calls.append(text)
        return self._outcomes.pop(0)


def wait_for(bus: EventBus, event_type, timeout: float = 2.0) -> bool:
    done = threading.Event()
    bus.subscribe(event_type, lambda e: done.set())
    return done.wait(timeout)


def test_text_input_runs_a_turn_off_the_caller_thread(
    settings: Settings, bus: EventBus, recorder: Recorder
) -> None:
    launched: list[str] = []
    registry = Registry([OpenApplication({"chrome": "chrome"}, launcher=launched.append)])
    assistant = Assistant(settings, bus, registry=registry)
    done = threading.Event()
    worker_threads: list[str] = []

    def on_reply(event):  # type: ignore[no-untyped-def]
        worker_threads.append(threading.current_thread().name)
        done.set()

    bus.subscribe(Reply, on_reply)
    assistant.start()
    try:
        bus.publish(TextInput(text="open chrome", source="ui"))
        assert done.wait(2.0), "no reply within 2s"
    finally:
        assistant.stop(timeout=2.0)

    assert worker_threads == ["assistant"]
    states = [event.state for event in recorder.of(StateChanged)]  # type: ignore[attr-defined]
    assert states[:2] == ["thinking", "idle"]
    assert states[-1] == "stopping"
    replies = recorder.of(Reply)
    assert len(replies) == 1
    assert replies[0].text == "Opening chrome."  # type: ignore[attr-defined]
    assert launched == ["chrome"]
    activity = recorder.of(Activity)
    assert activity and activity[-1].kind == "open_application"  # type: ignore[attr-defined]
    assert activity[-1].status == "ok"  # type: ignore[attr-defined]


def test_reply_is_spoken_with_speaking_state(
    settings: Settings, bus: EventBus, recorder: Recorder
) -> None:
    speaker = FakeSpeaker()
    assistant = Assistant(settings, bus, speaker=speaker)  # type: ignore[arg-type]
    rested = threading.Event()
    bus.subscribe(StateChanged, lambda e: rested.set() if e.state == "idle" else None)
    assistant.start()
    try:
        bus.publish(TextInput(text="hello"))
        assert wait_for(bus, Reply)
        assert rested.wait(2.0)
    finally:
        assistant.stop(timeout=2.0)
    assert speaker.spoken and "hello" in speaker.spoken[0]
    states = [e.state for e in recorder.of(StateChanged)]  # type: ignore[attr-defined]
    assert states[:3] == ["thinking", "speaking", "idle"]
    assert speaker.cancelled  # stop() cancels any speech in progress


def test_listening_changes_the_resting_state(
    settings: Settings, bus: EventBus, recorder: Recorder
) -> None:
    assistant = Assistant(settings, bus, speaker=FakeSpeaker())  # type: ignore[arg-type]
    back_to_listening = threading.Event()
    seen = {"count": 0}

    def on_state(event: StateChanged) -> None:
        if event.state == "listening":
            seen["count"] += 1
            if seen["count"] == 2:
                back_to_listening.set()

    bus.subscribe(StateChanged, on_state)
    assistant.start()
    try:
        bus.publish(ListeningChanged(on=True, reason="test"))
        assert assistant.state.state is AssistantState.LISTENING
        bus.publish(TextInput(text="hi", source="voice"))
        assert wait_for(bus, Reply)
        assert back_to_listening.wait(2.0)
        bus.publish(ListeningChanged(on=False))
        assert assistant.state.state is AssistantState.IDLE
    finally:
        assistant.stop(timeout=2.0)
    states = [e.state for e in recorder.of(StateChanged)]  # type: ignore[attr-defined]
    assert states[:4] == ["listening", "thinking", "speaking", "listening"]


def test_speak_request_is_shown_and_spoken(
    settings: Settings, bus: EventBus, recorder: Recorder
) -> None:
    speaker = FakeSpeaker()
    assistant = Assistant(settings, bus, speaker=speaker)  # type: ignore[arg-type]
    assistant.start()
    try:
        bus.publish(SpeakRequest(text="Systems online."))
        assert wait_for(bus, Reply)
    finally:
        assistant.stop(timeout=2.0)
    assert recorder.of(Reply)[0].text == "Systems online."  # type: ignore[attr-defined]
    assert speaker.spoken == ["Systems online."]


def test_blank_input_is_ignored(settings: Settings, bus: EventBus, recorder: Recorder) -> None:
    assistant = Assistant(settings, bus)
    assistant.handle(TextInput(text="   "))
    assert recorder.of(Reply) == []
    assert assistant.state.state is AssistantState.IDLE


def test_agentic_tool_loop_runs_a_bounded_follow_up(settings: Settings, bus: EventBus) -> None:
    launched: list[str] = []
    registry = Registry([OpenApplication({"chrome": "chrome"}, launcher=launched.append)])
    agent = FakeAgent()
    assistant = Assistant(settings, bus, registry=registry, orchestrator=agent)  # type: ignore[arg-type]
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))

    assistant.start()
    try:
        assistant.handle(TextInput(text="please perform a custom browser action"))
    finally:
        assistant.stop(timeout=2)

    assert launched == ["chrome"]
    assert replies == ["Chrome is open."]
    assert len(agent.calls) == 2
    assert "Tool open_application returned: Opening chrome." in agent.calls[1]


def test_stop_is_idempotent_and_fast(settings: Settings, bus: EventBus) -> None:
    assistant = Assistant(settings, bus)
    assistant.start()
    assistant.stop(timeout=1.0)
    assistant.stop(timeout=1.0)
    assert assistant.state.state is AssistantState.STOPPING
