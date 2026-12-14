"""Run the sandwich study and the stablecoin study and write tables."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from defi_sim import parameters as p
from defi_sim.amm import (
    Pool,
    execute_sandwich,
    minimum_victim_given_fixed_cost,
    minimum_victim_size,
    optimal_front_run,
    profit_limit,
    sandwich_profit_x,
    victim_output_y,
    capital_for_profit_fraction,
)
from defi_sim.ordering import (
    baseline_output,
    both_legs_in_batch,
    mean_profit_under_noise,
    multi_trader_batch,
    multi_trader_batch_with_front_run,
    multi_trader_sequential,
    multi_trader_sequential_sandwiched,
    optimal_batch_front_then_back,
    optimal_sequential_delayed,
    sequential_immediate,
)
from defi_sim.plots import (
    plot_collateral_paths,
    plot_demand_and_severe,
    plot_fairness,
    plot_heatmap,
    plot_mechanisms,
    plot_profit_curve,
)
from defi_sim.vault import StablecoinSpec, recovery_period, simulate


def run_all(output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    table_dir = output_dir / "tables"
    figure_dir = output_dir / "figures"
    table_dir.mkdir(exist_ok=True)
    figure_dir.mkdir(exist_ok=True)

    summary = {
        "label": "simulation",
        "not_market_data": True,
        "seed": p.SEED,
        "note": (
            "Every number in this file is produced by defi_sim under the parameters "
            "in defi_sim/parameters.py. None of them is a market statistic."
        ),
    }
    summary["amm"] = _amm_study(table_dir, figure_dir)
    summary["stablecoin"] = _stablecoin_study(table_dir, figure_dir)
    _write_json(output_dir / "summary.json", summary)
    return summary


def _amm_study(table_dir: Path, figure_dir: Path) -> dict:
    pool = Pool(p.RESERVE_X, p.RESERVE_Y, p.FEE)
    victim = p.REPRESENTATIVE_VICTIM_FRACTION * p.RESERVE_X
    gamma = pool.gamma
    check = _derivation_check()
    optimum = optimal_front_run(pool.reserve_x, victim, pool.fee)
    a99 = capital_for_profit_fraction(pool.reserve_x, victim, pool.fee, p.PROFIT_FRACTION)
    assert a99 is not None
    executed = execute_sandwich(pool, victim, optimum.front_run)
    baseline = baseline_output(pool, victim)
    curve = _profit_curve(pool, victim, optimum.front_run, a99)
    plot_profit_curve(curve, figure_dir / "profit_curve.png")

    fee_rows = _fee_table(pool.reserve_x, victim)
    _write_csv(table_dir / "fee_comparative.csv", fee_rows)
    cost_rows = _fixed_cost_table(pool.reserve_x, pool.fee)
    _write_csv(table_dir / "fixed_cost.csv", cost_rows)

    capital_rows = _capital_rows(pool, victim)
    _write_csv(table_dir / "mechanism_by_capital.csv", capital_rows)
    plot_rows = [
        row
        for row in capital_rows
        if row["mechanism"] in {"sequential_immediate", "batch_then_back", "sequential_delay_revert"}
        and row["capital"] <= p.RESERVE_X
    ]
    plot_mechanisms(plot_rows, figure_dir / "mechanism_capital.png")

    heatmap = _heatmap(pool, victim)
    _write_csv(table_dir / "delay_flow.csv", heatmap["rows"])
    plot_heatmap(heatmap, figure_dir / "delay_flow.png")

    noise = mean_profit_under_noise(
        pool,
        victim,
        p.FLOW_NOISE_CAPITAL_FRACTION * p.RESERVE_X,
        p.FLOW_NOISE_DELAY,
        p.FLOW_NOISE_SIGMA_FRACTION * p.RESERVE_X,
        p.FLOW_NOISE_PATHS,
        np.random.default_rng(p.SEED + 1),
    )
    fairness = _fairness(pool)
    _write_csv(table_dir / "fairness.csv", fairness["rows"])
    plot_fairness(fairness["summary"], figure_dir / "fairness.png")

    victim_rows = _victim_grid(pool)
    _write_csv(table_dir / "victim_grid.csv", victim_rows)

    return {
        "parameters": {
            "reserve_x": p.RESERVE_X,
            "reserve_y": p.RESERVE_Y,
            "fee": p.FEE,
            "representative_victim": victim,
            "profit_fraction": p.PROFIT_FRACTION,
        },
        "derivation_check": check,
        "threshold_victim": minimum_victim_size(pool.reserve_x, gamma),
        "representative": {
            "victim_in": victim,
            "a_star": optimum.front_run,
            "profit_x": optimum.profit_x,
            "profit_supremum": optimum.profit_supremum,
            "a_99": a99,
            "a_99_over_a_star": a99 / optimum.front_run,
            "baseline_out_y": baseline,
            "victim_out_y": executed.victim_out_y,
            "victim_loss_y": baseline - executed.victim_out_y,
            "victim_loss_fraction": (baseline - executed.victim_out_y) / baseline,
            "profit_closed_form": sandwich_profit_x(pool.reserve_x, victim, gamma, optimum.front_run),
            "victim_closed_form": victim_output_y(
                pool.reserve_x, pool.reserve_y, gamma, victim, optimum.front_run
            ),
            "limit": profit_limit(pool.reserve_x, victim, gamma),
        },
        "fee_table": fee_rows,
        "fixed_cost_table": cost_rows,
        "noise": noise,
        "fairness_summary": fairness["summary"],
        "victim_grid": victim_rows,
    }


def _derivation_check() -> dict:
    worst_profit = 0.0
    worst_output = 0.0
    worst_root = 0.0
    n = 0
    for x in (1_000.0, 50_000.0, 1_000_000.0):
        for y in (x, 3.0 * x):
            for fee in (0.001, 0.003, 0.01):
                gamma = 1.0 - fee
                threshold = minimum_victim_size(x, gamma)
                for fraction in (0.005, 0.02, 0.08):
                    victim = max(fraction * x, threshold * 1.2)
                    opt = optimal_front_run(x, victim, fee)
                    if not opt.bounded or opt.front_run <= 0.0:
                        continue
                    for scale in (0.0, 0.25, 1.0, 2.0):
                        front = scale * opt.front_run
                        pool = Pool(x, y, fee)
                        sim_profit = execute_sandwich(pool, victim, front).attacker_profit_x
                        closed_profit = sandwich_profit_x(x, victim, gamma, front)
                        worst_profit = max(worst_profit, abs(sim_profit - closed_profit))
                        sim_out = execute_sandwich(pool, victim, front).victim_out_y
                        closed_out = victim_output_y(x, y, gamma, victim, front)
                        worst_output = max(worst_output, abs(sim_out - closed_out))
                        n += 1
                    # Local executed profit should not exceed the critical value nearby.
                    step = 1e-4 * opt.front_run
                    center = execute_sandwich(Pool(x, y, fee), victim, opt.front_run).attacker_profit_x
                    left = execute_sandwich(Pool(x, y, fee), victim, opt.front_run - step).attacker_profit_x
                    right = execute_sandwich(Pool(x, y, fee), victim, opt.front_run + step).attacker_profit_x
                    worst_root = max(worst_root, left - center, right - center)
    return {
        "n_comparisons": n,
        "max_abs_profit_error": worst_profit,
        "max_abs_victim_output_error": worst_output,
        "max_executed_profit_above_critical_point": worst_root,
    }


def _profit_curve(pool: Pool, victim: float, a_star: float, a99: float) -> dict:
    grid = np.linspace(0.0, a_star * 1.35, 250)
    sim, closed = [], []
    for front in grid:
        sim.append(execute_sandwich(pool, victim, float(front)).attacker_profit_x)
        closed.append(sandwich_profit_x(pool.reserve_x, victim, pool.gamma, float(front)))
    return {
        "front_run": grid.tolist(),
        "profit_sim": sim,
        "profit_closed": closed,
        "a_star": a_star,
        "a_99": a99,
    }


def _fee_table(x: float, victim: float) -> list[dict]:
    rows = []
    for fee in p.FEE_GRID:
        opt = optimal_front_run(x, victim, fee)
        row = {
            "fee": fee,
            "victim_in": victim,
            "threshold_victim": minimum_victim_size(x, 1.0 - fee),
            "bounded": opt.bounded,
            "a_star": None if not opt.bounded else opt.front_run,
            "profit_x": opt.profit_x,
            "limit": profit_limit(x, victim, 1.0 - fee),
        }
        rows.append(row)
    return rows


def _fixed_cost_table(x: float, fee: float) -> list[dict]:
    rows = []
    for cost in p.FIXED_COSTS_X:
        threshold = minimum_victim_given_fixed_cost(x, fee, cost)
        rows.append({"fixed_cost_x": cost, "fee": fee, "minimum_victim": threshold})
    return rows


def _capital_rows(pool: Pool, victim: float) -> list[dict]:
    unconstrained = optimal_front_run(pool.reserve_x, victim, pool.fee).front_run
    caps = [fraction * p.RESERVE_X for fraction in p.CAPITAL_FRACTIONS]
    caps.append(unconstrained)
    revert = -0.002 * p.RESERVE_X
    reinforce = 0.002 * p.RESERVE_X
    rows = []
    for capital in caps:
        specs = (
            ("sequential_immediate", lambda c: sequential_immediate(pool, victim, c)),
            (
                "sequential_delay_quiet",
                lambda c: optimal_sequential_delayed(pool, victim, c, delay=4, flow_per_batch=0.0),
            ),
            (
                "sequential_delay_revert",
                lambda c: optimal_sequential_delayed(pool, victim, c, delay=4, flow_per_batch=revert),
            ),
            (
                "sequential_delay_reinforce",
                lambda c: optimal_sequential_delayed(pool, victim, c, delay=4, flow_per_batch=reinforce),
            ),
            (
                "batch_then_back",
                lambda c: optimal_batch_front_then_back(pool, victim, c, delay=0, flow_per_batch=0.0),
            ),
            ("batch_both_legs", lambda c: both_legs_in_batch(pool, victim, c)),
        )
        for name, runner in specs:
            result = runner(capital)
            loss = result.victim_loss_y
            rows.append(
                {
                    "mechanism": name,
                    "capital": capital,
                    "front_run": result.front_run,
                    "attacker_profit_x": result.attacker_profit_x,
                    "victim_out_y": result.victim_out_y,
                    "victim_loss_y": loss,
                    "victim_loss_fraction": loss / result.baseline_out_y,
                    "profit_per_loss": (result.attacker_profit_x / loss) if loss > 1e-12 else None,
                }
            )
    return rows


def _heatmap(pool: Pool, victim: float) -> dict:
    capital = p.HEATMAP_CAPITAL_FRACTION * p.RESERVE_X
    flows = [fraction * p.RESERVE_X for fraction in p.FLOW_FRACTIONS]
    delays = list(p.DELAYS)
    seq = []
    batch = []
    rows = []
    for delay in delays:
        seq_row = []
        batch_row = []
        for flow in flows:
            sequential = optimal_sequential_delayed(pool, victim, capital, delay, flow)
            uniform = optimal_batch_front_then_back(pool, victim, capital, delay, flow)
            seq_row.append(sequential.attacker_profit_x)
            batch_row.append(uniform.attacker_profit_x)
            rows.append(
                {
                    "delay": delay,
                    "flow": flow,
                    "sequential_profit_x": sequential.attacker_profit_x,
                    "sequential_victim_loss_y": sequential.victim_loss_y,
                    "sequential_front_run": sequential.front_run,
                    "batch_profit_x": uniform.attacker_profit_x,
                    "batch_victim_loss_y": uniform.victim_loss_y,
                    "batch_front_run": uniform.front_run,
                }
            )
        seq.append(seq_row)
        batch.append(batch_row)
    return {"flows": flows, "delays": delays, "sequential_profit": seq, "batch_profit": batch, "rows": rows}


def _victim_grid(pool: Pool) -> list[dict]:
    capital = p.HEATMAP_CAPITAL_FRACTION * p.RESERVE_X
    rows = []
    for fraction in p.VICTIM_FRACTIONS:
        victim = fraction * p.RESERVE_X
        sequential = sequential_immediate(pool, victim, capital)
        uniform = optimal_batch_front_then_back(pool, victim, capital, delay=0, flow_per_batch=0.0)
        flat = both_legs_in_batch(pool, victim, capital)
        for name, result in (
            ("sequential_immediate", sequential),
            ("batch_then_back", uniform),
            ("batch_both_legs", flat),
        ):
            rows.append(
                {
                    "victim_fraction": fraction,
                    "victim_in": victim,
                    "mechanism": name,
                    "capital": capital,
                    "front_run": result.front_run,
                    "attacker_profit_x": result.attacker_profit_x,
                    "victim_loss_y": result.victim_loss_y,
                    "victim_loss_fraction": result.victim_loss_y / result.baseline_out_y,
                }
            )
    return rows


def _fairness(pool: Pool) -> dict:
    rng = np.random.default_rng(p.SEED)
    sizes = rng.uniform(p.TRADER_SIZE_LOW, p.TRADER_SIZE_HIGH, size=p.N_TRADERS).tolist()
    capital = p.FAIRNESS_CAPITAL_FRACTION * p.RESERVE_X
    sequential = multi_trader_sequential(pool, sizes)
    reversed_out = multi_trader_sequential(pool, list(reversed(sizes)))
    # Reversed outputs are in reversed identity order; map them back.
    reversed_aligned = list(reversed(reversed_out))
    batch = multi_trader_batch(pool, sizes)
    attacked, attack_profit = multi_trader_sequential_sandwiched(pool, sizes, capital)
    batch_attacked, batch_profit = multi_trader_batch_with_front_run(pool, sizes, capital)

    def prices(outputs: list[float]) -> list[float]:
        return [out / size for out, size in zip(outputs, sizes)]

    price_sequential = prices(sequential)
    price_reversed = prices(reversed_aligned)
    price_batch = prices(batch)
    price_attack = prices(attacked)
    price_batch_attack = prices(batch_attacked)
    rows = []
    for index, size in enumerate(sizes):
        rows.append(
            {
                "trader": index,
                "size": size,
                "y_per_x_sequential": price_sequential[index],
                "y_per_x_reversed": price_reversed[index],
                "y_per_x_batch": price_batch[index],
                "y_per_x_sequential_attack": price_attack[index],
                "y_per_x_batch_attack": price_batch_attack[index],
            }
        )
    def ratio(values: list[float]) -> float:
        return max(values) / min(values)

    summary = {
        "sizes": sizes,
        "capital": capital,
        "price_ratio_sequential": ratio(price_sequential),
        "price_ratio_reversed": ratio(price_reversed),
        "price_ratio_batch": ratio(price_batch),
        "price_ratio_sequential_attack": ratio(price_attack),
        "price_ratio_batch_attack": ratio(price_batch_attack),
        "total_y_sequential": sum(sequential),
        "total_y_batch": sum(batch),
        "total_y_sequential_attack": sum(attacked),
        "total_y_batch_attack": sum(batch_attacked),
        "attacker_profit_sequential": attack_profit,
        "attacker_profit_batch": batch_profit,
        "price_sequential": price_sequential,
        "price_reversed": price_reversed,
        "price_batch": price_batch,
        "price_sequential_attack": price_attack,
        "price_batch_attack": price_batch_attack,
    }
    return {"rows": rows, "summary": summary}


def _stablecoin_study(table_dir: Path, figure_dir: Path) -> dict:
    spec = StablecoinSpec(
        fee=p.STABILITY_FEE,
        lambda_cr=p.LAMBDA_CR,
        penalty=p.LIQUIDATION_PENALTY,
        mint_buffer=p.MINT_BUFFER,
        gap=p.PEG_GAP,
        mint_cap=p.MINT_CAP,
        repay_cap=p.REPAY_CAP,
        keeper_max_price=p.KEEPER_MAX_PRICE,
        collateral_reserve=p.COLLATERAL_RESERVE,
        amm_supply_fraction=p.AMM_SUPPLY_FRACTION,
    )
    moderate = [(ratio, p.MODERATE_DEBT) for ratio in p.MODERATE_CRS]
    scenarios = {
        "collateral_feedback": simulate(
            spec, moderate, p.STABLECOIN_HORIZON, True, True, collateral_shock=(0, p.COLLATERAL_SHOCK_PRICE)
        ),
        "collateral_frozen": simulate(
            spec, moderate, p.STABLECOIN_HORIZON, False, True, collateral_shock=(0, p.COLLATERAL_SHOCK_PRICE)
        ),
        "collateral_no_arb": simulate(
            spec, moderate, p.STABLECOIN_HORIZON, True, False, collateral_shock=(0, p.COLLATERAL_SHOCK_PRICE)
        ),
        "demand_arb": simulate(
            spec, moderate, p.STABLECOIN_HORIZON, True, True, demand_shock=(0, p.DEMAND_SHOCK_PRICE)
        ),
        "demand_no_arb": simulate(
            spec, moderate, p.STABLECOIN_HORIZON, True, False, demand_shock=(0, p.DEMAND_SHOCK_PRICE)
        ),
        "severe": simulate(
            spec,
            list(p.SEVERE_VAULTS),
            p.STABLECOIN_HORIZON,
            True,
            True,
            collateral_shock=(0, p.SEVERE_SHOCK_PRICE),
        ),
        "combined": simulate(
            spec,
            moderate,
            p.STABLECOIN_HORIZON,
            True,
            True,
            collateral_shock=(0, p.COLLATERAL_SHOCK_PRICE),
            demand_shock=(0, p.DEMAND_SHOCK_PRICE),
        ),
        "noise": simulate(
            spec,
            moderate,
            p.NOISE_HORIZON,
            True,
            True,
            collateral_shock=(0, p.COLLATERAL_SHOCK_PRICE),
            noise_sigma=p.NOISE_SIGMA,
            rng=np.random.default_rng(p.SEED + 2),
        ),
    }
    packed = {}
    flat_rows = []
    for name, result in scenarios.items():
        metrics = _scenario_metrics(name, result)
        packed[name] = metrics
        for row in metrics["path"]:
            flat_rows.append({"scenario": name, **row})
    _write_csv(table_dir / "stablecoin_path.csv", flat_rows)
    _write_csv(
        table_dir / "stablecoin_summary.csv",
        [{key: value for key, value in metrics.items() if key != "path"} for metrics in packed.values()],
    )
    plot_collateral_paths(packed, figure_dir / "stablecoin_collateral.png")
    plot_demand_and_severe(packed, figure_dir / "stablecoin_demand_severe.png")
    return {
        "parameters": {
            "fee": spec.fee,
            "lambda_cr": spec.lambda_cr,
            "penalty": spec.penalty,
            "mint_buffer": spec.mint_buffer,
            "gap": spec.gap,
            "mint_cap": spec.mint_cap,
            "repay_cap": spec.repay_cap,
            "keeper_max_price": spec.keeper_max_price,
            "collateral_reserve": spec.collateral_reserve,
            "amm_supply_fraction": spec.amm_supply_fraction,
            "moderate_debt": p.MODERATE_DEBT,
            "moderate_crs": list(p.MODERATE_CRS),
            "collateral_shock_price": p.COLLATERAL_SHOCK_PRICE,
            "demand_shock_price": p.DEMAND_SHOCK_PRICE,
            "severe_shock_price": p.SEVERE_SHOCK_PRICE,
            "severe_vaults": [list(item) for item in p.SEVERE_VAULTS],
            "noise_sigma": p.NOISE_SIGMA,
            "horizon": p.STABLECOIN_HORIZON,
        },
        "scenarios": packed,
    }


def _scenario_metrics(name: str, result) -> dict:
    path = []
    for record in result.records:
        path.append(
            {
                "period": record.period,
                "p_c_pre": record.p_c_pre,
                "p_s_pre": record.p_s_pre,
                "p_c_post": record.p_c_post,
                "p_s_post": record.p_s_post,
                "debt_liquidated": record.debt_liquidated,
                "collateral_sold": record.collateral_sold,
                "bites": record.bites,
                "minted": record.minted,
                "repaid": record.repaid,
                "bad_debt_increment": record.bad_debt_increment,
                "unbacked": record.unbacked,
                "min_cr": record.min_cr,
                "stalled": record.stalled,
                "shock_c_in": record.shock_c_in,
                "shock_s_in": record.shock_s_in,
            }
        )
    bite_periods = [row["period"] for row in path if row["bites"] > 0]
    posts = [row["p_s_post"] for row in path]
    pres = [row["p_s_pre"] for row in path]
    return {
        "name": name,
        "recovery_period": recovery_period(result),
        "max_abs_peg_deviation_post": max(abs(price - 1.0) for price in posts),
        "max_abs_peg_deviation_pre": max(abs(price - 1.0) for price in pres),
        "min_p_s_post": min(posts),
        "max_p_s_post": max(posts),
        "min_p_c_post": min(row["p_c_post"] for row in path),
        "terminal_p_c": path[-1]["p_c_post"],
        "terminal_p_s": path[-1]["p_s_post"],
        "debt_liquidated": sum(row["debt_liquidated"] for row in path),
        "collateral_sold": sum(row["collateral_sold"] for row in path),
        "bad_debt": path[-1]["unbacked"],
        "vaults_touched": result.records[-1].distinct_vaults_touched,
        "minted": sum(row["minted"] for row in path),
        "repaid": sum(row["repaid"] for row in path),
        "last_liquidation_period": None if not bite_periods else max(bite_periods),
        "stalled_periods": sum(1 for row in path if row["stalled"]),
        "terminal_min_cr": path[-1]["min_cr"],
        "shock_c_in": path[0]["shock_c_in"],
        "shock_s_in": path[0]["shock_s_in"],
        "path": path,
    }


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_json(path: Path, payload: dict) -> None:
    def convert(value):
        if isinstance(value, dict):
            return {key: convert(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [convert(item) for item in value]
        if isinstance(value, (np.floating, np.integer)):
            return value.item()
        if isinstance(value, float) and (np.isnan(value) or np.isinf(value)):
            return None
        return value

    path.write_text(json.dumps(convert(payload), indent=2) + "\n")
