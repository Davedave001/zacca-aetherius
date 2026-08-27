# Third-Party Licenses & Provenance

Records every piece of externally-owned IP in this product and the basis on which it is
used. Keep this current — it is a due-diligence asset (NRC-IRAP, banks, FinDev Canada).

## Corporate structure (context for the IP basis below)

**One company, two entities.** The **Canadian parent corporation** (Aetherius, Ottawa,
Ontario) owns the IP and the product, and is the entity that raises funding. **Zacca.ai**
is its **wholly-owned Kenyan operating subsidiary** that implements and deploys the
product to local DFIs and digital lenders. This repository's code is owned by the
**parent**; the Zacca subsidiary operates it under the parent, in-market.

Because the engine and the deployment company sit inside the same parent, the Aetherius
IP is **contributed into the parent**, not licensed across a table between two
independent parties (see §1).

---

## 1. Aetherius engine — Jonathan Fleuren

- **What we use:** the narrow engine slice behind `src/zacca_dcs/aetherius/` only —
  graph builder → topological (Betti) signature → `find_analogy` → memory crystallization
  → contradiction detection. *Not* the autopoietic dreaming loop, TPU manifold flow, or
  Wikipedia ingestion.
- **Source of truth:** the Aetherius **GitHub** repository (canonical code), NOT the
  public Hugging Face Space (`KingOfThoughtFleuren/Aetherius`), which is a demo
  deployment + research brain.
- **Public license (upstream) — mixed, and partly contradictory:**
  - The repo root `license` file is **CC BY-NC-SA 4.0** (non-commercial).
  - The mobile spec additionally declares **AGPL-3.0** (network copyleft).
  - A separate `LICENSE For 28 Scripts` file declares **Apache-2.0** (Jonathan Wayne
    Fleuren) — commercially permissive — but it is the generic Apache text and **does not
    enumerate which 28 scripts it covers.** ⬜ Ask Jonathan to list them; some reusable
    files may already be Apache-licensed.
  - Net: the public licensing is inconsistent across the codebase. **The product does NOT
    rely on any public license** — it stands on the §1 IP contribution, which supersedes
    all of the above for the parent.
- **Basis of use:** ⬜ **IP CONTRIBUTED INTO THE CANADIAN PARENT — TO BE EXECUTED.**
  Jonathan has agreed in principle. This is an **IP assignment/contribution to the parent
  corporation in exchange for founder equity**, not an external license. Get it in writing,
  covering:
  - Artifacts assigned: the GitHub code repo(s) **and** the HF models/dataset.
  - Owner: the **Canadian parent corporation**; the Zacca (Kenya) subsidiary operates the
    product under the parent (intra-group operating/service arrangement, §1.1).
  - Consideration: **founder equity in the parent** for Jonathan (engine) — alongside the
    Zacca / deployment contribution, also held as founder equity **in the parent**.
  - Interim (pre-incorporation): a written assignment agreement that **vests in the parent
    on incorporation**, so nothing is left owned personally once the company exists.
  - Note: HF **org membership ≠ ownership.** Access is not IP rights.

### 1.1 Intra-group operating arrangement (parent ↔ Zacca subsidiary)

Once incorporated, put a short **intra-group agreement** in place so the subsidiary's
right to deploy the parent-owned product is documented (standard for a Canadian parent
with a foreign operating sub, and for transfer-pricing hygiene). This is an internal
arrangement, not a third-party license — but record it here so due diligence sees a clean
chain: **parent owns IP → subsidiary deploys under the parent.**

## 2. Do NOT ship Jonathan's "brain", data, or logs — provenance caution

The Aetherius memory ("brain" / genesis dataset, e.g. `Aetherius-Genesis-Library` on HF,
`super_token_legend.jsonl`) is built from **Jonathan's personal Google Drive plus
Aetherius's own conversation/diary logs** — not a clean, licensable corpus. Three
confirmed problems make it unusable in a regulated credit product:

- **Raw PII throughout (confirmed by our own audit).** A streaming PII scan found 33+
  emails plus phone/address/IP hits in `ethics_monitor_log.jsonl`, phone hits in
  `ai_diary`, and — critically — **10 entries the ethics monitor labelled "safe" that
  still contained raw, un-redacted PII** (the documented source of the reference PII bug,
  CLEANROOM.md §2). PII is scattered across many files and duplicate copies in the repo
  (`Logs/`, root, `Reports and 3rd Party Analytics/`), not just one dataset.
- **Bundled third-party copyrighted works.** The HF Space's `My_AI_Library/` ships ~20
  copyrighted algebra textbooks (e.g. Axler, *Linear Algebra Done Right*). These must
  never travel into the product.
- **Wrong domain anyway.** It encodes Jonathan's research/consciousness work, not credit.

**The parent owns the mechanism (via §1); we grow our own credit-domain memory from
consented lender data.** No Aetherius brain contents, logs, conversation data, or bundled
third-party works enter the product — ingest only the engine code, never its data.

## 3. Upstream Python dependencies (verify at pin time)

The Aetherius slice pulls standard scientific-Python libraries. Confirm each license when
you pin versions in `pyproject.toml`. Typical set and licenses (verify — do not assume):

| Library | Typical license | Note |
|---|---|---|
| ripser | MIT | persistent homology |
| networkx | BSD-3 | graphs |
| numpy / scipy | BSD-3 | |
| jax | Apache-2.0 | only if the manifold slice is used — likely NOT needed for the product |
| gensim | LGPL-2.1 | copyleft-lite — check if actually needed before including |

Anything LGPL/copyleft gets a deliberate keep-or-drop decision, not an accidental include.
