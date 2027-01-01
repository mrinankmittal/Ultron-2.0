"""The set of tools the assistant may call, by name."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Any

from ultron.tools.base import Tool


class Registry:
    def __init__(self, tools: Iterable[Tool[Any]] = ()) -> None:
        self._tools: dict[str, Tool[Any]] = {}
        for tool in tools:
            self.add(tool)

    def add(self, tool: Tool[Any]) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name!r} is registered twice")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool[Any] | None:
        return self._tools.get(name)

    def __iter__(self) -> Iterator[Tool[Any]]:
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        """JSON schemas the model may call. Descriptions are each tool's first docstring line."""
        return [
            {
                "name": t.name,
                "description": _first_line(type(t).__doc__) or t.name.replace("_", " "),
                "risk": t.risk.value,
                "parameters": t.Args.model_json_schema(),
            }
            for t in self._tools.values()
        ]


def _first_line(doc: str | None) -> str:
    if not doc:
        return ""
    return doc.strip().splitlines()[0].strip()
