"""Ask the panel before a consequential tool runs. Silence means no."""

from __future__ import annotations

import logging
import threading
import uuid

from ultron.events import (
    ConfirmationAnswer,
    ConfirmationClosed,
    ConfirmationRequested,
    EventBus,
)

log = logging.getLogger(__name__)


class ConfirmationGate:
    def __init__(self, bus: EventBus, timeout_s: float, stopping: threading.Event) -> None:
        self._bus = bus
        self._timeout = timeout_s
        self._stopping = stopping

    def ask(self, tool: str, summary: str) -> bool:
        """Publish the question and block until accepted, declined, timed out, or stopping."""
        request_id = uuid.uuid4().hex[:12]
        answered = threading.Event()
        verdict = {"accepted": False}

        def on_answer(event: ConfirmationAnswer) -> None:
            if event.request_id == request_id:
                verdict["accepted"] = event.accepted
                answered.set()

        unsubscribe = self._bus.subscribe(ConfirmationAnswer, on_answer)
        try:
            self._bus.publish(
                ConfirmationRequested(request_id=request_id, tool=tool, summary=summary)
            )
            waited = 0.0
            while not answered.wait(0.1):
                waited += 0.1
                if self._stopping.is_set():
                    log.info("confirmation %s dropped: stopping", request_id)
                    return False
                if waited >= self._timeout:
                    log.info("confirmation %s timed out after %.0fs", request_id, self._timeout)
                    return False
            log.info(
                "confirmation %s %s", request_id, "accepted" if verdict["accepted"] else "declined"
            )
            return verdict["accepted"]
        finally:
            unsubscribe()
            self._bus.publish(ConfirmationClosed(request_id=request_id))
