"""Confidence-gated escalation (Build Phase 0; plan §2 row 2, §4).

When signal confidence is low, the agent does NOT push forward — it drops temperature,
tightens rules, and ultimately escalates to human review. This is a core reason the
platform stays a *signal* producer: uncertain cases go to a person, never to an
automated decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class EscalationAction(str, Enum):
    PROCEED = "proceed"
    TIGHTEN = "tighten"            # lower temperature / stricter prompt, retry
    HUMAN_REVIEW = "human_review"  # hand off to an underwriter


@dataclass
class EscalationDecision:
    action: EscalationAction
    confidence: float
    reason: str                    # recorded into the audit graph (Phase 2)


# Width of the "uncertain" band above the escalation threshold: inside it we tighten and
# retry; at/above it we proceed. Tunable; a reviewer can reconstruct any decision from it.
_TIGHTEN_MARGIN = 0.15


def evaluate(
    confidence: float,
    *,
    threshold: float,
    proceed_threshold: float | None = None,
) -> EscalationDecision:
    """Map a confidence score to an escalation action.

    Three bands, with an explicit boundary rule so there's no off-by-one ambiguity:
      • confidence  <  threshold                 → HUMAN_REVIEW (strictly below escalates)
      • threshold  <= confidence < proceed        → TIGHTEN (uncertain — retry stricter)
      • confidence >= proceed                      → PROCEED

    `proceed` defaults to threshold + a fixed margin. Every decision carries a plain-language
    reason for the audit trail — the agent never silently pushes an uncertain case forward.
    """
    if proceed_threshold is None:
        proceed_threshold = min(1.0, threshold + _TIGHTEN_MARGIN)

    if confidence < threshold:
        action = EscalationAction.HUMAN_REVIEW
        reason = (
            f"confidence {confidence:.3f} is below the escalation threshold "
            f"{threshold:.3f} — hand off to a human reviewer"
        )
    elif confidence < proceed_threshold:
        action = EscalationAction.TIGHTEN
        reason = (
            f"confidence {confidence:.3f} is in the uncertain band "
            f"[{threshold:.3f}, {proceed_threshold:.3f}) — tighten and retry"
        )
    else:
        action = EscalationAction.PROCEED
        reason = (
            f"confidence {confidence:.3f} is at/above the proceed threshold "
            f"{proceed_threshold:.3f}"
        )
    return EscalationDecision(action=action, confidence=confidence, reason=reason)
