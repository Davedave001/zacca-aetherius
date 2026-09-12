"""Agent-callable `Tool` wrappers for the four informal-source connectors (Build Phase
6e, docs/agentic-tool-platform-plan.md §4) — the same `core.tools.Tool` protocol
`aetherius/tools.py` already uses for the Aetherius-engine tools, and
`informal_commerce/tools.py` for the analytics side of this same family.

Not a `retrieval.connectors.base.ConnectorTool`: that adapter assumes a connector
already fully configured at construction time, with only `consent`/`decision_graph`
supplied per call. Here the configuration itself — `raw_text`, and for two of the four,
an explicit year — IS the call-time argument (a different upload each call), so each
wrapper constructs a fresh connector instance inside `__call__` instead.

Consent: each wrapper takes a `consent_store` (the SAME `governance.consent_store.
ConsentStore` `Aetherius/console_data.py` and `deployment/mcp/server.py` already use)
and a `subject_pseudo_id` call-time argument, looked up and passed into the connector's
own enforced `retrieve()` — no separate, weaker gate for this adapter. A missing/
insufficient consent record raises `ConsentError` uncaught, the same behaviour
`aetherius/tools.py`'s existing tools already have (their `require_consent` calls are
equally uncaught) — `core.agent.Agent.run` has no special handling for it today either,
so this introduces no new failure mode, just extends an existing one to four more tools.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.retrieval.connectors.informal_sources.chama_ledger import ChamaLedgerConnector
from zacca_dcs.retrieval.connectors.informal_sources.handwritten_ledger import (
    HandwrittenLedgerConnector,
)
from zacca_dcs.retrieval.connectors.informal_sources.invoice_extractor import (
    InvoiceExtractorConnector,
)
from zacca_dcs.retrieval.connectors.informal_sources.whatsapp_export import WhatsAppExportConnector

_SUBJECT_ID_PROPERTY = {
    "subject_pseudo_id": {
        "type": "string",
        "description": "The subject's pseudonymous id, as granted in the ConsentStore — never a real name.",
    }
}


@dataclass
class WhatsAppExportTool:
    consent_store: ConsentStore
    name: str = "retrieve_whatsapp_export"
    description: str = "Parse a WhatsApp chat export into structured, transaction-like messages."
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                **_SUBJECT_ID_PROPERTY,
                "raw_text": {"type": "string", "description": "Raw WhatsApp 'Export Chat -> Without Media' text."},
            },
            "required": ["subject_pseudo_id", "raw_text"],
        }
    )

    def __call__(self, *, subject_pseudo_id: str, raw_text: str) -> ToolResult:
        connector = WhatsAppExportConnector(raw_text)
        return connector.retrieve(consent=self.consent_store.get(subject_pseudo_id))


@dataclass
class InvoiceExtractionTool:
    consent_store: ConsentStore
    name: str = "retrieve_invoice_extraction"
    description: str = "Structure an already-extracted invoice text into a header, line items, and a total reconciliation."
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                **_SUBJECT_ID_PROPERTY,
                "raw_text": {"type": "string", "description": "Already-extracted invoice text (OCR/document-extraction output)."},
            },
            "required": ["subject_pseudo_id", "raw_text"],
        }
    )

    def __call__(self, *, subject_pseudo_id: str, raw_text: str) -> ToolResult:
        connector = InvoiceExtractorConnector(raw_text)
        return connector.retrieve(consent=self.consent_store.get(subject_pseudo_id))


@dataclass
class HandwrittenLedgerTool:
    consent_store: ConsentStore
    name: str = "retrieve_handwritten_ledger"
    description: str = "Structure an already-OCR'd handwritten ledger page into dated, directional transaction entries."
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                **_SUBJECT_ID_PROPERTY,
                "raw_text": {"type": "string", "description": "Already-OCR'd handwritten ledger page text."},
                "ledger_year": {
                    "type": "integer",
                    "description": "Calendar year for dates written without one — never assumed.",
                },
            },
            "required": ["subject_pseudo_id", "raw_text", "ledger_year"],
        }
    )

    def __call__(self, *, subject_pseudo_id: str, raw_text: str, ledger_year: int) -> ToolResult:
        connector = HandwrittenLedgerConnector(raw_text, ledger_year=ledger_year)
        return connector.retrieve(consent=self.consent_store.get(subject_pseudo_id))


@dataclass
class ChamaLedgerTool:
    consent_store: ConsentStore
    name: str = "retrieve_chama_ledger"
    description: str = "Structure a chama/SACCO group contribution ledger into per-member consistency rates."
    parameters: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                **_SUBJECT_ID_PROPERTY,
                "raw_text": {"type": "string", "description": "Already-transcribed chama/SACCO ledger (CSV or meeting-block text)."},
                "default_year": {
                    "type": "integer",
                    "description": "Calendar year for dates written without one — never assumed.",
                },
            },
            "required": ["subject_pseudo_id", "raw_text", "default_year"],
        }
    )

    def __call__(self, *, subject_pseudo_id: str, raw_text: str, default_year: int) -> ToolResult:
        connector = ChamaLedgerConnector(raw_text, default_year=default_year)
        return connector.retrieve(consent=self.consent_store.get(subject_pseudo_id))
