"""The note's headline numbers are the simulation's numbers."""

import json
from pathlib import Path

import pytest

from defi_sim.reporting import render_report

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "results" / "summary.json"


@pytest.mark.skipif(not SUMMARY.exists(), reason="run python run_experiments.py first")
def test_report_quotes_the_simulation_not_a_hand_typed_figure():
    summary = json.loads(SUMMARY.read_text())
    report = render_report(summary, ROOT)
    representative = summary["amm"]["representative"]
    assert f"{representative['a_star']:,.2f}" in report
    assert f"{summary['amm']['threshold_victim']:,.2f}" in report
    assert "18,375" in report
    # Frozen-oracle debt is the closed form, not a rounded story.
    frozen = summary["stablecoin"]["scenarios"]["collateral_frozen"]["debt_liquidated"]
    formula = (1.50 - 1.395) / 0.40 * 50_000.0 + (1.50 - 1.458) / 0.40 * 50_000.0
    assert frozen == pytest.approx(formula, abs=1e-6)
    bad = summary["stablecoin"]["scenarios"]["severe"]["bad_debt"]
    assert bad == pytest.approx(10_000.0 - 9_760.0 / 1.10, abs=1e-2)
    assert "<<" not in report
