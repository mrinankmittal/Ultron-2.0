import pytest

from tests.conftest import Recorder
from ultron.core.state import TRANSITIONS, AssistantState, StateMachine
from ultron.errors import InvalidTransition
from ultron.events import EventBus, StateChanged


def test_happy_path_publishes_each_change(bus: EventBus, recorder: Recorder) -> None:
    machine = StateMachine(bus)
    machine.transition(AssistantState.LISTENING)
    machine.transition(AssistantState.THINKING, "open chrome")
    machine.transition(AssistantState.SPEAKING)
    machine.transition(AssistantState.IDLE)

    states = [event.state for event in recorder.of(StateChanged)]  # type: ignore[attr-defined]
    assert states == ["listening", "thinking", "speaking", "idle"]
    assert recorder.of(StateChanged)[1].detail == "open chrome"  # type: ignore[attr-defined]


def test_illegal_transition_raises_and_keeps_state(bus: EventBus) -> None:
    machine = StateMachine(bus)
    with pytest.raises(InvalidTransition):
        machine.transition(AssistantState.SPEAKING)  # idle -> speaking is not allowed
    assert machine.state is AssistantState.IDLE


def test_same_state_is_a_no_op(bus: EventBus, recorder: Recorder) -> None:
    machine = StateMachine(bus)
    machine.transition(AssistantState.IDLE)
    assert recorder.of(StateChanged) == []


def test_stopping_is_terminal(bus: EventBus) -> None:
    machine = StateMachine(bus)
    machine.transition(AssistantState.STOPPING)
    for state in AssistantState:
        if state is not AssistantState.STOPPING:
            assert not machine.can(state)


def test_fail_and_recover(bus: EventBus) -> None:
    machine = StateMachine(bus)
    machine.transition(AssistantState.THINKING)
    machine.fail("boom")
    assert machine.state is AssistantState.ERROR
    machine.recover()
    assert machine.state is AssistantState.IDLE


def test_every_state_except_stopping_can_stop() -> None:
    for state, allowed in TRANSITIONS.items():
        if state is not AssistantState.STOPPING:
            assert AssistantState.STOPPING in allowed
