"""Build Phase 6e — `/v1/tools` and `/v1/tools/call` on the hosted API
(docs/agentic-tool-platform-plan.md §4).

`create_app()` takes an injectable `consent_store` specifically so this file never
touches the real default `consent_store.sqlite3` path — every test here points it at a
throwaway file under `tmp_path` instead (see CLEANROOM.md session discipline on this
exact pitfall: an ad-hoc script or test that forgets to override a default store/case-
book path silently pollutes the repo's real default location).
"""

from __future__ import annotations

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from zacca_dcs.deployment.api.app import create_app
from zacca_dcs.governance.consent_store import ConsentStore


@pytest.fixture
def client(tmp_path) -> TestClient:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    store.grant("SUBJ1", lawful_basis="consent", scope=["whatsapp_export", "invoice"])
    return TestClient(create_app(consent_store=store))


def test_list_tools_returns_the_openai_function_calling_shape(client: TestClient) -> None:
    response = client.get("/v1/tools")
    assert response.status_code == 200
    specs = response.json()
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
    for spec in specs:
        assert spec["type"] == "function"
        assert spec["function"]["parameters"]["type"] == "object"


def test_call_tool_returns_a_result_and_an_audit_trail_id(client: TestClient) -> None:
    response = client.post(
        "/v1/tools/call",
        json={
            "name": "compute_sales_velocity",
            "arguments": {"transactions": [{"date": "2026-08-01", "amount": 100.0}], "as_of": "2026-08-05"},
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["payload"]["transaction_count"] == 1
    assert body["source"] == "informal_commerce.velocity"
    assert body["audit_trail_id"]


def test_call_tool_with_granted_consent_redacts_pii(client: TestClient) -> None:
    response = client.post(
        "/v1/tools/call",
        json={
            "name": "retrieve_whatsapp_export",
            "arguments": {"subject_pseudo_id": "SUBJ1", "raw_text": "[1/8/26, 9:00 AM] Jane: Paid Ksh 300 mpesa\n"},
        },
    )
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert "Jane" not in str(payload)


def test_call_tool_without_consent_returns_403_with_the_reason(client: TestClient) -> None:
    response = client.post(
        "/v1/tools/call",
        json={"name": "retrieve_invoice_extraction", "arguments": {"subject_pseudo_id": "NOBODY", "raw_text": "Total 100"}},
    )
    assert response.status_code == 403
    assert "no consent record on file" in response.json()["detail"]


def test_call_unknown_tool_returns_404(client: TestClient) -> None:
    response = client.post("/v1/tools/call", json={"name": "not_a_real_tool", "arguments": {}})
    assert response.status_code == 404


def test_call_tool_with_bad_arguments_returns_422(client: TestClient) -> None:
    response = client.post("/v1/tools/call", json={"name": "compute_sales_velocity", "arguments": {}})
    assert response.status_code == 422
