"""Fetch the GB day-ahead auction price: LCCC's Intermittent Market Reference Price (IMRP), hourly.

    python scripts/fetch_imrp.py 2021 2025

Writes data/outturn/imrp_hourly.csv: date (UK), settlement period (hourly periods from local midnight; 23 or 25 on
clock-change days), start time in UTC, price (GBP/MWh). Source: Low Carbon Contracts Company data portal, IMRP
actuals (CKAN datastore resource d0e58993-d8b2-4ab5-90e0-518b1e7b2f1e), Open Government Licence. The IMRP is the
volume-weighted average of the EPEX SPOT GB 60-minute and N2EX GB hourly day-ahead auction prices (CfD Standard
Terms, Condition 21.2): the GB day-ahead price, which Elexon's MID is not (MID is near-delivery intraday trading;
docs/evidence.md section 11).
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
API = "https://dp.lowcarboncontracts.uk/api/3/action/datastore_search"
RESOURCE = "d0e58993-d8b2-4ab5-90e0-518b1e7b2f1e"


def fetch_all():
    recs, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"resource_id": RESOURCE, "limit": 32000, "offset": offset})
        with urllib.request.urlopen(urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "ukabm-data"}),
                                    timeout=120) as r:
            res = json.loads(r.read())["result"]
        recs += res["records"]
        offset += len(res["records"])
        if not res["records"] or offset >= res["total"]:
            return pd.DataFrame(recs)


def main(first, last):
    d = fetch_all()
    d["date"] = pd.to_datetime(d.IMRP_Date.str[:10])
    d["sp"] = d.Settlement_Period.astype(int)
    d["price"] = d.IMRP_Amount.astype(float)
    d = d[(d.date.dt.year >= first) & (d.date.dt.year <= last)].drop_duplicates(["date", "sp"]).sort_values(["date", "sp"])
    # hourly periods count from local midnight: the UTC start of each is local midnight in UTC plus (sp - 1) hours
    mid = d.date.dt.tz_localize("Europe/London").dt.tz_convert("UTC")
    d["start_utc"] = (mid + pd.to_timedelta(d.sp - 1, unit="h")).dt.strftime("%Y-%m-%dT%H:%MZ")
    out = ROOT / "data" / "outturn" / "imrp_hourly.csv"
    d[["date", "sp", "start_utc", "price"]].assign(date=d.date.dt.strftime("%Y-%m-%d")).to_csv(out, index=False)
    print(len(d), "rows ->", out)


if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:]] or [2021, 2025]
    main(a[0], a[-1])
