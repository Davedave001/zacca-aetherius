# Data Schema — Loan-Hopping Within-Book Back-Test (later-stage, NOT Build Phase 3)

Explicitly scoped as later-stage (implementation plan §5). A single lender's data only
proves **within-book re-identification**, not true cross-lender hopping — that needs a
consortium graph across multiple lenders (cold-start problem). **Build the within-book
back-test first**, as proof, before opening any consortium conversation.

Retrospective back-test only — no live decisions. First-party, consented, pseudonymised.

### `applications`
| field | type | notes |
|---|---|---|
| `application_id` | key | |
| `apply_date` | date | |
| `name_tokens` | hash | hashed name parts — never cleartext |
| `dob_bucket` | string | coarsened DOB |
| `device_id` / `sim_hash` | hash | the identifiers fraudsters reset |
| `requested_amount` | number | |
| `decision` | enum | approved \| declined |

### `outcomes` — carries the labels
| field | type | notes |
|---|---|---|
| `loan_id` | key | |
| `application_id` | key | |
| `status` | enum | repaid \| late \| default \| first_payment_default |
| `days_past_due` | int | severity |

### `behavioral_signals` — consented, first-party
| `application_id` | key | |
| `mpesa_pattern` | sequence | transaction cadence & counterparty structure |
| `repayment_cadence` | sequence | timing of prior repayments |

### `known_links` — **ground truth**
| `account_a` / `account_b` | key | two accounts ops confirmed are one person |
| `confirmed_by` | string | KYC / chargeback / investigation |

**Success bar:** ≥70% of confirmed re-applicant defaulters caught at ≤2% false-flag on
genuine new customers, every flag reason-coded. Signal → manual KYC, never auto-decline.
