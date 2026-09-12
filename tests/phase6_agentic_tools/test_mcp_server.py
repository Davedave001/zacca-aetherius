"""Build Phase 6e — MCP server exposing the Informal Commerce Signal tools
(docs/agentic-tool-platform-plan.md §4).

Skipped entirely if the `mcp` extra isn't installed — `deployment/mcp/server.py` stays
importable without it (only `create_server()` needs the package), same discipline
`deployment/api/app.py` already uses for fastapi. Every test here actually calls
`server.call_tool()` — the real MCP tool-dispatch path, not just the underlying Python
function directly — so a schema/registration bug the manual `informal_commerce.tools`
tests couldn't see (an unpicklable annotation, a wrong `add_tool` name) would fail here.

Uses plain `asyncio.run()` inside ordinary sync test functions rather than
`pytest-asyncio` — that plugin isn't a declared dependency anywhere in this project
(pyproject.toml's `dev`/`mcp` extras don't list it), and a few lines of `asyncio.run()`
cover this file's entire async-calling need, consistent with this codebase's own
stated practice of not reaching for a dependency a few dozen lines of stdlib covers.
"""

from __future__ import annotations

import asyncio
import os
import tempfile

import pytest

mcp = pytest.importorskip("mcp")

from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from zacca_dcs.deployment.mcp.server import create_server
from zacca_dcs.governance.consent_store import ConsentStore


@pytest.fixture
def consent_store(tmp_path) -> ConsentStore:
    return ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))


@pytest.fixture
def granted_store(consent_store: ConsentStore) -> ConsentStore:
    consent_store.grant(
        "SUBJ1",
        lawful_basis="consent",
        scope=["whatsapp_export", "invoice", "handwritten_ledger", "chama_ledger", "contradiction"],
    )
    return consent_store


def test_lists_all_ten_tools(consent_store: ConsentStore) -> None:
    server = create_server(consent_store=consent_store)

    async def run():
        tools = await server.list_tools()
        names = {t.name for t in tools}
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
        for tool in tools:
            assert tool.description  # every wrapper has a real, non-empty description

    asyncio.run(run())


def test_whatsapp_export_tool_call_redacts_and_returns_a_tool_result(granted_store: ConsentStore) -> None:
    server = create_server(consent_store=granted_store)

    async def run():
        result = await server.call_tool(
            "retrieve_whatsapp_export",
            {"subject_pseudo_id": "SUBJ1", "raw_text": "[1/8/26, 9:00 AM] Jane: Paid Ksh 300 mpesa\n"},
        )
        payload = result.structured_content["payload"]
        assert payload["transactions"][0]["amount"] == 300.0
        # Real name never reaches the caller — governance.pii.redact()'s field-name
        # heuristic already ran inside the connector's own _fetch().
        assert "Jane" not in str(payload)
        assert result.structured_content["confidence"] == 1.0

    asyncio.run(run())


def test_handwritten_ledger_tool_requires_explicit_ledger_year(granted_store: ConsentStore) -> None:
    server = create_server(consent_store=granted_store)

    async def run():
        result = await server.call_tool(
            "retrieve_handwritten_ledger",
            {"subject_pseudo_id": "SUBJ1", "raw_text": "1/8 Sold vegetables 1200\n", "ledger_year": 2026},
        )
        entries = result.structured_content["payload"]["entries"]
        assert entries[0]["entry_date"] == "2026-08-01"
        assert entries[0]["kind"] == "income"

    asyncio.run(run())


def test_chama_ledger_tool_computes_consistency_directly(granted_store: ConsentStore) -> None:
    server = create_server(consent_store=granted_store)
    raw_text = "Meeting: 1/7\nM1: 500\nM2: 500\nMeeting: 8/7\nM1: 500\n"

    async def run():
        result = await server.call_tool(
            "retrieve_chama_ledger", {"subject_pseudo_id": "SUBJ1", "raw_text": raw_text, "default_year": 2026}
        )
        consistency = result.structured_content["payload"]["member_consistency"]
        assert {c["meetings_attended"] for c in consistency} == {2, 1}

    asyncio.run(run())


def test_unconsented_subject_raises_an_explained_tool_error_not_a_hidden_crash(consent_store: ConsentStore) -> None:
    """The real bug this test exists to catch: a bare ConsentError escaping a tool
    becomes an UnexpectedToolError, and the MCP SDK deliberately hides the original
    message from an UnexpectedToolError (see its own docstring) — silently defeating
    governance/consent.py's stated design that "every refusal names its reason."
    Caught by actually calling the tool and inspecting the exception type, not assumed.
    """
    server = create_server(consent_store=consent_store)  # nothing granted

    async def run():
        with pytest.raises(ToolError) as exc_info:
            await server.call_tool(
                "retrieve_invoice_extraction", {"subject_pseudo_id": "NOBODY", "raw_text": "Total 100"}
            )
        assert not isinstance(exc_info.value, UnexpectedToolError)
        assert "no consent record on file" in str(exc_info.value)

    asyncio.run(run())


