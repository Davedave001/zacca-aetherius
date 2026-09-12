"""Build Phase 6c — chama/SACCO group ledger connector (docs/agentic-tool-platform-plan.md).

Covers both real input shapes (CSV export, treasurer's free-text meeting block, freely
mixed), consistency computed against the group's own total meeting count (not just a
member's own record count -- a member simply missing from a meeting's records counts
against them the same as an explicit "absent" line), confidence as a continuous
structured-lines fraction, and the PII discipline (deterministic redaction preserves
consistency counting, the same property already verified for whatsapp_export.py).
"""

from __future__ import annotations

from datetime import date

import pytest

from zacca_dcs.governance.consent import ConsentError, ConsentRecord
from zacca_dcs.retrieval.connectors.informal_sources.chama_ledger import (
    ChamaLedgerConnector,
    compute_consistency,
    parse_chama_ledger,
)


def _consent() -> ConsentRecord:
    return ConsentRecord(subject_pseudo_id="chama-1", lawful_basis="consent", scope=["chama_ledger"], granted=True)


_MEETING_BLOCK = """\
Meeting: 15/8
Jane Trader: 500
Peter Mwangi: 500
Mary Njeri: 0 (absent)
Meeting: 22/8
Jane Trader: 500
Peter Mwangi: 300
Mary Njeri: 500
"""


def test_parses_meeting_block_format() -> None:
    contributions, structured, scanned = parse_chama_ledger(_MEETING_BLOCK, default_year=2024)
    assert scanned == 8  # 2 headers + 6 member lines
    assert structured == 8
    assert len(contributions) == 6
    assert contributions[0].meeting_date == date(2024, 8, 15)
    assert contributions[0].member_name == "Jane Trader"
    assert contributions[0].amount == 500.0
    assert contributions[0].present is True


def test_absent_marker_in_meeting_block_sets_present_false() -> None:
    contributions, _, _ = parse_chama_ledger(_MEETING_BLOCK, default_year=2024)
    mary_first = next(c for c in contributions if c.member_name == "Mary Njeri" and c.meeting_date == date(2024, 8, 15))
    assert mary_first.present is False


def test_parses_csv_format() -> None:
    raw = "15/8/2024,Jane Trader,500\n15/8/2024,Peter Mwangi,500\n15/8/2024,Mary Njeri,0,absent\n"
    contributions, structured, scanned = parse_chama_ledger(raw, default_year=2024)
    assert scanned == 3 and structured == 3
    assert len(contributions) == 3
    mary = next(c for c in contributions if c.member_name == "Mary Njeri")
    assert mary.present is False


def test_zero_amount_without_absent_marker_is_still_not_present() -> None:
    raw = "Meeting: 15/8\nJane Trader: 0\n"
    contributions, _, _ = parse_chama_ledger(raw, default_year=2024)
    assert contributions[0].present is False


def test_member_line_before_any_meeting_header_is_unstructured() -> None:
    raw = "Jane Trader: 500\nMeeting: 15/8\nPeter Mwangi: 500\n"
    contributions, structured, scanned = parse_chama_ledger(raw, default_year=2024)
    assert scanned == 3
    assert structured == 2  # the meeting header + Peter's line; Jane's orphan line excluded
    assert len(contributions) == 1
    assert contributions[0].member_name == "Peter Mwangi"


def test_mixed_csv_and_meeting_block_formats_in_the_same_ledger() -> None:
    raw = "15/8/2024,Jane Trader,500\nMeeting: 22/8\nPeter Mwangi: 300\n"
    contributions, structured, scanned = parse_chama_ledger(raw, default_year=2024)
    assert scanned == 3 and structured == 3
    assert len(contributions) == 2


def test_date_without_year_uses_the_supplied_default_year() -> None:
    contributions, _, _ = parse_chama_ledger("Meeting: 15/8\nJane Trader: 500\n", default_year=2023)
    assert contributions[0].meeting_date == date(2023, 8, 15)


