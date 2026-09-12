"""Build Phase 6c — WhatsApp chat-export connector (docs/agentic-tool-platform-plan.md).

Covers both real export line formats (iOS bracketed, Android dash-separated),
multi-line continuation folding, transparent transaction extraction, and the PII
discipline (sender identifiers are personal by construction, never a pseudonym as
exported — redaction must run before anything leaves the connector).
"""

from __future__ import annotations

from datetime import date, time

from zacca_dcs.governance.consent import ConsentRecord
from zacca_dcs.retrieval.connectors.informal_sources.whatsapp_export import (
    WhatsAppExportConnector,
    _parse_date,
    extract_transactions,
    parse_export,
)


def _consent(category: str = "whatsapp_export") -> ConsentRecord:
    return ConsentRecord(subject_pseudo_id="trader-1", lawful_basis="consent", scope=[category], granted=True)


# ── date parsing ─────────────────────────────────────────────────────────────────────────


def test_unambiguous_dates_resolve_by_the_field_over_12() -> None:
    assert _parse_date("15/08/2023") == date(2023, 8, 15)  # first field > 12 -> day first
    assert _parse_date("8/15/23") == date(2023, 8, 15)     # second field > 12 -> month first


def test_ambiguous_date_defaults_to_day_first() -> None:
    assert _parse_date("5/8/23") == date(2023, 8, 5)  # both <= 12 -> day-first assumption


def test_malformed_date_raises() -> None:
    import pytest

    with pytest.raises(ValueError):
        _parse_date("not-a-date")


# ── export parsing ───────────────────────────────────────────────────────────────────────


def test_parses_ios_export_format() -> None:
    raw = (
        "[8/15/23, 9:14:32 AM] Jane Trader: Order confirmed - 2 bags flour, Ksh 2400\n"
        "[8/15/23, 9:15:01 AM] Jane Trader: Paid via Mpesa\n"
    )
    messages = parse_export(raw)
    assert len(messages) == 2
    assert messages[0].sender_name == "Jane Trader"
    assert messages[0].message_date == date(2023, 8, 15)
    assert messages[0].message_time == time(9, 14, 32)
    assert "Ksh 2400" in messages[0].text


def test_parses_android_export_format() -> None:
    raw = "15/08/2023, 09:14 - Jane Trader: Order confirmed - 2 bags flour, Ksh 2400\n"
    messages = parse_export(raw)
    assert len(messages) == 1
    assert messages[0].sender_name == "Jane Trader"
    assert messages[0].message_date == date(2023, 8, 15)
    assert messages[0].message_time == time(9, 14)


def test_multiline_message_is_folded_into_the_previous_message() -> None:
    raw = (
        "[8/15/23, 9:14:32 AM] Jane Trader: Order confirmed\n"
        "2 bags flour\n"
        "Ksh 2400 total\n"
        "[8/15/23, 9:20:00 AM] Jane Trader: Thanks!\n"
    )
    messages = parse_export(raw)
    assert len(messages) == 2  # the wrapped lines did NOT become their own messages
    assert messages[0].text == "Order confirmed\n2 bags flour\nKsh 2400 total"
    assert messages[1].text == "Thanks!"


def test_line_before_any_recognised_message_is_skipped_not_misparsed() -> None:
    raw = (
        "Messages to this chat and calls are now secured with end-to-end encryption.\n"
        "[8/15/23, 9:14:32 AM] Jane Trader: Order confirmed, Ksh 2400\n"
    )
    messages = parse_export(raw)
    assert len(messages) == 1
    assert messages[0].sender_name == "Jane Trader"


def test_empty_export_produces_no_messages() -> None:
    assert parse_export("") == []
    assert parse_export("\n\n\n") == []


# ── transaction extraction ──────────────────────────────────────────────────────────────


def test_extract_transactions_classifies_payment_order_and_mention() -> None:
    raw = (
        "[1/1/24, 10:00 AM] Jane: Order confirmed - Ksh 1500\n"
        "[1/1/24, 10:05 AM] Jane: Paid via Mpesa, Ksh 1500\n"
        "[1/1/24, 10:10 AM] Jane: Total so far Ksh 1500\n"  # amount, no keyword -> mention
        "[1/1/24, 10:15 AM] Jane: See you tomorrow\n"  # no amount -> excluded entirely
    )
    messages = parse_export(raw)
    transactions = extract_transactions(messages)

    assert len(transactions) == 3
    assert transactions[0].kind == "order"
    assert "order" in transactions[0].matched_keywords
    assert transactions[1].kind == "payment"
    assert "paid" in transactions[1].matched_keywords
    assert transactions[2].kind == "mention"
    assert transactions[2].matched_keywords == []
    assert all(t.amount == 1500.0 for t in transactions)


def test_amount_formats_recognised() -> None:
    for text, expected in [
        ("Ksh 2,400 paid", 2400.0),
        ("KES 500.50 paid", 500.5),
        ("2400/- paid", 2400.0),
        ("Kshs. 100 paid", 100.0),
    ]:
        raw = f"[1/1/24, 10:00 AM] Jane: {text}\n"
        transactions = extract_transactions(parse_export(raw))
        assert len(transactions) == 1, text
        assert transactions[0].amount == expected, text


# ── connector: PII discipline + confidence ──────────────────────────────────────────────


def test_connector_redacts_sender_name_and_embedded_pii() -> None:
    raw = "[1/1/24, 10:00 AM] Jane Trader: Paid Ksh 2400, call me on 0712345678\n"
    connector = WhatsAppExportConnector(raw)
    result = connector.retrieve(consent=_consent())

    message = result.payload["messages"][0]
    assert message["sender_name"] != "Jane Trader"
    assert message["sender_name"].startswith("[REDACTED")
    assert "0712345678" not in message["text"]
    assert "[REDACTED:phone" in message["text"]


def test_repeat_sender_redaction_is_deterministic_for_counting() -> None:
    """The same real sender must collapse to the same redacted token across messages —
    a future repeat-customer tool (Build Phase 6d) needs to count distinct senders
    without ever seeing a real name."""
    raw = (
        "[1/1/24, 10:00 AM] Jane Trader: Paid Ksh 2400\n"
        "[1/2/24, 10:00 AM] Jane Trader: Paid Ksh 1800\n"
        "[1/3/24, 10:00 AM] Someone Else: Paid Ksh 900\n"
    )
    connector = WhatsAppExportConnector(raw)
    result = connector.retrieve(consent=_consent())

    senders = [m["sender_name"] for m in result.payload["messages"]]
    assert senders[0] == senders[1]  # same real sender -> same token
    assert senders[0] != senders[2]  # different real sender -> different token


def test_connector_confidence_is_zero_when_nothing_parses() -> None:
    connector = WhatsAppExportConnector("this is not a whatsapp export at all")
    result = connector.retrieve(consent=_consent())
    assert result.confidence == 0.0
    assert result.metadata["found"] is False


def test_connector_confidence_is_one_when_messages_are_found() -> None:
    connector = WhatsAppExportConnector("[1/1/24, 10:00 AM] Jane: hello\n")
    result = connector.retrieve(consent=_consent())
    assert result.confidence == 1.0
    assert result.metadata["found"] is True
    assert result.metadata["message_count"] == 1


def test_connector_requires_consent() -> None:
    import pytest

    from zacca_dcs.governance.consent import ConsentError

    connector = WhatsAppExportConnector("[1/1/24, 10:00 AM] Jane: hello\n")
    with pytest.raises(ConsentError):
        connector.retrieve(consent=None)
