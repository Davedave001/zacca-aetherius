"""Build Phase 0 — tool registry.

Covers registration, lookup, duplicate-name rejection, and the JSON specs shape the
model-facing side of the agent loop depends on.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from zacca_dcs.core.tools import ToolRegistry, ToolResult


@dataclass
class _StubTool:
    name: str
    description: str
    parameters: dict | None = None

    def __call__(self, **kwargs):
        return ToolResult(payload=kwargs, confidence=1.0, source=self.name)


def test_register_then_get_round_trips() -> None:
    registry = ToolRegistry()
    tool = _StubTool(name="ping", description="pings")
    registry.register(tool)
    assert registry.get("ping") is tool


def test_get_unknown_tool_raises_with_available_names_listed() -> None:
    registry = ToolRegistry()
    registry.register(_StubTool(name="ping", description="pings"))
    with pytest.raises(KeyError, match="ping"):
        registry.get("does_not_exist")


def test_duplicate_registration_is_rejected() -> None:
    registry = ToolRegistry()
    registry.register(_StubTool(name="ping", description="pings"))
    with pytest.raises(ValueError, match="ping"):
        registry.register(_StubTool(name="ping", description="a different ping"))


def test_specs_uses_openai_function_calling_shape() -> None:
    registry = ToolRegistry()
    registry.register(
        _StubTool(
            name="retrieve_ledger_history",
            description="fetch ledger history",
            parameters={"type": "object", "properties": {"borrower_id": {"type": "string"}}},
        )
    )
    specs = registry.specs()
    assert specs == [
        {
            "type": "function",
            "function": {
                "name": "retrieve_ledger_history",
                "description": "fetch ledger history",
                "parameters": {
                    "type": "object",
                    "properties": {"borrower_id": {"type": "string"}},
                },
            },
        }
    ]


def test_specs_defaults_parameters_when_a_tool_declares_none() -> None:
    registry = ToolRegistry()
    registry.register(_StubTool(name="ping", description="pings"))
    [spec] = registry.specs()
    assert spec["function"]["parameters"] == {"type": "object", "properties": {}}
