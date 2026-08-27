"""Build Phase 3a — loan-stacking / fraud-ring detection.

Synthetic applications only (CLEANROOM.md). Covers cluster detection over shared linkage
signals, and the relationship-graph queries delegated to the Aetherius engine.
"""

from __future__ import annotations

import datetime

from zacca_dcs.aetherius.adapter import load_engine
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal


def _app(i: int, applicant: int | None = None) -> Application:
    """Application #i. `applicant` overrides the applicant identity (default: unique per app)."""
    return Application(
        application_id=f"A{i}",
        applicant_pseudo_id=f"P{applicant if applicant is not None else i}",
        apply_date=datetime.date(2026, 1, 1),
        device_id=f"dev{i}",
        sim_hash=f"sim{i}",
        requested_amount=1000.0,
    )


def _sig(app_id: str, signal_type: str, value_hash: str) -> LinkageSignal:
    return LinkageSignal(application_id=app_id, signal_type=signal_type, value_hash=value_hash)


def test_shared_device_forms_a_ring_and_isolates_the_rest() -> None:
    apps = [_app(1), _app(2), _app(3)]
    signals = [
        _sig("A1", "device", "SHARED_DEVICE"),
        _sig("A2", "device", "SHARED_DEVICE"),  # A1–A2 linked by a shared device
        _sig("A3", "sim", "LONE_SIM"),          # A3 shares nothing → no ring
    ]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    rings = g.detect_rings()
    assert len(rings) == 1
    assert set(rings[0].member_application_ids) == {"A1", "A2"}
    assert "device" in rings[0].shared_signals
    assert rings[0].density == 1.0  # a 2-node cluster is fully connected


def test_relationship_queries_delegate_to_engine(tmp_path) -> None:
    # A1–A2 share a device; A2–A3 share an M-Pesa ref → a chain A1–A2–A3.
    apps = [_app(1), _app(2), _app(3)]
    signals = [
        _sig("A1", "device", "D"),
        _sig("A2", "device", "D"),
        _sig("A2", "mpesa", "M"),
        _sig("A3", "mpesa", "M"),
    ]
    g = FraudRingGraph(engine=load_engine(str(tmp_path)))
    g.ingest(apps, signals)

    # neighbourhood of the hub application
    cluster = g.neighbourhood("A2")["cluster"]
    assert "A1" in cluster and "A3" in cluster

    # shortest linkage path across the chain
    p = g.path("A1", "A3")
    assert p["path"][0] == "A1" and p["path"][-1] == "A3"
    assert p["length"] == 2  # A1 → A2 → A3


def test_edge_weight_counts_shared_identifier_types() -> None:
    # A1 and A2 share BOTH a device and an M-Pesa ref → a weight-2 link.
    apps = [_app(1), _app(2)]
    signals = [
        _sig("A1", "device", "D"),
        _sig("A2", "device", "D"),
        _sig("A1", "mpesa", "M"),
        _sig("A2", "mpesa", "M"),
    ]
    g = FraudRingGraph()
    g.ingest(apps, signals)
    ring = g.detect_rings()[0]
    assert ring.max_shared_signals == 2
    assert ring.avg_shared_signals == 2.0
    assert set(ring.shared_signals) == {"device", "mpesa"}
    # 2 applicants (1pt) + strong link avg≥2 (1pt) + tight density (1pt) = 3 → elevated
    assert ring.severity == "elevated"
    assert ring.severity_score == 3


def test_single_device_fanout_is_flagged() -> None:
    # One device value shared by four DISTINCT applicants → a fan-out.
    apps = [_app(1), _app(2), _app(3), _app(4)]
    signals = [_sig(f"A{i}", "device", "SHARED") for i in (1, 2, 3, 4)]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    fanouts = g.detect_fanouts(min_applicants=3, focus_signal_types=("device",))
    assert len(fanouts) == 1
    assert fanouts[0].distinct_applicants == 4
    assert fanouts[0].value_ref == "device:SHARED"
    assert fanouts[0].severity == "watch"  # 3–4 distinct → watch

    # The cluster also carries the fan-out value as evidence.
    ring = g.detect_rings(min_fanout_applicants=3)[0]
    assert "device:SHARED" in ring.fanout_values
    assert ring.distinct_applicants == 4


def test_same_applicant_reapplying_is_not_a_fanout() -> None:
    """The false-positive guard: one person, one device, many applications → NOT flagged."""
    # Four applications, all the SAME applicant (P99), all on one device.
    apps = [_app(i, applicant=99) for i in (1, 2, 3, 4)]
    signals = [_sig(f"A{i}", "device", "OWN_PHONE") for i in (1, 2, 3, 4)]
    g = FraudRingGraph()
    g.ingest(apps, signals)

    assert g.detect_fanouts(min_applicants=3) == []
    # The cluster still exists structurally, but its distinct-applicant count is 1.
    ring = g.detect_rings()[0]
    assert ring.distinct_applicants == 1
    assert ring.fanout_values == []


