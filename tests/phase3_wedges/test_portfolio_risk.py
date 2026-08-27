"""Build Phase 3 extension — portfolio-level macro-adjusted Monte Carlo risk simulation.

Validates against the Zacca Credit Intelligence & Forecasting Engine brief's own worked
example (3,000 loans, avg 120,000 KES, mean PD 15%, LGD 50% -> reported expected loss
26.9M KES): the analytical expectation for that input is n*pd*avg_loan*lgd = 27.0M KES,
which this simulation should converge to under Monte Carlo noise.

Also enforces the compliance boundary directly: this module must never expose a
per-borrower field.
"""

from __future__ import annotations

import pytest

from zacca_dcs.portfolio_risk.macro import MacroIndicatorsConnector, macro_adjusted_pd
from zacca_dcs.portfolio_risk.schema import MacroIndicators, PortfolioAssumptions
from zacca_dcs.portfolio_risk.simulation import simulate_portfolio_losses


def test_expected_loss_matches_the_analytical_value_from_the_source_brief() -> None:
    assumptions = PortfolioAssumptions(
        n_loans=3000, avg_loan_size=120_000, mean_pd=0.15, loss_given_default=0.5
    )
    profile = simulate_portfolio_losses(assumptions, n_simulations=2000, seed=42)

    analytical_expected_loss = 3000 * 0.15 * 120_000 * 0.5  # 27,000,000
    assert profile.expected_loss == pytest.approx(analytical_expected_loss, rel=0.05)


def test_var_ordering_is_sane() -> None:
    assumptions = PortfolioAssumptions(
        n_loans=1000, avg_loan_size=100_000, mean_pd=0.10, loss_given_default=0.5
    )
    profile = simulate_portfolio_losses(assumptions, n_simulations=2000, seed=1)

    assert profile.expected_loss < profile.value_at_risk_95 < profile.value_at_risk_99


def test_simulation_is_deterministic_given_a_seed() -> None:
    assumptions = PortfolioAssumptions(n_loans=500, avg_loan_size=50_000, mean_pd=0.08)
    a = simulate_portfolio_losses(assumptions, n_simulations=500, seed=7)
    b = simulate_portfolio_losses(assumptions, n_simulations=500, seed=7)
    assert a == b


def test_higher_mean_pd_produces_higher_expected_loss() -> None:
    low = simulate_portfolio_losses(
        PortfolioAssumptions(n_loans=1000, avg_loan_size=100_000, mean_pd=0.05),
        n_simulations=1500,
        seed=3,
    )
    high = simulate_portfolio_losses(
        PortfolioAssumptions(n_loans=1000, avg_loan_size=100_000, mean_pd=0.25),
        n_simulations=1500,
        seed=3,
    )
    assert high.expected_loss > low.expected_loss


def test_portfolio_risk_profile_has_no_individual_borrower_field() -> None:
    """CLEANROOM.md §3 boundary, enforced structurally: no per-borrower field, ever."""
    assumptions = PortfolioAssumptions(n_loans=100, avg_loan_size=50_000, mean_pd=0.1)
    profile = simulate_portfolio_losses(assumptions, n_simulations=100, seed=1)
    forbidden = {"borrower_id", "application_id", "credit_score", "dcs", "credit_limit", "pd"}
    assert forbidden.isdisjoint(vars(profile).keys())


# ── macro adjustment ─────────────────────────────────────────────────────────────────────


def test_high_inflation_and_high_policy_rate_stack_additively() -> None:
    calm = MacroIndicators(as_of="2025-06", inflation_rate_pct=5.0, cbk_policy_rate_pct=9.0)
    stressed = MacroIndicators(as_of="2026-06", inflation_rate_pct=11.0, cbk_policy_rate_pct=14.0)

    calm_pd = macro_adjusted_pd(0.10, calm)
    stressed_pd = macro_adjusted_pd(0.10, stressed)

    assert calm_pd == pytest.approx(0.10)  # below every band -> no adjustment
    assert stressed_pd == pytest.approx(0.10 * (1 + 0.20 + 0.15))  # both top bands stack


def test_macro_adjusted_pd_is_clamped_to_a_valid_probability() -> None:
    extreme = MacroIndicators(as_of="2026-06", inflation_rate_pct=50.0, cbk_policy_rate_pct=30.0)
    assert macro_adjusted_pd(0.9, extreme) == 1.0


def _macro_consent():
    from zacca_dcs.governance.consent import ConsentRecord

    return ConsentRecord(subject_pseudo_id="portfolio", lawful_basis="consent", scope=["macro"], granted=True)


def test_macro_connector_missing_snapshot_is_zero_confidence() -> None:
    connector = MacroIndicatorsConnector(snapshots={})
    result = connector.retrieve(consent=_macro_consent(), as_of="2026-06")
    assert result.confidence == 0.0
    assert result.metadata["found"] is False


def test_macro_connector_returns_public_data_at_full_confidence() -> None:
    connector = MacroIndicatorsConnector(
        snapshots={"2026-06": {"inflation_rate_pct": 7.5, "cbk_policy_rate_pct": 10.5}}
    )
    result = connector.retrieve(consent=_macro_consent(), as_of="2026-06")
    assert result.confidence == 1.0
    assert result.payload["inflation_rate_pct"] == 7.5
