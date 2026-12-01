"""Operational onshore wind, solar and battery capacity by PyPSA-GB zone, from the Renewable Energy Planning Database (REPD),
for the zone shares of the starting fleet (scripts/build_fleet.py).

    python scripts/build_repd_zones.py "<PyPSA-GB root>/data/renewables/repd-q2-jul-2025.csv"

Writes data/external/repd_zone_mw.csv (tech, zone, mw). Sites: Development Status (short) "Operational", Great
Britain only (Northern Ireland excluded); each to the zone whose bus is nearest to its coordinates (OSGB36 -> WGS84),
the rule build_fleet uses for listed stations. REPD covers sites of 150 kW and more, so all transmission-connected
and most distribution-connected onshore wind, but only about half of GB solar (rooftop is below the threshold).
Source: DESNZ, Renewable Energy Planning Database, Q2 July 2025 (as shipped in PyPSA-GB data/renewables), Open
Government Licence v3.0.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
TECH = {"Wind Onshore": "wind_onshore", "Solar Photovoltaics": "solar", "Battery": "battery"}


def main(path):
    d = pd.read_csv(path, encoding="latin-1")
    d = d[d["Technology Type"].isin(TECH) & (d["Development Status (short)"] == "Operational")
          & (d["Country"] != "Northern Ireland")].copy()
    d["mw"] = pd.to_numeric(d["Installed Capacity (MWelec)"], errors="coerce")
    x = pd.to_numeric(d["X-coordinate"], errors="coerce")
    y = pd.to_numeric(d["Y-coordinate"], errors="coerce")
    d = d[x.notna() & y.notna() & d.mw.notna()]
    lon, lat = Transformer.from_crs(27700, 4326, always_xy=True).transform(x[d.index].values, y[d.index].values)
    b = pd.read_csv(ROOT / "data" / "pypsagb_snapshot" / "zonal_buses.csv")
    dist = (lat[:, None] - b.y.values[None, :]) ** 2 + ((lon[:, None] - b.x.values[None, :]) * np.cos(np.radians(55))) ** 2
    d["zone"] = b.name.values[dist.argmin(1)]
    d["tech"] = d["Technology Type"].map(TECH)
    out = d.groupby(["tech", "zone"]).mw.sum().round(1).reset_index()
    out.to_csv(ROOT / "data" / "external" / "repd_zone_mw.csv", index=False)
    print(out.groupby("tech").mw.sum().round(0).to_dict())


if __name__ == "__main__":
    main(sys.argv[1])
