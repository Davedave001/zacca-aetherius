# Vendored Aetherius slice — provenance & modifications

## Ownership basis

This code originates from Jonathan Wayne Fleuren's Aetherius engine and is included here
under the **executed IP contribution into the Canadian parent corporation** (Jonathan
receiving founder shareholding in the newco in exchange). It is therefore **parent-owned**,
not third-party licensed. See `../../../LICENSE-THIRD-PARTY.md` §1.

⬜ **One item to confirm on the paper trail:** the repo carried mixed public licenses
(CC BY-NC-SA, AGPL-3.0, and an Apache-2.0 `LICENSE For 28 Scripts` that didn't enumerate
which scripts). Confirm the signed contribution explicitly covers these two files by name
so there's no ambiguity later. Ownership via the contribution supersedes the public
licenses regardless.

## Files vendored (from `Aetherius Architecture/June 06 2026/` — the canonical snapshot)

| File | Modification from source |
|---|---|
| `secondary_brain.py` | **None.** Already pure-file (stdlib only); no cloud coupling. |
| `ontology_query_engine.py` | **One line:** `import services.config as config` → `from zacca_dcs.aetherius._vendor import config`. |
| `config.py` | **Replaced with a cloud-free stub** exposing only `DATA_DIR` (original wired Gemini + GCP + HF at import time). |

## Cloud-strip guarantee

Nothing in this package imports or calls Google Gemini, GCP, or the Hugging Face Hub. The
adapter (`../reference_engine.py`) further constructs `SecondaryBrain(models={})`, which
disables every model-calling branch. Borrower data cannot leave the process from here.

## Verify-don't-assume (CLEANROOM.md §2)

These files are trusted only after their own tests pass. The known reference PII-redaction
bug lived in `ethics_monitor` (deliberately **not** vendored). The round-trip behaviour of
what *is* here is covered by `tests/phase3_wedges/test_aetherius_signature.py`.
