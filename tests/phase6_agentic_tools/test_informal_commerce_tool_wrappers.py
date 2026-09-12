"""Build Phase 6e — Tool wrappers around the informal-commerce analytics
(docs/agentic-tool-platform-plan.md §4).

Verifies each wrapper actually satisfies the `core.tools.Tool` protocol (name,
description, `parameters` JSON Schema, `__call__(**kwargs) -> ToolResult`) and that its
JSON-safe wire format (ISO date strings, dict rows) round-trips to the same result the
underlying function produces for equivalent native-typed input.
"""

from __future__ import annotations

from datetime import date

from zacca_dcs.core.tools import Tool, ToolRegistry, ToolResult
from zacca_dcs.informal_commerce.concentration import compute_customer_concentration
from zacca_dcs.informal_commerce.inventory import compute_restock_activity
from zacca_dcs.informal_commerce.tools import (
    CustomerConcentrationTool,
    RestockActivityTool,
    SalesVelocityTool,
)
from zacca_dcs.informal_commerce.velocity import compute_sales_velocity


def test_sales_velocity_tool_matches_the_underlying_function() -> None:
    tool = SalesVelocityTool()
    transactions = [{"date": "2026-08-01", "amount": 100.0}, {"date": "2026-08-10", "amount": 200.0}]
    result = tool(transactions=transactions, as_of="2026-08-10")
    expected = compute_sales_velocity([(date(2026, 8, 1), 100.0), (date(2026, 8, 10), 200.0)], as_of=date(2026, 8, 10))

    assert isinstance(result, ToolResult)
    assert result.payload == {
        "transaction_count": expected.transaction_count,
        "revenue_total": expected.revenue_total,
        "span_days": expected.span_days,
        "transactions_per_day": expected.transactions_per_day,
        "revenue_per_day": expected.revenue_per_day,
        "days_since_last_sale": expected.days_since_last_sale,
    }
    assert result.confidence == 1.0
    assert result.source == "informal_commerce.velocity"


def test_sales_velocity_tool_zero_confidence_on_no_transactions() -> None:
    tool = SalesVelocityTool()
    result = tool(transactions=[], as_of="2026-08-10")
    assert result.confidence == 0.0
    assert result.payload["transaction_count"] == 0


def test_restock_activity_tool_matches_the_underlying_function() -> None:
    tool = RestockActivityTool()
    restocks = [{"date": "2026-08-01", "amount": 1000.0}, {"date": "2026-08-11", "amount": 1000.0}]
    result = tool(restock_transactions=restocks, sales_revenue_total=5000.0, as_of="2026-08-11")
    expected = compute_restock_activity(
        [(date(2026, 8, 1), 1000.0), (date(2026, 8, 11), 1000.0)], sales_revenue_total=5000.0, as_of=date(2026, 8, 11)
    )
    assert result.payload["restock_count"] == expected.restock_count
    assert result.payload["sales_to_restock_ratio"] == expected.sales_to_restock_ratio
    assert result.source == "informal_commerce.inventory"


def test_customer_concentration_tool_matches_the_underlying_function() -> None:
    tool = CustomerConcentrationTool()
    transactions = [{"customer_id": "A", "amount": 600.0}, {"customer_id": "B", "amount": 400.0}]
    result = tool(transactions=transactions)
    expected = compute_customer_concentration([("A", 600.0), ("B", 400.0)])
    assert result.payload["herfindahl_index"] == expected.herfindahl_index
    assert result.payload["distinct_customers"] == expected.distinct_customers
    assert result.source == "informal_commerce.concentration"


def test_all_three_wrappers_satisfy_the_tool_protocol_and_register() -> None:
    """A real cross-check, not just isinstance duck-typing: register each wrapper into
    a live ToolRegistry (the same registry core.agent.Agent consumes) and confirm its
    JSON tool-spec — the shape an MCP/OpenAI-style adapter would advertise — is well
    formed."""
    registry = ToolRegistry()
    tools: list[Tool] = [SalesVelocityTool(), RestockActivityTool(), CustomerConcentrationTool()]
    for tool in tools:
        registry.register(tool)

    specs = registry.specs()
    assert len(specs) == 3
    for spec in specs:
        assert spec["type"] == "function"
        fn_spec = spec["function"]
        assert fn_spec["name"]
        assert fn_spec["description"]
        assert fn_spec["parameters"]["type"] == "object"
        assert fn_spec["parameters"]["required"]  # every wrapper declares required args

    assert registry.get("compute_sales_velocity")(transactions=[], as_of="2026-01-01").source == (
        "informal_commerce.velocity"
    )
