"""W3C PROV-O export of the decision graph (Build Phase 2).

Renders a DecisionGraph as PROV-O (entities / activities / agents) so the audit trail is
portable and standards-based for regulators and DFI due diligence — the one-pager's
"causally traceable and exportable (W3C PROV-O)" defensibility claim, made real.
"""

from __future__ import annotations

from typing import Any

from zacca_dcs.audit.decision_graph import DecisionGraph

_PROV_CONTEXT = {
    "prov": "http://www.w3.org/ns/prov#",
    "zacca": "https://zacca.ai/ns/dcs#",
}
_AGENT_ID = "zacca:agent/zacca-dcs"


def to_prov_o(graph: DecisionGraph) -> dict[str, Any]:
    """Serialize a decision graph to a PROV-O JSON-LD document.

    Each `DecisionNode` becomes a `prov:Activity` — it represents something the agent
    DID (a tool read, an escalation, an output), not a static fact, so Activity is the
    right PROV-O class rather than Entity. A `caused_by` edge becomes `prov:wasInformedBy`,
    PROV-O's relation for one activity being causally informed by another. Every activity
    is `prov:wasAssociatedWith` a single `zacca-dcs` Agent.

    Node payloads are already PII-redacted on write (`DecisionGraph.record_decision`), so
    they're safe to embed here verbatim — this function does no redaction of its own.
    """
    entries: list[dict[str, Any]] = [{"@id": _AGENT_ID, "@type": "prov:Agent"}]

    for node in graph.nodes():
        entry: dict[str, Any] = {
            "@id": f"zacca:activity/{node.node_id}",
            "@type": "prov:Activity",
            "zacca:kind": node.kind,
            "prov:startedAtTime": node.created_at.isoformat(),
            "prov:wasAssociatedWith": {"@id": _AGENT_ID},
            "zacca:payload": node.payload,
        }
        if node.caused_by:
            entry["prov:wasInformedBy"] = [
                {"@id": f"zacca:activity/{cause_id}"} for cause_id in node.caused_by
            ]
        entries.append(entry)

    return {
        "@context": _PROV_CONTEXT,
        # Ties this export back to the exact content Phase 2's Hedera anchor (audit.anchor)
        # commits to — the same value, so a reviewer can match export to on-chain proof.
        "zacca:contentHash": graph.content_hash(),
        "@graph": entries,
    }
