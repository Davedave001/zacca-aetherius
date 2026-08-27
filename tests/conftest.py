"""Shared pytest fixtures. TODO: add synthetic (never real) borrower fixtures per phase.

Rule: test data here is SYNTHETIC only. No real or exported lender data ever enters the
repo or the test suite (see .gitignore, CLEANROOM.md).
"""

from __future__ import annotations

import pytest


@pytest.fixture
def synthetic_seed() -> int:
    return 1234
