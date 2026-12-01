"""Network-stage study (README Phase A): which zones and boundaries capture GB thermal constraint costs.

    python scripts/study_boundaries.py sides 2025      # step 1: which of the model's zones lie on each
                                                      # side of each NESO constraint group
    python scripts/study_boundaries.py configs 2025    # step 2: redispatch the year under nested sets of
                                                      # NESO boundaries, against NESO's thermal costs
Step 1 runs the year's market (back-cast settings, no network stage) and, for each NESO day-ahead
constraint group, compares NESO's hourly flow across it with the model's hourly surplus
(generation + interconnector injection - demand) of each candidate set of zones on its export side,
capped at NESO's limit. The set with the smallest root-mean-square difference is taken as the
group's export side (correlation alone cannot tell the sets apart: every zone's surplus moves with
GB-wide wind). Writes
results/study_boundaries_sides_<year>.csv.
"""
from __future__ import annotations

import sys
import warnings
import logging
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ukabm import GBMarketModel, get_scenario  # noqa: E402
from ukabm.data import PyPSAGBData  # noqa: E402

warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)

# NESO groups renamed during the period: one series each
ALIASES = {"SSE_SP2": "SSE_SP", "SSHARN3": "SSHARN", "SEIMPPR33": "SEIMPPR23"}
# candidate export sides: nested north-to-south along the model's zones, plus single and southern sets
SCOT_N = ["Z1_1", "Z1_2", "Z1_3", "Z1_4"]
CHAIN = [SCOT_N, ["Z2"], ["Z3", "Z4"], ["Z5"], ["Z6"], ["Z7"], ["Z8", "Z9"], ["Z10", "Z11"]]


def candidates(zones):
    out, acc = {}, []
    for step in CHAIN:
        acc = acc + step
        out["north of " + "+".join(step)] = list(acc)
    acc = []
    for z in ["Z1_3", "Z1_4", "Z1_1", "Z1_2", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "Z8", "Z9", "Z12", "Z13", "Z17"]:
        out["only " + z] = [z]                      # local export areas (e.g. Galloway, North Wales)
    for z in (["Z6", "Z7"], ["Z7", "Z8"], ["Z7", "Z9"], ["Z8", "Z9"], ["Z9", "Z13"], ["Z10", "Z12"]):
        out["only " + "+".join(z)] = z
    for s in (["Z14"], ["Z14", "Z15"], ["Z14", "Z15", "Z16"], ["Z15", "Z16"]):   # import areas, sign flipped
        out["import " + "+".join(s)] = [f"-{z}" for z in s]
    return {k: v for k, v in out.items() if all(z.lstrip("-") in zones for z in v)}


def market(year):
    sc = get_scenario("baseline")
    sc.setdefault("policy", {})["history_basis"] = "nominal"
    sc.setdefault("fuels", {})["history_basis"] = "nominal"
    m = GBMarketModel(sc, data=PyPSAGBData(profile_year=year), start=year, end=year, seed=42, network_every=0)
    cap = {}
    orig = m.run_market

    def rm(y, plants, **kw):
        r = orig(y, plants, **kw)
        if not kw.get("expected") and kw.get("record", True):
            cap["res"], cap["plants"] = r, plants
        return r
    m.run_market = rm
    m.run()
    return m, cap["res"], cap["plants"]


def zonal_surplus(m, res, plants, year):
    """Hourly surplus by zone (MW): plant output + interconnector injection - demand share."""
    H = m.H
    zones = list(m.data.buses["name"])
    pmap = {p.pid: p for p in plants}
    gen = pd.DataFrame(0.0, index=range(H), columns=zones)
    for j, b in enumerate(res["blocks"]):
        p = pmap.get(b.key)
        if p is not None and p.zone in gen.columns:
            gen[p.zone] += res["disp"][:, j]
    inj = m.interconnector_injection(year, res, np.arange(H))
    inj = inj.reindex(columns=zones).fillna(0.0) if inj is not None else 0.0
    dem = np.asarray(res["demand"] - res["export"])[:, None] * m.data.zone_demand_share.reindex(zones).fillna(0.0).values[None, :]
    return gen + np.asarray(inj) - dem


