"""set_brightness: laptop panel brightness through WMI."""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import Field, model_validator

from ultron.errors import ToolError
from ultron.integrations.windows import com_thread
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class BrightnessDevice(Protocol):
    def get_percent(self) -> int: ...

    def set_percent(self, percent: int) -> None: ...


class WmiBrightness:
    def get_percent(self) -> int:
        monitors = self._namespace().WmiMonitorBrightness()
        if not monitors:
            raise ToolError("This display does not expose brightness control.")
        return int(monitors[0].CurrentBrightness)

    def set_percent(self, percent: int) -> None:
        methods = self._namespace().WmiMonitorBrightnessMethods()
        if not methods:
            raise ToolError("This display does not expose brightness control.")
        methods[0].WmiSetBrightness(Brightness=percent, Timeout=0)

    @staticmethod
    def _namespace() -> Any:
        try:
            import wmi
        except ImportError as exc:
            raise ToolError("Brightness control needs the tools extra (wmi).") from exc
        try:
            return wmi.WMI(namespace="wmi")
        except Exception as exc:  # noqa: BLE001 - COM errors have no common base
            raise ToolError(f"I couldn't reach the display: {exc}") from exc


class BrightnessArgs(ToolArgs):
    delta: int = Field(default=0, ge=-100, le=100)
    level: int | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def _one_action(self) -> BrightnessArgs:
        if (self.delta != 0) == (self.level is not None):
            raise ValueError("give exactly one of delta, level")
        return self


class SetBrightness(Tool[BrightnessArgs]):
    """Set, raise or lower the screen brightness."""

    name = "set_brightness"
    risk = Risk.LOCAL_ACTION
    Args = BrightnessArgs

    def __init__(self, device: BrightnessDevice | None = None) -> None:
        self._device: BrightnessDevice = device or WmiBrightness()

    def run(self, args: BrightnessArgs) -> ToolResult:
        try:
            with com_thread():
                current = args.level if args.level is not None else self._device.get_percent()
                target = max(0, min(100, current + (0 if args.level is not None else args.delta)))
                self._device.set_percent(target)
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        return ToolResult.done(f"Brightness {target} percent.")
