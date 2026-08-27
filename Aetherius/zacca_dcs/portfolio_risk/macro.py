"""Macroeconomic context connector + macro-adjusted PD (portfolio-level, Build Phase 3 extension).

Data sources named in the Zacca Credit Intelligence & Forecasting Engine brief: World
Bank, IMF, Central Bank of Kenya (CBK), KNBS. Read-only-connector shape, same discipline
as every other connector in `retrieval/connectors/` — consent-gated, audited, no write
path — even though macro indicators are public rather than borrower data, because the
connector still touches the same enforced base and audit trail.

`macro_adjusted_pd` only ever adjusts a PORTFOLIO-level baseline PD (an external,
lender-supplied assumption — see `schema.PortfolioAssumptions`), never an individual
borrower's score. Transparent, weight-thresholded bands, same philosophy as the wedges'
severity bands (wedges/fraud_ring/graph.py, wedges/cascade_risk/cascade_sim.py) — a
reviewer can reconstruct exactly why the adjustment landed where it did.
"""

from __future__ import annotations

from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.portfolio_risk.schema import MacroIndicators
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector

# Each band adds its multiplier increment if the indicator meets/exceeds the threshold;
# only the highest-threshold match in each dimension applies (not cumulative within a
# dimension). Increments from different dimensions DO stack, additively, onto 1.0.
_INFLATION_BANDS = ((10.0, 0.20), (7.0, 0.10))          # inflation_rate_pct -> multiplier add-on
_POLICY_RATE_BANDS = ((13.0, 0.15), (10.0, 0.05))       # cbk_policy_rate_pct -> multiplier add-on


def _band_addon(value: float, bands: tuple[tuple[float, float], ...]) -> float:
    for threshold, addon in bands:
        if value >= threshold:
            return addon
    return 0.0


def macro_adjusted_pd(base_pd: float, indicators: MacroIndicators) -> float:
    """Scale a portfolio's baseline mean PD by macro stress, clamped to a valid probability.

    High inflation strains MSME repayment capacity broadly; a high CBK policy rate raises
    system-wide borrowing costs. Both are portfolio-wide effects — they shift the whole
    book's expected default rate, not any one borrower's assessment.
    """
    multiplier = 1.0 + _band_addon(indicators.inflation_rate_pct, _INFLATION_BANDS)
    multiplier += _band_addon(indicators.cbk_policy_rate_pct, _POLICY_RATE_BANDS)
    return min(1.0, base_pd * multiplier)


class MacroIndicatorsConnector(ReadOnlyConnector):
    name = "retrieve_macro_indicators"
    description = "Retrieve public macroeconomic indicators (World Bank / IMF / CBK / KNBS)."
    data_category = "macro"

    def __init__(self, snapshots: dict[str, dict[str, Any]]) -> None:
        """`snapshots` holds macro-indicator readings keyed by an as-of label (e.g. a
        year-month) — sourced from public World Bank / IMF / CBK / KNBS releases, never
        from a lender or borrower export."""
        self._snapshots = snapshots

    def _fetch(self, *, as_of: str) -> ToolResult:
        snapshot = self._snapshots.get(as_of)
        if snapshot is None:
            return ToolResult(
                payload={"as_of": as_of},
                confidence=0.0,
                source="macro_indicators",
                metadata={"found": False},
            )
        return ToolResult(
            payload={"as_of": as_of, **snapshot},
            confidence=1.0,  # public official statistics, not a behavioural read
            source="macro_indicators",
            metadata={"found": True},
        )
