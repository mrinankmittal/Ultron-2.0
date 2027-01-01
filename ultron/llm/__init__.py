"""Language model layer: providers behind one interface, and the orchestrator that uses them.

The model answers questions and may *propose* a tool call. It never runs anything:
proposals are validated against the registry and go through the same risk gate as
spoken commands.
"""

from ultron.llm.base import HealthReport, LLMProvider, LLMResponse, ToolCall

__all__ = ["HealthReport", "LLMProvider", "LLMResponse", "ToolCall"]
