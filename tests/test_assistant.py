import threading

from tests.conftest import Recorder
from ultron.config import Settings
from ultron.core.assistant import Assistant
from ultron.core.state import AssistantState
from ultron.events import Activity, EventBus, Reply, StateChanged, TextInput


def test_text_input_runs_a_turn_off_the_caller_thread(
    settings: Settings, bus: EventBus, recorder: Recorder
) -> None:
    assistant = Assistant(settings, bus)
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
    assert "open chrome" in replies[0].text  # type: ignore[attr-defined]
    assert "Phase 3" in replies[0].text  # type: ignore[attr-defined]
    activity = recorder.of(Activity)
    assert activity and activity[0].status == "skipped"  # type: ignore[attr-defined]


def test_blank_input_is_ignored(settings: Settings, bus: EventBus, recorder: Recorder) -> None:
    assistant = Assistant(settings, bus)
    assistant.handle(TextInput(text="   "))
    assert recorder.of(Reply) == []
    assert assistant.state.state is AssistantState.IDLE


def test_stop_is_idempotent_and_fast(settings: Settings, bus: EventBus) -> None:
    assistant = Assistant(settings, bus)
    assistant.start()
    assistant.stop(timeout=1.0)
    assistant.stop(timeout=1.0)
    assert assistant.state.state is AssistantState.STOPPING
