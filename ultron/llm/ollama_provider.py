"""Local inference through Ollama's HTTP API (the ``ollama`` package)."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from typing import Any

from ultron.errors import ProviderError
from ultron.llm.base import HealthReport, LLMResponse, Message, ToolCall

log = logging.getLogger(__name__)


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        model: str,
        host: str = "http://127.0.0.1:11434",
        *,
        think: str = "low",
        max_tokens: int = 1500,
        context_tokens: int = 8192,
        keep_alive: str = "30m",
        temperature: float = 0.3,
        client: Any = None,
    ) -> None:
        self.model = model
        self.host = host
        # qwen3.5 defaults to thinking=true unless this is sent as false.
        # Models that reject the field are retried without it.
        self._think: bool | str | None = False if think == "off" else think
        self._options = {
            "num_predict": max_tokens,
            "num_ctx": context_tokens,
            "temperature": temperature,
        }
        self._keep_alive = keep_alive
        self._client = client
        self._think_supported: bool | None = None
        self._tools_supported: bool | None = None

    # ----- LLMProvider ---------------------------------------------------------------

    def warm_up(self, timeout: float) -> float:
        """Load the model into memory now. Returns seconds taken."""
        began = time.perf_counter()
        try:
            self._connect(timeout).generate(
                model=self.model, prompt="", keep_alive=self._keep_alive, options=self._options
            )
        except Exception as exc:  # noqa: BLE001
            raise _to_provider_error(exc, self.model, self.host) from exc
        return time.perf_counter() - began

    def chat(
        self, messages: Sequence[Message], tools: Sequence[dict[str, Any]], timeout: float
    ) -> LLMResponse:
        client = self._connect(timeout)
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "tools": (list(tools) or None) if self._tools_supported is not False else None,
            "options": self._options,
            "keep_alive": self._keep_alive,
            "stream": False,
        }
        if self._think is not None and self._think_supported is not False:
            kwargs["think"] = self._think
        began = time.perf_counter()
        try:
            response = _send(client, kwargs, self)
            parsed = _parse(response, self.model, time.perf_counter() - began)
            # Qwen3 often spends the whole token budget in the thinking field and
            # returns nothing to speak. One retry with thinking off and no tools.
            if not parsed.text and not parsed.tool_calls:
                log.info("%s produced no answer; retrying with thinking disabled", self.model)
                retry = dict(kwargs)
                retry["tools"] = None
                retry["think"] = False
                response = _send(client, retry, self)
                parsed = _parse(response, self.model, time.perf_counter() - began)
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise _to_provider_error(exc, self.model, self.host) from exc
        return parsed

    def health(self, timeout: float) -> HealthReport:
        try:
            listing = self._connect(timeout).list()
        except Exception as exc:  # noqa: BLE001
            return HealthReport(
                False, f"Ollama not reachable at {self.host} ({type(exc).__name__})"
            )
        names = [_model_name(entry) for entry in _models_of(listing)]
        if not any(_same_model(name, self.model) for name in names):
            return HealthReport(
                False,
                f"model {self.model} is not pulled (have: {', '.join(names) or 'none'}); "
                f"run: ollama pull {self.model}",
            )
        return HealthReport(True, f"{self.model} ready via Ollama at {self.host}")

    # ----- internals -----------------------------------------------------------------

    def _connect(self, timeout: float) -> Any:
        if self._client is not None:
            return self._client
        try:
            import ollama
        except ImportError as exc:
            raise ProviderError(
                "The llm extra is not installed (pip install -e '.[llm]')."
            ) from exc
        return ollama.Client(host=self.host, timeout=timeout)


def _send(client: Any, kwargs: dict[str, Any], provider: OllamaProvider) -> Any:
    """One chat call, dropping ``think`` or ``tools`` if this model rejects them."""
    try:
        return client.chat(**kwargs)
    except Exception as exc:  # noqa: BLE001 - retried here or mapped by the caller
        if "think" in kwargs and _mentions_thinking(exc):
            log.info("%s does not accept the think option; retrying without it", provider.model)
            provider._think_supported = False
            retry = dict(kwargs)
            retry.pop("think", None)
            return _send(client, retry, provider)
        if kwargs.get("tools") and _mentions_tools(exc):
            log.info("%s does not accept tools; retrying without them", provider.model)
            provider._tools_supported = False
            retry = dict(kwargs)
            retry["tools"] = None
            return _send(client, retry, provider)
        raise


def _mentions_thinking(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "think" in text and ("support" in text or "unknown" in text or "invalid" in text)


def _mentions_tools(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "tool" in text and ("support" in text or "unknown" in text or "invalid" in text)


def _to_provider_error(exc: BaseException, model: str, host: str) -> ProviderError:
    text = str(exc)
    lowered = text.lower()
    if "not found" in lowered and "model" in lowered:
        return ProviderError(f"Model {model} is not pulled. Run: ollama pull {model}")
    if any(token in lowered for token in ("timed out", "timeout", "deadline exceeded")):
        return ProviderError(f"Ollama took too long to answer ({model}).")
    if any(token in lowered for token in ("connect", "refused", "unreachable", "reset by peer")):
        return ProviderError(f"Ollama is not running at {host}.")
    return ProviderError(f"Ollama error: {text[:200]}")


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _models_of(listing: Any) -> list[Any]:
    models = _get(listing, "models", [])
    return list(models or [])


def _model_name(entry: Any) -> str:
    return str(_get(entry, "model") or _get(entry, "name") or "")


def _same_model(have: str, want: str) -> bool:
    return (
        have == want
        or have == f"{want}:latest"
        or (":" not in want and have.startswith(want + ":"))
    )


def _parse(response: Any, model: str, seconds: float) -> LLMResponse:
    message = _get(response, "message", {}) or {}
    text = str(_get(message, "content", "") or "")
    thinking = str(_get(message, "thinking", "") or "")
    if thinking and not text:
        log.info("model spent its whole budget thinking (%d chars); no answer", len(thinking))
    calls: list[ToolCall] = []
    for call in _get(message, "tool_calls", None) or []:
        function = _get(call, "function", {}) or {}
        calls.append(
            ToolCall(
                name=str(_get(function, "name", "") or ""),
                arguments=_get(function, "arguments", None),
            )
        )
    raw = response if isinstance(response, dict) else {}
    return LLMResponse(
        text=text,
        tool_calls=tuple(calls),
        model=str(_get(response, "model", model) or model),
        seconds=seconds,
        prompt_tokens=_get(response, "prompt_eval_count"),
        completion_tokens=_get(response, "eval_count"),
        raw=raw,
    )
