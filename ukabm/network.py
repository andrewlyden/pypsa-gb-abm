"""Network-constrained redispatch on the PyPSA-GB zonal network (PyPSA + HiGHS).

Given the copperplate market outcome for a sample of hours, build a zonal PyPSA network
(20 zones, inter-zonal transfer links from PyPSA-GB data/network/zonal with year-dependent
capacities, see PyPSAGBData.links_for_year) and re-dispatch it at least balancing cost, in the
style of the Balancing Mechanism: each plant's market schedule can be turned down at its *bid*
price and its remaining headroom turned up at its *offer* price. Implemented with two PyPSA
generators per plant: "s" (capacity = market schedule, cost = bid) and "h" (capacity = available
minus schedule, cost = offer). Redispatch cost = objective - sum(bid * schedule). Zonal shadow
prices give a locational signal used by investors (hook for REMA-style locational pricing).
"""
from __future__ import annotations

import logging
import warnings
warnings.filterwarnings("ignore", category=FutureWarning)

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)


def redispatch_many(data, plants, blocks, jobs, workers=1):
    """redispatch() for several independent hour windows (*jobs*: tuples of its remaining positional arguments and a
    dict of keyword arguments), in *workers* processes when more than one. Each window is its own LP, so the results
    are those of solving them one by one; the workers get only what the LP reads (bus table, demand shares, each
    plant's id and zone, each block's plant id)."""
    if workers <= 1 or len(jobs) <= 1:
        return [redispatch(data, plants, blocks, *a, **kw) for a, kw in jobs]
    from concurrent.futures import ProcessPoolExecutor
    from types import SimpleNamespace
    d = SimpleNamespace(buses=data.buses, zone_demand_share=data.zone_demand_share)
    pl = [SimpleNamespace(pid=p.pid, zone=p.zone) for p in plants]
    bl = [SimpleNamespace(key=b.key) for b in blocks]
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as ex:
        futs = [ex.submit(redispatch, d, pl, bl, *a, **kw) for a, kw in jobs]
        return [f.result() for f in futs]


