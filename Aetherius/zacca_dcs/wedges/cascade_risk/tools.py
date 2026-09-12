"""Agent-callable `Tool` wrapping guarantor-cascade risk analysis (Build Phase 6e —
closing the stated gap that the wedge tools weren't yet exposed on either external
adapter, docs/agentic-tool-platform-plan.md §4).

Operates on a BATCH of already-lender-supplied member/loan/guarantor-link records (a
SACCO/chama's own guarantor graph), not a single subject's raw retrieval — the same
shape `deployment/api/app.py`'s existing `/v1/wedges/cascade-risk/analyze` REST
endpoint already takes, and for the same reason that endpoint enforces no per-subject
consent gate: the group hands over its own relationship graph directly (see
`wedges/cascade_risk/schema.py`'s own module docstring), not a read from an external
raw source needing DPA/ODPC consent.

Signal, not verdict (CLEANROOM.md §3): the output is capital readiness, over-exposed
members, single points of failure, and (if an origin member is given) a default-cascade
simulation — never a decision about any specific loan.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.wedges.cascade_risk.cascade_sim import (
    capital_readiness,
    most_fragile,
    simulate_default,
)
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, Member


@dataclass
class CascadeRiskTool:
    name: str = "analyze_cascade_risk"
    description: str = (
        "Analyze guarantor-cascade exposure across a batch of SACCO/chama members, "
        "loans, and guarantor links. Returns capital readiness, over-exposed members, "
        "single points of failure, and (with an origin member) a default-cascade "
        "simulation — never a decision."
    )
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "members": {"type": "array", "items": Member.model_json_schema()},
                "loans": {"type": "array", "items": Loan.model_json_schema()},
                "links": {"type": "array", "items": GuarantorLink.model_json_schema()},
                "origin_member_id": {
                    "type": "string",
                    "description": "If given, also simulate this member's default cascading through their guarantors.",
                },
                "top_k_fragile": {"type": "integer", "default": 5},
            },
            "required": ["members", "loans", "links"],
        }
    )

    def __call__(
        self,
        *,
        members: list[dict[str, Any]],
        loans: list[dict[str, Any]],
        links: list[dict[str, Any]],
        origin_member_id: str | None = None,
        top_k_fragile: int = 5,
    ) -> ToolResult:
        graph = GuarantorGraph()
        graph.build([Member(**m) for m in members], [Loan(**l) for l in loans], [GuarantorLink(**g) for g in links])

        cascade = asdict(simulate_default(graph, origin_member_id)) if origin_member_id is not None else None

        return ToolResult(
            payload={
                "capital_readiness": asdict(capital_readiness(graph)),
                "over_exposed": [asdict(e) for e in graph.over_exposed()],
                "single_points_of_failure": [asdict(e) for e in graph.single_points_of_failure()],
                "most_fragile": [asdict(r) for r in most_fragile(graph, top_k=top_k_fragile)],
                "cascade": cascade,
            },
            confidence=1.0,
            source="wedges.cascade_risk.guarantor_graph",
            metadata={"n_members": len(members), "n_loans": len(loans), "origin_member_id": origin_member_id},
        )
