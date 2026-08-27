# Data Schema — Portfolio-Level Risk Forecasting (Build Phase 3 extension)

Generalizes wedge 3b's `capital_readiness()` artifact from one SACCO's guarantor graph
to any lending book's aggregate loss distribution, macro-adjusted. **Not one of the
three underwriting wedges** — no application-level flag, no individual borrower touched
at all. Mirrors `src/zacca_dcs/portfolio_risk/schema.py`.

**The boundary that makes this compliant (CLEANROOM.md §3):** every input here is a
portfolio AGGREGATE or a public macro indicator. `mean_pd` is a lender-supplied or
bureau-benchmarked historical rate for a segment — Zacca-DCS never computes, stores, or
outputs an individual borrower's PD, credit score, or credit limit here or anywhere else.
The output is a loss *distribution* over the whole book, for a lender/wholesale-funder
risk conversation — never a decision about any one applicant.

### `portfolio_assumptions` — one row per simulation run
| field | type | notes |
|---|---|---|
| `n_loans` | int | count of loans in the simulated book |
| `avg_loan_size` | number | KES, portfolio average |
| `mean_pd` | number 0-1 | portfolio baseline default rate — external input, not computed here |
| `loss_given_default` | number 0-1 | LGD assumption |

### `macro_indicators` — public, not borrower data
| field | type | notes |
|---|---|---|
| `as_of` | string | reporting period label |
| `inflation_rate_pct` | number | KNBS CPI-derived |
| `cbk_policy_rate_pct` | number | Central Bank of Kenya |
| `gdp_growth_pct` | number | World Bank |
| `exchange_rate_volatility_pct` | number | IMF |

Sources named in the Zacca Credit Intelligence & Forecasting Engine brief: World Bank,
IMF, Central Bank of Kenya, KNBS. Retrieved through the same enforced read-only-connector
base as every other connector (`retrieval/connectors/base.py`), even though this data is
public rather than borrower data.

**Deliberately excluded from this schema:** any individual-level `DCS` / credit score,
per-borrower PD, or `credit_limit = turnover × risk_multiplier` field. That chain
belongs, if built at all, to a separate downstream system — not this repo (see
`PHASES.md`'s portfolio-risk section for the reasoning).
