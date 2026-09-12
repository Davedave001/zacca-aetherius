"""Agent-callable `Tool` wrappers for the Informal Commerce Signal analytics
(Build Phase 6e, docs/agentic-tool-platform-plan.md §4).

`velocity.py`/`inventory.py`/`concentration.py` are plain functions over already-parsed
`(date, amount)`/`(customer_id, amount)` pairs — they never touch a raw data source, so
they carry no consent concern of their own (the informal-source connectors that DO
retrieve raw records already enforce consent in `retrieval.connectors.base`). These
wrappers exist only to give each analytics function a `core.tools.Tool`-shaped
interface with a JSON-over-the-wire-safe signature (dates as ISO strings, since a
wire call can't carry a `datetime.date` object; rows as dicts, not tuples, so the JSON
Schema in `parameters` is unambiguous to an external caller) — the same reason
`aetherius/tools.py` wraps the Aetherius engine's own functions as `Tool`s. An
external caller (an MCP or OpenAI-style function-calling adapter, Build Phase 6e)
reaches these the same way the internal agent loop (`core.agent.Agent`) does, through
one `ToolRegistry`.

Signal, not verdict (CLEANROOM.md §3): every `ToolResult` below carries the same
descriptive statistic the underlying function already returns — never a score, a PD,
or an approve/deny signal.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.informal_commerce.concentration import compute_customer_concentration
from zacca_dcs.informal_commerce.inventory import compute_restock_activity
from zacca_dcs.informal_commerce.velocity import compute_sales_velocity


def _date_amount_rows(rows: list[dict[str, Any]]) -> list[tuple[date, float]]:
    return [(date.fromisoformat(str(r["date"])), float(r["amount"])) for r in rows]


_DATE_AMOUNT_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "date": {"type": "string", "format": "date", "description": "ISO 8601, e.g. 2026-08-15"},
        "amount": {"type": "number"},
    },
    "required": ["date", "amount"],
}


@dataclass
class SalesVelocityTool:
    """Wraps `informal_commerce.velocity.compute_sales_velocity`."""

    name: str = "compute_sales_velocity"
    description: str = (
        "Compute sales cadence and revenue from a list of dated, income-classified "
        "transactions (a WhatsApp export, a handwritten ledger's income lines, or an "
        "invoice's line items) — transactions/day, revenue trend, days since the last "
        "sale. Never a credit score."
    )
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "transactions": {"type": "array", "items": _DATE_AMOUNT_ITEM_SCHEMA},
                "as_of": {"type": "string", "format": "date", "description": "ISO 8601 — never wall-clock 'today'"},
            },
            "required": ["transactions", "as_of"],
        }
    )

    def __call__(self, *, transactions: list[dict[str, Any]], as_of: str) -> ToolResult:
        rows = _date_amount_rows(transactions)
        result = compute_sales_velocity(rows, as_of=date.fromisoformat(as_of))
        return ToolResult(
            payload=asdict(result),
            # Same binary "anything observed at all" confidence whatsapp_export.py's
            # connector uses — no fabricated precision about a deterministic computation.
            confidence=1.0 if rows else 0.0,
            source="informal_commerce.velocity",
            metadata={"transaction_count": len(rows)},
        )


@dataclass
class RestockActivityTool:
    """Wraps `informal_commerce.inventory.compute_restock_activity`."""

    name: str = "compute_restock_activity"
    description: str = (
        "Compute restock cadence and a labelled sales-to-restock-spend PROXY (not a "
        "textbook inventory-turnover ratio) from expense/purchase-classified "
        "transactions plus same-period sales revenue."
    )
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "restock_transactions": {"type": "array", "items": _DATE_AMOUNT_ITEM_SCHEMA},
                "sales_revenue_total": {
                    "type": "number",
                    "description": "Same-period sales revenue, e.g. from compute_sales_velocity's revenue_total",
                },
                "as_of": {"type": "string", "format": "date", "description": "ISO 8601 — never wall-clock 'today'"},
            },
            "required": ["restock_transactions", "sales_revenue_total", "as_of"],
        }
    )

    def __call__(
        self, *, restock_transactions: list[dict[str, Any]], sales_revenue_total: float, as_of: str
    ) -> ToolResult:
        rows = _date_amount_rows(restock_transactions)
        result = compute_restock_activity(rows, sales_revenue_total=sales_revenue_total, as_of=date.fromisoformat(as_of))
        return ToolResult(
            payload=asdict(result),
            confidence=1.0 if rows else 0.0,
            source="informal_commerce.inventory",
            metadata={"restock_count": len(rows)},
        )


@dataclass
class CustomerConcentrationTool:
    """Wraps `informal_commerce.concentration.compute_customer_concentration`."""

    name: str = "compute_customer_concentration"
    description: str = (
        "Compute repeat-customer rate and Herfindahl-Hirschman revenue concentration "
        "from a list of (customer_id, amount) transactions — customer_id must already "
        "be a pseudonymous token, e.g. a redacted sender name. A fragility signal, "
        "never a credit score."
    )
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "transactions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"customer_id": {"type": "string"}, "amount": {"type": "number"}},
                        "required": ["customer_id", "amount"],
                    },
                }
            },
            "required": ["transactions"],
        }
    )

    def __call__(self, *, transactions: list[dict[str, Any]]) -> ToolResult:
        rows = [(str(r["customer_id"]), float(r["amount"])) for r in transactions]
        result = compute_customer_concentration(rows)
        return ToolResult(
            payload=asdict(result),
            confidence=1.0 if rows else 0.0,
            source="informal_commerce.concentration",
            metadata={"distinct_customers": result.distinct_customers},
        )
