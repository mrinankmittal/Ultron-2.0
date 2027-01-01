"""What the router decided."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Intent:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    phrase: str = ""  # the template that matched, for logs and tests
