"""Build the model's starting fleet from the official station list and the CfD register.

    python scripts/build_fleet.py            # -> data/fleet/fleet_2025.csv, data/fleet/pipeline_2025.csv
    python scripts/build_fleet.py --lccc "/path/to/PyPSA-GB/data/market/lccc"   # also refresh the LCCC extract

Sources (see data/fleet/README.md for licences):

* DESNZ, Digest of UK Energy Statistics 2026, Table 5.11 "Power stations in the United Kingdom", sheet
  "5.11 Full list": company, site, technology, fuel, installed capacity, coordinates and year
  commissioned of every major power producer's station operating at the end of 2025.
* The CfD register extract already in data/pypsagb_snapshot/cfd_strike_prices_by_round.csv (LCCC and
  DESNZ allocation round results): capacity and strike price by round, technology and delivery year.
* LCCC's CfD portfolio, one row per CfD unit (data/pypsagb_snapshot/lccc_cfd_units.csv, extracted from
  PyPSA-GB's data/market/lccc: cfd_contract_portfolio_status.csv for round, technology, status,
  expected start date and maximum contract capacity; actual_cfd_generation_and_payments.csv for the
  first settlement date with CfD generation; cfd_to_bm_unit_mapping.csv for BM units).
* data/fleet/cfd_stations.csv: which DUKES 5.11 site each CfD unit is, and which register row (round,
  technology, delivery year) holds its strike, matched by project name with the source of each match.
* data/history/gb_capacity.csv: GB installed capacity by technology at the end of each year
  (DESNZ, DUKES 2026 Tables 5.12 and 5.16).

What is taken from these is the *distribution* of each technology's capacity over commissioning years,
zones and support schemes. The GB totals stay in ukabm.config.INITIAL_FLEET_MW, which the model
multiplies the shares by. The station list covers major power producers only (6.5 GW of 21.5 GW of
solar, mostly recent), so for onshore wind and solar it gives the zones, and the vintages come from the
yearly additions to GB capacity; for thermal plant, hydro and offshore wind (16.6 GW listed of 16.6 GW)
it gives both.

Rules (all in this file, none hand-tuned to model output):

* technology: CCGT -> ccgt; single-cycle and conventional-steam gas, and gas-oil engines -> ocgt;
  biomass stations of 100 MW or more -> biomass (the transmission-metered conversions; smaller
  bioenergy is embedded and netted off demand); hydro -> hydro; pumped hydro -> pumped_hydro; wind and
  solar as listed. Nuclear is set by ukabm.model.NUCLEAR_UNITS. Northern Ireland is excluded.
* zone: the PyPSA-GB zone whose bus is nearest to the station's coordinates. Onshore wind and solar: the zone shares
  of all operational GB sites in REPD (data/external/repd_zone_mw.csv, scripts/build_repd_zones.py), when present.
* vintage: thermal plant and hydro: the year commissioned, in 5-year bands; offshore wind: the year
  commissioned of each station. Onshore wind and solar: the yearly additions to GB capacity 2012-2025,
  in 4-year bands, with the 2011 stock placed at FIRST_VINTAGE. A band is represented by its
  capacity-weighted mean year.
* support of wind, solar and biomass in the starting fleet:
    - CfD, by project (assign_support): every LCCC CfD unit for wind or solar that is not terminated is
      matched to its station through data/fleet/cfd_stations.csv. A listed station built by the fleet
      year carries its contracts, in order of start date, up to its capacity; contracts within
      COVER_TOLERANCE of the station's capacity cover all of it (the CfD pays on the unit's metered
      output; LCCC's maximum contract capacity is a few per cent below DUKES's installed capacity). The
      rest of a station (Seagreen: 621 of 1,075 MW) is RO or merchant by the rules below. A contract
      with CfD generation by the end of the fleet year but no listed station (small onshore wind and
      solar) is placed in its technology's zones, with the year of its first generation as its
      vintage. Onshore wind and solar on CfDs are taken out of the yearly additions of their year.
    - CfD start: the contract pays from the first settlement date with CfD generation in LCCC's data,
      or, before then, its expected start date (Pre-Start contracts). A contract that starts by 30
      June (MID_YEAR_MONTH) pays from that calendar year, a later one from the next (the model's years
      are calendar years and a half-year rounds to the nearer). Before it the plant is merchant (a
      plant built before its CfD starts sells at the market price: Seagreen, Moray West, Dogger Bank A,
      Viking in 2025). Contracts run 15 years from that year.
    - strike: the register row (round, technology, delivery year) named in cfd_stations.csv, in 2012
      prices; for a contract not named there, the capacity-weighted strike of its round and technology.
    - RO: other wind commissioned by 2018, solar by 2016 and biomass by 2018 (the scheme closed to new
      capacity on 31 March 2017, with grace periods), for 20 years, at most to March 2037. Small solar
      on feed-in tariffs (closed 2019) is counted with RO solar: both are paid per MWh whatever the
      wholesale price. Check: this gives 11.8 GW of RO onshore wind and 11.8 GW of RO or FiT solar;
      Ofgem's RO annual report 2024-25 has 12.3 GW of accredited onshore wind and 5.8 GW of solar.
    - merchant: everything else.
* pipeline: register capacity for wind and solar, less the contracts placed on the fleet (by register
  row), is contracted but not yet built. It comes online in the calendar year in which its delivery
  year ends (2026-27 -> 2027), or the year after the fleet year if that has passed (late projects), at
  its strike; the model places it in the technology's zones. Capacity known to have been withdrawn is
  removed (WITHDRAWN below, with sources), and a round's pipeline is at most the capacity of its LCCC
  contracts that are neither terminated nor built (cut from the latest delivery years first: this
  removes Hornsea 4, terminated in 2025, and the awarded-but-uncontracted remainders of rounds that
  are fully built). No further attrition or delay is assumed.
* batteries are not in the station list: their vintages are the yearly additions to grid-scale battery
  capacity in DUKES 2026 Table 5.16 (BATTERY_MW below), without a zone (the model places them).
* owner: the station list names the company of every station; data/fleet/owners.csv maps the 54
  companies to the model's twelve firms (seven named companies and five groups, data/fleet/firms.csv).
  Thermal plant and hydro take their station's firm. Wind and solar in a zone are shared among the
  firms in proportion to their listed capacity in that zone; capacity beyond the station list (small
  and unlisted sites: 2.7 GW of onshore wind, 15 GW of solar) belongs to the firm "Independents", as do
  firms with less than MIN_OWNER_SHARE of a zone. Batteries are split between Independents and
  InfrastructureFunds (ASSUMPTION: no owner data in the sources used).
"""
from __future__ import annotations

