"""Model choices for the simulations.

These numbers are not estimates, not fits, and not descriptions of any live pool,
vault system, gas market, or historical episode. They are the parameters of the
toy markets defined in the note.
"""

SEED = 20251214

# --- Constant-product pool ---
# Initial spot is 1 Y per X so that a unit of attacker profit in X and a unit of
# victim loss in Y are comparable at the pre-trade spot. A separate check rescales
# the Y reserve and confirms that X-denominated sandwich profit does not change.
RESERVE_X = 1_000_000.0
RESERVE_Y = 1_000_000.0
FEE = 0.003

# Victim sizes used in the main grid, as fractions of the X reserve.
VICTIM_FRACTIONS = (
    0.002,
    0.003,
    0.005,
    0.008,
    0.01,
    0.02,
    0.04,
    0.08,
)

# Attacker capital caps as fractions of the X reserve, plus an unconstrained run.
CAPITAL_FRACTIONS = (0.01, 0.05, 0.10, 0.25, 0.50, 1.00)

# Representative victim used in the profit curve, the delay grid, and the prose.
REPRESENTATIVE_VICTIM_FRACTION = 0.01

# Fees for the comparative-static table. Zero is included because the maximizer
# is then unbounded; the table records the supremum rather than a finite argmax.
FEE_GRID = (0.0, 0.001, 0.003, 0.005, 0.01, 0.03)

# Fixed execution costs in token X, subtracted from sandwich profit.
# Not a gas schedule.
FIXED_COSTS_X = (0.0, 1.0, 10.0, 100.0, 1_000.0)

# Delay (intervening batches) and per-batch net X flow for the heatmap.
# Positive flow sells X into the pool. Negative flow sells Y into the pool,
# with size |flow|.
DELAYS = (0, 1, 2, 4, 8, 12)
FLOW_FRACTIONS = (
    -0.004,
    -0.002,
    -0.001,
    -0.0005,
    0.0,
    0.0005,
    0.001,
    0.002,
    0.004,
)
HEATMAP_CAPITAL_FRACTION = 0.10

# Seeded order-flow uncertainty. Normal draws are a modelling choice.
FLOW_NOISE_SIGMA_FRACTION = 0.001
FLOW_NOISE_DELAY = 4
FLOW_NOISE_PATHS = 300
FLOW_NOISE_CAPITAL_FRACTION = 0.10

# Multi-trader block. Sizes are drawn from a uniform toy range, not from a
# fitted trade-size distribution.
N_TRADERS = 8
TRADER_SIZE_LOW = 2_000.0
TRADER_SIZE_HIGH = 20_000.0
FAIRNESS_CAPITAL_FRACTION = 0.10

# Fraction of maximum profit used to define the "almost-optimal" capital a_99.
PROFIT_FRACTION = 0.99

# --- Collateralized stablecoin ---
STABILITY_FEE = 0.003
LAMBDA_CR = 1.50
LIQUIDATION_PENALTY = 0.10
MINT_BUFFER = 0.05
PEG_GAP = 0.005
MINT_CAP = 5_000.0
REPAY_CAP = 1_500.0
KEEPER_MAX_PRICE = 1.50
COLLATERAL_RESERVE = 5_000_000.0
AMM_SUPPLY_FRACTION = 0.40
MODERATE_DEBT = 50_000.0
# Initial collateral ratios. The third vault is placed so that it is still above
# lambda at a spot of 0.90 and can fall through lambda only if liquidation sales
# depress the collateral price. That placement is a model choice, made so the
# feedback comparison is visible. It is not a fit.
MODERATE_CRS = (1.55, 1.62, 1.68, 1.80, 1.95, 2.15, 2.40, 2.80, 3.20)
COLLATERAL_SHOCK_PRICE = 0.90
DEMAND_SHOCK_PRICE = 0.94
STABLECOIN_HORIZON = 20

# Severe shock: one small fragile vault, plus larger vaults. Debts differ on
# purpose so the insolvent position does not dominate the secondary market.
SEVERE_SHOCK_PRICE = 0.80
SEVERE_VAULTS = (
    (1.22, 10_000.0),
    (1.45, 40_000.0),
    (1.70, 40_000.0),
    (2.10, 40_000.0),
    (2.60, 40_000.0),
    (3.20, 40_000.0),
)

# Seeded demand noise on the stablecoin pool, in stablecoin units (Normal).
NOISE_SIGMA = 400.0
NOISE_HORIZON = 40
