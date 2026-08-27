# Zacca-DCS — Agentic Underwriting Engine

Signal-and-insight infrastructure for Kenyan digital lenders and SACCOs. Produces
**flags, graphs, and risk maps** that feed a licensed lender's existing decision
process — **never a credit score or a credit decision**.

This repository is the deployable build of the engine described in
`docs/implementation-plan.md` (the Zacca-Aetherius Platform Implementation Plan).
Build Phases 0–1 are complete and tested; Phase 2's audit trail and Phase 3's three
wedges are implemented and calibrated against a synthetic labelled book. See
[`PHASES.md`](./PHASES.md) for the exact state of every component. Nothing has run
against a real pilot lender yet — that's the gate before Build Phase 4.

---

## ⚠️ Read first: this is a clean-room build

This product is **independently implemented from architectural patterns**, not forked
from the Aetherius reference codebase. Aetherius is dual-licensed CC BY-NC-SA
(non-commercial) + AGPL-3.0 (network copyleft) — **both incompatible with a commercial
product if code is reused.** See [`CLEANROOM.md`](./CLEANROOM.md). This rule is
load-bearing for the company's IP position; do not paste, vendor, or import Aetherius
source into this tree.

## Build phases (see [`PHASES.md`](./PHASES.md))

| Phase | Package | What it produces |
|---|---|---|
| 0 | `core/` | Agentic tool-calling loop + confidence-gated escalation |
| 1 | `retrieval/` | RAG retrieval layer, read-only connector shape |
| 2 | `audit/` | Decision-graph audit trail (`record_decision()`, PROV-O, HCS anchor) |
| 3 | `wedges/` | The three underwriting wedges (fraud-ring, cascade-risk, contradiction) |
| 3 ext. | `portfolio_risk/`, `confidence/` | Portfolio-level macro-adjusted risk simulation; a trained confidence-calibration layer over the wedges |
| 4 | `deployment/` | Local-agent mode (CRM/ERP/email connectors, dashboard, CLI) + hosted API |
| 5 | `settlement/` | Track 2 stablecoin settlement tie-in (lowest priority, non-blocking) |

Cross-cutting: `governance/` (DPA/ODPC consent gate, PII redaction) enforces the
regulatory checkpoints in [`docs/regulatory-checkpoints.md`] in code, not just in slides.

## Two deployment modes, one engine

- **Hosted** — callable API (`deployment/api/`), priced per-call/subscription.
- **Local-agent** — runs on the lender's own infra (`deployment/local_agent/`), reads
  their CRM/ERP/email through a scoped tool layer, surfaces only a dashboard as new UI.

Which lender gets which is a sales decision, not a code fork.

## Getting started

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                 # every component ships with its own test suite (see CLEANROOM.md §Verify)
```

## Status

Build Phases 0 and 1 are complete; Phase 2's decision-graph audit trail (PROV-O export)
and Phase 3's three wedges are implemented, with threshold defaults calibrated against a
synthetic labelled book (`tests/phase3_wedges/test_calibration.py`). Phase 3 also carries
a real-world-grounding extension (MSME field-study-informed business context, seasonal
contradiction adjustment, portfolio-level macro-adjusted risk simulation, and a trained
confidence-calibration layer over the wedges) — see PHASES.md §3d for what's in scope
there and, just as importantly, what was deliberately kept out (any individual-borrower
score, PD, or credit-limit computation belongs to a separate downstream system, not this
repo). Still open, each for a reason outside this codebase, not a code gap: Phase 2's
Hedera HCS anchor (needs a real Hedera account/topic), Phase 3's regulatory sign-off (CRB
positioning, SASRA — legal work), and Phase 4's local-agent mode (deliberately sequenced
after a validated hosted-mode pilot, per the implementation plan's own discipline). See
`PHASES.md`.

Not deployed, not committed to a shared remote — by design. Transfer this folder into
its own private repository owned by the commercial entity before the first commit.
