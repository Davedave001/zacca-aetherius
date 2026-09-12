"""Build Phase 3 extension — livestock output/asset-growth forecasting.

"How many cows will this farmer have in two years": a deterministic, closed-form
projection (births minus deaths, compounded), not a trained model — every assertion
here traces to arithmetic stated in `livestock.py`'s own docstring, not a fitted curve.
"""

from __future__ import annotations

from zacca_dcs.output_forecast.livestock import forecast_herd
from zacca_dcs.output_forecast.schema import HerdProfile


def _profile(**overrides) -> HerdProfile:
    base = {
        "application_id": "F1",
        "mature_female_count": 10,
        "immature_female_count": 0,
        "expectant_count": 0,
        "avg_monthly_milk_yield_per_mature": 0.0,
        "milk_price_per_litre": 0.0,
        "annual_calving_rate": 0.0,
        "annual_mortality_rate": 0.0,
        "months_to_maturity": 24,
        "gestation_months": 9,
    }
    base.update(overrides)
    return HerdProfile(**base)


def _at(points, month):
    return next(p for p in points if p.month_offset == month)


def test_forecast_length_covers_the_full_horizon_inclusive() -> None:
    points = forecast_herd(_profile(), horizon_months=24)
    assert [p.month_offset for p in points] == list(range(25))


def test_expectant_cows_calve_at_the_gestation_month_as_female_calves() -> None:
    """4 expectant cows, 50% female share -> 2.0 new female calves become visible in
    the immature count exactly at month = gestation_months, with no other growth
    source active (calving_rate=0)."""
    profile = _profile(expectant_count=4, gestation_months=9)
    points = forecast_herd(profile, horizon_months=9)
    assert _at(points, 8).immature_female_count == 0.0
    assert _at(points, 9).immature_female_count == 2.0


def test_calves_mature_into_breeding_stock_after_months_to_maturity() -> None:
    """The 2.0 female calves from the previous test enter the maturity queue at month 9
    needing 24 more months -> visible in mature_female_count at month 33, not before."""
    profile = _profile(expectant_count=4, gestation_months=9, months_to_maturity=24)
    points = forecast_herd(profile, horizon_months=33)
    assert _at(points, 32).mature_female_count == 10.0
    assert _at(points, 33).mature_female_count == 12.0


def test_more_expectant_cows_produce_proportionally_more_calves() -> None:
    low = forecast_herd(_profile(expectant_count=2), horizon_months=9)
    high = forecast_herd(_profile(expectant_count=8), horizon_months=9)
    assert _at(high, 9).immature_female_count > _at(low, 9).immature_female_count
    assert _at(low, 9).immature_female_count == 1.0
    assert _at(high, 9).immature_female_count == 4.0


def test_zero_calving_rate_and_zero_starting_stock_never_grows() -> None:
    profile = _profile(annual_calving_rate=0.0, expectant_count=0, immature_female_count=0)
    points = forecast_herd(profile, horizon_months=36)
    assert all(p.mature_female_count == 10.0 for p in points)
    assert all(p.immature_female_count == 0.0 for p in points)


def test_ongoing_calving_rate_eventually_grows_the_immature_population() -> None:
    zero_rate = forecast_herd(_profile(annual_calving_rate=0.0), horizon_months=12)
    positive_rate = forecast_herd(_profile(annual_calving_rate=1.2), horizon_months=12)
    assert _at(zero_rate, 12).immature_female_count == 0.0
    assert _at(positive_rate, 12).immature_female_count > 0.0


def test_mortality_shrinks_the_herd_relative_to_a_zero_mortality_baseline() -> None:
    no_mortality = forecast_herd(_profile(annual_mortality_rate=0.0), horizon_months=12)
    with_mortality = forecast_herd(_profile(annual_mortality_rate=0.5), horizon_months=12)
    assert _at(no_mortality, 12).mature_female_count == 10.0
    assert _at(with_mortality, 12).mature_female_count < 10.0


def test_milk_income_is_output_times_price() -> None:
    profile = _profile(mature_female_count=5, avg_monthly_milk_yield_per_mature=20.0, milk_price_per_litre=50.0)
    point = forecast_herd(profile, horizon_months=0)[0]
    assert point.projected_monthly_milk_output_litres == 100.0
    assert point.projected_monthly_milk_income == 5_000.0


def test_herd_profile_has_no_credit_or_score_field() -> None:
    """CLEANROOM.md §3 boundary check: this schema describes a physical asset, never a
    credit signal — no PD/score/limit field should ever be added here."""
    profile = _profile()
    forbidden = {"credit_score", "pd", "dcs", "credit_limit", "approved", "decision"}
    assert forbidden.isdisjoint(vars(profile).keys())
