"""Run both studies, write tables and figures, and build the note.

From the repository root, after installing requirements::

    python run_experiments.py
"""

from pathlib import Path

from defi_sim.experiments import run_all
from defi_sim.reporting import write_documents


def main() -> None:
    root = Path(__file__).resolve().parent
    summary = run_all(root / "results")
    write_documents(summary, root)
    amm = summary["amm"]["representative"]
    check = summary["amm"]["derivation_check"]
    feedback = summary["stablecoin"]["scenarios"]["collateral_feedback"]
    frozen = summary["stablecoin"]["scenarios"]["collateral_frozen"]
    demand = summary["stablecoin"]["scenarios"]["demand_arb"]
    print("Simulation finished.")
    print(
        f"Sandwich check: max |profit error| = {check['max_abs_profit_error']:.3e} "
        f"over {check['n_comparisons']} comparisons."
    )
    print(
        f"Representative victim {amm['victim_in']:.0f}: a* = {amm['a_star']:.6g}, "
        f"profit = {amm['profit_x']:.6g} X, victim loss fraction = {amm['victim_loss_fraction']:.6g}."
    )
    print(
        f"Collateral shock: feedback liquidates {feedback['debt_liquidated']:.6g} "
        f"across {feedback['vaults_touched']} vaults; frozen oracle liquidates "
        f"{frozen['debt_liquidated']:.6g} across {frozen['vaults_touched']} vaults."
    )
    print(
        f"Demand shock with repayment re-enters the band at period {demand['recovery_period']}."
    )


if __name__ == "__main__":
    main()
