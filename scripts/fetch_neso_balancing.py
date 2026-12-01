"""Fetch NESO's daily balancing costs and volumes by category (the BSUoS cost and volume data), FY 2020-21 to 2025-26.

    python scripts/fetch_neso_balancing.py

Writes data/outturn/neso_balancing_daily.csv: one row per day, cost (GBP) and volume (MWh) of each category NESO
reports (energy imbalance, frequency control, positive reserve, negative reserve, constraints, other), summed over
the day's settlement periods. Source: NESO data portal, "Daily Balancing Services Use of System (BSUoS) Cost Data" and
"... Volume Data", NESO Open Data Licence. The short-run scorecard (scripts/short_run_scorecard.py) aggregates it to
calendar years.
"""
from __future__ import annotations

import io
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DUMP = "https://api.neso.energy/datastore/dump/{}"
COST = {"2020-2021": "7bcd8e25-c148-4cdb-b46f-394f88b92db5", "2021-2022": "8d89e8ee-85d7-4395-813e-a9233b3bdb7c",
        "2022-2023": "2a48ee67-a7f5-4d29-b223-a92f1d289224", "2023-2024": "5eb3f06d-26ed-4e04-81a0-ce8c02ecd11e",
        "2024-2025": "527a5f40-942b-416b-99df-81a51c30d041", "2025-2026": "46183ba7-48df-4318-9b4b-06828348d46e"}
VOLUME = {"2020-2021": "b097d727-5adf-4c7c-98e5-4f8914b0f524", "2021-2022": "539cc579-37e1-4b6f-94e5-c26f9ec9be70",
          "2022-2023": "0cb9b169-a14a-4d1f-b08a-273b21519465", "2023-2024": "66984a1a-4b02-4dd7-9183-425babf23b02",
          "2024-2025": "62760005-e3bc-4a27-8207-2a2c035055d0", "2025-2026": "ef47829c-4916-4a6d-8554-257b6241026a"}


def _get(rid):
    req = urllib.request.Request(DUMP.format(rid), headers={"User-Agent": "ukabm-data"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return pd.read_csv(io.BytesIO(r.read()))


def _daily(frames, prefix):
    d = pd.concat(frames, ignore_index=True)
    d = d.drop(columns=[c for c in d.columns if c.startswith("_id")])
    d["date"] = pd.to_datetime(d["SETT_DATE"]).dt.strftime("%Y-%m-%d")
    cats = [c for c in d.columns if c not in ("SETT_DATE", "SETT_PERIOD", "date")]
    g = d.groupby("date")[cats].sum()
    g.columns = [f"{prefix}_{c.strip().lower().replace(' ', '_')}" for c in g.columns]
    return g


def main():
    cost = _daily([_get(r) for r in COST.values()], "cost")
    vol = _daily([_get(r) for r in VOLUME.values()], "volume")
    out = ROOT / "data" / "outturn" / "neso_balancing_daily.csv"
    cost.join(vol, how="outer").to_csv(out, float_format="%.1f")
    print(len(cost), "days ->", out)


if __name__ == "__main__":
    main()
