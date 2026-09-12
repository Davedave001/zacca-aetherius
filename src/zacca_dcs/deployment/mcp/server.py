"""MCP server exposing every agent-callable tool this codebase has externally (Build
Phase 6e, docs/agentic-tool-platform-plan.md §4).

Applies the "adapter-not-engine" distribution pattern this plan borrowed from
researching Spreedly directly (§2): a thin transport onto the Model Context Protocol,
wrapping the SAME enforced path every internal caller already uses —
`ReadOnlyConnector.retrieve()`'s consent gate for the four Build Phase 6c connectors,
and the plain `Tool` contract (`core.tools.Tool`, `ToolResult`) for the Build Phase 6d
analytics tools and the Build Phase 3 wedges. This file adds no new business logic or
trust mechanism, only a transport — the stated trust principle from the plan still
holds: whichever agent or channel surfaces Zacca's evidence, the lender remains the
decision-maker of record.

Ten tools total: the four informal-source connectors, the three informal-commerce
analytics tools (Build Phase 6e's first pass), and the three wedges — fraud_ring,
cascade_risk, contradiction (closing the gap stated plainly when that first pass
shipped: "the wedge tools aren't yet exposed on either external adapter"). The wedge
wrappers live in each wedge's own package (`wedges/fraud_ring/tools.py`,
`wedges/cascade_risk/tools.py`, `wedges/contradiction/tools.py`) and are reused here
via `_result_to_dict`, the same as the informal-commerce analytics tools are.

Consent: every informal-source connector call and `detect_contradiction` require a
`subject_pseudo_id`, looked up in a `governance.consent_store.ConsentStore` — the SAME
store `Aetherius/console_data.py` already uses — and passed through `require_consent`.
No separate, weaker check for this external transport; an unconsented subject gets a
`ConsentError`, surfaced to the calling agent as an anticipated tool error, not
silently swallowed. `detect_fraud_ring`/`analyze_cascade_risk` enforce no per-subject
consent gate, matching the precedent `deployment/api/app.py`'s original `/v1/wedges/*`
REST endpoints already set: both operate on a batch of relationship data the lender
already owns and supplies directly, not a read from an external raw source. The three
analytics tools take already-structured, non-PII-bearing `(date, amount)`/
`(customer_id, amount)` rows (a caller is expected to have redacted any customer
identifier already — see `informal_commerce/tools.py`'s own docstring), so they carry
no consent requirement of their own either.

Requires the `mcp` extra: `pip install -e ".[mcp]"`. Importing this module does NOT
require the `mcp` package — only `create_server()` does — the same "importable without
the extra" discipline `deployment/api/app.py` already uses for fastapi.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from pydantic import Field

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.consent import ConsentError
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.informal_commerce.tools import (
    CustomerConcentrationTool,
    RestockActivityTool,
    SalesVelocityTool,
)
from zacca_dcs.retrieval.connectors.informal_sources.chama_ledger import ChamaLedgerConnector
from zacca_dcs.retrieval.connectors.informal_sources.handwritten_ledger import (
    HandwrittenLedgerConnector,
)
from zacca_dcs.retrieval.connectors.informal_sources.invoice_extractor import (
    InvoiceExtractorConnector,
)
from zacca_dcs.retrieval.connectors.informal_sources.whatsapp_export import WhatsAppExportConnector
from zacca_dcs.wedges.cascade_risk.tools import CascadeRiskTool
from zacca_dcs.wedges.contradiction.tools import ContradictionDetectionTool
from zacca_dcs.wedges.fraud_ring.tools import FraudRingTool

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

_SUBJECT_DESC = "The subject's pseudonymous id, as granted in the ConsentStore — never a real name."


def _result_to_dict(result: ToolResult) -> dict[str, Any]:
    return {
        "payload": result.payload,
        "confidence": result.confidence,
        "source": result.source,
        "metadata": result.metadata,
    }


def create_server(*, consent_store: ConsentStore | None = None) -> MCPServer:
    """Build the MCP server. `consent_store` defaults to `ConsentStore()` (its own
    relative-path default) — injectable so a caller (or a test) can point it at a
    specific database instead, the same pattern `Aetherius/console_data.py` uses for
    its own module-level `consent_store`.
    """
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError as exc:
        raise ImportError(
            'The mcp package is required for the MCP server. Install with `pip install -e ".[mcp]"`.'
        ) from exc

    store = consent_store if consent_store is not None else ConsentStore()

    def _retrieve(connector: Any, *, subject_pseudo_id: str) -> dict[str, Any]:
        """Run one connector's enforced `retrieve()` and surface a `ConsentError` as an
        anticipated `ToolError` — governance/consent.py's own stated design is "every
        refusal names its reason, so the denial is explainable"; left as a bare
        exception, the MCP SDK would treat it as an unexpected crash and hide that
        reason from the calling agent entirely (verified directly: the SDK's own
        `ToolError` docstring says exactly this — a bare exception becomes a generic
        "Error executing tool <name>", the original message never reaching the client).
        """
        try:
            result = connector.retrieve(consent=store.get(subject_pseudo_id))
        except ConsentError as e:
            raise ToolError(str(e)) from e
        return _result_to_dict(result)

    server = MCPServer(
        name="zacca-dcs-tools",
        instructions=(
            "Structures MSME informal-commerce records (WhatsApp exports, invoices, "
            "handwritten ledgers, chama/SACCO ledgers) into sales velocity, restock "
            "activity, and customer-concentration signal, and runs the fraud-ring, "
            "cascade-risk, and stated-vs-observed contradiction wedges, for underwriter "
            "review. Every tool returns a flag, a rate, a graph, or a descriptive "
            "statistic — never a credit score, a PD, or an approve/deny decision. The "
            "lender remains the decision-maker of record."
        ),
    )

    def retrieve_whatsapp_export(
        *,
        subject_pseudo_id: Annotated[str, Field(description=_SUBJECT_DESC)],
        raw_text: Annotated[str, Field(description="Raw WhatsApp 'Export Chat -> Without Media' text.")],
    ) -> dict[str, Any]:
        """Parse a WhatsApp chat export into structured, transaction-like messages."""
        return _retrieve(WhatsAppExportConnector(raw_text), subject_pseudo_id=subject_pseudo_id)

    def retrieve_invoice_extraction(
        *,
        subject_pseudo_id: Annotated[str, Field(description=_SUBJECT_DESC)],
        raw_text: Annotated[str, Field(description="Already-extracted invoice text (OCR/document-extraction output).")],
    ) -> dict[str, Any]:
        """Structure an already-extracted invoice text into a header, line items, and a total reconciliation."""
        return _retrieve(InvoiceExtractorConnector(raw_text), subject_pseudo_id=subject_pseudo_id)

    def retrieve_handwritten_ledger(
        *,
        subject_pseudo_id: Annotated[str, Field(description=_SUBJECT_DESC)],
        raw_text: Annotated[str, Field(description="Already-OCR'd handwritten ledger page text.")],
        ledger_year: Annotated[int, Field(description="Calendar year for dates written without one — never assumed.")],
    ) -> dict[str, Any]:
        """Structure an already-OCR'd handwritten ledger page into dated, directional transaction entries."""
        connector = HandwrittenLedgerConnector(raw_text, ledger_year=ledger_year)
        return _retrieve(connector, subject_pseudo_id=subject_pseudo_id)

    def retrieve_chama_ledger(
        *,
        subject_pseudo_id: Annotated[str, Field(description=_SUBJECT_DESC)],
        raw_text: Annotated[str, Field(description="Already-transcribed chama/SACCO ledger (CSV or meeting-block text).")],
        default_year: Annotated[int, Field(description="Calendar year for dates written without one — never assumed.")],
    ) -> dict[str, Any]:
        """Structure a chama/SACCO group contribution ledger into per-member consistency rates."""
        connector = ChamaLedgerConnector(raw_text, default_year=default_year)
        return _retrieve(connector, subject_pseudo_id=subject_pseudo_id)

    _velocity_tool = SalesVelocityTool()
    _restock_tool = RestockActivityTool()
    _concentration_tool = CustomerConcentrationTool()
    _fraud_ring_tool = FraudRingTool()
    _cascade_risk_tool = CascadeRiskTool()
    _contradiction_tool = ContradictionDetectionTool(consent_store=store)

    def compute_sales_velocity(
        *,
        transactions: Annotated[list[dict[str, Any]], Field(description="Rows of {date (ISO 8601), amount}.")],
        as_of: Annotated[str, Field(description="ISO 8601 date — never wall-clock 'today'.")],
    ) -> dict[str, Any]:
        """Compute sales cadence and revenue from dated, income-classified transactions."""
        return _result_to_dict(_velocity_tool(transactions=transactions, as_of=as_of))

    def compute_restock_activity(
        *,
        restock_transactions: Annotated[list[dict[str, Any]], Field(description="Rows of {date (ISO 8601), amount}.")],
        sales_revenue_total: Annotated[float, Field(description="Same-period sales revenue total.")],
        as_of: Annotated[str, Field(description="ISO 8601 date — never wall-clock 'today'.")],
    ) -> dict[str, Any]:
        """Compute restock cadence and a labelled sales-to-restock-spend proxy (not a turnover ratio)."""
        return _result_to_dict(
            _restock_tool(restock_transactions=restock_transactions, sales_revenue_total=sales_revenue_total, as_of=as_of)
        )

    def compute_customer_concentration(
        *,
        transactions: Annotated[
            list[dict[str, Any]], Field(description="Rows of {customer_id (already pseudonymous), amount}.")
        ],
    ) -> dict[str, Any]:
        """Compute repeat-customer rate and Herfindahl-Hirschman revenue concentration."""
        return _result_to_dict(_concentration_tool(transactions=transactions))

    def detect_fraud_ring(
        *,
        applications: Annotated[list[dict[str, Any]], Field(description="Batch of loan applications.")],
        signals: Annotated[list[dict[str, Any]], Field(description="Linkage signals (device/SIM/M-Pesa/etc) for those applications.")],
        min_size: Annotated[int, Field(description="Minimum ring size to report.")] = 2,
        min_shared_types: Annotated[int, Field(description="Minimum distinct signal types shared within a ring.")] = 1,
        min_fanout_applicants: Annotated[
            int, Field(description="Minimum distinct applicants sharing one identifier to count as a fan-out.")
        ] = 3,
    ) -> dict[str, Any]:
        """Detect shared-identifier fraud rings and fan-outs across a batch of loan applications."""
        return _result_to_dict(
            _fraud_ring_tool(
                applications=applications,
                signals=signals,
                min_size=min_size,
                min_shared_types=min_shared_types,
                min_fanout_applicants=min_fanout_applicants,
            )
        )

    def analyze_cascade_risk(
        *,
        members: Annotated[list[dict[str, Any]], Field(description="Batch of SACCO/chama members.")],
        loans: Annotated[list[dict[str, Any]], Field(description="Loans held by those members.")],
        links: Annotated[list[dict[str, Any]], Field(description="Guarantor links between loans and members.")],
        origin_member_id: Annotated[
            str | None, Field(description="If given, also simulate this member's default cascading through their guarantors.")
        ] = None,
        top_k_fragile: Annotated[int, Field(description="How many of the most fragile members to report.")] = 5,
    ) -> dict[str, Any]:
        """Analyze guarantor-cascade exposure across a batch of SACCO/chama members, loans, and guarantor links."""
        return _result_to_dict(
            _cascade_risk_tool(
                members=members, loans=loans, links=links, origin_member_id=origin_member_id, top_k_fragile=top_k_fragile
            )
        )

    def detect_contradiction(
        *,
        subject_pseudo_id: Annotated[str, Field(description=_SUBJECT_DESC)],
        stated: Annotated[dict[str, Any], Field(description="The applicant's stated application fields.")],
        observed: Annotated[dict[str, Any], Field(description="Observed behaviour for the same applicant.")],
        business_context: Annotated[
            dict[str, Any] | None, Field(description="Optional MSME operating context for interpreting a seasonal dip.")
        ] = None,
    ) -> dict[str, Any]:
        """Compare a borrower's stated application fields against observed behaviour."""
        try:
            result = _contradiction_tool(
                subject_pseudo_id=subject_pseudo_id, stated=stated, observed=observed, business_context=business_context
            )
        except ConsentError as e:
            raise ToolError(str(e)) from e
        return _result_to_dict(result)

    server.add_tool(retrieve_whatsapp_export, name="retrieve_whatsapp_export")
    server.add_tool(retrieve_invoice_extraction, name="retrieve_invoice_extraction")
    server.add_tool(retrieve_handwritten_ledger, name="retrieve_handwritten_ledger")
    server.add_tool(retrieve_chama_ledger, name="retrieve_chama_ledger")
    server.add_tool(compute_sales_velocity, name="compute_sales_velocity")
    server.add_tool(compute_restock_activity, name="compute_restock_activity")
    server.add_tool(compute_customer_concentration, name="compute_customer_concentration")
    server.add_tool(detect_fraud_ring, name="detect_fraud_ring")
    server.add_tool(analyze_cascade_risk, name="analyze_cascade_risk")
    server.add_tool(detect_contradiction, name="detect_contradiction")

    return server


def main() -> None:
    """Run the server over stdio — the transport a local MCP client (e.g. Claude
    Desktop, or a lender's own local-model router per plan §4) connects to directly."""
    import asyncio

    asyncio.run(create_server().run_stdio_async())


if __name__ == "__main__":
    main()
