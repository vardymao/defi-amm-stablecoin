"""Constant-product AMM and the immediate sandwich attack.

The swap is the input-fee constant-product rule: a trader who pays ``dx`` of X
moves the pool from ``(x, y)`` to

    x' = x + dx
    y' = y - y * gamma * dx / (x + gamma * dx)

with ``gamma = 1 - fee``. The product of the posted reserves rises when
``fee > 0`` because the fee units of X are added to the reserve without a
matching withdrawal of Y.

An immediate sandwich sells ``a`` of X, lets the victim sell ``v`` of X, and
sells the Y just acquired back for X. Profit, denominated in X, does not depend
on the Y reserve. It is the rational function ``pi`` below. Critical points
solve a quadratic. For a fee of zero the profit is increasing in ``a`` and the
supremum is ``v``. For a positive fee there is a threshold victim size below
which every sandwich loses money, and above which — until the victim is larger
than the pool by a stated factor — there is a unique positive maximizer.

The algebraic profit is checked against an explicit execution of the three
swaps in ``tests/test_amm.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Pool:
    reserve_x: float
    reserve_y: float
    fee: float

    def __post_init__(self) -> None:
        if self.reserve_x <= 0.0 or self.reserve_y <= 0.0:
            raise ValueError("reserves must be positive")
        if not 0.0 <= self.fee < 1.0:
            raise ValueError("fee must lie in [0, 1)")

    @property
    def gamma(self) -> float:
        return 1.0 - self.fee

    @property
    def spot_y_per_x(self) -> float:
        """Reserve ratio y/x. This is the marginal price of X in Y before fees."""
        return self.reserve_y / self.reserve_x

    @property
    def k(self) -> float:
        return self.reserve_x * self.reserve_y


@dataclass(frozen=True)
class Swap:
    pool: Pool
    amount_in: float
    amount_out: float


def swap_x_for_y(pool: Pool, amount_in: float) -> Swap:
    """Sell ``amount_in`` of X for Y."""
    _check_amount(amount_in)
    if amount_in == 0.0:
        return Swap(pool, 0.0, 0.0)
    gamma = pool.gamma
    amount_out = pool.reserve_y * gamma * amount_in / (pool.reserve_x + gamma * amount_in)
    new_pool = Pool(pool.reserve_x + amount_in, pool.reserve_y - amount_out, pool.fee)
    return Swap(new_pool, amount_in, amount_out)


def swap_y_for_x(pool: Pool, amount_in: float) -> Swap:
    """Sell ``amount_in`` of Y for X."""
    _check_amount(amount_in)
    if amount_in == 0.0:
        return Swap(pool, 0.0, 0.0)
    gamma = pool.gamma
    amount_out = pool.reserve_x * gamma * amount_in / (pool.reserve_y + gamma * amount_in)
    new_pool = Pool(pool.reserve_x - amount_out, pool.reserve_y + amount_in, pool.fee)
    return Swap(new_pool, amount_in, amount_out)


def _check_amount(amount: float) -> None:
    if amount < 0.0 or math.isnan(amount) or math.isinf(amount):
        raise ValueError("trade size must be finite and non-negative")


@dataclass(frozen=True)
class SandwichExecution:
    """One immediate sandwich, executed swap by swap."""

    victim_out_y: float
    attacker_profit_x: float
    attacker_y_acquired: float
    pool_after: Pool
    front_run: float


def execute_sandwich(pool: Pool, victim_in: float, front_run: float) -> SandwichExecution:
    """Front-run, victim swap, back-run. ``front_run = 0`` is the victim alone."""
    _check_amount(victim_in)
    _check_amount(front_run)
    if victim_in == 0.0:
        raise ValueError("victim size must be positive")
    after_front = swap_x_for_y(pool, front_run)
    after_victim = swap_x_for_y(after_front.pool, victim_in)
    after_back = swap_y_for_x(after_victim.pool, after_front.amount_out)
    return SandwichExecution(
        victim_out_y=after_victim.amount_out,
        attacker_profit_x=after_back.amount_out - front_run,
        attacker_y_acquired=after_front.amount_out,
        pool_after=after_back.pool,
        front_run=front_run,
    )


def victim_output_y(x: float, y: float, gamma: float, victim_in: float, front_run: float) -> float:
    """Closed form for the victim's Y output inside an immediate sandwich.

    y_v(a) = x * y * gamma * v / ((x + gamma * a) * (x + a + gamma * v))
    """
    v = victim_in
    a = front_run
    return x * y * gamma * v / ((x + gamma * a) * (x + a + gamma * v))


def profit_coefficients(x: float, victim_in: float, gamma: float) -> tuple[float, float, float, float, float]:
    """Return ``(N1, N0, D2, D1, D0)`` in ``pi(a) = (N1 a^2 + N0 a) / (D2 a^2 + D1 a + D0)``."""
    v = victim_in
    n1 = gamma**2 * (x + v) - x
    n0 = (
        gamma**3 * v**2
        + gamma**3 * v * x
        + gamma**2 * v * x
        + gamma**2 * x**2
        - x**2
    )
    d2 = gamma**2
    d1 = gamma**3 * v + gamma**2 * x + x
    d0 = x**2
    return n1, n0, d2, d1, d0


def sandwich_profit_x(x: float, victim_in: float, gamma: float, front_run: float) -> float:
    """Algebraic immediate-sandwich profit in token X. Independent of reserve Y."""
    if front_run == 0.0:
        return 0.0
    n1, n0, d2, d1, d0 = profit_coefficients(x, victim_in, gamma)
    a = front_run
    return (n1 * a * a + n0 * a) / (d2 * a * a + d1 * a + d0)


def derivative_coefficients(x: float, victim_in: float, gamma: float) -> tuple[float, float, float]:
    """Coefficients ``(A, B, C)`` of the quadratic ``A a^2 + B a + C`` whose roots are critical points.

    The quadratic is the numerator of ``pi'(a)``. Its denominator is a square of the
    positive profit denominator, so the sign of ``pi'`` equals the sign of this quadratic.
    """
    n1, n0, _, _, _ = profit_coefficients(x, victim_in, gamma)
    v = victim_in
    a_coef = x * (gamma - 1.0) * ((1.0 + gamma) * x - gamma**2 * v)
    b_coef = 2.0 * x * x * n1
    c_coef = x * x * n0
    return a_coef, b_coef, c_coef


def profit_limit(x: float, victim_in: float, gamma: float) -> float:
    """``lim_{a -> infinity} pi(a) = v + x - x / gamma^2``."""
    return victim_in + x - x / gamma**2


def minimum_victim_size(x: float, gamma: float) -> float:
    """Smallest victim size at which an infinitesimal sandwich has positive profit.

    This is the positive root of ``N0 = 0``. It is zero when ``gamma = 1``.
    """
    if gamma == 1.0:
        return 0.0
    # N0 = gamma^3 v^2 + gamma^2 (gamma + 1) x v + (gamma^2 - 1) x^2
    aq = gamma**3
    bq = gamma**2 * (gamma + 1.0) * x
    cq = (gamma**2 - 1.0) * x**2
    disc = bq * bq - 4.0 * aq * cq
    return (-bq + math.sqrt(disc)) / (2.0 * aq)


def maximizer_upper_bound(x: float, gamma: float) -> float:
    """Victim sizes below this bound produce a quadratic that opens downwards.

    ``v < x (1 + gamma) / gamma^2`` makes the leading coefficient ``A`` strictly
    negative, so ``pi'`` has exactly one positive root when ``pi'(0) > 0``.
    """
    return x * (1.0 + gamma) / gamma**2


@dataclass(frozen=True)
class FrontRunOptimum:
    front_run: float
    profit_x: float
    bounded: bool
    victim_threshold: float
    profit_supremum: float
    positive_critical_points: tuple[float, ...]


def optimal_front_run(x: float, victim_in: float, fee: float) -> FrontRunOptimum:
    """Profit-maximizing immediate front-run on ``[0, infinity)``.

    When the fee is zero, profit increases from 0 to ``v`` and no finite maximizer
    exists. ``front_run`` is then ``math.inf`` and ``profit_x`` is the supremum.
    """
    if x <= 0.0 or victim_in <= 0.0:
        raise ValueError("x and victim size must be positive")
    if not 0.0 <= fee < 1.0:
        raise ValueError("fee must lie in [0, 1)")
    gamma = 1.0 - fee
    threshold = minimum_victim_size(x, gamma)
    supremum = profit_limit(x, victim_in, gamma)
    if fee == 0.0:
        return FrontRunOptimum(
            front_run=math.inf,
            profit_x=supremum,
            bounded=False,
            victim_threshold=0.0,
            profit_supremum=supremum,
            positive_critical_points=(),
        )

    a_coef, b_coef, c_coef = derivative_coefficients(x, victim_in, gamma)
    roots = _positive_roots(a_coef, b_coef, c_coef)
    # pi(0) = 0. A negative profit at every critical point means the attacker should abstain.
    best_a = 0.0
    best_p = 0.0
    for root in roots:
        profit = sandwich_profit_x(x, victim_in, gamma, root)
        if profit > best_p:
            best_a = root
            best_p = profit
    return FrontRunOptimum(
        front_run=best_a,
        profit_x=best_p,
        bounded=True,
        victim_threshold=threshold,
        profit_supremum=supremum,
        positive_critical_points=roots,
    )


def optimal_front_run_under_cap(x: float, victim_in: float, fee: float, capital: float) -> tuple[float, float]:
    """Best immediate front-run in ``[0, capital]``.

    On the region where a unique positive maximizer exists, profit increases up to
    that maximizer, so the constrained solution is the clip of the unconstrained one.
    Outside that region the function compares the cap against abstention.
    """
    if capital < 0.0:
        raise ValueError("capital must be non-negative")
    opt = optimal_front_run(x, victim_in, fee)
    if capital == 0.0 or opt.profit_x <= 0.0 and opt.bounded:
        return 0.0, 0.0
    if not opt.bounded:
        profit = sandwich_profit_x(x, victim_in, 1.0 - fee, capital)
        if profit > 0.0:
            return capital, profit
        return 0.0, 0.0
    front = min(opt.front_run, capital)
    return front, sandwich_profit_x(x, victim_in, 1.0 - fee, front)


def capital_for_profit_fraction(
    x: float, victim_in: float, fee: float, fraction: float = 0.99
) -> float | None:
    """Smallest front-run that attains ``fraction`` of the maximum profit.

    Returns ``None`` when there is no positive finite maximum. The search is valid
    because, at the unique maximizer, profit is increasing on ``[0, a*]``.
    """
    if not 0.0 < fraction <= 1.0:
        raise ValueError("fraction must lie in (0, 1]")
    opt = optimal_front_run(x, victim_in, fee)
    if not opt.bounded or opt.front_run <= 0.0 or opt.profit_x <= 0.0:
        return None
    if fraction == 1.0:
        return opt.front_run
    target = fraction * opt.profit_x
    gamma = 1.0 - fee
    lo, hi = 0.0, opt.front_run
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if sandwich_profit_x(x, victim_in, gamma, mid) >= target:
            hi = mid
        else:
            lo = mid
    return hi


def minimum_victim_given_fixed_cost(x: float, fee: float, fixed_cost: float) -> float:
    """Smallest victim size whose optimal sandwich profit exceeds ``fixed_cost``.

    ``fixed_cost`` is denominated in token X. It is not a gas price.
    """
    if fixed_cost < 0.0:
        raise ValueError("fixed cost must be non-negative")
    if fee == 0.0:
        # Supremum profit equals the victim size, and any finite front-run earns
        # strictly less than that supremum. The victim must exceed the cost, and
        # a finite attacker only clears the cost for a strictly larger victim.
        # Report the supremum threshold, which is the cost itself.
        return fixed_cost
    gamma = 1.0 - fee
    # Search upward from the infinitesimal threshold. Profit at the optimum is
    # continuous and increasing in v once v clears v_min, up to any fixed cost
    # we use (profits reach tens of thousands on this pool).
    lo = minimum_victim_size(x, gamma)
    if fixed_cost == 0.0:
        return lo
    hi = max(lo * 2.0, fixed_cost, 1.0)
    while optimal_front_run(x, hi, fee).profit_x <= fixed_cost:
        hi *= 2.0
        if hi > x * maximizer_upper_bound(1.0, gamma):
            raise RuntimeError("fixed cost is not attained inside the region with a finite maximizer")
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if optimal_front_run(x, mid, fee).profit_x > fixed_cost:
            hi = mid
        else:
            lo = mid
    return hi


def _positive_roots(a_coef: float, b_coef: float, c_coef: float) -> tuple[float, ...]:
    if abs(a_coef) <= 1e-18 * (abs(b_coef) + abs(c_coef) + 1.0):
        if b_coef == 0.0:
            return ()
        root = -c_coef / b_coef
        return (root,) if root > 0.0 else ()
    disc = b_coef * b_coef - 4.0 * a_coef * c_coef
    if disc < 0.0:
        return ()
    sqrt_disc = math.sqrt(disc)
    roots = (
        (-b_coef - sqrt_disc) / (2.0 * a_coef),
        (-b_coef + sqrt_disc) / (2.0 * a_coef),
    )
    return tuple(root for root in roots if root > 0.0)
