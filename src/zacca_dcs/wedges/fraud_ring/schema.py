"""Data schema — loan-stacking / fraud-ring wedge (3a). See data/schemas/fraud_ring.md.

Pseudonymised at source; hashed identifiers only. These are the linkage signals the
relationship graph is built from.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class Application(BaseModel):
    application_id: str
    applicant_pseudo_id: str
    apply_date: date
    device_id: str          # pseudonymised
    sim_hash: str
    requested_amount: float


class LinkageSignal(BaseModel):
    """An observed overlap between two applications — an edge candidate in the graph."""

    application_id: str
    signal_type: str        # "device" | "sim" | "mpesa_ref" | "guarantor" | "text_dup"
    value_hash: str         # hashed shared value (never cleartext)
