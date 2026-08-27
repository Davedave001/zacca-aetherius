"""`query_credit_bureau` — a Phase 1 read-only connector (RAG rails doc §2).

Reads a licensed CRB report the lender already pulls. Positioning gate: the DCS sits
*adjacent to* the bureaus, never replacing them (docs/regulatory-checkpoints.md, CRB).
We consume bureau data as one signal among several; we do not issue bureau reports.
"""

from __future__ import annotations

from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector


class CreditBureauConnector(ReadOnlyConnector):
    name = "query_credit_bureau"
    description = (
        "Read a licensed CRB report already obtained by the lender "
        "(adjacent to, not replacing, the bureau)."
    )
    data_category = "bureau"

    def __init__(self, reports: dict[str, dict[str, Any]]) -> None:
        """`reports` holds CRB reports the lender already pulled, keyed by borrower id:

            {"<borrower_id>": {"score_band": "...", "open_facilities": int,
                                "delinquent_facilities": int, "as_of": "..."}}

        We parse the lender-supplied report as-is — we never recompute or issue a bureau
        score ourselves (CLEANROOM.md §3: signal, not verdict).
        """
        self._reports = reports

    def _fetch(self, *, borrower_id: str) -> ToolResult:
        report = self._reports.get(borrower_id)
        if report is None:
            return ToolResult(
                payload={"borrower_id": borrower_id},
                confidence=0.0,
                source="crb_report",
                metadata={"found": False},
            )
        return ToolResult(
            payload={"borrower_id": borrower_id, **report},
            confidence=1.0,
            source="crb_report",
            metadata={"found": True, "as_of": report.get("as_of")},
        )
