"""Build Phase 2 — decision-graph audit trail.

Covers the two disciplines the reference implementation failed: PII is redacted before it
lands in the audit trail, and the content chain is deterministic/hashable for anchoring.
"""

from __future__ import annotations

import pytest

from zacca_dcs.audit.decision_graph import DecisionGraph


def test_records_and_links_nodes() -> None:
    g = DecisionGraph()
    a = g.record_decision("tool_read", {"source": "ledger"})
    b = g.record_decision("flag", {"ring": "ring-001"}, caused_by=[a.node_id])

    assert a.node_id == "n0001" and b.node_id == "n0002"
    assert b.caused_by == ["n0001"]
    assert g.get("n0001") is a
    assert [n.node_id for n in g.nodes()] == ["n0001", "n0002"]


def test_pii_is_redacted_on_record() -> None:
    g = DecisionGraph()
    node = g.record_decision(
        "applicant",
        {"full_name": "Jane Otieno", "phone": "0722123456", "amount": 5000},
    )
    assert "Jane Otieno" not in str(node.payload)
    assert "0722123456" not in str(node.payload)
    assert node.payload["amount"] == 5000  # non-PII survives


def test_unknown_cause_is_rejected() -> None:
    g = DecisionGraph()
    with pytest.raises(ValueError):
        g.record_decision("flag", {}, caused_by=["n9999"])


def test_content_hash_is_deterministic_and_sensitive() -> None:
    def build() -> DecisionGraph:
        g = DecisionGraph()
        g.record_decision("a", {"x": 1})
        g.record_decision("b", {"y": 2})
        return g

    assert build().content_hash() == build().content_hash()  # reproducible (no wall clock)

    g = build()
    before = g.content_hash()
    g.record_decision("c", {"z": 3})
    assert g.content_hash() != before  # a new decision changes the anchorable hash
