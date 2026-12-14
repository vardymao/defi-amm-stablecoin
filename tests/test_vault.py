"""Mechanism checks for mint, repayment, liquidation, and the supply identity."""

import pytest

from defi_sim.vault import StablecoinSpec, assert_identity, initial_world, recovery_period, simulate


def _spec(**overrides) -> StablecoinSpec:
    base = dict(
        fee=0.003,
        lambda_cr=1.50,
        penalty=0.10,
        mint_buffer=0.05,
        gap=0.005,
        mint_cap=5_000.0,
        repay_cap=1_500.0,
        keeper_max_price=1.50,
        collateral_reserve=5_000_000.0,
        amm_supply_fraction=0.40,
    )
    base.update(overrides)
    return StablecoinSpec(**base)


def test_partial_liquidation_restores_the_ratio_when_collateral_is_not_sold():
    # A high keeper ceiling isolates the collateral-ratio formula from secondary-market impact.
    spec = _spec(keeper_max_price=5.0)
    # Ratio 1.40 is below lambda. At a frozen price of 1 the bite is closed form.
    result = simulate(
        spec,
        [(1.40, 20_000.0), (3.00, 200_000.0)],
        horizon=1,
        feedback=False,
        peg_arb=False,
    )
    bitten = result.terminal.vaults[0]
    assert bitten.debt == pytest.approx(0.75 * 20_000.0, rel=1e-9)
    assert bitten.collateral * 1.0 / bitten.debt == pytest.approx(1.50, rel=1e-8)
    assert result.records[0].bad_debt_increment == 0.0
    assert result.records[0].collateral_sold == 0.0
    assert_identity(result.terminal)


def test_selling_seized_collateral_pushes_the_ratio_back_below_lambda():
    spec = _spec()
    frozen = simulate(spec, [(1.40, 80_000.0)], horizon=1, feedback=False, peg_arb=False)
    feedback = simulate(spec, [(1.40, 80_000.0)], horizon=1, feedback=True, peg_arb=False)
    assert feedback.records[0].collateral_sold > 0.0
    assert feedback.records[0].p_c_post < frozen.records[0].p_c_post
    p_c = feedback.records[0].p_c_post
    vault = feedback.terminal.vaults[0]
    assert vault.collateral * p_c / vault.debt < spec.lambda_cr


def test_insufficient_collateral_is_written_down_as_bad_debt():
    spec = _spec(keeper_max_price=5.0)
    # Ratio 0.90 at price 1 cannot cover the debt even before the penalty.
    debt = 10_000.0
    result = simulate(spec, [(0.90, debt), (3.0, 200_000.0)], horizon=1, feedback=False, peg_arb=False)
    vault = result.terminal.vaults[0]
    assert vault.debt == 0.0
    assert vault.collateral == 0.0
    expected_repay = 0.90 * debt / 1.10
    assert result.records[0].bad_debt_increment == pytest.approx(debt - expected_repay, rel=1e-6)
    assert result.terminal.unbacked == pytest.approx(debt - expected_repay, rel=1e-6)
    assert_identity(result.terminal)


def test_keeper_price_ceiling_stops_a_purchase_that_would_blow_through_it():
    spec = _spec(keeper_max_price=1.02, collateral_reserve=50_000.0)
    # A large bite against a thin stablecoin pool would otherwise move the price
    # far past the ceiling. The keeper must stop, and the spot must respect it.
    result = simulate(
        spec,
        [(1.20, 30_000.0)],
        horizon=1,
        feedback=False,
        peg_arb=False,
    )
    assert result.records[0].stalled or result.records[0].p_s_post <= spec.keeper_max_price + 1e-8
    assert result.records[0].p_s_post <= spec.keeper_max_price + 1e-6
    assert_identity(result.terminal)


def test_demand_shock_without_repayment_stays_at_the_target():
    spec = _spec()
    result = simulate(
        spec,
        [(2.0, 50_000.0), (2.5, 50_000.0)],
        horizon=3,
        feedback=True,
        peg_arb=False,
        demand_shock=(0, 0.94),
    )
    assert result.records[0].shock_s_in > 0.0
    for record in result.records:
        assert record.p_s_post == pytest.approx(0.94, abs=1e-8)
        assert record.bites == 0
    assert recovery_period(result) is None


def test_repayment_walks_a_demand_shock_back_and_mints_do_not_cross_the_buffer():
    spec = _spec(repay_cap=1_500.0)
    result = simulate(
        spec,
        [(2.0, 80_000.0), (2.4, 80_000.0)],
        horizon=12,
        feedback=True,
        peg_arb=True,
        demand_shock=(0, 0.94),
    )
    assert result.records[0].repaid > 0.0
    assert result.records[0].p_s_pre == pytest.approx(0.94, abs=1e-8)
    # The cap is smaller than the shock, so period 0 does not finish the job.
    assert abs(result.records[0].p_s_post - 1.0) > spec.gap
    recovered = recovery_period(result)
    assert recovered is not None and recovered >= 1
    for vault in result.terminal.vaults:
        if vault.debt > 0.0:
            ratio = vault.collateral * result.records[-1].p_c_post / vault.debt
            assert ratio >= spec.lambda_cr - 1e-6
    assert_identity(result.terminal)


def test_mint_arb_does_not_push_a_vault_through_the_buffer():
    spec = _spec(mint_cap=20_000.0)
    result = simulate(
        spec,
        [(1.70, 40_000.0), (2.2, 40_000.0)],
        horizon=1,
        feedback=False,
        peg_arb=True,
        demand_shock=(0, 1.08),
    )
    assert result.records[0].minted > 0.0
    p_c = result.records[0].p_c_post
    for vault in result.terminal.vaults:
        if vault.debt > 0.0:
            assert vault.collateral * p_c / vault.debt >= spec.lambda_cr + spec.mint_buffer - 1e-6
    assert_identity(result.terminal)


def test_two_runs_with_no_noise_are_identical():
    spec = _spec()
    vaults = [(1.55, 50_000.0), (1.80, 50_000.0), (2.40, 50_000.0)]
    kwargs = dict(
        horizon=6,
        feedback=True,
        peg_arb=True,
        collateral_shock=(0, 0.90),
    )
    first = simulate(spec, vaults, **kwargs)
    second = simulate(spec, vaults, **kwargs)
    assert first.series("p_s_post") == second.series("p_s_post")
    assert first.series("debt_liquidated") == second.series("debt_liquidated")
    assert first.series("unbacked") == second.series("unbacked")