def sides(year):
    m, res, plants = market(year)
    sur = zonal_surplus(m, res, plants, year)
    t0 = pd.Timestamp(f"{year}-01-01")
    sur.index = t0 + pd.to_timedelta(np.arange(len(sur)), unit="h")
    neso = pd.read_csv(ROOT / "data" / "outturn" / "neso_da_constraint_limits.csv", parse_dates=["hour"], index_col="hour")
    neso = neso[neso.index.year == year]
    groups = sorted({c.rsplit("_", 1)[0] for c in neso.columns})
    rows = []
    cand = candidates(sur.columns)
    for g in groups:
        f = neso[f"{g}_flow"].astype(float)
        lim = neso[f"{g}_limit"].astype(float)
        if f.notna().sum() < 500:
            continue
        common = f.dropna().index.intersection(sur.index)
        best = []
        for name, zs in cand.items():
            s = sum(sur.loc[common, z.lstrip("-")] * (-1 if z.startswith("-") else 1) for z in zs)
            s_cap = np.minimum(s, lim.loc[common])          # NESO's flow cannot exceed its limit
            rmse = float(np.sqrt(((f.loc[common] - s_cap) ** 2).mean()))
            r = float(np.corrcoef(f.loc[common], s_cap)[0, 1])
            best.append((rmse, name, float(s.mean()), r))
        best.sort()
        rmse, name, smean, r = best[0]
        rows.append(dict(group=ALIASES.get(g, g), series=g, hours=len(common), best_side=name, rmse=round(rmse),
                         corr=round(r, 3), second=best[1][1], rmse2=round(best[1][0]),
                         neso_flow_mean=round(float(f.loc[common].mean())), model_surplus_mean=round(smean),
                         limit_mean=round(float(lim.loc[common].mean())),
                         at_limit=round(float((f.loc[common] >= 0.97 * lim.loc[common]).mean()), 3)))
    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "results" / f"study_boundaries_sides_{year}.csv", index=False)
    print(out.to_string())


# ------------------------------------------------------------------ step 2: redispatch configurations
SC = ["Z1_1", "Z1_2", "Z1_3", "Z1_4"]
SCOT = SC + ["Z2", "Z3", "Z4", "Z5", "Z6"]
# export side of each NESO group, from the ETYS boundary it corresponds to (B2, B4, B6, B7, B8; SE import)
SIDES = {"NKILGRMO": SC + ["Z2"], "SSE_SP2": SC + ["Z2", "Z3", "Z4"], "SSEN_S": SC + ["Z2", "Z3", "Z4"],
         "SCOTEX": SCOT, "HARSPNBLY": SCOT + ["Z7"], "SSHARN3": SCOT + ["Z7"],
         "FLOWSTH": SCOT + ["Z7", "Z8", "Z9"], "SEIMPPR23": "SE"}
SE = ["Z14", "Z15"]
CONFIGS = {
    "current links, all hours": [],
    "Scotland (B2, B4, B6) at NESO limits": ["NKILGRMO", "SSE_SP2", "SCOTEX"],
    "+ northern England (B7)": ["NKILGRMO", "SSE_SP2", "SCOTEX", "HARSPNBLY", "SSHARN3"],
    "+ northern England, Z9 north of SSHARN3": ["NKILGRMO", "SSE_SP2", "SCOTEX", "HARSPNBLY", "SSHARN3+Z9"],
    "+ FLOWSTH, SE import": ["NKILGRMO", "SSE_SP2", "SCOTEX", "HARSPNBLY", "SSHARN3", "FLOWSTH", "SEIMPPR23"],
    "+ SSEN_S": ["NKILGRMO", "SSE_SP2", "SSEN_S", "SCOTEX", "HARSPNBLY", "SSHARN3"],
    # minimal networks: every other link unconstrained (copperplate except the named boundaries)
    "only B6 (2 zones)": ["SCOTEX", "*only"],
    "only B4 + B6 (3 zones)": ["SSE_SP2", "SCOTEX", "*only"],
    "only B2 + B4 + B6 (4 zones)": ["NKILGRMO", "SSE_SP2", "SCOTEX", "*only"],
    "only B2 + B4 + SSEN_S + B6": ["NKILGRMO", "SSE_SP2", "SSEN_S", "SCOTEX", "*only"],
    "copperplate": ["*only"],
}


