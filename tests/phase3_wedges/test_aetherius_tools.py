"""Build Phase 3 — the agent-callable tools over the Aetherius engine slice.

Consent is enforced on every one of these, same as the Phase 1 connectors — there's no
special-cased bypass just because the read is a graph signature instead of raw ledger
data. `ContradictionTool` is verified to route to the DCS's OWN detector, not the engine
(which provides none), per reference_engine.py's honest-mapping notes.
"""

from __future__ import annotations

import pytest

from zacca_dcs.aetherius.adapter import load_engine
from zacca_dcs.aetherius.tools import AnalogyTool, ContradictionTool, SignatureTool
from zacca_dcs.governance.consent import ConsentError, ConsentRecord

_SHAPE_A = {"edges": [["a", "b"], ["b", "c"], ["c", "a"], ["c", "d"]]}
_SHAPE_A_RELABELLED = {"edges": [["x", "y"], ["y", "z"], ["z", "x"], ["z", "w"]]}


def _consent(category: str) -> ConsentRecord:
    return ConsentRecord(subject_pseudo_id="b1", lawful_basis="consent", scope=[category], granted=True)


# ── SignatureTool ────────────────────────────────────────────────────────────────────────


def test_signature_tool_requires_consent(tmp_path) -> None:
    tool = SignatureTool(engine=load_engine(str(tmp_path)), consent=None)
    with pytest.raises(ConsentError):
        tool(**_SHAPE_A)


def test_signature_tool_returns_a_deterministic_signature(tmp_path) -> None:
    tool = SignatureTool(engine=load_engine(str(tmp_path)), consent=_consent("relationship_graph"))
    result = tool(**_SHAPE_A)
    assert result.confidence == 1.0
    assert result.payload["dim"] == 4
    assert result.payload["betti"] == []  # no homology computed — see reference_engine.py

    again = tool(**_SHAPE_A)
    assert again.payload["gm_hash"] == result.payload["gm_hash"]


def test_signature_tool_empty_graph_is_zero_confidence(tmp_path) -> None:
    tool = SignatureTool(engine=load_engine(str(tmp_path)), consent=_consent("relationship_graph"))
    result = tool(edges=[])
    assert result.confidence == 0.0
    assert result.payload["dim"] == 0


# ── AnalogyTool ──────────────────────────────────────────────────────────────────────────


def test_analogy_tool_requires_consent(tmp_path) -> None:
    tool = AnalogyTool(engine=load_engine(str(tmp_path)), consent=None)
    with pytest.raises(ConsentError):
        tool(gm_hash="x", dim=1)


def test_analogy_tool_recalls_a_crystallized_same_shape_subject(tmp_path) -> None:
    engine = load_engine(str(tmp_path))
    consent = _consent("relationship_graph")
    sig_tool = SignatureTool(engine=engine, consent=consent)
    analogy_tool = AnalogyTool(engine=engine, consent=consent)

    engine.crystallize(engine.compute_signature(_SHAPE_A), signature_id="borrower-001")

    query = sig_tool(**_SHAPE_A_RELABELLED)
    result = analogy_tool(**query.payload)

    assert any(match["signature_id"] == "borrower-001" for match in result.payload)
    assert result.confidence > 0.0


def test_analogy_tool_empty_memory_is_zero_confidence(tmp_path) -> None:
    engine = load_engine(str(tmp_path))
    tool = AnalogyTool(engine=engine, consent=_consent("relationship_graph"))
    result = tool(gm_hash="whatever", dim=3)
    assert result.payload == []
    assert result.confidence == 0.0


# ── ContradictionTool ────────────────────────────────────────────────────────────────────


def test_contradiction_tool_requires_consent() -> None:
    tool = ContradictionTool(consent=None)
    with pytest.raises(ConsentError):
        tool(
            stated={"application_id": "A1", "stated_income_monthly": 50000, "stated_employer": "Acme"},
            observed={
                "application_id": "A1",
                "mpesa_inflow_monthly": 60000,
                "payroll_reference_present": True,
                "counterparty_consistency": 0.85,
            },
        )


def test_contradiction_tool_routes_to_the_dcs_detector_not_the_engine() -> None:
    tool = ContradictionTool(consent=_consent("contradiction"))
    result = tool(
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
    assert flag["severity"] == "high"


def test_contradiction_tool_consistent_case_returns_no_flags() -> None:
    tool = ContradictionTool(consent=_consent("contradiction"))
    result = tool(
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
