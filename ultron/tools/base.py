"""Tool contract.

A tool declares a pydantic ``Args`` model and a risk level. The assistant validates
arguments with ``parse`` before anything runs, asks the panel when the risk is
``consequential``, and records every attempt in the audit log. Tools never see raw
speech, and they return a ``ToolResult`` instead of raising for expected failures.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel, ConfigDict


class Risk(StrEnum):
    SAFE = "safe"  # read-only
    LOCAL_ACTION = "local_action"  # opens an app or site, changes volume: runs at once
    CONSEQUENTIAL = "consequential"  # hard to undo: always confirmed in the panel


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ArgsT = TypeVar("ArgsT", bound=ToolArgs)


@dataclass(frozen=True, slots=True)
class ToolResult:
    ok: bool
    message: str  # spoken to the user and shown in the activity feed

    @property
    def status(self) -> str:
        return "ok" if self.ok else "failed"

    @classmethod
    def failed(cls, message: str) -> ToolResult:
        return cls(False, message)

    @classmethod
    def done(cls, message: str) -> ToolResult:
        return cls(True, message)


class Tool(Generic[ArgsT]):
    name: ClassVar[str]
    risk: ClassVar[Risk] = Risk.SAFE
    timeout_s: ClassVar[float] = 20.0
    Args: type[ArgsT]

    def parse(self, raw: Any) -> ArgsT:
        """Validate ``raw`` (a dict from the router, or an Args instance)."""
        if isinstance(raw, self.Args):
            return raw
        return self.Args.model_validate(raw)

    def risk_for(self, args: ArgsT) -> Risk:
        """Per-call risk; tools with both harmless and consequential actions override."""
        return self.risk

    def summary(self, args: ArgsT) -> str:
        """The question the confirm dialog asks."""
        return f"Run {self.name.replace('_', ' ')}?"

    def run(self, args: ArgsT) -> ToolResult:
        raise NotImplementedError
