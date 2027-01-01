"""The model layer with the model faked: orchestrator rules, both providers' parsing."""

from __future__ import annotations

import datetime as dt
import json
import threading
import time
from collections.abc import Sequence
from typing import Any

import httpx
import pytest

from ultron.config import Settings
from ultron.core.assistant import Assistant
from ultron.errors import ProviderError
from ultron.events import (
    Activity,
    ConfirmationAnswer,
    ConfirmationRequested,
    EventBus,
    Reply,
    TextInput,
)
from ultron.llm.base import HealthReport, LLMResponse, ToolCall
from ultron.llm.cloud_provider import CloudProvider
from ultron.llm.ollama_provider import OllamaProvider
from ultron.llm.orchestrator import (
    EMPTY_REPLY,
    REJECTED_REPLY,
    Answer,
    Orchestrator,
    ProposedTool,
    Unavailable,
)
from ultron.tools.apps import OpenApplication
from ultron.tools.power import PowerAction
from ultron.tools.registry import Registry
from ultron.tools.system import SystemSnapshot, SystemStatus


class FakeProvider:
    name = "fake"
    model = "fake-1"

    def __init__(self, *responses: LLMResponse | Exception, healthy: bool = True) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.healthy = healthy

    def chat(self, messages: Sequence[dict], tools: Sequence[dict], timeout: float) -> LLMResponse:
        self.calls.append({"messages": list(messages), "tools": list(tools), "timeout": timeout})
        if not self._responses:
            return LLMResponse(text="(no scripted response)")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def health(self, timeout: float) -> HealthReport:
        return HealthReport(self.healthy, "fake healthy" if self.healthy else "fake down")


class SlowProvider(FakeProvider):
    def __init__(self) -> None:
        super().__init__()
        self.finished = False

    def chat(self, messages: Sequence[dict], tools: Sequence[dict], timeout: float) -> LLMResponse:
        time.sleep(0.15)
        self.finished = True
        return LLMResponse(text="done")


def _registry(launched: list[str] | None = None) -> Registry:
    snap = SystemSnapshot(cpu_percent=5, memory_percent=6, battery_percent=None, plugged_in=None)
    sink = launched if launched is not None else []
    return Registry(
        [
            OpenApplication({"notepad": "notepad"}, launcher=sink.append),
            SystemStatus(reader=lambda: snap),
            PowerAction(shutdown_exe=lambda argv: 0, lock=lambda: None, sleep=lambda: None),
        ]
    )


def _orchestrator(settings: Settings, bus: EventBus, provider: FakeProvider) -> Orchestrator:
    return Orchestrator(
        settings, bus, provider, _registry(), clock=lambda: dt.datetime(2026, 10, 24, 9, 0)
    )


# ----- orchestrator ---------------------------------------------------------------------


