"""Monte Carlo portfolio loss simulation — capital-readiness generalized beyond SACCOs.

Build Phase 3 extension: the same shape as `wedges.cascade_risk.cascade_sim.
capital_readiness()` (a lender/funder-facing risk artifact, never a decision) — this
generalizes it from one SACCO's guarantor graph to any lending book's aggregate loss
distribution, macro-adjusted (`macro.macro_adjusted_pd`).

THE LOAD-BEARING BOUNDARY (CLEANROOM.md §3 / regulatory-checkpoints.md): this simulation
takes a PORTFOLIO-level mean PD as an external, lender-supplied input — it never computes,
outputs, or even represents an individual borrower's probability of default, credit
score, or credit limit. Output is a loss DISTRIBUTION over the whole book (expected loss,
VaR), which is legitimate lender/funder risk-management analytics — structurally
identical to `capital_readiness()`, not a step toward one. If a future change threads an
individual borrower id or score into this module, that is a defect: reject it in review.

Single-factor structure (systemic shock + idiosyncratic default draw per loan) captures
correlated portfolio risk — a downturn should not be modelled as independent coin-flips,
that understates tail risk — while staying dependency-free (stdlib `random` only).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from zacca_dcs.portfolio_risk.schema import PortfolioAssumptions


@dataclass
class PortfolioRiskProfile:
    n_simulations: int
    macro_adjusted_mean_pd: float
    expected_loss: float
    loss_std_dev: float
    value_at_risk_95: float
    value_at_risk_99: float


def _percentile(sorted_values: list[float], fraction: float) -> float:
    if not sorted_values:
        return 0.0
    index = min(len(sorted_values) - 1, int(round(fraction * (len(sorted_values) - 1))))
    return sorted_values[index]


def simulate_portfolio_losses(
    assumptions: PortfolioAssumptions,
    *,
    macro_adjusted_mean_pd: float | None = None,
    n_simulations: int = 5000,
    systemic_shock_std: float = 0.03,
    seed: int | None = None,
) -> PortfolioRiskProfile:
    """Simulate the portfolio's aggregate loss distribution.

    Each simulation draws one systemic shock (a shared macro-driven PD shift applied to
    every loan that round — a recession affects the whole book, not one borrower at a
    time), then each loan defaults independently as a Bernoulli draw at that shocked PD.
    `macro_adjusted_mean_pd` defaults to the assumptions' own `mean_pd` when the caller
    has no macro adjustment to apply (see `macro.macro_adjusted_pd`).
    """
    mean_pd = assumptions.mean_pd if macro_adjusted_mean_pd is None else macro_adjusted_mean_pd
    rng = random.Random(seed)
    loss_per_default = assumptions.avg_loan_size * assumptions.loss_given_default

    losses: list[float] = []
    for _ in range(n_simulations):
        shocked_pd = min(1.0, max(0.0, rng.gauss(mean_pd, systemic_shock_std)))
        n_defaults = sum(1 for _ in range(assumptions.n_loans) if rng.random() < shocked_pd)
        losses.append(n_defaults * loss_per_default)

    losses.sort()
    n = len(losses)
    mean_loss = sum(losses) / n
    variance = sum((loss - mean_loss) ** 2 for loss in losses) / n

    return PortfolioRiskProfile(
        n_simulations=n_simulations,
        macro_adjusted_mean_pd=round(mean_pd, 4),
        expected_loss=round(mean_loss, 2),
        loss_std_dev=round(variance**0.5, 2),
        value_at_risk_95=round(_percentile(losses, 0.95), 2),
        value_at_risk_99=round(_percentile(losses, 0.99), 2),
    )
