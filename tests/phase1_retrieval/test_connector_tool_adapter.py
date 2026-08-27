"""Build Phase 0/1 integration seam — `ConnectorTool` adapts a `ReadOnlyConnector` onto
the `core.tools.Tool` contract so it can be registered into a `ToolRegistry` and driven
by the agent loop, without weakening consent/audit enforcement.
"""

from __future__ import annotations

import pytest

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.core.agent import Agent
from zacca_dcs.core.llm import LLMResponse
from zacca_dcs.core.tools import ToolRegistry, ToolResult
from zacca_dcs.governance.consent import ConsentError, ConsentRecord
from zacca_dcs.retrieval.connectors.base import ConnectorTool, ReadOnlyConnector


class _FakeConnector(ReadOnlyConnector):
    name = "fake_connector"
    description = "test connector"
    data_category = "ledger"

    def _fetch(self, **query):
        return ToolResult(payload={"echo": query}, confidence=0.9, source="fake-source")


def _consent(**overrides) -> ConsentRecord:
    base = dict(subject_pseudo_id="b1", lawful_basis="consent", scope=["ledger"], granted=True)
    base.update(overrides)
    return ConsentRecord(**base)


def test_connector_tool_exposes_the_tool_contract() -> None:
    tool = ConnectorTool(connector=_FakeConnector(), consent=_consent())
    assert tool.name == "fake_connector"
    assert tool.description == "test connector"
    result = tool(borrower_id="b1")
    assert result.payload == {"echo": {"borrower_id": "b1"}}


def test_connector_tool_still_enforces_consent() -> None:
    tool = ConnectorTool(connector=_FakeConnector(), consent=None)
    with pytest.raises(ConsentError):
        tool(borrower_id="b1")


def test_connector_tool_registers_into_a_tool_registry() -> None:
    registry = ToolRegistry()
    registry.register(ConnectorTool(connector=_FakeConnector(), consent=_consent()))
    tool = registry.get("fake_connector")
    result = tool(borrower_id="b1")
    assert result.confidence == 0.9


def test_agent_loop_drives_a_connector_backed_tool_end_to_end() -> None:
    graph = DecisionGraph()
    registry = ToolRegistry()
    registry.register(
        ConnectorTool(connector=_FakeConnector(), consent=_consent(), decision_graph=graph)
    )

    class _OneShotLLM:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, messages, tools=None, temperature=0.2):
            self.calls += 1
            if self.calls == 1:
                return LLMResponse(
                    text="",
                    tool_calls=[{"name": "fake_connector", "arguments": {"borrower_id": "b1"}}],
                    raw=None,
                )
            return LLMResponse(text="reviewed", tool_calls=[], raw=None)

    agent = Agent(_OneShotLLM(), registry)
    result = agent.run("evaluate borrower b1", decision_graph=graph)

    assert result.escalated is False
    assert result.flags == [{"type": "output", "text": "reviewed"}]
    # Both the connector's own provenance record and the agent's tool_call/escalation
    # nodes land in the SAME shared graph — one causal chain for the whole run.
    kinds = [node.kind for node in graph.nodes()]
    assert kinds == ["task_start", "tool_read", "tool_call", "escalation", "agent_output"]
