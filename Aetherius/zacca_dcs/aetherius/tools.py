"""Expose the Aetherius engine to the agent as tools (registered in core.tools).

Each tool wraps the engine with the two disciplines that always apply, licensed or not:
  - CONSENT gate (governance.consent) before any borrower data is touched
  - VERIFY (CLEANROOM.md §2): validate the engine's output; never pass a raw signature or
    analogy through as a decision. Output is a flag/graph, escalation feeds a human.

These tools power wedge 3a (fraud-ring), the loan-hopping back-test (re-identification),
and wedge 3c (contradiction).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from zacca_dcs.aetherius.adapter import AetheriusEngine
from zacca_dcs.aetherius.signatures import TopologicalSignature
from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.consent import ConsentRecord, require_consent
from zacca_dcs.wedges.contradiction.detector import detect as detect_contradiction
from zacca_dcs.wedges.contradiction.schema import ObservedBehavior, StatedApplication


@dataclass
class SignatureTool:
    """Tool: compute a behavioural structural signature for one subject's relationship
    graph (the re-identification substrate for wedge 3a and the loan-hopping back-test).

    Expects `edges: list[[a, b], ...]` and optional `nodes: list[str]` kwargs — the same
    shape `AetheriusEngine.compute_signature` accepts.
    """

    engine: AetheriusEngine
    consent: ConsentRecord | None
    data_category: str = "relationship_graph"
    name: str = "compute_behavioural_signature"
    description: str = (
        "Compute a structural (Weisfeiler-Lehman) behavioural signature over a "
        "relationship graph, for re-identification matching."
    )

    def __call__(self, **kwargs: Any) -> ToolResult:
        require_consent(self.consent, data_category=self.data_category)
        signature = self.engine.compute_signature(kwargs)
        # VERIFY, don't assume (CLEANROOM.md §2): a signature over an empty graph carries
        # no structural signal — surface that as low confidence rather than pass it on.
        confidence = 1.0 if signature.dim > 0 else 0.0
        return ToolResult(
            payload={
                "gm_hash": signature.gm_hash,
                "dim": signature.dim,
                "betti": list(signature.betti),
                "meta": signature.meta,
            },
            confidence=confidence,
            source="aetherius_engine.compute_signature",
        )


@dataclass
class AnalogyTool:
    """Tool: match a signature against the crystallized credit-domain memory library —
    the re-identification lookup (a same-shape subject recalled under different labels)."""

    engine: AetheriusEngine
    consent: ConsentRecord | None
    data_category: str = "relationship_graph"
    name: str = "find_behavioural_analogy"
    description: str = "Find prior signatures structurally similar to the given one (re-identification)."

    def __call__(
        self,
        *,
        gm_hash: str = "",
        dim: int = 0,
        betti: list[int] | None = None,
        meta: dict[str, Any] | None = None,
        top_k: int = 5,
        **_ignored: Any,
    ) -> ToolResult:
        require_consent(self.consent, data_category=self.data_category)
        signature = TopologicalSignature(betti=tuple(betti or ()), gm_hash=gm_hash, dim=dim, meta=meta or {})
        matches = self.engine.find_analogy(signature, top_k=top_k)
        return ToolResult(
            payload=[
                {
                    "signature_id": match.signature_id,
                    "similarity": match.similarity,
                    "matched_features": match.matched_features,
                }
                for match in matches
            ],
            # No prior match at all is itself a real signal — nothing to recall against.
            confidence=matches[0].similarity if matches else 0.0,
            source="aetherius_engine.find_analogy",
            metadata={"n_matches": len(matches)},
        )


@dataclass
class ContradictionTool:
    """Tool: stated-vs-observed contradiction detection (wedge 3c).

    Wraps `wedges.contradiction.detector.detect` directly — NOT the Aetherius engine.
    Per `reference_engine.py`, the reference provides no credit-contradiction detector
    (`axiomatic_resolver` is a philosophical axiom-conflict tool, unrelated to this);
    3c is, and stays, a DCS-native wedge.
    """

    consent: ConsentRecord | None
    data_category: str = "contradiction"
    name: str = "detect_contradiction"
    description: str = "Compare a borrower's stated application fields against observed behaviour."

    def __call__(self, *, stated: dict[str, Any], observed: dict[str, Any]) -> ToolResult:
        require_consent(self.consent, data_category=self.data_category)
        flags = detect_contradiction(StatedApplication(**stated), ObservedBehavior(**observed))
        return ToolResult(
            payload=[
                {
                    "field": flag.field,
                    "detail": flag.detail,
                    "severity": flag.severity,
                    "reason_code": flag.reason_code,
                }
                for flag in flags
            ],
            confidence=1.0,  # a deterministic comparison over complete inputs — no ambiguity to gate on
            source="wedges.contradiction.detector",
            metadata={"n_flags": len(flags)},
        )