import argparse
import math
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

# heat-led share of a CHP CCGT that runs whatever the power price: GB's lowest half-hourly CCGT output in 2025 was
# 1.2 GW (NESO data via pv-magazine, "How Britain became Europe's solar sink", Jun 2026) against 3.96 GW of CHP
# CCGT in DUKES 5.11, so heat-led must-run is at most 1.2 / 3.96 = 0.30 (the plants can turn down further on
# auxiliary boilers than their minimum stable output, 0.45)
CHP_MIN_STABLE = 0.30

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "fleet"
RAW = OUT / "raw"
DUKES_511 = "https://assets.publishing.service.gov.uk/media/6a6a365b0ddb7e4831c629f3/DUKES_5.11.xlsx"
REGISTER = ROOT / "data" / "pypsagb_snapshot" / "cfd_strike_prices_by_round.csv"
BUSES = ROOT / "data" / "pypsagb_snapshot" / "zonal_buses.csv"
NATIONAL = ROOT / "data" / "history" / "gb_capacity.csv"
LCCC_UNITS = ROOT / "data" / "pypsagb_snapshot" / "lccc_cfd_units.csv"
CFD_STATIONS = OUT / "cfd_stations.csv"
VRE = ("wind_onshore", "solar")          # vintages from GB yearly additions, zones from the station list
STATION_TECHS = ("wind_offshore",)       # wind and solar built station by station (the list is complete)
FIRST_VINTAGE = {"wind_onshore": 2006, "solar": 2011}   # year standing for the 2011 stock
MIN_ZONE_SHARE = 0.03      # wind and solar: zones with less than this share of the listed capacity are dropped
MIN_ZONE_SHARE_REPD = 0.005   # the same for REPD's zone shares (all sites of 150 kW and more)
OWNERS = OUT / "owners.csv"
FRINGE = "Independents"
MIN_OWNER_SHARE = 0.05     # wind and solar: a firm with less than this share of a zone is merged into the fringe
BATTERY_OWNERS = {"Independents": 0.5, "InfrastructureFunds": 0.5}

BAND = {"wind_onshore": 4, "wind_offshore": 1, "solar": 4}      # years per vintage band; others 5
RO_LAST = {"wind_onshore": 2018, "wind_offshore": 2018, "solar": 2016, "biomass": 2018}
RO_YEARS, RO_SCHEME_END, CFD_YEARS = 20, 2037, 15
# The biomass conversions (Drax, Lynemouth): Renewables Obligation support for converted coal units
# ends on 31 March 2027, and so do the first CfDs of Lynemouth and one Drax unit. All of it is entered
# as RO to the end of 2026 (a CfD unit runs baseload in the same way). What follows, the low-carbon
# dispatchable CfDs to March 2031, is in ukabm.config.BIOMASS_CFD.
SUPPORT_END = {"biomass": 2026}
ROUND_ORDER = ["Investment Contract", "AR1", "AR2", "AR3", "AR4", "AR5", "AR6", "AR7", "AR7a"]
REGISTER_TECH = {"offshore": "wind_offshore", "offshore_scotland": "wind_offshore",
                 "offshore_permitted_reduction": "wind_offshore", "onshore": "wind_onshore",
                 "remote_island_wind": "wind_onshore", "solar": "solar"}
# contracts paid at negative prices (investment contracts always; rounds 2-3 unless six hours run negative)
PAID_NEGATIVE = {"Investment Contract", "AR1", "AR2", "AR3"}
# AR2 and AR3 are not paid in runs of 6 or more negative hours (BEIS 2020 AR4 consultation p. 45); investment
# contracts and AR1 are always paid (DECC 2015 consultation paras 50-52). paid_negative: 1 always, 2 six-hour rule
SIX_HOUR_RULE = {"AR2", "AR3"}
# LCCC portfolio (cfd_contract_portfolio_status.csv) -> model technology, register technology and round.
# LCCC lists AR7a (onshore wind, solar: DESNZ results of 10 Feb 2026) under "Allocation Round 7".
LCCC_TECH = {"Offshore Wind": "wind_offshore", "Onshore Wind": "wind_onshore",
             "Remote Island Wind": "wind_onshore", "Solar PV": "solar"}
LCCC_REGISTER_TECH = {"Offshore Wind": "offshore", "Onshore Wind": "onshore",
                      "Remote Island Wind": "remote_island_wind", "Solar PV": "solar"}
