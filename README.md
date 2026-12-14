# Ordering, batching, and collateral feedback in two toy DeFi markets

Junwen Mao. December 2026.

This repository is a self-contained simulation note. It studies two mechanisms that sit next to questions in decentralized-finance security: how a constant-product automated market maker leaks value to an attacker who controls transaction order, and how an overcollateralized stablecoin's peg and liquidation ledger respond when collateral is sold. The parameters are model choices. They are not estimates from a live protocol, and the tables are not market statistics.

The note was written as a portfolio piece for graduate study with Yu Shen at The Hong Kong Polytechnic University, whose listed FinTech interests include decentralized finance, front-running mitigation, and stablecoins. The full argument, derivations, and figures are in [REPORT.md](REPORT.md) and [REPORT.pdf](REPORT.pdf).

## Questions

1. For an immediate sandwich on a constant-product pool with an input fee, what front-run maximizes attacker profit, and does that closed form agree with executing the three swaps?
2. How do victim loss and attacker profit change if the same orders clear at one uniform price, or if the back-run is delayed and other flow arrives in between?
3. After a collateral-price shock or a stablecoin demand shock, how far does the secondary-market price move from the peg, how many periods does a capped mint or repayment rule need to bring it back, and how much debt is liquidated or written down?

## How to run

The study is deterministic given `SEED = 20251214` in `defi_sim/parameters.py`. Part of the sandwich grid is non-random. The multi-trader sizes, the order-flow paths, and the stablecoin noise use NumPy generators seeded with `20251214`, `20251215`, and `20251216`.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run_experiments.py
pytest
```

`python run_experiments.py` rewrites `results/`, `REPORT.md`, and `REPORT.pdf`. `pytest` checks the swap algebra, re-derives the sandwich profit with SymPy, and checks the vault rules. A PDF build needs `pandoc` and `pdflatex`.

## Measured results

All figures below are from that run. Reserves start at 1,000,000 of each token, so the pre-trade spot is 1, and the fee is 0.003.

On a victim who sells 10,000 of token X, the profit-maximizing immediate front-run is 2,329,928.23 of X and earns 4,876.63 of X. The victim's Y output falls by 90.90% relative to trading alone. The same profit, evaluated by executing the three swaps, differs from the closed form by at most 2.92e-08 across 216 comparisons. A victim smaller than 3,013.55 of X cannot be sandwiched at a profit at this fee.

With attacker capital capped at 100,000 of X, sequential ordering earns the attacker 1,185.90 and costs the victim 1,703.69 of Y. Clearing the front-run in the same uniform-price batch, and back-running only afterward, cuts those to 359.20 and 886.93. Putting both of the attacker's legs in that batch earns zero and leaves the victim's output unchanged. If four batches of reverting flow arrive before the back-run, the optimal sequential front-run at this cap is zero: the attacker abstains.

On the stablecoin, an exogenous sale that moves the collateral spot from 1 to 0.90 liquidates 2 vaults and 18,375.00 of debt when seized collateral is not resold. Selling it into the collateral pool liquidates 3 vaults and 21,953.35 of debt, and the stablecoin spot peaks at 1.1859. With minting capped at 5,000 stablecoins a period, the post-settlement price is back inside the band at period 4. The same collateral path with minting turned off never returns: the spot ends at 1.2976. A demand sale down to 0.94, with repayment capped at 1,500 a period, re-enters the band at period 3. It stays at 0.94 if repayment is off. A deeper collateral shock writes down 1,127.27 of unbacked stablecoins and leaves the spot at the keeper's price ceiling of 1.50.

## Limitations

The attacker is one searcher and pays no gas. The batch is uniform-price netting against one pool, not a production solver auction. The stablecoin keepers follow the stated rules; they are not an equilibrium of a game. The oracle is the collateral spot. None of the magnitudes are claims about Uniswap, Maker, or any other live system. A longer list is in the note.

## License

MIT. Copyright 2026 Junwen Mao.
