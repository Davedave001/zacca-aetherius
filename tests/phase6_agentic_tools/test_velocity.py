"""Build Phase 6d — sales velocity tool (docs/agentic-tool-platform-plan.md).

Source-agnostic by design: fed plain (date, amount) pairs, the same shape whether they
came from a WhatsApp export, a handwritten ledger, or an invoice's line items.
"""

from __future__ import annotations

from datetime import date

import pytest

from zacca_dcs.informal_commerce.velocity import compute_sales_velocity


def test_empty_transactions_returns_zeroed_result_not_an_error() -> None:
    result = compute_sales_velocity([], as_of=date(2024, 9, 1))
    assert result.transaction_count == 0
    assert result.revenue_total == 0.0
    assert result.days_since_last_sale is None


def test_single_day_of_sales_has_span_of_one_day() -> None:
    result = compute_sales_velocity([(date(2024, 8, 15), 1000.0), (date(2024, 8, 15), 500.0)], as_of=date(2024, 8, 15))
    assert result.span_days == 1
    assert result.transaction_count == 2
    assert result.revenue_total == pytest.approx(1500.0)
    assert result.transactions_per_day == pytest.approx(2.0)
    assert result.revenue_per_day == pytest.approx(1500.0)


def test_span_is_inclusive_of_first_and_last_date() -> None:
    transactions = [(date(2024, 8, 1), 100.0), (date(2024, 8, 10), 100.0)]
    result = compute_sales_velocity(transactions, as_of=date(2024, 8, 10))
    assert result.span_days == 10  # Aug 1 through Aug 10 inclusive


def test_velocity_and_revenue_per_day_computed_over_the_span() -> None:
    transactions = [(date(2024, 8, d), 100.0) for d in range(1, 11)]  # 10 days, 1 sale/day, 100 each
    result = compute_sales_velocity(transactions, as_of=date(2024, 8, 10))
    assert result.transactions_per_day == pytest.approx(1.0)
    assert result.revenue_per_day == pytest.approx(100.0)
    assert result.revenue_total == pytest.approx(1000.0)


def test_days_since_last_sale_measured_from_as_of() -> None:
    transactions = [(date(2024, 8, 1), 100.0)]
    result = compute_sales_velocity(transactions, as_of=date(2024, 8, 15))
    assert result.days_since_last_sale == 14


def test_unsorted_input_still_finds_correct_first_and_last_dates() -> None:
    transactions = [(date(2024, 8, 10), 1.0), (date(2024, 8, 1), 1.0), (date(2024, 8, 5), 1.0)]
    result = compute_sales_velocity(transactions, as_of=date(2024, 8, 10))
    assert result.span_days == 10
    assert result.days_since_last_sale == 0
