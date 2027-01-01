"""open_application: spoken name -> allowlisted target. Unknown names are refused."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from pydantic import Field

from ultron.errors import ToolError
from ultron.integrations.windows import launch
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class OpenAppArgs(ToolArgs):
    name: str = Field(min_length=1, max_length=80)


class OpenApplication(Tool[OpenAppArgs]):
    """Open an allowlisted application by spoken name."""

    name = "open_application"
    risk = Risk.LOCAL_ACTION
    Args = OpenAppArgs

    def __init__(
        self, allowlist: Mapping[str, str], launcher: Callable[[str], None] = launch
    ) -> None:
        self._allowlist = {key.lower(): value for key, value in allowlist.items()}
        self._launch = launcher

    def run(self, args: OpenAppArgs) -> ToolResult:
        name = args.name.lower()
        target = self._allowlist.get(name)
        if target is None:
            return ToolResult.failed(f"{name} is not on my app list, so I won't open it.")
        try:
            self._launch(target)
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        return ToolResult.done(f"Opening {name}.")
