"""Build Phase 6a — deriving low_season_months/low_season_factor from real history
instead of a lender hand-entering them (docs/agentic-tool-platform-plan.md).

The food-vendor scenario here deliberately matches the fixture already used in
test_contradiction_seasonality.py and console_data.py's default example (normal month
~60,000, low-season months at ~60% of that) — recovering the exact same
low_season_months=[4, 11] / low_season_factor≈0.6 from raw observations is a real
cross-check that the derived context behaves identically to the hand-authored one.
"""

from __future__ import annotations

import pytest

from zacca_dcs.wedges.contradiction.detector import detect
from zacca_dcs.wedges.contradiction.schema import (
    BusinessProfile,
    IncomeActivity,
    ObservedBehavior,
    StatedApplication,
)
from zacca_dcs.wedges.contradiction.seasonality import (
    apply_to_business_profile,
    apply_to_income_activity,
    detect_seasonality,
)


def _food_vendor_year() -> list[tuple[int, float]]:
    normal = 60_000.0
    low = 36_000.0  # exactly 0.6 * normal, matching the established fixture
    return [(m, low if m in (4, 11) else normal) for m in range(1, 13)]


def test_detects_the_known_low_season_months_and_factor() -> None:
    result = detect_seasonality(_food_vendor_year())
    assert result.low_season_months == [4, 11]
    assert result.low_season_factor == pytest.approx(0.6, abs=1e-6)
    assert result.months_observed == 12
    assert result.data_points == 12


def test_multiple_years_of_the_same_month_are_averaged() -> None:
    two_years = _food_vendor_year() + _food_vendor_year()
    result = detect_seasonality(two_years)
    assert result.low_season_months == [4, 11]
    assert result.low_season_factor == pytest.approx(0.6, abs=1e-6)
    assert result.data_points == 24
    assert result.months_observed == 12


def test_flat_history_detects_no_seasonality() -> None:
    flat = [(m, 50_000.0) for m in range(1, 13)]
    result = detect_seasonality(flat)
    assert result.low_season_months == []
    assert result.low_season_factor == 1.0


def test_insufficient_distinct_months_returns_no_pattern_not_a_guess() -> None:
    sparse = [(1, 10_000.0), (1, 9_000.0)]  # only one distinct month, however many points
    result = detect_seasonality(sparse)
    assert result.low_season_months == []
    assert result.low_season_factor == 1.0
    assert result.months_observed == 1


def test_invalid_month_raises() -> None:
    with pytest.raises(ValueError):
        detect_seasonality([(13, 1000.0), (1, 1000.0), (2, 1000.0)])


def test_empty_observations_raises() -> None:
    with pytest.raises(ValueError):
        detect_seasonality([])


def test_apply_to_business_profile_overrides_hand_entered_values() -> None:
    profile = BusinessProfile(
        application_id="B0117",
        business_type="food_vendor",
        location="Kajiado",
        low_season_months=[6],  # a stale, hand-entered guess
        low_season_factor=0.9,
    )
    result = detect_seasonality(_food_vendor_year())
    updated = apply_to_business_profile(profile, result)

    assert updated.low_season_months == [4, 11]
    assert updated.low_season_factor == pytest.approx(0.6, abs=1e-6)
    # everything else on the profile is untouched
    assert updated.application_id == "B0117"
    assert updated.business_type == "food_vendor"


def test_apply_to_income_activity_overrides_hand_entered_values() -> None:
    activity = IncomeActivity(
        activity_type="food_vendor", expected_monthly_contribution=60_000, low_season_months=[1], low_season_factor=0.95
    )
    result = detect_seasonality(_food_vendor_year())
    updated = apply_to_income_activity(activity, result)

    assert updated.low_season_months == [4, 11]
    assert updated.low_season_factor == pytest.approx(0.6, abs=1e-6)
    assert updated.expected_monthly_contribution == 60_000


def test_derived_business_context_behaves_identically_to_the_hand_authored_one_in_detect() -> None:
    """End-to-end: the same seasonal dip that a hand-authored BusinessProfile already
    explains away (test_contradiction_seasonality.py) is explained away just as well
    when the context is derived from real history instead."""
    profile = BusinessProfile(application_id="A1", business_type="food_vendor", location="Kajiado")
    result = detect_seasonality(_food_vendor_year())
    derived = apply_to_business_profile(profile, result)

    stated = StatedApplication(application_id="A1", stated_income_monthly=60_000, stated_employer="")
    observed = ObservedBehavior(
        application_id="A1", mpesa_inflow_monthly=36_000, payroll_reference_present=True,
        counterparty_consistency=0.9, evaluation_month=4,
    )
    flags = detect(stated, observed, business_context=derived)
    assert flags == []


def test_seasonality_result_has_no_credit_or_score_field() -> None:
    """CLEANROOM.md §3 boundary: this is a descriptive statistic about a business's own
    pattern, never a credit signal — no PD/score/limit field should ever be added here."""
    result = detect_seasonality(_food_vendor_year())
    forbidden = {"credit_score", "pd", "dcs", "credit_limit", "approved", "decision"}
    assert forbidden.isdisjoint(vars(result).keys())
