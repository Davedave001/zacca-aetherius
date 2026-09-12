"""WhatsApp chat-export connector (Build Phase 6c, docs/agentic-tool-platform-plan.md).

Parses a standard WhatsApp "Export Chat" (.txt, media omitted) into structured,
timestamped messages, then extracts transaction-LIKE messages (an amount plus an
order/payment keyword) with fully transparent, reconstructable extraction reasoning —
never a black-box NLP classifier. This is the parsing/extraction layer only: turning
sales velocity, turnover, or repeat-customer metrics out of the extracted transactions
is a separate, later tool (Build Phase 6d) that consumes this connector's output — not
something this module computes itself.

Signal, not verdict (CLEANROOM.md §3): every output here is a structured record of what
a message said and why it was classified as transaction-like — never a credit signal,
PD, or score.

PII discipline: a WhatsApp sender identifier is personal by construction — a saved
contact name or a raw phone number, never a pseudonym. Every message/transaction record
below carries the field as `sender_name` specifically so `governance.pii.redact()`'s
existing field-name heuristic redacts it automatically (and, since that redaction hashes
deterministically, the same real sender always collapses to the same token — "repeat
sender" counting for a future 6d tool survives redaction, it doesn't require a bespoke
pseudonymiser here). Message text runs through the same function's content-scan layer
for phone numbers/M-Pesa references/IDs embedded in free text. `WhatsAppExportConnector`
always returns already-redacted payloads — nothing here should ever be persisted or
logged before `redact()` has run, so it runs inside `_fetch()` itself, not left to a
caller to remember.

Honest gap, stated plainly (same discipline as `case_ingestion_poller.py`'s directory
caveat): the two line formats parsed here (iOS's `[...]`-bracketed style, Android's
`-`-separated style) cover WhatsApp's own two platforms as of this writing. A line that
matches neither is treated as a continuation of the previous message — WhatsApp itself
wraps multi-line messages exactly this way — never dropped or misparsed as a new one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.pii import redact
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector

# iOS: "[8/15/23, 9:14:32 AM] Sender: text"  (also 24h / no-seconds variants)
_IOS_LINE_RE = re.compile(
    r"^\[(?P<date>\d{1,4}/\d{1,2}/\d{1,4}),\s*"
    r"(?P<time>\d{1,2}:\d{2}(?::\d{2})?\s?(?:[APap][Mm])?)\]\s*"
    r"(?P<sender>[^:]+):\s?(?P<text>.*)$"
)
# Android: "15/08/2023, 09:14 - Sender: text"  (also AM/PM / with-seconds variants)
_ANDROID_LINE_RE = re.compile(
    r"^(?P<date>\d{1,4}/\d{1,2}/\d{1,4}),\s*"
    r"(?P<time>\d{1,2}:\d{2}(?::\d{2})?\s?(?:[APap][Mm])?)\s*-\s*"
    r"(?P<sender>[^:]+):\s?(?P<text>.*)$"
)

# East African shilling notation: "Ksh 2,400", "KES 2400.50", "Kshs. 2400", "2400/-".
_AMOUNT_RE = re.compile(
    r"(?:ksh|kes|kshs?)\.?\s*([\d,]+(?:\.\d{1,2})?)|([\d,]{3,}(?:\.\d{1,2})?)\s*/-",
    re.IGNORECASE,
)

# Transparent keyword bands — a reviewer can see exactly why a message was classified
# as an order or a payment, never an opaque NLP judgement call.
_ORDER_KEYWORDS = ("order", "book", "reserve", "confirm", "delivery", "pickup", "pick up")
_PAYMENT_KEYWORDS = ("paid", "payment", "mpesa", "received", "sent", "transfer", "deposit")


@dataclass
class WhatsAppMessage:
    message_date: date
    message_time: time | None
    sender_name: str  # named for governance.pii.redact()'s field-name heuristic
    text: str


@dataclass
class ExtractedTransaction:
    message_date: date
    sender_name: str
    amount: float
    kind: str  # "order" | "payment" | "mention" (amount present, no keyword matched)
    matched_keywords: list[str]
    text: str  # the ORIGINAL message text this was extracted from — reconstructable


def _parse_date(raw: str) -> date:
    """`raw` is "A/B/C", each field 1-4 digits — WhatsApp's own date format varies by
    phone locale. When both A and B could plausibly be a day or a month (both <= 12),
    this assumes day-first (D/M/Y), the common convention across East Africa — the
    region this codebase's field study is grounded in — rather than guessing silently.
    A field > 12 unambiguously resolves the format either way, overriding the default.
    """
    parts = raw.split("/")
    if len(parts) != 3:
        raise ValueError(f"unrecognised date {raw!r}")
    a, b, c = (int(p) for p in parts)
    year = c if c > 99 else 2000 + c
    if a > 12:
        day, month = a, b
    elif b > 12:
        month, day = a, b
    else:
        day, month = a, b  # ambiguous — default to day-first
    return date(year, month, day)


def _parse_time(raw: str) -> time | None:
    raw = raw.strip()
    for fmt in ("%I:%M:%S %p", "%I:%M %p", "%H:%M:%S", "%H:%M"):
        try:
            # WhatsApp exports carry no timezone at all — a naive local wall-clock time
            # is the correct, honest result here, not a bug to silence blindly.
            return datetime.strptime(raw, fmt).time()  # noqa: DTZ007
        except ValueError:
            continue
    return None


def parse_export(raw_text: str) -> list[WhatsAppMessage]:
    """Parse a raw WhatsApp "Export Chat" (.txt, media omitted). A line matching neither
    known timestamp format is folded into the PREVIOUS message's text as a continuation
    line, rather than dropped or misparsed as a message of its own — this is exactly how
    WhatsApp itself renders a multi-line message in the export.
    """
    messages: list[WhatsAppMessage] = []
    for raw_line in raw_text.splitlines():
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            continue
        m = _IOS_LINE_RE.match(line) or _ANDROID_LINE_RE.match(line)
        if m:
            messages.append(
                WhatsAppMessage(
                    message_date=_parse_date(m.group("date")),
                    message_time=_parse_time(m.group("time")),
                    sender_name=m.group("sender").strip(),
                    text=m.group("text").strip(),
                )
            )
        elif messages:
            messages[-1].text = f"{messages[-1].text}\n{line.strip()}"
        # else: a line before any recognised message (e.g. an export header) is skipped.
    return messages


def _parse_amount(text: str) -> float | None:
    m = _AMOUNT_RE.search(text)
    if not m:
        return None
    raw = (m.group(1) or m.group(2)).replace(",", "")
    try:
        return float(raw)
    except ValueError:
        return None


def extract_transactions(messages: list[WhatsAppMessage]) -> list[ExtractedTransaction]:
    """Amount-bearing messages, classified by transparent keyword match. A message with
    an amount but no keyword match is still returned (`kind="mention"`) rather than
    dropped — it may still be a real sale a downstream tool wants to see — with
    `matched_keywords` making the classification's own reasoning fully reconstructable.
    """
    out: list[ExtractedTransaction] = []
    for msg in messages:
        amount = _parse_amount(msg.text)
        if amount is None:
            continue
        lowered = msg.text.lower()
        matched_payment = [kw for kw in _PAYMENT_KEYWORDS if kw in lowered]
        matched_order = [kw for kw in _ORDER_KEYWORDS if kw in lowered]
        if matched_payment:
            kind, matched = "payment", matched_payment
        elif matched_order:
            kind, matched = "order", matched_order
        else:
            kind, matched = "mention", []
        out.append(
            ExtractedTransaction(
                message_date=msg.message_date,
                sender_name=msg.sender_name,
                amount=amount,
                kind=kind,
                matched_keywords=matched,
                text=msg.text,
            )
        )
    return out


class WhatsAppExportConnector(ReadOnlyConnector):
    name = "retrieve_whatsapp_export"
    description = "Parse a WhatsApp chat export into structured, transaction-like messages."
    data_category = "whatsapp_export"

    def __init__(self, raw_text: str) -> None:
        """`raw_text` is the already-exported chat text (WhatsApp's own "Export Chat ->
        Without Media" output) — this connector does no file-format conversion, the
        same "consumes already-extracted text" scope every informal-source connector in
        this codebase keeps to."""
        self._raw_text = raw_text

    def _fetch(self) -> ToolResult:
        messages = parse_export(self._raw_text)
        transactions = extract_transactions(messages)
        found = bool(messages)
        payload = redact(
            {
                "messages": [
                    {
                        "message_date": m.message_date.isoformat(),
                        "sender_name": m.sender_name,
                        "text": m.text,
                    }
                    for m in messages
                ],
                "transactions": [
                    {
                        "message_date": t.message_date.isoformat(),
                        "sender_name": t.sender_name,
                        "amount": t.amount,
                        "kind": t.kind,
                        "matched_keywords": t.matched_keywords,
                        "text": t.text,
                    }
                    for t in transactions
                ],
            }
        )
        return ToolResult(
            payload=payload,
            # Same binary confidence MacroIndicatorsConnector already uses for "found" —
            # no fabricated precision about how WELL something parsed, just whether
            # anything recognisable was found at all.
            confidence=1.0 if found else 0.0,
            source="whatsapp_export",
            metadata={
                "found": found,
                "message_count": len(messages),
                "transaction_count": len(transactions),
            },
        )
