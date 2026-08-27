# Zacca-Aetherius Platform — Implementation Plan
*How the DCS agentic underwriting engine actually gets built and deployed, synthesizing everything already established across the architecture brief, the RAG rails doc, the execution roadmap, and the Aetherius funding-proposal work. This is the "how to build it" document; it does not re-derive decisions already made elsewhere — it sequences and cross-references them.*

**Status:** design/build plan, nothing here has shipped yet (consistent with every other architecture doc in this ICM). Written 2026-08-13.

---

## 1. Purpose and Scope

This plan covers **Track 1's DCS agentic underwriting engine** — the "Zacca-Aetherius platform" — from architecture to a deployable pilot. It does not cover Track 2 (stablecoin treasury/disbursement) except at the one point where the two intersect (§5, Build Phase 5). It's the technical build-out of what's already been decided and dissected across:

- [Zacca_Agentic_Architecture_Brief.md](./Zacca_Agentic_Architecture_Brief.md) — the Aetherius-pattern mapping, the Semantica audit-trail addition, and the local-agent deployment answer (§6)
- [Zacca_RAG_Underwriting_Rails.md](./Zacca_RAG_Underwriting_Rails.md) — the retrieval sources and three-tier embedding pattern
- [Zacca_EOY2026_Execution_Roadmap.md](../01-fundraising/current/Zacca_EOY2026_Execution_Roadmap.md) — Phase 1's four-piece build sequencing, which this plan extends rather than replaces
- The Aetherius funding-proposal work (scratchpad) — the three underwriting wedges (fraud/stacking, SACCO cascade-risk, contradiction detection) and the two prepared pilot specs with exact data schemas

**A note on naming, to avoid confusion with the calendar roadmap:** the execution roadmap's "Phase 0–4" are *calendar* phases (weeks, running to 31 Dec 2026). This document's "Build Phase 0–5" are *technical* phases — what gets built, in what dependency order — and nest primarily inside the execution roadmap's calendar Phase 1 (weeks 4–8), with Build Phases 3–5 extending beyond it. Don't conflate the two numbering schemes.

## 2. What "Deployable" Means Here — Two Modes, Not One

Per the architecture brief §6, the platform ships in two deployment shapes, not a single product:

- **Hosted mode** — a callable API, priced per-call/subscription, for digital-native lenders comfortable with a cloud integration.
- **Local-agent mode** — runs on the lender's own infrastructure, reads/writes their existing CRM/ERP/email via a scoped tool layer, surfaces only a dashboard as new UI. Priced as enterprise/license, not per-call, given real per-lender integration cost (confirmed in the [financial-model brief](../02-financial-model/current/Zacca_Infrastructure_Pivot_Unit_Economics_Brief.md)).

Build Phases 0–3 below produce the *engine* both modes share. Build Phase 4 is specifically the local-agent wrapper. Which lender gets which mode is a sales decision (risk-averse banks/Tier-2 banks → local-agent; digital-native lenders → hosted), not a technical fork this plan needs to solve twice.

## 3. The Non-Negotiable Discipline Before Any Code Gets Written

Two things from the architecture brief §1.5 govern everything below, and repeating them here is deliberate — this is the section most likely to get skipped under deadline pressure:

- **Independently implemented, not reused code.** Aetherius is dual-licensed CC BY-NC-SA (non-commercial) + AGPL-3.0 (network-use copyleft) — incompatible with a commercial product if actual code gets reused rather than the architectural concepts independently reimplemented. Every component below is a *pattern to build from scratch*, not a repo to fork.
- **Verify, don't assume, every component.** Direct code review of Aetherius's actual implementation found the EvolutionaryAuditor (drift-monitoring) returning hardcoded literals instead of live analysis, and the PII-redaction check missing real, confirmed cases. The patterns are sound reference material; nothing about the reference implementation is proof a Zacca-built version will work correctly. Every component below needs its own test suite before it's trusted in a pilot — not carried over as "already proven."

## 4. Architecture Summary (cross-referenced, not re-derived)

| Component | Pattern source | What it does |
|---|---|---|
| Layered memory | Aetherius (architecture brief §2, row 1) | Per-borrower memory graph, continuously updated — the substrate for the continuous-monitoring product |
| Confidence-gated escalation | Aetherius (§2, row 2) | Drops temperature / tightens rules / escalates to human review when signal confidence is low |
| Drift auditor | Aetherius (§2, row 3) — **build independently, see §3** | Ongoing bias/drift monitoring on the scoring engine itself |
| Telemetry / audit anchor | Aetherius (§2, row 4) + Hedera HCS | Agent observability, anchored on-chain for tamper-evidence |
| Model-agnosticism | Aetherius (§2, row 5) | Local/quantized model support — the technical precondition for local-agent mode (§2 above) |
| Decision-graph audit trail | Semantica pattern (architecture brief §3) | `record_decision()`-style nodes, causal links, W3C PROV-O export — answers "why was this decision made," and doubles as the local-agent's action log (§6 below) |
| RAG retrieval layer | [RAG rails doc](./Zacca_RAG_Underwriting_Rails.md) §2 | Ledger photos, M-Pesa history, bureau reports, VBR, prior-decision precedent — each a callable tool |
| Three-tier embedding | RAG rails doc §3 | Read-only connector → shadow-mode overlay → embedded decisioning |

