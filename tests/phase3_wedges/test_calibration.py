"""Build Phase 3 — threshold calibration against a synthetic labelled book.

PHASES.md's open Phase 3 item: "Calibrate 3a/3b/3c threshold constants against a
synthetic labelled book (bands are defensible defaults, not yet measured)."

Scope and an explicit caveat, so this isn't over-claimed:
  - Each wedge's existing unit tests already pin exact threshold boundaries on small,
    hand-picked examples. What's missing — and what this file adds — is a bulk,
    labelled synthetic "book" per wedge (a background population plus deliberately
    planted positives) so the thresholds are checked for RECALL (planted positives get
    caught) and PRECISION (the clean background doesn't get flagged) at something closer
    to book scale, not just at individual boundary values.
  - This is calibration against SYNTHETIC data only (CLEANROOM.md: no real data in
    tests). It is NOT the pilot success-bar back-test (+8 Gini points, ≥60% of
    defaulters flagged ≥30 days early, plan §9) — that requires real historical
    outcomes and happens once a pilot lender's data is available. This file establishes
    that the wedges' internal logic behaves sensibly at scale; it doesn't substitute for
    that later, real back-test.
"""

from __future__ import annotations

import datetime
import random

from zacca_dcs.wedges.cascade_risk.cascade_sim import capital_readiness, simulate_default
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, LoanStatus, Member
from zacca_dcs.wedges.contradiction.detector import detect
from zacca_dcs.wedges.contradiction.schema import ObservedBehavior, StatedApplication
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal

_SEED = 1234  # matches conftest.py's synthetic_seed fixture value


# ═════════════════════════════════════════════════════════════════════════════════════
# 3a — loan-stacking / fraud-ring
# ═════════════════════════════════════════════════════════════════════════════════════


def _app(app_id: str, applicant: str) -> Application:
    return Application(
        application_id=app_id,
        applicant_pseudo_id=applicant,
        apply_date=datetime.date(2026, 1, 1),
        device_id=f"dev-{app_id}",
        sim_hash=f"sim-{app_id}",
        requested_amount=1000.0,
    )


def _sig(app_id: str, signal_type: str, value_hash: str) -> LinkageSignal:
    return LinkageSignal(application_id=app_id, signal_type=signal_type, value_hash=value_hash)


def _build_synthetic_fraud_book(seed: int, *, n_clean: int = 40, n_rings: int = 3):
    """A background of n_clean unlinked applicants, n_rings planted coordinated rings
    (shared device + M-Pesa ref across 3-6 distinct applicants each), one benign
    reapplication cluster (one applicant, one device, many applications — must NOT read
    as fraud), and one planted large single-device fan-out syndicate."""
    rng = random.Random(seed)
    apps: list[Application] = []
    signals: list[LinkageSignal] = []

    clean_ids = [f"C{i}" for i in range(n_clean)]
    apps += [_app(cid, applicant=cid) for cid in clean_ids]

    rings: list[list[str]] = []
    for r in range(n_rings):
        size = rng.randint(3, 6)
        ring_ids = [f"R{r}_{k}" for k in range(size)]
        shared_device, shared_mpesa = f"ring{r}-device", f"ring{r}-mpesa"
        for aid in ring_ids:
            apps.append(_app(aid, applicant=aid))
            signals.append(_sig(aid, "device", shared_device))
            signals.append(_sig(aid, "mpesa", shared_mpesa))
        rings.append(ring_ids)

    benign_ids = [f"B{k}" for k in range(4)]
    for aid in benign_ids:
        apps.append(_app(aid, applicant="benign-applicant"))
        signals.append(_sig(aid, "device", "benign-own-device"))

    fanout_ids = [f"F{k}" for k in range(8)]
    for aid in fanout_ids:
        apps.append(_app(aid, applicant=aid))
        signals.append(_sig(aid, "device", "syndicate-device"))

    return apps, signals, {
        "rings": rings,
        "benign": benign_ids,
        "clean": clean_ids,
        "fanout": fanout_ids,
    }


