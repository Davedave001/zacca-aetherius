"""Build Phase 2 — W3C PROV-O export of the decision graph.

The one-pager's defensibility claim ("every decision is causally traceable and
exportable (W3C PROV-O)") is only real if this actually produces valid-shaped PROV-O
and never leaks unredacted payload content.
"""

from __future__ import annotations

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.audit.prov_export import to_prov_o


def _by_id(doc: dict, node_id: str) -> dict:
    return next(e for e in doc["@graph"] if e["@id"] == f"zacca:activity/{node_id}")


def test_every_node_becomes_a_prov_activity() -> None:
    graph = DecisionGraph()
    a = graph.record_decision("tool_read", {"source": "ledger"})
    b = graph.record_decision("flag", {"ring": "ring-001"}, caused_by=[a.node_id])

    doc = to_prov_o(graph)

    activities = [e for e in doc["@graph"] if e.get("@type") == "prov:Activity"]
    assert {e["@id"] for e in activities} == {f"zacca:activity/{a.node_id}", f"zacca:activity/{b.node_id}"}


def test_causal_link_becomes_was_informed_by() -> None:
    graph = DecisionGraph()
    a = graph.record_decision("tool_read", {"source": "ledger"})
    b = graph.record_decision("flag", {"ring": "ring-001"}, caused_by=[a.node_id])

    doc = to_prov_o(graph)

    entry_b = _by_id(doc, b.node_id)
    assert entry_b["prov:wasInformedBy"] == [{"@id": f"zacca:activity/{a.node_id}"}]
    entry_a = _by_id(doc, a.node_id)
    assert "prov:wasInformedBy" not in entry_a  # root node has no cause


def test_every_activity_is_associated_with_the_zacca_agent() -> None:
    graph = DecisionGraph()
    graph.record_decision("tool_read", {"source": "ledger"})

    doc = to_prov_o(graph)

    assert {"@id": "zacca:agent/zacca-dcs", "@type": "prov:Agent"} in doc["@graph"]
    [activity] = [e for e in doc["@graph"] if e.get("@type") == "prov:Activity"]
    assert activity["prov:wasAssociatedWith"] == {"@id": "zacca:agent/zacca-dcs"}


def test_content_hash_matches_the_graphs_own_hash() -> None:
    graph = DecisionGraph()
    graph.record_decision("tool_read", {"source": "ledger"})

    doc = to_prov_o(graph)

    assert doc["zacca:contentHash"] == graph.content_hash()


def test_export_never_leaks_unredacted_pii() -> None:
    graph = DecisionGraph()
    graph.record_decision("applicant", {"full_name": "Jane Otieno", "phone": "0722123456"})

    doc = to_prov_o(graph)

    assert "Jane Otieno" not in str(doc)
    assert "0722123456" not in str(doc)


def test_empty_graph_exports_with_only_the_agent() -> None:
    doc = to_prov_o(DecisionGraph())
    assert doc["@graph"] == [{"@id": "zacca:agent/zacca-dcs", "@type": "prov:Agent"}]
