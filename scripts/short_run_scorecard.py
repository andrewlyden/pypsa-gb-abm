"""Short-run scorecard: the model's day-ahead, intraday, imbalance, balancing, reserve and constraint markets against
GB outturn, on price, volume and cost, for back-cast years.

    python scripts/short_run_scorecard.py 2023 2024 2025 [--tag NAME] [--from results/short_run_NAME.csv]

Runs each year as a back-cast (money of the day, its own weather, seed 42, network stage every hour), saves the annual
records to results/short_run_<tag>.csv and each year's markets by hour to results/short_run_hourly_<tag>_<year>.csv.gz,
and writes results/short_run_scorecard_<tag>.csv and .md: one row per check,
model and outturn by year. Outturn: ukabm.outturn (IMRP day-ahead, Elexon MID and system prices, NESO balancing costs
and volumes, NESO and Elexon generation and flows). Scenario overrides as JSON with --scenario '{...}'.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ukabm import GBMarketModel, get_scenario  # noqa: E402
from ukabm.data import PyPSAGBData  # noqa: E402
from ukabm.outturn import compare  # noqa: E402

SECTIONS = [
    ("Day-ahead", ("day-ahead price", "price, mean vs Ofgem")),
    ("Intraday", ("intraday",)),
    ("Imbalance", ("imbalance",)),
    ("NESO's interconnector trades", ("NESO interconnector trades",)),
    ("Balancing and reserve", ("balancing cost", "reserve and response", "energy balancing", "constraints incl.")),
    ("Constraints", ("constraint cost", "thermal constraint", "constraint turn", "renewable curtailment")),
    ("Generation and flows", ("(TWh)",)),
]


def run_years(years, scenario, tag=None):
    rows = {}
    for y in years:
        sc = get_scenario("baseline")
        sc.setdefault("policy", {})["history_basis"] = "nominal"
        sc.setdefault("fuels", {})["history_basis"] = "nominal"
        sc.update(scenario)
        m = GBMarketModel(sc, data=PyPSAGBData(profile_year=y), start=y, end=y, seed=42, network_every=1)
        rows[y] = m.run().loc[y]
        if tag:       # every market by hour, for the dashboard's day view (GBMarketModel.market_hours)
            m.hourly[y].round(3).to_csv(ROOT / "results" / f"short_run_hourly_{tag}_{y}.csv.gz", index_label="hour")
        print(f"  {y} done", flush=True)
    return pd.DataFrame(rows).T


def scorecard(res: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for y, r in res.iterrows():
        c = compare(r, int(y))
        parts.append(c[["model", "outturn"]].rename(columns=lambda k: f"{k} {int(y)}"))
    t = pd.concat(parts, axis=1)
    sec = []
    for label in t.index:
        s = next((name for name, keys in SECTIONS if any(k in label for k in keys)), "Other")
        sec.append(s)
    t.insert(0, "section", sec)
    order = {name: i for i, (name, _) in enumerate(SECTIONS)}
    return t.sort_values("section", key=lambda s: s.map(lambda v: order.get(v, 99)), kind="stable")


def _markdown(df: pd.DataFrame) -> str:
    cols = ["check"] + list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for label, row in df.iterrows():
        vals = ["" if not np.isfinite(v) else f"{v:,.2f}" for v in row.astype(float)]
        lines.append("| " + " | ".join([str(label)] + vals) + " |")
    return "\n".join(lines) + "\n"


def main():
    warnings.simplefilter("ignore")
    logging.disable(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("years", nargs="*", type=int, default=[2023, 2024, 2025])
    ap.add_argument("--tag", default="current")
    ap.add_argument("--scenario", default="{}")
    ap.add_argument("--from", dest="src", default=None)
    a = ap.parse_args()
    out = ROOT / "results"
    if a.src:
        res = pd.read_csv(a.src, index_col=0)
    else:
        res = run_years(a.years, json.loads(a.scenario), a.tag)
        res.to_csv(out / f"short_run_{a.tag}.csv")
    t = scorecard(res)
    t.to_csv(out / f"short_run_scorecard_{a.tag}.csv")
    with open(out / f"short_run_scorecard_{a.tag}.md", "w", encoding="utf-8") as f:
        for name in t.section.unique():
            f.write(f"\n### {name}\n\n")
            f.write(_markdown(t[t.section == name].drop(columns="section")))
            f.write("\n")
    pd.set_option("display.width", 250)
    print(t.round(2).to_string())


if __name__ == "__main__":
    main()
