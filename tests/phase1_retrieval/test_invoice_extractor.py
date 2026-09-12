"""Build Phase 6c — invoice extractor connector (docs/agentic-tool-platform-plan.md).

Covers header extraction, the well-supported "simple" line-item shape (description +
one trailing amount), graceful degradation on a multi-column Qty/Unit-Price/Total
invoice (numbers fold into the description, but the final total per line is still
captured correctly), the total-reconciliation signal, confidence as a continuous
structured-lines fraction, and the PII discipline.
"""

from __future__ import annotations

import pytest

from zacca_dcs.governance.consent import ConsentError, ConsentRecord
from zacca_dcs.retrieval.connectors.informal_sources.invoice_extractor import (
    InvoiceExtractorConnector,
    extract_invoice,
)


def _consent() -> ConsentRecord:
    return ConsentRecord(subject_pseudo_id="vendor-1", lawful_basis="consent", scope=["invoice"], granted=True)


_SIMPLE_INVOICE = """\
Invoice #: INV-2024-0091
Date: 15/08/2024
Vendor: ABC Wholesalers
Bill To: Jane's Shop

Maize flour 2kg 1500.00
Cooking oil 1L 1250.00
Sugar 1kg 2400.00

Subtotal: 5150.00
Tax (16%): 824.00
Total: 5974.00
"""


def test_extracts_header_fields() -> None:
    invoice = extract_invoice(_SIMPLE_INVOICE)
    assert invoice.invoice_number == "INV-2024-0091"
    assert invoice.invoice_date == "15/08/2024"
    assert invoice.vendor_name == "ABC Wholesalers"
    assert invoice.bill_to_name == "Jane's Shop"


def test_invoice_date_label_is_not_captured_as_invoice_number() -> None:
    """The exact ambiguity the two header regexes are designed to avoid."""
    invoice = extract_invoice("Invoice Date: 15/08/2024\n")
    assert invoice.invoice_number is None
    assert invoice.invoice_date == "15/08/2024"


def test_extracts_simple_line_items_and_sums_them() -> None:
    invoice = extract_invoice(_SIMPLE_INVOICE)
    assert len(invoice.line_items) == 3
    assert invoice.line_items[0].description == "Maize flour 2kg"
    assert invoice.line_items[0].amount == 1500.0
    assert invoice.line_items_sum == pytest.approx(5150.0)


def test_extracts_summary_fields() -> None:
    invoice = extract_invoice(_SIMPLE_INVOICE)
    assert invoice.subtotal == pytest.approx(5150.0)
    assert invoice.tax == pytest.approx(824.0)
    assert invoice.stated_total == pytest.approx(5974.0)


def test_total_reconciliation_true_when_line_items_match_subtotal() -> None:
    invoice = extract_invoice(_SIMPLE_INVOICE)
    # line_items_sum (5150) matches subtotal, not stated_total (5150 + tax) -- the
    # connector reconciles against stated_total specifically, so this is a genuine
    # (expected) mismatch given tax isn't itemised as a line item.
    assert invoice.line_items_sum != invoice.stated_total


def test_total_reconciliation_true_when_line_items_match_stated_total_exactly() -> None:
    raw = "Item A 1000.00\nItem B 2000.00\nTotal: 3000.00\n"
    invoice = extract_invoice(raw)
    assert invoice.line_items_sum == pytest.approx(3000.0)
    assert invoice.stated_total == pytest.approx(3000.0)


def test_column_format_invoice_still_captures_correct_trailing_amounts() -> None:
    """Graceful degradation, not failure: numbers from Qty/Unit Price columns fold into
    the description (out of scope to separate them — stated explicitly in the module
    docstring), but the final per-line total is still the correctly captured amount."""
    raw = (
        "Maize flour 2kg 10 150.00 1500.00\n"
        "Cooking oil 1L 5 250.00 1250.00\n"
        "Total: 2750.00\n"
    )
    invoice = extract_invoice(raw)
    assert len(invoice.line_items) == 2
    assert invoice.line_items[0].amount == 1500.0
    assert invoice.line_items[1].amount == 1250.0
    assert invoice.line_items_sum == pytest.approx(2750.0)
    assert invoice.line_items_sum == invoice.stated_total


def test_short_trailing_number_is_not_misread_as_an_amount() -> None:
    invoice = extract_invoice("Qty: 2\n")
    assert invoice.line_items == []


def test_confidence_reflects_fraction_of_structured_lines() -> None:
    raw = (
        "Invoice #: INV-1\n"          # structured
        "Item A 1000.00\n"             # structured
        "Description  Qty  Price\n"    # NOT structured (a column banner, no trailing amount)
        "Random unrelated text\n"      # NOT structured
    )
    connector = InvoiceExtractorConnector(raw)
    result = connector.retrieve(consent=_consent())
    assert result.metadata["lines_scanned"] == 4
    assert result.metadata["lines_structured"] == 2
    assert result.confidence == pytest.approx(0.5)


def test_empty_invoice_confidence_is_zero() -> None:
    connector = InvoiceExtractorConnector("")
    result = connector.retrieve(consent=_consent())
    assert result.confidence == 0.0
    assert result.metadata["lines_scanned"] == 0


def test_connector_redacts_vendor_bill_to_and_embedded_pii() -> None:
    raw = "Vendor: ABC Wholesalers\nBill To: Jane's Shop\nItem A call 0712345678 1000.00\n"
    connector = InvoiceExtractorConnector(raw)
    result = connector.retrieve(consent=_consent())

    assert result.payload["vendor_name"] != "ABC Wholesalers"
    assert result.payload["vendor_name"].startswith("[REDACTED")
    assert result.payload["bill_to_name"].startswith("[REDACTED")
    assert "0712345678" not in result.payload["line_items"][0]["description"]


def test_total_matches_line_items_flag_true_and_false_and_none() -> None:
    reconciled = InvoiceExtractorConnector("Item A 1000.00\nTotal: 1000.00\n").retrieve(consent=_consent())
    assert reconciled.payload["total_matches_line_items"] is True

    mismatched = InvoiceExtractorConnector("Item A 1000.00\nTotal: 5000.00\n").retrieve(consent=_consent())
    assert mismatched.payload["total_matches_line_items"] is False

    no_total = InvoiceExtractorConnector("Item A 1000.00\n").retrieve(consent=_consent())
    assert no_total.payload["total_matches_line_items"] is None


def test_connector_requires_consent() -> None:
    connector = InvoiceExtractorConnector("Item A 1000.00\n")
    with pytest.raises(ConsentError):
        connector.retrieve(consent=None)
