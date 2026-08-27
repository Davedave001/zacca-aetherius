"""`retrieve_mpesa_history` — a Phase 1 read-only connector (RAG rails doc §2).

Consented M-Pesa / mobile-money transaction history. Feeds cash-flow regularity,
counterparty structure (Phase 3 graphs), and stated-vs-observed contradiction (3c).

Governance: consented, first-party only. No contact-list scraping — ever
(docs/regulatory-checkpoints.md, DPA/ODPC).
"""

from __future__ import annotations

import hashlib
from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector


def _pseudonymise(identifier: str) -> str:
    """Stable, one-way pseudonym for a counterparty phone/till number.

    Same identifier always maps to the same token (so counterparty-structure graphs in
    Phase 3 still work), but the token doesn't reveal the underlying number — this is
    what "pseudonymise counterparties" means here, not encryption (not reversible).
    """
    return "cp_" + hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:12]


class MpesaHistoryConnector(ReadOnlyConnector):
    name = "retrieve_mpesa_history"
    description = "Retrieve consented M-Pesa transaction history (cadence, counterparties)."
    data_category = "mpesa"

    def __init__(self, transactions: dict[str, list[dict[str, Any]]]) -> None:
        """`transactions` is the consented, lender-exported M-Pesa history, keyed by
        borrower id: {"<borrower_id>": [{"date": "...", "direction": "in"|"out",
        "amount": float, "counterparty": "<phone/till>"}, ...]}.
        """
        self._transactions = transactions

    def _fetch(self, *, borrower_id: str) -> ToolResult:
        transactions = self._transactions.get(borrower_id, [])
        pseudonymised = [
            {**txn, "counterparty": _pseudonymise(txn["counterparty"])}
            if "counterparty" in txn
            else dict(txn)
            for txn in transactions
        ]
        return ToolResult(
            payload={
                "borrower_id": borrower_id,
                "transactions": pseudonymised,
                "n_transactions": len(pseudonymised),
            },
            confidence=1.0 if transactions else 0.0,
            source="mpesa_export",
            metadata={"found": bool(transactions)},
        )