## 5. Build Phases

### Build Phase 0 — Agentic tool-calling core
**Status: already in progress**, per the execution roadmap's Phase 1 dissection. The Team1 Kenya Mini Hack Cohort 3 build (a two-tool agent against the Avalanche MCP Server) is the literal prototype of this loop — swap the Avalanche-docs tool for a real retrieval tool and the skeleton transfers directly. Deliverable: a working tool-calling loop with confidence-gated escalation (architecture brief §2, rows 1–2), tested independently, not assumed from the Aetherius pattern.

### Build Phase 1 — RAG retrieval layer, read-only connector shape
The DCS's actual first callable tools: `retrieve_ledger_history`, `query_credit_bureau`, `find_similar_decisions` (RAG rails doc §2), built as the read-only-connector integration (§3.1 of that doc) — retrieves from a pilot lender's exported/shared data, writes back nothing but the decision. This is the single highest-priority build item on the whole roadmap; it's what a pilot actually runs on.

### Build Phase 2 — Decision-graph audit trail
The Semantica-pattern `record_decision()` chain, independently built and tested (§3 above — this is exactly the component with a confirmed reference-implementation bug in PII redaction, so test explicitly for that failure mode, not just for the happy path). Anchored via HCS once the Hedera relationship (execution roadmap Phase 0) produces a working demo target. This component is dual-purpose: it's both the compliance audit trail *and*, per architecture brief §6, the local-agent's action log for Build Phase 4.

### Build Phase 3 — The three underwriting wedges
Built on top of Phases 0–2, using the exact data schemas and success bars already specified in the two prepared pilot specs (Aetherius funding-proposal work, §7/§8 of that document):

- **3a. Loan-stacking / fraud-ring detection** — persistent relationship graph across applications (shared device IDs, M-Pesa till/paybill references, guarantor overlaps). Flagged as the strongest wedge on technical merits — a genuine graph-topology problem, not a stretch application of a text engine.
- **3b. SACCO/chama cascade-risk & capital-readiness** — guarantor-chain exposure mapping, cascade simulation ("if member X defaults, KES Y gets called across N members"), and a capital-readiness artifact for a wholesale funder. Flagged as the strongest *fit* — SACCOs hand over the relationship graph already, no cold-start inference needed. Direct schema: `member_master`, `contributions`, `loan_book`, `guarantor_links`.
- **3c. Application-vs-behavior contradiction detection** — stated income/employer vs. M-Pesa flows and cross-document consistency. The most directly explainable of the three, good demo material.
- **Deliberately excluded from Build Phase 3, scoped as later-stage:** cross-lender loan-hopping detection. A single lender's data only proves *within-book* re-identification, not true cross-lender hopping, which needs a consortium graph across multiple lenders (cold-start problem). Build the within-book back-test (schema: `applications`, `outcomes`, `behavioral_signals`, `known_links`) as proof before opening any consortium conversation — don't build the consortium version first.

### Build Phase 4 — Local-agent deployment mode
Per architecture brief §6: the tool/connector layer for reading (and, where configured, writing to) a lender's existing CRM/ERP/email, plus the dashboard as the only new UI surface, plus a CLI for the lender's own IT staff. This is *not* a lightweight config toggle on the hosted product — it's real per-lender integration engineering, priced accordingly (financial-model brief, updated). Sequence this after at least one hosted-mode pilot has run, so the underwriting logic is validated before adding deployment-mode complexity on top of it.

### Build Phase 5 — Track 2 settlement tie-in (lowest priority, explicitly)
Once a Build-Phase-3 decision is made, Track 2's stablecoin rail can handle disbursement — but per the [dual-track doc](../01-fundraising/current/Zacca_Dual_Track_Business_Model.md)'s sequencing call, Track 1 leads and Track 2 runs in parallel, not blocking. Don't let this phase's stablecoin/VASP-Act complexity (4 November 2026 deadline, [compliance brief](../06-legal/Zacca_VASP_Act_Compliance_Brief.md)) delay Build Phases 0–4, which don't depend on it at all.

## 6. Pilot Target & Sequencing

Per the RAG rails doc §4's "progressive lender" filter (digital-first origination already in place, willingness to run shadow-mode, a real underwriting pain point, some leadership AI appetite) and the ecosystem roadmap's own ranking: **BlockCoop SACCO** is the top target — already digital-native, has publicly stated it wants better credit evaluation, and its cascade-risk profile is a direct match for Build Phase 3b. Rank the rest of the Phase-0 shortlist against the same filter rather than taking names in the order they were sourced.