def test_fraud_ring_recalls_every_planted_ring_with_no_false_positives_on_clean_book() -> None:
    apps, signals, truth = _build_synthetic_fraud_book(_SEED)
    graph = FraudRingGraph()
    graph.ingest(apps, signals)
    rings = graph.detect_rings(min_fanout_applicants=3)

    by_members = {tuple(sorted(r.member_application_ids)): r for r in rings}

    for ring_ids in truth["rings"]:
        key = tuple(sorted(ring_ids))
        assert key in by_members, f"planted ring {ring_ids} was not detected as its own cluster"
        assert by_members[key].severity in {"watch", "elevated", "high"}, (
            f"planted ring {ring_ids} banded {by_members[key].severity!r} — below the escalation floor"
        )

    benign_key = tuple(sorted(truth["benign"]))
    assert by_members[benign_key].severity == "low"  # one applicant reapplying is not a ring

    flagged_app_ids = {aid for r in rings for aid in r.member_application_ids}
    leaked_clean = set(truth["clean"]) & flagged_app_ids
    assert not leaked_clean, f"clean applicants with no shared signal ended up in a cluster: {leaked_clean}"


def test_fraud_ring_fanout_detection_recalls_the_planted_syndicate() -> None:
    apps, signals, truth = _build_synthetic_fraud_book(_SEED)
    graph = FraudRingGraph()
    graph.ingest(apps, signals)

    fanouts = graph.detect_fanouts(min_applicants=3, focus_signal_types=("device",))
    by_value = {f.value_ref: f for f in fanouts}

    assert "device:syndicate-device" in by_value
    assert by_value["device:syndicate-device"].distinct_applicants == len(truth["fanout"])
    assert by_value["device:syndicate-device"].severity in {"elevated", "high"}
    # The benign single-applicant reapplication must NOT surface as a fan-out.
    assert "device:benign-own-device" not in by_value


# ═════════════════════════════════════════════════════════════════════════════════════
# 3b — SACCO/chama cascade-risk
# ═════════════════════════════════════════════════════════════════════════════════════


def _member(mid: str, savings: float) -> Member:
    return Member(member_id=mid, join_date=datetime.date(2026, 1, 1), sub_group="grp", savings_balance=savings)


def _loan(loan_id: str, borrower: str, amount: float) -> Loan:
    return Loan(loan_id=loan_id, borrower_id=borrower, amount=amount, outstanding=amount, status=LoanStatus.CURRENT)


def _link(loan_id: str, guarantor: str, amount: float) -> GuarantorLink:
    return GuarantorLink(loan_id=loan_id, guarantor_id=guarantor, guaranteed_amount=amount)


def _diversified_group(rng: random.Random, *, n: int = 10):
    """Every loan double-guaranteed, guarantee amounts well inside guarantor capacity —
    the "healthy SACCO" background a calibrated model must NOT flag."""
    members = [_member(f"D{i}", savings=rng.uniform(40_000, 60_000)) for i in range(n)]
    loans, links = [], []
    for i in range(n):
        amount = rng.uniform(15_000, 25_000)
        loan_id = f"DL{i}"
        loans.append(_loan(loan_id, f"D{i}", amount))
        links.append(_link(loan_id, f"D{(i + 1) % n}", amount / 2))
        links.append(_link(loan_id, f"D{(i + 2) % n}", amount / 2))
    return members, loans, links


def _fragile_chain():
    """F0 borrows, solely guaranteed by thin-savings F1; F1 borrows, solely guaranteed
    by deep-savings F2. F1 is the planted over-exposure / single point of failure."""
    members = [_member("F0", 30_000), _member("F1", 2_000), _member("F2", 30_000)]
    loans = [_loan("FL0", "F0", 15_000), _loan("FL1", "F1", 5_000)]
    links = [_link("FL0", "F1", 15_000), _link("FL1", "F2", 5_000)]
    return members, loans, links


