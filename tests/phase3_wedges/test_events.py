"""Build Phase 3 extension — real-time event shocks layered on the macro PD baseline.

The "Palantir-style real-time decisioning" piece: macro indicators move quarterly, but a
declared drought, an election period, or a fuel-price spike can shift a specific sector's
risk within days. Every adjustment here is per-event, dated, and sector/region-scoped —
a reviewer can reconstruct exactly which active events produced a given multiplier.
"""

from __future__ import annotations

from datetime import date

import pytest

from zacca_dcs.portfolio_risk.events import (
    EventFeedConnector,
    EventShock,
    apply_event_shocks,
    real_time_adjusted_pd,
)
from zacca_dcs.portfolio_risk.macro import macro_adjusted_pd
from zacca_dcs.portfolio_risk.schema import MacroIndicators


def _drought(*, sector="agriculture", region="Kajiado", addon=0.15, start=date(2026, 3, 1), end=date(2026, 6, 30)):
    return EventShock(
        event_type="weather",
        description="Drought declared",
        sector=sector,
        region=region,
        pd_multiplier_addon=addon,
        start_date=start,
        end_date=end,
    )


def _election(*, addon=0.10, start=date(2026, 7, 1), end=date(2026, 8, 15)):
    return EventShock(
        event_type="election",
        description="General election period",
        sector=None,
        region=None,
        pd_multiplier_addon=addon,
        start_date=start,
        end_date=end,
    )


def test_event_outside_its_window_does_not_apply() -> None:
    events = [_drought()]
    result = apply_event_shocks(0.10, events, as_of=date(2026, 1, 1))
    assert result == pytest.approx(0.10)


def test_event_within_its_window_applies() -> None:
    events = [_drought(addon=0.15)]
    result = apply_event_shocks(0.10, events, as_of=date(2026, 4, 1), sector="agriculture", region="Kajiado")
    assert result == pytest.approx(0.10 * 1.15)


def test_multiple_active_events_stack_additively() -> None:
    events = [
        _drought(sector=None, region=None, addon=0.15, start=date(2026, 3, 1), end=date(2026, 7, 31)),
        _election(addon=0.10),
    ]
    # both windows overlap on 2026-07-15
    result = apply_event_shocks(0.10, events, as_of=date(2026, 7, 15))
    assert result == pytest.approx(0.10 * (1 + 0.15 + 0.10))


def test_sector_scoped_event_does_not_leak_into_a_different_sector() -> None:
    events = [_drought(sector="agriculture")]
    result = apply_event_shocks(0.10, events, as_of=date(2026, 4, 1), sector="retail")
    assert result == pytest.approx(0.10)  # drought doesn't touch retail


def test_sector_agnostic_event_applies_regardless_of_queried_sector() -> None:
    events = [_election()]  # sector=None -> applies to every sector
    result = apply_event_shocks(0.10, events, as_of=date(2026, 7, 15), sector="agriculture")
    assert result == pytest.approx(0.10 * 1.10)


def test_region_scoping_works_the_same_way_as_sector() -> None:
    events = [_drought(region="Kajiado")]
    elsewhere = apply_event_shocks(0.10, events, as_of=date(2026, 4, 1), region="Nairobi")
    here = apply_event_shocks(0.10, events, as_of=date(2026, 4, 1), region="Kajiado")
    assert elsewhere == pytest.approx(0.10)
    assert here == pytest.approx(0.10 * 1.15)


def test_result_is_clamped_to_a_valid_probability() -> None:
    events = [_drought(addon=1.0), _election(addon=1.0, start=date(2026, 3, 1), end=date(2026, 6, 30))]
    result = apply_event_shocks(0.9, events, as_of=date(2026, 4, 1))
    assert result == 1.0


def test_end_date_before_start_date_is_rejected() -> None:
    with pytest.raises(ValueError):
        EventShock(
            event_type="weather",
            description="bad dates",
            pd_multiplier_addon=0.1,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 1, 1),
        )


def test_real_time_adjusted_pd_composes_macro_and_event_layers() -> None:
    indicators = MacroIndicators(as_of="2026-06", inflation_rate_pct=11.0, cbk_policy_rate_pct=14.0)
    events = [_election(addon=0.10)]
    as_of = date(2026, 7, 15)

    combined = real_time_adjusted_pd(0.10, indicators, events, as_of=as_of)
    macro_only = macro_adjusted_pd(0.10, indicators)
    expected = min(1.0, macro_only * 1.10)
    assert combined == pytest.approx(expected)


def test_real_time_adjusted_pd_with_no_indicators_only_applies_events() -> None:
    events = [_election(addon=0.10)]
    result = real_time_adjusted_pd(0.10, None, events, as_of=date(2026, 7, 15))
    assert result == pytest.approx(0.10 * 1.10)


def test_event_shock_has_no_individual_borrower_field() -> None:
    """CLEANROOM.md §3 boundary: an event shock scopes to sector/region, never a borrower."""
    event = _drought()
    forbidden = {"borrower_id", "application_id", "credit_score", "dcs", "credit_limit"}
    assert forbidden.isdisjoint(vars(event).keys())


# ── connector ────────────────────────────────────────────────────────────────────────────


def _consent():
    from zacca_dcs.governance.consent import ConsentRecord

    return ConsentRecord(subject_pseudo_id="portfolio", lawful_basis="consent", scope=["event_feed"], granted=True)


def test_connector_returns_empty_active_events_at_full_confidence_when_nothing_matches() -> None:
    connector = EventFeedConnector(events=[])
    result = connector.retrieve(consent=_consent(), as_of=date(2026, 4, 1))
    assert result.confidence == 1.0
    assert result.payload["active_events"] == []


def test_connector_filters_through_the_enforced_retrieve_path() -> None:
    connector = EventFeedConnector(events=[_drought(sector="agriculture")])
    result = connector.retrieve(consent=_consent(), as_of=date(2026, 4, 1), sector="agriculture")
    assert result.metadata["count"] == 1
    assert result.payload["active_events"][0]["event_type"] == "weather"
