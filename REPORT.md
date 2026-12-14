---
title: "Ordering, batching, and collateral feedback in two toy DeFi markets"
author: "Junwen Mao"
date: "December 2026"
---

## 1. What this note is

This note studies two small markets. Both are specified completely enough that the numbers below can be recomputed from the code without any outside data. The first is a constant-product automated market maker. A victim swap can be sandwiched by an attacker who trades before and after it. I derive the attacker's profit and the front-run that maximizes it, then check the formula by executing the swaps. I compare that continuous, sequential ordering with a uniform-price batch, and I vary how long the attacker must wait to unwind and what other flow arrives during the wait. The second market is an overcollateralized stablecoin. Vaults mint and repay, keepers liquidate, and seized collateral may be sold back into the collateral pool. I shock the collateral price and stablecoin demand and record the peg, the recovery time, and the liquidation ledger.

Every output is a simulation. The parameters in `defi_sim/parameters.py` are model choices. They are not fits, and they are not descriptions of a live pool or a historical depeg. Where a fee of 0.003 appears, it is the same parameter value used by the Uniswap v2 design, adopted because it is a familiar round number, not because this note measures that protocol.

The questions are the ones a portfolio in this area should be able to answer precisely.

1. What front-run maximizes immediate sandwich profit on a constant-product pool, and does the maximizer survive contact with an explicit execution of the three swaps?
2. How much of the victim's loss and the attacker's profit remains under uniform-price clearing, and how do delay and intervening flow change the attacker's best response?
3. After a collateral shock or a demand shock, how far does the stablecoin move from the peg, how many periods does a capped arbitrage rule need to restore it, and which vaults are liquidated or written down?

## 2. Relation to DeFi security

Transaction ordering is a security property of a decentralized exchange, not only a pricing detail. An attacker who can place one trade before a victim and another immediately after extracts a round trip that the victim pays for through worse execution. Daian, Goldfeder, Kell, Li, Zhao, Bentov, Breidenbach, and Juels documented frontrunning and ordering value on decentralized exchanges and gave it the name miner extractable value. Their paper is about that phenomenon. It is not the source of the quadratic solved here, and this note does not use any magnitude they report.

A frequent batch auction removes the value of being a fraction of a batch earlier by giving every order in the batch the same price. Budish, Cramton, and Shim studied that design for equity markets. The batch in Section 5 is a smaller object: uniform-price clearing of market orders against one constant-product pool. It shares the discrete-time, one-price idea. It is not their auction, and it has no continuous limit-order book beside it.

The stablecoin in Section 7 is a toy overcollateralized ledger: mint against collateral, repay to withdraw it, and liquidate when the ratio falls through a threshold. Selling seized collateral into the same pool that sets the oracle creates a feedback from liquidations into the collateral price. That feedback, the peg, and the bad-debt residual are the objects of the second experiment. The design is not Maker, Liquity, or any other production system.

These are the three themes — decentralized exchange microstructure, mitigation of ordering attacks, and stablecoin solvency — listed among Yu Shen's FinTech interests at The Hong Kong Polytechnic University. The note is a methods exercise aimed at that set of questions. It does not attribute results to that research group, and it cites no paper of theirs.

## 3. The constant-product swap

A pool holds reserves $x > 0$ and $y > 0$ of tokens X and Y. A trader who sells $\Delta_x > 0$ of X pays a proportional fee $f \in [0, 1)$. Write $\gamma = 1 - f$. Only $\gamma \Delta_x$ enters the constant-product update. The full $\Delta_x$ is added to the X reserve, which is the input-fee rule used by Uniswap v2 (Adams, Zinsmeister, and Robinson, 2020). The Y paid out is

$$
\Delta_y = \frac{y \, \gamma \, \Delta_x}{x + \gamma \Delta_x}.
$$

The new reserves are $x' = x + \Delta_x$ and $y' = y - \Delta_y$. The product $x' y'$ equals $xy$ when $f = 0$ and is strictly larger when $f > 0$ and $\Delta_x > 0$, because the fee units of X sit in the reserve without a matching withdrawal of Y. The spot $y/x$ is the marginal price of X in units of Y before the fee. The execution price of a finite swap is $\Delta_y / \Delta_x$, which is worse than the spot once $\gamma < 1$ or $\Delta_x > 0$.