def _boundary(g, neso, idx, zones):
    base = g.split("+")[0]
    side = SIDES[base]
    if side == "SE":                       # import into the South East: export side is everything else
        side = [z for z in zones if z not in SE]
    side = list(side) + (["Z9"] if g.endswith("+Z9") else [])
    lim = neso[f"{base}_limit"].astype(float).reindex(idx)
    return base if not g.endswith("+Z9") else g, side, lim.fillna(1e6).values


def configs(year, only=None):
    only_labels = only
    from ukabm import network as netmod
    m, res, plants = market(year)
    H = m.H
    idx = pd.Timestamp(f"{year}-01-01") + pd.to_timedelta(np.arange(H), unit="h")
    neso = pd.read_csv(ROOT / "data" / "outturn" / "neso_da_constraint_limits.csv", parse_dates=["hour"], index_col="hour")
    cols = [j for j, b in enumerate(res["blocks"]) if b.key > 0]
    blocks = [res["blocks"][j] for j in cols]
    pmap = {p.pid: p for p in plants}
    bc = lambda v: np.broadcast_to(v, (H,))
    zones = list(m.data.buses["name"])
    links = m.data.links_for_year(year)
    target = pd.read_csv(ROOT / "data" / "outturn" / "neso_thermal_constraints.csv", index_col="year").loc[year]
    rows = []
    for label, groups in CONFIGS.items():
        if only_labels and label not in only_labels:
            continue
        only = "*only" in groups
        bnds = [_boundary(g, neso, idx, zones) for g in groups if g != "*only"]
        cross = set()
        for _, side, _ in bnds:
            s = set(side)
            cross |= {l["name"] for _, l in links.iterrows() if (l.bus0 in s) != (l.bus1 in s)}
        cost = down_t = vre_down = shed = 0.0
        bind = {b[0]: 0 for b in bnds}
        for mo in range(12):
            hrs = np.flatnonzero(idx.month == mo + 1)
            sched = res["disp"][np.ix_(hrs, cols)]
            avail = np.stack([bc(b.avail)[hrs] for b in blocks], 1)
            offers = np.stack([bc(b.price)[hrs] for b in blocks], 1)
            bids = m.bm_bids(plants, blocks, res["price"][hrs], year)
            offers = np.maximum(offers, bids)
            lpu = m.data.link_availability(year, links, hrs)
            lk = links.copy()
            for name in (set(lk.name) if only else cross):   # NESO's limit holds the boundary; links at
                lpu[name] = 1.0                                 # physical capacity (or unconstrained)
                lk.loc[lk.name == name, "p_nom"] = lk.loc[lk.name == name, "p_nom"] * (20.0 if only else 1 / 0.6)
            inj = m.interconnector_injection(year, res, hrs)
            b_mo = [(n_, side, lim[hrs]) for n_, side, lim in bnds]
            out = netmod.redispatch(m.data, plants, blocks, (res["demand"] - res["export"])[hrs], sched, avail,
                                    offers, bids, lk, lpu, injection=inj, boundaries=b_mo)
            cost += float(out["cost_h"].sum())
            down_t += float(out["down"].sum())
            vre_down += float(sum(out["down"][:, j].sum() for j, b in enumerate(blocks)
                                  if pmap[b.key].tech in ("wind_onshore", "wind_offshore", "solar")))
            shed += float(out["shed"].sum())
            fl = out["flows"]
            for n_, side, lim in b_mo:
                s = set(side)
                f = sum(fl[c] * (1 if lk.set_index("name").loc[c, "bus0"] in s else -1)
                        for c in fl.columns if (lk.set_index("name").loc[c, "bus0"] in s) != (lk.set_index("name").loc[c, "bus1"] in s))
                bind[n_] += int((np.asarray(f) >= 0.97 * lim).sum())
        row = dict(config=label, cost_bn=round(cost / 1e9, 3), turn_down_twh=round(down_t / 1e6, 2),
                   vre_turn_down_twh=round(vre_down / 1e6, 2), shed_gwh=round(shed / 1e3, 1),
                   neso_cost_bn=round(float(target.thermal_cost_bn), 3), neso_volume_twh=round(float(target.thermal_volume_twh), 2))
        row.update({f"bind_{k}": round(v / H, 3) for k, v in bind.items()})
        rows.append(row)
        print(row, flush=True)
    out = pd.DataFrame(rows)
    f = ROOT / "results" / f"study_boundaries_configs_{year}.csv"
    if only_labels and f.exists():                 # add to the earlier configurations
        out = pd.concat([pd.read_csv(f)[lambda d: ~d.config.isin(out.config)], out], ignore_index=True)
    out.to_csv(f, index=False)
    print(out.to_string())


