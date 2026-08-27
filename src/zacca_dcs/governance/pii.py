"""PII redaction (cross-cutting; used by the audit graph before persistence).

⚠️ CLEANROOM.md §2: the Aetherius reference implementation's PII check MISSED real,
confirmed cases (records marked "safe" that still held raw PII). This is built
independently and tested against those failure modes, not assumed to work.

Two layers, belt-and-suspenders — because the reference failed by relying on one:
  • FIELD-NAME heuristic — a key that looks like PII (name / phone / address / national_id
    / mpesa / ...) has its whole value redacted, and
  • CONTENT scan — remaining free-text values are scanned for PII *embedded* in them
    (email, Kenyan MSISDN, national ID, M-Pesa reference, IP address). This is the layer
    that catches the "safe"-looking record with PII hiding in a notes field.

Redaction is one-way (a short hash, not the value) and idempotent (already-redacted values
are left untouched). Non-PII values pass through unchanged.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

_REDACTION_PREFIX = "[REDACTED"
_TOKEN_RE = re.compile(r"\[REDACTED:[^\]]*\]")

# A key containing any of these tokens has its whole value redacted.
_PII_FIELD_TOKENS = (
    "name", "phone", "msisdn", "mobile", "email", "address", "location",
    "national_id", "nationalid", "id_number", "idnumber", "passport",
    "dob", "birth", "mpesa", "till", "paybill", "account", "iban", "card",
)

# Content patterns for PII inside free-text values. Order matters: structured
# identifiers first so their digits aren't re-matched by the broader national-ID rule.
_CONTENT_PATTERNS: tuple[tuple[str, "re.Pattern[str]"], ...] = (
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"(?:\+?254|0)[17]\d{8}\b")),           # Kenyan MSISDN, all formats
    ("mpesa_ref", re.compile(r"\b[A-Z0-9]{10}\b")),             # Safaricom transaction code
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("national_id", re.compile(r"\b\d{7,8}\b")),                # Kenyan national ID
)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def _token(category: str, value: str) -> str:
    return f"[REDACTED:{category}:{_hash(value)}]"


def _looks_redacted(value: str) -> bool:
    return value.startswith(_REDACTION_PREFIX)


def _field_is_pii(key: str) -> bool:
    k = key.lower()
    return any(tok in k for tok in _PII_FIELD_TOKENS)


def _redact_text(text: str) -> str:
    """Redact PII substrings inside a free-text value, preserving any existing tokens.

    Splitting on existing [REDACTED:...] tokens and scanning only the gaps makes this
    idempotent — a second pass can't re-redact an already-redacted span.
    """
    if _looks_redacted(text):
        return text
    segments = _TOKEN_RE.split(text)
    existing = _TOKEN_RE.findall(text)
    rebuilt: list[str] = []
    for i, segment in enumerate(segments):
        for category, pattern in _CONTENT_PATTERNS:
            segment = pattern.sub(lambda m, c=category: _token(c, m.group(0)), segment)
        rebuilt.append(segment)
        if i < len(existing):
            rebuilt.append(existing[i])
    return "".join(rebuilt)


def redact(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of `payload` with PII redacted. Recurses into nested dicts/lists.

    A miss here is a data-protection incident, not a cosmetic bug — hence the two layers.
    """
    out: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, str):
            if _looks_redacted(value):
                out[key] = value
            elif _field_is_pii(key):
                out[key] = _token("field", value)
            else:
                out[key] = _redact_text(value)
        elif isinstance(value, dict):
            out[key] = redact(value)
        elif isinstance(value, list):
            out[key] = [
                redact(item)
                if isinstance(item, dict)
                else (_redact_text(item) if isinstance(item, str) else item)
                for item in value
            ]
        else:
            # numeric / bool / None: redact only if the FIELD name marks it as PII.
            out[key] = _token("field", str(value)) if _field_is_pii(key) else value
    return out
