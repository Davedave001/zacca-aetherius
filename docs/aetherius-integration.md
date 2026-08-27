# Using the Aetherius Engine (parent-owned)

How Jonathan Fleuren's Aetherius engine plugs into Zacca-DCS. This upgrades the plan's
§8 stance (Aetherius as *reference-only*) to a **first-party, parent-owned dependency**:
the engine IP is contributed into the Canadian parent corporation for founder equity
(LICENSE-THIRD-PARTY.md §1), not licensed in from outside.

## Corporate context

**One company.** The Canadian parent (Aetherius, Ottawa) owns the IP and this codebase;
**Zacca.ai is its wholly-owned Kenyan subsidiary** that deploys the product to local DFIs
and digital lenders. So the engine isn't an external dependency the product leans on —
it's an in-house asset of the same parent that owns the deployment arm. That's what keeps
the IP boundary in `src/zacca_dcs/aetherius/` an *internal* quarantine (auditability,
swappability), not a licensing firewall between two parties.

## What Aetherius actually is (the artifacts)

- **Code of record: GitHub.** Jonathan: *"All code is on GitHub."* Build from this.
- **Hugging Face Space** (`KingOfThoughtFleuren/Aetherius`): a *running demo* (Docker +
  `app.py` + `runtime.py` + TPU setup) plus the **models/dataset ("brain")**. Currently
  Paused. This is a distribution/demo channel — **not** the production inference path.

## The five decisions

1. **Take the mechanism, not the brain.** Bring graph→Betti-signature→`find_analogy`→
   crystallization→contradiction into the parent. Grow a fresh credit-domain memory from
   consented lender data. His brain is Wikipedia-derived (CC BY-SA) and wrong-domain — it
   never enters the product (LICENSE-THIRD-PARTY.md §2).
2. **Build from GitHub, not the Space.** The Space wraps the engine in research cruft
   (`cdda_manager`, `transcendence_notes`, dreaming loop, TPU manifold flow). Extract the
   narrow slice; leave the rest.
3. **CPU, not GPU/TPU.** The slice the product needs (topology + signature + memory) runs
   on CPU. The heavy Ricci-Fisher manifold flow is research, not product.
4. **One quarantine boundary.** All Aetherius-originated IP lives behind `src/zacca_dcs/aetherius/`
   (the `AetheriusEngine` Protocol). Nothing else imports Aetherius internals — so it's
   auditable, swappable, and the IP boundary is a single package.
5. **Data residency.** Regulated borrower data is NEVER sent to the public HF Space.
   Concrete engine runs in-process (local-agent mode) or behind a private endpoint you
   control (hosted mode). Pull the artifact from HF/GitHub; serve it yourself.

## Where it plugs in

| Aetherius capability | DCS use | Package |
|---|---|---|
| Topological signature + `find_analogy` | Loan-hopping re-identification; fraud-ring binding | `wedges/fraud_ring/`, loan-hopping back-test |
| Persistent-memory crystallization | Repeat-applicant analysis; the memory substrate | `aetherius/adapter.py` (`crystallize`) |
| Contradiction detection | Wedge 3c | `wedges/contradiction/` |
| Topology grammar | Parse unstructured application/ledger text | `retrieval/` pre-processing |

The engine is a **co-processor behind the agent's tools** (`aetherius/tools.py`), never
the decision-maker. Verify every output (CLEANROOM.md §2); a raw signature or analogy is
evidence for a human, not a verdict.

## Sequence

1. ⬜ Execute the IP contribution into the parent (LICENSE-THIRD-PARTY.md §1), with the
   parent↔Zacca operating arrangement (§1.1).
2. ⬜ Get GitHub repo access; identify the exact modules for the narrow slice.
3. ⬜ Vendor/install that slice as a private dependency **into `aetherius/` only**.
4. ⬜ Implement `adapter.load_engine()` + wrap its output in the `aetherius/tools.py` tools.
5. ⬜ Wrap with the PII/consent/verify tests before any pilot data touches it.