# ------------------------------------------------------------------ step 3: future years
# ETYS boundaries as cuts of the 20-zone network (export side); limits from the links crossing them
ETYS = {"B2": SC + ["Z2"], "B4": SC + ["Z2", "Z3", "Z4"], "B5": SC + ["Z2", "Z3", "Z4", "Z5"], "B6": SCOT,
        "B7": SCOT + ["Z7"], "B8": SCOT + ["Z7", "Z8", "Z9"], "EC5": ["Z12"], "B9": SCOT + ["Z7", "Z8", "Z9", "Z10", "Z11"],
        "SC1": "SE"}
FUTURE = {"full 20 zones": None,
          "B2+B4+B6 (4 zones)": ["B2", "B4", "B6"],
          "+ B7": ["B2", "B4", "B6", "B7"],
          "+ B7 + B8": ["B2", "B4", "B6", "B7", "B8"],
          "+ B7 + B8 + EC5": ["B2", "B4", "B6", "B7", "B8", "EC5"],
          "+ B5 + B7 + B8 + EC5": ["B2", "B4", "B5", "B6", "B7", "B8", "EC5"],
          "B2+B4+B5+B6+B7 (6 zones)": ["B2", "B4", "B5", "B6", "B7"],
          "Scottish links exact, England copperplate": "scot",
          "English links exact, Scotland copperplate": "eng"}