def test_analytics_tools_need_no_consent(consent_store: ConsentStore) -> None:
    """velocity/inventory/concentration take already-structured, non-PII rows —
    no subject_pseudo_id argument at all, unlike the four retrieval tools above."""
    server = create_server(consent_store=consent_store)  # nothing granted

    async def run():
        velocity = await server.call_tool(
            "compute_sales_velocity",
            {"transactions": [{"date": "2026-08-01", "amount": 100.0}], "as_of": "2026-08-05"},
        )
        assert velocity.structured_content["payload"]["transaction_count"] == 1

        restock = await server.call_tool(
            "compute_restock_activity",
            {
                "restock_transactions": [{"date": "2026-08-01", "amount": 1000.0}],
                "sales_revenue_total": 5000.0,
                "as_of": "2026-08-05",
            },
        )
        assert restock.structured_content["payload"]["restock_count"] == 1

        concentration = await server.call_tool(
            "compute_customer_concentration",
            {"transactions": [{"customer_id": "A", "amount": 100.0}, {"customer_id": "B", "amount": 100.0}]},
        )
        assert concentration.structured_content["payload"]["distinct_customers"] == 2

    asyncio.run(run())


def test_fraud_ring_tool_needs_no_consent_and_detects_a_ring(consent_store: ConsentStore) -> None:
    """Closes the gap stated when 6e's first pass shipped: the wedge tools are now on
    this server too. fraud_ring/cascade_risk enforce no per-subject consent gate,
    matching the precedent deployment/api/app.py's original REST wedge endpoints
    already set — a batch of relationship data the lender already owns, not a read
    from an external raw source."""
    server = create_server(consent_store=consent_store)  # nothing granted
    apps = [
        {
            "application_id": f"A{i:04d}",
            "applicant_pseudo_id": f"P{i:04d}",
            "apply_date": "2026-08-01",
            "device_id": f"dev-{i}",
            "sim_hash": f"sim-{i}",
            "requested_amount": 15_000.0,
        }
        for i in range(1, 6)
    ]
    signals = [{"application_id": a["application_id"], "signal_type": "device", "value_hash": "SHARED"} for a in apps]

    async def run():
        result = await server.call_tool("detect_fraud_ring", {"applications": apps, "signals": signals})
        assert len(result.structured_content["payload"]["rings"]) == 1

    asyncio.run(run())


def test_cascade_risk_tool_needs_no_consent(consent_store: ConsentStore) -> None:
    server = create_server(consent_store=consent_store)  # nothing granted
    members = [{"member_id": "M1", "join_date": "2026-01-01", "sub_group": "route-8", "savings_balance": 1_000}]

    async def run():
        result = await server.call_tool("analyze_cascade_risk", {"members": members, "loans": [], "links": []})
        assert "capital_readiness" in result.structured_content["payload"]

    asyncio.run(run())


def test_contradiction_tool_enforces_consent_and_returns_an_explained_error(
    consent_store: ConsentStore, granted_store: ConsentStore
) -> None:
    stated = {"application_id": "A1", "stated_income_monthly": 180000.0, "stated_employer": ""}
    observed = {
        "application_id": "A1",
        "mpesa_inflow_monthly": 60000.0,
        "payroll_reference_present": True,
        "counterparty_consistency": 0.9,
    }

    async def run_granted():
        server = create_server(consent_store=granted_store)
        result = await server.call_tool(
            "detect_contradiction", {"subject_pseudo_id": "SUBJ1", "stated": stated, "observed": observed}
        )
        [flag] = result.structured_content["payload"]
        assert flag["reason_code"] == "INCOME_GT_INFLOW"

    asyncio.run(run_granted())

    async def run_ungranted():
        server = create_server(consent_store=consent_store)  # nothing granted
        with pytest.raises(ToolError) as exc_info:
            await server.call_tool(
                "detect_contradiction", {"subject_pseudo_id": "NOBODY", "stated": stated, "observed": observed}
            )
        assert not isinstance(exc_info.value, UnexpectedToolError)
        assert "no consent record on file" in str(exc_info.value)

    asyncio.run(run_ungranted())
