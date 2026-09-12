"""Shared registry of every agent-callable `Tool` this codebase exposes externally
(Build Phase 6e, docs/agentic-tool-platform-plan.md §4) — the ten `core.tools.Tool`
objects an HTTP-based adapter (`deployment/api/app.py`'s `/v1/tools*` routes) registers
into a `core.tools.ToolRegistry` and calls by name: the four Build Phase 6c informal-
source connectors, the three Build Phase 6d informal-commerce analytics tools, and the
three Build Phase 3 wedges (fraud_ring, cascade_risk, contradiction) — closing the gap
stated plainly when 6e's first pass shipped ("the wedge tools aren't yet exposed on
either external adapter").

Not consumed by `deployment/mcp/server.py`: the MCP SDK builds its JSON Schema by
introspecting a plain Python function's type hints, so that server keeps its own thin
function wrappers around the same underlying connectors/wedges/analytics instead of
registering these `Tool` objects directly — two adapters over the same enforced paths,
each shaped for its own transport's schema mechanism, per the plan's "adapter-not-
engine" pattern (§2/§4).
"""

from __future__ import annotations

from zacca_dcs.core.tools import ToolRegistry
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.informal_commerce.tools import (
    CustomerConcentrationTool,
    RestockActivityTool,
    SalesVelocityTool,
)
from zacca_dcs.retrieval.connectors.informal_sources.tools import (
    ChamaLedgerTool,
    HandwrittenLedgerTool,
    InvoiceExtractionTool,
    WhatsAppExportTool,
)
from zacca_dcs.wedges.cascade_risk.tools import CascadeRiskTool
from zacca_dcs.wedges.contradiction.tools import ContradictionDetectionTool
from zacca_dcs.wedges.fraud_ring.tools import FraudRingTool


def build_tool_registry(consent_store: ConsentStore) -> ToolRegistry:
    """Ten tools total. Consent-gated (via `consent_store` + a per-call
    `subject_pseudo_id`): the four informal-source connectors and contradiction
    detection. Not consent-gated, matching the precedent `deployment/api/app.py`'s
    original `/v1/wedges/*` REST endpoints already set for these two: fraud_ring and
    cascade_risk, which operate on a batch of relationship data the lender already
    owns and supplies directly, not a read from an external raw source. Not
    consent-gated either, for a different reason (already-structured, non-PII rows):
    the three informal-commerce analytics tools.
    """
    registry = ToolRegistry()
    for tool in (
        WhatsAppExportTool(consent_store=consent_store),
        InvoiceExtractionTool(consent_store=consent_store),
        HandwrittenLedgerTool(consent_store=consent_store),
        ChamaLedgerTool(consent_store=consent_store),
        SalesVelocityTool(),
        RestockActivityTool(),
        CustomerConcentrationTool(),
        FraudRingTool(),
        CascadeRiskTool(),
        ContradictionDetectionTool(consent_store=consent_store),
    ):
        # mypy: core.tools.Tool declares __call__(self, **kwargs: Any); each concrete
        # tool above narrows that to specific keyword-only parameters, which PEP 544
        # structural typing treats as incompatible even though it's exactly what every
        # other Tool implementation in this codebase already does (aetherius/tools.py's
        # SignatureTool/AnalogyTool/ContradictionTool included) — this is the first call
        # site that actually registers one into a ToolRegistry under strict mypy, so
        # it's the first place this pre-existing, codebase-wide pattern gets flagged.
        registry.register(tool)  # type: ignore[arg-type]
    return registry