def future(years, only=None):
    """Redispatch the baseline agents' fleet in future years: the full 20-zone network against networks
    reduced to a few ETYS boundaries (every other link unconstrained; each boundary limited to the
    available capacity of the links crossing it). Samples one week a month (the redispatch is per hour)."""
    from ukabm import network as netmod
    from ukabm.scenarios import LADDER, with_ideal
    full, ideal = LADDER[-1]
    sc = with_ideal(get_scenario("baseline"), ideal)
    m = GBMarketModel(sc, seed=1, start=2025, end=max(years), network_every=0)
    keep = {}
    orig = m.run_market

    def rm(y, plants, **kw):
        r = orig(y, plants, **kw)
        if y in years and not kw.get("expected") and kw.get("record", True):
            keep[y] = (r, plants)
        return r
    m.run_market = rm
    m.run()
    rows = []
    zones = list(m.data.buses["name"])
    for y in years:
        res, plants = keep[y]
        H = m.H
        cols = [j for j, b in enumerate(res["blocks"]) if b.key > 0]
        blocks = [res["blocks"][j] for j in cols]
        bc = lambda v: np.broadcast_to(v, (H,))
        links = m.data.links_for_year(y)
        hrs_all = np.concatenate([np.arange(d * 24, d * 24 + 168) for d in range(0, 365 - 7, 30)])[:12 * 168]
        hrs_all = hrs_all[hrs_all < H]
        for label, groups in FUTURE.items():
            if only and label not in only:
                continue
            cost = down = 0.0
            link_stats = {}
            for k in range(0, len(hrs_all), 168):
                hrs = hrs_all[k:k + 168]
                sched = res["disp"][np.ix_(hrs, cols)]
                avail = np.stack([bc(b.avail)[hrs] for b in blocks], 1)
                offers = np.stack([bc(b.price)[hrs] for b in blocks], 1)
                bids = m.bm_bids(plants, blocks, res["price"][hrs], y)
                offers = np.maximum(offers, bids)
                lpu = m.data.link_availability(y, links, hrs)
                lk = links.copy()
                bnds = []
                if isinstance(groups, str):        # keep one half of the network exact, relax the other
                    scot = set(SCOT)
                    for _, l in lk.iterrows():
                        inside = (l.bus0 in scot or l.bus1 in scot) if groups == "scot" else not (l.bus0 in scot and l.bus1 in scot)
                        if not inside:
                            lpu[l["name"]] = 1.0
                            lk.loc[lk.name == l["name"], "p_nom"] = l.p_nom * 20.0
                elif groups is not None:
                    for g in groups:
                        side = ETYS[g] if ETYS[g] != "SE" else [z for z in zones if z not in ("Z14", "Z15")]
                        s = set(side)
                        cr = [l["name"] for _, l in lk.iterrows() if (l.bus0 in s) != (l.bus1 in s) and l.p_nom > 0]
                        lim = sum(lk.set_index("name").loc[c, "p_nom"] * np.asarray(lpu[c]) for c in cr)
                        bnds.append((g, side, np.asarray(lim, dtype=float)))
                    for name in lk.name:
                        lpu[name] = 1.0
                    lk["p_nom"] = lk["p_nom"] * 20.0
                inj = m.interconnector_injection(y, res, hrs)
                out = netmod.redispatch(m.data, plants, blocks, (res["demand"] - res["export"])[hrs], sched, avail,
                                        offers, bids, lk, lpu, injection=inj, boundaries=bnds or None)
                cost += float(out["cost_h"].sum())
                down += float(out["down"].sum())
                if groups is None:                 # full network: which links bind, and their congestion rent
                    zp = out["zonal_price"]
                    li = lk.set_index("name")
                    for c in out["flows"].columns:
                        f = out["flows"][c].values
                        cap_h = li.loc[c, "p_nom"] * np.asarray(lpu[c])
                        rent = np.abs(f * (zp[li.loc[c, "bus1"]].values - zp[li.loc[c, "bus0"]].values))
                        st = link_stats.setdefault(c, [0, 0.0, li.loc[c, "bus0"], li.loc[c, "bus1"]])
                        st[0] += int((np.abs(f) >= 0.97 * cap_h).sum())
                        st[1] += float(rent.sum())
            scale = H / len(hrs_all)
            if link_stats:
                ls = pd.DataFrame([dict(year=y, link=c, bus0=v[2], bus1=v[3], at_limit=round(v[0] / len(hrs_all), 3),
                                        rent_bn=round(v[1] * scale / 1e9, 3)) for c, v in link_stats.items()])
                ls = ls.sort_values("rent_bn", ascending=False)
                f2 = ROOT / "results" / "study_boundaries_links.csv"
                old = pd.read_csv(f2) if f2.exists() else pd.DataFrame()
                pd.concat([old[old.year != y] if len(old) else old, ls], ignore_index=True).to_csv(f2, index=False)
                print(ls.head(12).to_string(), flush=True)
            row = dict(year=y, config=label, cost_bn=round(cost * scale / 1e9, 3), turn_down_twh=round(down * scale / 1e6, 2))
            rows.append(row)
            print(row, flush=True)
    out = pd.DataFrame(rows)
    f = ROOT / "results" / "study_boundaries_future.csv"
    if only and f.exists():
        old = pd.read_csv(f)
        out = pd.concat([old[~(old.config.isin(out.config) & old.year.isin(out.year))], out], ignore_index=True)
    out.to_csv(f, index=False)
    print(out.to_string())


