"""Build Phase 6e — Tool wrapper around fraud-ring/fan-out detection
(docs/agentic-tool-platform-plan.md §4), closing the stated gap that the wedge tools
weren't yet exposed on either external adapter.
"""

from __future__ import annotations

from zacca_dcs.wedges.fraud_ring.tools import FraudRingTool


def _shared_device_batch() -> tuple[list[dict], list[dict]]:
    applications = [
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
    signals = [
        {"application_id": a["application_id"], "signal_type": "device", "value_hash": "SHARED_DEVICE"}
        for a in applications
    ] + [
        {"application_id": a["application_id"], "signal_type": "mpesa", "value_hash": "SHARED_MPESA"}
        for a in applications
    ]
    return applications, signals


def test_fraud_ring_tool_detects_a_shared_identifier_ring() -> None:
    applications, signals = _shared_device_batch()
    tool = FraudRingTool()
    result = tool(applications=applications, signals=signals)

    assert result.confidence == 1.0
    assert result.source == "wedges.fraud_ring.graph"
    assert len(result.payload["rings"]) >= 1
    assert result.metadata["n_applications"] == 5


def test_fraud_ring_tool_no_rings_below_min_size() -> None:
    applications, signals = _shared_device_batch()
    tool = FraudRingTool()
    result = tool(applications=applications, signals=signals, min_size=100)
    assert result.payload["rings"] == []


def test_fraud_ring_tool_satisfies_the_tool_protocol() -> None:
    tool = FraudRingTool()
    assert tool.name == "detect_fraud_ring"
    assert tool.description
    assert tool.parameters["type"] == "object"
    assert "applications" in tool.parameters["required"]
