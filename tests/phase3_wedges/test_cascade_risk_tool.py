"""Build Phase 6e — Tool wrapper around guarantor-cascade risk analysis
(docs/agentic-tool-platform-plan.md §4), closing the stated gap that the wedge tools
weren't yet exposed on either external adapter.
"""

from __future__ import annotations

from zacca_dcs.wedges.cascade_risk.tools import CascadeRiskTool


def _sample_batch() -> tuple[list[dict], list[dict], list[dict]]:
    members = [
        {"member_id": "M1", "join_date": "2026-01-01", "sub_group": "route-8", "savings_balance": 1_000},
        {"member_id": "M2", "join_date": "2026-01-01", "sub_group": "route-8", "savings_balance": 100},
        {"member_id": "M3", "join_date": "2026-01-01", "sub_group": "route-8", "savings_balance": 5_000},
    ]
    loans = [
        {"loan_id": "L1", "borrower_id": "M1", "amount": 800, "outstanding": 800, "status": "current"},
        {"loan_id": "L2", "borrower_id": "M2", "amount": 500, "outstanding": 500, "status": "current"},
    ]
    links = [
        {"loan_id": "L1", "guarantor_id": "M2", "guaranteed_amount": 800},
        {"loan_id": "L2", "guarantor_id": "M3", "guaranteed_amount": 500},
    ]
    return members, loans, links


def test_cascade_risk_tool_returns_capital_readiness_and_exposure() -> None:
    members, loans, links = _sample_batch()
    tool = CascadeRiskTool()
    result = tool(members=members, loans=loans, links=links)

    assert result.confidence == 1.0
    assert result.source == "wedges.cascade_risk.guarantor_graph"
    assert "capital_readiness" in result.payload
    assert result.payload["cascade"] is None  # no origin_member_id given


def test_cascade_risk_tool_simulates_a_default_when_origin_given() -> None:
    members, loans, links = _sample_batch()
    tool = CascadeRiskTool()
    result = tool(members=members, loans=loans, links=links, origin_member_id="M1")
    assert result.payload["cascade"] is not None
    assert result.metadata["origin_member_id"] == "M1"


def test_cascade_risk_tool_satisfies_the_tool_protocol() -> None:
    tool = CascadeRiskTool()
    assert tool.name == "analyze_cascade_risk"
    assert tool.description
    assert tool.parameters["type"] == "object"
    assert set(tool.parameters["required"]) == {"members", "loans", "links"}
