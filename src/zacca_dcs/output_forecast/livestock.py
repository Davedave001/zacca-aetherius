"""Deterministic, month-by-month output forecast for a livestock-based income activity —
"how many cows will this farmer have in two years" as transparent, closed-form
arithmetic, not a trained model. Unlike confidence/ and portfolio_risk/learned_pd.py,
there is no synthetic bootstrap to swap out later: herd growth is births minus deaths,
compounded — every number in the projection traces back to one of the `HerdProfile`'s
own fields (current composition, the already-known "expectant" count, or an assumed
calving/mortality rate), never a black box.

Signal, not verdict (CLEANROOM.md §3): this is asset-growth context for an underwriter
reviewing a multi-year agricultural loan, not a credit score, PD, or approve/deny — same
boundary `simulation.py` and `learned_pd.py` state for their own outputs.

Modeling assumptions, stated rather than buried in the arithmetic:
  - Newborn calves are assumed 50/50 male/female (standard livestock sex-ratio
    convention) — only the female half re-enters the herd as future breeding/milk stock.
  - An existing immature cohort's individual ages are unknown, so it's spread evenly
    across the maturity window rather than assumed newborn or assumed about to mature.
  - Mortality is applied uniformly across mature and immature stock, once per month,
    AFTER that month's births/maturation are applied — an approximation, not a measured
    age-specific mortality curve.
  - New pregnancies each month are computed from that month's post-maturation,
    pre-mortality mature headcount (`annual_calving_rate / 12`), independent of animals
    already known to be expectant, which calve on their own already-elapsed timeline.
"""

from __future__ import annotations

from dataclasses import dataclass

from zacca_dcs.output_forecast.schema import HerdProfile

_FEMALE_CALF_SHARE = 0.5


@dataclass
class HerdForecastPoint:
    month_offset: int
    mature_female_count: float
    immature_female_count: float
    projected_monthly_milk_output_litres: float
    projected_monthly_milk_income: float


def forecast_herd(profile: HerdProfile, *, horizon_months: int = 24) -> list[HerdForecastPoint]:
    """Project herd composition and milk output/income month by month from `profile`'s
    current snapshot out to `horizon_months`, inclusive of month 0 (today).

    Internally tracks two FIFO cohort queues indexed by "months remaining": one for
    animals currently pregnant (`gestation_months` long) and one for animals currently
    immature (`months_to_maturity` long) — each month, the front of a queue resolves
    (a birth, or a maturation) and a new entry joins the back.
    """
    mature = float(profile.mature_female_count)

    immature_queue = [0.0] * profile.months_to_maturity
    if profile.immature_female_count:
        # Ages within the existing immature cohort aren't known — spread evenly across
        # the maturity window rather than assuming any particular age distribution.
        immature_queue = [profile.immature_female_count / profile.months_to_maturity] * profile.months_to_maturity

    pregnancy_queue = [0.0] * profile.gestation_months
    if profile.expectant_count:
        pregnancy_queue[-1] = float(profile.expectant_count)

    monthly_mortality = profile.annual_mortality_rate / 12.0
    monthly_calving_rate = profile.annual_calving_rate / 12.0

    points: list[HerdForecastPoint] = []
    for month in range(horizon_months + 1):
        milk_output = mature * profile.avg_monthly_milk_yield_per_mature
        points.append(
            HerdForecastPoint(
                month_offset=month,
                mature_female_count=round(mature, 2),
                immature_female_count=round(sum(immature_queue), 2),
                projected_monthly_milk_output_litres=round(milk_output, 1),
                projected_monthly_milk_income=round(milk_output * profile.milk_price_per_litre, 2),
            )
        )
        if month == horizon_months:
            break

        due_this_month = pregnancy_queue.pop(0)
        pregnancy_queue.append(0.0)
        new_female_calves = due_this_month * _FEMALE_CALF_SHARE

        newly_mature = immature_queue.pop(0)
        immature_queue.append(new_female_calves)
        mature += newly_mature

        pregnancy_queue[-1] += mature * monthly_calving_rate

        mature *= 1.0 - monthly_mortality
        immature_queue = [x * (1.0 - monthly_mortality) for x in immature_queue]

    return points