LCCC_ROUND = {**{f"Allocation Round {k}": f"AR{k}" for k in range(1, 8)}, "Investment Contract": "Investment Contract"}
MID_YEAR_MONTH = 6          # a CfD starting by the end of June pays from that calendar year, later from the next
COVER_TOLERANCE = 0.05      # contracts within 5 % of a station's capacity cover the whole station
# UK grid-scale battery power capacity at the end of each year, MW (DESNZ, DUKES 2026 Table 5.16)
BATTERY_MW = {2016: 0.0, 2017: 140.4, 2018: 633.0, 2019: 879.3, 2020: 1097.1, 2021: 1536.1, 2022: 2319.4,
              2023: 3820.2, 2024: 5209.9, 2025: 7511.6}
# Awarded capacity that will not be built under the listed contract (MW removed from the round):
# * AR4 offshore: Norfolk Boreas (1,396 MW) ceased in July 2023 (Vattenfall interim report, 20 July
#   2023); and 1,578.5 MW of AR4 projects moved to AR6 contracts under the "permitted reduction" rule
#   (DESNZ AR6 results, 3 Sept 2024), which the register lists again under AR6.
WITHDRAWN = {("AR4", "wind_offshore"): 1396.0 + 1578.5}


# --------------------------------------------------------------------------------------- reading
def _download(url: str, path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "ukabm-build-fleet"})
        with urllib.request.urlopen(req, timeout=120) as r:
            path.write_bytes(r.read())
    return path


