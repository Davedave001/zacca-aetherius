"""Agentic tool-calling loop (Build Phase 0 — the skeleton everything nests on).

Reference prototype: the Team1 Kenya Mini Hack two-tool agent against the Avalanche MCP
server — swap the docs tool for a real retrieval tool (Phase 1) and the skeleton
transfers directly (plan §5, Build Phase 0).

The loop: receive a task → let the model plan tool calls → execute tools via the
registry → gate on confidence (core.escalation) → record every step to the audit graph
(Phase 2) → return flags/graphs/pointers, NEVER a decision (CLEANROOM.md §3).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.config import get_settings
from zacca_dcs.core.escalation import EscalationAction, evaluate
from zacca_dcs.core.llm import LLMClient
from zacca_dcs.core.tools import ToolRegistry


@dataclass
class AgentRun:
    """Result of one agent invocation. Outputs are signal, not verdict."""

    flags: list[dict[str, Any]] = field(default_factory=list)
    graph_refs: list[str] = field(default_factory=list)
    escalated: bool = False
    audit_trail_id: str | None = None       # link into the Phase 2 decision graph


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        *,
        escalation_threshold: float | None = None,
    ) -> None:
        self._llm = llm
        self._tools = tools
        self._escalation_threshold = escalation_threshold

    def run(
        self,
        task: str,
        *,
        max_steps: int = 8,
        decision_graph: DecisionGraph | None = None,
        caused_by: list[str] | None = None,
    ) -> AgentRun:
        """Execute the tool-calling loop for one underwriting-support task.

        A caller may pass an existing `decision_graph` (plus `caused_by`, e.g. the node id
        of a connector read that already happened) so this run's nodes causally chain onto
        prior work in the same audit trail; otherwise a fresh graph is opened for this run
        and its content hash becomes `audit_trail_id`.
        """
        threshold = self._escalation_threshold
        if threshold is None:
            threshold = get_settings().confidence_escalation_threshold

        graph = decision_graph if decision_graph is not None else DecisionGraph()
        task_node = graph.record_decision("task_start", {"task": task}, caused_by=caused_by)

        messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
        flags: list[dict[str, Any]] = []
        graph_refs: list[str] = [task_node.node_id]
        escalated = False
        caused_by = [task_node.node_id]
        temperature = 0.2

        for _ in range(max_steps):
            response = self._llm.complete(messages, tools=self._tools.specs(), temperature=temperature)

            if not response.tool_calls:
                if response.text:
                    final_node = graph.record_decision(
                        "agent_output", {"text": response.text}, caused_by=caused_by
                    )
                    graph_refs.append(final_node.node_id)
                    flags.append({"type": "output", "text": response.text})
                break

            messages.append(
                {
                    "role": "assistant",
                    "content": response.text,
                    "tool_calls": response.tool_calls,
                }
            )

            stop_run = False
            for call in response.tool_calls:
                tool_name = call["name"]
                arguments = call.get("arguments") or {}
                tool = self._tools.get(tool_name)
                result = tool(**arguments)

                tool_node = graph.record_decision(
                    "tool_call",
                    {
                        "tool": tool_name,
                        "arguments": arguments,
                        "source": result.source,
                        "confidence": result.confidence,
                    },
                    caused_by=caused_by,
                )
                graph_refs.append(tool_node.node_id)

                decision = evaluate(result.confidence, threshold=threshold)
                escalation_node = graph.record_decision(
                    "escalation",
                    {
                        "action": decision.action.value,
                        "confidence": decision.confidence,
                        "reason": decision.reason,
                    },
                    caused_by=[tool_node.node_id],
                )
                graph_refs.append(escalation_node.node_id)
                caused_by = [escalation_node.node_id]

                messages.append(
                    {
                        "role": "tool",
                        "name": tool_name,
                        "content": json.dumps(result.payload, default=str),
                    }
                )

                if decision.action is EscalationAction.HUMAN_REVIEW:
                    escalated = True
                    flags.append(
                        {
                            "type": "escalation",
                            "tool": tool_name,
                            "confidence": decision.confidence,
                            "reason": decision.reason,
                        }
                    )
                    stop_run = True
                elif decision.action is EscalationAction.TIGHTEN:
                    # Uncertain, not yet escalation-worthy: retry stricter rather than
                    # push forward on shaky signal (plan §2 row 2 / core.escalation).
                    temperature = max(0.0, temperature * 0.5)

            if stop_run:
                break

        return AgentRun(
            flags=flags,
            graph_refs=graph_refs,
            escalated=escalated,
            audit_trail_id=graph.content_hash(),
        )