Selling Y for X is the same map with the reserves exchanged.

## 4. Immediate sandwich profit

Fix a victim who sells $v > 0$ of X. An attacker sells $a \ge 0$ of X first, lets the victim trade, and sells all of the Y just acquired back for X. Profit is denominated in X:

$$
\pi(a) = x_{\mathrm{back}}(a) - a.
$$

Composing the three swaps and simplifying gives a rational function that does not depend on $y$. Every Y quantity in the path scales with $y$, and the back-run depends only on the ratio of Y sold to Y in the pool, so the scale cancels. The tests check this by rescaling $y$ by 7 and comparing executed profit.

$$
\pi(a) = \frac{N_1 a^2 + N_0 a}{D_2 a^2 + D_1 a + D_0},
$$

$$
\begin{aligned}
N_1 &= \gamma^2 (x + v) - x, \\
N_0 &= \gamma^3 v^2 + \gamma^2 (\gamma + 1) x v + (\gamma^2 - 1) x^2, \\
D_2 &= \gamma^2, \\
D_1 &= x(1 + \gamma^2) + \gamma^3 v, \\
D_0 &= x^2.
\end{aligned}
$$

The numerator of $\pi'(a)$ is the quadratic $A a^2 + B a + C$, with

$$
\begin{aligned}
A &= x(\gamma - 1)\big(x(1 + \gamma) - \gamma^2 v\big), \\
B &= 2 x^2 N_1, \\
C &= x^2 N_0.
\end{aligned}
$$

The denominator of $\pi'(a)$ is positive, so the sign of $\pi'$ is the sign of this quadratic. SymPy, applied to the three swap maps rather than to the simplified coefficients, produces the same numerator. That comparison is `tests/test_derivation_sympy.py`. The simulator does not call SymPy at runtime.

**Threshold.** $N_0$ is a quadratic in $v$ opening upwards, with one positive root

$$
v_{\min}(x, \gamma) = \frac{-B_q + \sqrt{B_q^2 - 4 A_q C_q}}{2 A_q},
$$

where $A_q = \gamma^3$, $B_q = \gamma^2(\gamma + 1)x$, and $C_q = (\gamma^2 - 1)x^2$. For $0 < v < v_{\min}$, one has $N_0 < 0$ and, in the region used below, $\pi(a) < 0$ for every $a > 0$. The optimal action is to abstain. When $\gamma = 1$, the root is 0: with no fee, every positive victim can be sandwiched.

**Unique maximizer.** Suppose $v_{\min} < v < x(1 + \gamma)/\gamma^2$ and $f > 0$. Then $C > 0$ and $A < 0$. A quadratic with negative leading coefficient and positive constant term has exactly one positive root. Thus $\pi'$ changes from positive to negative exactly once, and that root is the unique maximizer $a^\star$. Profit increases on $[0, a^\star]$, so a capital cap $K$ binds as $\min(a^\star, K)$ whenever $a^\star$ exists and $\pi(a^\star) > 0$.

**No fee.** If $f = 0$, then $A = 0$ and $B a + C > 0$ for all $a \ge 0$. Profit is strictly increasing. As $a \to \infty$,

$$
\lim_{a \to \infty} \pi(a) = v + x - \frac{x}{\gamma^2}.
$$

With $\gamma = 1$ the limit equals $v$. There is no finite optimum. The tables report the supremum and mark the row as unbounded.

**Victim output.** Inside the sandwich the victim receives

$$
y_v(a) = \frac{x \, y \, \gamma \, v}{(x + \gamma a)\,(x + a + \gamma v)}.
$$

Victim loss in Y is $y_v(0) - y_v(a)$. Because the initial spot in the experiments is 1, one unit of Y loss and one unit of X profit are comparable at the pre-trade spot. They are not equal. The gap is the part of the victim's loss that the attacker does not capture. I do not call that gap a welfare theorem. It is an accounting residual at the pre-trade spot.

