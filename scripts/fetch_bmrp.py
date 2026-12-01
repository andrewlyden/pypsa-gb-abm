"""Fetch the GB season-ahead baseload forward price: LCCC's Baseload Market Reference Price (BMRP), by day.

    python scripts/fetch_bmrp.py

Writes data/outturn/bmrp_daily.csv: date and BMRP (GBP/MWh). LCCC does not publish the BMRP as a series of its own;
it is the market reference price of baseload CfDs, read here from the Drax investment contract (CfD_ID INV-DRX-001)
in LCCC's "Actual CfD Generation and avoided GHG emissions" (Reference_Type BMRP; Open Government Licence). The BMRP is
the volume-weighted price of forward-season baseload trades reported to LCCC by LEBA brokers in the season before
delivery (CfD Standard Terms; LCCC Market Reference Prices). With data/outturn/imrp_hourly.csv it gives GB's ex-post
forward premium: the season-ahead price against the day-ahead prices that followed.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
API = "https://dp.lowcarboncontracts.uk/api/3/action/datastore_search"
RESOURCE = "37d1bef4-55d7-4b8e-8a47-1d24b123a20e"


def main():
    recs, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"resource_id": RESOURCE, "limit": 32000, "offset": offset,
                                    "filters": json.dumps({"CfD_ID": "INV-DRX-001"})})
        with urllib.request.urlopen(urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "ukabm-data"}),
                                    timeout=120) as r:
            res = json.loads(r.read())["result"]
        recs += res["records"]
        offset += len(res["records"])
        if not res["records"] or offset >= res["total"]:
            break
    d = pd.DataFrame(recs)
    d = d[d["Reference_Type"] == "BMRP"]
    d["date"] = d["Settlement_Date"].str[:10]
    d["bmrp"] = d["Market_Reference_Price_GBP_Per_MWh"].astype(float)
    d = d.drop_duplicates("date").sort_values("date")[["date", "bmrp"]]
    out = ROOT / "data" / "outturn" / "bmrp_daily.csv"
    d.to_csv(out, index=False)
    print(len(d), "days", d.date.min(), "-", d.date.max(), "->", out)


if __name__ == "__main__":
    main()
