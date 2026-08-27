"""Build Phase 1 — the ledger / bureau / M-Pesa connectors' `_fetch` normalization.

Enforcement of consent + audit is already covered generically in
`test_connector_base.py`; these tests cover what each connector actually does with the
lender's exported data once a read is permitted.
"""

from __future__ import annotations

from zacca_dcs.governance.consent import ConsentRecord
from zacca_dcs.retrieval.connectors.bureau import CreditBureauConnector
from zacca_dcs.retrieval.connectors.ledger import LedgerHistoryConnector
from zacca_dcs.retrieval.connectors.mpesa import MpesaHistoryConnector


def _consent(category: str) -> ConsentRecord:
    return ConsentRecord(
        subject_pseudo_id="b1", lawful_basis="consent", scope=[category], granted=True
    )


# ── ledger ────────────────────────────────────────────────────────────────────────────


def test_ledger_connector_computes_net_cash_flow() -> None:
    connector = LedgerHistoryConnector(
        records={
            "b1": {
                "entries": [
                    {"date": "2026-01-01", "direction": "in", "amount": 5000, "counterparty": "till-1"},
                    {"date": "2026-01-02", "direction": "out", "amount": 2000, "counterparty": "till-2"},
                ]
            }
        }
    )
    result = connector.retrieve(consent=_consent("ledger"), borrower_id="b1")
    assert result.payload["total_inflow"] == 5000
    assert result.payload["total_outflow"] == 2000
    assert result.payload["net_cash_flow"] == 3000
    assert result.confidence == 1.0


def test_ledger_connector_unknown_borrower_is_low_confidence_not_an_error() -> None:
    connector = LedgerHistoryConnector(records={})
    result = connector.retrieve(consent=_consent("ledger"), borrower_id="unknown")
    assert result.payload["entries"] == []
    assert result.confidence == 0.0
    assert result.metadata["found"] is False


def test_ledger_connector_empty_history_gets_partial_not_zero_confidence() -> None:
    connector = LedgerHistoryConnector(records={"b1": {"entries": []}})
    result = connector.retrieve(consent=_consent("ledger"), borrower_id="b1")
    assert result.metadata["found"] is True
    assert result.confidence == 0.3


# ── bureau ────────────────────────────────────────────────────────────────────────────


def test_bureau_connector_passes_through_the_lenders_report_unmodified() -> None:
    connector = CreditBureauConnector(
        reports={"b1": {"score_band": "B", "open_facilities": 2, "delinquent_facilities": 0, "as_of": "2026-08-01"}}
    )
    result = connector.retrieve(consent=_consent("bureau"), borrower_id="b1")
    assert result.payload["score_band"] == "B"
    assert result.confidence == 1.0
    assert result.metadata["as_of"] == "2026-08-01"


def test_bureau_connector_never_invents_fields_the_lender_did_not_supply() -> None:
    # It only ever forwards whatever the lender-supplied report already contains — a
    # report with no score band in it stays that way; nothing gets computed here.
    connector = CreditBureauConnector(reports={"b1": {"open_facilities": 1}})
    result = connector.retrieve(consent=_consent("bureau"), borrower_id="b1")
    assert "score_band" not in result.payload


def test_bureau_connector_missing_report_is_zero_confidence() -> None:
    connector = CreditBureauConnector(reports={})
    result = connector.retrieve(consent=_consent("bureau"), borrower_id="unknown")
    assert result.confidence == 0.0
    assert result.metadata["found"] is False


# ── mpesa ─────────────────────────────────────────────────────────────────────────────


def test_mpesa_connector_pseudonymises_counterparties_deterministically() -> None:
    connector = MpesaHistoryConnector(
        transactions={
            "b1": [
                {"date": "2026-01-01", "direction": "in", "amount": 500, "counterparty": "254712345678"},
                {"date": "2026-01-02", "direction": "in", "amount": 300, "counterparty": "254712345678"},
            ]
        }
    )
    result = connector.retrieve(consent=_consent("mpesa"), borrower_id="b1")
    tokens = {txn["counterparty"] for txn in result.payload["transactions"]}
    assert len(tokens) == 1  # same raw number -> same pseudonym every time
    token = tokens.pop()
    assert token.startswith("cp_")
    assert "254712345678" not in token
    assert "254712345678" not in str(result.payload)


def test_mpesa_connector_no_transactions_is_zero_confidence() -> None:
    connector = MpesaHistoryConnector(transactions={})
    result = connector.retrieve(consent=_consent("mpesa"), borrower_id="unknown")
    assert result.confidence == 0.0
    assert result.payload["n_transactions"] == 0