A fixed execution cost $c \ge 0$, denominated in X and not a gas schedule, shifts the threshold. The reported victim threshold at cost $c$ is the smallest $v$ whose optimal profit exceeds $c$. For $f = 0$ the supremum equals $v$, so the supremum clears $c$ exactly when $v > c$. A finite attacker never quite attains the supremum.

## 5. Uniform-price batches and delay

A batch contains market orders to sell a total $A_x$ of X and $A_y$ of Y. Every order receives the same price $p$, in Y per X. The pool absorbs only the residual. Token conservation at one price forces the net X flowing into the pool to be $dx = A_x - A_y / p$. The pool's swap map then gives three cases.

- If $dx \ge 0$, then $p = \gamma (y + A_y) / (x + \gamma A_x)$, and the pool executes a sale of $dx$ of X.
- If $dx \le 0$, then $p = (y + \gamma A_y) / (\gamma (x + A_x))$, and the pool executes the matching sale of Y.
- If neither sign is consistent, the two sides cross inside the fee spread at $p = A_y / A_x$ and the pool is unchanged.

**Both legs in one batch.** Let $p_v$ be the victim's standalone execution price, and let the attacker sell $a$ of X and $p_v a$ of Y in the same batch. The residual sent to the pool is exactly $v$. The attacker buys and sells at one price, so the round trip earns zero, and the victim's output equals the standalone swap. This does not require the attacker to hold a net Y inventory: settlement is simultaneous and the net is zero. The tests evaluate this at several notionals, including notionals larger than the pool.

**Front-run in the batch, back-run later.** The attacker and the victim sell X together, so they share $p$. The attacker then waits $\delta$ batches and sells the Y back. Each intervening batch applies a net flow $\phi$. Positive $\phi$ sells that much X into the pool, which pushes further in the victim's direction and makes the attacker's Y scarcer. Negative $\phi$ sells $|\phi|$ of Y, which walks the pool back. Victim loss at a *fixed* $a$ does not depend on $\delta$ or $\phi$, because the victim has already traded. The attacker's profit does. The attacker therefore re-optimizes $a$ on $[0, K]$. Where that best response drops to zero, victim loss drops to zero as well. Delay protects the victim only by changing the attack the attacker chooses, not by rewriting a trade that has already cleared.

The experiments use one searcher, no gas, and no competing searcher. Where the immediate sandwich has a closed form, the code uses it. Where the back-run is delayed, the front-run is the maximum of executed profit on a grid of 80 points, refined by golden section.

## 6. Check of the derivation

The experimental pool has $x = y = 1{,}000{,}000$ and $f = 0.003$, so $\gamma = 0.997$ and the spot is 1. The representative victim sells $v = 10{,}000$ of X.

The formula for $v_{\min}$ gives 3,013.55 of X. Below that size the optimizer abstains. Above it, the quadratic has one positive root. At $v = 10{,}000$,

| object | value |
| --- | ---: |
| $a^\star$ | 2,329,928.23 X |
| $\pi(a^\star)$ | 4,876.63 X |
| limit as $a \to \infty$ | 3,972.89 X |
| smallest $a$ earning 99% of $\pi(a^\star)$ | 1,701,060.77 X |
| that size as a fraction of $a^\star$ | 0.730 |
| victim Y with no attack | 9,871.58 |
| victim Y at $a^\star$ | 898.34 |
| victim loss at $a^\star$ | 8,973.24 Y (90.90%) |
| attacker profit / victim loss | 54.35% |

The limit lies below $\pi(a^\star)$: the maximizer is a hump above the asymptote, not a march to infinity. The hump is flat. A front-run equal to 0.730 of $a^\star$ already earns 99% of the maximum profit. Both sizes exceed the X reserve. An unconstrained attacker in this model posts more X than the pool holds. That is a mathematical fact about $\pi$ at this fee, and it is a reason to report capital-constrained attacks separately rather than to treat $a^\star$ as an operational order.

![Immediate sandwich profit, executed swaps against the closed form](results/figures/profit_curve.png){width=95%}

The left panel is $\pi(a)$ up to $1.35\, a^\star$. The curves overplot. The right panel is the residual. Across 216 comparisons — three pool scales, two Y reserves, three fees, three victim sizes, and four fractions of $a^\star$ — the largest absolute gap between algebraic profit and executed profit is $2.92 \times 10^{-8}$. The largest gap in the victim's Y output is $7.28 \times 10^{-12}$. A local step of $10^{-4} a^\star$ on either side of the critical point never produced a higher executed profit.

