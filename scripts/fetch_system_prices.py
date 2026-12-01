"""Fetch GB imbalance (system) prices from Elexon's Insights API, half-hourly, for given years.

    python scripts/fetch_system_prices.py 2021 2022 2023 2024 2025

Writes data/outturn/system_prices_<year>.csv: settlement date and period, the system price (GBP/MWh; sell
and buy prices are one price since P305, Nov 2015) and the net imbalance volume (MWh), to 2 decimals. Source: Elexon
BMRS dataset DISEBSP (Insights Solution API, /balancing/settlement/system-prices/{date}), published
under the BMRS open data licence (see docs/data.md). Used to check the model's balancing stage
(README item 58) and to set the balancing offer premium on 2025 (docs/calibration.md).
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
URL = "https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/system-prices/{d}?format=json"
KEEP = ["settlementDate", "settlementPeriod", "startTime", "systemSellPrice", "systemBuyPrice",
        "netImbalanceVolume"]


def fetch_day(d: date, tries: int = 4) -> list[dict]:
    for k in range(tries):
        try:
            with urllib.request.urlopen(URL.format(d=d.isoformat()), timeout=30) as r:
                rows = json.load(r)["data"]
            return [{c: row.get(c) for c in KEEP} for row in rows]
        except Exception:                           # noqa: BLE001 - network hiccup: back off and retry
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"failed to fetch {d}")


def fetch_year(year: int, workers: int = 6) -> pd.DataFrame:
    days = [date(year, 1, 1) + timedelta(n) for n in range((date(year + 1, 1, 1) - date(year, 1, 1)).days)]
    with ThreadPoolExecutor(workers) as ex:
        rows = [r for day in ex.map(fetch_day, days) for r in day]
    df = pd.DataFrame(rows).sort_values(["settlementDate", "settlementPeriod"])
    return df.drop_duplicates(["settlementDate", "settlementPeriod"])


if __name__ == "__main__":
    for y in [int(a) for a in sys.argv[1:]] or [2025]:
        out = ROOT / "data" / "outturn" / f"system_prices_{y}.csv"
        df = fetch_year(y)
        df = df[["settlementDate", "settlementPeriod", "systemSellPrice", "netImbalanceVolume"]].rename(
            columns={"systemSellPrice": "system_price", "netImbalanceVolume": "niv_mwh"}).round(2)
        df.to_csv(out, index=False)
        print(y, len(df), "periods ->", out.name)
