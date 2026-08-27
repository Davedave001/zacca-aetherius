# Data Schema — Loan-Stacking / Fraud-Ring (Wedge 3a)

Consented, pseudonymised. Hashed identifiers only — the graph is built from *overlaps*
between hashed values, never cleartext. Mirrors
`src/zacca_dcs/wedges/fraud_ring/schema.py`.

### `applications` — one row per application
| field | type | notes |
|---|---|---|
| `application_id` | key | |
| `applicant_pseudo_id` | key | pseudonymous |
| `apply_date` | date | |
| `device_id` | hash | pseudonymised device |
| `sim_hash` | hash | pseudonymised MSISDN |
| `requested_amount` | number | KES |

### `linkage_signals` — edge candidates
| field | type | notes |
|---|---|---|
| `application_id` | key | |
| `signal_type` | enum | device \| sim \| mpesa_ref \| guarantor \| text_dup |
| `value_hash` | hash | hashed shared value (never cleartext) |

**Output:** flagged clusters (ring membership + shared signals + cohesion density) as a
graph and a flag — never a decision. Detect clusters *beyond* exact-match rules.