The fee moves the threshold and can remove the attack entirely. The victim remains $v = 10{,}000$.

| fee | victim threshold | finite $a^\star$ | optimal profit (X) |
| ---: | ---: | ---: | ---: |
| 0.000 | 0.00 | none (supremum) | 10,000.00 |
| 0.001 | 1,001.50 | 9,030,065.17 | 8,096.49 |
| 0.003 | 3,013.55 | 2,329,928.23 | 4,876.63 |
| 0.005 | 5,037.72 | 989,925.25 | 2,456.20 |
| 0.010 | 10,151.77 | abstain | 0.00 |
| 0.030 | 31,398.93 | abstain | 0.00 |

At a fee of 0 the profit supremum equals the victim's own input, 10,000 X, and there is no finite $a^\star$. At a fee of 0.01 the threshold is above 10,000, $N_0 < 0$, and the attacker abstains. A fixed cost in X, still at fee 0.003, raises the smallest victim worth attacking.

| fixed cost (X) | smallest victim with optimal profit above the cost |
| ---: | ---: |
| 0 | 3,013.55 |
| 1 | 3,069.03 |
| 10 | 3,192.48 |
| 100 | 3,615.60 |
| 1,000 | 5,322.58 |

## 7. Ordering results

The capital cap is the interesting constraint, because $a^\star$ is 2.330 times the X reserve. The next table is the representative victim, $v = 10{,}000$, with cap $K = 100{,}000$ unless a row says otherwise. "Quiet" means $\phi = 0$. "Revert" means each intervening batch sells 2,000 of Y. "Reinforce" means each intervening batch sells 2,000 of X. The delayed rows use $\delta = 4$ and re-optimize $a$.

| rule | front-run | attacker profit (X) | victim loss (Y) |
| --- | ---: | ---: | ---: |
| sequential, immediate | 100,000 | 1,185.90 | 1,703.69 |
| sequential, delay 4, quiet | 100,000 | 1,185.90 | 1,703.69 |
| sequential, delay 4, revert | 0 | 0.00 | 0.00 |
| sequential, delay 4, reinforce | 100,000 | 2,580.29 | 1,703.69 |
| batch, then back-run | 100,000 | 359.20 | 886.93 |
| both legs in the batch | 100,000 | 0.00 | 0.00 |
| sequential at cap $a^\star$ | 2,329,928.23 | 4,876.63 | 8,973.24 |
| batch, then back-run, at cap $a^\star$ | 2,329,928.23 | 2,774.78 | 6,880.20 |

Quiet delay matches the immediate sandwich to the reported precision: with no intervening flow the pool does not move, so waiting does not change $\pi(a)$. Reverting flow of this size makes every positive front-run unprofitable, and the attacker abstains. The victim then loses nothing. Reinforcing flow raises the attacker's profit from 1,185.90 to 2,580.29 without changing victim loss, because the cap still binds and the victim's price was already fixed. Sharing the batch price, then back-running, cuts profit from 1,185.90 to 359.20 and victim loss from 1,703.69 to 886.93. Putting both legs in the batch sets both numbers to zero. At the much larger cap $a^\star$, a later back-run still earns 2,774.78 against a sequential profit of 4,876.63, so uniform pricing reduces the attack without erasing it. Erasing it requires the unwind to clear at the same price.

![Victim loss and attacker profit against the capital cap](results/figures/mechanism_capital.png){width=95%}

The same cap of 100,000, swept over delay and flow, is the heatmap. Flow is in X units per intervening batch. Positive flow reinforces the victim. The color is attacker profit in X after the attacker has re-optimized.

![Attacker profit against delay and intervening flow](results/figures/delay_flow.png){width=95%}

