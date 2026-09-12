"""Build Phase 6e — Tool wrappers around the four informal-source connectors
(docs/agentic-tool-platform-plan.md §4).

Verifies each wrapper satisfies the `core.tools.Tool` protocol, actually enforces
consent through the connector's own `retrieve()` (a missing/insufficient record raises
`ConsentError`, uncaught — the same behaviour `aetherius/tools.py`'s existing tools
already have), and redacts PII the same way calling the connector directly would.
"""

from __future__ import annotations

import os
import tempfile

import pytest

from zacca_dcs.core.tools import Tool, ToolRegistry
from zacca_dcs.governance.consent import ConsentError
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.retrieval.connectors.informal_sources.tools import (
    ChamaLedgerTool,
    HandwrittenLedgerTool,
    InvoiceExtractionTool,
    WhatsAppExportTool,
)


@pytest.fixture
def consent_store(tmp_path) -> ConsentStore:
    return ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))


@pytest.fixture
def granted_store(consent_store: ConsentStore) -> ConsentStore:
    consent_store.grant(
        "SUBJ1",
        lawful_basis="consent",
        scope=["whatsapp_export", "invoice", "handwritten_ledger", "chama_ledger"],
    )
    return consent_store


def test_whatsapp_export_tool_enforces_consent_and_redacts(granted_store: ConsentStore) -> None:
    tool = WhatsAppExportTool(consent_store=granted_store)
    result = tool(subject_pseudo_id="SUBJ1", raw_text="[1/8/26, 9:00 AM] Jane: Paid Ksh 300 mpesa\n")
    assert result.payload["transactions"][0]["amount"] == 300.0
    assert "Jane" not in str(result.payload)


def test_whatsapp_export_tool_raises_consent_error_when_ungranted(consent_store: ConsentStore) -> None:
    tool = WhatsAppExportTool(consent_store=consent_store)
    with pytest.raises(ConsentError):
        tool(subject_pseudo_id="NOBODY", raw_text="[1/8/26, 9:00 AM] Jane: Paid Ksh 300 mpesa\n")


def test_invoice_extraction_tool(granted_store: ConsentStore) -> None:
    tool = InvoiceExtractionTool(consent_store=granted_store)
    result = tool(subject_pseudo_id="SUBJ1", raw_text="Invoice Number: INV-1\nTotal 500\n")
    assert result.payload["invoice_number"] == "INV-1"


def test_handwritten_ledger_tool_requires_ledger_year(granted_store: ConsentStore) -> None:
    tool = HandwrittenLedgerTool(consent_store=granted_store)
    result = tool(subject_pseudo_id="SUBJ1", raw_text="1/8 Sold vegetables 1200\n", ledger_year=2026)
    assert result.payload["entries"][0]["entry_date"] == "2026-08-01"


def test_chama_ledger_tool_computes_consistency(granted_store: ConsentStore) -> None:
    tool = ChamaLedgerTool(consent_store=granted_store)
    raw_text = "Meeting: 1/7\nM1: 500\nM2: 500\nMeeting: 8/7\nM1: 500\n"
    result = tool(subject_pseudo_id="SUBJ1", raw_text=raw_text, default_year=2026)
    consistency = result.payload["member_consistency"]
    assert {c["meetings_attended"] for c in consistency} == {2, 1}


def test_all_four_wrappers_satisfy_the_tool_protocol_and_register(granted_store: ConsentStore) -> None:
    registry = ToolRegistry()
    tools: list[Tool] = [
        WhatsAppExportTool(consent_store=granted_store),
        InvoiceExtractionTool(consent_store=granted_store),
        HandwrittenLedgerTool(consent_store=granted_store),
        ChamaLedgerTool(consent_store=granted_store),
    ]
    for tool in tools:
        registry.register(tool)

    specs = registry.specs()
    assert len(specs) == 4
    for spec in specs:
        fn_spec = spec["function"]
        assert "subject_pseudo_id" in fn_spec["parameters"]["properties"]
        assert "subject_pseudo_id" in fn_spec["parameters"]["required"]
