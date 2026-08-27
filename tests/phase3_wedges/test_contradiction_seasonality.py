"""Build Phase 3c extension — seasonality-aware contradiction detection.

Grounded in the MSME field study (100 MSMEs, Kajiado, Feb-Mar 2026): 73% report regular
cash shortages, often clustered in predictable low-demand periods. A low-season dip in
observed inflow must not read the same as an unexplained one — `business_context` widens
the tolerance for exactly that case and nothing else.
"""

from __future__ import annotations

from zacca_dcs.wedges.contradiction.detector import detect
from zacca_dcs.wedges.contradiction.schema import (
    BusinessProfile,
    ObservedBehavior,
    StatedApplication,
)


def _stated(income: float) -> StatedApplication:
    return StatedApplication(application_id="A1", stated_income_monthly=income, stated_employer="")


def _observed(inflow: float, month: int | None = None) -> ObservedBehavior:
    return ObservedBehavior(
        application_id="A1",
        mpesa_inflow_monthly=inflow,
        payroll_reference_present=True,
        counterparty_consistency=0.9,
        evaluation_month=month,
    )


def _profile(**overrides) -> BusinessProfile:
    base = dict(
        application_id="A1",
        business_type="food_vendor",
        location="Kajiado",
        record_keeping_method="notebook",
        low_season_months=[4, 11],
        low_season_factor=0.6,
    )
    base.update(overrides)
    return BusinessProfile(**base)


def test_without_business_context_behaviour_is_unchanged() -> None:
    # 100k stated vs 40k observed = 2.5x -> "elevated" exactly as the un-contextualised check.
    flags = detect(_stated(100_000), _observed(40_000, month=4))
    assert len(flags) == 1
    assert flags[0].reason_code == "INCOME_GT_INFLOW"
    assert flags[0].severity == "elevated"


def test_low_season_dip_within_expected_range_is_not_flagged() -> None:
    # A food vendor whose normal inflow is ~60k dips to 60k*0.6=36k in a known low
    # season. Stated income of 60k against that dip would look like ~1.67x without
    # adjustment (a "watch" flag) but is exactly explained by the seasonal factor.
    flags = detect(_stated(60_000), _observed(36_000, month=4), business_context=_profile())
    assert flags == []


def test_low_season_does_not_excuse_a_genuine_overstatement() -> None:
    # Even seasonally adjusted (36,000 / 0.6 = 60,000), claiming 200,000 is still wildly
    # off — the adjustment narrows the gap, it doesn't remove real contradictions.
    flags = detect(_stated(200_000), _observed(36_000, month=4), business_context=_profile())
    assert len(flags) == 1
    assert flags[0].reason_code == "INCOME_GT_INFLOW"
    assert flags[0].severity == "high"
    assert "seasonally adjusted" in flags[0].detail


def test_same_dip_outside_the_low_season_is_flagged_normally() -> None:
    # Identical inflow, but evaluation_month is NOT in low_season_months -> no adjustment.
    flags = detect(_stated(60_000), _observed(36_000, month=6), business_context=_profile())
    assert len(flags) == 1
    assert flags[0].severity == "watch"  # 60000/36000 = 1.67x, unadjusted


def test_business_context_without_a_matching_month_has_no_effect() -> None:
    flags_with_month = detect(_stated(60_000), _observed(36_000, month=None), business_context=_profile())
    flags_without_context = detect(_stated(60_000), _observed(36_000, month=None))
    assert flags_with_month == flags_without_context
