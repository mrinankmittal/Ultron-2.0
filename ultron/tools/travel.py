"""Plan a trip briefing from official facts and an optional local draft."""

from __future__ import annotations

import os
from collections.abc import Callable

from pydantic import Field

from ultron.memory.store import Store
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult
from ultron.travel.pipeline import (
    AskFn,
    CompleteFn,
    JsonFetcher,
    PostFn,
    StageFn,
    TravelState,
    run_pipeline,
)

ReportFn = Callable[[TravelState], None]


class PlanTripArgs(ToolArgs):
    destination: str = Field(min_length=2, max_length=80)
    origin: str = Field(default="", max_length=80)
    days: int = Field(default=5, ge=1, le=14)
    query: str = Field(default="", max_length=200)
    save_note: bool = False


class PlanTrip(Tool[PlanTripArgs]):
    """Weather + place notes + optional live search, then a local itinerary draft."""

    name = "plan_trip"
    risk = Risk.SAFE
    timeout_s = 180.0
    Args = PlanTripArgs

    def __init__(
        self,
        *,
        fetch_json: JsonFetcher | None = None,
        post: PostFn | None = None,
        complete: CompleteFn | None = None,
        store: Store | None = None,
        ask_confirm: AskFn | None = None,
        tavily_api_key: str = "",
        aviationstack_api_key: str = "",
        origin: str = "",
        max_days: int = 14,
        on_stage: StageFn | None = None,
        on_report: ReportFn | None = None,
    ) -> None:
        self._fetch_json = fetch_json
        self._post = post
        self._complete = complete
        self._store = store
        self._ask_confirm = ask_confirm
        self._tavily = tavily_api_key or os.environ.get("TAVILY_API_KEY", "")
        self._aviation = aviationstack_api_key or os.environ.get("AVIATIONSTACK_API_KEY", "")
        self._origin = origin.strip()
        self._max_days = max_days
        self._on_stage = on_stage
        self._on_report = on_report

    def summary(self, args: PlanTripArgs) -> str:
        start = args.origin or self._origin or "your city"
        return (
            f"Draft a {args.days}-day trip from {start} to {args.destination}, "
            "including flight and hotel options. Advice only — I will not book anything."
        )

    def run(self, args: PlanTripArgs) -> ToolResult:
        state = run_pipeline(
            args.destination,
            origin=args.origin or self._origin,
            days=args.days,
            query=args.query or f"{args.days} day trip to {args.destination}",
            fetch_json=self._fetch_json,
            post=self._post,
            complete=self._complete,
            ask_confirm=self._ask_confirm,
            tavily_api_key=self._tavily,
            aviationstack_api_key=self._aviation,
            max_days=self._max_days,
            on_stage=self._on_stage,
        )
        if self._on_report is not None and state.report:
            self._on_report(state)
        if state.error:
            return ToolResult.failed(state.error)
        spoken = state.spoken
        if args.save_note:
            if self._store is None:
                spoken += " I could not save a note because memory is not loaded."
            else:
                self._store.add_note(state.report[:2000])
                spoken += " I saved the briefing as a note."
        return ToolResult.done(spoken)
