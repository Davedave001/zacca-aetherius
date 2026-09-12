"""Build Phase 6d — stock movement / restock-cadence tool
(docs/agentic-tool-platform-plan.md).

Covers the honestly-scoped proxy metric: no textbook inventory-turnover ratio (that
needs an inventory valuation these informal sources don't provide), but restock cadence
and a labelled sales-to-restock-spend proxy are directly computable from transaction
dates and amounts alone.
"""

from __future__ import annotations

from datetime import date

import pytest

from zacca_dcs.informal_commerce.inventory import compute_restock_activity


def test_empty_restocks_returns_zeroed_result_not_an_error() -> None:
    result = compute_restock_activity([], sales_revenue_total=10_000.0, as_of=date(2024, 9, 1))
    assert result.restock_count == 0
    assert result.days_between_restocks is None
    assert result.sales_to_restock_ratio is None


def test_single_restock_has_no_days_between_but_reports_days_since() -> None:
    result = compute_restock_activity(
        [(date(2024, 8, 1), 5000.0)], sales_revenue_total=10_000.0, as_of=date(2024, 8, 11)
    )
    assert result.restock_count == 1
    assert result.days_between_restocks is None  # need >= 2 restocks to measure a gap
    assert result.days_since_last_restock == 10


def test_days_between_restocks_averages_the_gaps() -> None:
    restocks = [(date(2024, 8, 1), 1000.0), (date(2024, 8, 11), 1000.0), (date(2024, 8, 21), 1000.0)]
    result = compute_restock_activity(restocks, sales_revenue_total=10_000.0, as_of=date(2024, 8, 21))
    assert result.days_between_restocks == pytest.approx(10.0)  # two 10-day gaps
    assert result.restock_spend_total == pytest.approx(3000.0)


def test_unsorted_restock_dates_still_compute_correct_gaps() -> None:
    restocks = [(date(2024, 8, 21), 1000.0), (date(2024, 8, 1), 1000.0), (date(2024, 8, 11), 1000.0)]
    result = compute_restock_activity(restocks, sales_revenue_total=10_000.0, as_of=date(2024, 8, 21))
    assert result.days_between_restocks == pytest.approx(10.0)


def test_sales_to_restock_ratio_is_a_labelled_proxy_not_a_true_turnover_ratio() -> None:
    result = compute_restock_activity(
        [(date(2024, 8, 1), 2000.0)], sales_revenue_total=8000.0, as_of=date(2024, 8, 1)
    )
    assert result.sales_to_restock_ratio == pytest.approx(4.0)


def test_zero_restock_spend_does_not_divide_by_zero() -> None:
    result = compute_restock_activity(
        [(date(2024, 8, 1), 0.0)], sales_revenue_total=8000.0, as_of=date(2024, 8, 1)
    )
    assert result.sales_to_restock_ratio is None
