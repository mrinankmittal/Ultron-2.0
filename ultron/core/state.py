"""Assistant state machine. The UI shows exactly these states."""

from __future__ import annotations

import logging
import threading
from enum import StrEnum

from ultron.errors import InvalidTransition
from ultron.events import EventBus, StateChanged

log = logging.getLogger(__name__)


class AssistantState(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"
    STOPPING = "stopping"


TRANSITIONS: dict[AssistantState, frozenset[AssistantState]] = {
    AssistantState.IDLE: frozenset(
        {
            AssistantState.LISTENING,
            AssistantState.THINKING,
            AssistantState.ERROR,
            AssistantState.STOPPING,
        }
    ),
    AssistantState.LISTENING: frozenset(
        {
            AssistantState.IDLE,
            AssistantState.THINKING,
            AssistantState.ERROR,
            AssistantState.STOPPING,
        }
    ),
    AssistantState.THINKING: frozenset(
        {
            AssistantState.SPEAKING,
            AssistantState.IDLE,
            AssistantState.ERROR,
            AssistantState.STOPPING,
        }
    ),
    AssistantState.SPEAKING: frozenset(
        {
            AssistantState.IDLE,
            AssistantState.LISTENING,
            AssistantState.ERROR,
            AssistantState.STOPPING,
        }
    ),
    AssistantState.ERROR: frozenset({AssistantState.IDLE, AssistantState.STOPPING}),
    AssistantState.STOPPING: frozenset(),
}


class StateMachine:
    def __init__(self, bus: EventBus, initial: AssistantState = AssistantState.IDLE) -> None:
        self._bus = bus
        self._state = initial
        self._lock = threading.Lock()

    @property
    def state(self) -> AssistantState:
        return self._state

    def can(self, new_state: AssistantState) -> bool:
        return new_state in TRANSITIONS[self._state]

    def transition(self, new_state: AssistantState, detail: str = "") -> None:
        with self._lock:
            if new_state == self._state:
                return
            if not self.can(new_state):
                raise InvalidTransition(f"{self._state.value} -> {new_state.value} is not allowed")
            previous, self._state = self._state, new_state
        log.debug("state %s -> %s %s", previous.value, new_state.value, detail)
        self._bus.publish(StateChanged(state=new_state.value, detail=detail))

    def fail(self, detail: str) -> None:
        """Go to ERROR from any state that allows it; otherwise just log."""
        try:
            self.transition(AssistantState.ERROR, detail)
        except InvalidTransition:
            log.warning("could not enter error state from %s: %s", self._state.value, detail)

    def recover(self) -> None:
        if self._state == AssistantState.ERROR:
            self.transition(AssistantState.IDLE, "recovered")