# ------------------------------------------------------------------ step 4: pricing of balancing actions
THERMAL = ("ccgt", "ocgt", "biomass", "gas_ccs", "coal", "h2_turbine")
PRICING = {
    "model conventions": {},
    "CfD bid = whole strike": {"cfd_strike": True},
    "+ thermal offers +10 %": {"cfd_strike": True, "offer_markup": 0.10},
    "+ thermal bids return 90 % of fuel": {"cfd_strike": True, "offer_markup": 0.10, "bid_discount": 0.10},
}


def pricing(year, groups=("NKILGRMO", "SSE_SP2", "SSEN_S", "SCOTEX", "HARSPNBLY", "SSHARN3")):
    """Redispatch the year (NESO limits on the given groups) under balancing price conventions taken
    from PyPSA-GB (scripts/market/cfd_bm_bids.py, market_utils._compute_component_prices;
    config/defaults/base/market/balancing.yaml): CfD units bid their whole strike to be turned down (2024
    BM acceptances on CfD wind averaged GBP 64.6/MWh, near strike); thermal offers at cost x 1.10 and bids
    returning 90 % of the fuel saved."""
    from ukabm import network as netmod
    m, res, plants = market(year)
    H = m.H
    idx = pd.Timestamp(f"{year}-01-01") + pd.to_timedelta(np.arange(H), unit="h")
    neso = pd.read_csv(ROOT / "data" / "outturn" / "neso_da_constraint_limits.csv", parse_dates=["hour"], index_col="hour")
    cols = [j for j, b in enumerate(res["blocks"]) if b.key > 0]
    blocks = [res["blocks"][j] for j in cols]
    pmap = {p.pid: p for p in plants}
    tech = np.array([pmap[b.key].tech for b in blocks])
    is_cfd = np.array([pmap[b.key].scheme(year) == "cfd" and pmap[b.key].tech in ("wind_onshore", "wind_offshore", "solar")
                       for b in blocks])
    strike = np.array([float(pmap[b.key].strike or 0.0) for b in blocks])
    bc = lambda v: np.broadcast_to(v, (H,))
    zones = list(m.data.buses["name"])
    links = m.data.links_for_year(year)
    bnds = [_boundary(g, neso, idx, zones) for g in groups]
    cross = set()
    for _, side, _ in bnds:
        s = set(side)
        cross |= {l["name"] for _, l in links.iterrows() if (l.bus0 in s) != (l.bus1 in s)}
    target = pd.read_csv(ROOT / "data" / "outturn" / "neso_thermal_constraints.csv", index_col="year").loc[year]
    rows = []
    th = np.isin(tech, THERMAL)
    for label, opt in PRICING.items():
        cost = down = 0.0
        for mo in range(12):
            hrs = np.flatnonzero(idx.month == mo + 1)
            sched = res["disp"][np.ix_(hrs, cols)]
            avail = np.stack([bc(b.avail)[hrs] for b in blocks], 1)
            offers = np.stack([bc(b.price)[hrs] for b in blocks], 1)
            bids = m.bm_bids(plants, blocks, res["price"][hrs], year)
            if opt.get("cfd_strike"):          # paid the whole strike per MWh turned down, while the contract pays
                pr = np.asarray(res["price"][hrs])[:, None]
                bids[:, is_cfd] = np.where(pr >= 0, -strike[None, is_cfd], 0.0)
            if opt.get("offer_markup"):
                offers[:, th] = offers[:, th] * (1 + opt["offer_markup"])
            if opt.get("bid_discount"):
                bids[:, th] = bids[:, th] * (1 - opt["bid_discount"])
            offers = np.maximum(offers, bids)
            lpu = m.data.link_availability(year, links, hrs)
            lk = links.copy()
            for name in cross:
                lpu[name] = 1.0
                lk.loc[lk.name == name, "p_nom"] = lk.loc[lk.name == name, "p_nom"] / 0.6
            inj = m.interconnector_injection(year, res, hrs)
            out = netmod.redispatch(m.data, plants, blocks, (res["demand"] - res["export"])[hrs], sched, avail,
                                    offers, bids, lk, lpu, injection=inj,
                                    boundaries=[(n_, side, lim[hrs]) for n_, side, lim in bnds])
            cost += float(out["cost_h"].sum())
            down += float(out["down"].sum())
        row = dict(pricing=label, cost_bn=round(cost / 1e9, 3), turn_down_twh=round(down / 1e6, 2),
                   neso_cost_bn=round(float(target.thermal_cost_bn), 3),
                   neso_cost_excl_premia_bn=1.29 if year == 2025 else None)
        rows.append(row)
        print(row, flush=True)
    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "results" / f"study_boundaries_pricing_{year}.csv", index=False)
    print(out.to_string())


