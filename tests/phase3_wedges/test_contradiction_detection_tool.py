"""Build Phase 6e — the per-call, consent-store-backed contradiction Tool
(docs/agentic-tool-platform-plan.md §4), closing the stated gap that the wedge tools
weren't yet exposed on either external adapter.

Not a duplicate of tests/phase3_wedges/test_aetherius_tools.py's ContradictionTool
coverage: this wrapper resolves consent per call from a shared ConsentStore (the
multi-tenant shape the external adapters need), rather than one ConsentRecord baked
in at construction — a genuinely different consent-resolution path worth its own test,
even though both route to the same underlying detector.
"""

from __future__ import annotations

import os
import tempfile

import pytest

from zacca_dcs.governance.consent import ConsentError
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.wedges.contradiction.tools import ContradictionDetectionTool


@pytest.fixture
def granted_store(tmp_path) -> ConsentStore:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    store.grant("A1", lawful_basis="consent", scope=["contradiction"])
    return store


def test_contradiction_detection_tool_requires_consent(tmp_path) -> None:
    store = ConsentStore(os.path.join(tempfile.mkdtemp(dir=tmp_path), "consent.sqlite3"))
    tool = ContradictionDetectionTool(consent_store=store)
    with pytest.raises(ConsentError):
        tool(
            subject_pseudo_id="A1",
            stated={"application_id": "A1", "stated_income_monthly": 180000, "stated_employer": ""},
            observed={
                "application_id": "A1",
                "mpesa_inflow_monthly": 60000,
                "payroll_reference_present": True,
                "counterparty_consistency": 0.9,
            },
        )


def test_contradiction_detection_tool_routes_to_the_dcs_detector(granted_store: ConsentStore) -> None:
    tool = ContradictionDetectionTool(consent_store=granted_store)
    result = tool(
        subject_pseudo_id="A1",
        stated={"application_id": "A1", "stated_income_monthly": 180000, "stated_employer": ""},
        observed={
            "application_id": "A1",
            "mpesa_inflow_monthly": 60000,
            "payroll_reference_present": True,
            "counterparty_consistency": 0.9,
        },
    )
    assert result.source == "wedges.contradiction.detector"
    [flag] = result.payload
    assert flag["reason_code"] == "INCOME_GT_INFLOW"


def test_contradiction_detection_tool_consistent_case_returns_no_flags(granted_store: ConsentStore) -> None:
    tool = ContradictionDetectionTool(consent_store=granted_store)
    result = tool(
        subject_pseudo_id="A1",
        stated={"application_id": "A1", "stated_income_monthly": 50000, "stated_employer": "Acme"},
        observed={
            "application_id": "A1",
            "mpesa_inflow_monthly": 60000,
            "payroll_reference_present": True,
            "counterparty_consistency": 0.85,
        },
    )
    assert result.payload == []
    assert result.confidence == 1.0
