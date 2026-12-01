"""Hourly day-ahead price of the Single Electricity Market (Ireland and Northern Ireland), added as column "SEM" to
data/external/neighbour_prices_<year>.csv (EUR/MWh, UTC, the same 8,760 hours as the other columns).

Source: Ember, "European wholesale electricity price data", hourly, Ireland
(https://ember-energy.org/data/european-wholesale-electricity-price-data/), CC BY 4.0. Ember's Irish hours are
labelled one day late: moved back 24 hours they match the ENTSO-E SEM day-ahead price (as shipped with PyPSA-GB,
data/interconnectors/entsoe_day_ahead) to a mean absolute difference of EUR 0.0-0.6/MWh in 2021, 2022 and 2024 and
in 11 months of 2023, and the SEMOpx day-ahead index of 15 June 2026 to EUR 4 (unshifted: EUR 26-49). This script
applies that correction. Gaps of up to 6 hours are interpolated; longer gaps are left for the model's proxy.

    python scripts/fetch_sem_prices.py 2021 2022 2023 2024 2025
"""
from __future__ import annotations

import io
import sys
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

URL = "https://files.ember-energy.org/public-downloads/price/outputs/european_wholesale_electricity_price_data_hourly.zip"
OUT = Path(__file__).resolve().parents[1] / "data" / "external"
SHIFT_HOURS = -24


def ember_ireland() -> pd.Series:
    req = urllib.request.Request(URL, headers={"User-Agent": "research-client"})
    with urllib.request.urlopen(req, timeout=300) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    name = next(n for n in z.namelist() if n.endswith("Ireland.csv"))
    d = pd.read_csv(z.open(name))
    s = pd.Series(d["Price (EUR/MWhe)"].values, index=pd.to_datetime(d["Datetime (UTC)"], utc=True), dtype=float)
    return s[~s.index.duplicated()].shift(SHIFT_HOURS, freq="h")


def main(years):
    sem = ember_ireland()
    for y in years:
        f = OUT / f"neighbour_prices_{y}.csv"
        df = pd.read_csv(f)
        idx = pd.date_range(f"{y}-01-01", periods=len(df), freq="h", tz="UTC")
        s = sem.reindex(idx)
        gaps = int(s.isna().sum())
        s = s.interpolate(limit=6, limit_direction="both")
        df["SEM"] = s.round(2).values
        df.to_csv(f, index=False)
        print(y, "hours", len(df), "missing", gaps, "left", int(df.SEM.isna().sum()), "mean", round(df.SEM.mean(), 2))


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]] or [2025])