def read_xlsx_sheet(path: Path, sheet: str) -> list[dict]:
    """Rows of one worksheet as {column letters: value}, without openpyxl (zip + XML)."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.parse(z.open("xl/sharedStrings.xml")).getroot().iter(ns + "si"):
                shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
        wb = ET.parse(z.open("xl/workbook.xml")).getroot()
        rels = {r.get("Id"): r.get("Target") for r in ET.parse(z.open("xl/_rels/workbook.xml.rels")).getroot()}
        target = next(rels[s.get(rns + "id")] for s in wb.iter(ns + "sheet") if s.get("name") == sheet).lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        out = []
        for row in ET.parse(z.open(target)).getroot().iter(ns + "row"):
            d = {}
            for c in row.iter(ns + "c"):
                col = re.sub(r"\d", "", c.get("r") or "")
                v = c.find(ns + "v")
                if c.get("t") == "inlineStr":
                    d[col] = "".join(t.text or "" for t in c.iter(ns + "t"))
                elif v is not None and v.text is not None:
                    d[col] = shared[int(v.text)] if c.get("t") == "s" else v.text
            out.append(d)
    return out


def stations(path: Path) -> pd.DataFrame:
    rows = read_xlsx_sheet(path, "5.11 Full list")
    i = next(k for k, d in enumerate(rows) if "Site Name" in d.values())
    hdr = rows[i]
    df = pd.DataFrame([{hdr[c].split("[")[0].strip(): v for c, v in d.items() if c in hdr} for d in rows[i + 1:]])
    df = df.rename(columns={"InstalledCapacity (MW)": "mw", "Year Commissioned": "year", "X-Coordinate": "x",
                            "Y-Coordinate": "y", "Site Name": "site", "Company Name": "company"})
    for c in ("mw", "year", "x", "y"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["site"] = df.site.astype(str).str.strip()
    return df[(df.Country != "Northern Ireland") & df.mw.notna()].reset_index(drop=True)


def model_tech(r) -> str | None:
    t, typ, fuel = r["Technology"], r["Type"], r["Primary Fuel"]
    if t == "Fossil Fuel":
        return "ccgt" if typ == "CCGT" else "ocgt"
    if t == "Bioenergy":
        return "biomass" if fuel == "Biomass" and r["mw"] >= 100 else None
    if t == "Wind":
        return "wind_offshore" if typ == "Offshore" else "wind_onshore"
    return {"Solar": "solar", "Hydro": "hydro", "Pumped Hydro": "pumped_hydro"}.get(t)


# ------------------------------------------------------------------------------------ geography
def osgb_to_lonlat(e, n):
    """National Grid easting/northing (m) to longitude/latitude (degrees) on the Airy ellipsoid.
    The OSGB36-WGS84 datum shift (about 100 m) is ignored: irrelevant for a nearest-of-20-zones match."""
    a, b, f0 = 6377563.396, 6356256.909, 0.9996012717
    lat0, lon0, n0, e0 = math.radians(49), math.radians(-2), -100000.0, 400000.0
    e2 = 1 - (b * b) / (a * a)
    nn = (a - b) / (a + b)
    lat, m = lat0, 0.0
    while abs(n - n0 - m) >= 1e-5:
        lat = (n - n0 - m) / (a * f0) + lat
        m = b * f0 * ((1 + nn + 1.25 * nn ** 2 + 1.25 * nn ** 3) * (lat - lat0)
                      - (3 * nn + 3 * nn ** 2 + 2.625 * nn ** 3) * math.sin(lat - lat0) * math.cos(lat + lat0)
                      + (1.875 * nn ** 2 + 1.875 * nn ** 3) * math.sin(2 * (lat - lat0)) * math.cos(2 * (lat + lat0))
                      - 35 / 24 * nn ** 3 * math.sin(3 * (lat - lat0)) * math.cos(3 * (lat + lat0)))
    s = math.sin(lat)
    nu = a * f0 / math.sqrt(1 - e2 * s * s)
    rho = a * f0 * (1 - e2) / (1 - e2 * s * s) ** 1.5
    eta2 = nu / rho - 1
    t = math.tan(lat)
    de = e - e0
    vii = t / (2 * rho * nu)
    viii = t / (24 * rho * nu ** 3) * (5 + 3 * t * t + eta2 - 9 * t * t * eta2)
    x = 1 / (math.cos(lat) * nu)
    xi = x / (6 * nu ** 2) * (nu / rho + 2 * t * t)
    xii = x / (120 * nu ** 4) * (5 + 28 * t * t + 24 * t ** 4)
    return math.degrees(lon0 + x * de - xi * de ** 3 + xii * de ** 5), math.degrees(lat - vii * de ** 2 + viii * de ** 4)


def nearest_zone(df: pd.DataFrame) -> pd.Series:
    buses = pd.read_csv(BUSES)
    ll = np.array([osgb_to_lonlat(x, y) if np.isfinite(x) and np.isfinite(y) else (np.nan, np.nan)
                   for x, y in zip(df.x, df.y)])
    d2 = (ll[:, 1][:, None] - buses.y.values[None]) ** 2 + ((ll[:, 0][:, None] - buses.x.values[None]) * 0.6) ** 2
    d2 = np.where(np.isnan(d2), np.inf, d2)
    return pd.Series(np.where(np.isfinite(d2.min(1)), buses.name.values[d2.argmin(1)], ""), index=df.index)


# -------------------------------------------------------------------------------------- support
def register(fleet_year: int, withdrawn: bool = True) -> pd.DataFrame:
    """The register's wind and solar rows: round, register technology, delivery year, model technology,
    MW and strike (2012 prices); without the capacity known to be withdrawn (WITHDRAWN) unless
    *withdrawn* is False."""
    r = pd.read_csv(REGISTER)
    r = r[r.technology.isin(REGISTER_TECH) & r.cfd_round.isin(ROUND_ORDER) & (r.capacity_mw > 0)].copy()
    r["tech"] = r.technology.map(REGISTER_TECH)
    r["delivery_year"] = r.delivery_year.astype(str)
    r["delivery_start"] = r.delivery_year.str[:4].astype(int)
    r["online"] = r.delivery_start + 1                                    # 2026-27 -> 2027
    r["order"] = r.cfd_round.map(ROUND_ORDER.index)
    r = r.rename(columns={"capacity_mw": "mw", "strike_price_gbp_per_mwh_2012": "strike_2012"})
    r = r.sort_values(["order", "online"]).reset_index(drop=True)
    for (rnd, tech), cut in (WITHDRAWN.items() if withdrawn else []):   # remove withdrawn capacity from the round
        for i in r.index[(r.cfd_round == rnd) & (r.tech == tech)]:
            take = min(cut, r.at[i, "mw"])
            r.at[i, "mw"] -= take
            cut -= take
    return r[r.mw > 0][["cfd_round", "technology", "delivery_year", "tech", "online", "delivery_start", "mw",
                        "strike_2012", "order", "notes"]].reset_index(drop=True)


def lccc_units(src: Path | str | None = None) -> pd.DataFrame:
    """LCCC's wind and solar CfD units: id, name, round, technology, status, expected start, maximum
    contract capacity (MW), first settlement date with CfD generation and BM units. Read from the
    extract LCCC_UNITS, which is first rebuilt from PyPSA-GB's data/market/lccc folder *src* if given."""
    if src is not None:
        src = Path(src)
        p = pd.read_csv(src / "cfd_contract_portfolio_status.csv", encoding="latin-1")
        g = pd.read_csv(src / "actual_cfd_generation_and_payments.csv",
                        usecols=["Settlement_Date", "CfD_ID", "CFD_Generation_MWh"])
        g = g[g.CFD_Generation_MWh > 0]
        first = pd.to_datetime(g.Settlement_Date.str[:10]).groupby(g.CfD_ID).min()
        bmu = pd.read_csv(src / "cfd_to_bm_unit_mapping.csv").groupby("CFD_Id").BMU_Id.agg(
            lambda s: ";".join(sorted(set(s))))
        u = pd.DataFrame({"cfd_id": p.CFD_ID, "name": p.Name_of_CFD_Unit, "round": p.Allocation_Round,
                          "technology": p.Technology_Type, "status": p.Status,
                          "expected_start": p.Expected_Start_Date.str[:10], "mw": p.Maximum_Contract_Capacity_MW})
        u["first_generation"] = u.cfd_id.map(first).dt.strftime("%Y-%m-%d")
        u["bm_units"] = u.cfd_id.map(bmu)
        u[u.technology.isin(LCCC_TECH)].sort_values("cfd_id").to_csv(LCCC_UNITS, index=False)
    u = pd.read_csv(LCCC_UNITS)
    for c in ("expected_start", "first_generation"):
        u[c] = pd.to_datetime(u[c])
    u["bm_units"] = u.bm_units.fillna("")
    return u


def cfd_start_year(date) -> int:
    """The first model year a CfD pays: the calendar year it starts in if it starts by the end of June
    (MID_YEAR_MONTH), otherwise the next year (the model's years are calendar years; a part year
    rounds to the nearer)."""
    d = pd.Timestamp(date)
    return int(d.year + (d.month > MID_YEAR_MONTH))


def strike_of(reg: pd.DataFrame, rnd: str, reg_tech: str, tech: str, delivery_year: str = "", note: str = "") -> float:
    """Strike (GBP/MWh, 2012 prices) of a contract: its register row if the delivery year (and, where a
    year has several rows, a phrase of the row's notes) is known, else the capacity-weighted strike of
    its round and register technology (or model technology)."""
    rows = reg[(reg.cfd_round == rnd) & (reg.technology == reg_tech)]
    if delivery_year:
        rows = rows[rows.delivery_year == delivery_year]
        if note:
            rows = rows[rows.notes.str.contains(note, regex=False)]
        if rows.empty:
            raise ValueError(f"no register row {rnd} {reg_tech} {delivery_year} {note} (data/fleet/cfd_stations.csv)")
    if rows.empty:
        rows = reg[(reg.cfd_round == rnd) & (reg.tech == tech)]
    return float(np.average(rows.strike_2012, weights=rows.mw)) if len(rows) else float("nan")


