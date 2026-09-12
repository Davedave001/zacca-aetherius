"""Build Phase 6e — the shared registry `deployment/api/app.py`'s `/v1/tools*` routes
use (docs/agentic-tool-platform-plan.md §4)."""

from __future__ import annotations

import os
import tempfile

import pytest

from zacca_dcs.deployment.tools_registry import build_tool_registry
from zacca_dcs.governance.consent import ConsentError
from zacca_dcs.governance.consent_store import ConsentStore


def test_registry_has_all_ten_tools(tmp_path) -> None:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    registry = build_tool_registry(store)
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
        "detect_fraud_ring",
        "analyze_cascade_risk",
        "detect_contradiction",
    }


def test_registry_tools_are_independently_callable(tmp_path) -> None:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    registry = build_tool_registry(store)
    result = registry.get("compute_sales_velocity")(transactions=[], as_of="2026-01-01")
    assert result.payload["transaction_count"] == 0


def test_registry_fraud_ring_tool_needs_no_consent(tmp_path) -> None:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    registry = build_tool_registry(store)  # nothing granted
    result = registry.get("detect_fraud_ring")(applications=[], signals=[])
    assert result.payload == {"rings": [], "fanouts": []}


def test_registry_contradiction_tool_requires_consent(tmp_path) -> None:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    registry = build_tool_registry(store)  # nothing granted
    tool = registry.get("detect_contradiction")
    with pytest.raises(ConsentError):
        tool(
            subject_pseudo_id="NOBODY",
            stated={"application_id": "A1", "stated_income_monthly": 1, "stated_employer": ""},
            observed={
                "application_id": "A1",
                "mpesa_inflow_monthly": 1,
                "payroll_reference_present": True,
                "counterparty_consistency": 0.9,
            },
        )
