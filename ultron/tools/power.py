"""power_action: lock, sleep, restart, shutdown, and aborting a pending shutdown.

shutdown, restart and sleep are consequential: the assistant shows a confirm dialog
and runs nothing unless the user accepts. A confirmed shutdown or restart is delayed
so "cancel shutdown" can still stop it.
"""

from __future__ import annotations

import ctypes
import subprocess
from collections.abc import Callable, Sequence
from typing import Literal

from ultron.errors import ToolError
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

Action = Literal["shutdown", "restart", "sleep", "lock", "abort"]
CONSEQUENTIAL: frozenset[str] = frozenset({"shutdown", "restart", "sleep"})


def run_shutdown_exe(argv: Sequence[str]) -> int:
    """Run Windows' shutdown.exe and return its exit code."""
    try:
        done = subprocess.run(list(argv), capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ToolError(f"shutdown.exe failed to run: {exc}") from exc
    return done.returncode


def lock_workstation() -> None:
    if not ctypes.windll.user32.LockWorkStation():
        raise ToolError("Windows refused to lock the screen.")


def suspend() -> None:
    # SetSuspendState(Hibernate=False, ForceCritical=True, DisableWakeEvent=False)
    ctypes.windll.PowrProf.SetSuspendState(0, 1, 0)


class PowerArgs(ToolArgs):
    action: Action


class PowerAction(Tool[PowerArgs]):
    """Lock, sleep, restart, shut down, or abort a pending shutdown."""

    name = "power_action"
    risk = Risk.CONSEQUENTIAL
    Args = PowerArgs

    def __init__(
        self,
        delay_s: int = 30,
        shutdown_exe: Callable[[Sequence[str]], int] = run_shutdown_exe,
        lock: Callable[[], None] = lock_workstation,
        sleep: Callable[[], None] = suspend,
    ) -> None:
        self._delay = delay_s
        self._shutdown_exe = shutdown_exe
        self._lock = lock
        self._sleep = sleep

    def risk_for(self, args: PowerArgs) -> Risk:
        if args.action in CONSEQUENTIAL:
            return Risk.CONSEQUENTIAL
        return Risk.LOCAL_ACTION if args.action == "lock" else Risk.SAFE

    def summary(self, args: PowerArgs) -> str:
        return {
            "shutdown": f"Shut down this computer in {self._delay} seconds?",
            "restart": f"Restart this computer in {self._delay} seconds?",
            "sleep": "Put this computer to sleep now?",
            "lock": "Lock the screen?",
            "abort": "Cancel the pending shutdown?",
        }[args.action]

    def run(self, args: PowerArgs) -> ToolResult:
        try:
            return self._perform(args.action)
        except ToolError as exc:
            return ToolResult.failed(str(exc))

    def _perform(self, action: str) -> ToolResult:
        if action == "lock":
            self._lock()
            return ToolResult.done("Locking the screen.")
        if action == "sleep":
            self._sleep()
            return ToolResult.done("Going to sleep.")
        if action == "abort":
            code = self._shutdown_exe(["shutdown", "/a"])
            if code != 0:
                return ToolResult.failed("There is no shutdown waiting to cancel.")
            return ToolResult.done("Shutdown cancelled.")
        flag = "/s" if action == "shutdown" else "/r"
        code = self._shutdown_exe(["shutdown", flag, "/t", str(self._delay)])
        if code != 0:
            return ToolResult.failed(f"shutdown.exe returned {code}.")
        verb = "Shutting down" if action == "shutdown" else "Restarting"
        return ToolResult.done(f"{verb} in {self._delay} seconds. Say cancel shutdown to stop it.")
