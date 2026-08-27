# Regulatory Checkpoints Embedded in the Build

Not a separate compliance workstream — these are **gates on specific build phases**
(implementation plan §7). A phase does not go live against real lender data until its
gate is cleared. Where possible the gate is enforced in code (`governance/`), not just
in a checklist.

| Gate | Blocks | Requirement | Enforced by |
|---|---|---|---|
| **DPA 2019 / ODPC consent** | Build Phase 1 (any real lender data ingested) | Consent framework in place; **no contact-list scraping** or any pattern resembling what penalized Kenyan digital lenders | `governance/consent.py` (hard gate) |
| **CRB positioning** | Build Phase 3a / 3b go-live | Positioned as fraud/behaviour intelligence *adjacent to*, not competing with, licensed CRBs — avoids inheriting bureau-licensing obligations | Product/legal review |
| **SASRA governance** | Build Phase 3b (SACCO wedge) | SASRA consent + accountable-lending controls for the SACCO-facing wedge | Product/legal review |
| **VASP Act classification** | Build Phase 5 (Track 2 tie-in) | Payment-Processor-vs-Exchange classification (open); 4 Nov 2026 deadline — why Phase 5 is last and non-blocking | Legal |
| **Signal, not verdict** | Throughout — every phase | Every wedge output is a flag / graph / risk map, **never a credit decision or score**. Keeps the platform out of credit-scoring / fair-lending territory | Code review + `CLEANROOM.md §3` |

## The "signal, not verdict" line, restated

A function anywhere in `wedges/` that returns an approve/deny, a numeric
creditworthiness score, or anything a lender could hand a borrower as *the reason for a
decision* is a defect. Outputs are evidence for a human underwriter — pointers, graphs,
flags with explanations — not the decision itself.
