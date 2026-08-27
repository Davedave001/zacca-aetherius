"""`retrieve_ledger_history` — a Phase 1 read-only connector (RAG rails doc §2).

Retrieves a borrower/SME's ledger + till/paybill history from the lender's exported
data. One of the DCS's first callable tools; the pilot runs on this.
"""

from __future__ import annotations

from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector


class LedgerHistoryConnector(ReadOnlyConnector):
    name = "retrieve_ledger_history"
    description = "Retrieve ledger / till / paybill cash-flow history for a borrower or SME."
    data_category = "ledger"

    def __init__(self, records: dict[str, dict[str, Any]]) -> None:
        """`records` is the lender's exported ledger data, keyed by borrower/SME id:

            {"<borrower_id>": {"entries": [
                {"date": "...", "direction": "in" | "out", "amount": float, "counterparty": "..."},
                ...
            ]}}

        This connector normalizes and summarizes what's handed to it — it does not reach
        out to any live system (read-only-connector tier, RAG rails doc §3.1).
        """
        self._records = records

    def _fetch(self, *, borrower_id: str) -> ToolResult:
        record = self._records.get(borrower_id)
        if record is None:
            return ToolResult(
                payload={"borrower_id": borrower_id, "entries": []},
                confidence=0.0,
                source="ledger_export",
                metadata={"found": False},
            )

        entries = record.get("entries", [])
        inflow = sum(e["amount"] for e in entries if e.get("direction") == "in")
        outflow = sum(e["amount"] for e in entries if e.get("direction") == "out")
        return ToolResult(
            payload={
                "borrower_id": borrower_id,
                "entries": entries,
                "total_inflow": inflow,
                "total_outflow": outflow,
                "net_cash_flow": inflow - outflow,
            },
            # Thin history is a genuine signal-quality problem, not a system error — let
            # the standard confidence gate (core.escalation) route it to human review.
            confidence=1.0 if entries else 0.3,
            source="ledger_export",
            metadata={"found": True, "n_entries": len(entries)},
        )