def contracts(units: pd.DataFrame, fleet_year: int) -> pd.DataFrame:
    """The LCCC units that are not terminated, with model technology, round, the DUKES site(s) they
    are and their register row (data/fleet/cfd_stations.csv: delivery year, and a phrase of the row's
    notes where the year has several rows), strike (2012 prices), start date (first
    CfD generation, else the expected start) and first year paid (cfd_start_year)."""
    reg = register(fleet_year, withdrawn=False)
    m = pd.read_csv(CFD_STATIONS, keep_default_na=False, dtype=str).set_index("cfd_id")
    missing = set(m.index) - set(units.cfd_id)
    if missing:
        raise ValueError(f"cfd_stations.csv names units not in the LCCC extract: {sorted(missing)}")
    u = units[(units.status != "Terminated") & units.technology.isin(LCCC_TECH)].copy()
    u["tech"] = u.technology.map(LCCC_TECH)
    rnd = u["round"].map(LCCC_ROUND)
    u["cfd_round"] = rnd.where(~((rnd == "AR7") & (u.tech != "wind_offshore")), "AR7a")
    u = u[u.cfd_round.notna()].copy()
    u["site"] = u.cfd_id.map(m.site).fillna("")
    reg_tech = u.cfd_id.map(m.register_technology).replace("", np.nan)
    u["reg_tech"] = reg_tech.fillna(u.technology.map(LCCC_REGISTER_TECH))
    u["delivery_year"] = u.cfd_id.map(m.delivery_year).fillna("")
    u["register_note"] = u.cfd_id.map(m.register_note).fillna("")
    u["start_date"] = u.first_generation.fillna(u.expected_start)
    u = u[u.start_date.notna()].copy()
    u["cfd_start"] = u.start_date.map(cfd_start_year)
    u["strike_2012"] = [strike_of(reg, r.cfd_round, r.reg_tech, r.tech, r.delivery_year, r.register_note) for r in u.itertuples()]
    u["paid_negative"] = u.cfd_round.isin(PAID_NEGATIVE).astype(int) + u.cfd_round.isin(SIX_HOUR_RULE).astype(int)
    return u.reset_index(drop=True)


def other_support(s: dict, mw: float) -> dict:
    """*mw* of station or vintage *s* without a CfD: RO if commissioned by RO_LAST, else merchant."""
    tech, year = s["tech"], int(s["year"])
    if tech in RO_LAST and year <= RO_LAST[tech]:
        return {**s, "mw": mw, "support": "ro", "strike_2012": 0.0, "paid_negative": 0, "cfd_start": 0,
                "support_end": min(year + RO_YEARS - 1, RO_SCHEME_END - 1, SUPPORT_END.get(tech, 9999))}
    return {**s, "mw": mw, "support": "merchant", "strike_2012": 0.0, "paid_negative": 0, "cfd_start": 0,
            "support_end": 0}


def split_station(stn: dict, cons: pd.DataFrame):
    """Support rows of one station (*stn*: tech, year, mw, zone, owner) that holds the CfD units *cons*:
    the units in order of start date up to the station's capacity, the rest RO or merchant
    (other_support). Units within COVER_TOLERANCE of the station's capacity cover all of it, in
    proportion to their contract capacity. Returns (rows, {cfd_id: contract MW placed})."""
    cons = cons.sort_values(["start_date", "cfd_id"])
    total, cap = float(cons.mw.sum()), float(stn["mw"])
    covers = abs(total - cap) <= COVER_TOLERANCE * max(total, cap)
    rows, placed, left = [], {}, cap
    for c in cons.itertuples():
        take = c.mw * cap / total if covers else min(left, c.mw)
        if take <= 1e-6:
            continue
        rows.append({**stn, "mw": take, "support": "cfd", "strike_2012": c.strike_2012, "cfd_start": int(c.cfd_start),
                     "support_end": int(c.cfd_start) + CFD_YEARS - 1, "paid_negative": int(c.paid_negative)})
        placed[c.cfd_id] = float(c.mw) if covers else take
        left -= take
    if not covers and left > 1e-6:
        rows.append(other_support(stn, left))
    return rows, placed


