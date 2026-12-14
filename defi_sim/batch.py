"""Uniform-price batch clearing against a constant-product pool.

A batch collects market orders that sell a total ``A_x`` of token X and a total
``A_y`` of token Y. Everyone in the batch receives the same price ``p`` in units
of Y per X. The constant-product pool absorbs only the residual that the two
sides do not exchange with each other.

Let ``gamma = 1 - fee`` and write ``dx`` for the net X that flows into the pool
(negative if the pool pays X out). Token conservation and a single price force

    dx = A_x - A_y / p.

The pool's own swap map then pins ``p`` down to one of three cases.

1. X flows into the pool (``dx >= 0``):

       p = gamma * (y + A_y) / (x + gamma * A_x).

2. Y flows into the pool (``dx <= 0``):

       p = (y + gamma * A_y) / (gamma * (x + A_x)).

3. Neither direction is consistent with the pool's fee spread. The two sides
   cross internally at ``p = A_y / A_x`` and the pool is untouched. This is the
   case in which the internal ratio sits inside the spread
   ``[gamma y/x, y/(gamma x)]`` when the orders are small.

An inventory-neutral attacker who sells ``a`` of X and ``p_v * a`` of Y, where
``p_v`` is the standalone execution price of the victim, contributes nothing to
the residual. The victim's price is the standalone price and the attacker's net
profit is zero. There is only one price, so a round trip cannot buy low and sell
high inside the batch.
"""

from __future__ import annotations

from dataclasses import dataclass

from defi_sim.amm import Pool, swap_x_for_y, swap_y_for_x


@dataclass(frozen=True)
class BatchClearing:
    pool: Pool
    price_y_per_x: float
    x_into_pool: float
    y_into_pool: float
    branch: str


def clear_batch(pool: Pool, sell_x: float, sell_y: float) -> BatchClearing:
    """Clear one batch. Both totals must be finite and non-negative."""
    if sell_x < 0.0 or sell_y < 0.0:
        raise ValueError("batch totals must be non-negative")
    if sell_x == 0.0 and sell_y == 0.0:
        return BatchClearing(pool, pool.spot_y_per_x, 0.0, 0.0, "empty")

    gamma = pool.gamma
    x, y = pool.reserve_x, pool.reserve_y
    p_x = gamma * (y + sell_y) / (x + gamma * sell_x)
    dx_x = sell_x - sell_y / p_x
    p_y = (y + gamma * sell_y) / (gamma * (x + sell_x))
    dx_y = sell_x - sell_y / p_y
    tol = 1e-9 * max(1.0, x, sell_x, sell_y)

    if dx_x >= -tol and dx_y <= tol:
        # Both formulas agree near a zero residual, or only the boundary is hit.
        # Prefer the branch whose residual has the predicted sign; on the boundary
        # they describe the same price.
        if dx_x >= -tol and abs(dx_x) >= abs(dx_y):
            return _settle_x_in(pool, sell_x, sell_y, p_x, max(dx_x, 0.0))
        return _settle_y_in(pool, sell_x, sell_y, p_y, min(dx_y, 0.0))
    if dx_x >= -tol:
        return _settle_x_in(pool, sell_x, sell_y, p_x, max(dx_x, 0.0))
    if dx_y <= tol:
        return _settle_y_in(pool, sell_x, sell_y, p_y, min(dx_y, 0.0))

    if sell_x == 0.0 or sell_y == 0.0:
        raise RuntimeError("batch branch could not be resolved")
    price = sell_y / sell_x
    return BatchClearing(pool, price, 0.0, 0.0, "internal")


def _settle_x_in(pool: Pool, sell_x: float, sell_y: float, price: float, dx: float) -> BatchClearing:
    if dx == 0.0:
        return BatchClearing(pool, price, 0.0, 0.0, "x_in")
    swapped = swap_x_for_y(pool, dx)
    return BatchClearing(swapped.pool, price, dx, 0.0, "x_in")


def _settle_y_in(pool: Pool, sell_x: float, sell_y: float, price: float, dx: float) -> BatchClearing:
    # dx <= 0. Y into the pool equals -price * dx.
    dy = -price * dx
    if dy <= 1e-15:
        return BatchClearing(pool, price, 0.0, 0.0, "y_in")
    swapped = swap_y_for_x(pool, dy)
    return BatchClearing(swapped.pool, price, dx, dy, "y_in")


def inventory_neutral_round_trip(pool: Pool, victim_in: float, front_notional_x: float) -> BatchClearing:
    """Both sandwich legs in one batch, sized so the attacker ends flat.

    The Y leg equals ``p_v * front_notional_x``, where ``p_v`` is the victim's
    standalone execution price. The residual sent to the pool is exactly the
    victim's order.
    """
    if victim_in <= 0.0:
        raise ValueError("victim size must be positive")
    if front_notional_x < 0.0:
        raise ValueError("front notional must be non-negative")
    standalone = swap_x_for_y(pool, victim_in)
    price = standalone.amount_out / victim_in
    y_leg = price * front_notional_x
    return clear_batch(pool, victim_in + front_notional_x, y_leg)


def apply_x_flow(pool: Pool, net_x_sold: float) -> Pool:
    """One intervening order. Positive sells X into the pool; negative sells Y."""
    if net_x_sold > 0.0:
        return swap_x_for_y(pool, net_x_sold).pool
    if net_x_sold < 0.0:
        return swap_y_for_x(pool, -net_x_sold).pool
    return pool
