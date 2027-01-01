"""system_status: CPU, memory, battery. Read-only."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import psutil

from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


@dataclass(frozen=True, slots=True)
class SystemSnapshot:
    cpu_percent: int
    memory_percent: int
    battery_percent: int | None  # None when there is no battery
    plugged_in: bool | None


def read_snapshot() -> SystemSnapshot:
    battery = psutil.sensors_battery()
    return SystemSnapshot(
        cpu_percent=round(psutil.cpu_percent(interval=0.2)),
        memory_percent=round(psutil.virtual_memory().percent),
        battery_percent=None if battery is None else round(battery.percent),
        plugged_in=None if battery is None else bool(battery.power_plugged),
    )


class StatusArgs(ToolArgs):
    focus: Literal["all", "battery", "cpu", "memory"] = "all"


class SystemStatus(Tool[StatusArgs]):
    """Read CPU, memory and battery status."""

    name = "system_status"
    risk = Risk.SAFE
    Args = StatusArgs

    def __init__(self, reader: Callable[[], SystemSnapshot] = read_snapshot) -> None:
        self._read = reader

    def run(self, args: StatusArgs) -> ToolResult:
        try:
            snap = self._read()
        except Exception as exc:  # noqa: BLE001 - psutil raises plain OSError subclasses
            return ToolResult.failed(f"I couldn't read the system status: {exc}")
        return ToolResult.done(_describe(snap, args.focus))


def _describe(snap: SystemSnapshot, focus: str) -> str:
    if focus == "battery":
        if snap.battery_percent is None:
            return "This machine has no battery."
        suffix = " and charging" if snap.plugged_in else ""
        return f"Battery is at {snap.battery_percent} percent{suffix}."
    if focus == "cpu":
        return f"CPU is at {snap.cpu_percent} percent."
    if focus == "memory":
        return f"Memory is at {snap.memory_percent} percent."
    parts = [f"CPU {snap.cpu_percent} percent", f"memory {snap.memory_percent} percent"]
    if snap.battery_percent is not None:
        parts.append(f"battery {snap.battery_percent} percent")
    return ", ".join(parts) + "."
