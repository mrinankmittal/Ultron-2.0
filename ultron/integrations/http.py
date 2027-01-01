"""Small GET helpers. Callers inject a fake in tests; nothing is scraped."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from ultron.errors import ToolError

_UA = "ULTRON/2.0 (local desktop assistant; +https://localhost)"


def _get(url: str, timeout: float, accept: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": accept})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ToolError(f"The service returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ToolError(f"I could not reach that service ({type(exc).__name__}).") from exc


def get_json(url: str, timeout: float = 8.0) -> Any:
    """GET ``url`` and parse JSON. Raises ``ToolError`` on network or HTTP failure."""
    try:
        return json.loads(_get(url, timeout, "application/json").decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ToolError(f"I could not reach that service ({type(exc).__name__}).") from exc


def post_json(url: str, payload: dict[str, Any], timeout: float = 8.0) -> Any:
    """POST JSON to an official API. Raises ``ToolError`` on network or HTTP failure."""
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "User-Agent": _UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise ToolError(f"The service returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ToolError(f"I could not reach that service ({type(exc).__name__}).") from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ToolError(f"I could not reach that service ({type(exc).__name__}).") from exc


def get_text(url: str, timeout: float = 8.0) -> str:
    """GET ``url`` as text (RSS/XML). Raises ``ToolError`` on network or HTTP failure."""
    raw = _get(url, timeout, "application/rss+xml, application/xml, text/xml, */*")
    return raw.decode("utf-8", errors="replace")
