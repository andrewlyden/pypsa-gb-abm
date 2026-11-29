"""Fetch Elexon Market Index Data (MID, provider APXMIDP), half-hourly, for given years.

    python scripts/fetch_mid.py 2021 2022 2023 2024 2025

Writes data/outturn/mid_<year>.csv: settlement date and period, price (GBP/MWh) and volume (MWh; periods
with no trades have volume 0 and price 0). Source: Elexon Insights API /balancing/pricing/market-index,
BMRS open data licence (docs/data.md). Used with data/outturn/system_prices_<year>.csv for the direction
spread of imbalance prices (system price - MID when the system is short and when it is long), which sets
the Balancing Mechanism premium on 2025 (docs/self_dispatch.md, stage 2).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_outturn as F  # noqa: E402


def main(years):
    for year in years:
        recs = []
        for a, b in F._chunks(year, 7):
            url = (f"{F.ELEXON}/balancing/pricing/market-index?from={a}T00:00Z&to={b}T00:00Z"
                   f"&dataProviders=APXMIDP&format=json")
            recs += json.loads(F._get(url))["data"]
        m = pd.DataFrame(recs).drop_duplicates("startTime")
        m = m[pd.to_datetime(m.startTime).dt.year == year]
        out = ROOT / "data" / "outturn" / f"mid_{year}.csv"
        m[["settlementDate", "settlementPeriod", "price", "volume"]].to_csv(out, index=False, float_format="%.2f")
        print(year, len(m), "->", out)


if __name__ == "__main__":
    main([int(y) for y in sys.argv[1:]] or [2021, 2022, 2023, 2024, 2025])
