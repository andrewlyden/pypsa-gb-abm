"""Balancing Mechanism offers from agent behaviour (docs/self_dispatch.md, stage 2).

GB's Balancing Mechanism pays as bid: an accepted offer is paid its own price. A profit-maximising unit
therefore offers above its cost of flexibility, by as much as the competition for acceptance allows. This
module computes that behaviour from fundamentals:

* **Costs.** Gas plant offers at its offer price plus load-following wear and bids at SRMC x (1 - part-load
  share) (config.BM_FUNDAMENTALS); storage at its **water value**, the value of a stored MWh in each hour from
  a daily state-of-charge LP on the day-ahead prices (``storage_water_values``).
* **Best response.** Each strategic group (a firm's technology; an owner's share of a storage fleet) chooses
  one markup on its offers and one on its bids for the year, maximising
  sum_h (price - cost) x accepted MW, where acceptance is the residual demand left by the competitors'
  offers, in price order, against the hour's imbalance (``best_response``).
* **Equilibrium.** All groups best-respond to the current offers at once and move part of the way
  (damping), until the markups stop changing (``equilibrium``).

The levels observed in GB (FTI's 1.29 x SRMC on accepted gas offers, Elexon's battery and pumped storage
bid-offer levels, the direction spread of imbalance prices) are checks, not inputs.
"""
from __future__ import annotations

import numpy as np

_BIG = 1e6        # row offset for the batched search (prices are within -1e5 .. 1e5)


def storage_water_values(price: np.ndarray, p_mw: float, hours: float, eff: float) -> np.ndarray:
    """Value of a stored MWh (GBP/MWh) in each hour: the duals of the state-of-charge balance of a daily LP
    that schedules the fleet (power *p_mw*, energy *hours* x *p_mw*, round-trip efficiency *eff*, split
    equally between charging and discharging) as a price-taker on *price*, starting and ending each day
    half full. A unit offering to discharge one MWh more in hour h gives up water value / sqrt(eff); one
    bidding to charge one MWh more gains water value x sqrt(eff)."""
    from scipy.optimize import linprog
    from scipy.sparse import lil_matrix
    H = len(price)
    lam = np.full(H, np.nan)
    if p_mw <= 0:
        return lam
    e = float(np.sqrt(eff))
    E = p_mw * hours
    n = 24
    A = lil_matrix((n + 1, 3 * n))           # x = [charge(24), discharge(24), soc(24)]
    for t in range(n):
        A[t, 2 * n + t] = 1.0
        if t > 0:
            A[t, 2 * n + t - 1] = -1.0
        A[t, t] = -e
        A[t, n + t] = 1.0 / e
    A[n, 3 * n - 1] = 1.0                    # end the day half full
    A = A.tocsr()
    b = np.zeros(n + 1)
    b[0], b[n] = 0.5 * E, 0.5 * E
    bounds = [(0, p_mw)] * (2 * n) + [(0, E)] * n
    for s in range(0, H - n + 1, n):
        p = np.asarray(price[s:s + n], dtype=float)
        c = np.concatenate([p, -p, np.zeros(n)])
        r = linprog(c, A_eq=A, b_eq=b, bounds=bounds, method="highs")
        if r.status == 0:
            lam[s:s + n] = -np.asarray(r.eqlin.marginals[:n])
    # hours outside whole days: the last day's mean
    if np.isnan(lam).any():
        lam[np.isnan(lam)] = np.nanmean(lam) if np.isfinite(np.nanmean(lam)) else 0.0
    return lam


def stack(P: np.ndarray, Q: np.ndarray):
    """Sorted offer stack by hour: (sorted prices [H, K], cumulative volume [H, K + 1])."""
    order = np.argsort(P, axis=1, kind="stable")
    Ps = np.take_along_axis(P, order, 1)
    cum = np.concatenate([np.zeros((P.shape[0], 1)), np.cumsum(np.take_along_axis(Q, order, 1), 1)], 1)
    return Ps, cum


