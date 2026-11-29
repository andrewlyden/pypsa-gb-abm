"""ETYS boundaries on the model's zonal network (README Phase A).

The boundaries and their capabilities come from PyPSA-GB (its ETYS boundary geometry and the ETYS 2025
boundary capability table by year and FES pathway), read from the PyPSA-GB clone named by
``PYPSA_GB_ROOT`` (environment variable of that name, else config.PYPSA_GB_ROOT).

A zonal link crosses a boundary when the straight line between its two zones' coordinates intersects
the boundary's line. Removing a boundary's crossing links splits the zones in two; the export side is
the side with the smaller share of GB demand (ETYS boundaries are drawn around export areas: the north
of Scotland, East Anglia, North Wales and so on).
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_ROOT = Path(r"C:\Users\alyden\OneDrive - University of Edinburgh\Python\PyPSA-GB v0.0.1")


def pypsa_gb_root() -> Path:
    from .config import PYPSA_GB_ROOT
    return Path(os.environ.get("PYPSA_GB_ROOT") or PYPSA_GB_ROOT or DEFAULT_ROOT)


@lru_cache(maxsize=1)
def boundary_lines():
    """{boundary: shapely LineString in OSGB36 metres}, from PyPSA-GB's ETYS boundary geometry."""
    from shapely.geometry import shape
    f = pypsa_gb_root() / "data" / "network" / "ETYS" / "etys_boundaries_mar25_osgb36.geojson"
    g = json.load(open(f, encoding="utf-8"))
    return {ft["properties"]["boundary"]: shape(ft["geometry"]) for ft in g["features"]}


@lru_cache(maxsize=1)
def capability_table() -> pd.DataFrame:
    """ETYS 2025 boundary capability (MW) by boundary, FES pathway and year (PyPSA-GB data)."""
    return pd.read_csv(pypsa_gb_root() / "data" / "network" / "etys_boundary_capability.csv")


def capability(boundary: str, year: int, pathway: str = "HT") -> float | None:
    """ETYS capability (MW) of *boundary* in *year* on *pathway* (EE, HE, HT); the nearest year if outside
    the table's range; None if the boundary is not in the table."""
    t = capability_table()
    t = t[(t["boundary"] == boundary) & (t["fes_pathway"] == pathway)]
    if t.empty:
        return None
    t = t.set_index("year")["capability_mw"].sort_index()
    y = min(max(year, t.index.min()), t.index.max())
    return float(t.loc[y]) if y in t.index else float(np.interp(y, t.index, t.values))


def _to_osgb(lon, lat):
    from pyproj import Transformer
    tr = Transformer.from_crs("EPSG:4326", "EPSG:27700", always_xy=True)
    return tr.transform(lon, lat)


def cuts(buses: pd.DataFrame, links: pd.DataFrame, demand_share: pd.Series) -> dict:
    """For each ETYS boundary: {"links": crossing link names, "export": export-side zones}.

    *buses*: name, x (longitude), y (latitude); *links*: name, bus0, bus1; *demand_share*: by zone.
    Boundaries that no link crosses, or that do not split the zones in two, are left out."""
    from shapely.geometry import LineString
    xy = {}
    for _, b in buses.iterrows():
        xy[b["name"]] = _to_osgb(float(b["x"]), float(b["y"]))
    out = {}
    zones = list(buses["name"])
    for name, line in boundary_lines().items():
        cross = [l["name"] for _, l in links.iterrows()
                 if float(l.get("p_nom", 1.0)) > 0 and LineString([xy[l.bus0], xy[l.bus1]]).intersects(line)]
        if not cross:
            continue
        # zones still connected after removing the crossing links
        adj = {z: set() for z in zones}
        for _, l in links.iterrows():
            if l["name"] not in cross and float(l.get("p_nom", 1.0)) > 0:
                adj[l.bus0].add(l.bus1)
                adj[l.bus1].add(l.bus0)
        comp, seen = [], set()
        for z in zones:
            if z in seen:
                continue
            stack, c = [z], set()
            while stack:
                u = stack.pop()
                if u in c:
                    continue
                c.add(u)
                stack.extend(adj[u] - c)
            seen |= c
            comp.append(c)
        if len(comp) < 2:
            continue
        # two sides: the component holding most demand, and everything else
        dem = [float(demand_share.reindex(list(c)).fillna(0).sum()) for c in comp]
        main = comp[int(np.argmax(dem))]
        export = sorted(set(zones) - main)
        out[name] = {"links": sorted(cross), "export": export}
    return out


# The network stage's boundaries (docs/network_study.md: B2, B4, B6 and B9 capture 94-97 % of all mapped
# ETYS boundaries in 2030-2040, and the Scottish three ~90 % of 2025), with the NESO day-ahead constraint
# group whose half-hourly limit stands for each in historical years (B4: SSEN_S, the tighter of the
# two groups on that cut; B9 has no NESO group: ETYS capability). B7a (north England, NESO group
# HARSPNBLY) added on 29 Nov 2026: on NESO's own day-ahead flows it binds in hours the Scottish groups do
# not (+0.9 TWh of the 2025 excess; docs/network_study.md, "Constraint volume").
STAGE_BOUNDARIES = {"B2": "NKILGRMO", "B4": "SSEN_S", "B6": "SCOTEX", "B7a": "HARSPNBLY", "B9": None}
SCOTTISH = {"B0", "B1", "B1a", "B2", "B2a", "B3b", "B4", "B5", "B6"}
PATHWAY_CODE = {"Holistic Transition": "HT", "Electric Engagement": "EE", "Hydrogen Evolution": "HE"}
NESO_LIMITS = Path(__file__).resolve().parents[1] / "data" / "outturn" / "neso_da_constraint_limits.csv"


@lru_cache(maxsize=1)
def _neso_limits() -> pd.DataFrame:
    return pd.read_csv(NESO_LIMITS, parse_dates=["hour"], index_col="hour")


def neso_limit(group: str, times) -> np.ndarray | None:
    """NESO's day-ahead limit (MW) of *group* at the given hourly timestamps; None if the data do not
    cover them (missing hours are filled from the group's median)."""
    col = f"{group}_limit"
    d = _neso_limits()
    if col not in d.columns:
        return None
    s = d[col].astype(float).reindex(pd.DatetimeIndex(times))
    if s.notna().mean() < 0.5:
        return None
    return s.fillna(float(d[col].median())).values


def pypsa_gb(module: str):
    """Import a PyPSA-GB module (e.g. "scripts.market.cfd_bm_bids") from the clone at pypsa_gb_root()."""
    import importlib
    import sys
    r = str(pypsa_gb_root())
    if r not in sys.path:
        sys.path.append(r)
    return importlib.import_module(module)
