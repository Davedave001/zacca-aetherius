"""Chama/SACCO group ledger connector (Build Phase 6c, docs/agentic-tool-platform-plan.md).

Structures an already-transcribed chama/SACCO contribution ledger (a treasurer's meeting
book, or a simple spreadsheet export — the same "consumes pre-extracted text" scope
every informal-source connector in this codebase keeps to) into per-meeting
contributions and, unlike the other three informal-source connectors, ALSO computes each
member's contribution consistency rate directly. This is a deliberate difference from
`whatsapp_export.py`/`invoice_extractor.py`/`handwritten_ledger.py`, which stop at
parsing and leave analytics to a later Build Phase 6d tool: group contribution
consistency is the plan's own single named tool for this source (docs/
agentic-tool-platform-plan.md §3), not a separate parsing step plus a separate
analytics step, and the aggregate (attended / total meetings) is exactly as transparent
and low-risk as the counts `MpesaHistoryConnector` already returns directly.

Signal, not verdict (CLEANROOM.md §3): a consistency rate is a descriptive statistic
about a member's OWN group-savings discipline — the positive counterpart to
`wedges/cascade_risk/schema.py`'s `Member.savings_balance` (a standing figure) and
guarantor-exposure logic (the negative, over-exposure signal) — never a credit score,
PD, or approve/deny signal itself.

Two input shapes supported, both real-world: a CSV-style export
(`date,member,amount[,status]`) and a treasurer's free-text meeting block (`Meeting:
<date>` followed by `<member>: <amount>` lines until the next meeting header). A line
matching neither, or a member line with no meeting header above it (so which meeting it
belongs to is unknown), is left unstructured rather than guessed at.

Meeting dates are commonly written without a year (a weekly meeting book doesn't repeat
it every entry) — the caller supplies `default_year` explicitly, the same discipline
`handwritten_ledger.py` uses, rather than assuming "this year" from wall-clock time.

PII discipline, same as every connector here: every record's field is named
`member_name` specifically so `governance.pii.redact()`'s field-name heuristic redacts
it automatically, and because that redaction hashes deterministically, the same real
member collapses to the same token across meetings — consistency counting survives
redaction with no bespoke pseudonymiser needed, the same property already verified for
`whatsapp_export.py`'s `sender_name`.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.pii import redact
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector

_MEETING_HEADER_RE = re.compile(r"^(?:meeting|date)\s*[:\-]?\s*(?P<date>\d{1,4}[/\-]\d{1,2}(?:[/\-]\d{1,4})?)\s*$", re.IGNORECASE)
_MEMBER_LINE_RE = re.compile(r"^(?P<member>[^:]+):\s*(?P<amount>\d+(?:\.\d{1,2})?)\s*(?P<absent>\(?\s*absent\s*\)?)?\s*$", re.IGNORECASE)
_CSV_LINE_RE = re.compile(
    r"^(?P<date>\d{1,4}[/\-]\d{1,2}(?:[/\-]\d{1,4})?)\s*,\s*(?P<member>[^,]+)\s*,\s*"
    r"(?P<amount>\d+(?:\.\d{1,2})?)\s*(?:,\s*(?P<status>\w+))?\s*$"
)


@dataclass
class MemberContribution:
    meeting_date: date
    member_name: str  # named for governance.pii.redact()'s field-name heuristic
    amount: float
    present: bool


@dataclass
class MemberConsistency:
    member_name: str
    meetings_attended: int
    meetings_total: int
    total_contributed: float
    consistency_rate: float


def _parse_date(raw: str, *, default_year: int) -> date:
    """Same ambiguous-D/M-defaults-to-day-first convention as every other connector's
    date parser in this codebase, for consistency across all of them. A 2-field date
    uses `default_year`; a 3-field date's own year overrides it."""
    parts = re.split(r"[/\-]", raw)
    if len(parts) == 2:
        a, b = (int(p) for p in parts)
        year = default_year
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


