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
    # or bureau-benchmarked rate for this segment. Zacca-DCS does not compute this; it is
    # an external input, exactly like `capital_readiness()`'s inputs in wedges/cascade_risk.
    mean_pd: float = Field(ge=0.0, le=1.0)
    loss_given_default: float = Field(0.5, ge=0.0, le=1.0)