# ------------------------------------------------------------------ step 5: ETYS boundary model
SCOT_B = {"B0", "B1a", "B2", "B4", "B5", "B6"}
ETYS_SETS = {
    "all mapped ETYS boundaries": None,
    "Scottish chain B2 B4 B6": ["B2", "B4", "B6"],
    "+ B0 B1a B5": ["B0", "B1a", "B2", "B4", "B5", "B6"],
    "+ B7a": ["B0", "B1a", "B2", "B4", "B5", "B6", "B7a"],
    "+ B8 B9": ["B0", "B1a", "B2", "B4", "B5", "B6", "B7a", "B8", "B9"],
    "+ south (SC1 SC1.5 SC3 SW1 B13 B14 LE1)": ["B0", "B1a", "B2", "B4", "B5", "B6", "B7a", "B8", "B9",
                                                 "SC1", "SC1.5", "SC3", "SW1", "B13", "B14", "LE1"],
    "B2 B4 B6 B9 (5 zones)": ["B2", "B4", "B6", "B9"],
    "B2 B4 B5 B6 B9 (6 zones)": ["B2", "B4", "B5", "B6", "B9"],
    "B2 B4 B5 B6 B8 B9 (7 zones)": ["B2", "B4", "B5", "B6", "B8", "B9"],
}


