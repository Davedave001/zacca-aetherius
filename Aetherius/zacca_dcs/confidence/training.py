"""Builds a synthetic labelled training set per wedge and fits its confidence model.

CLEANROOM.md §2 (verify, don't assume) applies directly here: this is a SYNTHETIC-ONLY
bootstrap, not a claim of real predictive validity. Every label below is derived from the
wedge's OWN deterministic ground-truth rule (e.g. `distinct_applicants > 1` is exactly
`graph.py`'s hard floor for "not a benign reapplication"), so today this model mostly
learns a smoothed, continuous version of logic that is already deterministic and
auditable — its real value only appears once a pilot lender's real historical outcomes
replace this generator. Swap `_*_training_set()` for a real-outcomes loader when that
data exists; nothing downstream (the model class, the feature extractors, the escalation
gate) needs to change.

Known limitation, stated rather than hidden: class balance and dataset size here are
whatever this synthetic sweep produces, not calibrated against any real base rate.
"""

from __future__ import annotations

import datetime

from zacca_dcs.confidence.logistic_model import LogisticRegressionModel
from zacca_dcs.confidence.wedge_features import (
    contradiction_features,
    fraud_ring_features,
    guarantor_exposure_features,
)
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorExposure, GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, LoanStatus, Member
from zacca_dcs.wedges.contradiction.detector import detect
from zacca_dcs.wedges.contradiction.schema import ObservedBehavior, StatedApplication
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph, RingFlag
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal

# ── 3a fraud-ring ────────────────────────────────────────────────────────────────────────


def _apps(ids: list[str], applicant_of: dict[str, str]) -> list[Application]:
    return [
        Application(
            application_id=aid,
            applicant_pseudo_id=applicant_of[aid],
            apply_date=datetime.date(2026, 1, 1),
            device_id=f"dev-{aid}",
            sim_hash=f"sim-{aid}",
            requested_amount=1000.0,
        )
        for aid in ids
    ]


def _benign_ring(n_apps: int) -> RingFlag | None:
    ids = [f"B{i}" for i in range(n_apps)]
    apps = _apps(ids, {aid: "benign-applicant" for aid in ids})
    signals = [LinkageSignal(application_id=aid, signal_type="device", value_hash="own-device") for aid in ids]
    graph = FraudRingGraph()
    graph.ingest(apps, signals)
    rings = graph.detect_rings(min_size=2)
    return rings[0] if rings else None


def _coordinated_ring(n_distinct: int, n_shared_types: int, topology: str) -> RingFlag | None:
    ids = [f"R{i}" for i in range(n_distinct)]
    apps = _apps(ids, {aid: aid for aid in ids})
    signals: list[LinkageSignal] = []
    if topology == "clique":
        for t in range(n_shared_types):
            for aid in ids:
                signals.append(LinkageSignal(application_id=aid, signal_type=f"type{t}", value_hash=f"shared-{t}"))
    else:  # chain: only consecutive pairs share a value
        for i in range(len(ids) - 1):
            for t in range(n_shared_types):
                value = f"chain-{i}-{t}"
                signals.append(LinkageSignal(application_id=ids[i], signal_type=f"type{t}", value_hash=value))
                signals.append(LinkageSignal(application_id=ids[i + 1], signal_type=f"type{t}", value_hash=value))
    graph = FraudRingGraph()
    graph.ingest(apps, signals)
    rings = graph.detect_rings(min_size=2)
    return rings[0] if rings else None


def fraud_ring_training_set() -> tuple[list[list[float]], list[int]]:
    """label=1: a genuine multi-applicant coordinated cluster. label=0: one applicant
    reapplying from their own device — the wedge's own benign-reapplication floor."""
    X: list[list[float]] = []
    y: list[int] = []
    for n_apps in range(2, 9):
        ring = _benign_ring(n_apps)
        if ring is not None:
            X.append(fraud_ring_features(ring))
            y.append(0)
    for n_distinct in range(2, 9):
        for n_shared_types in (1, 2, 3):
            for topology in ("clique", "chain"):
                ring = _coordinated_ring(n_distinct, n_shared_types, topology)
                if ring is not None:
                    X.append(fraud_ring_features(ring))
                    y.append(1)
    return X, y


