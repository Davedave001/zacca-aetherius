"""Invoice extractor connector (Build Phase 6c, docs/agentic-tool-platform-plan.md).

Structures an already-extracted invoice TEXT (OCR or document-extraction output — the
same "consumes pre-extracted text" scope every informal-source connector in this
codebase keeps to; this module does no OCR itself) into a header (invoice number/date/
vendor/bill-to) and line items (description + amount), plus a transparent
reconciliation between the line items' own sum and the invoice's own stated total.

Signal, not verdict (CLEANROOM.md §3): a mismatch between the line-item sum and the
stated total is exposed as a number for a reviewer or a later wedge to interpret — never
itself a fraud flag, and never a credit signal.

Honest scope, stated plainly rather than overreaching: this handles the common, LINEAR
invoice shape most small-vendor invoices actually use — a labeled header block, one line
item per line each ending in an amount, then a subtotal/tax/total block. It does not
attempt to recover a multi-column table layout an OCR pass may have scrambled, or a
wholly different invoice template. Confidence reflects the fraction of non-header,
non-summary lines this connector could actually structure as a line item — a continuous
measure, not the binary found/not-found `whatsapp_export.py` uses, because invoice
structure quality genuinely varies more than a chat export's rigid line format does.

PII discipline: `vendor_name`/`bill_to_name` are named for `governance.pii.redact()`'s
field-name heuristic; free-text line-item descriptions run through the same function's
content-scan layer for phone numbers/M-Pesa references/IDs embedded in them. Redaction
runs inside `_fetch()` itself, same as every other connector here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.pii import redact
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector

# Header fields require a SPECIFIC label token, not a bare "invoice" — e.g.
# "Invoice Date: ..." must not be captured as the invoice_number field, so
# _INVOICE_NUMBER_RE requires "no."/"#"/"number" immediately after "invoice".
_INVOICE_NUMBER_RE = re.compile(r"^(?:invoice\s*(?:no\.?|#|number)|inv\.?\s*#)\s*[:\-]?\s*(?P<value>[A-Za-z0-9\-/]+)", re.IGNORECASE)
_INVOICE_DATE_RE = re.compile(r"^(?:invoice\s*)?date\s*[:\-]?\s*(?P<value>[\d/\-]+)", re.IGNORECASE)
_VENDOR_NAME_RE = re.compile(r"^(?:vendor|supplier|sold\s*by|from)\s*[:\-]?\s*(?P<value>.+)$", re.IGNORECASE)
_BILL_TO_RE = re.compile(r"^bill\s*to\s*[:\-]?\s*(?P<value>.+)$", re.IGNORECASE)

_SUBTOTAL_RE = re.compile(r"^sub\s*-?\s*total\b.*?(?P<value>[\d,]+(?:\.\d{1,2})?)\s*$", re.IGNORECASE)
_TAX_RE = re.compile(r"^(?:tax|vat)\b.*?(?P<value>[\d,]+(?:\.\d{1,2})?)\s*$", re.IGNORECASE)
_TOTAL_RE = re.compile(r"^(?:grand\s*)?total\b.*?(?P<value>[\d,]+(?:\.\d{1,2})?)\s*$", re.IGNORECASE)

# A line item: some description, then a trailing amount (>= 2 digits, or with a decimal
# point) with optional East African shilling notation. The 2-digit-minimum requirement
# is deliberate — it keeps a bare quantity like "Qty: 2" from being misread as an amount.
_LINE_ITEM_RE = re.compile(
    r"^(?P<description>.+?)\s+(?:ksh|kes|kshs?\.?)?\s*"
    r"(?P<amount>\d{2,}(?:,\d{3})*(?:\.\d{1,2})?|\d\.\d{1,2})\s*/?-?\s*$",
    re.IGNORECASE,
)


@dataclass
class InvoiceLineItem:
    description: str
    amount: float


@dataclass
class ExtractedInvoice:
    invoice_number: str | None
    invoice_date: str | None
    vendor_name: str | None
    bill_to_name: str | None
    line_items: list[InvoiceLineItem]
    subtotal: float | None
    tax: float | None
    stated_total: float | None
    line_items_sum: float
    lines_structured: int
    lines_scanned: int


def _to_amount(raw: str) -> float:
    return float(raw.replace(",", ""))


def extract_invoice(raw_text: str) -> ExtractedInvoice:
    """Parse an already-extracted invoice text into a header, line items, and a
    reconciliation between the line items' own sum and the invoice's stated total.
    """
    invoice_number: str | None = None
    invoice_date: str | None = None
    vendor_name: str | None = None
    bill_to_name: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    stated_total: float | None = None
    line_items: list[InvoiceLineItem] = []

    lines_scanned = 0
    lines_structured = 0

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lines_scanned += 1

        if invoice_number is None and (m := _INVOICE_NUMBER_RE.match(line)):
            invoice_number = m.group("value").strip()
            lines_structured += 1
            continue
        if invoice_date is None and (m := _INVOICE_DATE_RE.match(line)):
            invoice_date = m.group("value").strip()
            lines_structured += 1
            continue
        if bill_to_name is None and (m := _BILL_TO_RE.match(line)):
            bill_to_name = m.group("value").strip()
            lines_structured += 1
            continue
        if vendor_name is None and (m := _VENDOR_NAME_RE.match(line)):
            vendor_name = m.group("value").strip()
            lines_structured += 1
            continue
        if subtotal is None and (m := _SUBTOTAL_RE.match(line)):
            subtotal = _to_amount(m.group("value"))
            lines_structured += 1
            continue
        if tax is None and (m := _TAX_RE.match(line)):
            tax = _to_amount(m.group("value"))
            lines_structured += 1
            continue
        if stated_total is None and (m := _TOTAL_RE.match(line)):
            stated_total = _to_amount(m.group("value"))
            lines_structured += 1
            continue
        if m := _LINE_ITEM_RE.match(line):
            line_items.append(InvoiceLineItem(description=m.group("description").strip(), amount=_to_amount(m.group("amount"))))
            lines_structured += 1
            continue
        # Header text (a "Description  Qty  Unit Price  Total" column banner, a company
        # address, etc.) that matches none of the above — left unstructured rather than
        # guessed at; it counts against this invoice's own confidence, not silently.

    return ExtractedInvoice(
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        vendor_name=vendor_name,
        bill_to_name=bill_to_name,
        line_items=line_items,
        subtotal=subtotal,
        tax=tax,
        stated_total=stated_total,
        line_items_sum=round(sum(item.amount for item in line_items), 2),
        lines_structured=lines_structured,
        lines_scanned=lines_scanned,
    )


class InvoiceExtractorConnector(ReadOnlyConnector):
    name = "retrieve_invoice_extraction"
    description = "Structure an already-extracted invoice text into a header, line items, and a total reconciliation."
    data_category = "invoice"

    def __init__(self, raw_text: str) -> None:
        """`raw_text` is already-extracted invoice text (an OCR or document-extraction
        pass' output) — this connector does no image/PDF processing itself."""
        self._raw_text = raw_text

    def _fetch(self) -> ToolResult:
        invoice = extract_invoice(self._raw_text)
        confidence = round(invoice.lines_structured / invoice.lines_scanned, 4) if invoice.lines_scanned else 0.0

        payload = redact(
            {
                "invoice_number": invoice.invoice_number,
                "invoice_date": invoice.invoice_date,
                "vendor_name": invoice.vendor_name,
                "bill_to_name": invoice.bill_to_name,
                "line_items": [{"description": i.description, "amount": i.amount} for i in invoice.line_items],
                "subtotal": invoice.subtotal,
                "tax": invoice.tax,
                "stated_total": invoice.stated_total,
                "line_items_sum": invoice.line_items_sum,
                # A reviewer's own reconciliation signal — never computed as a verdict
                # here. None when there's no stated total to reconcile against at all.
                "total_matches_line_items": (
                    abs(invoice.line_items_sum - invoice.stated_total) < 1.0
                    if invoice.stated_total is not None
                    else None
                ),
            }
        )
        return ToolResult(
            payload=payload,
            confidence=confidence,
            source="invoice_extractor",
            metadata={
                "lines_structured": invoice.lines_structured,
                "lines_scanned": invoice.lines_scanned,
                "line_item_count": len(invoice.line_items),
            },
        )
