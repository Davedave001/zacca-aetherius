"""Phase 1 — the enforced read-only connector path.

The point: a connector CANNOT read data without passing the consent gate, and every read
that happens is logged to the audit trail as redacted provenance (not the borrower data).
A fake connector stands in for a real data source so the enforcement is testable now.
"""

from __future__ import annotations

import pytest

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.consent import ConsentError, ConsentRecord
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector


class _FakeConnector(ReadOnlyConnector):
    name = "fake"
    description = "test connector"
    data_category = "mpesa"

    def __init__(self) -> None:
        self.fetched = False

    def _fetch(self, **query):
        self.fetched = True
        return ToolResult(
            payload={"inflow": 1000}, confidence=0.9, source="fake-source", metadata={"rows": 12}
        )


def _consent(**overrides) -> ConsentRecord:
    base = dict(
        subject_pseudo_id="b1", lawful_basis="consent", scope=["mpesa"], granted=True
    )
    base.update(overrides)
    return ConsentRecord(**base)


def test_missing_consent_blocks_the_fetch() -> None:
    c = _FakeConnector()
    with pytest.raises(ConsentError):
        c.retrieve(consent=None)
    assert c.fetched is False  # the data source was never touched


def test_out_of_scope_consent_blocks_the_fetch() -> None:
    c = _FakeConnector()
    with pytest.raises(ConsentError):
        c.retrieve(consent=_consent(scope=["ledger"]))  # consented ledger, asked for mpesa
    assert c.fetched is False


def test_valid_consent_fetches_and_audits() -> None:
    c = _FakeConnector()
    graph = DecisionGraph()
    result = c.retrieve(consent=_consent(), decision_graph=graph)

    assert c.fetched is True
    assert result.payload == {"inflow": 1000} and result.confidence == 0.9

    (node,) = graph.nodes()
    assert node.kind == "tool_read"
    assert node.payload["connector"] == "fake"
    assert node.payload["data_category"] == "mpesa"


def test_audit_records_provenance_not_borrower_data() -> None:
    c = _FakeConnector()
    graph = DecisionGraph()
    c.retrieve(consent=_consent(), decision_graph=graph)
    # the retrieved cash-flow must NOT land in the audit trail
    assert "inflow" not in str(graph.nodes()[0].payload)
