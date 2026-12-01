"""Comparison of model output with GB outturn (data/outturn/gb_annual_outturn.csv).

The outturn file is built from NESO's historic generation mix (generation by fuel incl. embedded
wind/solar estimates, NESO carbon intensity) and Elexon (MID price, interconnector flows); see
scripts/fetch_outturn.py.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

OUTTURN = Path(__file__).resolve().parents[1] / "data" / "outturn" / "gb_annual_outturn.csv"
CONSTRAINTS = OUTTURN.with_name("gb_constraints.csv")   # hand-entered from cited reports

# (label, model column or callable on the annual record, outturn column)
METRICS = [
    # the model clears a day-ahead market: its like-for-like comparator is the GB day-ahead auction price, LCCC's
    # IMRP (volume-weighted EPEX 60-minute and N2EX hourly auctions; data/outturn/imrp_hourly.csv)
    ("day-ahead price, mean vs IMRP (GBP/MWh)", "price_mean", "price_da_mean"),
    ("day-ahead price p05 vs IMRP (GBP/MWh)", "price_p05", "price_da_p05"),
    ("day-ahead price p50 vs IMRP (GBP/MWh)", "price_p50", "price_da_p50"),
    ("day-ahead price p95 vs IMRP (GBP/MWh)", "price_p95", "price_da_p95"),
    ("day-ahead negative-price hours vs IMRP", "hours_negative", "price_da_negative_hours"),
    # Ofgem's monthly day-ahead baseload series (an OTC day-ahead product, source not named): GBP 3 above IMRP in 2025
    ("price, mean vs Ofgem day-ahead baseload (GBP/MWh)", "price_mean", "power_day_ahead_nominal"),
    # MID (Elexon Market Index Data) is near-delivery intraday trading: EPEX half-hour to 4-hour products traded
    # within 8 hours of the submission deadline, the day-ahead auction excluded (Elexon MIDS review 2023). Its
    # like-for-like model price is the intraday price; the day-ahead rows against MID are kept as before, labelled
    ("intraday price, mean vs MID (GBP/MWh)", "intraday_price_mean", "price_mid_mean"),
    ("intraday price p05 vs MID (GBP/MWh)", "intraday_price_p05", "price_mid_p05"),
    ("intraday price p50 vs MID (GBP/MWh)", "intraday_price_p50", "price_mid_p50"),
    ("intraday price p95 vs MID (GBP/MWh)", "intraday_price_p95", "price_mid_p95"),
    ("intraday negative-price hours vs MID", "intraday_price_negative_hours", "price_mid_negative_hours"),
    ("day-ahead price, time-weighted mean vs MID (not like-for-like) (GBP/MWh)", "price_mean", "price_mid_mean"),
    ("day-ahead price, model demand-weighted vs MID volume-weighted (not like-for-like) (GBP/MWh)", "price_twa",
     "price_mid_volume_weighted"),
    ("day-ahead price p05 vs MID (not like-for-like) (GBP/MWh)", "price_p05", "price_mid_p05"),
    ("day-ahead price p50 vs MID (not like-for-like) (GBP/MWh)", "price_p50", "price_mid_p50"),
    ("day-ahead price p95 vs MID (not like-for-like) (GBP/MWh)", "price_p95", "price_mid_p95"),
    ("day-ahead negative-price hours vs MID (not like-for-like)", "hours_negative", "price_mid_negative_hours"),
    ("carbon intensity, NESO basis (g/kWh)", "intensity_neso_g_kwh", "ci_neso_genweighted"),
    ("carbon intensity, NESO basis, after BM redispatch (g/kWh)", "intensity_neso_post_bm_g_kwh", "ci_neso_genweighted"),
    ("carbon intensity, direct combustion (g/kWh)", "intensity_g_kwh", None),
    ("constraint cost (GBP bn)", "constraint_cost_bn", "constraint_cost_bn"),
    # NESO's thermal constraint cost (Constraint breakdown), every year; includes BM premia
    ("thermal constraint cost, NESO (GBP bn)", "constraint_cost_bn", "neso_thermal_cost_bn"),
    ("constraint cost excl. BM premia (GBP bn)", "constraint_cost_bn",
     lambda o: o["constraint_cost_bn"] - o["constraint_premia_bn"]),
    ("renewable curtailment in BM (TWh)", "curtailment_twh", "renewable_turndown_twh"),
    ("gas (CCGT+OCGT) (TWh)", lambda r: r["gen_ccgt"] + r["gen_ocgt"] + r.get("gen_gas_ccs", 0.0), "gen_gas"),
    ("wind and solar, available (TWh)", lambda r: r["gen_wind_onshore"] + r["gen_wind_offshore"] + r["gen_solar"],
     lambda o: o["gen_wind"] + o["gen_solar"] + o.get("wind_turned_down_twh", float("nan"))),
    ("nuclear (TWh)", "gen_nuclear", "gen_nuclear"),
    ("wind incl. embedded (TWh)", lambda r: r["gen_wind_onshore"] + r["gen_wind_offshore"], "gen_wind"),
    ("gas after BM redispatch (TWh)", lambda r: r["gen_ccgt"] + r["gen_ocgt"] + r["bm_net_ccgt"] + r["bm_net_ocgt"],
     "gen_gas"),
    ("wind after BM redispatch (TWh)", lambda r: r["gen_wind_onshore"] + r["gen_wind_offshore"]
     + r["bm_net_wind_onshore"] + r["bm_net_wind_offshore"], "gen_wind"),
    ("solar (TWh)", "gen_solar", "gen_solar"),
    ("biomass (TWh)", "gen_biomass", "gen_biomass"),
    ("hydro (TWh)", "gen_hydro", "gen_hydro"),
    # NESO's STORAGE is the pumped-storage fleet only; batteries are not in the mix
    ("pumped storage discharge (TWh)", "gen_pumped_hydro", "gen_storage"),
    ("coal (TWh)", lambda r: r.get("gen_coal", 0.0), "gen_coal"),
    ("other (CHP, waste, oil) (TWh)", lambda r: r.get("gen_other", 0.0), "gen_other"),
    ("imports after balancing (TWh; metered basis)", "imports_after_balancing_twh", "ic_imports_twh"),
    ("exports after balancing (TWh; metered basis)", "exports_after_balancing_twh", "ic_exports_twh"),
    ("net imports after balancing and counter-trades (TWh; metered basis)", "net_imports_metered_twh", "ic_net_imports_twh"),
    ("imports (TWh)", "gen_imports", "ic_imports_twh"),
    ("exports (TWh)", "export_twh", "ic_exports_twh"),
    ("net imports (TWh)", lambda r: r["gen_imports"] - r["export_twh"], "ic_net_imports_twh"),
    ("total supply incl. imports (TWh)", "gen_total", "gen_total"),
    # balancing (README item 58), against Elexon's hourly system price and net imbalance volume
    ("imbalance volume, sd (GW)", "imbalance_sd_gw", "niv_sd_gw"),
    ("imbalance price, mean (GBP/MWh)", "imbalance_price_mean", "sp_mean"),
    ("imbalance price p05 (GBP/MWh)", "imbalance_price_p05", "sp_p05"),
    ("imbalance price p95 (GBP/MWh)", "imbalance_price_p95", "sp_p95"),
    # self-dispatch stage 2 (docs/self_dispatch.md): imbalance price against the market price by direction
    # like-for-like: Elexon's system price - MID against the model's imbalance price - intraday price
    ("imbalance price - intraday, system short (GBP/MWh; Elexon: system price - MID)", "imbalance_spread_id_short", "sp_mid_short"),
    ("imbalance price - intraday, system long (GBP/MWh; Elexon: system price - MID)", "imbalance_spread_id_long", "sp_mid_long"),
    ("imbalance price - day-ahead, system short (not like-for-like; Elexon: - MID)", "imbalance_spread_short", "sp_mid_short"),
    ("imbalance price - day-ahead, system long (not like-for-like; Elexon: - MID)", "imbalance_spread_long", "sp_mid_long"),
    ("imbalance volume, mean (MW, + short; Elexon NIV)", "imbalance_mean_mw", "niv_mean_mw"),
    ("imbalance volume, share of hours long", "imbalance_long_share", "niv_long_share"),
    ("intraday traded volume (TWh; Elexon: MID volume, EPEX near delivery)", "vol_intraday_twh", "mid_volume_twh"),
    # NESO's balancing costs and volumes by category (data/outturn/neso_balancing_daily.csv, calendar years)
    ("balancing cost, total (GBP bn; model: BSUoS cost; NESO: all categories)",
     lambda r: r["bsuos_gbp_mwh"] * r["demand_twh"] / 1e3, "neso_balancing_total_bn"),
    ("constraints incl. inertia (GBP bn; NESO constraints category: thermal, voltage, inertia, largest loss)",
     lambda r: np.nansum([r.get("constraint_cost_bn", np.nan), r.get("inertia_bm_pay_bn", 0.0), r.get("stability_payments_bn", 0.0)]),
     "neso_cost_constraints_bn"),
    ("reserve and response (GBP bn; NESO positive + negative reserve + frequency control)", "ancillary_payments_bn",
     lambda o: o["neso_cost_positive_reserve_bn"] + o["neso_cost_negative_reserve_bn"] + o["neso_cost_frequency_control_bn"]),
    ("energy balancing, net (GBP bn; NESO energy imbalance)", "bm_payments_bn", "neso_cost_energy_imbalance_bn"),
    ("constraint turn-down (TWh; NESO constraint bids)",
     lambda r: -sum(min(float(v), 0.0) for k, v in r.items() if k.startswith("bm_net_") and np.isfinite(v)),
     lambda o: -o["neso_volume_constraint_bids_twh"]),
    ("constraint turn-up (TWh; NESO constraint offers)",
     lambda r: sum(max(float(v), 0.0) for k, v in r.items() if k.startswith("bm_net_") and np.isfinite(v)),
     "neso_volume_constraint_offers_twh"),
]
# Turn-up and turn-down by technology in the network stage against Elexon's system-flagged acceptances
# (data/outturn/bm_volumes_by_type_<year>.csv; system-flagged actions are mostly constraints, also some reserve)
_SO_TECHS = [("CCGT", ("ccgt",), "CCGT"), ("wind", ("wind_onshore", "wind_offshore"), "WIND"),
             ("pumped storage", ("pumped_hydro",), "PS"), ("batteries", ("battery",), "battery"),
             ("biomass", ("biomass",), "BIOMASS"), ("hydro", ("hydro",), "NPSHYD")]
for _name, _techs, _cls in _SO_TECHS:
    for _side, _word in (("up", "turn-up"), ("down", "turn-down")):
        METRICS.append((f"constraint {_word}, {_name} (TWh; Elexon system-flagged)",
                        lambda r, t=_techs, sd=_side: (sum(float(r.get(f"constraint_{x}_{sd}_twh", np.nan)) for x in t)),
                        f"so_{_side}_{_cls}_twh"))
# NESO's own trades on the interconnectors for constraints (the model's network stage counter-trades) against Elexon
# DISBSAD, system-flagged (data/outturn/neso_ic_trades_<year>.csv, scripts/fetch_neso_ic_trades.py)
METRICS += [
    ("NESO interconnector trades, bought (TWh; Elexon DISBSAD system-flagged)", "ic_counter_up_twh",
     "neso_ic_buy_system_twh"),
    ("NESO interconnector trades, sold (TWh; Elexon DISBSAD system-flagged)", "ic_counter_down_twh",
     "neso_ic_sell_system_twh"),
]


def load_outturn() -> pd.DataFrame:
    """Outturn by year: the generation mix, prices and flows (scripts/fetch_outturn.py), constraint
    costs, the day-ahead baseload price (data/history/annual_inputs.csv) and the wind turned down in the
    Balancing Mechanism (data/profiles/validation.csv), which the model's wholesale stage has not yet removed."""
    out = pd.read_csv(OUTTURN, index_col="year")
    con = pd.read_csv(CONSTRAINTS, index_col="year").drop(columns="source")
    out = out.join(con, how="left")
    hist = OUTTURN.parents[1] / "history" / "annual_inputs.csv"
    if hist.exists():
        out = out.join(pd.read_csv(hist, index_col="year")[["power_day_ahead_nominal"]], how="left")
    imrp = OUTTURN.parent / "imrp_hourly.csv"        # the GB day-ahead auction price (LCCC IMRP)
    if imrp.exists():
        d = pd.read_csv(imrp)
        d["year"] = pd.to_datetime(d["start_utc"].str[:16]).dt.year
        g = d.groupby("year")["price"]
        out = out.join(pd.DataFrame({"price_da_mean": g.mean(), "price_da_p05": g.quantile(0.05),
                                     "price_da_p50": g.quantile(0.5), "price_da_p95": g.quantile(0.95),
                                     "price_da_negative_hours": g.apply(lambda s: int((s < 0).sum()))}), how="left")
    neso = OUTTURN.parent / "neso_thermal_constraints.csv"
    if neso.exists():
        out = out.join(pd.read_csv(neso, index_col="year")[["thermal_cost_bn"]].rename(
            columns={"thermal_cost_bn": "neso_thermal_cost_bn"}), how="left")
    rows = {}
    for f in sorted(OUTTURN.parent.glob("system_prices_*.csv")):    # Elexon, half-hourly -> hourly
        s = pd.read_csv(f)
        s["h"] = (s["settlementPeriod"] - 1) // 2
        hh = s.groupby(["settlementDate", "h"]).agg(sp=("system_price", "mean"), niv=("niv_mwh", "sum"))
        rows[int(f.stem.split("_")[-1])] = dict(niv_sd_gw=float(hh["niv"].std(ddof=0)) / 1e3,
                                                 niv_mean_mw=float(hh["niv"].mean()),
                                                 niv_long_share=float((hh["niv"] < 0).mean()),
                                                 mid_volume_twh=np.nan,
                                                 sp_mean=float(hh["sp"].mean()),
                                                 sp_p05=float(hh["sp"].quantile(0.05)),
                                                 sp_p95=float(hh["sp"].quantile(0.95)))
        mid = f.with_name(f.name.replace("system_prices", "mid"))   # Elexon MID, half-hourly
        if mid.exists():
            m = pd.read_csv(mid)
            d = s.merge(m[m["volume"] > 0], on=["settlementDate", "settlementPeriod"])
            rows[int(f.stem.split("_")[-1])]["mid_volume_twh"] = float(m["volume"].sum()) / 1e6
            # hourly, as the model: hourly means of system price and MID, the hour's net imbalance volume
            g = d.assign(h=(d["settlementPeriod"] - 1) // 2).groupby(["settlementDate", "h"])
            hr = pd.DataFrame({"sp": g["system_price"].mean(), "mid": g["price"].mean(), "niv": g["niv_mwh"].sum()})
            sp = hr["sp"] - hr["mid"]
            sp_hh = d["system_price"] - d["price"]
            rows[int(f.stem.split("_")[-1])].update(sp_mid_short=float(sp[hr["niv"] > 0].mean()),
                                                    sp_mid_long=float(sp[hr["niv"] < 0].mean()),
                                                    sp_mid_short_hh=float(sp_hh[d["niv_mwh"] > 0].mean()),
                                                    sp_mid_long_hh=float(sp_hh[d["niv_mwh"] < 0].mean()))
    if rows:
        out = out.join(pd.DataFrame.from_dict(rows, orient="index"), how="left")
    bal = OUTTURN.parent / "neso_balancing_daily.csv"   # NESO balancing costs and volumes by category
    if bal.exists():
        b = pd.read_csv(bal, parse_dates=["date"])
        b = b.groupby(b["date"].dt.year).sum(numeric_only=True)
        b = b[b.index.map(lambda y: (pd.read_csv(bal, usecols=["date"])["date"].str[:4] == str(y)).sum() >= 365)]
        nb = pd.DataFrame(index=b.index)
        cost = [c for c in b.columns if c.startswith("cost_")]
        for c in cost:
            nb[f"neso_{c}_bn"] = b[c] / 1e9
        nb["neso_balancing_total_bn"] = b[cost].sum(axis=1) / 1e9
        for c in [c for c in b.columns if c.startswith("volume_")]:
            nb[f"neso_{c[:-4] if c.endswith('_mwh') else c}_twh"] = b[c] / 1e6
        out = out.join(nb, how="left")
    so = {}                                            # Elexon system-flagged acceptances by unit type (TWh)
    for f in sorted(OUTTURN.parent.glob("bm_volumes_by_type_*.csv")):
        v = pd.read_csv(f)
        v = v[v["so_flag"] == "so"]
        v["year"] = v["month"].str[:4].astype(int)
        for (yr, cls, side), mwh in v.groupby(["year", "cls", "side"])["mwh"].sum().items():
            so.setdefault(yr, {})[f"so_{'up' if side == 'offer' else 'down'}_{cls}_twh"] = abs(float(mwh)) / 1e6
    if so:
        out = out.join(pd.DataFrame.from_dict(so, orient="index"), how="left")
    ic = {}                                            # NESO's trades on the interconnectors (TWh)
    for f in sorted(OUTTURN.parent.glob("neso_ic_trades_*.csv")):
        v = pd.read_csv(f)
        v["year"] = v["month"].str[:4].astype(int)
        for (yr, side, flag), twh in v.groupby(["year", "side", "flag"])["twh"].sum().items():
            ic.setdefault(yr, {})[f"neso_ic_{side}_{flag}_twh"] = float(twh)
    if ic:
        out = out.join(pd.DataFrame.from_dict(ic, orient="index"), how="left")
    val = OUTTURN.parents[1] / "profiles" / "validation.csv"
    if val.exists():
        v = pd.read_csv(val, index_col="year")
        out = out.join((v["turned_down_offshore_twh"] + v["turned_down_onshore_twh"]).rename("wind_turned_down_twh"), how="left")
    return out


def compare(record: pd.Series | dict, year: int) -> pd.DataFrame:
    """Table of model vs outturn for one year. *record* is a row of GBMarketModel.results()."""
    r = dict(record)
    out = load_outturn().loc[year]
    rows = []
    for label, mcol, ocol in METRICS:
        mv = mcol(r) if callable(mcol) else r.get(mcol, np.nan)
        ov = ocol(out) if callable(ocol) else out.get(ocol, np.nan) if ocol else np.nan
        rows.append(dict(metric=label, model=float(mv), outturn=float(ov), diff=float(mv - ov)))
    return pd.DataFrame(rows).set_index("metric")