Pilot progression follows the RAG rails doc's three-tier pattern regardless of which lender: **read-only connector first** (Build Phase 1's shape) → shadow-mode overlay (generates the "% agreement with existing process" metric already in the execution roadmap's success criteria — read that metric skeptically, per the risk-signals section's own caution that agreeing with a lender's existing process isn't automatically a win) → embedded decisioning only once trust is established.

## 7. Regulatory Checkpoints Embedded in the Build

Not a separate compliance workstream — checkpoints that gate specific build phases:

- **Before Build Phase 1 (any real lender data ingested):** Kenya Data Protection Act 2019 / ODPC consent framework must be in place. Explicitly ruled out by design: contact-list scraping or any data-collection pattern resembling what got Kenyan digital lenders penalized before.
- **Before Build Phase 3a/3b go live with a pilot lender:** confirm positioning as fraud/behavior intelligence *adjacent to*, not competing with, licensed CRBs — avoids inheriting bureau-licensing obligations.
- **Before Build Phase 3b specifically:** SASRA governance/consent requirements for the SACCO-facing wedge.
- **Before Build Phase 5 (Track 2 tie-in):** the VASP Act's Payment-Processor-vs-Exchange classification (still open, [compliance brief](../06-legal/Zacca_VASP_Act_Compliance_Brief.md) §2) and the 4 November 2026 deadline — this is why Phase 5 is sequenced last and explicitly non-blocking for everything above it.
- **Throughout:** every output from Build Phase 3's wedges is a flag or a graph, never a credit decision — this is what keeps the platform out of credit-scoring/fair-lending regulatory territory a company this size can't safely occupy, and it's a discipline to enforce in code review, not just in the pitch deck.

## 8. Team & Resourcing

Unchanged from the execution roadmap's own honest assessment: **three people, existing roles** — this is the binding constraint on Build Phases 0–2 specifically, since they're the highest-priority, least-parallelizable items. Two resourcing options already flagged elsewhere in this ICM, not re-litigated here:

- Allan Odhiambo / Ubuntu Sentinel — a proven, shipped multi-agent pipeline (structure → policy-RAG comparison → safety gate → validated brief) matching Build Phases 0–2's shape almost exactly ([RAG rails doc](./Zacca_RAG_Underwriting_Rails.md) §6). Worth a real conversation about resourcing Build Phase 1 specifically, not left as a pending reply.
- Jonathan Fleuren / Aetherius — a reference-architecture and informal-collaboration relationship, not a build dependency (§3 above governs how this gets used: patterns only, independently tested).

## 9. Success Criteria

Tied to what's already committed elsewhere, not new targets invented here:

- [ ] Build Phase 0–1 produce a working demo real enough to run against a prospect's actual data (execution roadmap Phase 1 target).
- [ ] At least one Build Phase 3 wedge (most likely 3a or 3b, given BlockCoop's profile) is running in shadow-mode against a real pilot lender by the execution roadmap's Phase 2/3 window.
- [ ] The two pilot specs' pre-agreed success bars are met in a back-test before any forward-looking claim is made to a lender or investor: +8 Gini points and ≥60% of defaulters flagged ≥30 days early (SME/SACCO spec); ≥70% of confirmed re-applicant defaulters caught at ≤2% false-flag rate (loan-hopping back-test, if pursued).
- [ ] Build Phase 2's drift-auditor and PII-check components pass their own independent test suite, specifically including the failure modes found in Aetherius's reference implementation — not just general functionality tests.
- [ ] Build Phase 4 (local-agent mode) isn't started until at least one hosted-mode pilot is validated end-to-end.

## 10. Risks

- **The same team-bandwidth risk already flagged repeatedly in the execution roadmap** — this plan's Build Phases 0–3 are real engineering load on top of legal engagement, ecosystem outreach, and everything else already in flight. Protect Build Phases 0–2 specifically if something has to give.
- **Skipping §3's verification discipline under deadline pressure** — the single most likely failure mode, given how easy it would be to treat "inspired by Aetherius" as "already proven by Aetherius." The two confirmed reference-implementation bugs exist precisely because that assumption wasn't checked.
- **Build Phase 5 creeping earlier than planned** — Track 2's ecosystem momentum (NSE, Tier-2 banks, tokenization threads) is real and exciting, but none of it should pull engineering time away from Build Phases 0–3, which are what the EOY pilot goal actually depends on.

---

*Related: [Zacca_Agentic_Architecture_Brief.md](./Zacca_Agentic_Architecture_Brief.md) · [Zacca_RAG_Underwriting_Rails.md](./Zacca_RAG_Underwriting_Rails.md) · [Zacca_EOY2026_Execution_Roadmap.md](../01-fundraising/current/Zacca_EOY2026_Execution_Roadmap.md) · [Zacca_Dual_Track_Business_Model.md](../01-fundraising/current/Zacca_Dual_Track_Business_Model.md) · [Zacca_VASP_Act_Compliance_Brief.md](../06-legal/Zacca_VASP_Act_Compliance_Brief.md) · [Zacca_Infrastructure_Pivot_Unit_Economics_Brief.md](../02-financial-model/current/Zacca_Infrastructure_Pivot_Unit_Economics_Brief.md)*
