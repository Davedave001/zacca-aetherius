"""Build Phase 6b — provenance / "known agent" field on ingested linkage signals
(docs/agentic-tool-platform-plan.md).

The gap this closes: a legitimate bookkeeping bot or data aggregator naturally reuses
its own device/reference id across every real, distinct MSME client it serves — which,
without this, reads identically to a coordinated fan-out fraud ring. A group whose EVERY
signal is explicitly attributed to the same authorized agent is excluded from graph
building entirely; anything less than full agreement (a mixed or unattributed group)
falls back to today's behaviour exactly, and is still flagged.
"""

from __future__ import annotations

import datetime

from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal


def _app(i: int, applicant: int | None = None) -> Application:
    return Application(
        application_id=f"A{i}",
        applicant_pseudo_id=f"P{applicant if applicant is not None else i}",
        apply_date=datetime.date(2026, 1, 1),
        device_id=f"dev{i}",
        sim_hash=f"sim{i}",
        requested_amount=1000.0,
    )


def _sig(app_id: str, signal_type: str, value_hash: str, *, source: str = "unknown", agent_id: str | None = None) -> LinkageSignal:
    return LinkageSignal(application_id=app_id, signal_type=signal_type, value_hash=value_hash, source=source, agent_id=agent_id)


def test_default_source_is_unknown_and_existing_fanout_behaviour_is_unaffected() -> None:
    apps = [_app(1), _app(2), _app(3), _app(4)]
    signals = [_sig(f"A{i}", "device", "SHARED") for i in (1, 2, 3, 4)]  # no source specified
    g = FraudRingGraph()
    g.ingest(apps, signals)

    fanouts = g.detect_fanouts(min_applicants=3, focus_signal_types=("device",))
    assert len(fanouts) == 1
    assert fanouts[0].distinct_applicants == 4
    assert g.agent_explained_groups() == {}


def test_fully_agent_sourced_group_is_excluded_from_fanout() -> None:
    apps = [_app(1), _app(2), _app(3), _app(4)]
    signals = [
        _sig(f"A{i}", "device", "BOT_DEVICE", source="authorized_agent", agent_id="bookkeeping-bot-1")
        for i in (1, 2, 3, 4)
    ]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    assert g.detect_fanouts(min_applicants=3) == []
    assert g.detect_rings() == []  # nothing else links these applications


def test_fully_agent_sourced_group_does_not_create_any_edge() -> None:
    apps = [_app(1), _app(2)]
    signals = [_sig(f"A{i}", "device", "BOT_DEVICE", source="authorized_agent", agent_id="bot-1") for i in (1, 2)]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    assert g.edges() == []


def test_mixed_provenance_group_is_still_flagged() -> None:
    """Three signals from the known agent, one that ISN'T -- the mismatch is exactly the
    ambiguity worth flagging for review, not silently excusing."""
    apps = [_app(1), _app(2), _app(3), _app(4)]
    signals = [
        _sig("A1", "device", "SHARED", source="authorized_agent", agent_id="bot-1"),
        _sig("A2", "device", "SHARED", source="authorized_agent", agent_id="bot-1"),
        _sig("A3", "device", "SHARED", source="authorized_agent", agent_id="bot-1"),
        _sig("A4", "device", "SHARED", source="unknown"),  # the odd one out
    ]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    fanouts = g.detect_fanouts(min_applicants=3, focus_signal_types=("device",))
    assert len(fanouts) == 1
    assert fanouts[0].distinct_applicants == 4
    assert g.agent_explained_groups() == {}


def test_agent_explained_groups_are_retained_for_transparency_not_dropped() -> None:
    apps = [_app(1), _app(2), _app(3)]
    signals = [
        _sig(f"A{i}", "device", "BOT_DEVICE", source="authorized_agent", agent_id="bot-1") for i in (1, 2, 3)
    ]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    excluded = g.agent_explained_groups()
    assert excluded == {("device", "BOT_DEVICE"): ["A1", "A2", "A3"]}


def test_agent_sourced_signal_does_not_prevent_a_genuine_separate_ring() -> None:
    """A1/A2 share an agent-explained device (excused) but ALSO share a real M-Pesa
    reference (not agent-sourced) -- the genuine link still forms a ring."""
    apps = [_app(1), _app(2)]
    signals = [
        _sig("A1", "device", "BOT_DEVICE", source="authorized_agent", agent_id="bot-1"),
        _sig("A2", "device", "BOT_DEVICE", source="authorized_agent", agent_id="bot-1"),
        _sig("A1", "mpesa", "REAL_LINK"),
        _sig("A2", "mpesa", "REAL_LINK"),
    ]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    rings = g.detect_rings()
    assert len(rings) == 1
    assert rings[0].shared_signals == ["mpesa"]  # the agent-explained device never counted
