"""Data schema — portfolio-level risk forecasting.

Deliberately borrower-anonymous: every field here describes the PORTFOLIO (a count, an
average, a rate) or the MACRO environment. Nothing here is keyed to an individual
borrower or produces an individual score — see `simulation.py`'s module docstring for
why that boundary is load-bearing.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class MacroIndicators(BaseModel):
    """Public macroeconomic indicators (World Bank / IMF / Central Bank of Kenya / KNBS),
    as of a given reporting date — never borrower data."""

    as_of: str
    inflation_rate_pct: float
    cbk_policy_rate_pct: float
    gdp_growth_pct: float = 0.0
    exchange_rate_volatility_pct: float = 0.0


class PortfolioAssumptions(BaseModel):
    """Portfolio-level inputs to the Monte Carlo simulation — every field is a lender-
    supplied or historically-observed AGGREGATE assumption. There is deliberately no
    per-borrower field here: this is a book-level stress test, not a scoring engine.
    """

    n_loans: int = Field(gt=0)
    avg_loan_size: float = Field(gt=0.0)
    # The portfolio's baseline mean probability of default — a lender-supplied historical
    # or bureau-benchmarked rate for this segment. Zacca-DCS does not compute this by
    # default; it is an external input, exactly like `capital_readiness()`'s inputs in
    # wedges/cascade_risk. `learned_pd.estimate_segment_pd()` is the one supported way to
    # derive this value instead of supplying it manually — see that module's docstring.
    mean_pd: float = Field(ge=0.0, le=1.0)
    loss_given_default: float = Field(0.5, ge=0.0, le=1.0)


class SegmentProfile(BaseModel):
    """Describes a lender SEGMENT — an institution type plus its portfolio-level
    product/performance profile (e.g. "this SACCO's asset-finance book", "this digital
    lender's short-tenure product") — never an individual borrower. Every field here is
    itself a segment aggregate, sourced the same way `PortfolioAssumptions` fields are:
    lender-reported or bureau-benchmarked history for that segment as a whole.

    This is the input to `learned_pd.estimate_segment_pd()`, which estimates the
    segment's mean PD for use as `PortfolioAssumptions.mean_pd` — see that module's
    docstring for the load-bearing boundary this schema exists to enforce.
    """

    institution_type: str = Field(pattern="^(sacco|digital_lender|mfi)$")
    avg_loan_size: float = Field(gt=0.0)
    avg_tenure_months: float = Field(gt=0.0)
    # Share of this segment's loans that have historically run late (0..1) — a portfolio
    # rate, not a per-borrower flag.
    historical_late_payment_rate: float = Field(ge=0.0, le=1.0)
    # Year-over-year growth of this segment's loan book, percent. Rapid growth is a known
    # PD driver (underwriting capacity strained, borrower vintage skews new/unseasoned).
    portfolio_growth_rate_pct: float = 0.0
