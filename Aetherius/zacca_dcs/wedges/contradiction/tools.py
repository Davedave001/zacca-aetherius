"""Agent-callable `Tool` wrapping stated-vs-observed contradiction detection for a
per-call, multi-tenant registry (Build Phase 6e — closing the stated gap that the
wedge tools weren't yet exposed on either external adapter,
docs/agentic-tool-platform-plan.md §4).

Not `aetherius.tools.ContradictionTool`: that wrapper takes one `ConsentRecord` baked
in at construction, fitting `core.agent.Agent.run`'s own usage — one task, one
applicant, a `ToolRegistry` built fresh per run with that applicant's consent already
resolved. The external adapters this wraps for (`deployment/mcp/server.py`,
`deployment/api/app.py`'s `/v1/tools*`) instead hold ONE long-lived registry serving
MANY different applicants across many calls — the same `consent_store` +
`subject_pseudo_id`-per-call shape every informal-source connector tool here already
uses (`retrieval/connectors/informal_sources/tools.py`), applied to wedge 3c so the
two adapters expose it the same consistent way as everything else on them, rather than
constructing a fresh `ToolRegistry` per applicant just for this one wedge.

Both wrappers call the exact same `wedges.contradiction.detector.detect` — this file
adds no new detection logic, only a different consent-resolution convention.

Signal, not verdict (CLEANROOM.md §3): output is contradiction flags, never a score.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.consent import require_consent
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.wedges.contradiction.detector import detect as detect_contradiction
from zacca_dcs.wedges.contradiction.schema import (
    BusinessProfile,
    ObservedBehavior,
    StatedApplication,
)


@dataclass
class ContradictionDetectionTool:
    consent_store: ConsentStore
    name: str = "detect_contradiction"
    description: str = "Compare a borrower's stated application fields against observed behaviour."
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "subject_pseudo_id": {
                    "type": "string",
                    "description": "The subject's pseudonymous id, as granted in the ConsentStore — never a real name.",
                },
                "stated": StatedApplication.model_json_schema(),
                "observed": ObservedBehavior.model_json_schema(),
                "business_context": BusinessProfile.model_json_schema(),
            },
            "required": ["subject_pseudo_id", "stated", "observed"],
        }
    )

    def __call__(
        self,
        *,
        subject_pseudo_id: str,
        stated: dict[str, Any],
        observed: dict[str, Any],
        business_context: dict[str, Any] | None = None,
    ) -> ToolResult:
        require_consent(self.consent_store.get(subject_pseudo_id), data_category="contradiction")
        flags = detect_contradiction(
            StatedApplication(**stated),
            ObservedBehavior(**observed),
            business_context=BusinessProfile(**business_context) if business_context else None,
        )
        return ToolResult(
            payload=[asdict(f) for f in flags],
            confidence=1.0,  # a deterministic comparison over complete inputs — no ambiguity to gate on
            source="wedges.contradiction.detector",
            metadata={"n_flags": len(flags)},
        )
