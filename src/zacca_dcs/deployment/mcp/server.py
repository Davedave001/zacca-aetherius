"""MCP server exposing the Informal Commerce Signal tools externally (Build Phase 6e
first pass, docs/agentic-tool-platform-plan.md §4).

Applies the "adapter-not-engine" distribution pattern this plan borrowed from
researching Spreedly directly (§2): a thin transport onto the Model Context Protocol,
wrapping the SAME enforced path every internal caller already uses —
`ReadOnlyConnector.retrieve()`'s consent gate for the four Build Phase 6c connectors,
and the plain `Tool` contract (`core.tools.Tool`, `ToolResult`) for the Build Phase 6d
analytics tools (`informal_commerce.tools`). This file adds no new business logic or
trust mechanism, only a transport — the stated trust principle from the plan still
holds: whichever agent or channel surfaces Zacca's evidence, the lender remains the
decision-maker of record.

Scope, stated plainly rather than silently expanded: this first pass exposes the
Informal Commerce Signal family only. The existing wedge tools
(`aetherius/tools.py`'s `SignatureTool`/`AnalogyTool`/`ContradictionTool`) are already
agent-callable internally via `core.tools.ToolRegistry` and are a natural next
addition to this server — not included here to keep this pass reviewable, the same
"stage it, don't silently expand" discipline Build Phase 6c used across its four
connectors.

Consent: every informal-source connector call requires a `subject_pseudo_id`,
looked up in a `governance.consent_store.ConsentStore` — the SAME store
`Aetherius/console_data.py` already uses — and passed through `require_consent` inside
`ReadOnlyConnector.retrieve()`. No separate, weaker check for this external transport;
an unconsented subject gets a `ConsentError`, surfaced to the calling agent as a tool
error, not silently swallowed. The three analytics tools take already-structured,
non-PII-bearing `(date, amount)`/`(customer_id, amount)` rows (a caller is expected to
have redacted any customer identifier already — see `informal_commerce/tools.py`'s own
docstring), so they carry no consent requirement of their own.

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
        name="zacca-informal-commerce",
        instructions=(
            "Structures MSME informal-commerce records (WhatsApp exports, invoices, "
            "handwritten ledgers, chama/SACCO ledgers) into sales velocity, restock "
            "activity, and customer-concentration signal for underwriter review. Every "
            "tool returns a flag, a rate, or a descriptive statistic — never a credit "
            "score, a PD, or an approve/deny decision. The lender remains the "
            "decision-maker of record."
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

    server.add_tool(retrieve_whatsapp_export, name="retrieve_whatsapp_export")
    server.add_tool(retrieve_invoice_extraction, name="retrieve_invoice_extraction")
    server.add_tool(retrieve_handwritten_ledger, name="retrieve_handwritten_ledger")
    server.add_tool(retrieve_chama_ledger, name="retrieve_chama_ledger")
    server.add_tool(compute_sales_velocity, name="compute_sales_velocity")
    server.add_tool(compute_restock_activity, name="compute_restock_activity")
    server.add_tool(compute_customer_concentration, name="compute_customer_concentration")

    return server


def main() -> None:
    """Run the server over stdio — the transport a local MCP client (e.g. Claude
    Desktop, or a lender's own local-model router per plan §4) connects to directly."""
    import asyncio

    asyncio.run(create_server().run_stdio_async())


if __name__ == "__main__":
    main()
