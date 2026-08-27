# Clean-Room Provenance & Verification Discipline

This is the single most important governance document in the repository. It encodes
§3 of the implementation plan ("The Non-Negotiable Discipline Before Any Code Gets
Written"). Skipping it is the most likely failure mode under deadline pressure.

## 1. Independently implemented, not reused code

The Aetherius reference engine is dual-licensed:

- **CC BY-NC-SA** — non-commercial only. Forbids commercial use of the code.
- **AGPL-3.0** — network-use copyleft. Any derivative offered over a network must
  itself be released under AGPL.

Either license, if this product reused Aetherius *code*, would be incompatible with a
proprietary commercial product. Therefore:

> **Every component in this repository is a pattern built from scratch — not a repo to
> fork.** Read the Aetherius source as *reference material* to understand a pattern,
> then implement the equivalent independently, in your own words and structure.

### Practical rules

- **Never** commit, vendor, copy-paste, or `pip install` Aetherius source into this tree.
- Cite the *pattern* (e.g. "layered per-borrower memory", "confidence-gated
  escalation") in the docstring; do not copy the implementation.
- If a function here looks line-for-line like Aetherius, that is a defect — rewrite it.
- Keep this repo's git history clean of any Aetherius file, ever. Provenance is a
  due-diligence asset (NRC-IRAP, banks, FinDev Canada) — protect it.

## 2. Verify, don't assume, every component

Direct review of the Aetherius reference implementation found real bugs, not just
rough edges:

- The drift/evolution auditor returned **hardcoded literals** instead of live analysis.
- The **PII-redaction** check missed real, confirmed cases.

The patterns are sound reference material. **Nothing about the reference implementation
is proof that a Zacca-built version works.** Therefore:

> Every component ships with **its own test suite before it is trusted in a pilot** —
> including explicit tests for the failure modes found above (see
> `tests/phase2_audit/test_pii_redaction.py`). "Inspired by Aetherius" ≠ "proven by
> Aetherius."

## 3. Signal, not verdict — enforced in code review

Every wedge output is a **flag, a graph, or a risk map** — never a credit decision or
score. This is what keeps the platform out of credit-scoring / fair-lending regulatory
territory. Enforce it in code review, not just in the pitch deck. A function that
returns an approve/deny or a numeric creditworthiness score is a defect.
