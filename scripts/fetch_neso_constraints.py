"""Fetch NESO constraint data for the network-stage study (README Phase A), compactly.

    python scripts/fetch_neso_constraints.py 2021 2022 2023 2024 2025   # costs for all; limits for the last two

Writes, from the NESO Data Portal (NESO Open Data Licence v1.0):
* data/outturn/neso_da_constraint_limits.csv: hourly day-ahead limit and flow (MW, mean of the two
  half-hours, whole MW) of each constraint group that binds in at least 1 % of hours, one row per
  hour, for the given years ("Day-ahead constraint flows and limits");
* data/outturn/neso_thermal_constraints.csv: by calendar year, thermal constraint cost and volume
  ("Constraint breakdown"; volume is turn-down, TWh) and the cost NESO assigns to each named
  constraint group ("Thermal constraint costs").
"""
from __future__ import annotations

import io
import sys
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.neso.energy/api/3/action/datapackage_show?id={}"


def _resources(dataset: str) -> list[dict]:
    import json
    with urllib.request.urlopen(API.format(dataset), timeout=60) as r:
        return json.load(r)["result"]["resources"]


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=600) as r:
        return r.read()


def _fy_names(years) -> set[str]:
    out = set()
    for y in years:
        out |= {f"{y - 1}-{y}", f"{y}-{y + 1}", f"{str(y - 1)[2:]}-{str(y)[2:]}", f"{str(y)[2:]}-{str(y + 1)[2:]}"}
    return out


def main(years):
    out = ROOT / "data" / "outturn"
    limit_years = sorted(years)[-2:]           # the hourly limits only for the two latest years (file size)
    # day-ahead limits and flows
    res = [r for r in _resources("day-ahead-constraint-flows-and-limits") if r.get("format", "").upper() == "CSV"]
    d = pd.read_csv(io.BytesIO(_get(res[0]["path"])), encoding="utf-8-sig")
    d.columns = ["group", "time", "limit_mw", "flow_mw"]
    d["time"] = pd.to_datetime(d["time"], format="ISO8601")
    d = d[d["time"].dt.year.isin(limit_years)]
    d["hour"] = d["time"].dt.floor("h")
    h = d.groupby(["group", "hour"])[["limit_mw", "flow_mw"]].mean()
    # groups that bind (flow within 3 % of the limit) in at least 1 % of hours; one row per hour, whole MW
    bind = (h["flow_mw"] >= 0.97 * h["limit_mw"]).groupby(level="group").mean()
    keep = sorted(bind[bind >= 0.01].index)
    w = h.loc[keep].unstack("group")
    w.columns = [f"{g}_{c.replace('_mw', '')}" for c, g in w.columns]
    w = w[sorted(w.columns)].round(0).astype("Int64")
    w.to_csv(out / "neso_da_constraint_limits.csv")
    print("limits:", len(w), "hours,", len(keep), "groups:", keep)
    # thermal constraint cost and volume, and cost by named group (older files: other column names,
    # numbers stored as text)
    def num(s):
        return pd.to_numeric(s.astype(str).str.replace(",", "").str.replace("£", ""), errors="coerce")

    def col(df, *keys):
        for c in df.columns:
            if all(k in c.lower() for k in keys):
                return c
        raise KeyError(keys)
    fy = _fy_names(years)
    frames = []
    for r in _resources("constraint-breakdown"):
        if not any(f in r.get("name", "") for f in fy) or r.get("format", "").upper() != "CSV":
            continue
        df = pd.read_csv(io.BytesIO(_get(r["path"])))
        frames.append(pd.DataFrame({
            "date": pd.to_datetime(df[col(df, "date")], dayfirst=False, errors="coerce"),
            "thermal_cost": num(df[col(df, "thermal", "cost")]),
            "thermal_volume": num(df[col(df, "thermal", "volume")]),
            "voltage_cost": num(df[col(df, "voltage", "cost")]),
            "inertia_cost": num(df[col(df, "inertia", "cost")])}))
    cb = pd.concat(frames).dropna(subset=["date"]).drop_duplicates("date")
    cb["year"] = cb["date"].dt.year
    cb = cb[cb["year"].isin(years)]
    tot = cb.groupby("year").agg(thermal_cost_bn=("thermal_cost", "sum"), thermal_volume_twh=("thermal_volume", "sum"),
                                 voltage_cost_bn=("voltage_cost", "sum"), inertia_cost_bn=("inertia_cost", "sum"),
                                 days=("date", "count"))
    tot[["thermal_cost_bn", "voltage_cost_bn", "inertia_cost_bn"]] /= 1e9
    tot["thermal_volume_twh"] = -tot["thermal_volume_twh"] / 1e6
    frames = []
    for r in _resources("thermal-constraint-costs"):
        if r.get("format", "").upper() != "CSV" or not any(f in r.get("name", "") for f in fy):
            continue
        df = pd.read_csv(io.BytesIO(_get(r["path"])))
        frames.append(pd.DataFrame({"date": pd.to_datetime(df[col(df, "date")], errors="coerce"),
                                    "group": df[col(df, "group")], "cost": num(df[col(df, "cost")])}))
    tc = pd.concat(frames).dropna(subset=["date"])
    tc["year"] = tc["date"].dt.year
    g = (tc[tc["year"].isin(years)].groupby(["year", "group"])["cost"].sum().unstack() / 1e9).add_prefix("group_cost_bn_")
    t = tot.join(g).round(4)
    t.to_csv(out / "neso_thermal_constraints.csv")
    print(t.T.to_string())


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]] or [2024, 2025])
