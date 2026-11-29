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
        if only and label not in only:
            continue
        bnds = [_boundary(g, neso, idx, zones) for g in groups]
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
            for name in cross:                 # NESO's limit holds the boundary; links at physical capacity
                lpu[name] = 1.0
                lk.loc[lk.name == name, "p_nom"] = lk.loc[lk.name == name, "p_nom"] / 0.6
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
    out.to_csv(ROOT / "results" / f"study_boundaries_configs_{year}.csv", index=False)
    print(out.to_string())


if __name__ == "__main__":
    step, year = sys.argv[1], int(sys.argv[2])
    {"sides": sides, "configs": configs}[step](year)
