"""Hourly interconnector flows by link for one year from Elexon FUELHH (BMRS Insights API; the INT* fuel types),
MW, + import to GB: the mean of each hour's two settlement periods, by UTC start time.

    python scripts/fetch_ic_flows.py 2025   ->  data/outturn/ic_flows_hourly_2025.csv

Elexon BSC data, open licence (data/outturn/README). Used as a check on the model's flows (docs/evidence.md section 7).
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ELEXON = "https://data.elexon.co.uk/bmrs/api/v1"
OUT = Path(__file__).resolve().parents[1] / "data" / "outturn"


def fetch(year: int) -> pd.DataFrame:
    recs, a = [], date(year, 1, 1)
    while a < date(year + 1, 1, 1):
        b = min(a + timedelta(days=7), date(year + 1, 1, 1))   # API limit: 7 days inclusive
        url = f"{ELEXON}/datasets/FUELHH?settlementDateFrom={a}&settlementDateTo={b - timedelta(days=1)}&format=json"
        for k in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "research-client"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    recs += json.loads(r.read())["data"]
                break
            except OSError:
                time.sleep(3 * (k + 1))
        a = b
    f = pd.DataFrame(recs).drop_duplicates(["startTime", "fuelType"])
    f = f[pd.to_datetime(f.settlementDate).dt.year == year]
    ic = f[f.fuelType.str.startswith("INT")].pivot(index="startTime", columns="fuelType", values="generation")
    ic.index = pd.to_datetime(ic.index, utc=True)
    return ic.sort_index().resample("h").mean().round(0).astype("Int64")


if __name__ == "__main__":
    y = int(sys.argv[1]) if len(sys.argv) > 1 else 2025
    h = fetch(y)
    h.index.name = "hour_utc"
    h.to_csv(OUT / f"ic_flows_hourly_{y}.csv")
    print(h.shape, "imports TWh", round(h.clip(lower=0).sum().sum() / 1e6, 2),
          "exports TWh", round((-h).clip(lower=0).sum().sum() / 1e6, 2))