def test_plain_answer_is_cleaned_and_remembered(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(
        LLMResponse(text="<think>hmm</think>  Paris is the capital.\n\n", seconds=0.4)
    )
    orchestrator = _orchestrator(settings, bus, provider)
    outcome = orchestrator.ask("what is the capital of France")
    assert outcome == Answer("Paris is the capital.", 0.4)
    messages = provider.calls[0]["messages"]
    assert messages[0]["role"] == "system"
    assert "Ultron" in messages[0]["content"] and "en, hi" in messages[0]["content"]
    assert "paragraph" in messages[0]["content"]
    assert "24 October 2026" in messages[0]["content"] and "Sir" in messages[0]["content"]
    assert messages[-1] == {"role": "user", "content": "what is the capital of France"}
    assert [m["role"] for m in orchestrator._history] == ["user", "assistant"]
    names = {t["function"]["name"] for t in provider.calls[0]["tools"]}
    assert names == {"open_application", "system_status", "power_action"}


def test_explain_writes_a_paragraph_without_tools(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(
        LLMResponse(text="The manual says the reactor uses distilled water.", seconds=0.2)
    )
    orchestrator = _orchestrator(settings, bus, provider)
    outcome = orchestrator.explain(
        "what is this about",
        "[reactor-manual.pdf, page 2]\nThe reactor coolant is distilled water only.",
    )
    assert outcome == Answer("The manual says the reactor uses distilled water.", 0.2)
    assert provider.calls[0]["tools"] == []
    assert "distilled water" in provider.calls[0]["messages"][-1]["content"]
    assert list(orchestrator._history) == []


def test_unclosed_think_dump_is_stripped(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(
        LLMResponse(text="I should look this up. </think> Paris is the capital.", seconds=0.2)
    )
    assert _orchestrator(settings, bus, provider).ask("capital") == Answer(
        "Paris is the capital.", 0.2
    )


def test_valid_tool_call_becomes_a_proposal(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(
        LLMResponse(text="", tool_calls=(ToolCall("open_application", {"name": "notepad"}),))
    )
    outcome = _orchestrator(settings, bus, provider).ask("I need to jot something down")
    assert isinstance(outcome, ProposedTool)
    assert (outcome.name, outcome.args) == ("open_application", {"name": "notepad"})


@pytest.mark.parametrize(
    ("call", "why"),
    [
        (ToolCall("run_shell", {"cmd": "del *"}), "unknown tool"),
        (ToolCall("open_application", "notepad"), "not an object"),
        (ToolCall("open_application", {"name": ""}), "invalid arguments"),
        (ToolCall("open_application", {"name": "notepad", "shell": True}), "invalid arguments"),
    ],
)
def test_malformed_tool_calls_are_rejected_and_logged(
    settings: Settings, bus: EventBus, caplog: pytest.LogCaptureFixture, call: ToolCall, why: str
) -> None:
    activity: list[Activity] = []
    bus.subscribe(Activity, activity.append)
    provider = FakeProvider(LLMResponse(text="", tool_calls=(call,)))
    with caplog.at_level("WARNING", logger="ultron.llm.orchestrator"):
        outcome = _orchestrator(settings, bus, provider).ask("do the thing")
    assert outcome == Answer(REJECTED_REPLY, 0.0)
    assert any("rejected" in record.message for record in caplog.records)
    assert activity and activity[-1].kind == "llm" and activity[-1].status == "failed"
    assert why in activity[-1].message


def test_model_text_survives_a_rejected_call(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(LLMResponse(text="I'll open it.", tool_calls=(ToolCall("nope", {}),)))
    outcome = _orchestrator(settings, bus, provider).ask("x")
    assert outcome == Answer("I'll open it.", 0.0)


def test_empty_answer_is_said_plainly(settings: Settings, bus: EventBus) -> None:
    outcome = _orchestrator(settings, bus, FakeProvider(LLMResponse(text="   "))).ask("x")
    assert outcome == Answer(EMPTY_REPLY, 0.0)


def test_connection_failure_is_retried_once_then_reported(
    settings: Settings, bus: EventBus
) -> None:
    provider = FakeProvider(
        ProviderError("Ollama is not running at x."), ProviderError("Ollama is not running at x.")
    )
    orchestrator = _orchestrator(settings, bus, provider)
    outcome = orchestrator.ask("hello")
    assert isinstance(outcome, Unavailable)
    assert "can't reach the language model" in outcome.text
    assert "Ollama is not running" in outcome.text
    assert len(provider.calls) == 2
    assert orchestrator.available is False


def test_timeout_is_not_retried(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(ProviderError("Ollama took too long to answer (m)."))
    outcome = _orchestrator(settings, bus, provider).ask("hello")
    assert isinstance(outcome, Unavailable) and len(provider.calls) == 1


def test_history_is_bounded_and_tools_can_be_disabled(settings: Settings, bus: EventBus) -> None:
    settings.llm.max_history = 4
    settings.llm.allow_tools = False
    provider = FakeProvider(*[LLMResponse(text=f"a{i}") for i in range(5)])
    orchestrator = _orchestrator(settings, bus, provider)
    for i in range(5):
        orchestrator.ask(f"q{i}")
    assert len(orchestrator._history) == 4
    assert orchestrator._history[0]["content"] == "q3"
    assert provider.calls[-1]["tools"] == []
    assert len(provider.calls[-1]["messages"]) == 1 + 4 + 1  # system + history + user


def test_health_probe_publishes_activity(settings: Settings, bus: EventBus) -> None:
    seen: list[Activity] = []
    bus.subscribe(Activity, seen.append)
    orchestrator = _orchestrator(settings, bus, FakeProvider(healthy=False))
    orchestrator.start()
    orchestrator.stop(timeout=2)
    assert orchestrator.available is False
    assert (
        seen[-1].kind == "llm" and seen[-1].status == "failed" and "fake down" in seen[-1].message
    )


# ----- through the assistant --------------------------------------------------------------


def _run(assistant: Assistant, text: str) -> None:
    assistant.start()
    try:
        assistant.handle(TextInput(text=text))
    finally:
        assistant.stop(timeout=2)


def test_commands_never_reach_the_model(settings: Settings, bus: EventBus) -> None:
    launched: list[str] = []
    provider = FakeProvider(LLMResponse(text="should not be used"))
    registry = _registry(launched)
    assistant = Assistant(
        settings,
        bus,
        registry=registry,
        orchestrator=Orchestrator(settings, bus, provider, registry),
    )
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    _run(assistant, "open notepad")
    assert launched == ["notepad"]
    assert replies == ["Opening notepad."]
    assert provider.calls == []


def test_question_is_answered_by_the_model(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(LLMResponse(text="Paris.", seconds=0.3))
    registry = _registry()
    assistant = Assistant(
        settings,
        bus,
        registry=registry,
        orchestrator=Orchestrator(settings, bus, provider, registry),
    )
    replies: list[str] = []
    activity: list[Activity] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    bus.subscribe(Activity, activity.append)
    _run(assistant, "what is the capital of France")
    assert replies == ["Paris."]
    assert [a.status for a in activity if a.kind == "llm"] == ["running", "ok"]


def test_model_proposal_runs_through_the_tool_gate(settings: Settings, bus: EventBus) -> None:
    launched: list[str] = []
    provider = FakeProvider(
        LLMResponse(text="", tool_calls=(ToolCall("open_application", {"name": "notepad"}),))
    )
    registry = _registry(launched)
    assistant = Assistant(
        settings,
        bus,
        registry=registry,
        orchestrator=Orchestrator(settings, bus, provider, registry),
    )
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    _run(assistant, "I need to write a note quickly")
    assert launched == ["notepad"] and replies == ["Opening notepad."]


def test_orchestrator_stop_waits_for_inflight_chat(settings: Settings, bus: EventBus) -> None:
    provider = SlowProvider()
    orchestrator = Orchestrator(settings, bus, provider, Registry())
    result: list[Any] = []
    worker = threading.Thread(target=lambda: result.append(orchestrator.ask("hello")))
    worker.start()
    time.sleep(0.02)
    orchestrator.stop(timeout=1.0)
    worker.join(timeout=1.0)
    assert provider.finished is True


def test_model_proposed_shutdown_still_needs_confirmation(
    settings: Settings, bus: EventBus
) -> None:
    calls: list[list[str]] = []
    registry = Registry(
        [
            PowerAction(
                shutdown_exe=lambda argv: calls.append(list(argv)) or 0,
                lock=lambda: None,
                sleep=lambda: None,
            )
        ]
    )
    provider = FakeProvider(
        LLMResponse(text="", tool_calls=(ToolCall("power_action", {"action": "shutdown"}),))
    )
    bus.subscribe(
        ConfirmationRequested,
        lambda e: bus.publish(ConfirmationAnswer(request_id=e.request_id, accepted=False)),
    )
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=registry,
        orchestrator=Orchestrator(settings, bus, provider, registry),
    )
    _run(assistant, "turn everything off for the night")
    assert calls == [] and replies == ["Cancelled. Nothing was done."]


def test_stop_abandons_a_slow_model_call(settings: Settings, bus: EventBus) -> None:
    class SlowProvider(FakeProvider):
        def chat(
            self, messages: Sequence[dict], tools: Sequence[dict], timeout: float
        ) -> LLMResponse:
            time.sleep(8)
            return LLMResponse(text="too late")

    registry = _registry()
    assistant = Assistant(
        settings,
        bus,
        registry=registry,
        orchestrator=Orchestrator(settings, bus, SlowProvider(), registry),
    )
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant.start()
    try:
        bus.publish(TextInput(text="tell me a joke"))
        time.sleep(0.3)
        began = time.perf_counter()
        assistant.stop(timeout=2)
        assert time.perf_counter() - began < 1.5
    except Exception:
        assistant.stop(timeout=2)
        raise
    assert replies == []


def test_factory_none_returns_no_provider(settings: Settings) -> None:
    from ultron.llm.factory import build_provider

    settings.llm.provider = "none"
    assert build_provider(settings) is None


def test_factory_auto_builds_ollama(settings: Settings) -> None:
    from ultron.llm.factory import build_provider
    from ultron.llm.ollama_provider import OllamaProvider

    provider = build_provider(settings)
    assert isinstance(provider, OllamaProvider)
    assert provider.model == "qwen3.5:4b"


def test_model_down_gives_a_clear_reply(settings: Settings, bus: EventBus) -> None:
    provider = FakeProvider(
        ProviderError("Ollama is not running at http://x."),
        ProviderError("Ollama is not running at http://x."),
    )
    registry = _registry()
    assistant = Assistant(
        settings,
        bus,
        registry=registry,
        orchestrator=Orchestrator(settings, bus, provider, registry),
    )
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    _run(assistant, "tell me a joke")
    assert len(replies) == 1 and "can't reach the language model" in replies[0]


# ----- Ollama provider ---------------------------------------------------------------------


class _FakeOllamaClient:
    def __init__(
        self, *, reject_think: bool = False, models: tuple[str, ...] = ("qwen3:4b",)
    ) -> None:
        self.reject_think = reject_think
        self.models = models
        self.chat_kwargs: list[dict[str, Any]] = []

    def chat(self, **kwargs: Any) -> dict[str, Any]:
        self.chat_kwargs.append(kwargs)
        if self.reject_think and "think" in kwargs:
            raise RuntimeError("registry.ollama.ai/library/x does not support thinking")
        return {
            "model": kwargs["model"],
            "message": {
                "role": "assistant",
                "content": "Paris.",
                "tool_calls": [
                    {"function": {"name": "system_status", "arguments": {"focus": "cpu"}}}
                ],
            },
            "prompt_eval_count": 120,
            "eval_count": 8,
        }

    def list(self) -> dict[str, Any]:
        return {"models": [{"model": name} for name in self.models]}


def test_ollama_provider_parses_text_tool_calls_and_tokens() -> None:
    client = _FakeOllamaClient()
    provider = OllamaProvider("qwen3:4b", client=client)
    response = provider.chat([{"role": "user", "content": "hi"}], [], timeout=5)
    assert response.text == "Paris."
    assert response.tool_calls == (ToolCall("system_status", {"focus": "cpu"}),)
    assert (response.prompt_tokens, response.completion_tokens) == (120, 8)
    assert client.chat_kwargs[0]["think"] == "low"
    assert client.chat_kwargs[0]["options"]["num_ctx"] == 8192
    assert client.chat_kwargs[0]["tools"] is None  # empty list is sent as None
    off = OllamaProvider("m", think="off", client=client)
    off.chat([{"role": "user", "content": "hi"}], [], timeout=5)
    assert client.chat_kwargs[-1]["think"] is False
    assert off._think is False


def test_ollama_provider_retries_empty_tool_turn_without_tools() -> None:
    class Client:
        def __init__(self) -> None:
            self.chat_kwargs: list[dict[str, Any]] = []

        def chat(self, **kwargs: Any) -> dict[str, Any]:
            self.chat_kwargs.append(kwargs)
            if kwargs.get("tools"):
                return {"model": "qwen3:4b", "message": {"role": "assistant", "content": ""}}
            return {"model": "qwen3:4b", "message": {"role": "assistant", "content": "Paris."}}

    client = Client()
    provider = OllamaProvider("qwen3:4b", think="off", client=client)
    schema = [{"type": "function", "function": {"name": "system_status"}}]
    response = provider.chat([{"role": "user", "content": "hi"}], schema, timeout=5)
    assert response.text == "Paris."
    assert client.chat_kwargs[0]["tools"] == schema
    assert client.chat_kwargs[1]["tools"] is None
    assert client.chat_kwargs[1]["think"] is False


def test_ollama_provider_drops_tools_when_the_model_rejects_them() -> None:
    class Client:
        def __init__(self) -> None:
            self.chat_kwargs: list[dict[str, Any]] = []

        def chat(self, **kwargs: Any) -> dict[str, Any]:
            self.chat_kwargs.append(kwargs)
            if kwargs.get("tools"):
                raise RuntimeError("registry.ollama.ai/library/x does not support tools")
            return {"model": "gemma3:1b", "message": {"role": "assistant", "content": "Paris."}}

    client = Client()
    provider = OllamaProvider("gemma3:1b", think="off", client=client)
    schema = [{"type": "function", "function": {"name": "system_status"}}]
    response = provider.chat([{"role": "user", "content": "hi"}], schema, timeout=5)
    assert response.text == "Paris."
    assert client.chat_kwargs[0]["tools"] == schema
    assert client.chat_kwargs[1]["tools"] is None
    provider.chat([{"role": "user", "content": "hi"}], schema, timeout=5)
    assert client.chat_kwargs[2]["tools"] is None


def test_ollama_provider_drops_think_when_the_model_rejects_it() -> None:
    client = _FakeOllamaClient(reject_think=True)
    provider = OllamaProvider("old:1b", client=client)
    provider.chat([{"role": "user", "content": "hi"}], [], timeout=5)
    provider.chat([{"role": "user", "content": "hi"}], [], timeout=5)
    assert [("think" in k) for k in client.chat_kwargs] == [True, False, False]


def test_ollama_health_reports_missing_model() -> None:
    provider = OllamaProvider("qwen3:4b", client=_FakeOllamaClient(models=("gemma3:1b",)))
    report = provider.health(timeout=2)
    assert report.ok is False and "ollama pull qwen3:4b" in report.detail
    assert OllamaProvider("qwen3:4b", client=_FakeOllamaClient()).health(timeout=2).ok is True


def test_ollama_connection_error_becomes_provider_error() -> None:
    class Dead:
        def chat(self, **kwargs: Any) -> None:
            raise ConnectionError("[WinError 10061] connection refused")

    provider = OllamaProvider("qwen3:4b", host="http://127.0.0.1:1", client=Dead())
    with pytest.raises(ProviderError, match="not running"):
        provider.chat([{"role": "user", "content": "hi"}], [], timeout=5)


# ----- cloud provider -----------------------------------------------------------------------


def test_cloud_provider_sends_bearer_and_parses_openai_shape() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "gpt-x",
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "open_application",
                                        "arguments": '{"name": "notepad"}',
                                    }
                                },
                                {"function": {"name": "bad", "arguments": "{not json"}},
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    provider = CloudProvider(
        "gpt-x", "https://example.test/v1/", "sk-test-123", transport=httpx.MockTransport(handler)
    )
    response = provider.chat([{"role": "user", "content": "hi"}], [{"type": "function"}], timeout=5)
    assert seen["auth"] == "Bearer sk-test-123"
    assert seen["body"]["tools"] == [{"type": "function"}]
    assert response.tool_calls[0] == ToolCall("open_application", {"name": "notepad"})
    assert response.tool_calls[1].arguments == "{not json"  # left for the orchestrator to reject
    assert response.text == "" and response.prompt_tokens == 10


def test_cloud_provider_requires_a_key_and_reports_http_errors() -> None:
    with pytest.raises(ProviderError, match="API_KEY"):
        CloudProvider("m", "https://x", "")
    provider = CloudProvider(
        "m", "https://x", "k", transport=httpx.MockTransport(lambda r: httpx.Response(401, json={}))
    )
    with pytest.raises(ProviderError, match="HTTP 401"):
        provider.chat([{"role": "user", "content": "hi"}], [], timeout=5)
    assert provider.health(timeout=2).ok is False