Three cells are enough to read it. At $\delta = 0$ the flow has not happened yet: sequential profit is 1,185.90 and batch profit is 359.20 for every flow in the grid. At $\delta = 4$ and $\phi = 0$ those two numbers are unchanged. At $\delta = 4$ and $\phi = -2{,}000$, both rules abstain and both profits are zero. At $\delta = 1$ and $\phi = -4{,}000$, the sequential attacker still earns 335.34 while the batch attacker abstains. At $\delta = 12$ and $\phi = +2{,}000$, sequential profit rises to 5,394.94 and batch profit to 4,535.53, with the front-run still stuck at the cap, so victim loss does not rise with the attacker's profit.

A separate seeded exercise draws 300 paths of $\delta = 4$ intervening flows, each step independent $\mathrm{Normal}(0, 1{,}000)$. The distribution is a model choice, not a fitted order-flow law. The attacker must pick one front-run before seeing the path, with the same cap of 100,000. The sample-mean objective is still increasing at the cap, so the chosen front-run is the cap, which is also what the zero-flow rule chooses. On these paths the profit has mean 1,158.12, tenth percentile 711.36, and ninetieth percentile 1,622.53, against 1,185.90 when every flow is zero. Victim loss on every path equals the no-flow loss, 1,703.69, because the front-run is the same and the flows arrive after the victim. The dispersion is entirely on the attacker's side.

**Several victims.** Eight trader sizes are drawn once from $\mathrm{Uniform}(2{,}000, 20{,}000)$ with seed 20251214. In arrival order, the ratio of the best execution price to the worst is 1.191. The reversed arrival order has ratio 1.192. One batch gives every trader the same price, so the ratio is 1.000. Total Y received is 96,835.55 in sequence and 96,847.22 in the batch. The gap is small: with this fee, splitting a one-sided flow across several swaps is close to one combined swap. The batch's clear effect here is equal treatment, not a large liquidity saving.

An attacker with cap 100,000 who sandwiches each order in sequence extracts 13,656.12 and leaves the traders 81,720.95 of Y in total. The same capital, added as one front-run inside the batch and unwound immediately after, extracts 9,179.52 and leaves 88,847.04.

![Execution prices of eight simulated traders](results/figures/fairness.png){width=95%}

## 8. The stablecoin

There are two constant-product pools, each with fee 0.003, and a list of vaults.

The collateral pool starts with 5,000,000 of C and 5,000,000 of cash N, so $p_C = N_C / C = 1$. The stablecoin pool holds a fraction 0.40 of the stablecoin supply against an equal amount of N, so $p_S$ starts at 1. The supply equals vault debt. Circulating stablecoins equal vault debt plus unbacked stablecoins that have been written down. The tests check that identity after every period.

Vault $i$ holds collateral $q_i$ and debt $d_i$. The collateral ratio is $q_i p_C / d_i$. It must stay at least $\lambda = 1.50$ to be considered safe. A liquidation penalty $\beta = 0.10$ means a keeper who repays $\Delta s$ seizes $\Delta q = \Delta s (1 + \beta) / p_C$ of collateral, valued at the oracle before that sale.

Inside each period the book is processed in order.

1. Optional noise: a $\mathrm{Normal}(0, 400)$ net purchase of stablecoins, clipped to 10% of the pool. Used only in the noise scenario. The seed is 20251216.
2. Optional shock: the unique pool input that moves $p_C$ or $p_S$ to a stated target, by bisection. A target below the spot is a sale of the pool's X asset. A target above the spot is a purchase.
3. Liquidation. A vault is unsafe when its ratio is below $\lambda$. Each vault is bitten at most once per period. The repayment that would restore the ratio to $\lambda$ at the pre-sale oracle is

$$
\Delta s = \frac{\lambda d - q p_C}{\lambda - 1 - \beta}.
$$

   If the corresponding seizure exceeds $q$, the keeper takes all of the collateral and repays only $q p_C / (1 + \beta)$. Debt that then remains is written down: those stablecoins stay in circulation and are counted as bad debt. The keeper buys the stablecoins on the secondary pool and refuses any purchase that would push $p_S$ above 1.50. When feedback is on, seized collateral is sold into the collateral pool immediately, and the next vault is judged at the new spot. When feedback is off, collateral is held by the keeper and the oracle does not move. That is the frozen-oracle counterfactual.
