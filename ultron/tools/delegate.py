"""Offer one allowlisted step, then run it only after the confirm gate."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ultron.agents.delegate import plan_step
from ultron.memory.audit import redact_text
from ultron.memory.store import Store
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult
from ultron.tools.registry import Registry

_ALLOWED = {"code_assist", "research_topic"}
_CODE_ACTIONS = {"test", "review"}


class ToolBridge:
    """Runs a registered tool after a delegation has already been confirmed."""

    def __init__(self) -> None:
        self.registry: Registry | None = None

    def bind(self, registry: Registry) -> None:
        self.registry = registry

    def run(self, name: str, args: dict[str, Any]) -> ToolResult:
        if self.registry is None:
            return ToolResult.failed("The tool list is not ready.")
        tool = self.registry.get(name)
        if tool is None:
            return ToolResult.failed(f"{name.replace('_', ' ')} is not loaded.")
        parsed = tool.parse(args)
        return tool.run(parsed)


class OfferArgs(ToolArgs):
    text: str = Field(default="", max_length=500)


class OfferTask(Tool[OfferArgs]):
    """Describe the next step and wait. This does not run it."""

    name = "offer_task"
    risk = Risk.LOCAL_ACTION
    Args = OfferArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: OfferArgs) -> ToolResult:
        step = plan_step(args.text, self._store.session())
        if step is None:
            return ToolResult.failed(
                "Say whether to run the tests, review a file, or look something up."
            )
        self._store.offer_delegation(
            query=redact_text(args.text)[:300],
            tool=step.tool,
            args={key: redact_text(value) for key, value in step.args.items()},
            summary=step.summary,
        )
        return ToolResult.done(f"{step.summary} Say go ahead to approve it.")


class ApproveTask(Tool[OfferArgs]):
    """Run the offered step. The panel must confirm first."""

    name = "approve_task"
    risk = Risk.CONSEQUENTIAL
    timeout_s = 180.0
    Args = OfferArgs

    def __init__(self, store: Store, bridge: ToolBridge) -> None:
        self._store = store
        self._bridge = bridge

    def risk_for(self, args: OfferArgs) -> Risk:
        if self._store.pending_delegation() is None:
            return Risk.SAFE
        return Risk.CONSEQUENTIAL

    def summary(self, args: OfferArgs) -> str:
        pending = self._store.pending_delegation()
        if pending is None:
            return "Nothing is waiting for approval."
        return pending[3]

    def run(self, args: OfferArgs) -> ToolResult:
        pending = self._store.pending_delegation()
        if pending is None:
            return ToolResult.failed("Nothing is waiting for approval.")
        row_id, tool, raw_args, _summary = pending
        if not _allowed(tool, raw_args):
            self._store.finish_delegation(row_id, "failed", "That step is not allowed.")
            return ToolResult.failed("That step is not allowed.")
        result = self._bridge.run(tool, raw_args)
        status = "done" if result.ok else "failed"
        self._store.finish_delegation(row_id, status, redact_text(result.message)[:500])
        return result


class DeclineTask(Tool[OfferArgs]):
    """Drop the offered step without running it."""

    name = "decline_task"
    risk = Risk.LOCAL_ACTION
    Args = OfferArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: OfferArgs) -> ToolResult:
        pending = self._store.pending_delegation()
        if pending is None:
            return ToolResult.failed("Nothing is waiting for approval.")
        self._store.finish_delegation(pending[0], "declined", "Declined.")
        return ToolResult.done("Declined. Nothing was done.")


def delegation_tools(store: Store, bridge: ToolBridge) -> list[Tool[Any]]:
    return [OfferTask(store), ApproveTask(store, bridge), DeclineTask(store)]


def _allowed(tool: str, args: dict[str, Any]) -> bool:
    if tool not in _ALLOWED:
        return False
    if tool == "code_assist" and str(args.get("action") or "") not in _CODE_ACTIONS:
        return False
    return True
