"""Forecast error and real-time balancing (README roadmap item 58).

The day-ahead market clears on forecasts of demand, wind and solar; in real time the actual values
differ and NESO balances the difference by accepting offers (more output) and bids (less output) from
the units' remaining flexibility, in the Balancing Mechanism. Mechanics only: the offers and bids, the
day-ahead positions and NESO's choices come from the agents (decisions.DecisionMaker.da_position and
bm_policy; the system operator).

GB rules kept: accepted offers and bids are paid as bid; there is one imbalance price per period, set
by the marginal balancing action; parties out of balance pay or receive it on their imbalance.
Intraday trading is folded into this one real-time stage (coarse first version).
"""
from __future__ import annotations

import numpy as np

from .market import Block


def forecast_errors(H: int, rng: np.random.Generator, solar_cf: np.ndarray, params: dict) -> dict:
    """Hourly day-ahead forecast errors (forecast minus actual), AR(1) in each series.

    Returns {"demand": MW, "wind": capacity-factor units, "solar": capacity-factor units}. *params*:
    config.FORECAST_ERROR (standard deviations and the hourly autocorrelation). Solar errors only in
    daylight hours (where *solar_cf* > 0), scaled to the hour's share of the day's peak output.
    """
    rho = float(params["autocorrelation"])

    def ar1(sd):
        e = rng.standard_normal(H)
        x = np.empty(H)
        x[0] = e[0]
        k = np.sqrt(1 - rho ** 2)
        for h in range(1, H):
            x[h] = rho * x[h - 1] + k * e[h]
        return sd * x

    out = {"demand": ar1(params["demand_sd_mw"]), "wind": ar1(params["wind_sd_cf"])}
    sol = ar1(params["solar_sd_cf"])
    day = np.asarray(solar_cf) > 0
    out["solar"] = np.where(day, sol, 0.0)
    return out


def balance(imbalance: np.ndarray, offers: list[Block], bids: list[Block], cap: float):
    """Real-time balancing, every hour.

    *imbalance*: MW the system is short (+) or long (-) after the day-ahead schedules. *offers*: blocks
    of upward flexibility (price GBP/MWh at which the unit sells more, avail MW). *bids*: blocks of
    downward flexibility (price at which the unit buys back, i.e. reduces output; a unit with a low or
    negative bid is turned down last). NESO accepts the cheapest offers when short and the highest bids
    when long. The imbalance price is the price of the marginal accepted action; where flexibility
    runs out it is *cap* (short) or -*cap* (long).

    Returns imbalance price[h], accepted offers [h, k], accepted bids [h, k], unresolved MW [h].
    """
    H = len(imbalance)
    short = np.clip(imbalance, 0.0, None)
    long = np.clip(-imbalance, 0.0, None)
    price = np.zeros(H)

    def take(need, blocks, ascending):
        n = len(blocks)
        acc = np.zeros((H, n))
        if n == 0:
            return acc, need.copy(), np.zeros(H, dtype=bool), np.zeros(H)
        P0 = np.stack([np.broadcast_to(np.asarray(b.price, dtype=float), (H,)) for b in blocks], 1)
        Q0 = np.stack([np.broadcast_to(np.asarray(b.avail, dtype=float), (H,)) for b in blocks], 1).clip(0)
        order = np.argsort(P0 if ascending else -P0, axis=1, kind="stable")
        P = np.take_along_axis(P0, order, 1)
        Q = np.take_along_axis(Q0, order, 1)
        cum = np.cumsum(Q, 1)
        got = np.clip(need[:, None] - (cum - Q), 0.0, Q)
        np.put_along_axis(acc, order, got, 1)
        idx = np.minimum((cum < need[:, None] - 1e-9).sum(1), n - 1)
        marginal = P[np.arange(H), idx]
        left = np.clip(need - cum[:, -1], 0.0, None)
        return acc, left, left > 1e-6, marginal

    up, left_up, out_up, p_up = take(short, offers, ascending=True)
    down, left_dn, out_dn, p_dn = take(long, bids, ascending=False)
    price = np.where(short > 0, np.where(out_up, cap, p_up), price)
    price = np.where(long > 0, np.where(out_dn, -cap, p_dn), price)
    unresolved = left_up - left_dn
    return price, up, down, unresolved
