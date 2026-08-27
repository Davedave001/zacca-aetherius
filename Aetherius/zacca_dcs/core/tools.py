"""Tool contract + registry for the agentic core (Build Phase 0).

A Tool is any callable capability the agent can invoke — a retrieval connector
(Phase 1), a graph query (Phase 3), an audit write (Phase 2). Keep the contract tiny;
the value is in the tools, not the framework.

Clean-room note: this is the independently-built equivalent of the Aetherius
tool-calling pattern, NOT a port. See CLEANROOM.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


class Tool(Protocol):
    """Structural contract every callable tool satisfies."""

    name: str
    description: str

    def __call__(self, **kwargs: Any) -> "ToolResult": ...


@dataclass
class ToolResult:
    """Return envelope: the payload plus the confidence that drives escalation."""

    payload: Any
    confidence: float                       # 0..1 — feeds core.escalation
    source: str                             # provenance, recorded into the audit graph
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolRegistry:
    """Holds the tools available to an agent run."""

    _tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> None:
        """Add a tool, keyed by its name. Re-registering the same name is a defect,
        not a silent overwrite — it usually means two tools collided by accident."""
        if tool.name in self._tools:
            raise ValueError(f"a tool named {tool.name!r} is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise KeyError(
                f"no tool named {name!r} is registered "
                f"(available: {sorted(self._tools)})"
            ) from None

    def specs(self) -> list[dict[str, Any]]:
        """JSON tool-specs to advertise to the model, in the OpenAI/llama.cpp function-
        calling shape (also what the Anthropic adapter reshapes from — see core.llm).

        A tool may optionally expose a `parameters` attribute (JSON Schema for its
        keyword arguments); tools that don't are advertised as taking no arguments.
        """
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": getattr(tool, "parameters", None)
                    or {"type": "object", "properties": {}},
                },
            }
            for tool in self._tools.values()
        ]