def redispatch(data, plants, blocks, demand_h, schedule, avail, offers, bids, links, link_pu=None, injection=None,
               boundaries=None, zone_map=None, ic_flex=None, store_flex=None):
    """Least-cost BM-style redispatch for the sample hours.

    demand_h: (S,) GB demand net of interconnector imports, MW. schedule, avail, offers, bids: (S, B)
    arrays for *blocks* (plant blocks only). links: inter-zonal links for the year; link_pu: optional
    (S, links) DataFrame of available capacity share per hour (outages/maintenance). injection: optional
    (S, zones) DataFrame of fixed net injections (interconnector imports minus exports at their landing
    zones), MW; demand_h is then GB demand excluding them. boundaries: optional list of
    (name, export-side zones, limit (S,) MW): the summed flow out of the export side across each
    boundary may not exceed its limit in any hour (NESO's secured boundary transfers, which already
    include outages; the links crossing it should then carry their physical capacity). zone_map: optional
    {zone: merged zone}; zones mapped to one merged zone become one bus (the boundary model, where the
    zones between two boundaries are interchangeable), linked by links that never bind.
    store_flex: optional list of (zone, tech, up MW (S,), up price (S,), down MW (S,), down price (S,)[, energy MWh,
    sqrt(round-trip efficiency)[, charge only]]): storage that can discharge more or charge less (up) and charge more or discharge less
    (down), at its water value. With the energy and efficiency, its deviation from schedule nets to zero within each
    day (losses included) and its cumulative deviation stays within +/- half its energy (the scheduled state of charge
    is not tracked: ASSUMPTION, mid-range on average).
    ic_flex: optional list of (zone, up MW (S,), up price (S,), down MW (S,), down price (S,)[, up settlement price,
    down settlement price]): NESO's cross-border
    counter-trades at an interconnector's landing zone, importing more (or exporting less) at the up price and
    exporting more (or importing less) at the down price, within the link's capacity.
    Returns dict with per-hour redispatch cost (GBP, bids/offers and counter-trades), up/down volumes (S, B), load
    shed behind constraints (S,), flows, zonal prices, and counter-trade volumes ic_up / ic_down (S,).
    """
    try:
        import pypsa
    except ImportError:  # pragma: no cover
        log.warning("PyPSA not installed: skipping network stage")
        return None
    logging.getLogger("pypsa").setLevel(logging.ERROR)
    logging.getLogger("linopy").setLevel(logging.ERROR)
    S = len(demand_h)
    buses, share = data.buses, data.zone_demand_share
    zm = dict(zone_map) if zone_map else {z: z for z in data.buses["name"]}
    if zone_map:                        # merge the zones into their groups
        merged = sorted(set(zm.values()))
        buses = pd.DataFrame({"name": merged, "x": 0.0, "y": 0.0})
        share = data.zone_demand_share.groupby(lambda z: zm.get(z, z)).sum()
        if injection is not None:
            injection = injection.T.groupby(lambda z: zm.get(z, z)).sum().T
        pairs = {}
        for _, l in links.iterrows():
            a, b = zm.get(l.bus0, l.bus0), zm.get(l.bus1, l.bus1)
            if l.p_nom > 0 and a != b and (b, a) not in pairs:
                pairs[(a, b)] = f"{a}-{b}"
        links = pd.DataFrame([dict(name=nm, bus0=a, bus1=b, p_nom=1e5) for (a, b), nm in pairs.items()])
        link_pu = None
        if boundaries:
            boundaries = [(nm, sorted({zm.get(z, z) for z in side}), lim) for nm, side, lim in boundaries]
    n = pypsa.Network()
    n.set_snapshots(pd.RangeIndex(S))
    for _, b in buses.iterrows():
        n.add("Bus", b["name"], x=b.x, y=b.y, carrier="AC")
    for _, l in links.iterrows():
        if l.p_nom > 0:
            pu = link_pu[l["name"]].values if link_pu is not None else 1.0
            n.add("Link", l["name"], bus0=l.bus0, bus1=l.bus1, p_nom=l.p_nom, p_max_pu=pu, p_min_pu=-pu,
                  efficiency=1.0)
    for z, s in share.items():
        inj = injection[z].values if injection is not None and z in injection else 0.0
        if s > 0 or np.any(inj != 0):
            n.add("Load", f"load_{z}", bus=z, p_set=demand_h * s - inj)
            n.add("Generator", f"shed_{z}", bus=z, p_nom=1e5, marginal_cost=6000.0)
    if boundaries:      # a fixed injection behind a tight boundary could leave no solution: spill it, at a cost
        for z in buses["name"]:
            n.add("Generator", f"spill_{z}", bus=z, p_nom=1e5, p_min_pu=-1.0, p_max_pu=0.0, marginal_cost=-6000.0)
    pmap = {p.pid: p for p in plants}
    head = np.clip(avail - schedule, 0.0, None)
    # Plants in one zone with the same bid and the same offer in every hour are one generator to the
    # LP: they are merged, and the group's redispatch is shared among them in proportion to what each
    # has to give (its schedule for turn-down, its headroom for turn-up). The result is the same and
    # the LP has a few hundred generators instead of thousands.
    groups = {}
    for j, b in enumerate(blocks):
        p = pmap.get(b.key)
        if p is None:
            continue
        key = (zm.get(p.zone, p.zone), np.round(bids[:, j], 4).tobytes(), np.round(offers[:, j], 4).tobytes())
        groups.setdefault(key, []).append(j)
    names = []
    for g, ((zone, _, _), idx) in enumerate(groups.items()):
        j0 = idx[0]
        for tag, cap, cost in (("s", schedule[:, idx].sum(axis=1), bids[:, j0]), ("h", head[:, idx].sum(axis=1), offers[:, j0])):
            if cap.max() <= 1e-6:
                continue
            n.add("Generator", f"{tag}{g}", bus=zone, p_nom=float(cap.max()),
                  p_max_pu=cap / cap.max(), marginal_cost=cost)
            names.append((f"{tag}{g}", tag, idx, cap))
    ic_names = []
    for k, entry in enumerate(ic_flex or []):
        zone, ucap, ucost, dcap, dcost = entry[:5]
        # optional settlement prices (entry[5:7]): the LP ranks the trade at ucost / dcost (e.g. behind every BM
        # action, as NESO's last resort) while NESO pays the trade's own price
        uset, dset = (entry[5], entry[6]) if len(entry) >= 7 else (ucost, dcost)
        z = zm.get(zone, zone) if zone_map else zone
        if z not in set(buses["name"]) and z not in n.buses.index:
            continue
        ucap, dcap = np.clip(np.asarray(ucap, float), 0, None), np.clip(np.asarray(dcap, float), 0, None)
        if ucap.max() > 1e-6:
            n.add("Generator", f"icu{k}", bus=z, p_nom=float(ucap.max()), p_max_pu=ucap / ucap.max(),
                  marginal_cost=np.asarray(ucost, float))
            ic_names.append((f"icu{k}", "u", np.asarray(uset, float)))
        if dcap.max() > 1e-6:
            n.add("Generator", f"icd{k}", bus=z, p_nom=float(dcap.max()), p_min_pu=-dcap / dcap.max(), p_max_pu=0.0,
                  marginal_cost=np.asarray(dcost, float))
            ic_names.append((f"icd{k}", "d", np.asarray(dset, float)))

    st_names = []
    st_energy = {}
    for k, entry in enumerate(store_flex or []):
        zone, tech, ucap, ucost, dcap, dcost = entry[:6]
        if len(entry) >= 8:
            st_energy[k] = (float(entry[6]), float(entry[7]), bool(entry[8]) if len(entry) >= 9 else False)
        z = zm.get(zone, zone) if zone_map else zone
        if z not in set(buses["name"]) and z not in n.buses.index:
            continue
        ucap, dcap = np.clip(np.asarray(ucap, float), 0, None), np.clip(np.asarray(dcap, float), 0, None)
        if ucap.max() > 1e-6:
            n.add("Generator", f"stu{k}", bus=z, p_nom=float(ucap.max()), p_max_pu=ucap / ucap.max(),
                  marginal_cost=np.asarray(ucost, float))
            st_names.append((f"stu{k}", tech, "u", np.asarray(ucost, float)))
        if dcap.max() > 1e-6:
            n.add("Generator", f"std{k}", bus=z, p_nom=float(dcap.max()), p_min_pu=-dcap / dcap.max(), p_max_pu=0.0,
                  marginal_cost=np.asarray(dcost, float))
            st_names.append((f"std{k}", tech, "d", np.asarray(dcost, float)))

    def boundary_limits(n_, _snapshots):
        if not boundaries:
            return
        import xarray as xr
        m = n_.model
        lp = m["Link-p"]
        for name, north, limit in boundaries:
            north = set(north)
            sign = {}
            for ln, l in n_.links.iterrows():
                a, b = l.bus0 in north, l.bus1 in north
                if a != b:
                    sign[ln] = 1.0 if a else -1.0          # p > 0 flows bus0 -> bus1
            if not sign:
                continue
            coef = xr.DataArray(list(sign.values()), coords={"name": list(sign)}, dims="name")
            flow = (lp.sel(name=list(sign)) * coef).sum("name")
            rhs = xr.DataArray(np.asarray(limit, dtype=float), coords={"snapshot": n_.snapshots}, dims="snapshot")
            m.add_constraints(flow <= rhs, name=f"Boundary-{name}")

    def storage_limits(n_):
        if not st_energy:
            return
        m = n_.model
        gp = m["Generator-p"]
        snaps = list(n_.snapshots)
        for k, (energy, se, charge_only) in st_energy.items():
            expr = None                                   # energy into storage, MWh per hour, versus its schedule
            if f"stu{k}" in n_.generators.index:
                expr = gp.sel(name=f"stu{k}") * (-1.0 / se)
            if f"std{k}" in n_.generators.index:
                t = gp.sel(name=f"std{k}") * (-se)
                expr = t if expr is None else expr + t
            if expr is None:
                continue
            if charge_only:       # charged more only: the energy goes back through the market later, at most
                for d0 in range(0, len(snaps), 24):       # half the energy capacity each day
                    m.add_constraints(expr.sel(snapshot=snaps[d0:d0 + 24]).sum() <= 0.5 * energy,
                                      name=f"StoreChg-{k}-{d0}")
                continue
            for d0 in range(0, len(snaps), 24):
                m.add_constraints(expr.sel(snapshot=snaps[d0:d0 + 24]).sum() == 0, name=f"StoreDay-{k}-{d0}")
            cum = expr.cumsum("snapshot")                 # days net to zero, so the running sum restarts each day
            m.add_constraints(cum <= 0.5 * energy, name=f"StoreHi-{k}")
            m.add_constraints(cum >= -0.5 * energy, name=f"StoreLo-{k}")

    def extra(n_, snapshots_):
        boundary_limits(n_, snapshots_)
        storage_limits(n_)

    status, cond = n.optimize(solver_name="highs", solver_options={"output_flag": False}, progress=False,
                              include_objective_constant=False, extra_functionality=extra)
    if status != "ok":
        raise RuntimeError(f"redispatch failed: {status} {cond}")
    gen = n.generators_t.p
    up, down = np.zeros_like(schedule), np.zeros_like(schedule)
    cost_h = np.zeros(S)
    for name, tag, idx, cap in names:
        g = gen[name].values
        safe = np.where(cap > 1e-9, cap, 1.0)
        if tag == "s":
            d = cap - g                                              # the group's turn-down
            down[:, idx] = schedule[:, idx] * (d / safe)[:, None]
            cost_h -= bids[:, idx[0]] * d
        else:
            up[:, idx] = head[:, idx] * (g / safe)[:, None]
            cost_h += offers[:, idx[0]] * g
    ic_up, ic_down = np.zeros(S), np.zeros(S)
    ic_g = {}
    for name, side, c in ic_names:
        g = gen[name].values
        ic_g[name] = g
        if side == "u":
            ic_up += g
        else:
            ic_down += -g
        cost_h += c * g              # counter-trades: imports bought at the up price, exports sold at the down price
    st_up, st_down = {}, {}
    for name, tech, side, c in st_names:
        g = gen[name].values
        if side == "u":
            st_up[tech] = st_up.get(tech, 0.0) + g
        else:
            st_down[tech] = st_down.get(tech, 0.0) - g
        cost_h += c * g              # storage: discharge bought at its offer, charging sold at its bid
    # Load the network cannot serve (shed at 6000 GBP/MWh in the LP) is reported separately and
    # left out of the redispatch cost: in the BM it would be resolved by actions this stage holds
    # fixed (interconnector counter-trades, storage), not by paying VoLL.
    shed = gen[[c for c in gen.columns if c.startswith("shed_")]].sum(axis=1).values
    spill = -gen[[c for c in gen.columns if c.startswith("spill_")]].sum(axis=1).values if boundaries else np.zeros(S)
    zp = n.buses_t.marginal_price
    if zone_map:                        # each original zone gets its group's price
        zp = pd.DataFrame({z: zp[g].values for z, g in zm.items() if g in zp.columns}, index=zp.index)
    return {"cost_h": cost_h, "up": up, "down": down, "shed": shed, "spill": spill,
            "zonal_price": zp, "flows": n.links_t.p0, "ic_up": ic_up, "ic_down": ic_down,
            "st_up": st_up, "st_down": st_down, "ic_g": ic_g}