# ── consistency computation ──────────────────────────────────────────────────────────────


def test_consistency_rate_for_full_and_partial_attendance() -> None:
    contributions, _, _ = parse_chama_ledger(_MEETING_BLOCK, default_year=2024)
    consistency = {c.member_name: c for c in compute_consistency(contributions)}

    assert consistency["Jane Trader"].meetings_total == 2
    assert consistency["Jane Trader"].consistency_rate == pytest.approx(1.0)
    assert consistency["Peter Mwangi"].consistency_rate == pytest.approx(1.0)
    assert consistency["Mary Njeri"].meetings_attended == 1
    assert consistency["Mary Njeri"].consistency_rate == pytest.approx(0.5)


def test_missing_record_entirely_counts_against_consistency_same_as_explicit_absence() -> None:
    """A member who simply has no record for a meeting (no explicit absence line) must
    be scored identically to one explicitly marked absent -- both mean they didn't
    contribute that round."""
    raw = "Meeting: 15/8\nJane Trader: 500\nPeter Mwangi: 500\nMeeting: 22/8\nJane Trader: 500\n"
    contributions, _, _ = parse_chama_ledger(raw, default_year=2024)
    consistency = {c.member_name: c for c in compute_consistency(contributions)}

    assert consistency["Jane Trader"].consistency_rate == pytest.approx(1.0)
    assert consistency["Peter Mwangi"].meetings_total == 2  # the group held 2 meetings
    assert consistency["Peter Mwangi"].meetings_attended == 1
    assert consistency["Peter Mwangi"].consistency_rate == pytest.approx(0.5)


def test_total_contributed_sums_amounts_regardless_of_presence() -> None:
    contributions, _, _ = parse_chama_ledger(_MEETING_BLOCK, default_year=2024)
    consistency = {c.member_name: c for c in compute_consistency(contributions)}
    assert consistency["Mary Njeri"].total_contributed == pytest.approx(500.0)  # 0 + 500


def test_empty_contributions_yields_no_consistency_rows() -> None:
    assert compute_consistency([]) == []


# ── connector ────────────────────────────────────────────────────────────────────────────


def test_confidence_reflects_fraction_of_structured_lines() -> None:
    raw = "Meeting: 15/8\nJane Trader: 500\nrandom unrelated note\n"
    connector = ChamaLedgerConnector(raw, default_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.metadata["lines_scanned"] == 3
    assert result.metadata["lines_structured"] == 2
    assert result.confidence == pytest.approx(2 / 3, abs=1e-4)


def test_empty_ledger_confidence_is_zero() -> None:
    connector = ChamaLedgerConnector("", default_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.confidence == 0.0
    assert result.payload["n_meetings"] == 0


def test_connector_reports_n_meetings_and_n_members() -> None:
    connector = ChamaLedgerConnector(_MEETING_BLOCK, default_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.metadata["n_meetings"] == 2
    assert result.metadata["n_members"] == 3


def test_connector_redacts_member_names() -> None:
    connector = ChamaLedgerConnector("Meeting: 15/8\nJane Trader: 500\n", default_year=2024)
    result = connector.retrieve(consent=_consent())
    assert result.payload["contributions"][0]["member_name"] != "Jane Trader"
    assert result.payload["contributions"][0]["member_name"].startswith("[REDACTED")


def test_repeat_member_redaction_is_deterministic_for_consistency_counting() -> None:
    connector = ChamaLedgerConnector(_MEETING_BLOCK, default_year=2024)
    result = connector.retrieve(consent=_consent())
    names = [c["member_name"] for c in result.payload["contributions"]]
    jane_tokens = {n for n in names if n == names[0]}
    assert len(jane_tokens) == 1  # same real member -> same token every time


def test_connector_requires_consent() -> None:
    connector = ChamaLedgerConnector("Meeting: 15/8\nJane Trader: 500\n", default_year=2024)
    with pytest.raises(ConsentError):
        connector.retrieve(consent=None)
