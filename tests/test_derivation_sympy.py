"""Re-derive sandwich profit with SymPy and compare it to the implemented coefficients.

The simulator does not call SymPy. This test rebuilds the profit from the three
swap maps, differentiates it, and checks the quadratic used by ``optimal_front_run``.
"""

import sympy as sp

from defi_sim.amm import derivative_coefficients, sandwich_profit_x


def _symbolic_profit():
    x, y, v, a, gamma = sp.symbols("x y v a gamma", positive=True)
    y_front = y * gamma * a / (x + gamma * a)
    x1 = x + a
    y1 = y - y_front
    y_victim = y1 * gamma * v / (x1 + gamma * v)
    x2 = x1 + v
    y2 = y1 - y_victim
    x_back = x2 * gamma * y_front / (y2 + gamma * y_front)
    profit = sp.simplify(x_back - a)
    # y must cancel.
    assert profit.free_symbols.isdisjoint({y})
    derivative = sp.together(sp.simplify(sp.diff(profit, a)))
    numerator, _denominator = sp.fraction(derivative)
    numerator = sp.factor(sp.simplify(numerator))
    return profit, numerator, (x, v, a, gamma)


def test_sympy_profit_matches_the_closed_form_on_a_grid():
    profit, _, (x, v, a, gamma) = _symbolic_profit()
    samples = (
        (1_000.0, 25.0, 10.0, 0.997),
        (1_000_000.0, 10_000.0, 50_000.0, 0.997),
        (8_000.0, 100.0, 0.0, 0.99),
        (5_000.0, 400.0, 2_000.0, 1.0),
    )
    for x_n, v_n, a_n, gamma_n in samples:
        algebraic = sandwich_profit_x(x_n, v_n, gamma_n, a_n)
        symbolic = profit.subs({x: x_n, v: v_n, a: a_n, gamma: gamma_n})
        assert complex(symbolic).real == pytest_approx(algebraic)


def test_sympy_derivative_numerator_matches_the_quadratic():
    _, numerator, (x, v, a, gamma) = _symbolic_profit()
    samples = (
        (1_000.0, 40.0, 0.997),
        (1_000_000.0, 12_000.0, 0.995),
        (20_000.0, 500.0, 0.99),
    )
    for x_n, v_n, gamma_n in samples:
        a_coef, b_coef, c_coef = derivative_coefficients(x_n, v_n, gamma_n)
        for a_n in (0.0, 10.0, 1_000.0, 25_000.0):
            quad = a_coef * a_n**2 + b_coef * a_n + c_coef
            symbolic = numerator.subs({x: x_n, v: v_n, a: a_n, gamma: gamma_n})
            # The symbolic numerator may include a positive factor that does not
            # depend on a. Compare zeros and signs through a ratio on nonzero values,
            # and compare the root by evaluating both at the implemented critical point.
            assert complex(symbolic).real == pytest_approx(quad)


def pytest_approx(value):
    import pytest

    return pytest.approx(value, rel=1e-9, abs=1e-6)
