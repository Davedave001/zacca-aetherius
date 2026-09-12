"""Sales velocity & turnover-extraction tool (Build Phase 6d,
docs/agentic-tool-platform-plan.md).

Computes sales cadence and revenue directly from the transaction-like records the
informal-source connectors (Build Phase 6c) already produce — source-agnostic by
design: this module takes plain `(date, amount)` pairs, not a specific connector's own
record type, so it works identically whether those pairs came from a WhatsApp export,
a handwritten ledger, or an invoice's line items. Filtering to INCOME-classified
transactions specifically (excluding a ledger's "expense" entries, say) is the caller's
job, keeping this module agnostic to which connector or classification scheme produced
the list.

Signal, not verdict (CLEANROOM.md §3): every output here is a descriptive statistic
about a business's own observed sales pattern — feeds
`wedges.contradiction.schema.IncomeActivity.expected_monthly_contribution` as a derived
estimate, never a credit signal, PD, or score itself.

`as_of` is always an explicit caller-supplied parameter, never defaulted to wall-clock
"today" — the transactions this module processes could be from any past period, and
guessing "now" would silently misdate every days-since-last-sale figure for historical
data. Same discipline `handwritten_ledger.py`'s `ledger_year` parameter already applies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class SalesVelocity:
    transaction_count: int
    revenue_total: float
    span_days: int  # inclusive days from the first to the last transaction date
    transactions_per_day: float
    revenue_per_day: float
    days_since_last_sale: int | None  # None only when there are no transactions at all


def compute_sales_velocity(transactions: list[tuple[date, float]], *, as_of: date) -> SalesVelocity:
    """`transactions` is a list of (date, amount) pairs for income-classified
    transactions. Returns all-zero/None fields, not an error, when the list is empty —
    "no sales observed" is a valid, reportable state, not a failure."""
    if not transactions:
        return SalesVelocity(
            transaction_count=0,
            revenue_total=0.0,
            span_days=0,
            transactions_per_day=0.0,
            revenue_per_day=0.0,
            days_since_last_sale=None,
        )

    dates = [d for d, _ in transactions]
    amounts = [a for _, a in transactions]
    first_date, last_date = min(dates), max(dates)
    span_days = (last_date - first_date).days + 1  # inclusive of both endpoints

    revenue_total = round(sum(amounts), 2)
    return SalesVelocity(
        transaction_count=len(transactions),
        revenue_total=revenue_total,
        span_days=span_days,
        transactions_per_day=round(len(transactions) / span_days, 4),
        revenue_per_day=round(revenue_total / span_days, 2),
        days_since_last_sale=(as_of - last_date).days,
    )