4. Peg arbitrage, if it is on. If $p_S > 1.005$, vaults mint down to a ratio of $\lambda + 0.05$, at most 5,000 stablecoins in the period and at most the sale that returns the spot to 1.005, and sell them. If $p_S < 0.995$, safe vaults buy at most 1,500 stablecoins, or fewer if that is enough to reach 0.995, burn them, and withdraw collateral of face value $\Delta s / p_C$. They do not sell that collateral. Withdrawing face value does not lower the ratio of a solvent vault.

The caps are a throughput limit. They are what make recovery take more than one period. The band $[0.995, 1.005]$ is where the arbitrage rule stops, so a post-settlement price on the boundary counts as recovered. The oracle is the spot. Manipulating it is not part of the experiment. Keepers and borrowers follow these rules. They are not best responses in a game, except in the trivial sense that a keeper who would cross the price ceiling refuses the trade.

The moderate vault set is nine vaults, each with debt 50,000. Initial ratios, at $p_C = 1$, are 1.55, 1.62, 1.68, 1.80, 1.95, 2.15, 2.40, 2.80, and 3.20. The third ratio is placed so that it is still above $\lambda$ at $p_C = 0.90$ and can fall through $\lambda$ only if liquidation sales depress the spot. That placement is deliberate, so the feedback comparison is visible. It is not a calibration.

## 9. Stablecoin results

**Collateral shock to 0.90.** The sale that hits the target is 270,869.09 of C. At $p_C = 0.90$ the first two vaults are unsafe and the third is not:

$$
1.55 \times 0.90 = 1.395 < 1.50, \quad 1.62 \times 0.90 = 1.458 < 1.50, \quad 1.68 \times 0.90 = 1.512 > 1.50.
$$

Restoring the first two to $\lambda$ at this frozen price, with $\beta = 0.10$, repays

$$
\frac{1.50 - 1.395}{0.40} \times 50{,}000 + \frac{1.50 - 1.458}{0.40} \times 50{,}000 = 18{,}375
$$

of debt. The frozen-oracle run repays 18,375.00, touches 2 vaults, sells no collateral, and leaves $p_C$ at 0.90. The absolute gap between the run and the expression above is $3.64 \times 10^{-12}$.

With feedback, seized collateral is sold. The terminal collateral spot is 0.8909. The third vault's ratio at that spot is $1.68 \times 0.8909 < 1.50$, so it is bitten as well. The run touches 3 vaults, repays 21,953.35 of debt, and sells 26,907.72 of collateral. Extra debt relative to the frozen rule is 3,578.35. The spot move from 0.90 to 0.8909 is modest. The extra vault is a threshold effect of that modest move, which is why the third ratio was placed where it is. Bad debt is zero in both runs.

Keeper purchases push $p_S$ up. With feedback the post-settlement spot peaks at 1.1859. Minting 5,000 a period brings it back inside the band at period 4. Total minted is 21,572.93. With minting turned off, the liquidation ledger matches the feedback run and the spot ends at 1.2976, outside the band for the whole horizon. Recovery, in this model, is the mint rule, not a property of the collateral market by itself.

![Collateral spot and stablecoin spot after a shock to 0.90](results/figures/stablecoin_collateral.png){width=95%}

**Demand shock to 0.94.** The sale is 5,664.32 of stablecoins. No vault becomes unsafe, and $p_C$ stays at 1. With repayment off, $p_S$ stays at 0.94 for the horizon. With the repayment cap of 1,500, the period-0 post-settlement price is 0.9554, still outside the band, and the price re-enters at period 3. Total repayment is 5,196.69. The cap is what stretches a one-trade shock into a three-period recovery.

**Severe collateral shock to 0.80.** The vault set is different, so that one small position is insolvent while others are only under $\lambda$. It is $(1.22, 10{,}000)$, then five vaults of debt 40,000 with ratios 1.45, 1.70, 2.10, 2.60, and 3.20. At $p_C = 0.80$ the small vault's collateral is worth $1.22 \times 10{,}000 \times 0.80 = 9{,}760$, which does not cover the debt. The keeper seizes all of it and repays $9{,}760 / 1.10$, leaving bad debt

$$
10{,}000 - \frac{9{,}760}{1.10} = 1{,}127.27.
$$

