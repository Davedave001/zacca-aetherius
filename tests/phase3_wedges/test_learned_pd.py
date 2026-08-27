"""Build Phase 3 extension — segment-level learned PD estimation.

Validates that the learned model discriminates in the direction its documented synthetic
scenarios encode (digital-lender/high-growth/short-tenure segments riskier than seasoned
SACCO segments), stays a valid probability, is deterministic, and plugs cleanly into
`simulate_portfolio_losses` as a `mean_pd` estimate.

Also enforces the compliance boundary directly: this module must never expose or accept a
per-borrower field — its unit of analysis is always a segment.
"""

from __future__ import annotations

import pytest

from zacca_dcs.portfolio_risk.learned_pd import (
    estimate_segment_pd,
    segment_features,
    segment_pd_training_set,
    train_segment_pd_model,
)
from zacca_dcs.portfolio_risk.schema import PortfolioAssumptions, SegmentProfile
from zacca_dcs.portfolio_risk.simulation import simulate_portfolio_losses


@pytest.fixture(scope="module")
def model():
    return train_segment_pd_model()


def _sacco_low_risk() -> SegmentProfile:
    return SegmentProfile(
        institution_type="sacco",
        avg_loan_size=30_000,
        avg_tenure_months=6,
        historical_late_payment_rate=0.03,
        portfolio_growth_rate_pct=2.0,
    )


def _digital_lender_high_risk() -> SegmentProfile:
    return SegmentProfile(
        institution_type="digital_lender",
        avg_loan_size=8_000,
        avg_tenure_months=1,
        historical_late_payment_rate=0.25,
        portfolio_growth_rate_pct=60.0,
    )


def test_estimated_pd_is_a_valid_probability(model) -> None:
    for segment in (_sacco_low_risk(), _digital_lender_high_risk()):
        pd = estimate_segment_pd(segment, model=model)
        assert 0.0 <= pd <= 1.0


def test_digital_lender_high_risk_segment_scores_higher_than_seasoned_sacco(model) -> None:
    low = estimate_segment_pd(_sacco_low_risk(), model=model)
    high = estimate_segment_pd(_digital_lender_high_risk(), model=model)
    assert high > low


def test_higher_historical_late_payment_rate_raises_estimated_pd_within_same_segment(model) -> None:
    steady = SegmentProfile(
        institution_type="mfi", avg_loan_size=40_000, avg_tenure_months=9,
        historical_late_payment_rate=0.05, portfolio_growth_rate_pct=5.0,
    )
    deteriorating = SegmentProfile(
        institution_type="mfi", avg_loan_size=40_000, avg_tenure_months=9,
        historical_late_payment_rate=0.30, portfolio_growth_rate_pct=5.0,
    )
    assert estimate_segment_pd(deteriorating, model=model) > estimate_segment_pd(steady, model=model)


def test_training_is_deterministic_given_the_default_seed() -> None:
    model_a = train_segment_pd_model()
    model_b = train_segment_pd_model()
    segment = _digital_lender_high_risk()
    assert estimate_segment_pd(segment, model=model_a) == estimate_segment_pd(segment, model=model_b)


def test_training_set_has_matching_feature_and_label_counts() -> None:
    X, y = segment_pd_training_set(loans_per_scenario=50)
    assert len(X) == len(y)
    assert all(len(row) == len(segment_features(_sacco_low_risk())) for row in X)


def test_segment_profile_has_no_individual_borrower_field() -> None:
    """CLEANROOM.md §3 boundary, enforced structurally: no per-borrower field, ever."""
    segment = _sacco_low_risk()
    forbidden = {"borrower_id", "application_id", "credit_score", "dcs", "credit_limit", "member_id"}
    assert forbidden.isdisjoint(vars(segment).keys())


def test_estimated_segment_pd_plugs_into_the_portfolio_simulation(model) -> None:
    """The estimate is a drop-in for a lender-supplied `mean_pd`, nothing more."""
    estimated_pd = estimate_segment_pd(_digital_lender_high_risk(), model=model)
    assumptions = PortfolioAssumptions(n_loans=500, avg_loan_size=15_000, mean_pd=estimated_pd)
    profile = simulate_portfolio_losses(assumptions, n_simulations=500, seed=1)
    assert profile.expected_loss >= 0.0
