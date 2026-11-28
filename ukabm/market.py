"""Wholesale market operation: bid formation, uniform-price clearing, storage and flexible demand.

GB copperplate day-ahead/within-day abstraction (one price per hour). Network effects are
assessed afterwards by ukabm.network (balancing-mechanism style redispatch), mirroring
PyPSA-GB's two-stage wholesale -> balancing workflow.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.special import erfc


@dataclass
class Block:
    """An offer block: one plant (or aggregated plant group) in a given year."""
    key: int              # plant id
    price: np.ndarray | float  # GBP/MWh offer price, scalar or hourly array
    avail: np.ndarray | float  # MW available, scalar or hourly array
    demand_bid: bool = False   # buy-back block standing for a price-responsive bid (e.g. exports)
    value: np.ndarray | float | None = None   # GBP/MWh the volume is worth in system cost, if not *price*


def merit_order(blocks: list[Block], H: int):
    """Hourly merit order of *blocks*: (order, sorted prices, sorted quantities, cumulative quantity).
    Can be passed to clear() to re-clear the same offers against different demand."""
    P0 = np.empty((H, len(blocks)))
    Q0 = np.empty((H, len(blocks)))
    for i, b in enumerate(blocks):
        P0[:, i] = np.broadcast_to(b.price, (H,))
        Q0[:, i] = np.broadcast_to(b.avail, (H,))
    order = np.argsort(P0, axis=1, kind="stable")
    P = np.take_along_axis(P0, order, axis=1)
    Q = np.take_along_axis(Q0, order, axis=1)
    return order, P, Q, np.cumsum(Q, axis=1)


def scarcity_markup(margin: np.ndarray, steps) -> np.ndarray:
    """Stepped scarcity mark-up (GBP/MWh) for each hour's de-rated *margin* (MW): the price of the
    deepest step the margin is below. *steps*: ((margin below, price), ...) from high to low margin."""
    out = np.zeros(len(margin))
    for below, price in steps:
        out = np.where(margin < below, price, out)
    return out


def clear(demand: np.ndarray, blocks: list[Block], voll: float = 6000.0,
          scarcity_sigma: float = 2500.0, scarcity_on: bool = True, curve=None, adder=None):
    """Uniform-price clearing for every hour (vectorised).

    Returns price[h], dispatch[h, b] (ordered like *blocks*), unserved[h].
    Scarcity: an ORDC-style adder VOLL*LOLP(margin), LOLP ~ 0.5*erfc(margin/(sigma*sqrt2)).
    The margin is total offered volume minus demand. Buy-back blocks (``demand_bid``) appear on
    both sides, so it is physical supply minus the remaining demand. A buy-back block whose
    price is below the adder is accepted in full before the merit order is cleared. A
    price-responsive bid is therefore never served above its price, also in scarcity hours.
    *curve*: merit_order(blocks, H), to skip rebuilding it when only demand changes.
    *adder*: an hourly scarcity mark-up computed by the caller (``scarcity_markup``), used instead of
    the ORDC formula.
    """
    H = len(demand)
    order, P, Q, cum = curve if curve is not None else merit_order(blocks, H)
    d = np.maximum(demand, 0.0)
    pre = np.zeros_like(Q)        # buy-back volume accepted because of the scarcity adder
    markup = adder is not None       # a mark-up is added to the merit price; the ORDC adder is a floor
    if markup:
        adder = np.minimum(np.asarray(adder, dtype=float), voll)
    elif scarcity_on:
        margin = cum[:, -1] - d
        lolp = 0.5 * erfc(margin / (scarcity_sigma * np.sqrt(2)))
        adder = np.minimum(voll * lolp, voll)
    else:
        adder = np.zeros(H)
    if adder.any():
        bid = np.array([b.demand_bid for b in blocks])[order]
        pre = np.where(bid & (P < adder[:, None]), Q, 0.0)
        if pre.any():
            Q = Q - pre
            cum = np.cumsum(Q, axis=1)
            d = d - pre.sum(axis=1)   # leaves margin, and so the adder, unchanged
    total = cum[:, -1]
    idx = (cum < d[:, None]).sum(axis=1)  # first block meeting demand
    short = idx >= len(blocks)
    idx_c = np.minimum(idx, len(blocks) - 1)
    price = P[np.arange(H), idx_c].copy()
    price[short] = voll
    disp_sorted = np.clip(d[:, None] - (cum - Q), 0.0, Q) + pre
    unserved = np.maximum(d - total, 0.0)
    # Blocks with negative price run even if demand is low: they are "must-run"; excess spilt
    if markup:
        price = np.minimum(price + adder, voll)
    else:           # only where there is an adder: a price below zero (negative offers at the margin) stays
        price = np.where(adder > 0, np.maximum(price, adder), price)
    dispatch = np.empty_like(disp_sorted)
    np.put_along_axis(dispatch, order, disp_sorted, axis=1)
    return price, dispatch, unserved


def commitment_tranches(offer, avail, disp1, price1, min_stable: float, start_cost: float, min_run: int = 4,
                        bridge_factor: float = 1.0, min_stable_discount: float = 1.0):
    """Unit-commitment heuristic for one aggregated thermal block (README item 57).

    From a first clearing (*disp1*, *price1*), the block's running periods are the runs of hours in
    which it was dispatched; each commits the most it ran in that period. Between two periods the
    committed MW stay on at minimum stable output if the loss of running at *min_stable* through the
    gap is less than a new start (min_stable x sum of (offer - price) over the gap <= *start_cost*,
    GBP per MW); otherwise they shut down and start again. The offer is then split in three tranches:

    * minimum stable output of the committed MW, at offer - start_cost / (min_stable x L): a plant on
      would rather run at a loss for L hours than shut down and start again (L = length of the bridged
      gap; 1 inside a running period, where it guards against a one-hour dip);
    * the rest of the committed MW, at the offer;
    * MW not committed, at offer + start_cost / R: a start recovered over R hours of running (the
      length of the running period, at least *min_run*).

    *bridge_factor* and *min_stable_discount* are the owner's commitment policy (README item 57,
    decisions.DecisionMaker.commitment_policy): a gap is bridged when its loss is at most bridge_factor x
    start_cost, and minimum stable output is offered at offer - min_stable_discount x start_cost /
    (min_stable x L). The defaults (1, 1) are the rules above.

    Returns ([(price[h], avail[h]), ...] tranches, MW started over the period, committed MW by hour).
    """
    H = len(disp1)
    a = np.broadcast_to(np.asarray(avail, dtype=float), (H,)).copy()
    o = np.broadcast_to(np.asarray(offer, dtype=float), (H,)).copy()
    d = np.asarray(disp1, dtype=float)
    p = np.asarray(price1, dtype=float)
    on = d > 1e-6
    online = np.zeros(H)
    L = np.ones(H)                       # hours a minimum-stable offer is meant to bridge
    R = np.full(H, float(min_run))       # hours over which an extra start is recovered
    if on.any():
        edges = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(int), [0]])))
        segs = list(zip(edges[::2], edges[1::2]))          # [start, end) of each running period
        level = [float(d[s:e].max()) for s, e in segs]
        for (s, e), c in zip(segs, level):
            online[s:e] = c
            R[s:e] = max(e - s, min_run)
        if min_stable > 0:
            for k in range(len(segs) - 1):
                g0, g1 = segs[k][1], segs[k + 1][0]
                loss = min_stable * np.clip(o[g0:g1] - p[g0:g1], 0.0, None).sum()
                if loss <= bridge_factor * start_cost:
                    online[g0:g1] = min(level[k], level[k + 1])
                    L[g0:g1] = g1 - g0
    online = np.minimum(online, a)
    out = []
    if min_stable > 0:
        out.append((o - min_stable_discount * start_cost / (min_stable * L), min_stable * online))
    out.append((o.copy(), (1 - min_stable) * online))
    out.append((o + start_cost / R, np.clip(a - online, 0.0, None)))
    starts = float(np.clip(np.diff(online, prepend=online[0]), 0.0, None).sum())
    return out, starts, online


def clear_holding(requirement: np.ndarray, offers: list[Block], shortfall_price: float):
    """Uniform-price auction for holding headroom (reserve or response), every hour.

    *requirement*: MW to hold per hour. *offers*: one Block per provider, price in GBP per MW per
    hour, avail = MW of headroom it can hold per hour. The cheapest headroom is held first, offers
    at the same price share pro rata, and the price is the offer of the marginal MW held. Where the
    offers fall short, all of them are held, the price is *shortfall_price* and the rest is short.
    Returns price[h] (0 where nothing is required), held[h, b] (ordered like *offers*), short[h].
    """
    req = np.maximum(np.asarray(requirement, dtype=float), 0.0)
    H = len(req)
    if not offers:
        return np.where(req > 0, shortfall_price, 0.0), np.zeros((H, 0)), req
    # offers at one price share the volume pro rata: merge them, clear, then split back
    groups: dict[float, list[int]] = {}
    for j, b in enumerate(offers):
        groups.setdefault(float(b.price), []).append(j)
    merged = [Block(i, pr, sum(np.broadcast_to(offers[j].avail, (H,)) for j in idx))
              for i, (pr, idx) in enumerate(groups.items())]
    price, disp, short = clear(req, merged, voll=shortfall_price, scarcity_on=False)
    held = np.zeros((H, len(offers)))
    for i, idx in enumerate(groups.values()):
        a = np.stack([np.broadcast_to(offers[j].avail, (H,)) for j in idx], 1).astype(float)
        tot = a.sum(1, keepdims=True)
        held[:, idx] = disp[:, [i]] * np.divide(a, tot, out=np.zeros_like(a), where=tot > 0)
    price = np.where(req > 0, price, 0.0)
    return price, held, short


def storage_arbitrage(price: np.ndarray, p_mw: float, hours: float, eff: float, min_spread: float = 5.0):
    """Daily price-taking arbitrage heuristic for an aggregated storage fleet.

    Charges in the cheapest *n* hours of each day and discharges in the dearest *n* hours
    (n = duration) when the spread covers losses. Returns net injection (+discharge) MW per hour.
    Perfect foresight of the first-pass price within the day (an optimistic assumption).
    """
    H = len(price)
    net = np.zeros(H)
    n = max(int(round(hours)), 1)
    for s in range(0, H - 23, 24):
        p = price[s:s + 24]
        o = np.argsort(p)
        lo, hi = o[:n], o[::-1][:n]
        if p[hi].mean() * eff - p[lo].mean() > min_spread:
            net[s + lo] -= p_mw
            net[s + hi] += p_mw * eff
    return net


def shift_to_cheapest(energy_per_day: np.ndarray, price: np.ndarray, max_mw: float, hours_window=None):
    """Place daily flexible energy (MWh/day) into each day's cheapest hours, up to max_mw."""
    H = len(price)
    load = np.zeros(H)
    for k, s in enumerate(range(0, H - 23, 24)):
        e = energy_per_day[k] if k < len(energy_per_day) else 0.0
        p = price[s:s + 24].copy()
        if hours_window is not None:
            mask = np.ones(24, bool)
            mask[list(hours_window)] = False
            p[mask] = np.inf
        for h in np.argsort(p):
            if e <= 0 or not np.isfinite(p[h]):
                break
            q = min(max_mw, e)
            load[s + h] += q
            e -= q
    return load


def valley_fill(energy_per_day: np.ndarray, signal: np.ndarray, max_mw: float, hours_window=None):
    """Water-filling of daily flexible energy onto the lowest values of *signal* (e.g. residual
    load), so a large smart-charging fleet flattens the valley instead of herding into one hour."""
    H = len(signal)
    load = np.zeros(H)
    for k, s in enumerate(range(0, H - 23, 24)):
        E = energy_per_day[k] if k < len(energy_per_day) else 0.0
        if E <= 0:
            continue
        r = signal[s:s + 24].astype(float).copy()
        cap = np.full(24, max_mw)
        if hours_window is not None:
            m = np.zeros(24, bool)
            m[list(hours_window)] = True
            cap[~m] = 0.0
        E = min(E, cap.sum())
        lo, hi = r.min(), r.max() + cap.max() + 1     # at hi every window hour charges at full cap
        for _ in range(50):
            L = 0.5 * (lo + hi)
            if np.clip(L - r, 0, cap).sum() > E:
                hi = L
            else:
                lo = L
        load[s:s + 24] = np.clip(lo - r, 0, cap)
    return load
