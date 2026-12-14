"""Overcollateralized stablecoin with mint, repayment, and liquidation.

The model is small enough to state in full. There are three assets.

* ``C``, the collateral. It trades on a constant-product pool against cash ``N``.
  The oracle is that pool's spot, ``p_C = N_C / C``, after exogenous trades and
  after any liquidation sale already executed. It is a spot oracle. Manipulating
  it is not part of the experiment.
* ``S``, the stablecoin, with target peg 1 in units of ``N``. It trades on a
  second constant-product pool. ``p_S = N_S / S``.
* Vaults. Vault ``i`` holds ``q_i`` of collateral and owes ``d_i`` stablecoins.
  Its collateral ratio is ``q_i p_C / d_i`` when ``d_i > 0``.

Rules, applied in the following order inside each period.

1. Optional seeded noise: a noise trader buys or sells a drawn quantity of ``S``.
2. Optional exogenous shock: the unique pool input that moves ``p_C`` or ``p_S``
   to a stated target, found by bisection. If the spot is already past the
   target, no shock trade is sent.
3. Liquidation. A vault is unsafe when its ratio is below ``lambda``. Each vault
   is bitten at most once per period. The repayment ``Δs`` is sized so that the
   ratio would equal ``lambda`` at the pre-sale oracle,

       Δs = (lambda * d - q p_C) / (lambda - 1 - penalty),

   and the keeper seizes ``Δq = Δs (1 + penalty) / p_C`` of collateral. If that
   exceeds the collateral, the keeper takes all of it and repays only
   ``q p_C / (1 + penalty)``. Any debt then left is written down and counted as
   bad debt: those stablecoins stay in circulation and are no longer backed.
   The keeper buys the stablecoins on the secondary pool and will not buy if the
   purchase would push ``p_S`` above ``keeper_max_price``. Collateral is sold
   into the collateral pool immediately when feedback is on, and is not sold
   when feedback is off (the frozen-oracle counterfactual).
4. Peg arbitrage, if it is enabled.
   * If ``p_S > 1 + gap``, vaults with collateral-ratio room above
     ``lambda + mint_buffer`` mint stablecoins, up to a per-period cap and up to
     the sale that returns the spot to ``1 + gap``, and sell them on the pool.
   * If ``p_S < 1 - gap``, safe vaults buy stablecoins up to a per-period cap
     and up to the purchase that returns the spot to ``1 - gap``, burn them to
     repay debt, and withdraw collateral of face value ``Δs / p_C``. They do
     not sell that collateral. Withdrawing face value does not lower the ratio
     of a vault whose ratio is at least 1.

The per-period caps are a keeper and borrower throughput limit. They are what
make recovery take more than one period. They are not estimated block capacities.

Accounting identity, checked by the tests: circulating supply equals vault debt
plus unbacked (written-down) stablecoins.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from defi_sim.amm import Pool, swap_x_for_y, swap_y_for_x


@dataclass
class Vault:
    collateral: float
    debt: float
    touched: bool = False


@dataclass(frozen=True)
class StablecoinSpec:
    fee: float
    lambda_cr: float
    penalty: float
    mint_buffer: float
    gap: float
    mint_cap: float
    repay_cap: float
    keeper_max_price: float
    collateral_reserve: float
    amm_supply_fraction: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.fee < 1.0:
            raise ValueError("fee must lie in [0, 1)")
        if self.lambda_cr <= 1.0 + self.penalty:
            raise ValueError("lambda must exceed 1 + penalty so a partial liquidation is finite")
        if self.amm_supply_fraction <= 0.0 or self.amm_supply_fraction >= 1.0:
            raise ValueError("AMM fraction of supply must lie in (0, 1)")
        if self.gap <= 0.0 or self.keeper_max_price <= 1.0:
            raise ValueError("gap must be positive and the keeper ceiling must exceed the peg")


@dataclass
class World:
    collateral: Pool
    stable: Pool
    vaults: list[Vault]
    circulating: float
    unbacked: float


@dataclass
class PeriodRecord:
    period: int
    p_c_pre: float
    p_s_pre: float
    p_c_post: float
    p_s_post: float
    debt_liquidated: float
    collateral_sold: float
    bites: int
    distinct_vaults_touched: int
    minted: float
    repaid: float
    bad_debt_increment: float
    unbacked: float
    min_cr: float
    stalled: bool
    shock_c_in: float
    shock_s_in: float


@dataclass
class SimulationResult:
    records: list[PeriodRecord]
    terminal: World
    spec: StablecoinSpec

    def series(self, name: str) -> list[float]:
        return [float(getattr(record, name)) for record in self.records]


def initial_world(spec: StablecoinSpec, vaults: list[tuple[float, float]]) -> World:
    """Build a world at prices 1.

    Each pair is ``(initial collateral ratio, debt)``. Collateral quantity is
    ``ratio * debt`` because the collateral spot starts at 1.
    """
    if not vaults:
        raise ValueError("at least one vault is required")
    accounts = []
    for ratio, debt in vaults:
        if ratio <= 0.0 or debt <= 0.0:
            raise ValueError("ratios and debts must be positive")
        accounts.append(Vault(collateral=ratio * debt, debt=debt))
    supply = sum(vault.debt for vault in accounts)
    stable_reserve = spec.amm_supply_fraction * supply
    return World(
        collateral=Pool(spec.collateral_reserve, spec.collateral_reserve, spec.fee),
        stable=Pool(stable_reserve, stable_reserve, spec.fee),
        vaults=accounts,
        circulating=supply,
        unbacked=0.0,
    )


def simulate(
    spec: StablecoinSpec,
    vaults: list[tuple[float, float]],
    horizon: int,
    feedback: bool,
    peg_arb: bool,
    collateral_shock: tuple[int, float] | None = None,
    demand_shock: tuple[int, float] | None = None,
    noise_sigma: float = 0.0,
    rng: np.random.Generator | None = None,
) -> SimulationResult:
    """Run ``horizon`` periods and return the path.

    A shock argument is ``(period, target spot)``. Noise, when ``noise_sigma > 0``,
    is a ``Normal(0, noise_sigma)`` net purchase of stablecoins each period, drawn
    from ``rng``.
    """
    if horizon < 1:
        raise ValueError("horizon must be positive")
    if noise_sigma > 0.0 and rng is None:
        raise ValueError("noise requires a generator")
    world = initial_world(spec, vaults)
    touched = [False] * len(world.vaults)
    records: list[PeriodRecord] = []
    for period in range(horizon):
        shock_c = 0.0
        shock_s = 0.0
        if noise_sigma > 0.0:
            assert rng is not None
            shock_s += _apply_stable_noise(world, float(rng.normal(0.0, noise_sigma)))
        if collateral_shock is not None and collateral_shock[0] == period:
            shock_c = _move_spot_to(world, "collateral", collateral_shock[1])
        if demand_shock is not None and demand_shock[0] == period:
            shock_s += _move_spot_to(world, "stable", demand_shock[1])
        p_c_pre = world.collateral.spot_y_per_x
        p_s_pre = world.stable.spot_y_per_x
        debt_liq, sold, bites, stalled, bad_inc = _liquidate(world, spec, feedback)
        for index, vault in enumerate(world.vaults):
            if vault.touched:
                touched[index] = True
                vault.touched = False
        minted = 0.0
        repaid = 0.0
        if peg_arb:
            minted, repaid = _peg_arb(world, spec)
        _check_identity(world)
        records.append(
            PeriodRecord(
                period=period,
                p_c_pre=p_c_pre,
                p_s_pre=p_s_pre,
                p_c_post=world.collateral.spot_y_per_x,
                p_s_post=world.stable.spot_y_per_x,
                debt_liquidated=debt_liq,
                collateral_sold=sold,
                bites=bites,
                distinct_vaults_touched=sum(touched),
                minted=minted,
                repaid=repaid,
                bad_debt_increment=bad_inc,
                unbacked=world.unbacked,
                min_cr=_min_cr(world),
                stalled=stalled,
                shock_c_in=shock_c,
                shock_s_in=shock_s,
            )
        )
    return SimulationResult(records, world, spec)


def recovery_period(result: SimulationResult) -> int | None:
    """First period whose post-settlement stablecoin price lies inside the band.

    The band is closed: sitting on ``1 ± gap`` counts as recovered, because that
    is where the arbitrage rule stops.
    """
    gap = result.spec.gap
    for record in result.records:
        if abs(record.p_s_post - 1.0) <= gap + 1e-9:
            return record.period
    return None


def _liquidate(world: World, spec: StablecoinSpec, feedback: bool) -> tuple[float, float, int, bool, float]:
    debt_liq = 0.0
    sold = 0.0
    bites = 0
    stalled = False
    bad_inc = 0.0
    bitten = [False] * len(world.vaults)
    for _ in range(len(world.vaults)):
        index = _worst_unsafe(world, spec.lambda_cr, bitten)
        if index is None:
            break
        vault = world.vaults[index]
        p_c = world.collateral.spot_y_per_x
        ds, dq, wipe = _bite_size(vault, p_c, spec)
        affordable = _max_stable_buy(world.stable, spec.keeper_max_price)
        if affordable <= 1e-8:
            stalled = True
            break
        if ds > affordable:
            ds = affordable
            dq = min(vault.collateral, ds * (1.0 + spec.penalty) / p_c)
            wipe = False
        if ds <= 1e-6:
            stalled = True
            break
        bought = _buy_stable(world, ds)
        if bought <= 1e-8:
            stalled = True
            break
        # If the ceiling clipped the trade, do not seize more than the coins bought.
        if bought + 1e-8 < ds:
            dq = min(vault.collateral, bought * (1.0 + spec.penalty) / p_c)
            wipe = False
        vault.debt -= bought
        vault.collateral -= dq
        vault.touched = True
        bitten[index] = True
        bites += 1
        debt_liq += bought
        if wipe or vault.collateral <= 1e-8:
            if vault.debt > 1e-6:
                bad_inc += vault.debt
                world.unbacked += vault.debt
            vault.debt = 0.0
            vault.collateral = 0.0
        if feedback and dq > 0.0:
            world.collateral = swap_x_for_y(world.collateral, dq).pool
            sold += dq
        elif dq > 0.0:
            # Frozen counterfactual: collateral leaves the vault and is held, not sold.
            sold += 0.0
    return debt_liq, sold, bites, stalled, bad_inc


def _bite_size(vault: Vault, p_c: float, spec: StablecoinSpec) -> tuple[float, float, bool]:
    denom = spec.lambda_cr - (1.0 + spec.penalty)
    ds = (spec.lambda_cr * vault.debt - vault.collateral * p_c) / denom
    ds = min(max(ds, 0.0), vault.debt)
    dq = ds * (1.0 + spec.penalty) / p_c
    wipe = False
    if dq >= vault.collateral - 1e-10:
        dq = vault.collateral
        ds = min(vault.debt, vault.collateral * p_c / (1.0 + spec.penalty))
        wipe = True
    return ds, dq, wipe


def _peg_arb(world: World, spec: StablecoinSpec) -> tuple[float, float]:
    price = world.stable.spot_y_per_x
    if price > 1.0 + spec.gap:
        return _mint_toward_band(world, spec), 0.0
    if price < 1.0 - spec.gap:
        return 0.0, _repay_toward_band(world, spec)
    return 0.0, 0.0


def _mint_toward_band(world: World, spec: StablecoinSpec) -> float:
    p_c = world.collateral.spot_y_per_x
    room = 0.0
    order = sorted(
        world.vaults,
        key=lambda vault: _mint_room(vault, p_c, spec),
        reverse=True,
    )
    for vault in order:
        room += max(_mint_room(vault, p_c, spec), 0.0)
    needed = _stable_sold_to_hit(world.stable, 1.0 + spec.gap)
    amount = min(spec.mint_cap, room, needed)
    if amount <= 1e-8:
        return 0.0
    left = amount
    for vault in order:
        if left <= 1e-12:
            break
        space = _mint_room(vault, p_c, spec)
        if space <= 0.0:
            continue
        take = min(space, left)
        vault.debt += take
        left -= take
    minted = amount - left
    if minted <= 0.0:
        return 0.0
    world.circulating += minted
    world.stable = swap_x_for_y(world.stable, minted).pool
    return minted


def _repay_toward_band(world: World, spec: StablecoinSpec) -> float:
    p_c = world.collateral.spot_y_per_x
    safe = [
        vault
        for vault in world.vaults
        if vault.debt > 1e-8 and _ratio(vault, p_c) >= spec.lambda_cr
    ]
    safe_debt = sum(vault.debt for vault in safe)
    needed = _stable_bought_to_hit(world.stable, 1.0 - spec.gap)
    amount = min(spec.repay_cap, safe_debt, needed, _max_stable_buy(world.stable, spec.keeper_max_price))
    if amount <= 1e-8:
        return 0.0
    bought = _buy_stable(world, amount)
    left = bought
    for vault in safe:
        if left <= 1e-12:
            break
        take = min(vault.debt, left, vault.collateral * p_c)
        vault.debt -= take
        vault.collateral -= take / p_c
        left -= take
    if left > 1e-4:
        raise RuntimeError("repayment could not be assigned to safe vaults")
    return bought - left


def _mint_room(vault: Vault, p_c: float, spec: StablecoinSpec) -> float:
    if vault.debt <= 0.0 and vault.collateral <= 0.0:
        return 0.0
    floor = spec.lambda_cr + spec.mint_buffer
    return vault.collateral * p_c / floor - vault.debt


def _worst_unsafe(world: World, lambda_cr: float, bitten: list[bool]) -> int | None:
    p_c = world.collateral.spot_y_per_x
    choice: tuple[float, int] | None = None
    for index, vault in enumerate(world.vaults):
        if bitten[index] or vault.debt <= 1e-8:
            continue
        ratio = _ratio(vault, p_c)
        if ratio < lambda_cr - 1e-9 and (choice is None or ratio < choice[0]):
            choice = (ratio, index)
    return None if choice is None else choice[1]


def _ratio(vault: Vault, p_c: float) -> float:
    if vault.debt <= 1e-12:
        return math.inf
    return vault.collateral * p_c / vault.debt


def _min_cr(world: World) -> float:
    p_c = world.collateral.spot_y_per_x
    ratios = [_ratio(vault, p_c) for vault in world.vaults if vault.debt > 1e-8]
    if not ratios:
        return math.inf
    return min(ratios)


def _apply_stable_noise(world: World, net_buy_s: float) -> float:
    """A noise trader's net purchase of S. Positive buys S; negative sells S.

    The trade is clipped to 10% of the current stablecoin reserve so a single
    draw cannot empty the pool. The returned value is the signed input actually
    sent (positive if S was sold into the pool).
    """
    cap = 0.10 * world.stable.reserve_x
    if net_buy_s > 0.0:
        # Buying S means paying N, so Y is the input on the (S, N) pool if S is X.
        # Pool.reserve_x is S, reserve_y is N. Buying S is swap_y_for_x.
        size = min(net_buy_s, cap)
        # Convert a desired S output into a feasible Y input by clipping the output.
        size = min(size, 0.10 * world.stable.reserve_x)
        world.stable = _buy_amount(world.stable, size)
        return -size
    if net_buy_s < 0.0:
        size = min(-net_buy_s, cap)
        world.stable = swap_x_for_y(world.stable, size).pool
        return size
    return 0.0


def _buy_amount(pool: Pool, amount_out: float) -> Pool:
    """Buy ``amount_out`` of X from a pool, paying Y. ``amount_out`` must be feasible."""
    if amount_out <= 0.0:
        return pool
    gamma = pool.gamma
    # amount_out = x * gamma * dy / (y + gamma * dy)
    # dy = amount_out * y / (gamma * (x - amount_out))
    if amount_out >= pool.reserve_x:
        raise ValueError("cannot buy the entire reserve")
    dy = amount_out * pool.reserve_y / (gamma * (pool.reserve_x - amount_out))
    return swap_y_for_x(pool, dy).pool


def _buy_stable(world: World, amount: float) -> float:
    """Buy and burn ``amount`` of S. Returns the amount actually burned."""
    if amount <= 0.0:
        return 0.0
    amount = min(amount, 0.5 * world.stable.reserve_x)
    before = world.stable.reserve_x
    world.stable = _buy_amount(world.stable, amount)
    burned = before - world.stable.reserve_x
    world.circulating -= burned
    return burned


def _max_stable_buy(pool: Pool, p_max: float) -> float:
    """Largest S purchase whose post-trade spot does not exceed ``p_max``."""
    if pool.spot_y_per_x >= p_max:
        return 0.0
    lo, hi = 0.0, 0.5 * pool.reserve_x
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if mid <= 0.0:
            return 0.0
        trial = _price_after_buying_x(pool, mid)
        if trial <= p_max:
            lo = mid
        else:
            hi = mid
    return lo


def _price_after_buying_x(pool: Pool, amount_out: float) -> float:
    gamma = pool.gamma
    dy = amount_out * pool.reserve_y / (gamma * (pool.reserve_x - amount_out))
    new_pool = swap_y_for_x(pool, dy).pool
    return new_pool.spot_y_per_x


def _stable_sold_to_hit(pool: Pool, target: float) -> float:
    """S sold into the pool to move the spot down to ``target``."""
    if pool.spot_y_per_x <= target:
        return 0.0
    return _input_to_target(pool, target, sell_x=True)


def _stable_bought_to_hit(pool: Pool, target: float) -> float:
    """S bought from the pool to move the spot up to ``target``."""
    if pool.spot_y_per_x >= target:
        return 0.0
    lo, hi = 0.0, 0.5 * pool.reserve_x
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _price_after_buying_x(pool, mid) < target:
            lo = mid
        else:
            hi = mid
    return hi


def _move_spot_to(world: World, which: str, target: float) -> float:
    """Trade the pool to ``target``.

    The return value is the signed amount of the pool's X asset sold into the
    pool: positive for a sale (spot falls), negative for a purchase (spot rises).
    """
    pool = world.collateral if which == "collateral" else world.stable
    spot = pool.spot_y_per_x
    if abs(spot - target) <= 1e-12:
        return 0.0
    if spot > target:
        amount = _input_to_target(pool, target, sell_x=True)
        new_pool = swap_x_for_y(pool, amount).pool
        _assign_pool(world, which, new_pool)
        return amount
    amount = _x_bought_to_hit(pool, target)
    new_pool = _buy_amount(pool, amount)
    _assign_pool(world, which, new_pool)
    return -amount


def _assign_pool(world: World, which: str, pool: Pool) -> None:
    if which == "collateral":
        world.collateral = pool
    elif which == "stable":
        world.stable = pool
    else:
        raise ValueError(which)


def _x_bought_to_hit(pool: Pool, target: float) -> float:
    """X bought from the pool to move the spot up to ``target``."""
    if pool.spot_y_per_x >= target:
        return 0.0
    lo, hi = 0.0, 0.5 * pool.reserve_x
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if mid == 0.0 or _price_after_buying_x(pool, mid) < target:
            lo = mid
        else:
            hi = mid
    return hi


def _input_to_target(pool: Pool, target: float, sell_x: bool) -> float:
    """Bisection for the input of X that moves ``y/x`` to ``target`` from above."""
    if not sell_x:
        raise ValueError("only X sales are used to push a spot down")
    lo, hi = 0.0, pool.reserve_x * 50.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        spot = swap_x_for_y(pool, mid).pool.spot_y_per_x
        if spot > target:
            lo = mid
        else:
            hi = mid
    return hi


def _check_identity(world: World) -> None:
    debt = sum(vault.debt for vault in world.vaults)
    if abs(world.circulating - (debt + world.unbacked)) > 1e-4 + 1e-8 * world.circulating:
        raise RuntimeError(
            f"supply identity failed: circulating {world.circulating}, debt {debt}, unbacked {world.unbacked}"
        )
    if world.stable.reserve_x > world.circulating + 1e-6:
        raise RuntimeError("AMM stablecoin reserve exceeds circulating supply")
    if world.unbacked < -1e-8:
        raise RuntimeError("unbacked supply went negative")


# Re-export for tests that want the identity helper without reaching into a private name.
def assert_identity(world: World) -> None:
    _check_identity(world)