def test_many_distinct_applicants_ranks_above_one_applicant_recluster() -> None:
    # Ring X: 3 distinct applicants sharing a SIM. Ring Y: 1 applicant, 4 reapplications.
    apps = [_app(1), _app(2), _app(3)] + [_app(i, applicant=99) for i in (4, 5, 6, 7)]
    signals = (
        [_sig(f"A{i}", "sim", "RING_X") for i in (1, 2, 3)]
        + [_sig(f"A{i}", "device", "RING_Y") for i in (4, 5, 6, 7)]
    )
    g = FraudRingGraph()
    g.ingest(apps, signals)
    rings = g.detect_rings()
    # The 3-distinct-applicant ring ranks first despite being smaller than the 4-app recluster.
    assert rings[0].distinct_applicants == 3
    assert rings[1].distinct_applicants == 1


def test_ring_severity_high_for_large_distinct_fanout() -> None:
    # 5 distinct applicants on one device → applicants(3) + density(1) + fanout(1) = 5 → high
    apps = [_app(i) for i in range(1, 6)]
    signals = [_sig(f"A{i}", "device", "D") for i in range(1, 6)]
    g = FraudRingGraph()
    g.ingest(apps, signals)
    ring = g.detect_rings()[0]
    assert ring.severity == "high"
    assert ring.severity_score >= 5


def test_ring_severity_low_for_single_applicant_recluster() -> None:
    # The floor: one applicant, one device, many applications → "low" regardless of density.
    apps = [_app(i, applicant=99) for i in range(1, 6)]
    signals = [_sig(f"A{i}", "device", "D") for i in range(1, 6)]
    g = FraudRingGraph()
    g.ingest(apps, signals)
    ring = g.detect_rings()[0]
    assert ring.severity == "low"


def test_rings_ranked_by_severity() -> None:
    # A high-severity 5-distinct device fan-out should outrank a mild 2-applicant single-link ring.
    apps = [_app(i) for i in range(1, 6)] + [_app(10), _app(11)]
    signals = (
        [_sig(f"A{i}", "device", "BIG") for i in range(1, 6)]  # 5 distinct → high
        + [_sig("A10", "sim", "SMALL"), _sig("A11", "sim", "SMALL")]  # 2 distinct → watch
    )
    g = FraudRingGraph()
    g.ingest(apps, signals)
    rings = g.detect_rings()
    assert rings[0].severity == "high"
    assert rings[1].severity == "watch"
    assert rings[0].severity_score > rings[1].severity_score


def test_algebraic_connectivity_matches_known_laplacian_spectra() -> None:
    from zacca_dcs.wedges.fraud_ring.graph import _algebraic_connectivity

    triangle = {"a": {"b", "c"}, "b": {"a", "c"}, "c": {"a", "b"}}  # K3 → λ₂ = 3
    assert round(_algebraic_connectivity(["a", "b", "c"], triangle), 3) == 3.0

    path = {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}}  # P3 → λ₂ = 1
    assert round(_algebraic_connectivity(["a", "b", "c"], path), 3) == 1.0

    assert _algebraic_connectivity(["a"], {"a": set()}) == 0.0  # single node


def test_spectral_cohesion_distinguishes_star_from_path_at_equal_density() -> None:
    """The upgrade density alone misses: same edge density, different robustness."""
    # Star: A1 is a hub linked to A2/A3/A4 via three DIFFERENT shared values (leaves unlinked).
    star = FraudRingGraph()
    star.ingest(
        [_app(1), _app(2), _app(3), _app(4)],
        [
            _sig("A1", "device", "SD1"), _sig("A2", "device", "SD1"),
            _sig("A1", "sim", "SD2"), _sig("A3", "sim", "SD2"),
            _sig("A1", "mpesa", "SD3"), _sig("A4", "mpesa", "SD3"),
        ],
    )
    star_ring = star.detect_rings()[0]

    # Path: B5–B6–B7–B8 chain (each consecutive pair shares one value).
    path = FraudRingGraph()
    path.ingest(
        [_app(i) for i in (5, 6, 7, 8)],
        [
            _sig("A5", "device", "P1"), _sig("A6", "device", "P1"),
            _sig("A6", "sim", "P2"), _sig("A7", "sim", "P2"),
            _sig("A7", "mpesa", "P3"), _sig("A8", "mpesa", "P3"),
        ],
    )
    path_ring = path.detect_rings()[0]

    assert star_ring.density == path_ring.density == 0.5  # identical edge density
    # λ₂ separates them: the star is harder to disconnect than the fragile chain.
    assert star_ring.algebraic_connectivity > path_ring.algebraic_connectivity


def test_graph_queries_without_engine_raise() -> None:
    g = FraudRingGraph()  # no engine injected
    g.ingest([_app(1), _app(2)], [_sig("A1", "device", "D"), _sig("A2", "device", "D")])
    try:
        g.neighbourhood("A1")
    except RuntimeError as e:
        assert "AetheriusEngine" in str(e)
    else:  # pragma: no cover
        raise AssertionError("expected RuntimeError when no engine is injected")
