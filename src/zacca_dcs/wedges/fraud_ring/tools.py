"""Agent-callable `Tool` wrapping fraud-ring/fan-out detection (Build Phase 6e —
closing the stated gap that the wedge tools weren't yet exposed on either external
adapter, docs/agentic-tool-platform-plan.md §4).

Operates on a BATCH of already-lender-supplied application/linkage-signal records (a
relationship graph across many applicants), not a single subject's raw retrieval — the
same shape `deployment/api/app.py`'s existing `/v1/wedges/fraud-ring/detect` REST
endpoint already takes. Consistent with that endpoint (and unlike the four informal-
source connector tools), this wrapper enforces no per-subject consent gate: the input
is relationship structure over data the lender already owns and supplied directly, not
a read from an external raw source needing DPA/ODPC consent — the same reasoning that
endpoint has followed since Build Phase 4, applied here rather than invented anew.

Signal, not verdict (CLEANROOM.md §3): the output is rings and fan-out groups — never
a fraud score or an approve/deny decision.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal


@dataclass
class FraudRingTool:
    name: str = "detect_fraud_ring"
    description: str = (
        "Detect shared-identifier fraud rings and fan-out patterns across a batch of "
        "loan applications and their linkage signals (device, SIM, M-Pesa reference, "
        "etc). Returns rings/fan-out groups, never a fraud score or a decision."
    )
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "applications": {"type": "array", "items": Application.model_json_schema()},
                "signals": {"type": "array", "items": LinkageSignal.model_json_schema()},
                "min_size": {"type": "integer", "default": 2, "description": "Minimum ring size to report."},
                "min_shared_types": {
                    "type": "integer",
                    "default": 1,
                    "description": "Minimum distinct signal types shared within a ring.",
                },
                "min_fanout_applicants": {
                    "type": "integer",
                    "default": 3,
                    "description": "Minimum distinct applicants sharing one identifier to count as a fan-out.",
                },
            },
            "required": ["applications", "signals"],
        }
    )

    def __call__(
        self,
        *,
        applications: list[dict[str, Any]],
        signals: list[dict[str, Any]],
        min_size: int = 2,
        min_shared_types: int = 1,
        min_fanout_applicants: int = 3,
    ) -> ToolResult:
        apps = [Application(**a) for a in applications]
        sigs = [LinkageSignal(**s) for s in signals]
        graph = FraudRingGraph()
        graph.ingest(apps, sigs)
        rings = graph.detect_rings(
            min_size=min_size, min_shared_types=min_shared_types, min_fanout_applicants=min_fanout_applicants
        )
        fanouts = graph.detect_fanouts(min_applicants=min_fanout_applicants)
        return ToolResult(
            payload={"rings": [asdict(r) for r in rings], "fanouts": [asdict(f) for f in fanouts]},
            # A deterministic graph computation over complete inputs — no ambiguity to
            # gate on, the same reasoning aetherius/tools.py's ContradictionTool uses.
            confidence=1.0,
            source="wedges.fraud_ring.graph",
            metadata={"n_applications": len(apps), "n_rings": len(rings), "n_fanouts": len(fanouts)},
        )
