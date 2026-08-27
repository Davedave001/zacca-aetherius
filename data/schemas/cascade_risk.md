# Data Schema — SACCO/Chama Cascade-Risk (Wedge 3b)

Consented, pseudonymised at source. The group hands over the relationship graph directly
— no cold-start inference. `guarantor_links` is the load-bearing table.

Mirrors `src/zacca_dcs/wedges/cascade_risk/schema.py`.

### `member_master` — one row per member
| field | type | notes |
|---|---|---|
| `member_id` | key | pseudonymous |
| `join_date` | date | tenure |
| `role` | enum | member \| official |
| `sub_group` | string | route/stage (matatu SACCO) or cell (chama federation) |
| `savings_balance` | number | basis of guarantee capacity |
| `contribution_schedule` | string | expected amount & frequency |

### `contributions` — expected vs actual
| field | type | notes |
|---|---|---|
| `member_id` | key | |
| `period` | date | contribution cycle |
| `amount_expected` | number | |
| `amount_paid` | number | the gap is the health signal |

### `loan_book`
| field | type | notes |
|---|---|---|
| `loan_id` | key | |
| `borrower_id` | key | |
| `amount` / `outstanding` | number | |
| `status` | enum | current \| late \| default (past defaults validate the cascade model) |

### `guarantor_links` — **the key table**
| field | type | notes |
|---|---|---|
| `loan_id` | key | loan being guaranteed |
| `guarantor_id` | key | member standing behind it |
| `guaranteed_amount` | number | this guarantor's exposure — the edge weight |

**Minimum viable:** one SACCO/federation, ≥200 members, complete guarantor links for the
active book, ≥12 months contributions, any past defaults for validation.

**Success bar:** identify the clusters/members holding the majority of cascade exposure
(validated against historical defaults) + produce a capital-readiness artifact a named
wholesale lender agrees is fundable.
