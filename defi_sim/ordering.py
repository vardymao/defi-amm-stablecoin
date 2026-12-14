"""Continuous ordering versus a uniform-price batch, with delay and other flow.

Victim loss at a *fixed* attacker size does not depend on what happens after the
victim has traded. Attacker profit does: the back-run sells Y into whatever pool
is left after ``delay`` intervening batches. Each intervening batch applies a net
flow. Positive flow sells X (it pushes further in the victim's direction).
Negative flow sells Y (it walks the pool back toward the attacker).

The attacker in these experiments is a single searcher who pays the AMM fee and
no gas, and who does not compete with another searcher. Where a closed form
exists it is used. Where the back-run is delayed, the front-run is the numerical
maximizer of executed profit on ``[0, capital]``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from defi_sim.amm import (
    Pool,
    execute_sandwich,
    optimal_front_run_under_cap,
    swap_x_for_y,
    swap_y_for_x,
)
from defi_sim.batch import apply_x_flow, clear_batch, inventory_neutral_round_trip


@dataclass(frozen=True)
class AttackResult:
    victim_out_y: float
    attacker_profit_x: float
    front_run: float
    baseline_out_y: float

    @property
    def victim_loss_y(self) -> float:
        return self.baseline_out_y - self.victim_out_y


def baseline_output(pool: Pool, victim_in: float) -> float:
    return swap_x_for_y(pool, victim_in).amount_out


def sequential_immediate(pool: Pool, victim_in: float, capital: float) -> AttackResult:
    front, _ = optimal_front_run_under_cap(pool.reserve_x, victim_in, pool.fee, capital)
    executed = execute_sandwich(pool, victim_in, front)
    return AttackResult(
        victim_out_y=executed.victim_out_y,
        attacker_profit_x=executed.attacker_profit_x,
        front_run=front,
        baseline_out_y=baseline_output(pool, victim_in),
    )


def sequential_delayed(
    pool: Pool,
    victim_in: float,
    front_run: float,
    delay: int,
    flow_per_batch: float,
) -> AttackResult:
    """Fixed front-run. The back-run waits ``delay`` batches, each with the same flow."""
    if delay < 0:
        raise ValueError("delay must be non-negative")
    executed_front = swap_x_for_y(pool, front_run)
    after_victim = swap_x_for_y(executed_front.pool, victim_in)
    pool_now = after_victim.pool
    for _ in range(delay):
        pool_now = apply_x_flow(pool_now, flow_per_batch)
    back = swap_y_for_x(pool_now, executed_front.amount_out)
    return AttackResult(
        victim_out_y=after_victim.amount_out,
        attacker_profit_x=back.amount_out - front_run,
        front_run=front_run,
        baseline_out_y=baseline_output(pool, victim_in),
    )


def optimal_sequential_delayed(
    pool: Pool,
    victim_in: float,
    capital: float,
    delay: int,
    flow_per_batch: float,
) -> AttackResult:
    if delay == 0 and flow_per_batch == 0.0:
        return sequential_immediate(pool, victim_in, capital)

    def objective(front: float) -> float:
        return sequential_delayed(pool, victim_in, front, delay, flow_per_batch).attacker_profit_x

    front = _maximize(objective, 0.0, capital)
    return sequential_delayed(pool, victim_in, front, delay, flow_per_batch)


def batch_front_then_back(
    pool: Pool,
    victim_in: float,
    front_run: float,
    delay: int,
    flow_per_batch: float,
) -> AttackResult:
    """Attacker and victim share one uniform price; the back-run is later.

    ``delay`` is the number of batches between the shared batch and the back-run.
    ``delay = 0`` means the back-run is the next action on the post-batch pool,
    with no extra flow. It is still a different price from the batch price.
    """
    if delay < 0:
        raise ValueError("delay must be non-negative")
    cleared = clear_batch(pool, victim_in + front_run, 0.0)
    y_to_attacker = cleared.price_y_per_x * front_run
    y_to_victim = cleared.price_y_per_x * victim_in
    pool_now = cleared.pool
    for _ in range(delay):
        pool_now = apply_x_flow(pool_now, flow_per_batch)
    back = swap_y_for_x(pool_now, y_to_attacker)
    return AttackResult(
        victim_out_y=y_to_victim,
        attacker_profit_x=back.amount_out - front_run,
        front_run=front_run,
        baseline_out_y=baseline_output(pool, victim_in),
    )


def optimal_batch_front_then_back(
    pool: Pool,
    victim_in: float,
    capital: float,
    delay: int,
    flow_per_batch: float,
) -> AttackResult:
    def objective(front: float) -> float:
        return batch_front_then_back(pool, victim_in, front, delay, flow_per_batch).attacker_profit_x

    front = _maximize(objective, 0.0, capital)
    return batch_front_then_back(pool, victim_in, front, delay, flow_per_batch)


def both_legs_in_batch(pool: Pool, victim_in: float, front_notional_x: float) -> AttackResult:
    """Inventory-neutral round trip inside the victim's batch.

    Profit is zero for every notional, and the victim's output matches the
    standalone swap. The notional is reported so a caller can see that the
    result does not depend on it.
    """
    cleared = inventory_neutral_round_trip(pool, victim_in, front_notional_x)
    standalone = swap_x_for_y(pool, victim_in)
    # Attacker receives the batch price on both legs and was sized to be flat.
    price = cleared.price_y_per_x
    y_received = price * front_notional_x
    y_sold = standalone.amount_out / victim_in * front_notional_x
    x_received = y_sold / price if price else 0.0
    profit = (x_received - front_notional_x) + (y_received - y_sold) / pool.spot_y_per_x
    return AttackResult(
        victim_out_y=price * victim_in,
        attacker_profit_x=profit,
        front_run=front_notional_x,
        baseline_out_y=standalone.amount_out,
    )


def multi_trader_sequential(pool: Pool, sizes: list[float]) -> list[float]:
    outputs = []
    state = pool
    for size in sizes:
        swapped = swap_x_for_y(state, size)
        outputs.append(swapped.amount_out)
        state = swapped.pool
    return outputs


def multi_trader_batch(pool: Pool, sizes: list[float]) -> list[float]:
    cleared = clear_batch(pool, sum(sizes), 0.0)
    return [cleared.price_y_per_x * size for size in sizes]


def multi_trader_sequential_sandwiched(
    pool: Pool, sizes: list[float], capital: float
) -> tuple[list[float], float]:
    """Sandwich each order in arrival order. Capital is reusable after each back-run."""
    outputs: list[float] = []
    profit = 0.0
    state = pool
    for size in sizes:
        front, _ = optimal_front_run_under_cap(state.reserve_x, size, state.fee, capital)
        executed = execute_sandwich(state, size, front)
        outputs.append(executed.victim_out_y)
        profit += executed.attacker_profit_x
        state = executed.pool_after
    return outputs, profit


def multi_trader_batch_with_front_run(
    pool: Pool, sizes: list[float], capital: float
) -> tuple[list[float], float]:
    """One shared batch. The attacker adds a same-direction front-run and unwinds immediately after."""
    total = sum(sizes)

    def objective(front: float) -> float:
        return batch_front_then_back(pool, total, front, delay=0, flow_per_batch=0.0).attacker_profit_x

    front = _maximize(objective, 0.0, capital)
    cleared = clear_batch(pool, total + front, 0.0)
    outputs = [cleared.price_y_per_x * size for size in sizes]
    result = batch_front_then_back(pool, total, front, delay=0, flow_per_batch=0.0)
    return outputs, result.attacker_profit_x


def mean_profit_under_noise(
    pool: Pool,
    victim_in: float,
    capital: float,
    delay: int,
    sigma: float,
    n_paths: int,
    rng: np.random.Generator,
) -> dict[str, float]:
    """Attacker picks one front-run before seeing the flows.

    Each path draws ``delay`` independent ``Normal(0, sigma)`` net X flows.
    The committed front-run maximizes the sample-mean profit on these paths.
    A second number uses the zero-flow optimum on the same paths, which is the
    profit of an attacker who ignores the noise. Both are simulation summaries
    of this toy distribution, not estimates of a market.
    """
    if n_paths < 1 or delay < 0:
        raise ValueError("paths and delay must be non-negative, with at least one path")
    draws = rng.normal(0.0, sigma, size=(n_paths, max(delay, 1)))
    if delay == 0:
        draws = np.zeros((n_paths, 0))

    def mean_profit(front: float) -> float:
        total = 0.0
        for path in draws:
            total += _delayed_with_path(pool, victim_in, front, path).attacker_profit_x
        return total / n_paths

    committed = _maximize(mean_profit, 0.0, capital)
    zero_flow_front, _ = optimal_front_run_under_cap(pool.reserve_x, victim_in, pool.fee, capital)
    profits = np.array(
        [
            _delayed_with_path(pool, victim_in, committed, path).attacker_profit_x
            for path in draws
        ]
    )
    ignored = np.array(
        [
            _delayed_with_path(pool, victim_in, zero_flow_front, path).attacker_profit_x
            for path in draws
        ]
    )
    losses = np.array(
        [
            _delayed_with_path(pool, victim_in, committed, path).victim_loss_y
            for path in draws
        ]
    )
    return {
        "committed_front_run": committed,
        "mean_profit_committed": float(profits.mean()),
        "profit_p10_committed": float(np.quantile(profits, 0.10)),
        "profit_p90_committed": float(np.quantile(profits, 0.90)),
        "zero_flow_front_run": zero_flow_front,
        "mean_profit_ignoring_noise": float(ignored.mean()),
        "mean_victim_loss_y": float(losses.mean()),
    }


def _delayed_with_path(pool: Pool, victim_in: float, front_run: float, flows: np.ndarray) -> AttackResult:
    executed_front = swap_x_for_y(pool, front_run)
    after_victim = swap_x_for_y(executed_front.pool, victim_in)
    pool_now = after_victim.pool
    for flow in flows:
        pool_now = apply_x_flow(pool_now, float(flow))
    back = swap_y_for_x(pool_now, executed_front.amount_out)
    return AttackResult(
        victim_out_y=after_victim.amount_out,
        attacker_profit_x=back.amount_out - front_run,
        front_run=front_run,
        baseline_out_y=baseline_output(pool, victim_in),
    )


def _maximize(objective, lo: float, hi: float, n_grid: int = 80) -> float:
    """Grid search plus a local golden-section step. Safe when the mode is interior or at a boundary."""
    if hi <= lo:
        return lo
    grid = np.linspace(lo, hi, n_grid)
    values = np.array([objective(float(point)) for point in grid])
    index = int(np.argmax(values))
    best = float(grid[index])
    best_value = float(values[index])
    left = float(grid[max(index - 1, 0)])
    right = float(grid[min(index + 1, n_grid - 1)])
    if right > left:
        refined, refined_value = _golden(objective, left, right)
        if refined_value > best_value:
            best = refined
    # The optimum of a sandwich that is never profitable is exactly zero.
    if objective(best) < objective(0.0):
        return 0.0
    return best


def _golden(objective, lo: float, hi: float, iterations: int = 40) -> tuple[float, float]:
    ratio = (5**0.5 - 1.0) / 2.0
    a = hi - ratio * (hi - lo)
    b = lo + ratio * (hi - lo)
    fa = objective(a)
    fb = objective(b)
    for _ in range(iterations):
        if fa > fb:
            hi, b, fb = b, a, fa
            a = hi - ratio * (hi - lo)
            fa = objective(a)
        else:
            lo, a, fa = a, b, fb
            b = lo + ratio * (hi - lo)
            fb = objective(b)
    mid = 0.5 * (lo + hi)
    return mid, objective(mid)
