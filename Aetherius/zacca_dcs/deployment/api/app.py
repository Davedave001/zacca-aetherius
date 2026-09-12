"""Hosted-mode API (Build Phase 4; plan §2 hosted mode).

Thin FastAPI surface over the engine for digital-native lenders comfortable with a cloud
integration. Endpoints return flags/graphs/risk-maps + an audit-trail id — never a score
or a decision (CLEANROOM.md §3).

NOT gated behind a validated pilot the way `deployment/local_agent/` and
`deployment/dashboard/` are (see their own docstrings) — a hosted-mode pilot needs this
API to exist in the first place. What's genuinely sequenced later is the local-agent
wrapper's real per-lender integration work, not this thin exposure of Phases 0-3.

Requires the `api` extra: `pip install -e ".[api]"`. Importing this module does NOT
require fastapi — only `create_app()` does — so the response builders below (and the
rest of the package) stay usable without the extra installed.

Build Phase 6e adds `/v1/tools` and `/v1/tools/call`: all ten agent-callable tools this
codebase exposes externally (`deployment/tools_registry.build_tool_registry`) —
the four informal-source connectors, the three informal-commerce analytics tools, and
the three Build Phase 3 wedges (fraud_ring, cascade_risk, contradiction) — reachable
here over plain HTTP, the same set `deployment/mcp/server.py` exposes over MCP.
`/v1/tools`'s response is already the OpenAI function-calling `tools=[...]` shape
(`core.tools.ToolRegistry.specs()`) — deliberately serving BOTH halves of plan §4's
adapter list (an OpenAI-style function-calling schema, and a generic REST/webhook
fallback) with one endpoint pair rather than building two functionally identical ones
just to name-check each bullet separately.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from pydantic import BaseModel

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.deployment.tools_registry import build_tool_registry
from zacca_dcs.governance.consent import ConsentError
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.portfolio_risk.macro import macro_adjusted_pd
from zacca_dcs.portfolio_risk.schema import MacroIndicators, PortfolioAssumptions
from zacca_dcs.portfolio_risk.simulation import simulate_portfolio_losses
from zacca_dcs.wedges.cascade_risk.cascade_sim import (
    capital_readiness,
    most_fragile,
    simulate_default,
)
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, Member
from zacca_dcs.wedges.contradiction.detector import detect as detect_contradiction
from zacca_dcs.wedges.contradiction.schema import (
    BusinessProfile,
    ObservedBehavior,
    StatedApplication,
)
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal


class ToolCallRequest(BaseModel):
    name: str
    arguments: dict[str, Any] = {}


class FraudRingRequest(BaseModel):
    applications: list[Application]
    signals: list[LinkageSignal]
    min_size: int = 2
    min_shared_types: int = 1
    min_fanout_applicants: int = 3


class CascadeRiskRequest(BaseModel):
    members: list[Member]
    loans: list[Loan]
    links: list[GuarantorLink]
    origin_member_id: str | None = None  # if set, also simulate this member's default
    top_k_fragile: int = 5


class ContradictionRequest(BaseModel):
    stated: StatedApplication
    observed: ObservedBehavior
    business_context: BusinessProfile | None = None


class PortfolioRiskRequest(BaseModel):
    assumptions: PortfolioAssumptions
    macro_indicators: MacroIndicators | None = None  # if set, macro-adjust mean_pd first
    n_simulations: int = 5000
    seed: int | None = None


def _fraud_ring_response(request: FraudRingRequest) -> dict[str, Any]:
    graph = FraudRingGraph()
    graph.ingest(request.applications, request.signals)
    rings = graph.detect_rings(
        min_size=request.min_size,
        min_shared_types=request.min_shared_types,
        min_fanout_applicants=request.min_fanout_applicants,
    )
    fanouts = graph.detect_fanouts(min_applicants=request.min_fanout_applicants)

    audit = DecisionGraph()
    audit.record_decision(
        "wedge_run",
        {
            "wedge": "fraud_ring",
            "n_applications": len(request.applications),
            "n_rings": len(rings),
            "n_fanouts": len(fanouts),
        },
    )
    return {
        "rings": [asdict(r) for r in rings],
        "fanouts": [asdict(f) for f in fanouts],
        "audit_trail_id": audit.content_hash(),
    }


def _cascade_risk_response(request: CascadeRiskRequest) -> dict[str, Any]:
    graph = GuarantorGraph()
    graph.build(request.members, request.loans, request.links)

    cascade = None
    if request.origin_member_id is not None:
        cascade = asdict(simulate_default(graph, request.origin_member_id))

    audit = DecisionGraph()
    audit.record_decision(
        "wedge_run",
        {
            "wedge": "cascade_risk",
            "n_members": len(request.members),
            "n_loans": len(request.loans),
            "origin_member_id": request.origin_member_id,
        },
    )
    return {
        "capital_readiness": asdict(capital_readiness(graph)),
        "over_exposed": [asdict(e) for e in graph.over_exposed()],
        "single_points_of_failure": [asdict(e) for e in graph.single_points_of_failure()],
        "most_fragile": [asdict(r) for r in most_fragile(graph, top_k=request.top_k_fragile)],
        "cascade": cascade,
        "audit_trail_id": audit.content_hash(),
    }


def _contradiction_response(request: ContradictionRequest) -> dict[str, Any]:
    flags = detect_contradiction(
        request.stated, request.observed, business_context=request.business_context
    )

    audit = DecisionGraph()
    audit.record_decision(
        "wedge_run",
        {
            "wedge": "contradiction",
            "application_id": request.stated.application_id,
            "n_flags": len(flags),
        },
    )
    return {
        "flags": [asdict(f) for f in flags],
        "audit_trail_id": audit.content_hash(),
    }


def _portfolio_risk_response(request: PortfolioRiskRequest) -> dict[str, Any]:
    """Portfolio-level, macro-adjusted loss simulation — NOT a wedge: no application id,
    no borrower touched. See portfolio_risk/simulation.py's module docstring for why an
    individual-borrower field here would be a defect, not an enhancement."""
    macro_pd = None
    if request.macro_indicators is not None:
        macro_pd = macro_adjusted_pd(request.assumptions.mean_pd, request.macro_indicators)

    profile = simulate_portfolio_losses(
        request.assumptions,
        macro_adjusted_mean_pd=macro_pd,
        n_simulations=request.n_simulations,
        seed=request.seed,
    )

    audit = DecisionGraph()
    audit.record_decision(
        "portfolio_risk_run",
        {
            "n_loans": request.assumptions.n_loans,
            "macro_adjusted": request.macro_indicators is not None,
            "expected_loss": profile.expected_loss,
        },
    )
    return {
        "risk_profile": asdict(profile),
        "audit_trail_id": audit.content_hash(),
    }


def create_app(*, consent_store: ConsentStore | None = None):  # -> FastAPI
    """Application factory: the hosted API surface over Phases 0-3's wedges, plus the
    Build Phase 6e tool-calling routes (`/v1/tools`, `/v1/tools/call`).

    `consent_store` defaults to `ConsentStore()` (its own relative-path default) —
    injectable so a caller (or a test) can point it at a specific database instead,
    the same pattern `deployment/mcp/server.py`'s `create_server()` uses. Constructing
    a `ConsentStore` does no I/O (see its own docstring), so this default is safe even
    when nothing ever calls a `/v1/tools/call` route that needs a real connection.
    """
    try:
        from fastapi import FastAPI, HTTPException
    except ImportError as exc:
        raise ImportError(
            'fastapi is required for the hosted-mode API. Install with `pip install -e ".[api]"`.'
        ) from exc

    app = FastAPI(title="Zacca-DCS", version="0.0.0")

    # One registry per app instance (not per-request) — the same "adapter, not engine"
    # tools deployment/mcp/server.py exposes over MCP, here over plain HTTP.
    tools_registry = build_tool_registry(consent_store or ConsentStore())

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/wedges/fraud-ring/detect")
    def fraud_ring_detect(request: FraudRingRequest) -> dict[str, Any]:
        return _fraud_ring_response(request)

    @app.post("/v1/wedges/cascade-risk/analyze")
    def cascade_risk_analyze(request: CascadeRiskRequest) -> dict[str, Any]:
        return _cascade_risk_response(request)

    @app.post("/v1/wedges/contradiction/detect")
    def contradiction_detect(request: ContradictionRequest) -> dict[str, Any]:
        return _contradiction_response(request)

    @app.post("/v1/portfolio-risk/simulate")
    def portfolio_risk_simulate(request: PortfolioRiskRequest) -> dict[str, Any]:
        return _portfolio_risk_response(request)

    @app.get("/v1/tools")
    def list_tools() -> list[dict[str, Any]]:
        """OpenAI function-calling `tools=[...]` shape — pass this straight into an
        OpenAI-compatible chat completion call, or use it as a generic tool-discovery
        response for any other copilot integration."""
        return tools_registry.specs()

    @app.post("/v1/tools/call")
    def call_tool(request: ToolCallRequest) -> dict[str, Any]:
        try:
            tool = tools_registry.get(request.name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        try:
            result = tool(**request.arguments)
        except ConsentError as exc:
            # Same discipline governance/consent.py itself states: "every refusal
            # names its reason" — the 403 body carries that reason, not a generic
            # "forbidden", the same fix deployment/mcp/server.py's _retrieve() applies
            # for its own transport.
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except TypeError as exc:
            raise HTTPException(status_code=422, detail=f"invalid arguments for tool {request.name!r}: {exc}") from exc

        audit = DecisionGraph()
        audit.record_decision(
            "tool_call",
            {"tool": request.name, "source": result.source, "confidence": result.confidence},
        )
        return {
            "payload": result.payload,
            "confidence": result.confidence,
            "source": result.source,
            "metadata": result.metadata,
            "audit_trail_id": audit.content_hash(),
        }

    return app
