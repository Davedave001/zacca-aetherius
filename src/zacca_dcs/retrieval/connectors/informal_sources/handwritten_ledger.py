"""Handwritten ledger connector (Build Phase 6c, docs/agentic-tool-platform-plan.md).

Structures an already-OCR'd handwritten ledger page (a notebook of dated
sale/purchase/expense lines — the same "consumes pre-extracted text" scope every
informal-source connector in this codebase keeps to; no OCR happens here) into dated,
directional transaction records: date, description, amount, and a transparent
income/expense classification.

Signal, not verdict (CLEANROOM.md §3): every record is a structured read of what a line
said and why it was classified that way — never a credit signal, PD, or score.

Honest scope, stated plainly rather than overreaching: a handwritten ledger is the
LEAST structured of the informal sources this codebase reads — no labels the way an
invoice has ("Vendor:", "Total:"), no rigid line grammar the way a WhatsApp export has.
This connector supports the single most common convention observed across real trader
notebooks: one line per transaction, `<date> <description> <amount>`, date first,
amount last. A ledger that mixes formats, uses running-balance columns, or has entries
split across multiple lines is NOT specially handled — those lines fall through
unstructured, lowering this connector's own confidence rather than guessing.

Ledger dates are written WITHOUT a year in practice (a single notebook page covers one
period; the trader doesn't repeat the year every line) — the caller supplies
`ledger_year` explicitly rather than this module assuming "this year" from wall-clock
time, since a ledger could cover any past period.

Direction (income vs. expense) is a transparent, keyword/sign-based classification, the
same discipline as `whatsapp_export.py`'s order/payment classification — never an
opaque NLP judgement. An explicit leading `-` always wins; absent that, an
expense/income keyword decides; absent both, the line is `"unclassified"` (an amount was
found, but its direction genuinely isn't stated) rather than guessed at.

PII discipline, same as every connector here: the payload runs through
`governance.pii.redact()`'s content-scan layer for phone numbers/M-Pesa references/IDs
embedded in a description. Stated limitation, not hidden: unlike WhatsApp/invoice
connectors (which have a dedicated `sender_name`/`vendor_name` FIELD the field-name
heuristic can catch), a bare personal name written inline in a ledger description
("Sold to Peter") has no dedicated field to redact and content-scan doesn't do generic
name detection — the same acknowledged content-scan limitation `whatsapp_export.py`'s
message text already carries, not a new gap introduced here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.pii import redact
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector

_LEDGER_LINE_RE = re.compile(
    r"^(?P<date>\d{1,2}/\d{1,2}(?:/\d{2,4})?)\s+(?P<description>.+?)\s+"
    r"(?P<sign>-)?\s*(?:ksh|kes|kshs?\.?)?\s*"
    r"(?P<amount>\d{2,}(?:,\d{3})*(?:\.\d{1,2})?|\d\.\d{1,2})\s*/?-?\s*$",
    re.IGNORECASE,
)

_EXPENSE_KEYWORDS = ("bought", "purchase", "paid", "spent", "expense", "restock", "input", "cost")
_INCOME_KEYWORDS = ("sold", "sale", "received", "income")


@dataclass
class LedgerEntry:
    entry_date: date
    description: str
    amount: float
    kind: str  # "income" | "expense" | "unclassified"
    matched_keywords: list[str]


def _parse_ledger_date(raw: str, *, ledger_year: int) -> date:
    """`raw` is "D/M" (the common case — no year written) or "D/M/Y". Ambiguous D/M vs
    M/D (both fields <= 12) defaults to day-first, the same convention
    `whatsapp_export.py`'s date parser uses, for consistency across connectors."""
    parts = raw.split("/")
    if len(parts) == 2:
        a, b = (int(p) for p in parts)
        year = ledger_year
    elif len(parts) == 3:
        a, b, c = (int(p) for p in parts)
        year = c if c > 99 else 2000 + c
    else:
        raise ValueError(f"unrecognised date {raw!r}")

    if a > 12:
        day, month = a, b
    elif b > 12:
        month, day = a, b
    else:
        day, month = a, b  # ambiguous — default to day-first
    return date(year, month, day)


def _to_amount(raw: str) -> float:
    return float(raw.replace(",", ""))


def parse_ledger(raw_text: str, *, ledger_year: int) -> tuple[list[LedgerEntry], int, int]:
    """Parse a raw handwritten-ledger page. Returns (entries, lines_structured,
    lines_scanned) so a caller (here, `_fetch`) can report a confidence fraction."""
    entries: list[LedgerEntry] = []
    lines_scanned = 0
    lines_structured = 0

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lines_scanned += 1

        m = _LEDGER_LINE_RE.match(line)
        if not m:
            continue  # unstructured — left out, counted against confidence

        entry_date = _parse_ledger_date(m.group("date"), ledger_year=ledger_year)
        description = m.group("description").strip()
        amount = _to_amount(m.group("amount"))
        lowered = description.lower()

        if m.group("sign") == "-":
            kind, matched = "expense", []
        elif matched_expense := [kw for kw in _EXPENSE_KEYWORDS if kw in lowered]:
            kind, matched = "expense", matched_expense
        elif matched_income := [kw for kw in _INCOME_KEYWORDS if kw in lowered]:
            kind, matched = "income", matched_income
        else:
            kind, matched = "unclassified", []

        entries.append(
            LedgerEntry(entry_date=entry_date, description=description, amount=amount, kind=kind, matched_keywords=matched)
        )
        lines_structured += 1

    return entries, lines_structured, lines_scanned


class HandwrittenLedgerConnector(ReadOnlyConnector):
    name = "retrieve_handwritten_ledger"
    description = "Structure an already-OCR'd handwritten ledger page into dated, directional transaction entries."
    data_category = "handwritten_ledger"

    def __init__(self, raw_text: str, *, ledger_year: int) -> None:
        """`raw_text` is already-OCR'd ledger text — this connector does no image
        processing itself. `ledger_year` applies to any line written without one
        (the common case), since this module never assumes "this year" from
        wall-clock time for data that could cover any past period."""
        self._raw_text = raw_text
        self._ledger_year = ledger_year

    def _fetch(self) -> ToolResult:
        entries, structured, scanned = parse_ledger(self._raw_text, ledger_year=self._ledger_year)
        confidence = round(structured / scanned, 4) if scanned else 0.0

        income_total = round(sum(e.amount for e in entries if e.kind == "income"), 2)
        expense_total = round(sum(e.amount for e in entries if e.kind == "expense"), 2)

        payload = redact(
            {
                "entries": [
                    {
                        "entry_date": e.entry_date.isoformat(),
                        "description": e.description,
                        "amount": e.amount,
                        "kind": e.kind,
                        "matched_keywords": e.matched_keywords,
                    }
                    for e in entries
                ],
                "income_total": income_total,
                "expense_total": expense_total,
                "net_total": round(income_total - expense_total, 2),
            }
        )
        return ToolResult(
            payload=payload,
            confidence=confidence,
            source="handwritten_ledger",
            metadata={
                "lines_structured": structured,
                "lines_scanned": scanned,
                "entry_count": len(entries),
                "unclassified_count": sum(1 for e in entries if e.kind == "unclassified"),
            },
        )
