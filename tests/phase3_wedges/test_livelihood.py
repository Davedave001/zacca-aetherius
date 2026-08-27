"""Build Phase 3c extension — multi-activity livelihood visibility.

Field context: a "structured SACCO borrower" (salaried teacher / gov employee) very
often also farms, keeps livestock, or runs a side stall — a lender that only sees the
salary is seeing a fraction of real repayment capacity. `combined_business_context()`
blends a borrower's full `LivelihoodProfile` into the single `BusinessProfile` shape
`detect()` already knows how to use, so a stable salary dampens a small side activity's
seasonality (and vice versa) instead of either one being evaluated alone.
"""

from __future__ import annotations

from zacca_dcs.wedges.contradiction.detector import detect
from zacca_dcs.wedges.contradiction.livelihood import combined_business_context
from zacca_dcs.wedges.contradiction.schema import (
    IncomeActivity,
    LivelihoodProfile,
    ObservedBehavior,
    StatedApplication,
)


def _salary(amount: float = 60_000) -> IncomeActivity:
    return IncomeActivity(activity_type="formal_employment", expected_monthly_contribution=amount)


def _dairy(*, amount: float = 20_000, low_season_months=None, low_season_factor: float = 0.5, input_cost: float = 2_000) -> IncomeActivity:
    return IncomeActivity(
        activity_type="dairy_farming",
        expected_monthly_contribution=amount,
        input_cost_monthly=input_cost,
        low_season_months=low_season_months or [1, 2],
        low_season_factor=low_season_factor,
    )


def _coffee(*, amount: float = 30_000, low_season_months=None, low_season_factor: float = 0.3, input_cost: float = 5_000) -> IncomeActivity:
    return IncomeActivity(
        activity_type="coffee_farming",
        expected_monthly_contribution=amount,
        input_cost_monthly=input_cost,
        low_season_months=low_season_months or [4, 5],
        low_season_factor=low_season_factor,
    )


def test_single_non_seasonal_activity_is_never_in_low_season() -> None:
    profile = LivelihoodProfile(application_id="A1", activities=[_salary()])
    ctx = combined_business_context(profile, evaluation_month=1)
    assert ctx.low_season_months == []
    assert ctx.low_season_factor == 1.0


def test_evaluation_month_none_falls_back_to_no_adjustment() -> None:
    profile = LivelihoodProfile(application_id="A1", activities=[_salary(), _dairy()])
    ctx = combined_business_context(profile, evaluation_month=None)
    assert ctx.low_season_months == []


def test_a_small_seasonal_side_activity_is_dampened_by_a_stable_salary() -> None:
    """Dairy alone dips to net (20000*0.5 - 2000)=8000 vs normal net 18000 -> factor 0.44.
    Blended with a 60,000 stable salary, the dip should be far shallower than that."""
    dairy_only = LivelihoodProfile(application_id="A1", activities=[_dairy()])
    blended = LivelihoodProfile(application_id="A1", activities=[_salary(), _dairy()])

    dairy_only_ctx = combined_business_context(dairy_only, evaluation_month=1)
    blended_ctx = combined_business_context(blended, evaluation_month=1)

    assert blended_ctx.low_season_factor > dairy_only_ctx.low_season_factor


def test_multiple_concurrent_low_season_activities_compound() -> None:
    # Both dairy (months 1,2) and coffee (months 4,5) dip in month... they don't overlap
    # here, so pick a scenario where only coffee dips and confirm its own math, then a
    # separate scenario where we construct overlap via custom months.
    profile = LivelihoodProfile(
        application_id="A1",
        activities=[
            _dairy(low_season_months=[6], low_season_factor=0.5, amount=20_000, input_cost=2_000),
            _coffee(low_season_months=[6], low_season_factor=0.3, amount=30_000, input_cost=5_000),
        ],
    )
    ctx = combined_business_context(profile, evaluation_month=6)
    # normal net: dairy (20000-2000)=18000, coffee (30000-5000)=25000 -> total 43000
    # low-season net: dairy (20000*0.5-2000)=8000, coffee (30000*0.3-5000)=4000 -> total 12000
    expected_factor = 12_000 / 43_000
    assert ctx.low_season_months == [6]
    assert abs(ctx.low_season_factor - expected_factor) < 1e-9


def test_all_zero_contributions_does_not_divide_by_zero() -> None:
    profile = LivelihoodProfile(
        application_id="A1",
        activities=[IncomeActivity(activity_type="dairy_farming", expected_monthly_contribution=0.0)],
    )
    ctx = combined_business_context(profile, evaluation_month=1)
    assert ctx.low_season_months == []


def test_input_costs_exceeding_low_season_gross_still_yields_a_valid_positive_factor() -> None:
    profile = LivelihoodProfile(
        application_id="A1",
        activities=[_coffee(amount=10_000, input_cost=9_000, low_season_factor=0.1, low_season_months=[4])],
    )
    ctx = combined_business_context(profile, evaluation_month=4)
    # low-season gross 10000*0.1=1000, minus 9000 cost -> net clamped to 0, factor -> ~0
    # but must stay a valid BusinessProfile (low_season_factor > 0).
    assert 0.0 < ctx.low_season_factor < 0.01


def test_blended_context_integrates_with_detect_exactly_like_a_plain_business_profile() -> None:
    """End-to-end: a livelihood-derived context should widen tolerance for a genuine
    seasonal dip the same way a hand-authored BusinessProfile already does."""
    profile = LivelihoodProfile(application_id="A1", activities=[_salary(amount=0), _dairy(amount=60_000, input_cost=0, low_season_factor=0.6, low_season_months=[4])])
    ctx = combined_business_context(profile, evaluation_month=4)

    stated = StatedApplication(application_id="A1", stated_income_monthly=60_000, stated_employer="")
    observed = ObservedBehavior(
        application_id="A1", mpesa_inflow_monthly=36_000, payroll_reference_present=True,
        counterparty_consistency=0.9, evaluation_month=4,
    )
    flags = detect(stated, observed, business_context=ctx)
    assert flags == []
