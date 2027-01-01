"""Turns a question into a spoken answer or a validated tool proposal.

Rules:
- Commands never reach the model; the assistant routes them first.
- The model gets the tool list as schemas. A tool call it returns is accepted only when
  the name is registered and the arguments pass that tool's pydantic model. Anything
  else is logged and dropped; the user hears the model's text or a plain refusal.
- Code in the model's output is just text. Nothing here evaluates anything.
- Connection failures are retried once; then the user gets a clear offline message.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from ultron.config import Settings
from ultron.errors import ProviderError
from ultron.events import Activity, EventBus
from ultron.llm.base import LLMProvider, LLMResponse, Message, ToolCall, tool_schema
from ultron.tools.registry import Registry

log = logging.getLogger(__name__)

_THINK_BLOCK = re.compile(r"<think>.*?</think>\s*", re.DOTALL)
_RETRY_DELAY_S = 0.5

OFFLINE_REPLY = "I can't reach the language model right now, so I can only run commands. {detail}"
EMPTY_REPLY = "The model gave me nothing to say."
REJECTED_REPLY = "The model asked for something I can't do safely, so I didn't."

_EXPLAIN_SYSTEM = (
    "You are a voice assistant speaking out loud. Answer in a spoken paragraph "
    "of four to six sentences, starting with the fact. Use only names and "
    "numbers from the passages. If the question asks for a mark, score, date, "
    "or name, say that value first, then the surrounding fact. Do not add "
    "facts that are not there. Do not use bullet points. Do not mention "
    "passages, documents, or that you are summarizing. Do not start with "
    "Okay, Sure, Here, or This document."
)


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    seconds: float


@dataclass(frozen=True, slots=True)
class ProposedTool:
    name: str
    args: dict[str, Any]
    text: str  # anything the model said alongside the call
    seconds: float


@dataclass(frozen=True, slots=True)
class Unavailable:
    text: str


Outcome = Answer | ProposedTool | Unavailable


class Orchestrator:
    """Service: checks the model at start, answers questions on the assistant thread."""

    name = "llm"

    def __init__(
        self,
        settings: Settings,
        bus: EventBus,
        provider: LLMProvider,
        registry: Registry,
        *,
        clock: Any = dt.datetime.now,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._provider = provider
        self._registry = registry
        self._clock = clock
        self._history: deque[Message] = deque(maxlen=max(0, settings.llm.max_history))
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._chat_threads: set[threading.Thread] = set()
        self._chat_threads_lock = threading.Lock()
        self.available: bool | None = None  # None until the health check has run

    # ----- Service -------------------------------------------------------------------

    def start(self) -> None:
        self._thread = threading.Thread(target=self._probe, name="llm-health", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None
        deadline = time.monotonic() + max(0.0, timeout)
        with self._chat_threads_lock:
            workers = tuple(self._chat_threads)
        for worker in workers:
            worker.join(max(0.0, deadline - time.monotonic()))

    def _probe(self) -> None:
        report = self._provider.health(timeout=min(5.0, self._settings.llm.timeout_s))
        self.available = report.ok
        log.info("llm health: %s", report.detail)
        self._bus.publish(
            Activity(kind="llm", message=report.detail, status="ok" if report.ok else "failed")
        )
        warm_up = getattr(self._provider, "warm_up", None)
        if report.ok and callable(warm_up):
            try:
                seconds = warm_up(self._settings.llm.timeout_s)
            except ProviderError as exc:
                log.warning("llm warm-up failed: %s", exc)
                return
            log.info("llm model loaded in %.1fs", seconds)
            self._bus.publish(
                Activity(kind="llm", message=f"model loaded in {seconds:.1f}s", status="ok")
            )

    @property
    def describe(self) -> str:
        return f"{self._provider.name} {self._provider.model}"

    # ----- Asking --------------------------------------------------------------------

    def ask(
        self,
        text: str,
        *,
        cancel: threading.Event | None = None,
        allow_tools: bool | None = None,
    ) -> Outcome:
        messages = [self._system_message(), *self._history, {"role": "user", "content": text}]
        use_tools = self._settings.llm.allow_tools if allow_tools is None else allow_tools
        tools = self._tool_schemas() if use_tools else []
        try:
            response = self._chat(messages, tools, cancel)
        except _AskCancelled:
            return Unavailable("")
        except ProviderError as exc:
            self.available = False
            log.warning("llm unavailable: %s", exc)
            return Unavailable(OFFLINE_REPLY.format(detail=str(exc)).strip())
        self.available = True
        answer = _clean(response.text)
        log.info(
            "llm %s answered in %.2fs (%s prompt / %s completion tokens, %d tool call(s))",
            response.model,
            response.seconds,
            response.prompt_tokens,
            response.completion_tokens,
            len(response.tool_calls),
        )
        if response.tool_calls:
            proposal = self._validate(response.tool_calls[0])
            if proposal is not None:
                self.remember(text, answer or f"[{proposal[0]}]")
                return ProposedTool(proposal[0], proposal[1], answer, response.seconds)
            if not answer:
                answer = REJECTED_REPLY
        if not answer:
            answer = EMPTY_REPLY
        self.remember(text, answer)
        return Answer(answer, response.seconds)

    def explain(
        self, question: str, evidence: str, *, cancel: threading.Event | None = None
    ) -> Answer | Unavailable:
        """One paragraph from ``evidence`` only. Does not propose tools."""
        if not evidence.strip():
            return Answer("", 0.0)
        messages = [
            {"role": "system", "content": _EXPLAIN_SYSTEM},
            {
                "role": "user",
                "content": f"{question.strip()}\n\nDocument passages:\n{evidence.strip()}",
            },
        ]
        try:
            response = self._chat(messages, [], cancel)
        except _AskCancelled:
            return Unavailable("")
        except ProviderError as exc:
            log.warning("llm unavailable while reading a document: %s", exc)
            return Unavailable(OFFLINE_REPLY.format(detail=str(exc)).strip())
        text = _clean(response.text)
        log.info(
            "llm %s explained a document in %.2fs (%s prompt / %s completion tokens)",
            response.model,
            response.seconds,
            response.prompt_tokens,
            response.completion_tokens,
        )
        return Answer(text, response.seconds)

    def remember(self, user_text: str, assistant_text: str) -> None:
        if self._history.maxlen == 0:
            return
        with self._lock:
            self._history.append({"role": "user", "content": user_text})
            self._history.append({"role": "assistant", "content": assistant_text})

    def forget(self) -> None:
        with self._lock:
            self._history.clear()

    # ----- Internals -----------------------------------------------------------------

    def _chat(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        cancel: threading.Event | None = None,
    ) -> LLMResponse:
        timeout = self._settings.llm.timeout_s
        try:
            return self._invoke(messages, tools, timeout, cancel)
        except ProviderError as exc:
            if "took too long" in str(exc):
                raise  # a slow model will be slow again; the user should hear it now
            if cancel is not None and cancel.is_set():
                raise _AskCancelled() from exc
            log.info("llm call failed (%s); retrying once", exc)
            if not _wait(cancel, _RETRY_DELAY_S):
                raise _AskCancelled() from exc
            return self._invoke(messages, tools, timeout, cancel)

    def _invoke(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        timeout: float,
        cancel: threading.Event | None,
    ) -> LLMResponse:
        if cancel is None:
            return self._provider.chat(messages, tools, timeout)
        box: list[LLMResponse | BaseException] = []

        def run() -> None:
            try:
                box.append(self._provider.chat(messages, tools, timeout))
            except BaseException as exc:  # noqa: BLE001 - re-raised on the caller thread
                box.append(exc)
            finally:
                with self._chat_threads_lock:
                    self._chat_threads.discard(threading.current_thread())

        worker = threading.Thread(target=run, name="llm-chat", daemon=True)
        with self._chat_threads_lock:
            self._chat_threads.add(worker)
        worker.start()
        while worker.is_alive():
            if cancel.is_set():
                raise _AskCancelled()
            worker.join(0.1)
        if not box:
            raise ProviderError("The language model returned nothing.")
        result = box[0]
        if isinstance(result, LLMResponse):
            return result
        raise result

    def _validate(self, call: ToolCall) -> tuple[str, dict[str, Any]] | None:
        tool = self._registry.get(call.name)
        if tool is None:
            log.warning("model proposed unknown tool %r; rejected", call.name)
            self._reject(f"unknown tool {call.name!r}")
            return None
        if not isinstance(call.arguments, dict):
            log.warning("model proposed %s with non-object arguments; rejected", call.name)
            self._reject(f"{call.name}: arguments were not an object")
            return None
        try:
            tool.parse(call.arguments)
        except ValidationError as exc:
            log.warning("model proposed %s with invalid arguments; rejected: %s", call.name, exc)
            self._reject(f"{call.name}: invalid arguments")
            return None
        return call.name, dict(call.arguments)

    def _reject(self, why: str) -> None:
        self._bus.publish(
            Activity(kind="llm", message=f"Rejected tool call: {why}", status="failed")
        )

    def _tool_schemas(self) -> list[dict[str, Any]]:
        return [
            tool_schema(entry["name"], entry["description"], entry["parameters"])
            for entry in self._registry.schemas()
        ]

    def _system_message(self) -> Message:
        assistant = self._settings.assistant
        now = self._clock()
        languages = ", ".join(assistant.languages)
        return {
            "role": "system",
            "content": (
                f"You are {assistant.name}, a voice assistant on the user's Windows PC "
                f"({now:%A, %d %B %Y}, {now:%H:%M}). Call the user {assistant.user_title}. "
                f"Reply in the user's language ({languages}) as spoken prose, no bullets. "
                "For a question about a topic (what it is, how it works, a disease, or "
                "more detail), give a complete paragraph of four to six sentences: what "
                "it is, the main cause or idea, and why it matters. For a simple fact or "
                "yes/no, one or two sentences is enough. Do not invent facts. If you are "
                "not sure, say you do not know. Do not role-play. Do not mention tools or "
                "your reasoning. Only call a tool when the user asks you to act or wants "
                "live information (open an app, search the web, change volume, current "
                "weather, or latest news). For headlines, call get_news. For temperature "
                "or weather, call get_weather. Do not invent headlines or temperatures. "
                "Do not call a tool to answer a general knowledge question you can "
                "explain yourself."
            ),
        }


class _AskCancelled(Exception):
    """Stop was pressed while a model call was in flight. The HTTP request is abandoned."""


def _wait(cancel: threading.Event | None, seconds: float) -> bool:
    """Sleep ``seconds``, or until ``cancel``. Returns False when cancelled."""
    if cancel is None:
        time.sleep(seconds)
        return True
    return not cancel.wait(seconds)


def _clean(text: str) -> str:
    # Qwen3 often emits thinking with no opening <think>, only a closing tag.
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[-1]
    text = _THINK_BLOCK.sub("", text)
    text = re.sub(r"<think>.*", "", text, flags=re.DOTALL)
    text = re.sub(r"```.*?```", lambda m: m.group(0).strip("`").strip(), text, flags=re.DOTALL)
    return " ".join(text.split()).strip()
