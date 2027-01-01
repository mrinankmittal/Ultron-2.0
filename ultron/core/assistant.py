"""The assistant turn loop.

Text arrives as `TextInput` (typed, or a final voice transcript) and is handled on a
worker thread so the UI never blocks. The phrase router picks a tool first; unmatched
text goes to the language model. Tool arguments are validated; consequential tools wait
for the panel to confirm; every attempt is audited and shown in the activity feed; the
reply is spoken.

The model may propose a registered tool. That proposal uses the same validation,
confirmation and audit path as a spoken command. With no orchestrator, unmatched text
gets an honest reply and runs nothing.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from ultron.config import Settings
from ultron.core.confirm import ConfirmationGate
from ultron.core.startup import pick_greeting
from ultron.core.state import AssistantState, StateMachine
from ultron.errors import InvalidTransition, ServiceError
from ultron.events import Activity, EventBus, ListeningChanged, Reply, SpeakRequest, TextInput
from ultron.integrations.network import is_online
from ultron.llm.orchestrator import Orchestrator, ProposedTool, Unavailable
from ultron.rag.explain import (
    answer_from_documents,
    is_follow_up,
    refers_to_document,
    wants_explanation,
)
from ultron.router import Intent, route
from ultron.router.workflows import match_workflow
from ultron.tools.base import Risk, Tool, ToolResult
from ultron.tools.registry import Registry
from ultron.tools.runner import ToolRunner
from ultron.voice.wake import WakeGate

if TYPE_CHECKING:
    from ultron.memory.audit import AuditLog
    from ultron.memory.store import Store
    from ultron.rag.index import DocumentIndex
    from ultron.voice.tts import Speaker

log = logging.getLogger(__name__)

_STOP = object()

NO_COMMAND_REPLY = (
    'I don\'t have a command for "{text}". I can open apps and sites from my list, '
    "search, check the weather or temperature anywhere, read the latest India and "
    "world news, research a topic, control media, volume and brightness, "
    "or read the system status."
)
_AGENT_MAX_STEPS = 3


class Assistant:
    name = "assistant"

    def __init__(
        self,
        settings: Settings,
        bus: EventBus,
        *,
        speaker: Speaker | None = None,
        registry: Registry | None = None,
        audit: AuditLog | None = None,
        orchestrator: Orchestrator | None = None,
        store: Store | None = None,
        documents: DocumentIndex | None = None,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._speaker = speaker
        self._registry = registry if registry is not None else Registry()
        self._audit = audit
        self._orchestrator = orchestrator
        self._store = store
        self._documents = documents
        self.state = StateMachine(bus)
        self._inbox: queue.Queue[TextInput | SpeakRequest | object] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._unsubscribes: list[Callable[[], None]] = []
        self._listening = False
        self._stopping = threading.Event()
        self._runner = ToolRunner()
        self._confirm = ConfirmationGate(bus, settings.tools.confirm_timeout_s, self._stopping)
        self._wake = WakeGate(
            enabled=settings.voice.wake_word,
            name=settings.assistant.name,
            hold_s=settings.voice.wake_hold_s,
        )

    # ----- Service -------------------------------------------------------------------

    def start(self) -> None:
        self._stopping.clear()
        self._runner.start()
        self._unsubscribes = [
            self._bus.subscribe(TextInput, self._inbox.put),
            self._bus.subscribe(SpeakRequest, self._inbox.put),
            self._bus.subscribe(ListeningChanged, self._on_listening),
        ]
        self._thread = threading.Thread(target=self._run, name="assistant", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        self._stopping.set()
        for unsubscribe in self._unsubscribes:
            unsubscribe()
        self._unsubscribes.clear()
        if self._speaker is not None:
            self._speaker.cancel()
        self._inbox.put(_STOP)
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise ServiceError("assistant worker did not stop in time")
            self._thread = None
        self._runner.stop(timeout)
        if self.state.can(AssistantState.STOPPING):
            self.state.transition(AssistantState.STOPPING)

    # ----- Worker --------------------------------------------------------------------

    def _run(self) -> None:
        while True:
            item = self._inbox.get()
            if item is _STOP:
                return
            if isinstance(item, SpeakRequest):
                self.say(item.text)
            else:
                assert isinstance(item, TextInput)
                self.handle(item)

    def handle(self, event: TextInput) -> None:
        """One turn. Runs on the worker thread (tests call it directly after start())."""
        text = event.text.strip()
        if not text:
            return
        if event.source == "voice":
            verdict = self._wake.consider(text)
            if not verdict.heard:
                self._activity("wake", "Waiting for my name.", "skipped")
                return
            text = verdict.text
            if verdict.ack_only:
                try:
                    self.state.recover()
                    self.state.transition(AssistantState.THINKING, text or event.text)
                    self._deliver(pick_greeting(self._settings, is_online(timeout=1.0)))
                except Exception as exc:  # noqa: BLE001
                    log.exception("wake ack failed")
                    self.state.fail(str(exc))
                return
        try:
            self.state.recover()
            self.state.transition(AssistantState.THINKING, text)
            reply = self._turn(text)
            if self._stopping.is_set():
                return
            self._persist(text, reply)
            self._deliver(reply)
        except Exception as exc:  # noqa: BLE001 - surface it, never die silently
            log.exception("turn failed for %r", text)
            self.state.fail(str(exc))

    def say(self, text: str) -> None:
        """Speak something unprompted (greeting, battery alert)."""
        text = text.strip()
        if not text or self._stopping.is_set():
            return
        try:
            self.state.recover()
            if self.state.state in (AssistantState.IDLE, AssistantState.LISTENING):
                self.state.transition(AssistantState.THINKING, text)
            self._deliver(text)
        except Exception as exc:  # noqa: BLE001
            log.exception("say failed for %r", text)
            self.state.fail(str(exc))

    # ----- Turn ----------------------------------------------------------------------

    def _turn(self, text: str) -> str:
        flow = match_workflow(text, assistant_name=self._settings.assistant.name)
        if flow:
            return self._run_flow(flow)
        intent = route(
            text,
            apps=self._settings.app_allowlist,
            sites=self._settings.site_catalogue,
            assistant_name=self._settings.assistant.name,
        )
        if intent is None:
            grounded = self._from_documents(text)
            if grounded is not None:
                return grounded
            if self._orchestrator is None:
                self._activity("router", f"No command matched: {text}", "skipped")
                return NO_COMMAND_REPLY.format(text=text)
            return self._ask_model(text)
        log.info("command %r -> %s %s", text, intent.tool, intent.args)
        return self._dispatch(intent)

    def _from_documents(self, text: str) -> str | None:
        if self._documents is None or not self._documents.has_chunks():
            return None
        if is_follow_up(text):
            return None
        hits = self._documents.search(text)
        if not hits:
            for name in self._documents.names_matching(text):
                hits = self._documents.passages_for(name)
                if hits:
                    break
        if not hits and refers_to_document(text):
            hits = self._documents.latest_passages()
        if not hits:
            return None
        ordered = None
        if refers_to_document(text):
            ordered = self._documents.passages_for(hits[0].name, limit=8) or hits
        spoken = answer_from_documents(text, hits, ordered)
        if not spoken:
            return None
        self._activity("rag", f"{hits[0].name}, page {hits[0].page}", "ok")
        return spoken

    def _ask_model(self, text: str) -> str:
        assert self._orchestrator is not None
        self._activity("llm", f"Asking {self._orchestrator.describe}", "running")
        prompt = text
        seen: set[tuple[str, str]] = set()
        last = ""
        allow_tools = not (wants_explanation(text) or is_follow_up(text))
        for step in range(_AGENT_MAX_STEPS):
            outcome = self._orchestrator.ask(
                prompt,
                cancel=self._stopping,
                allow_tools=allow_tools,
            )
            if self._stopping.is_set():
                return ""
            if isinstance(outcome, Unavailable):
                self._activity("llm", outcome.text, "failed")
                return outcome.text
            if not isinstance(outcome, ProposedTool):
                if outcome.text == "(no scripted response)" and last:
                    self._activity("llm", last, "ok")
                    return last
                self._activity("llm", outcome.text, "ok")
                return outcome.text

            signature = (outcome.name, repr(sorted(outcome.args.items())))
            if signature in seen:
                self._activity("llm", "Stopped a repeated tool proposal", "failed")
                return last or outcome.text or "I stopped because the requested action repeated."
            seen.add(signature)
            self._activity("llm", f"Proposed {outcome.name}", "ok")
            last = self._dispatch(Intent(tool=outcome.name, args=outcome.args, phrase="llm"))
            if not last or step == _AGENT_MAX_STEPS - 1:
                return last
            prompt = (
                f"Original request: {text}\n"
                f"Tool {outcome.name} returned: {last}\n"
                "Continue only if needed, or answer the user concisely."
            )
        return last

    def _run_flow(self, steps: list[Intent]) -> str:
        last = ""
        parts: list[str] = []
        for step in steps:
            args = {key: (last if value == "{last}" else value) for key, value in step.args.items()}
            reply = self._dispatch(Intent(tool=step.tool, args=args, phrase=step.phrase))
            last = reply
            if reply:
                parts.append(reply)
        return " ".join(parts)

    def _dispatch(self, intent: Intent) -> str:
        tool = self._registry.get(intent.tool)
        if tool is None:
            self._activity("router", f"{intent.tool} is not loaded", "failed")
            return f"I understood {intent.tool.replace('_', ' ')}, but that tool is not loaded."
        try:
            args = tool.parse(intent.args)
        except ValidationError as exc:
            log.warning("bad arguments for %s: %s", tool.name, exc)
            self._record(intent, "failed", 0, "invalid arguments")
            return f"I couldn't work out the details for {tool.name.replace('_', ' ')}."
        if tool.risk_for(args) is Risk.CONSEQUENTIAL:
            question = tool.summary(args)
            self._activity(tool.name, f"Waiting for confirmation: {question}", "running")
            if not self._confirm.ask(tool.name, question):
                self._record(intent, "skipped", 0, "not confirmed")
                self._activity(tool.name, "Cancelled", "skipped")
                return "Cancelled. Nothing was done."
            if self._stopping.is_set():
                return ""
        began = time.perf_counter()
        result = self._execute(tool, args)
        elapsed_ms = round((time.perf_counter() - began) * 1000)
        self._record(intent, result.status, elapsed_ms, result.message)
        self._activity(tool.name, result.message, result.status)
        return result.message

    def _execute(self, tool: Tool[Any], args: Any) -> ToolResult:
        timeout = min(tool.timeout_s, self._settings.tools.tool_timeout_s)
        return self._runner.call(lambda: tool.run(args), timeout)

    def _persist(self, user: str, reply: str) -> None:
        if self._store is None or not reply:
            return
        try:
            self._store.add_turn(user, reply)
        except Exception:  # noqa: BLE001 - a store failure must not block the reply
            log.exception("could not persist turn")

    def _record(self, intent: Intent, status: str, duration_ms: int, message: str) -> None:
        if self._audit is None:
            return
        try:
            self._audit.record(
                tool=intent.tool,
                args=intent.args,
                status=status,
                duration_ms=duration_ms,
                message=message,
            )
        except Exception:  # noqa: BLE001 - an audit failure must not block the reply
            log.exception("audit write failed for %s", intent.tool)

    def _activity(self, kind: str, message: str, status: str) -> None:
        self._bus.publish(Activity(kind=kind, message=message[:240], status=status))

    # ----- Output --------------------------------------------------------------------

    def _deliver(self, text: str) -> None:
        if text:
            self._bus.publish(Reply(text=text))
            if self._speaker is not None and self._speaker.enabled:
                self.state.transition(AssistantState.SPEAKING, text)
                self._speaker.speak(text)
        self._rest()

    def _rest(self) -> None:
        target = AssistantState.LISTENING if self._listening else AssistantState.IDLE
        try:
            self.state.transition(target)
        except InvalidTransition:
            pass  # the supervisor moved us to STOPPING while we were busy

    # ----- Bus handlers --------------------------------------------------------------

    def _on_listening(self, event: ListeningChanged) -> None:
        self._listening = event.on
        if self.state.state in (AssistantState.IDLE, AssistantState.LISTENING):
            try:
                self.state.transition(
                    AssistantState.LISTENING if event.on else AssistantState.IDLE, event.reason
                )
            except InvalidTransition:
                pass
