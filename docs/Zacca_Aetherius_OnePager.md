# Zacca-Aetherius — One Pager

*What the Aetherius-pattern agentic engine underneath Track 1 aims to achieve. A synthesis, not a new document — see the full [Implementation Plan](./Zacca_Aetherius_Platform_Implementation_Plan.md) for build mechanics, the [Architecture Brief](./Zacca_Agentic_Architecture_Brief.md) for the pattern mapping, and the [Dual-Track Business Model](../01-fundraising/current/Zacca_Dual_Track_Business_Model.md) for where this sits in Zacca's broader business.*

---

## The problem

Kenyan (and broader African) MSMEs and SACCO members are creditworthy but **illegible** — their real repayment behavior lives in M-Pesa statements, paper ledgers, guarantor relationships, and bureau gaps, not in a format traditional underwriting can read cheaply. The result, evidenced in Zacca's own [Market Stats Bank](../01-fundraising/current/Zacca_Market_Stats_Bank.md): manual underwriting costs $500–1,500 per application, ~80–90% of MSMEs can't secure loans due to unverifiable business data, and digital lenders are seeing default rates as high as 83.1% on low-value loans. Lenders don't lack capital to deploy — they lack a cheap, trustworthy way to *see* the borrower.

## What Zacca-Aetherius is

An **agentic credit-decisioning engine** — the DCS (Decision & Credit Scoring system) — built on architecture patterns adapted from Aetherius (layered per-borrower memory, confidence-gated escalation, decision-graph audit trails) and Semantica (causal, exportable decision records). It does not lend and does not issue a final credit verdict — it produces a **signal**, always reviewable, always explainable, sitting alongside a human underwriter or an existing bureau, never replacing either.

It is the engine underneath **Track 1 (Embedded Agentic Underwriting)** of Zacca's dual-track model — sold/embedded into SACCOs, MFIs, and digital lenders as a decisioning layer, not a balance-sheet product.

## What it aims to do — three underwriting wedges

1. **Loan-stacking & fraud-ring detection** — persistent relationship graphs across a lender's own book surface borrowers quietly stacking multiple loans or coordinating with others to game underwriting. The strongest wedge: high-signal, hard to fake, immediately valuable to any single lender without needing cross-lender data.
2. **SACCO/chama cascade-risk & capital readiness** — guarantor-chain mapping shows a SACCO where one member's default risks cascading through the group before it happens, not after. Strongest fit with Zacca's existing pilot target (BlockCoop SACCO).
3. **Application-vs-behavior contradiction detection** — flags where what a borrower states (income, purpose, ability to repay) diverges from what their transaction/behavioral data shows. The most explainable of the three, useful as a trust-building first output for a skeptical pilot partner.

*(A fourth idea — cross-lender loan-hopping detection — is deliberately deferred: within a single lender's data it can only prove re-identification, not true hopping, which needs a consortium Zacca doesn't have yet.)*

## How it gets used — two deployment modes

- **API/SaaS mode** — per-call or subscription scoring embedded into a digital-native lender's existing stack. Fast to integrate, low-touch.
- **Local-agent mode** — for data-sovereignty-sensitive lenders (banks, larger SACCOs): the agent runs on the lender's own infrastructure, reads their CRM/ERP/email via scoped connectors, and surfaces everything through a **dashboard only** (real-time activity/analytics) plus a **CLI for IT staff** — no new end-user app, nothing borrower-facing. Priced as an enterprise/license SKU, not per-call, reflecting the real integration work involved.

## Why now

- Kenya has 252 CBK-licensed digital credit providers (up from a handful in 2022) and Africa's digital lending market is growing at ~21.85% CAGR — a fast-moving, underserved lender base actively looking for better underwriting tools, not a market that needs creating.
- The read-only-connector → shadow-mode → embedded-decisioning integration pattern lets a lender adopt without ripping out existing systems — the same non-disruptive overlay design now validated at the top of global banking by SWIFT's 17-bank tokenized-deposit pilot.
- Track 2's stablecoin/treasury credibility (separately built, same customer base) is what ultimately sells Track 1 into more conservative institutions — the two tracks are designed to reinforce each other, not compete for attention.

## What makes this defensible, not just another scoring API

- **Decision-graph audit trail** (Semantica-pattern) — every decision is causally traceable and exportable (W3C PROV-O), which is what lets Zacca sit inside a regulated lender's compliance boundary rather than being treated as a black box.
- **Signal, not verdict — always.** Deliberately positioned adjacent to CRB bureaus and within Kenya's DPA 2019/CBK Digital Credit Provider/SASRA rules, not competing with or replacing any of them.
- **Honest about what's proven.** The Aetherius patterns this borrows from are real reference architecture, but two of its own components (the EvolutionaryAuditor, the PII redaction in ethics_monitor) were found via direct code review to have real bugs — Zacca independently reimplements the *concepts*, not the code, and does not inherit unverified claims. See the [Architecture Brief §1.5](./Zacca_Agentic_Architecture_Brief.md) for the full licensing/verification discipline this build follows.

## Where this is in the build

Build Phases 0–5 (agentic core → RAG retrieval → decision-graph audit trail → the three wedges above → local-agent mode → Track 2 settlement tie-in, explicitly last and non-blocking) — see the [Implementation Plan](./Zacca_Aetherius_Platform_Implementation_Plan.md) for the full sequencing, pilot target (BlockCoop SACCO), and success criteria.