def test_diversified_group_never_flags_over_exposure_or_spof_across_seeds() -> None:
    for seed in (1, _SEED, 9999):
        members, loans, links = _diversified_group(random.Random(seed))
        graph = GuarantorGraph()
        graph.build(members, loans, links)

        assert graph.over_exposed() == [], f"seed {seed}: healthy book flagged over-exposure"
        assert graph.single_points_of_failure() == [], f"seed {seed}: healthy book flagged a SPOF"

        readiness = capital_readiness(graph)
        assert readiness.resilience_score in {"A", "B"}, f"seed {seed}: got {readiness.resilience_score!r}"
        assert readiness.cascade_exposure_pct == 0.0


def test_fragile_chain_is_flagged_over_exposed_spof_and_cascades() -> None:
    members, loans, links = _fragile_chain()
    graph = GuarantorGraph()
    graph.build(members, loans, links)

    over_exposed_ids = {e.member_id for e in graph.over_exposed()}
    assert "F1" in over_exposed_ids  # guarantees 15,000 on 2,000 savings

    spof_ids = {e.member_id for e in graph.single_points_of_failure()}
    assert {"F1", "F2"} <= spof_ids

    result = simulate_default(graph, "F0")
    assert "F1" in result.defaulted_members
    assert result.waves >= 2  # F0 -> F1 fails -> F1's own loan calls F2

    readiness = capital_readiness(graph)
    assert readiness.resilience_score in {"C", "D"}


# ═════════════════════════════════════════════════════════════════════════════════════
# 3c — application-vs-behaviour contradiction
# ═════════════════════════════════════════════════════════════════════════════════════


def _clean_case(i: int, rng: random.Random) -> tuple[StatedApplication, ObservedBehavior]:
    income = rng.uniform(30_000, 80_000)
    inflow = income * rng.uniform(0.8, 1.3)  # ratio stays under the 1.5x "watch" floor
    return (
        StatedApplication(application_id=f"clean-{i}", stated_income_monthly=income, stated_employer="Acme Ltd"),
        ObservedBehavior(
            application_id=f"clean-{i}",
            mpesa_inflow_monthly=inflow,
            payroll_reference_present=True,
            counterparty_consistency=rng.uniform(0.45, 0.95),
        ),
    )


def _contradictory_case(i: int, rng: random.Random) -> tuple[StatedApplication, ObservedBehavior]:
    income = rng.uniform(150_000, 300_000)
    inflow = income / rng.uniform(3.5, 6.0)  # ratio comfortably past the 3.0x "high" floor
    return (
        StatedApplication(application_id=f"bad-{i}", stated_income_monthly=income, stated_employer="Acme Ltd"),
        ObservedBehavior(
            application_id=f"bad-{i}",
            mpesa_inflow_monthly=inflow,
            payroll_reference_present=False,
            counterparty_consistency=rng.uniform(0.05, 0.20),
        ),
    )


def test_contradiction_detector_recalls_planted_cases_with_no_false_positives() -> None:
    rng = random.Random(_SEED)
    clean_cases = [_clean_case(i, rng) for i in range(30)]
    bad_cases = [_contradictory_case(i, rng) for i in range(30)]

    false_positives = [s.application_id for s, o in clean_cases if detect(s, o)]
    assert false_positives == [], f"clean cases incorrectly flagged: {false_positives}"

    missed = [s.application_id for s, o in bad_cases if not detect(s, o)]
    assert missed == [], f"planted contradictions missed entirely: {missed}"

    for stated, observed in bad_cases:
        flags = detect(stated, observed)
        codes = {f.reason_code for f in flags}
        assert codes == {"INCOME_GT_INFLOW", "EMPLOYER_NO_PAYROLL", "IRREGULAR_COUNTERPARTY"}
        assert all(f.severity in {"elevated", "high"} for f in flags)
