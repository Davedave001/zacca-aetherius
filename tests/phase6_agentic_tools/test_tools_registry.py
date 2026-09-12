"""Build Phase 6e — the shared registry `deployment/api/app.py`'s `/v1/tools*` routes
use (docs/agentic-tool-platform-plan.md §4)."""

from __future__ import annotations

import os
import tempfile

from zacca_dcs.deployment.tools_registry import build_informal_commerce_registry
from zacca_dcs.governance.consent_store import ConsentStore


def test_registry_has_all_seven_tools(tmp_path) -> None:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    registry = build_informal_commerce_registry(store)
    specs = registry.specs()
    names = {s["function"]["name"] for s in specs}
    assert names == {
        "retrieve_whatsapp_export",
        "retrieve_invoice_extraction",
        "retrieve_handwritten_ledger",
        "retrieve_chama_ledger",
        "compute_sales_velocity",
        "compute_restock_activity",
        "compute_customer_concentration",
    }


def test_registry_tools_are_independently_callable(tmp_path) -> None:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    registry = build_informal_commerce_registry(store)
    result = registry.get("compute_sales_velocity")(transactions=[], as_of="2026-01-01")
    assert result.payload["transaction_count"] == 0
