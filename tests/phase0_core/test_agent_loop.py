"""Build Phase 0 — confidence-gated escalation.

Boundary behaviour matters most here: the exact points where `proceed` becomes `tighten`
becomes `human_review`. This is the mechanism that keeps the platform a signal producer —
an uncertain case escalates to a person, it is never silently pushed forward.
"""

from __future__ import annotations

from zacca_dcs.core.escalation import EscalationAction, evaluate


def test_low_confidence_escalates_to_human() -> None:
    assert evaluate(0.10, threshold=0.65).action is EscalationAction.HUMAN_REVIEW


def test_high_confidence_proceeds() -> None:
    assert evaluate(0.95, threshold=0.65).action is EscalationAction.PROCEED


def test_mid_confidence_tightens() -> None:
    # At/above the threshold but below the proceed band → tighten and retry.
    assert evaluate(0.70, threshold=0.65).action is EscalationAction.TIGHTEN


def test_threshold_boundary_is_defined() -> None:
    # Exactly at the threshold is NOT "below" → it does not escalate to a human; it tightens.
    assert evaluate(0.65, threshold=0.65).action is EscalationAction.TIGHTEN
    # A hair below the threshold does escalate.
    assert evaluate(0.649, threshold=0.65).action is EscalationAction.HUMAN_REVIEW


def test_custom_proceed_threshold_is_honoured() -> None:
    # With a high proceed bar, even strong confidence stays in "tighten".
    assert evaluate(0.85, threshold=0.65, proceed_threshold=0.90).action is EscalationAction.TIGHTEN


def test_every_decision_carries_a_reason_for_the_audit_trail() -> None:
    for c in (0.10, 0.70, 0.95):
        d = evaluate(c, threshold=0.65)
        assert d.reason and d.confidence == c
