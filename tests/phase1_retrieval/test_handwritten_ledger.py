"""Build Phase 6c — handwritten ledger connector (docs/agentic-tool-platform-plan.md).

Covers the single supported line convention (date, description, amount), the
transparent income/expense classification (sign wins over keyword, keyword wins over
nothing), date parsing without a year (the realistic case for a real notebook page),
confidence as a continuous structured-lines fraction, and the PII discipline.
"""

from __future__ import annotations

from datetime import date

import pytest

from zacca_dcs.governance.consent import ConsentError, ConsentRecord
from zacca_dcs.retrieval.connectors.informal_sources.handwritten_ledger import (
    HandwrittenLedgerConnector,
    _parse_ledger_date,
    parse_ledger,
)


def _consent() -> ConsentRecord:
    return ConsentRecord(subject_pseudo_id="trader-1", lawful_basis="consent", scope=["handwritten_ledger"], granted=True)


# ── date parsing ─────────────────────────────────────────────────────────────────────────


def test_date_without_year_uses_the_supplied_ledger_year() -> None:
    assert _parse_ledger_date("15/8", ledger_year=2024) == date(2024, 8, 15)


def test_date_with_year_overrides_the_supplied_ledger_year() -> None:
    assert _parse_ledger_date("15/8/23", ledger_year=2024) == date(2023, 8, 15)


def test_unambiguous_date_field_over_12_resolves_correctly() -> None:
    assert _parse_ledger_date("15/8", ledger_year=2024) == date(2024, 8, 15)  # day first, day>12
    assert _parse_ledger_date("8/15", ledger_year=2024) == date(2024, 8, 15)  # month first, 15>12


def test_ambiguous_date_defaults_to_day_first() -> None:
    assert _parse_ledger_date("5/8", ledger_year=2024) == date(2024, 8, 5)


def test_malformed_date_raises() -> None:
    with pytest.raises(ValueError):
        _parse_ledger_date("not-a-date", ledger_year=2024)


# ── line parsing + classification ───────────────────────────────────────────────────────


def test_parses_a_simple_unclassified_line() -> None:
    entries, structured, scanned = parse_ledger("15/8 Flour and sugar 2400\n", ledger_year=2024)
    assert structured == 1 and scanned == 1
    assert len(entries) == 1
    assert entries[0].description == "Flour and sugar"
    assert entries[0].amount == 2400.0
    assert entries[0].kind == "unclassified"


def test_income_keyword_classifies_as_income() -> None:
    entries, _, _ = parse_ledger("15/8 Sold 2 bags flour 2400\n", ledger_year=2024)
    assert entries[0].kind == "income"
    assert "sold" in entries[0].matched_keywords


def test_expense_keyword_classifies_as_expense() -> None:
    entries, _, _ = parse_ledger("16/8 Bought stock flour 5000\n", ledger_year=2024)
    assert entries[0].kind == "expense"
    assert "bought" in entries[0].matched_keywords


def test_explicit_minus_sign_wins_over_an_income_keyword() -> None:
    """Sign always wins -- the exact ambiguity this classification order is designed
    to resolve correctly: a description mentioning "sold" but marked with a leading
    minus (e.g. a return/refund) must not be misclassified as income."""
    entries, _, _ = parse_ledger("18/8 Sold item returned -500\n", ledger_year=2024)
    assert entries[0].kind == "expense"
    assert entries[0].matched_keywords == []


def test_unstructured_line_does_not_crash_and_is_excluded() -> None:
    raw = "15/8 Sold flour 2400\nJust a random note with no date or amount\n16/8 Bought sugar 800\n"
    entries, structured, scanned = parse_ledger(raw, ledger_year=2024)
    assert scanned == 3
    assert structured == 2
    assert len(entries) == 2


def test_short_trailing_number_is_not_misread_as_an_amount() -> None:
    entries, _, _ = parse_ledger("15/8 Sold 2 bags 5\n", ledger_year=2024)
    # trailing "5" has only one digit -- below the 2-digit minimum, so this line is
    # left unstructured rather than misread as a KES 5 sale.
    assert entries == []


# ── connector ────────────────────────────────────────────────────────────────────────────


def test_income_and_expense_totals_computed_correctly() -> None:
    raw = "15/8 Sold flour 2400\n16/8 Sold sugar 800\n16/8 Bought stock 1000\n"
    connector = HandwrittenLedgerConnector(raw, ledger_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.payload["income_total"] == pytest.approx(3200.0)
    assert result.payload["expense_total"] == pytest.approx(1000.0)
    assert result.payload["net_total"] == pytest.approx(2200.0)


def test_confidence_reflects_fraction_of_structured_lines() -> None:
    raw = "15/8 Sold flour 2400\nrandom unrelated note\nanother stray line\n"
    connector = HandwrittenLedgerConnector(raw, ledger_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.metadata["lines_scanned"] == 3
    assert result.metadata["lines_structured"] == 1
    assert result.confidence == pytest.approx(1 / 3, abs=1e-4)


def test_empty_ledger_confidence_is_zero() -> None:
    connector = HandwrittenLedgerConnector("", ledger_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.confidence == 0.0
    assert result.metadata["lines_scanned"] == 0


def test_unclassified_count_reported_in_metadata() -> None:
    raw = "15/8 Miscellaneous entry 2400\n16/8 Sold sugar 800\n"
    connector = HandwrittenLedgerConnector(raw, ledger_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.metadata["unclassified_count"] == 1
    assert result.metadata["entry_count"] == 2


def test_connector_redacts_embedded_pii_in_description() -> None:
    raw = "15/8 Sold to customer call 0712345678 2400\n"
    connector = HandwrittenLedgerConnector(raw, ledger_year=2024)
    result = connector.retrieve(consent=_consent())
    assert "0712345678" not in result.payload["entries"][0]["description"]
    assert "[REDACTED:phone" in result.payload["entries"][0]["description"]


def test_connector_requires_consent() -> None:
    connector = HandwrittenLedgerConnector("15/8 Sold flour 2400\n", ledger_year=2024)
    with pytest.raises(ConsentError):
        connector.retrieve(consent=None)
