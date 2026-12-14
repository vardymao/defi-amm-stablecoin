"""Checks of the swap map and of the sandwich closed form against executed swaps."""

import math

import pytest

from defi_sim.amm import (
    Pool,
    capital_for_profit_fraction,
    derivative_coefficients,
    execute_sandwich,
    maximizer_upper_bound,
    minimum_victim_given_fixed_cost,
    minimum_victim_size,
    optimal_front_run,
    optimal_front_run_under_cap,
    profit_coefficients,
    sandwich_profit_x,
    swap_x_for_y,
    swap_y_for_x,
    victim_output_y,
)


def test_zero_input_is_a_no_op():
    pool = Pool(1_000.0, 4_000.0, 0.003)
    assert swap_x_for_y(pool, 0.0).amount_out == 0.0
    assert swap_x_for_y(pool, 0.0).pool == pool


def test_output_matches_the_input_fee_formula():
    pool = Pool(1_000.0, 4_000.0, 0.003)
    gamma = 0.997
    dx = 25.0
    expected = pool.reserve_y * gamma * dx / (pool.reserve_x + gamma * dx)
    swapped = swap_x_for_y(pool, dx)
    assert swapped.amount_out == pytest.approx(expected)
    assert swapped.pool.reserve_x == pytest.approx(pool.reserve_x + dx)
    assert swapped.pool.reserve_y == pytest.approx(pool.reserve_y - expected)


def test_fee_raises_the_reserve_product_and_zero_fee_preserves_it():
    with_fee = swap_x_for_y(Pool(1_000.0, 1_000.0, 0.003), 40.0)
    assert with_fee.pool.k > 1_000.0 * 1_000.0
    no_fee = swap_x_for_y(Pool(1_000.0, 1_000.0, 0.0), 40.0)
    assert no_fee.pool.k == pytest.approx(1_000.0 * 1_000.0)


def test_algebraic_profit_matches_the_three_swaps():
    cases = []
    for x, y in ((1_000.0, 1_000.0), (1_000_000.0, 2_500_000.0), (50_000.0, 80_000.0)):
        for fee in (0.0, 0.001, 0.003, 0.01):
            for v in (x * 0.001, x * 0.01, x * 0.05):
                for a in (0.0, v, 5.0 * v, 0.5 * x):
                    cases.append((x, y, fee, v, a))
    worst = 0.0
    for x, y, fee, v, a in cases:
        pool = Pool(x, y, fee)
        algebraic = sandwich_profit_x(x, v, 1.0 - fee, a)
        executed = execute_sandwich(pool, v, a).attacker_profit_x
        worst = max(worst, abs(algebraic - executed))
        assert executed == pytest.approx(algebraic, rel=1e-9, abs=1e-6)
        assert execute_sandwich(pool, v, a).victim_out_y == pytest.approx(
            victim_output_y(x, y, 1.0 - fee, v, a), rel=1e-9, abs=1e-6
        )
    assert worst < 1e-6


def test_profit_does_not_depend_on_the_y_reserve():
    x, v, a, fee = 1_000_000.0, 20_000.0, 50_000.0, 0.003
    base = execute_sandwich(Pool(x, 1_000_000.0, fee), v, a).attacker_profit_x
    scaled = execute_sandwich(Pool(x, 7_000_000.0, fee), v, a).attacker_profit_x
    assert scaled == pytest.approx(base, rel=1e-12, abs=1e-8)
    # Victim Y output does scale.
    y_base = execute_sandwich(Pool(x, 1_000_000.0, fee), v, a).victim_out_y
    y_scaled = execute_sandwich(Pool(x, 7_000_000.0, fee), v, a).victim_out_y
    assert y_scaled == pytest.approx(7.0 * y_base, rel=1e-12)


def test_zero_front_run_matches_a_standalone_swap():
    pool = Pool(10_000.0, 10_000.0, 0.003)
    alone = swap_x_for_y(pool, 500.0).amount_out
    sandwiched = execute_sandwich(pool, 500.0, 0.0)
    assert sandwiched.victim_out_y == pytest.approx(alone)
    assert sandwiched.attacker_profit_x == pytest.approx(0.0)


def test_any_positive_front_run_weakly_reduces_victim_output():
    pool = Pool(10_000.0, 12_000.0, 0.003)
    base = execute_sandwich(pool, 400.0, 0.0).victim_out_y
    for a in (1.0, 10.0, 100.0, 1_000.0):
        assert execute_sandwich(pool, 400.0, a).victim_out_y < base


