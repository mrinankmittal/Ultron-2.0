"""Optional OpenAI-compatible endpoint. Chosen only when ``llm.provider = "cloud"``.

The API key is read from ``.env`` (``ULTRON_LLM__API_KEY``) as a SecretStr and used only
in the Authorization header. It is never logged or stored.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from typing import Any

import httpx

from ultron.errors import ProviderError
from ultron.llm.base import HealthReport, LLMResponse, Message, ToolCall

log = logging.getLogger(__name__)


class CloudProvider:
    name = "cloud"

    def __init__(
        self,
        model: str,
        base_url: str,
        api_key: str,
        *,
        max_tokens: int = 300,
        temperature: float = 0.3,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError("llm.provider is cloud but ULTRON_LLM__API_KEY is empty.")
        self.model = model
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._transport = transport

    def chat(
        self, messages: Sequence[Message], tools: Sequence[dict[str, Any]], timeout: float
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "max_tokens": self._max_tokens,
            "temperature": self._temperature,
        }
        if tools:
            body["tools"] = list(tools)
        began = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                response = client.post(
                    f"{self._base}/chat/completions", headers=self._headers, json=body
                )
        except httpx.TimeoutException as exc:
            raise ProviderError(f"The cloud model took too long to answer ({self.model}).") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Cloud endpoint unreachable: {type(exc).__name__}") from exc
        if response.status_code != 200:
            raise ProviderError(f"Cloud endpoint returned HTTP {response.status_code}.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError("Cloud endpoint returned something that is not JSON.") from exc
        return _parse(payload, self.model, time.perf_counter() - began)

    def health(self, timeout: float) -> HealthReport:
        try:
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                response = client.get(f"{self._base}/models", headers=self._headers)
        except httpx.HTTPError as exc:
            return HealthReport(False, f"cloud endpoint unreachable ({type(exc).__name__})")
        if response.status_code != 200:
            return HealthReport(False, f"cloud endpoint returned HTTP {response.status_code}")
        return HealthReport(True, f"{self.model} ready via {self._base}")


def _parse(payload: dict[str, Any], model: str, seconds: float) -> LLMResponse:
    choices = payload.get("choices") or []
    message = (choices[0].get("message") if choices else None) or {}
    calls: list[ToolCall] = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        raw_args = function.get("arguments")
        arguments: Any = raw_args
        if isinstance(raw_args, str):
            try:
                arguments = json.loads(raw_args)
            except ValueError:
                arguments = raw_args  # left as-is; the orchestrator rejects non-dict arguments
        calls.append(ToolCall(name=str(function.get("name") or ""), arguments=arguments))
    usage = payload.get("usage") or {}
    return LLMResponse(
        text=str(message.get("content") or ""),
        tool_calls=tuple(calls),
        model=str(payload.get("model") or model),
        seconds=seconds,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        raw=payload,
    )