def train_fraud_ring_confidence_model() -> LogisticRegressionModel:
    X, y = fraud_ring_training_set()
    model = LogisticRegressionModel()
    model.fit(X, y)
    return model


# ── 3b cascade-risk (guarantor exposure) ──────────────────────────────────────────────────


def _member(member_id: str, savings: float) -> Member:
    return Member(member_id=member_id, join_date=datetime.date(2026, 1, 1), sub_group="grp", savings_balance=savings)


def _guarantor_exposure(*, savings: float, guaranteed_amount: float, second_guarantor: bool) -> GuarantorExposure:
    members = [_member("G", savings), _member("Borrower", 10_000)]
    loans = [Loan(loan_id="L1", borrower_id="Borrower", amount=guaranteed_amount, outstanding=guaranteed_amount, status=LoanStatus.CURRENT)]
    guarantor_share = guaranteed_amount / 2 if second_guarantor else guaranteed_amount
    links = [GuarantorLink(loan_id="L1", guarantor_id="G", guaranteed_amount=guarantor_share)]
    if second_guarantor:
        members.append(_member("G2", savings))
        links.append(GuarantorLink(loan_id="L1", guarantor_id="G2", guaranteed_amount=guarantor_share))
    graph = GuarantorGraph()
    graph.build(members, loans, links)
    return next(e for e in graph.exposures() if e.member_id == "G")


def guarantor_exposure_training_set() -> tuple[list[list[float]], list[int]]:
    """label=1: exposure_ratio >= 1.0 or a single point of failure — the wedge's own
    `over_exposed()` / `single_points_of_failure()` definitions. label=0: neither."""
    X: list[list[float]] = []
    y: list[int] = []
    for savings in (500.0, 2_000.0, 10_000.0, 50_000.0):
        for guaranteed_amount in (1_000.0, 5_000.0, 20_000.0, 100_000.0):
            for second_guarantor in (False, True):
                exposure = _guarantor_exposure(
                    savings=savings, guaranteed_amount=guaranteed_amount, second_guarantor=second_guarantor
                )
                label = 1 if (exposure.exposure_ratio >= 1.0 or exposure.single_point_of_failure) else 0
                X.append(guarantor_exposure_features(exposure))
                y.append(label)
    return X, y


def train_guarantor_exposure_confidence_model() -> LogisticRegressionModel:
    X, y = guarantor_exposure_training_set()
    model = LogisticRegressionModel()
    model.fit(X, y)
    return model


# ── 3c contradiction ─────────────────────────────────────────────────────────────────────


_SEVERITY_ORDINAL = {"low": 0, "watch": 1, "elevated": 2, "high": 3}


def contradiction_training_set() -> tuple[list[list[float]], list[int]]:
    """label=1: the flag set's worst severity is "elevated"/"high" — worth escalating.
    label=0: no flags, or "watch"-only (uncertain, not yet escalation-worthy)."""
    X: list[list[float]] = []
    y: list[int] = []
    for income_ratio in (0.8, 1.2, 1.6, 2.2, 3.5):
        for payroll_present in (True, False):
            for consistency in (0.15, 0.30, 0.5, 0.9):
                stated = StatedApplication(
                    application_id="synthetic", stated_income_monthly=60_000 * income_ratio, stated_employer="Acme"
                )
                observed = ObservedBehavior(
                    application_id="synthetic",
                    mpesa_inflow_monthly=60_000,
                    payroll_reference_present=payroll_present,
                    counterparty_consistency=consistency,
                )
                flags = detect(stated, observed)
                max_ordinal = max((_SEVERITY_ORDINAL[f.severity] for f in flags), default=0)
                X.append(contradiction_features(flags))
                y.append(1 if max_ordinal >= 2 else 0)
    return X, y


def train_contradiction_confidence_model() -> LogisticRegressionModel:
    X, y = contradiction_training_set()
    model = LogisticRegressionModel()
    model.fit(X, y)
    return model
