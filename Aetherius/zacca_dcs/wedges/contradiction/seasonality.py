"""Derives `BusinessProfile`/`IncomeActivity`'s `low_season_months`/`low_season_factor`
from real observed monthly history, instead of requiring a lender to hand-enter them
(Build Phase 6a, `docs/agentic-tool-platform-plan.md`).

Signal, not verdict: this computes a descriptive statistic about a business's OWN
historical pattern — never a credit signal, PD, or score. It feeds the exact same
business-context fields `detector.detect()` and `livelihood.combined_business_context()`
already consume; nothing about how those functions use the fields changes. If a future
caller starts treating a `SeasonalityResult` as a standalone risk output, that is a
defect — same standing rule as every other wedge extension in this repo.

Transparent, threshold-banded — no black box: a month qualifies as "low season" if its
mean observed value falls at or below a fixed fraction of the overall mean across every
observed month. A reviewer can recompute every field of the result by hand from the same
input list.

Two-step deliberately, not one: classification uses the overall mean (simple, and good
enough to flag which months stand out), but the reported `low_season_factor` — "a
fraction of the NORMAL month's inflow" per `BusinessProfile`'s own docstring — is
recomputed against the mean of the *non*-low-season months once they're known. Using the
overall mean for both steps would understate every dip, because the low months themselves
drag that mean down.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from zacca_dcs.wedges.contradiction.schema import BusinessProfile, IncomeActivity

# A month qualifies as "low season" if its mean value is at/below this fraction of the
# overall mean across every observed month — tunable, not hidden.
_LOW_SEASON_RATIO_THRESHOLD = 0.85
# Fewer distinct calendar months of history than this and there isn't enough evidence to
# say anything reliable about seasonality — return "no pattern detected", not a guess.
_MIN_DISTINCT_MONTHS = 3


@dataclass
class SeasonalityResult:
    low_season_months: list[int]
    low_season_factor: float
    monthly_ratios: dict[int, float]  # month -> mean(month) / mean(all observed months)
    months_observed: int
    data_points: int


def detect_seasonality(observations: list[tuple[int, float]]) -> SeasonalityResult:
    """`observations` is a list of (month 1-12, observed monthly value) pairs — e.g. a
    year or more of M-Pesa inflow, sales revenue, or any other monthly business metric.
    Multiple entries for the same month (across different years) are averaged together
    before the low-season comparison runs.
    """
    if not observations:
        raise ValueError("detect_seasonality requires at least one observation")

    by_month: dict[int, list[float]] = defaultdict(list)
    for month, value in observations:
        if not 1 <= month <= 12:
            raise ValueError(f"month must be 1-12, got {month}")
        by_month[month].append(value)

    months_observed = len(by_month)
    data_points = len(observations)
    monthly_means = {m: sum(vals) / len(vals) for m, vals in by_month.items()}
    overall_mean = sum(v for vals in by_month.values() for v in vals) / data_points

    if months_observed < _MIN_DISTINCT_MONTHS or overall_mean <= 0:
        return SeasonalityResult(
            low_season_months=[],
            low_season_factor=1.0,
            monthly_ratios={},
            months_observed=months_observed,
            data_points=data_points,
        )

    ratios = {m: round(mean / overall_mean, 4) for m, mean in monthly_means.items()}
    low_season_months = sorted(m for m, r in ratios.items() if r <= _LOW_SEASON_RATIO_THRESHOLD)

    normal_months = [m for m in monthly_means if m not in low_season_months]
    if not low_season_months or not normal_months:
        # No dip stands out, or (degenerate case) every observed month was flagged,
        # leaving nothing to call "normal" — either way, no reliable pattern to report.
        return SeasonalityResult(
            low_season_months=[],
            low_season_factor=1.0,
            monthly_ratios=ratios,
            months_observed=months_observed,
            data_points=data_points,
        )

    # A single global factor is all BusinessProfile/IncomeActivity can carry today.
    # Recomputed against the mean of the NON-low-season months, not the overall mean —
    # see the module docstring for why (the low months would otherwise drag their own
    # baseline down and understate the dip).
    normal_mean = sum(monthly_means[m] for m in normal_months) / len(normal_months)
    blended_factor = sum(monthly_means[m] for m in low_season_months) / len(low_season_months) / normal_mean
    blended_factor = max(1e-6, min(1.0, blended_factor))

    return SeasonalityResult(
        low_season_months=low_season_months,
        low_season_factor=round(blended_factor, 4),
        monthly_ratios=ratios,
        months_observed=months_observed,
        data_points=data_points,
    )


def apply_to_business_profile(profile: BusinessProfile, result: SeasonalityResult) -> BusinessProfile:
    """A copy of `profile` with its low_season_months/low_season_factor replaced by the
    empirically derived result — real history overrides whatever was hand-entered."""
    return profile.model_copy(
        update={"low_season_months": result.low_season_months, "low_season_factor": result.low_season_factor}
    )


def apply_to_income_activity(activity: IncomeActivity, result: SeasonalityResult) -> IncomeActivity:
    """Same as `apply_to_business_profile`, for one `LivelihoodProfile` activity."""
    return activity.model_copy(
        update={"low_season_months": result.low_season_months, "low_season_factor": result.low_season_factor}
    )
