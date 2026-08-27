"""Blends a borrower's full LivelihoodProfile — possibly several concurrent income
activities (a salaried job, dairy farming, a food stall) — into the single
BusinessProfile shape `detector.detect()` already knows how to use, WITHOUT changing
detect() itself.

Why an adapter rather than teaching detect() about multiple activities directly:
detect() compares one stated total against one observed total (both already aggregate
whatever income sources the application/M-Pesa data cover) — the only thing a
multi-activity view changes is what counts as a NORMAL seasonal dip for THIS specific
month, which is exactly the one number BusinessProfile.low_season_factor already
carries. Collapsing to that number here means detect()'s existing, tested seasonal-
adjustment logic keeps working unmodified for every caller that still passes a plain
BusinessProfile — this is purely additive.
"""

from __future__ import annotations

from zacca_dcs.wedges.contradiction.schema import BusinessProfile, IncomeActivity, LivelihoodProfile

# Below this, the blended dip is treated as noise, not a real low season — avoids a
# BusinessProfile with a low_season_factor indistinguishable from 1.0 doing nothing but
# adding a spurious "(seasonally adjusted...)" note to a flag's detail text.
_MEANINGFUL_DIP_THRESHOLD = 1e-9
_MIN_LOW_SEASON_FACTOR = 1e-6  # BusinessProfile requires low_season_factor > 0.0


def _net_contribution(activity: IncomeActivity, *, seasonal: bool) -> float:
    gross = activity.expected_monthly_contribution
    if seasonal:
        gross *= activity.low_season_factor
    return max(0.0, gross - activity.input_cost_monthly)


def combined_business_context(profile: LivelihoodProfile, evaluation_month: int | None) -> BusinessProfile:
    """Collapse every activity's normal-vs-this-month net contribution into one blended
    low_season_factor, so a large stable salary isn't swamped by one small seasonal side
    activity, and vice versa. A large stable stream mathematically dominates the blend
    (it dominates both the normal and the this-month sum), which is the intended effect,
    not a bug to correct for.

    `evaluation_month=None` (nothing to compare against) or an all-zero normal total
    both fall back to no adjustment — the same "no context" behaviour `detect()` already
    has without a business_context at all.
    """
    normal_total = sum(_net_contribution(a, seasonal=False) for a in profile.activities)

    if evaluation_month is None or normal_total <= 0.0:
        return BusinessProfile(
            application_id=profile.application_id,
            business_type="mixed_livelihood",
            location="unspecified",
            low_season_factor=1.0,
        )

    this_month_total = sum(
        _net_contribution(a, seasonal=evaluation_month in a.low_season_months)
        for a in profile.activities
    )
    # Guaranteed <= normal_total: each activity's this-month contribution never exceeds
    # its normal contribution (low_season_factor <= 1.0, same cost subtracted either way).
    blended_factor = this_month_total / normal_total

    if blended_factor >= 1.0 - _MEANINGFUL_DIP_THRESHOLD:
        return BusinessProfile(
            application_id=profile.application_id,
            business_type="mixed_livelihood",
            location="unspecified",
            low_season_factor=1.0,
        )

    return BusinessProfile(
        application_id=profile.application_id,
        business_type="mixed_livelihood",
        location="unspecified",
        low_season_months=[evaluation_month],
        low_season_factor=max(blended_factor, _MIN_LOW_SEASON_FACTOR),
    )