def volume_below(Ps: np.ndarray, cum: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Volume of the stack (``stack``) priced strictly below p[h, m], hour by hour."""
    H, K = Ps.shape
    off = (np.arange(H) * _BIG)[:, None]
    idx = np.searchsorted((Ps + off).ravel(), (p + off).ravel(), side="left").reshape(p.shape)
    idx = idx - (np.arange(H) * K)[:, None]
    return np.take_along_axis(cum, np.clip(idx, 0, K), 1)


def candidate_prices(cost, grid, side, mode):
    """The group's price for each markup in *grid*: offers cost x (1 + m) or cost + m, bids cost x (1 - m) or
    cost - m. [H, M]."""
    c = np.asarray(cost, dtype=float)[:, None]
    g = np.asarray(grid, dtype=float)[None, :]
    if side == "offer":
        return c * (1 + g) if mode == "share" else c + g
    return c * (1 - g) if mode == "share" else c - g


def residual_acceptance(Ps, cum, own_now, vol, need, p, side):
    """MW of the group accepted at each candidate price p[h, m], given the whole stack (Ps, cum; for bids
    built on negated prices) in which the group currently sits at *own_now* with *vol*: what the imbalance
    *need* leaves after the competitors ahead of it (cheaper offers; for bids, higher bids)."""
    vol = np.asarray(vol, dtype=float)
    q = p if side == "offer" else -p
    own_q = own_now if side == "offer" else -own_now
    ahead = volume_below(Ps, cum, q) - vol[:, None] * (own_q[:, None] < q)   # the group itself is not ahead
    return np.clip(np.asarray(need, dtype=float)[:, None] - ahead, 0.0, vol[:, None])


def pay_as_bid_markup(cost, p, accepted, grid) -> float:
    """The markup that maximises sum_h |price - cost| x accepted MW (a pay-as-bid profit)."""
    profit = (np.abs(p - np.asarray(cost, dtype=float)[:, None]) * accepted).sum(0)
    return float(np.asarray(grid)[int(np.argmax(profit))])


def equilibrium(groups, fixed_P, fixed_Q, need, side, decide, rounds=12, damping=0.5, tol=0.01):
    """Pay-as-bid equilibrium of the strategic *groups* in one direction (``side`` "offer" or "bid").

    groups: dicts with ``cost``, ``vol`` ([H]), ``mode`` ("share" or "abs"), ``grid``; fixed_P, fixed_Q
    ([H, K] or None): the non-strategic blocks; need: [H] MW needed this way; decide(k, group, prices,
    accepted) -> markup: the group's decision maker. Every round each group sees its residual demand at the
    others' current prices; all move a share *damping* of the way to their decisions. Stops when no markup
    moves by more than *tol* of its grid's range. Returns (markups, rounds)."""
    H = len(need)
    n = len(groups)
    m = np.zeros(n)
    if n == 0:
        return m, 0
    vols = [np.broadcast_to(np.asarray(g["vol"], dtype=float), (H,)) for g in groups]
    cands = [candidate_prices(g["cost"], g["grid"], side, g["mode"]) for g in groups]
    rng = np.array([max(float(np.max(g["grid"])), 1e-9) for g in groups])
    for it in range(1, rounds + 1):
        now = [candidate_prices(g["cost"], [m[k]], side, g["mode"])[:, 0] for k, g in enumerate(groups)]
        P = np.column_stack(([fixed_P] if fixed_P is not None else []) + now)
        Q = np.column_stack(([fixed_Q] if fixed_Q is not None else []) + vols)
        Ps, cum = stack(P if side == "offer" else -P, Q)
        dec = np.array([decide(k, g, cands[k], residual_acceptance(Ps, cum, now[k], vols[k], need, cands[k], side))
                        for k, g in enumerate(groups)])
        new = m + damping * (dec - m)
        moved = np.max(np.abs(new - m) / rng)
        m = new
        if moved < tol:
            return m, it
    return m, rounds