def assign_support(st: pd.DataFrame, units: pd.DataFrame, fleet_year: int):
    """Support of the listed stations held station by station: every station of STATION_TECHS and every
    listed station that holds a CfD (by project, data/fleet/cfd_stations.csv); and the CfD units with
    generation by the end of *fleet_year* that are not on a listed station (placed in their
    technology's zones). Returns (station rows, unlisted CfD rows, indices of st used,
    {cfd_id: MW placed on the fleet})."""
    rows, placed, used = [], {}, set()
    on_site = units[units.site != ""]
    seen = {}
    for sites, g in on_site.groupby("site"):
        names = sites.split(";")
        for n in names:                                  # a station belongs to one project
            if n in seen and seen[n] != sites:
                raise ValueError(f"station {n} named in two projects of cfd_stations.csv")
            seen[n] = sites
        if g.tech.nunique() != 1:
            raise ValueError(f"CfD units of {sites} have different technologies")
        s = st[st.site.isin(names) & (st.tech == g.tech.iloc[0])]
        if s.empty:
            continue                                     # not built by the fleet year: pipeline
        used |= set(s.index)
        big = s.loc[s.mw.idxmax()]
        stn = dict(tech=big.tech, zone=big.zone, owner=big.owner, mw=float(s.mw.sum()),
                   year=int(round(np.average(s.year, weights=s.mw))))
        part, got = split_station(stn, g)
        rows += part
        placed.update(got)
    for i, s in st[st.tech.isin(STATION_TECHS)].iterrows():
        if i not in used:
            rows.append(other_support(dict(tech=s.tech, zone=s.zone, owner=s.owner, year=int(s.year)), float(s.mw)))
    live = units[~units.cfd_id.isin(placed) & (units.first_generation <= pd.Timestamp(f"{fleet_year}-12-31"))]
    if live.tech.isin(STATION_TECHS).any():
        raise ValueError("CfD units with generation but no listed station (add them to cfd_stations.csv): "
                         + ", ".join(live[live.tech.isin(STATION_TECHS)].name))
    unlisted = []
    for c in live.itertuples():
        unlisted.append(dict(tech=c.tech, year=int(c.first_generation.year), mw=float(c.mw), support="cfd",
                             strike_2012=c.strike_2012, cfd_start=int(c.cfd_start),
                             support_end=int(c.cfd_start) + CFD_YEARS - 1, paid_negative=int(c.paid_negative)))
        placed[c.cfd_id] = float(c.mw)
    return rows, unlisted, used, placed


def take_from(reg: pd.DataFrame, c, mw: float):
    """Remove *mw* of contract *c* from the register: its own row if named (delivery year), then the rows
    of its round and register technology, then of its round and model technology, earliest first."""
    rnd = reg.cfd_round == c.cfd_round
    for sel in ((reg.technology == c.reg_tech) & (reg.delivery_year == c.delivery_year),
                reg.technology == c.reg_tech, reg.tech == c.tech):
        for i in reg.index[rnd & sel].sort_values():     # register rows are sorted by delivery year
            take = min(mw, reg.at[i, "mw"])
            reg.at[i, "mw"] -= take
            mw -= take
            if mw <= 1e-9:
                return


def pipeline_left(units: pd.DataFrame, placed: dict, fleet_year: int) -> pd.DataFrame:
    """Register capacity contracted but not built: the register less what is placed on the fleet, at
    most the LCCC capacity of each round and technology that is neither terminated nor placed."""
    reg = register(fleet_year)
    for c in units[units.cfd_id.isin(placed)].itertuples():
        take_from(reg, c, placed[c.cfd_id])
    unbuilt = (units.mw - units.cfd_id.map(placed).fillna(0.0)).clip(lower=0.0).groupby(
        [units.cfd_round, units.tech]).sum()
    for (rnd, tech), g in reg.groupby(["cfd_round", "tech"]):
        excess = g.mw.sum() - float(unbuilt.get((rnd, tech), 0.0))
        for i in g.sort_values("delivery_start", ascending=False).index:     # latest delivery years first
            if excess <= 1e-6:
                break
            cut = min(excess, reg.at[i, "mw"])
            reg.at[i, "mw"] -= cut
            excess -= cut
    return reg[reg.mw > 1e-6]