The run writes down 1,127.27. The absolute gap from the expression is $7.28 \times 10^{-12}$. Three vaults are touched in all. The keeper's ceiling binds: bites stay partial, minting offsets them while headroom remains, and once headroom is exhausted the spot goes to 1.50 and stays there. The terminal minimum ratio is 1.402, still below $\lambda$. Liquidation does not finish. Nineteen of the twenty periods report a stalled keeper. This is the failure mode the ceiling was put in to exhibit. It is not a numerical overflow. An earlier draft of the model without the ceiling drained the stablecoin pool and sent the spot to infinity. The ceiling is part of the specification.

**Both shocks together.** The collateral sale to 0.90 and the stablecoin sale to 0.94 land in the same period, with feedback and peg arbitrage on. The liquidation ledger matches the feedback run: the demand sale does not change who is unsafe. It does change the peg. The stablecoin spot peaks at 1.1087 rather than 1.1859, because the exogenous sale offsets part of the keeper's buying, and the price re-enters the band at period 3. Minting falls to 15,906.41. The interaction goes one way. Demand stress dampens the peg overshoot from liquidations. It does not dampen the collateral cascade.

![Demand-shock recovery, and the stablecoin spot under a severe shock and a combined shock](results/figures/stablecoin_demand_severe.png){width=95%}

The dotted line on the right is the keeper ceiling at 1.50. The severe path ends on that line. The combined path does not reach it.

**Noise.** The same collateral shock, plus $\mathrm{Normal}(0, 400)$ stablecoin flow each period for 40 periods, one seed. Debt liquidated is 21,953.35, equal to the noiseless feedback run. The collateral cascade does not depend on the stablecoin noise. The post-settlement peg re-enters the band at period 4, as in the noiseless run. This is one path, not a distribution of recovery times.

## 10. Limitations

The sandwich attacker is a monopolist. A second searcher, a priority-gas auction, or a fixed gas cost paid in a third asset would change $a^\star$ and could wipe out the small-victim region that is only barely profitable. The fixed-cost table is a constant subtracted from $\pi$, not a model of gas. The attacker does not face inventory risk beyond the X posted as the front-run: the back-run is assumed to land, except in the experiments where delay and flow are the point.

The batch clears market orders against one pool. It has no limit prices, no coincidence-of-wants solver, and no payment to a batch builder. Production batch auctions differ in all three ways. Uniform price removes an ordering rent inside the batch. It does not, by itself, remove a back-run that executes in a later batch. The heatmap is the quantitative version of that sentence.

The stablecoin agents are rules with caps. A borrower who chose when to mint, or a keeper who chose the bite size as a portfolio problem, could do something else. The oracle is the spot of the collateral pool, read between bites. A spot oracle can be manipulated. That attack is not simulated. Collateral has no fundamental value process other than the pool and the exogenous shock. There is no interest rate, no stability fee beyond the AMM fee, and no governance delay.

The third moderate vault is placed near the liquidation boundary so that a small endogenous price move changes the count of unsafe vaults. The comparison is informative about threshold effects. It is not evidence that liquidation spirals are typically one vault wide. The severe scenario is a different vault list, chosen so that bad debt is possible. Comparing its debt total with the moderate scenario's debt total would mix two different books.

No number in the tables was taken from a transaction dataset, a volatility estimate, or a published loss figure. Reproducing the note means running `python run_experiments.py`. Editing a parameter and quoting this PDF afterward would mix two experiments.

## References

Adams, Hayden, Noah Zinsmeister, and Dan Robinson. 2020. "Uniswap v2 Core." March 2020.

Budish, Eric, Peter Cramton, and John Shim. 2015. "The High-Frequency Trading Arms Race: Frequent Batch Auctions as a Market Design Response." *Quarterly Journal of Economics* 130 (4): 1547–1621.

Daian, Philip, Steven Goldfeder, Tyler Kell, Yunqi Li, Xueyuan Zhao, Iddo Bentov, Lorenz Breidenbach, and Ari Juels. 2020. "Flash Boys 2.0: Frontrunning in Decentralized Exchanges, Miner Extractable Value, and Consensus Instability." IEEE Symposium on Security and Privacy.

These references identify the mechanisms. The calculations and the tables do not import results from them.
