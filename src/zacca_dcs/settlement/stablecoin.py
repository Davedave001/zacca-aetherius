"""Track 2 stablecoin settlement tie-in (Build Phase 5 — LOWEST priority, non-blocking).

Once a Build-Phase-3 signal has informed a lender's decision, Track 2's stablecoin rail
can handle disbursement. Per the dual-track sequencing call, Track 1 leads and Track 2
runs in parallel, never blocking Build Phases 0–4.

⚠️ Gated by the VASP Act Payment-Processor-vs-Exchange classification (open) and the
4 Nov 2026 deadline — this is why Phase 5 is sequenced last. Do NOT let this pull
engineering time off Phases 0–3.
"""

from __future__ import annotations


def disburse(*, decision_ref: str, amount_kes: float) -> str:
    """Trigger settlement for an already-made lender decision. TODO(Phase 5).

    Clears the VASP classification checkpoint before going live. Returns a settlement ref.
    """
    raise NotImplementedError("Build Phase 5 — see PHASES.md (blocked on VASP classification)")