def etys(years, pathway="HT", only=None):
    """Boundary model on the agents' baseline fleet: every link unconstrained, each ETYS boundary (mapped
    to the zones by geometry, ukabm.boundaries) limited to its ETYS 2025 capability for the year and
    pathway x the monthly availability the model uses (Scottish or English & Welsh profile). Nested
    subsets against all mapped boundaries; one week a month."""
    from ukabm import network as netmod
    from ukabm.boundaries import cuts, capability
    from ukabm.data.pypsagb import AVAIL_SCOT, AVAIL_EW
    from ukabm.scenarios import LADDER, with_ideal
    full, ideal = LADDER[-1]
    sc = with_ideal(get_scenario("baseline"), ideal)
    m = GBMarketModel(sc, seed=1, start=2025, end=max(years), network_every=0)
    keep = {}
    orig = m.run_market

    def rm(y, plants, **kw):
        r = orig(y, plants, **kw)
        if y in years and not kw.get("expected") and kw.get("record", True):
            keep[y] = (r, plants)
        return r
    m.run_market = rm
    m.run()
    rows = []
    for y in years:
        res, plants = keep[y]
        H = m.H
        cols = [j for j, b in enumerate(res["blocks"]) if b.key > 0]
        blocks = [res["blocks"][j] for j in cols]
        bc = lambda v: np.broadcast_to(v, (H,))
        links = m.data.links_for_year(y)
        cmap = cuts(m.data.buses, links, m.data.zone_demand_share)
        mapped = [b for b in cmap if capability(b, y, pathway) is not None]
        hrs_all = np.concatenate([np.arange(d * 24, d * 24 + 168) for d in range(0, 365 - 7, 30)])[:12 * 168]
        hrs_all = hrs_all[hrs_all < H]
        month = (pd.Timestamp(f"{m.data.profile_year}-01-01")
                 + pd.to_timedelta(m.prof.doy.values[hrs_all] - 1, unit="D")).month.values - 1
        for label, sel in ETYS_SETS.items():
            if only and label not in only:
                continue
            sel = mapped if sel is None else [b for b in sel if b in mapped]
            cost = down = shed = 0.0
            bind = {b: 0 for b in sel}
            for k in range(0, len(hrs_all), 168):
                hrs = hrs_all[k:k + 168]
                mo = month[k:k + 168]
                sched = res["disp"][np.ix_(hrs, cols)]
                avail = np.stack([bc(b.avail)[hrs] for b in blocks], 1)
                offers = np.stack([bc(b.price)[hrs] for b in blocks], 1)
                bids = m.bm_bids(plants, blocks, res["price"][hrs], y)
                offers = np.maximum(offers, bids)
                lk = links.copy()
                lk["p_nom"] = np.where(lk["p_nom"] > 0, 1e5, 0.0)       # boundary model: links unconstrained
                lpu = pd.DataFrame({n_: np.ones(len(hrs)) for n_ in lk.name})
                bnds = []
                for b in sel:
                    prof = np.asarray(AVAIL_SCOT if b in SCOT_B else AVAIL_EW)[mo]
                    bnds.append((b, cmap[b]["export"], capability(b, y, pathway) * prof))
                inj = m.interconnector_injection(y, res, hrs)
                out = netmod.redispatch(m.data, plants, blocks, (res["demand"] - res["export"])[hrs], sched, avail,
                                        offers, bids, lk, lpu, injection=inj, boundaries=bnds)
                cost += float(out["cost_h"].sum())
                down += float(out["down"].sum())
                shed += float(out["shed"].sum()) + float(out["spill"].sum())
                fl = out["flows"]
                li = lk.set_index("name")
                for b, side, lim in bnds:
                    s = set(side)
                    f = sum(fl[c] * (1 if li.loc[c, "bus0"] in s else -1) for c in fl.columns
                            if (li.loc[c, "bus0"] in s) != (li.loc[c, "bus1"] in s))
                    bind[b] += int((np.asarray(f) >= 0.97 * lim).sum())
            scale = H / len(hrs_all)
            row = dict(year=y, config=label, n_boundaries=len(sel), cost_bn=round(cost * scale / 1e9, 3),
                       turn_down_twh=round(down * scale / 1e6, 2), shed_gwh=round(shed * scale / 1e3, 1))
            row.update({f"bind_{b}": round(v / len(hrs_all), 2) for b, v in bind.items() if v > 0})
            rows.append(row)
            print(row, flush=True)
    out = pd.DataFrame(rows)
    f = ROOT / "results" / "study_boundaries_etys.csv"
    if only and f.exists():
        old = pd.read_csv(f)
        out = pd.concat([old[~(old.config.isin(out.config) & old.year.isin(out.year))], out], ignore_index=True)
    out.to_csv(f, index=False)
    print(out[["year", "config", "n_boundaries", "cost_bn", "turn_down_twh", "shed_gwh"]].to_string())


if __name__ == "__main__":
    step, year = sys.argv[1], int(sys.argv[2])
    if step == "configs":
        configs(year, only=sys.argv[3:] or None)
    elif step == "etys":
        etys([year] + [int(a) for a in sys.argv[3:] if a.isdigit()],
             only=[a for a in sys.argv[3:] if not a.isdigit()] or None)
    elif step == "pricing":
        pricing(year)
    elif step == "future":
        ys = [year] + [int(a) for a in sys.argv[3:] if a.isdigit()]
        future(ys, only=[a for a in sys.argv[3:] if not a.isdigit()] or None)
    else:
        {"sides": sides}[step](year)