# ---------------------------------------------------------------------------------------- build
def build(fleet_year: int = 2025, lccc: Path | str | None = None):
    st = stations(_download(DUKES_511, RAW / "DUKES_5.11.xlsx"))
    st["tech"] = st.apply(model_tech, axis=1)
    st = st[st.tech.notna() & (st.year <= fleet_year)].copy()
    st["year"] = st.year.fillna(st.groupby("tech").year.transform("median")).astype(int)
    st["zone"] = nearest_zone(st)
    firm_of = pd.read_csv(OWNERS).set_index("company").firm
    st["owner"] = st.company.map(firm_of).fillna(FRINGE)
    # heat-led CHP CCGTs (DUKES 5.11 "CHP" = Yes: Grain, VPI Immingham, Saltend, Fellside, 3.96 GW): the
    # minimum stable output runs for the heat customer whatever the power price (support "chp": must-run in the
    # market); the rest of the station is a flexible CCGT. Minimum stable share as config.INFLEXIBILITY.
    st["chp_heat"] = 0
    if "CHP" in st.columns:
        chp = (st.tech == "ccgt") & st["CHP"].astype(str).str.strip().str.lower().str.startswith("y")
        heat = st[chp].assign(mw=st.loc[chp, "mw"] * CHP_MIN_STABLE, chp_heat=1)
        st.loc[chp, "mw"] = st.loc[chp, "mw"] * (1 - CHP_MIN_STABLE)
        st = pd.concat([st, heat], ignore_index=True)
    listed = st[st.tech.isin(VRE)].groupby(["tech", "zone", "owner"]).mw.sum()     # station list, by firm
    units = contracts(lccc_units(lccc), fleet_year)
    held, unlisted, used, placed = assign_support(st, units, fleet_year)
    # onshore wind and solar: national vintages, zones from the station list; CfD stations and units
    # in their own zone (or the technology's zones) and out of the yearly additions of their year
    zs_of = {}
    repd = ROOT / "data" / "external" / "repd_zone_mw.csv"
    for tech in VRE:
        if repd.exists():
            # all operational GB sites of 150 kW and more (REPD; scripts/build_repd_zones.py): the station list
            # covers major producers only, which put 12.5 GW of onshore wind in the Scottish zones against REPD's 9.5
            r = pd.read_csv(repd)
            zs = r[r.tech == tech].set_index("zone").mw
            zs = zs[zs / zs.sum() >= MIN_ZONE_SHARE_REPD]
        else:
            zs = st[st.tech == tech].groupby("zone").mw.sum()
            zs = zs[zs / zs.sum() >= MIN_ZONE_SHARE]
        zs_of[tech] = zs / zs.sum()
    cfd_vre = ([{**r, "zshare": pd.Series({r["zone"]: 1.0})} for r in held if r["tech"] in VRE]
               + [{**r, "zshare": zs_of[r["tech"]]} for r in unlisted])
    carve = pd.DataFrame(cfd_vre).groupby(["tech", "year"]).mw.sum() if cfd_vre else pd.Series(dtype=float)
    nat = pd.read_csv(NATIONAL)
    vre_rows = []
    for tech in VRE:
        s = nat[nat.tech == tech].set_index("year").mw.sort_index()
        s = s[s.index <= fleet_year]
        add = s.diff().clip(lower=0)
        add.iloc[0] = s.iloc[0]
        for year, mw in add.items():
            mw = float(mw) - float(carve.get((tech, int(year)), 0.0))
            if mw < -1e-6:
                raise ValueError(f"{tech} {year}: CfD capacity exceeds the year's additions by {-mw:.0f} MW")
            y = FIRST_VINTAGE[tech] if year == add.index[0] else int(year)
            if mw > 1e-6:
                vre_rows.append({**other_support(dict(tech=tech, year=y), mw), "zshare": zs_of[tech]})
    missed = set(carve.index) - {(t, int(y)) for t in VRE for y in nat[nat.tech == t].year if y <= fleet_year}
    if missed:
        raise ValueError(f"CfD capacity in years without GB additions: {sorted(missed)}")
    rest = [{**other_support(dict(tech=s.tech, year=int(s.year), zone=s.zone, owner=s.owner), float(s.mw)),
             **({"support": "chp", "support_end": 0} if int(s.get("chp_heat", 0)) else {})}
            for _, s in st[~st.tech.isin(VRE + STATION_TECHS)].iterrows()]
    st = pd.concat([pd.DataFrame(rest + [r for r in held if r["tech"] not in VRE]),
                    pd.DataFrame(vre_rows + cfd_vre)], ignore_index=True)
    # spread the onshore wind and solar rows over their zones
    parts = [st[~st.tech.isin(VRE)]]
    for _, r in st[st.tech.isin(VRE)].iterrows():
        for zone, share in r.zshare.items():
            parts.append(pd.DataFrame([{**r.drop("zshare"), "zone": zone, "mw": r.mw * share}]))
    st = pd.concat(parts, ignore_index=True).drop(columns="zshare", errors="ignore")
    # owners of onshore wind and solar: each zone's capacity shared among the firms listed there, the rest
    # to the fringe (offshore wind and thermal plant keep their station's firm)
    parts = [st[~st.tech.isin(VRE)]]
    for (tech, zone), g in st[st.tech.isin(VRE)].groupby(["tech", "zone"]):
        total = g.mw.sum()
        q = listed.get((tech, zone), pd.Series(dtype=float)) if (tech, zone) in listed.index.droplevel(2) else pd.Series(dtype=float)
        q = q * min(1.0, total / q.sum()) if len(q) and q.sum() > 0 else q
        share = (q / total).to_dict()
        small = [o for o, s in share.items() if s < MIN_OWNER_SHARE and o != FRINGE]
        for o in small:
            share.pop(o)
        share[FRINGE] = 1.0 - sum(s for o, s in share.items() if o != FRINGE)
        for owner, s in share.items():
            if s > 1e-9:
                parts.append(g.assign(owner=owner, mw=g.mw * s))
    st = pd.concat(parts, ignore_index=True)
    width = st.tech.map(BAND).fillna(5).astype(int)
    st["band"] = (st.year // width) * width
    rows = []
    for (tech, zone, band, support, neg, start, owner), g in st.groupby(
            ["tech", "zone", "band", "support", "paid_negative", "cfd_start", "owner"]):
        mw = g.mw.sum()
        rows.append(dict(tech=tech, zone=zone, owner=owner, online=int(round((g.year * g.mw).sum() / mw)), mw=mw, support=support,
                         paid_negative=int(neg),
                         strike_2012=round((g.strike_2012 * g.mw).sum() / mw, 2),
                         support_end=int(round((g.support_end * g.mw).sum() / mw)) if support != "merchant" else 0,
                         cfd_start=int(start)))
    years = sorted(BATTERY_MW)
    # batteries' zones: the shares of operational GB battery sites in REPD (data/external/repd_zone_mw.csv), when
    # present; else no zone (the model then uses its main demand zones)
    repd = ROOT / "data" / "external" / "repd_zone_mw.csv"
    bz = {"": 1.0}
    if repd.exists():
        r = pd.read_csv(repd)
        zs = r[r.tech == "battery"].set_index("zone").mw
        zs = zs[zs / zs.sum() >= MIN_ZONE_SHARE_REPD]
        if len(zs):
            bz = (zs / zs.sum()).to_dict()
    for y0, y1 in zip(years[:-1], years[1:]):
        if y1 <= fleet_year and BATTERY_MW[y1] > BATTERY_MW[y0]:
            for owner, s in BATTERY_OWNERS.items():
                for zone, zsh in bz.items():
                    rows.append(dict(tech="battery", zone=zone, owner=owner, online=y1,
                                     mw=(BATTERY_MW[y1] - BATTERY_MW[y0]) * s * zsh,
                                     support="merchant", paid_negative=0, strike_2012=0.0, support_end=0, cfd_start=0))
    fleet = pd.DataFrame(rows)
    fleet = fleet[fleet.mw >= 0.05].copy()          # slivers of a small CfD unit split over zones and firms
    fleet["share"] = fleet.mw / fleet.groupby("tech").mw.transform("sum")
    fleet = fleet.sort_values(["tech", "online", "zone", "owner", "support", "cfd_start"]).reset_index(drop=True)
    # contracted pipeline: register capacity not on the fleet, placed like the existing fleet of its technology
    left = pipeline_left(units, placed, fleet_year)
    left = left.assign(online=left.online.clip(lower=fleet_year + 1))     # late projects: next year
    pipe = left.groupby(["tech", "online", "cfd_round"], as_index=False).agg(
        mw=("mw", "sum"), strike_2012=("strike_2012", lambda s: float(np.average(s, weights=left.loc[s.index, "mw"]))))
    pipe["support_end"] = pipe.online + CFD_YEARS - 1
    pipe["paid_negative"] = pipe.cfd_round.isin(PAID_NEGATIVE).astype(int) + pipe.cfd_round.isin(SIX_HOUR_RULE).astype(int)
    return fleet, pipe.round({"mw": 1, "strike_2012": 2}), st


SCOTLAND = {"Z1_1", "Z1_2", "Z1_3", "Z1_4", "Z2", "Z3", "Z4", "Z5", "Z6"}   # zone buses north of the border


# Drax unit 4: converted after the RO grandfathering, its ROCs are capped at 125,000 a year per RO-eligible unit
# (DESNZ 2018 government response on biomass conversion costs, p.7; Drax announcement 20 Aug 2018: the cap applies to
# "incremental ROCs attributable to additional unit conversions"), about 2 % of its output; it "operates partly on RO
# credits and partly in the balancing market" (Argus Biomass Markets, 15 Jan 2025, p.9). It is entered as merchant.
# (Drax unit 1 and Lynemouth hold investment-contract CfDs to March 2027 and stay entered as RO: both run baseload, and
# at 2025 costs a CfD unit's offer, SRMC - (strike - season-ahead reference), is within about GBP 10 of the RO offer.)
DRAX_ROC_CAPPED_MW = 645.0


def cap_roc_units(fleet: pd.DataFrame) -> pd.DataFrame:
    """Move DRAX_ROC_CAPPED_MW of Drax's RO biomass to merchant support (Drax unit 4)."""
    m = (fleet.tech == "biomass") & (fleet.owner == "Drax") & (fleet.support == "ro")
    if not m.any() or "merchant" in set(fleet.loc[(fleet.tech == "biomass") & (fleet.owner == "Drax"), "support"]):
        return fleet
    i = fleet[m].index[0]
    mw = min(DRAX_ROC_CAPPED_MW, float(fleet.at[i, "mw"]))
    row = fleet.loc[i].copy()
    row["mw"], row["support"], row["support_end"] = mw, "merchant", 0
    tot = float(fleet.loc[fleet.tech == "biomass", "mw"].sum())       # before the split: the split keeps the total
    fleet.at[i, "mw"] = float(fleet.at[i, "mw"]) - mw
    if "share" in fleet.columns:          # share of the technology's MW, as the other rows
        row["share"] = mw / tot
        fleet.at[i, "share"] = float(fleet.at[i, "mw"]) / tot
    return pd.concat([fleet, row.to_frame().T], ignore_index=True)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--lccc", default=None, help="PyPSA-GB data/market/lccc folder: rebuild the LCCC extract first")
    a = p.parse_args()
    fleet, pipe, st = build(a.year, a.lccc)
    fleet = cap_roc_units(fleet)
    OUT.mkdir(parents=True, exist_ok=True)
    fleet.round({"mw": 1, "share": 6}).to_csv(OUT / f"fleet_{a.year}.csv", index=False)
    pipe.to_csv(OUT / f"pipeline_{a.year}.csv", index=False)
    pd.set_option("display.width", 200)
    print("station list, GB MW by technology and support:")
    print(st.pivot_table(index="tech", columns="support", values="mw", aggfunc="sum", fill_value=0).round(0))
    vre = st[st.tech.isin(VRE + STATION_TECHS)]
    paid = vre.assign(paid=np.where((vre.support == "cfd") & (vre.cfd_start > a.year), "cfd_later", vre.support))
    print(f"\nwind and solar by support paid in {a.year} (cfd_later: a CfD that starts after {a.year}), MW:")
    print(paid.pivot_table(index="tech", columns="paid", values="mw", aggfunc="sum", fill_value=0).round(0))
    sc = paid[(paid.tech == "wind_offshore") & paid.zone.isin(SCOTLAND)]
    print(f"\nScottish offshore wind by support paid in {a.year}, MW:")
    print(sc.groupby("paid").mw.sum().round(0).to_string())
    print("\nby commissioning period:")
    st["period"] = pd.cut(st.year, [0, 1999, 2009, 2014, 2019, 2030], labels=["<2000", "2000-09", "2010-14", "2015-19", "2020-"])
    print(st.pivot_table(index="tech", columns="period", values="mw", aggfunc="sum", fill_value=0, observed=False).round(0))
    print("\nfleet by firm, GW (station list scaled to shares; totals are set in ukabm.config):")
    print((fleet.pivot_table(index="owner", columns="tech", values="mw", aggfunc="sum", fill_value=0) / 1e3).round(1).to_string())
    print(f"\n{len(fleet)} fleet rows; contracted pipeline (MW):")
    print(pipe.to_string(index=False))


if __name__ == "__main__":
    main()
