"""Build Phase 3 extension — trained per-wedge confidence estimators.

Verifies each model, trained on the synthetic labelled book, actually discriminates
genuine cases from benign/consistent ones, produces a valid probability, and — the point
of the whole layer — plugs directly into the EXISTING confidence-gated escalation gate
(core.escalation) without that gate needing to know or care that the confidence came
from a trained model instead of a connector.
"""

from __future__ import annotations

import datetime

from zacca_dcs.confidence.wedge_confidence import (
    ContradictionConfidenceModel,
    FraudRingConfidenceModel,
    GuarantorExposureConfidenceModel,
)
from zacca_dcs.core.escalation import EscalationAction, evaluate
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, LoanStatus, Member
from zacca_dcs.wedges.contradiction.detector import detect
from zacca_dcs.wedges.contradiction.schema import ObservedBehavior, StatedApplication
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal


def _app(app_id: str, applicant: str) -> Application:
    return Application(
        application_id=app_id,
        applicant_pseudo_id=applicant,
        apply_date=datetime.date(2026, 1, 1),
        device_id=f"dev-{app_id}",
        sim_hash=f"sim-{app_id}",
        requested_amount=1000.0,
    )


def test_fraud_ring_confidence_ranks_a_genuine_ring_above_a_benign_reapplication() -> None:
    model = FraudRingConfidenceModel()

    genuine = FraudRingGraph()
    genuine.ingest(
        [_app(f"R{i}", f"R{i}") for i in range(5)],
        [
            LinkageSignal(application_id=f"R{i}", signal_type="device", value_hash="D")
            for i in range(5)
        ]
        + [
            LinkageSignal(application_id=f"R{i}", signal_type="mpesa", value_hash="M")
            for i in range(5)
        ],
    )
    genuine_ring = genuine.detect_rings()[0]

    benign = FraudRingGraph()
    benign.ingest(
        [_app(f"B{i}", "same-person") for i in range(4)],
        [LinkageSignal(application_id=f"B{i}", signal_type="device", value_hash="own") for i in range(4)],
    )
    benign_ring = benign.detect_rings()[0]

    assert model.confidence_for(genuine_ring) > model.confidence_for(benign_ring)
    assert 0.0 <= model.confidence_for(genuine_ring) <= 1.0
    assert 0.0 <= model.confidence_for(benign_ring) <= 1.0


def test_fraud_ring_confidence_feeds_the_existing_escalation_gate() -> None:
    model = FraudRingConfidenceModel()
    graph = FraudRingGraph()
    graph.ingest(
        [_app(f"R{i}", f"R{i}") for i in range(6)],
        [LinkageSignal(application_id=f"R{i}", signal_type="device", value_hash="D") for i in range(6)]
        + [LinkageSignal(application_id=f"R{i}", signal_type="mpesa", value_hash="M") for i in range(6)],
    )
    ring = graph.detect_rings()[0]

    confidence = model.confidence_for(ring)
    decision = evaluate(confidence, threshold=0.5)
    # A tight, 6-distinct-applicant coordinated ring should read as high-confidence enough
    # to proceed (surface the flag) rather than being silently discarded as low-confidence.
    assert decision.action in {EscalationAction.PROCEED, EscalationAction.TIGHTEN}


def test_guarantor_exposure_confidence_ranks_over_exposure_above_a_healthy_guarantor() -> None:
    model = GuarantorExposureConfidenceModel()

    thin = GuarantorGraph()
    thin.build(
        members=[
            Member(member_id="M1", join_date=datetime.date(2026, 1, 1), sub_group="g", savings_balance=1000),
            Member(member_id="M2", join_date=datetime.date(2026, 1, 1), sub_group="g", savings_balance=100),
        ],
        loans=[Loan(loan_id="L1", borrower_id="M1", amount=800, outstanding=800, status=LoanStatus.CURRENT)],
        links=[GuarantorLink(loan_id="L1", guarantor_id="M2", guaranteed_amount=800)],
    )
    over_exposed = next(e for e in thin.exposures() if e.member_id == "M2")

    healthy = GuarantorGraph()
    healthy.build(
        members=[
            Member(member_id="M1", join_date=datetime.date(2026, 1, 1), sub_group="g", savings_balance=1000),
            Member(member_id="M3", join_date=datetime.date(2026, 1, 1), sub_group="g", savings_balance=50_000),
            Member(member_id="M4", join_date=datetime.date(2026, 1, 1), sub_group="g", savings_balance=50_000),
        ],
        loans=[Loan(loan_id="L2", borrower_id="M1", amount=800, outstanding=800, status=LoanStatus.CURRENT)],
        links=[
            GuarantorLink(loan_id="L2", guarantor_id="M3", guaranteed_amount=400),
            GuarantorLink(loan_id="L2", guarantor_id="M4", guaranteed_amount=400),
        ],
    )
    healthy_exposure = next(e for e in healthy.exposures() if e.member_id == "M3")

    assert model.confidence_for(over_exposed) > model.confidence_for(healthy_exposure)


def test_contradiction_confidence_ranks_stacked_flags_above_a_consistent_case() -> None:
    model = ContradictionConfidenceModel()

    stacked = detect(
        StatedApplication(application_id="A1", stated_income_monthly=180_000, stated_employer="Acme"),
        ObservedBehavior(
            application_id="A1",
            mpesa_inflow_monthly=60_000,
            payroll_reference_present=False,
            counterparty_consistency=0.15,
        ),
    )
    consistent = detect(
        StatedApplication(application_id="A2", stated_income_monthly=50_000, stated_employer="Acme"),
        ObservedBehavior(
            application_id="A2",
            mpesa_inflow_monthly=60_000,
            payroll_reference_present=True,
            counterparty_consistency=0.85,
        ),
    )

    assert model.confidence_for(stacked) > model.confidence_for(consistent)
    assert model.confidence_for(consistent) < 0.5


def test_confidence_models_never_expose_a_borrower_or_score_field() -> None:
    """CLEANROOM.md §3: the output is a bare float confidence, never a labelled score."""
    model = FraudRingConfidenceModel()
    graph = FraudRingGraph()
    graph.ingest(
        [_app("R0", "R0"), _app("R1", "R1")],
        [
            LinkageSignal(application_id="R0", signal_type="device", value_hash="D"),
            LinkageSignal(application_id="R1", signal_type="device", value_hash="D"),
        ],
    )
    result = model.confidence_for(graph.detect_rings()[0])
    assert isinstance(result, float)
