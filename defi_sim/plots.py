"""Figures for the simulation note. Axes state that the numbers are simulated."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Okabe–Ito, colorblind-safe.
BLUE = "#0072B2"
VERMILION = "#D55E00"
GREEN = "#009E73"
SKY = "#56B4E9"
ORANGE = "#E69F00"
BLACK = "#222222"


def _style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Serif",
            "font.size": 11,
            "axes.labelsize": 11,
            "axes.titlesize": 12,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.dpi": 140,
            "savefig.dpi": 200,
            "axes.prop_cycle": plt.cycler(color=[BLUE, VERMILION, GREEN, ORANGE, SKY]),
        }
    )


def save(fig: plt.Figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def plot_profit_curve(curve: dict, path: Path) -> None:
    _style()
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.8))
    a = np.array(curve["front_run"])
    axes[0].plot(a, curve["profit_sim"], color=BLUE, lw=1.8, label="Executed swaps")
    axes[0].plot(a, curve["profit_closed"], color=VERMILION, lw=1.2, ls="--", label="Closed form")
    axes[0].axvline(curve["a_star"], color=BLACK, lw=0.8, label="Critical point")
    axes[0].axvline(curve["a_99"], color=GREEN, lw=0.8, ls=":", label="99% of max profit")
    axes[0].set_xlabel("Front-run size a (token X)")
    axes[0].set_ylabel("Attacker profit (token X)")
    axes[0].set_title("Simulation: immediate sandwich")
    axes[0].legend(frameon=False, fontsize=8)
    residual = np.array(curve["profit_sim"]) - np.array(curve["profit_closed"])
    axes[1].plot(a, residual, color=BLACK, lw=1.0)
    axes[1].axhline(0.0, color=BLUE, lw=0.6)
    axes[1].set_xlabel("Front-run size a (token X)")
    axes[1].set_ylabel("Executed minus closed form")
    axes[1].set_title("Algebra checked against swaps")
    save(fig, path)


def plot_mechanisms(rows: list[dict], path: Path) -> None:
    _style()
    mechanisms = (
        ("sequential_immediate", "Sequential, immediate back-run", BLUE),
        ("batch_then_back", "Batch price, back-run after", VERMILION),
        ("sequential_delay_revert", "Sequential, reverting flow", GREEN),
    )
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.8))
    for key, label, color in mechanisms:
        subset = [row for row in rows if row["mechanism"] == key]
        subset = sorted(subset, key=lambda row: row["capital"])
        capital = [row["capital"] for row in subset]
        axes[0].plot(capital, [row["victim_loss_y"] for row in subset], color=color, marker="o", ms=3.5, label=label)
        axes[1].plot(
            capital, [row["attacker_profit_x"] for row in subset], color=color, marker="o", ms=3.5, label=label
        )
    axes[0].set_title("Simulation: victim loss")
    axes[1].set_title("Simulation: attacker profit")
    for axis, ylabel in ((axes[0], "Victim loss (token Y)"), (axes[1], "Attacker profit (token X)")):
        axis.set_xlabel("Attacker capital cap (token X)")
        axis.set_ylabel(ylabel)
        axis.ticklabel_format(axis="x", style="sci", scilimits=(0, 0))
    axes[0].legend(frameon=False, fontsize=8)
    save(fig, path)


def plot_heatmap(grid: dict, path: Path) -> None:
    _style()
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.0))
    flows = np.array(grid["flows"])
    delays = np.array(grid["delays"])
    panels = (
        (axes[0], np.array(grid["sequential_profit"]), "Sequential ordering"),
        (axes[1], np.array(grid["batch_profit"]), "Uniform-price batch, later back-run"),
    )
    finite = np.concatenate([panels[0][1].ravel(), panels[1][1].ravel()])
    vmax = max(float(np.max(finite)), 1e-9)
    vmin = min(float(np.min(finite)), 0.0)
    cmap = "YlOrRd" if vmin >= -1e-8 else "RdBu_r"
    if cmap == "RdBu_r":
        vmin = -vmax
    for axis, values, title in panels:
        image = axis.imshow(values, origin="lower", aspect="auto", cmap=cmap, vmin=vmin, vmax=vmax)
        axis.set_xticks(range(len(flows)))
        axis.set_xticklabels([f"{flow:.0f}" for flow in flows], rotation=45, ha="right")
        axis.set_yticks(range(len(delays)))
        axis.set_yticklabels([str(delay) for delay in delays])
        axis.set_xlabel("Intervening net X flow per batch")
        axis.set_ylabel("Batches before the back-run")
        axis.set_title(f"Simulation: {title}")
        fig.colorbar(image, ax=axis, fraction=0.046, pad=0.04, label="Attacker profit (X)")
    save(fig, path)


def plot_fairness(fair: dict, path: Path) -> None:
    _style()
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.8))
    index = np.arange(len(fair["sizes"]))
    width = 0.25
    axes[0].bar(index - width, fair["price_sequential"], width, color=BLUE, label="Arrival order")
    axes[0].bar(index, fair["price_reversed"], width, color=ORANGE, label="Reversed order")
    axes[0].bar(index + width, fair["price_batch"], width, color=GREEN, label="One batch")
    axes[0].set_title("Simulation: execution price, no attacker")
    axes[1].bar(index - width / 2, fair["price_sequential_attack"], width, color=VERMILION, label="Each order sandwiched")
    axes[1].bar(index + width / 2, fair["price_batch_attack"], width, color=BLUE, label="One batch, then back-run")
    axes[1].set_title("Simulation: execution price with an attacker")
    for axis in axes:
        axis.set_xlabel("Trader (fixed identity)")
        axis.set_ylabel("Y received per X sold")
        axis.set_xticks(index)
        axis.legend(frameon=False, fontsize=8)
    save(fig, path)


def plot_collateral_paths(scenarios: dict, path: Path) -> None:
    _style()
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.8))
    series = (
        ("collateral_feedback", "Feedback sales", BLUE, "-"),
        ("collateral_frozen", "Frozen oracle", GREEN, "-"),
        ("collateral_no_arb", "Feedback, no peg arb", VERMILION, "--"),
    )
    for key, label, color, style in series:
        rows = scenarios[key]["path"]
        t = [row["period"] for row in rows]
        axes[0].plot(t, [row["p_c_post"] for row in rows], color=color, lw=1.6, ls=style, label=label)
        axes[1].plot(t, [row["p_s_post"] for row in rows], color=color, lw=1.6, ls=style, label=label)
    axes[0].set_title("Simulation: collateral spot")
    axes[1].set_title("Simulation: stablecoin spot")
    axes[0].set_ylabel("N per unit of collateral")
    axes[1].set_ylabel("N per stablecoin")
    for axis in axes:
        axis.set_xlabel("Period")
        axis.legend(frameon=False, fontsize=8)
    axes[1].axhline(1.0, color=BLACK, lw=0.6)
    save(fig, path)


def plot_demand_and_severe(scenarios: dict, path: Path) -> None:
    _style()
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.8))
    for key, label, color in (
        ("demand_arb", "Repayment on", BLUE),
        ("demand_no_arb", "Repayment off", VERMILION),
    ):
        rows = scenarios[key]["path"]
        axes[0].plot(
            [row["period"] for row in rows],
            [row["p_s_post"] for row in rows],
            color=color,
            lw=1.6,
            label=label,
        )
    axes[0].axhline(1.0, color=BLACK, lw=0.6)
    axes[0].set_title("Simulation: demand shock")
    axes[0].set_ylabel("N per stablecoin")
    axes[0].set_xlabel("Period")
    axes[0].legend(frameon=False, fontsize=8)

    severe = scenarios["severe"]["path"]
    combined = scenarios["combined"]["path"]
    axes[1].plot(
        [row["period"] for row in severe],
        [row["p_s_post"] for row in severe],
        color=VERMILION,
        lw=1.6,
        label="Severe collateral shock",
    )
    axes[1].plot(
        [row["period"] for row in combined],
        [row["p_s_post"] for row in combined],
        color=BLUE,
        lw=1.6,
        label="Collateral and demand together",
    )
    axes[1].axhline(1.0, color=BLACK, lw=0.6)
    axes[1].axhline(1.5, color=BLACK, lw=0.6, ls=":")
    axes[1].set_title("Simulation: stablecoin spot")
    axes[1].set_ylabel("N per stablecoin")
    axes[1].set_xlabel("Period")
    axes[1].legend(frameon=False, fontsize=8)
    save(fig, path)