def test_unique_maximizer_matches_a_local_numerical_search():
    x, fee = 1_000_000.0, 0.003
    gamma = 1.0 - fee
    for fraction in (0.004, 0.01, 0.05):
        v = fraction * x
        opt = optimal_front_run(x, v, fee)
        assert opt.bounded
        assert len(opt.positive_critical_points) == 1
        assert v < maximizer_upper_bound(x, gamma)
        # Profit rises before a* and falls after it.
        a_star = opt.front_run
        profit = lambda a: sandwich_profit_x(x, v, gamma, a)
        assert profit(a_star) == pytest.approx(opt.profit_x, rel=1e-12)
        assert profit(0.5 * a_star) < profit(a_star)
        assert profit(a_star * 1.05) < profit(a_star)
        # Finite-difference derivative at the critical point.
        step = max(1e-3, 1e-8 * a_star)
        slope = (profit(a_star + step) - profit(a_star - step)) / (2.0 * step)
        assert abs(slope) < 1e-6


def test_below_the_threshold_the_attacker_abstains():
    x, fee = 1_000_000.0, 0.003
    gamma = 1.0 - fee
    threshold = minimum_victim_size(x, gamma)
    assert threshold > 0.0
    below = optimal_front_run(x, 0.5 * threshold, fee)
    assert below.front_run == 0.0
    assert below.profit_x == 0.0
    assert sandwich_profit_x(x, 0.5 * threshold, gamma, 1_000.0) < 0.0
    above = optimal_front_run(x, threshold * 1.5, fee)
    assert above.front_run > 0.0
    assert above.profit_x > 0.0


def test_zero_fee_profit_is_increasing_and_bounded_by_the_victim_size():
    x, v = 1_000.0, 50.0
    opt = optimal_front_run(x, v, 0.0)
    assert not opt.bounded
    assert opt.profit_x == pytest.approx(v)
    assert minimum_victim_size(x, 1.0) == 0.0
    small = sandwich_profit_x(x, v, 1.0, 10.0)
    large = sandwich_profit_x(x, v, 1.0, 10_000.0)
    assert 0.0 < small < large < v


def test_capital_constraint_clips_a_monotone_objective():
    x, v, fee = 1_000_000.0, 10_000.0, 0.003
    opt = optimal_front_run(x, v, fee)
    clipped, profit = optimal_front_run_under_cap(x, v, fee, 0.1 * opt.front_run)
    assert clipped == pytest.approx(0.1 * opt.front_run)
    assert 0.0 < profit < opt.profit_x
    unconstrained, profit_u = optimal_front_run_under_cap(x, v, fee, opt.front_run * 5.0)
    assert unconstrained == pytest.approx(opt.front_run)
    assert profit_u == pytest.approx(opt.profit_x)


def test_ninety_nine_percent_capital_is_below_the_argmax_and_hits_the_fraction():
    x, v, fee = 1_000_000.0, 10_000.0, 0.003
    opt = optimal_front_run(x, v, fee)
    a99 = capital_for_profit_fraction(x, v, fee, 0.99)
    assert a99 is not None
    assert 0.0 < a99 < opt.front_run
    got = sandwich_profit_x(x, v, 1.0 - fee, a99)
    assert got == pytest.approx(0.99 * opt.profit_x, rel=1e-6)


def test_a_fixed_cost_raises_the_victim_threshold():
    x, fee = 1_000_000.0, 0.003
    free = minimum_victim_given_fixed_cost(x, fee, 0.0)
    costly = minimum_victim_given_fixed_cost(x, fee, 100.0)
    assert costly > free
    assert optimal_front_run(x, costly, fee).profit_x == pytest.approx(100.0, rel=1e-4)


def test_derivative_numerator_is_zero_at_the_reported_root():
    x, v, gamma = 250_000.0, 8_000.0, 0.997
    opt = optimal_front_run(x, v, 1.0 - gamma)
    a_coef, b_coef, c_coef = derivative_coefficients(x, v, gamma)
    a_star = opt.front_run
    value = a_coef * a_star**2 + b_coef * a_star + c_coef
    scale = abs(c_coef) + 1.0
    assert abs(value) / scale < 1e-8


def test_profit_coefficients_recover_a_known_value():
    n1, n0, d2, d1, d0 = profit_coefficients(100.0, 10.0, 0.997)
    a = 4.0
    by_parts = (n1 * a * a + n0 * a) / (d2 * a * a + d1 * a + d0)
    assert by_parts == pytest.approx(sandwich_profit_x(100.0, 10.0, 0.997, a))
    assert math.isfinite(by_parts)