def parse_chama_ledger(raw_text: str, *, default_year: int) -> tuple[list[MemberContribution], int, int]:
    """Parse a raw chama/SACCO ledger (CSV lines and/or a meeting-block transcription,
    freely mixed). Returns (contributions, lines_structured, lines_scanned)."""
    contributions: list[MemberContribution] = []
    current_meeting_date: date | None = None
    lines_scanned = 0
    lines_structured = 0

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lines_scanned += 1

        if m := _CSV_LINE_RE.match(line):
            meeting_date = _parse_date(m.group("date"), default_year=default_year)
            amount = float(m.group("amount"))
            status = (m.group("status") or "").lower()
            present = status != "absent" and amount > 0
            contributions.append(
                MemberContribution(meeting_date=meeting_date, member_name=m.group("member").strip(), amount=amount, present=present)
            )
            lines_structured += 1
            continue

        if m := _MEETING_HEADER_RE.match(line):
            current_meeting_date = _parse_date(m.group("date"), default_year=default_year)
            lines_structured += 1
            continue

        if current_meeting_date is not None and (m := _MEMBER_LINE_RE.match(line)):
            amount = float(m.group("amount"))
            present = not bool(m.group("absent")) and amount > 0
            contributions.append(
                MemberContribution(meeting_date=current_meeting_date, member_name=m.group("member").strip(), amount=amount, present=present)
            )
            lines_structured += 1
            continue

        # unstructured — a member line with no meeting header above it, or a line
        # matching none of the known shapes — left out rather than guessed at.

    return contributions, lines_structured, lines_scanned


def compute_consistency(contributions: list[MemberContribution]) -> list[MemberConsistency]:
    """Each member's consistency rate is attended-meetings / the GROUP's total distinct
    meeting dates across every member — a member simply missing from a meeting's
    records (no explicit absence line) is treated identically to an explicit "absent"
    entry, since either way they didn't contribute that round."""
    total_meetings = sorted({c.meeting_date for c in contributions})
    n_meetings = len(total_meetings)

    by_member: dict[str, list[MemberContribution]] = defaultdict(list)
    for c in contributions:
        by_member[c.member_name].append(c)

    results: list[MemberConsistency] = []
    for member, member_contribs in by_member.items():
        attended = sum(1 for c in member_contribs if c.present)
        total = sum(c.amount for c in member_contribs)
        rate = round(attended / n_meetings, 4) if n_meetings else 0.0
        results.append(
            MemberConsistency(
                member_name=member,
                meetings_attended=attended,
                meetings_total=n_meetings,
                total_contributed=round(total, 2),
                consistency_rate=rate,
            )
        )
    return results


class ChamaLedgerConnector(ReadOnlyConnector):
    name = "retrieve_chama_ledger"
    description = "Structure a chama/SACCO group contribution ledger into per-member consistency rates."
    data_category = "chama_ledger"

    def __init__(self, raw_text: str, *, default_year: int) -> None:
        """`raw_text` is an already-transcribed ledger (CSV export or free-text meeting
        block) — this connector does no OCR or spreadsheet parsing itself. `default_year`
        applies to any date written without one (the common case for a weekly meeting
        book), since this module never assumes "this year" from wall-clock time."""
        self._raw_text = raw_text
        self._default_year = default_year

    def _fetch(self) -> ToolResult:
        contributions, structured, scanned = parse_chama_ledger(self._raw_text, default_year=self._default_year)
        consistency = compute_consistency(contributions)
        confidence = round(structured / scanned, 4) if scanned else 0.0
        n_meetings = consistency[0].meetings_total if consistency else 0

        payload = redact(
            {
                "contributions": [
                    {
                        "meeting_date": c.meeting_date.isoformat(),
                        "member_name": c.member_name,
                        "amount": c.amount,
                        "present": c.present,
                    }
                    for c in contributions
                ],
                "member_consistency": [
                    {
                        "member_name": m.member_name,
                        "meetings_attended": m.meetings_attended,
                        "meetings_total": m.meetings_total,
                        "total_contributed": m.total_contributed,
                        "consistency_rate": m.consistency_rate,
                    }
                    for m in consistency
                ],
                "n_meetings": n_meetings,
            }
        )
        return ToolResult(
            payload=payload,
            confidence=confidence,
            source="chama_ledger",
            metadata={
                "lines_structured": structured,
                "lines_scanned": scanned,
                "n_meetings": n_meetings,
                "n_members": len(consistency),
            },
        )
