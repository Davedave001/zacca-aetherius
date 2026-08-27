"""Data schema — livestock output/asset-growth forecasting.

Forward-looking PHYSICAL ASSET context, not a credit signal: a `HerdProfile` describes
one applicant's current livestock holding — how many animals are already productive, how
many are still immature, and how many are already pregnant and expected to calve. This
is descriptive input data about an asset base, the same category as
`ObservedBehavior.mpesa_inflow_monthly` or `BusinessProfile`'s business context —
already-legitimate per-applicant context elsewhere in this codebase — never a credit
score, PD, or approve/deny signal itself. Its output (`livestock.forecast_herd()`) is a
projected herd-size/output time series, for an underwriter reviewing a multi-year
agricultural loan to see whether the borrower's asset base is growing, not a number fed
back into any scoring.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class HerdProfile(BaseModel):
    application_id: str
    livestock_type: str = "dairy_cattle"  # extensible field; only dairy_cattle math exists today
    mature_female_count: int = Field(ge=0)
    immature_female_count: int = Field(0, ge=0)
    # Already pregnant, expected to calve in `gestation_months` — the concrete,
    # field-verifiable fact ("expectant cows") a forecast should ground on first, before
    # layering an assumed ongoing breeding rate on top.
    expectant_count: int = Field(0, ge=0)
    avg_monthly_milk_yield_per_mature: float = Field(0.0, ge=0.0)  # litres/month, per productive animal
    milk_price_per_litre: float = Field(0.0, ge=0.0)
    annual_calving_rate: float = Field(0.7, ge=0.0, le=2.0)  # calves per mature female per year, herd average
    annual_mortality_rate: float = Field(0.05, ge=0.0, le=1.0)  # herd-wide annual loss rate
    months_to_maturity: int = Field(24, gt=0)  # months a calf needs before becoming productive
    gestation_months: int = Field(9, gt=0)  # months until an "expectant" animal calves
