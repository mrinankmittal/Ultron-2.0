"""Log daily water intake and speak today's total against a configurable goal."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import Field

from ultron.config import WaterSettings
from ultron.errors import ProviderError
from ultron.memory.store import Store
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

log = logging.getLogger(__name__)

CompleteFn = Callable[[str, str], str]
ClockFn = Callable[[], datetime]

Unit = Literal["ml", "glass", "liter"]

POLISH_SYSTEM = (
    "You are Ultron, speaking out loud. The user just logged water or asked "
    "about today's intake. Use only the millilitre numbers given. One or two "
    "short sentences. No diagnosis. No bullet list. Do not invent a different total."
)


class LogWaterArgs(ToolArgs):
    amount: int = Field(ge=1, le=20000)
    unit: Unit = "ml"


class WaterStatusArgs(ToolArgs):
    pass


def convert_to_ml(amount: int, unit: Unit, *, glass_ml: int) -> int:
    if unit == "ml":
        return amount
    if unit == "glass":
        return amount * glass_ml
    return amount * 1000


def day_bounds(now: datetime) -> tuple[float, float]:
    current = now if now.tzinfo is not None else now.astimezone()
    start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    return start.timestamp(), end.timestamp()


def rule_status(*, today_ml: int, goal_ml: int, just_logged: int | None = None) -> str:
    if today_ml <= 0:
        return f"No water logged today. The goal is {goal_ml} millilitres."
    if today_ml < goal_ml * 0.5:
        band = "that is low"
    elif today_ml < goal_ml:
        band = "you are on track"
    elif today_ml <= goal_ml * 1.5:
        band = "you have reached the goal"
    else:
        band = "you are well past the goal"
    prefix = f"Logged {just_logged} millilitres. " if just_logged is not None else ""
    return f"{prefix}Today you are at {today_ml} of {goal_ml} millilitres, {band}."


def _aware(now: datetime) -> datetime:
    return now if now.tzinfo is not None else now.astimezone()


class _WaterTool:
    def __init__(
        self,
        store: Store,
        settings: WaterSettings,
        *,
        complete: CompleteFn | None = None,
        clock: ClockFn | None = None,
    ) -> None:
        self._store = store
        self._settings = settings
        self._complete = complete
        self._clock = clock or datetime.now

    def _today_window(self) -> tuple[float, float]:
        return day_bounds(_aware(self._clock()))

    def _speak(self, today_ml: int, just_logged: int | None) -> str:
        spoken = rule_status(
            today_ml=today_ml,
            goal_ml=self._settings.goal_ml,
            just_logged=just_logged,
        )
        if not self._settings.llm_feedback or self._complete is None:
            return spoken
        user = (
            f"Today's total is {today_ml} millilitres. The goal is "
            f"{self._settings.goal_ml} millilitres."
        )
        if just_logged is not None:
            user = f"Just logged {just_logged} millilitres. {user}"
        user += f" Rule sentence: {spoken}"
        try:
            polished = self._complete(POLISH_SYSTEM, user).strip()
        except ProviderError as exc:
            log.warning("water feedback fallback: %s", exc)
            return spoken
        if not polished:
            return spoken
        return polished[:400]


class LogWater(_WaterTool, Tool[LogWaterArgs]):
    """Save a drink and speak today's total against the daily goal."""

    name = "log_water"
    risk = Risk.LOCAL_ACTION
    timeout_s = 60.0
    Args = LogWaterArgs

    def run(self, args: LogWaterArgs) -> ToolResult:
        intake_ml = convert_to_ml(args.amount, args.unit, glass_ml=self._settings.glass_ml)
        if intake_ml < 1 or intake_ml > self._settings.max_ml_per_log:
            return ToolResult.failed(
                f"I can log between 1 and {self._settings.max_ml_per_log} millilitres at a time."
            )
        entry = self._store.log_water(intake_ml, _aware(self._clock()).timestamp())
        start, end = self._today_window()
        today = self._store.water_total(start, end)
        log.info("logged %s ml water today=%s", entry.intake_ml, today)
        return ToolResult.done(self._speak(today, entry.intake_ml))


class WaterStatus(_WaterTool, Tool[WaterStatusArgs]):
    """Speak today's water total without writing a row."""

    name = "water_status"
    risk = Risk.SAFE
    timeout_s = 60.0
    Args = WaterStatusArgs

    def run(self, args: WaterStatusArgs) -> ToolResult:
        start, end = self._today_window()
        today = self._store.water_total(start, end)
        return ToolResult.done(self._speak(today, None))


def water_tools(
    store: Store,
    settings: WaterSettings,
    *,
    complete: CompleteFn | None = None,
    clock: ClockFn | None = None,
) -> list[Tool[Any]]:
    return [
        LogWater(store, settings, complete=complete, clock=clock),
        WaterStatus(store, settings, complete=complete, clock=clock),
    ]
