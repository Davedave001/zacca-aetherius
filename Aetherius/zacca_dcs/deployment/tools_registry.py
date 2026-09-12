"""Shared registry of the Informal Commerce Signal tools (Build Phase 6e,
docs/agentic-tool-platform-plan.md §4) — the seven `core.tools.Tool` objects an
HTTP-based adapter (`deployment/api/app.py`'s `/v1/tools*` routes) registers into a
`core.tools.ToolRegistry` and calls by name.

Not consumed by `deployment/mcp/server.py`: the MCP SDK builds its JSON Schema by
introspecting a plain Python function's type hints, so that server keeps its own thin
function wrappers around the same underlying connectors/analytics tools instead of
registering these `Tool` objects directly — two adapters over the same enforced path,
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


def build_informal_commerce_registry(consent_store: ConsentStore) -> ToolRegistry:
    """The four Build Phase 6c connectors (consent-gated) plus the three Build Phase 6d
    analytics tools (no consent needed — already-structured, non-PII rows), the same
    seven tools `deployment/mcp/server.py` exposes over MCP."""
    registry = ToolRegistry()
    for tool in (
        WhatsAppExportTool(consent_store=consent_store),
        InvoiceExtractionTool(consent_store=consent_store),
        HandwrittenLedgerTool(consent_store=consent_store),
        ChamaLedgerTool(consent_store=consent_store),
        SalesVelocityTool(),
        RestockActivityTool(),
        CustomerConcentrationTool(),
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
