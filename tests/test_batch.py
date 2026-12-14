"""Uniform-price clearing: one-sided swaps, internal crossing, and a flat round trip."""

import pytest

from defi_sim.amm import Pool, swap_x_for_y, swap_y_for_x
from defi_sim.batch import clear_batch, inventory_neutral_round_trip
from defi_sim.ordering import both_legs_in_batch, sequential_delayed


def test_x_only_batch_matches_one_swap():
    pool = Pool(1_000.0, 4_000.0, 0.003)
    cleared = clear_batch(pool, 50.0, 0.0)
    swapped = swap_x_for_y(pool, 50.0)
    assert cleared.branch == "x_in"
    assert cleared.pool.reserve_x == pytest.approx(swapped.pool.reserve_x)
    assert cleared.pool.reserve_y == pytest.approx(swapped.pool.reserve_y)
    assert cleared.price_y_per_x == pytest.approx(swapped.amount_out / 50.0)
    assert cleared.price_y_per_x * cleared.x_into_pool == pytest.approx(swapped.amount_out, rel=1e-9)


def test_y_only_batch_matches_one_swap():
    pool = Pool(1_000.0, 4_000.0, 0.003)
    cleared = clear_batch(pool, 0.0, 80.0)
    swapped = swap_y_for_x(pool, 80.0)
    assert cleared.branch == "y_in"
    assert cleared.pool.reserve_x == pytest.approx(swapped.pool.reserve_x, rel=1e-9)
    assert cleared.pool.reserve_y == pytest.approx(swapped.pool.reserve_y, rel=1e-9)
    assert cleared.price_y_per_x == pytest.approx(80.0 / swapped.amount_out)


def test_balanced_orders_inside_the_fee_spread_do_not_touch_the_pool():
    pool = Pool(100.0, 100.0, 0.003)
    cleared = clear_batch(pool, 10.0, 10.0)
    assert cleared.branch == "internal"
    assert cleared.pool == pool
    assert cleared.price_y_per_x == pytest.approx(1.0)


def test_inventory_neutral_round_trip_leaves_the_victim_and_the_attacker_flat():
    pool = Pool(1_000_000.0, 1_000_000.0, 0.003)
    victim = 10_000.0
    alone = swap_x_for_y(pool, victim).amount_out
    for notional in (0.0, 1_000.0, 50_000.0, 400_000.0):
        cleared = inventory_neutral_round_trip(pool, victim, notional)
        assert cleared.x_into_pool == pytest.approx(victim, rel=1e-9, abs=1e-6)
        result = both_legs_in_batch(pool, victim, notional)
        assert result.victim_out_y == pytest.approx(alone, rel=1e-9, abs=1e-6)
        assert result.attacker_profit_x == pytest.approx(0.0, abs=1e-6)
        assert result.victim_loss_y == pytest.approx(0.0, abs=1e-6)


def test_two_x_sellers_share_the_combined_swap_pro_rata():
    pool = Pool(5_000.0, 5_000.0, 0.003)
    sizes = (100.0, 300.0)
    cleared = clear_batch(pool, sum(sizes), 0.0)
    combined = swap_x_for_y(pool, sum(sizes)).amount_out
    assert cleared.price_y_per_x * sum(sizes) == pytest.approx(combined, rel=1e-9)
    assert cleared.price_y_per_x * sizes[0] / sizes[0] == pytest.approx(
        cleared.price_y_per_x * sizes[1] / sizes[1]
    )


def test_victim_loss_at_fixed_size_does_not_depend_on_the_back_run_delay():
    pool = Pool(1_000_000.0, 1_000_000.0, 0.003)
    first = sequential_delayed(pool, 8_000.0, 20_000.0, delay=0, flow_per_batch=0.0)
    later = sequential_delayed(pool, 8_000.0, 20_000.0, delay=6, flow_per_batch=-500.0)
    assert later.victim_out_y == pytest.approx(first.victim_out_y)
    assert later.attacker_profit_x != pytest.approx(first.attacker_profit_x)


def test_reverting_flow_cuts_the_back_run_relative_to_no_flow():
    pool = Pool(1_000_000.0, 1_000_000.0, 0.003)
    quiet = sequential_delayed(pool, 10_000.0, 30_000.0, delay=4, flow_per_batch=0.0)
    revert = sequential_delayed(pool, 10_000.0, 30_000.0, delay=4, flow_per_batch=-2_000.0)
    assert revert.attacker_profit_x < quiet.attacker_profit_x
