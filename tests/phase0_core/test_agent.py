"""Build Phase 0 — the agentic tool-calling loop (core/agent.py).

Exercises the full loop with fake LLM + tool doubles (no network, no real model): tool
calls execute through the registry, each result is confidence-gated
(core.escalation), every step lands in the decision graph (Phase 2), and — the
CLEANROOM.md §3 invariant — the run only ever returns flags/graph refs, never a score
or an approve/deny verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.core.agent import Agent
from zacca_dcs.core.llm import LLMResponse
from zacca_dcs.core.tools import ToolRegistry, ToolResult


@dataclass
class FakeLLMClient:
    """Scripted responses, one per `complete()` call; extra calls get a plain no-tool
    response so a runaway loop doesn't crash the test, it just becomes observable."""

    responses: list[LLMResponse]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def complete(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        self.calls.append({"messages": [dict(m) for m in messages], "temperature": temperature})
        index = len(self.calls) - 1
        if index < len(self.responses):
            return self.responses[index]
        return LLMResponse(text="", tool_calls=[], raw=None)


@dataclass
class FakeTool:
    name: str
    description: str
    confidence: float
    payload: Any = None

    def __call__(self, **kwargs: Any) -> ToolResult:
        return ToolResult(
            payload=self.payload if self.payload is not None else kwargs,
            confidence=self.confidence,
            source=self.name,
        )


def _registry(*tools: FakeTool) -> ToolRegistry:
    registry = ToolRegistry()
    for tool in tools:
        registry.register(tool)
    return registry


def test_high_confidence_tool_call_proceeds_to_a_final_output_flag() -> None:
    llm = FakeLLMClient(
        responses=[
            LLMResponse(
                text="",
                tool_calls=[{"name": "retrieve_ledger_history", "arguments": {"borrower_id": "b1"}}],
                raw=None,
            ),
            LLMResponse(text="No red flags found.", tool_calls=[], raw=None),
        ]
    )
    tools = _registry(FakeTool(name="retrieve_ledger_history", description="d", confidence=0.95))
    agent = Agent(llm, tools)

    result = agent.run("evaluate borrower b1")

    assert result.escalated is False
    assert result.flags == [{"type": "output", "text": "No red flags found."}]
    # task_start, tool_call, escalation(proceed), agent_output
    assert len(result.graph_refs) == 4
    assert len(result.audit_trail_id or "") == 64  # sha256 hex digest
    assert [call["temperature"] for call in llm.calls] == [0.2, 0.2]  # proceed never tightens


def test_low_confidence_tool_call_escalates_and_stops_the_run() -> None:
    llm = FakeLLMClient(
        responses=[
            LLMResponse(text="", tool_calls=[{"name": "query_credit_bureau", "arguments": {}}], raw=None)
        ]
    )
    tools = _registry(FakeTool(name="query_credit_bureau", description="d", confidence=0.10))
    agent = Agent(llm, tools)

    result = agent.run("evaluate borrower b2")

    assert result.escalated is True
    assert len(result.flags) == 1
    assert result.flags[0]["type"] == "escalation"
    assert result.flags[0]["tool"] == "query_credit_bureau"
    # The run stops the moment a human-review escalation fires — no further model calls.
    assert len(llm.calls) == 1


def test_uncertain_confidence_tightens_temperature_before_retrying() -> None:
    tool_call = {"name": "find_similar_decisions", "arguments": {}}
    llm = FakeLLMClient(
        responses=[
            LLMResponse(text="", tool_calls=[tool_call], raw=None),
            LLMResponse(text="", tool_calls=[tool_call], raw=None),
            LLMResponse(text="resolved", tool_calls=[], raw=None),
        ]
    )
    # threshold=0.65 (default), proceed defaults to threshold+0.15=0.80 -> 0.70 is "uncertain".
    tools = _registry(FakeTool(name="find_similar_decisions", description="d", confidence=0.70))
    agent = Agent(llm, tools)

    result = agent.run("evaluate borrower b3")

    assert result.escalated is False
    assert result.flags == [{"type": "output", "text": "resolved"}]
    assert [call["temperature"] for call in llm.calls] == [0.2, 0.1, 0.05]


def test_max_steps_bounds_a_runaway_tool_calling_loop() -> None:
    tool_call = {"name": "retrieve_ledger_history", "arguments": {}}
    llm = FakeLLMClient(responses=[LLMResponse(text="", tool_calls=[tool_call], raw=None)] * 10)
    tools = _registry(FakeTool(name="retrieve_ledger_history", description="d", confidence=0.95))
    agent = Agent(llm, tools)

    result = agent.run("evaluate borrower b4", max_steps=3)

    assert len(llm.calls) == 3
    assert result.escalated is False
    # Loop was cut off mid tool-calling, never reached a final no-tool-call response.
    assert all(flag["type"] != "output" for flag in result.flags)


def test_agent_run_never_carries_a_score_or_verdict_field() -> None:
    """CLEANROOM.md §3: a signal producer, never a credit decision."""
    llm = FakeLLMClient(responses=[LLMResponse(text="clean", tool_calls=[], raw=None)])
    agent = Agent(llm, ToolRegistry())

    result = agent.run("evaluate borrower b5")

    forbidden = {"score", "verdict", "decision", "approve", "deny", "approved", "denied"}
    for flag in result.flags:
        assert forbidden.isdisjoint(flag.keys())


def test_external_decision_graph_is_reused_and_chained() -> None:
    graph = DecisionGraph()
    connector_node = graph.record_decision("tool_read", {"connector": "ledger"})

    llm = FakeLLMClient(responses=[LLMResponse(text="ok", tool_calls=[], raw=None)])
    agent = Agent(llm, ToolRegistry())

    result = agent.run(
        "evaluate borrower b6",
        decision_graph=graph,
        caused_by=[connector_node.node_id],
    )

    node_ids = {node.node_id for node in graph.nodes()}
    assert connector_node.node_id in node_ids
    assert set(result.graph_refs) <= node_ids
    task_start = next(n for n in graph.nodes() if n.kind == "task_start")
    assert task_start.caused_by == [connector_node.node_id]
    # The run's audit_trail_id is the hash of the WHOLE shared graph, connector read included.
    assert result.audit_trail_id == graph.content_hash()
