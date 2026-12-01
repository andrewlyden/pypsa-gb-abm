"""Who sets the GB system price, and at what level: Elexon system-price stacks (scripts/elexon_stack_sample.py)
joined to MID and the daily gas price. Usage: python scripts/elexon_stack_analysis.py RAWDIR. Prints, for offers and bids,
the fuel shares of energy actions (not SO-flagged, NIV-tagged volume) and of price setters (PAR volume > 0), their price
against MID, and CCGT offers against an SRMC estimate (docs/evidence.md, section 11)."""
import sys
RAW = sys.argv[1] if len(sys.argv) > 1 else 'stack_raw'
import json, glob, numpy as np, pandas as pd
bm = pd.DataFrame(json.load(open(f"{RAW}/bmunits.json")))
def cls(r):
    f = r["fuelType"] if isinstance(r["fuelType"], str) else None; n = f"{r['bmUnitName'] or ''} {r['leadPartyName'] or ''}".lower()
    if f in ("CCGT", "OCGT", "PS", "NPSHYD", "WIND", "BIOMASS", "NUCLEAR", "COAL"): return f
    if f and f.startswith("INT") or r["bmUnitType"] == "I": return "IC"
    if any(k in n for k in ("bess", "battery", "storage", "energy park", "zenobe", "harmony", "gresham", "field", "statkraft flex", "arenko", "pivot", "gridbeyond")): return "battery"
    if r["bmUnitType"] == "V": return "virtual"
    if f == "OTHER": return "other"
    return "unknown"
bm["cls"] = bm.apply(cls, axis=1)
fuel = dict(zip(bm.elexonBmUnit, bm.cls)); fuel.update(dict(zip(bm.nationalGridBmUnit, bm.cls)))
d = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f"{RAW}/stack_*.csv"))], ignore_index=True)
d["fuel"] = d["id"].map(fuel).fillna("unknown")
mid = pd.read_csv("data/outturn/mid_2025.csv"); mid = mid[mid.volume > 0]
d = d.merge(mid[["settlementDate", "settlementPeriod", "price"]].rename(columns={"price": "mid"}), on=["settlementDate", "settlementPeriod"], how="left")
sap = pd.read_csv("data/external/gas_sap_daily_2021_2025.csv").rename(columns={"date": "settlementDate", "gbp_mwh": "gas"})
d = d.merge(sap, on="settlementDate", how="left")
CARBON = 67.41
d["srmc_ccgt"] = (d.gas + 0.184 * CARBON) / 0.52 + 2.0
print("days", d.settlementDate.nunique(), "rows", len(d))
for side in ("offer", "bid"):
    x = d[(d.side == side)]
    e = x[(x.soFlag == False) & (x.nivAdjustedVolume.fillna(0).abs() > 0)]
    p = x[(x.parAdjustedVolume.fillna(0).abs() > 0)]
    print(f"\n== {side}s: energy actions (not SO-flagged, after NIV tagging) and price setters (PAR > 0)")
    vol = e.groupby("fuel").nivAdjustedVolume.apply(lambda s: s.abs().sum())
    print("energy-action volume share by fuel:", (vol / vol.sum()).round(3).sort_values(ascending=False).head(8).to_dict())
    ps = p.groupby(["settlementDate", "settlementPeriod"]).apply(lambda g: g.loc[g.parAdjustedVolume.abs().idxmax()]).reset_index(drop=True)
    print("price-setting periods:", len(ps), "| share by fuel:", ps.fuel.value_counts(normalize=True).round(3).head(8).to_dict())
    print("price-setter final price - MID, mean by fuel:", (ps.finalPrice - ps.mid).groupby(ps.fuel).mean().round(1).head(8).to_dict())
    print("price-setter SO-flagged share:", round(float(ps.soFlag.mean()), 3), "| STOR share:", round(float(ps.storProviderFlag.mean()), 3), "| repriced share:", round(float(ps.repricedIndicator.mean()), 3))
    print("mean final price of setter - MID:", round(float((ps.finalPrice - ps.mid).mean()), 1), "| median:", round(float((ps.finalPrice - ps.mid).median()), 1))
    c = e[e.fuel == "CCGT"]
    if len(c):
        w = c.nivAdjustedVolume.abs()
        print("CCGT energy actions: volume-weighted price / SRMC estimate:", round(float((c.finalPrice / c.srmc_ccgt * w).sum() / w.sum()), 3),
              "| price - MID:", round(float(((c.finalPrice - c.mid) * w).sum() / w.sum()), 1))
    for f in ("battery", "PS", "OCGT", "IC"):
        b = e[e.fuel == f]
        if len(b):
            w = b.nivAdjustedVolume.abs()
            print(f"  {f} energy actions: volume-weighted price - MID:", round(float(((b.finalPrice - b.mid) * w).sum() / w.sum()), 1))

print("\n== CCGT energy-action offers: distribution of price / SRMC estimate")
x = d[(d.side == "offer") & (d.fuel == "CCGT") & (d.soFlag == False) & (d.nivAdjustedVolume.fillna(0).abs() > 0)].copy()
x["r"] = x.finalPrice / x.srmc_ccgt
w = x.nivAdjustedVolume.abs()
qs = np.percentile(np.repeat(x.r.values, np.maximum((w.values / w.values.mean()).round().astype(int), 1)), [10, 25, 50, 75, 90])
print("volume-weighted quantiles of price/SRMC:", qs.round(2))
x["hour"] = (x.settlementPeriod - 1) // 2
print("by hour of day (median ratio):", x.groupby("hour").r.median().round(2).values)
u = x.groupby("id").apply(lambda g: pd.Series(dict(ratio=float(np.average(g.r, weights=g.nivAdjustedVolume.abs())), vol=float(g.nivAdjustedVolume.abs().sum()))))
print("by unit (top 12 by volume):"); print(u.sort_values("vol", ascending=False).head(12).round(2).to_string())
# tightness: per period offer-side energy volume (NIV proxy) quartile
per = x.groupby(["settlementDate", "settlementPeriod"]).agg(r=("r", "median")).join(
    d[(d.side == "offer") & (d.soFlag == False)].groupby(["settlementDate", "settlementPeriod"]).nivAdjustedVolume.apply(lambda s: s.abs().sum()).rename("niv"))
print("median ratio by energy-offer volume quartile:", per.groupby(pd.qcut(per.niv, 4, labels=False)).r.median().round(2).values)
