"""Real-time event shocks — weather/election/market-news adjustments layered on top of
the quarterly `macro_adjusted_pd` baseline (Build Phase 3 extension).

The product framework's "Palantir-style real-time decisioning" piece: `macro.py`'s
`MacroIndicators` moves quarterly (a CBK policy rate doesn't change week to week) — but a
declared drought, an election period, or a fuel-price spike can shift a specific sector's
risk within days, and a lender reviewing a loan today shouldn't wait for the next
quarterly snapshot to see it. `EventShock` and `apply_event_shocks()` are the second,
faster-moving layer: discrete, dated, sector/region-scoped adjustments that compose on
top of the existing macro layer via `real_time_adjusted_pd()`, without changing
`macro_adjusted_pd` itself.

Same boundary as `macro.py` and `simulation.py`: every adjustment here moves a
PORTFOLIO-SEGMENT-level baseline PD (scoped by sector/region, never an individual
borrower), stays transparent and reconstructable (a reviewer can see exactly which
active events produced a given multiplier), and never itself becomes a score.

Honest gap, stated plainly (same discipline as `case_ingestion_poller.py`'s "the
lender's system is a directory" caveat): `EventFeedConnector` is the pluggable interface
a real news/weather/election API integration would implement — today it's backed by a
manually curated `list[EventShock]`, not a live feed. Point it at a real source later
(a weather-agency API, an election-calendar feed, a news-classification pipeline) and
nothing downstream (`apply_event_shocks`, `real_time_adjusted_pd`, every caller) needs to
change — the connector's `_fetch` signature is the only thing a real integration touches.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, model_validator

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.portfolio_risk.macro import macro_adjusted_pd
from zacca_dcs.portfolio_risk.schema import MacroIndicators
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector


class EventShock(BaseModel):
    """One discrete real-world event with an ALREADY-ASSIGNED, transparent PD
    adjustment — analogous to `macro_adjusted_pd`'s banded add-ons, but for a discrete
    occurrence rather than a continuous indicator reading. Scoped to a sector and/or
    region so it only adjusts the segments it plausibly affects — a declared drought
    shouldn't move an urban retail book's PD, an election period shouldn't move a rural
    dairy segment's.
    """

    event_type: str  # e.g. "weather", "election", "market_shock", "news"
    description: str
    sector: str | None = None  # e.g. "agriculture" — None means it affects every sector
    region: str | None = None  # e.g. "Kajiado" — None means nationwide
    pd_multiplier_addon: float = Field(ge=0.0, le=1.0)
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _end_not_before_start(self) -> "EventShock":
        if self.end_date < self.start_date:
            raise ValueError(f"end_date {self.end_date} is before start_date {self.start_date}")
        return self


def active_events(
    events: list[EventShock], *, as_of: date, sector: str | None, region: str | None
) -> list[EventShock]:
    def matches(e: EventShock) -> bool:
        if not (e.start_date <= as_of <= e.end_date):
            return False
        if sector is not None and e.sector is not None and e.sector != sector:
            return False
        if region is not None and e.region is not None and e.region != region:
            return False
        return True

    return [e for e in events if matches(e)]


def apply_event_shocks(
    base_pd: float,
    events: list[EventShock],
    *,
    as_of: date,
    sector: str | None = None,
    region: str | None = None,
) -> float:
    """Layer transparent, per-event PD adjustments on top of a baseline PD — active
    real-world shocks stack additively onto the multiplier, same clamp-to-a-valid-
    probability discipline as `macro_adjusted_pd`. Meant to compose AFTER
    `macro_adjusted_pd`, not instead of it — see `real_time_adjusted_pd()`.
    """
    active = active_events(events, as_of=as_of, sector=sector, region=region)
    multiplier = 1.0 + sum(e.pd_multiplier_addon for e in active)
    return min(1.0, base_pd * multiplier)


def real_time_adjusted_pd(
    base_pd: float,
    indicators: MacroIndicators | None,
    events: list[EventShock],
    *,
    as_of: date,
    sector: str | None = None,
    region: str | None = None,
) -> float:
    """Two-stage adjustment: the slower-moving quarterly macro baseline
    (`macro_adjusted_pd`, if indicators are available) THEN today's active event
    shocks layered on top (`apply_event_shocks`) — the "real-time decisioning" view the
    framework calls for, without replacing the macro layer that already exists.
    """
    stage_one = macro_adjusted_pd(base_pd, indicators) if indicators is not None else base_pd
    return apply_event_shocks(stage_one, events, as_of=as_of, sector=sector, region=region)


class EventFeedConnector(ReadOnlyConnector):
    name = "retrieve_event_feed"
    description = "Retrieve active real-time event shocks (weather / election / market news) for a sector/region."
    data_category = "event_feed"

    def __init__(self, events: list[EventShock]) -> None:
        """`events` is the full curated event list this connector serves from — see this
        module's docstring for what "curated" means today (not yet a live feed)."""
        self._events = events

    def _fetch(self, *, as_of: date, sector: str | None = None, region: str | None = None) -> ToolResult:
        active = active_events(self._events, as_of=as_of, sector=sector, region=region)
        return ToolResult(
            payload={
                "as_of": as_of.isoformat(),
                "sector": sector,
                "region": region,
                "active_events": [e.model_dump(mode="json") for e in active],
            },
            # The curated event list is a known, complete set for this deployment — an
            # empty result is a confident "no active shocks," not a missing-data case
            # (unlike MacroIndicatorsConnector's confidence=0.0 for an unknown as_of).
            confidence=1.0,
            source="event_feed",
            metadata={"count": len(active)},
        )
