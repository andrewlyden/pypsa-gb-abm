"""Future-years scorecard: the short-run markets of a model run to 2050 against published projections, and the checks
that must hold in any year (no free lunch between day-ahead and intraday, bounded imbalance spreads, forwards near the
expected spot price, costs that add up).

    python scripts/future_scorecard.py results/<annual results>.csv [--tag NAME]

The input is GBMarketModel.results() (a run in real 2024 money). Writes results/future_scorecard_<tag>.md: (1) the
model's day-ahead price, constraint cost, curtailment and price spread against data/external/gb_future_benchmarks.csv
converted to 2024 money (ONS CPI: real 2022 x 1.100, 2022/23 x 1.06, 2023 x 1.026, 2025 / 1.034; GDP-deflator 2024 as
2024); (2) the consistency checks by year.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TO_2024 = {"real 2022": 133.9 / 121.7, "2022/23 prices": 133.9 / 126.0, "real 2023": 133.9 / 130.5, "real 2024": 1.0,
           "real 2024 (GDP deflator)": 1.0, "real 2025": 133.9 / 138.4, "real 2025 (as plotted)": 133.9 / 138.4}


def benchmarks(res: pd.DataFrame) -> pd.DataFrame:
    b = pd.read_csv(ROOT / "data" / "external" / "gb_future_benchmarks.csv")
    b = b[pd.to_numeric(b["value"], errors="coerce").notna()].copy()
    b["value"] = b["value"].astype(float)
    b["year"] = pd.to_numeric(b["year"], errors="coerce")
    rows = []
    model = {
        ("wholesale_price", "GBP/MWh"): lambda r: r["price_mean"],
        ("constraint_cost", "GBP bn/yr"): lambda r: r.get("constraint_cost_bn", np.nan),
        ("curtailment", "TWh/yr"): lambda r: r.get("curtailment_twh", np.nan),
        ("balancing_cost_total", "GBP bn/yr"): lambda r: r["bsuos_gbp_mwh"] * r["demand_twh"] / 1e3,
    }
    for _, x in b.iterrows():
        key = (x["metric"], x["unit"])
        if key not in model or x["year"] not in res.index:
            continue
        f = TO_2024.get(str(x["price_base"]), np.nan) if "GBP" in x["unit"] else 1.0
        rows.append(dict(metric=x["metric"], year=int(x["year"]), publisher=str(x["publisher"])[:40],
                         scenario=str(x["scenario"])[:40], benchmark_2024=x["value"] * f,
                         model=float(model[key](res.loc[x["year"]]))))
    return pd.DataFrame(rows)


def consistency(res: pd.DataFrame) -> pd.DataFrame:
    g = lambda k: res[k] if k in res.columns else pd.Series(np.nan, index=res.index)
    t = pd.DataFrame(index=res.index)
    t["day-ahead mean"] = g("price_mean")
    t["intraday - day-ahead"] = g("intraday_price_mean") - g("price_mean")
    t["imbalance - intraday, short"] = g("imbalance_spread_id_short")
    t["imbalance - intraday, long"] = g("imbalance_spread_id_long")
    t["negative day-ahead hours"] = g("hours_negative")
    t["zero or negative hours, share"] = g("hours_zero_or_less") / 8760
    t["day-ahead p05"] = g("price_p05")
    t["day-ahead p95"] = g("price_p95")
    # the year-ahead forward set in year y for y+1 against the day-ahead mean that followed (outturn 2024-25: about +8 %)
    t["forward premium ex post (%)"] = (g("forward_price_next") / g("price_mean").shift(-1) - 1) * 100
    t["forward volume (TWh)"] = g("forward_volume_next_twh")
    t["PPA volume (TWh)"] = g("vol_ppa_twh")
    t["balancing cost (GBP bn)"] = g("bsuos_gbp_mwh") * g("demand_twh") / 1e3
    t["constraint cost (GBP bn)"] = g("constraint_cost_bn")
    t["reserve and response (GBP bn)"] = g("ancillary_payments_bn")
    t["inertia (GBP bn)"] = g("inertia_bm_pay_bn").fillna(0) + g("stability_payments_bn").fillna(0)
    t["energy balancing net (GBP bn)"] = g("bm_payments_bn")
    t["imbalance sd (GW)"] = g("imbalance_sd_gw")
    t["unserved (GWh)"] = g("unserved_gwh")
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--tag", default="current")
    a = ap.parse_args()
    res = pd.read_csv(a.results, index_col=0)
    if "year" in res.columns:
        res = res.set_index("year")
    res.index = res.index.astype(int)
    bm, cs = benchmarks(res), consistency(res)
    out = ROOT / "results" / f"future_scorecard_{a.tag}.md"
    with open(out, "w", encoding="utf-8") as f:
        f.write("## Against published projections (2024 money)\n\n")
        for (metric, year), grp in bm.groupby(["metric", "year"]):
            vals = ", ".join(f"{r.publisher.split()[0]} {r.benchmark_2024:.1f}" for r in grp.itertuples())
            f.write(f"* {metric} {year}: model {grp.model.iloc[0]:.2f}; published {vals}\n")
        f.write("\n## Consistency by year\n\n")
        sel = cs.loc[[y for y in cs.index if y % 5 == 0 or y == cs.index.min()]]
        f.write("| check | " + " | ".join(str(y) for y in sel.index) + " |\n|" + "---|" * (len(sel.index) + 1) + "\n")
        for c in sel.columns:
            f.write(f"| {c} | " + " | ".join("" if not np.isfinite(v) else f"{v:,.2f}" for v in sel[c]) + " |\n")
    print(open(out, encoding="utf-8").read())


if __name__ == "__main__":
    main()
