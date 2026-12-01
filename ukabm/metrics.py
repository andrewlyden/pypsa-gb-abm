"""The five metrics every run reports (docs/metrics.md; docs/research_question.md, F1).

1. cost      system cost (PV) and, with a planner run, the gap to the all-central corner;
2. bills     what GB consumers pay for electricity: wholesale, policy support, BSUoS and the fixed
             network and supplier charges; and a household bill at Ofgem's typical consumption;
3. emissions cumulative CO2 2025-2050, interim years, and the difference from the planner;
4. security  unserved energy, loss-of-load hours against the 3-hour standard, reserve shortfall;
5. risk      who carries it: the support consumers pay (CfD, RO, Capacity Market), the share of output
             whose price risk consumers carry (CfD), new build's realised return over its required
             return by route; and, across seeds, how much consumers' cost and investors' profit vary.

Everything is computed from what a run records: ``GBMarketModel.results()`` (the annual table), the gap
costs table (``ukabm.gap``) and, optionally, the firm panel. ``year_record`` adds the few annual columns
the metrics need that the model did not record before (called from ``GBMarketModel.step``).
``scripts/run_gap.py --metrics-from results/sd_gap`` builds the table from a saved batch.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import SOCIAL_DISCOUNT_RATE, TECHS, capex_kw, hurdle_rate
from .costs import crf, present_value

# Ofgem typical domestic consumption value (TDCV), electricity, single-rate, from April 2024: 2,700 kWh/yr.
HOUSEHOLD_MWH = 2.7
# GB reliability standard: loss of load expectation of 3 hours a year (used for the Capacity Market target).
LOLE_STANDARD_H = 3.0
# Routes by which a plant came about (Plant.route) whose revenue consumers underwrite through the levy
# or the Capacity Market (CfD, dispatchable power agreement, multi-year CM agreement), and the routes
# whose revenue risk stays with the investor (merchant) or a supplier (PPA). "initial" and "pipeline"
# plant were not decided in the model and are left out of the returns.
CONTRACTED_ROUTES = ("cfd", "dpa", "cm")
MERCHANT_ROUTES = ("merchant", "ppa")
ROUTE_GROUPS = {"contracted": CONTRACTED_ROUTES, "merchant": MERCHANT_ROUTES}


# ----------------------------------------------------------------------------- recording (model.step)
def year_record(model, year: int, plants, res: dict, retail_wholesale: float) -> dict:
    """Annual columns the metrics need, added to the model's yearly record. *plants*: the plants active
    in *year*; *res*: the year's market result (after settlement, so ``Plant.history`` holds *year*);
    *retail_wholesale*: the wholesale part of the retail tariff (GBP/MWh, heat-shaped price)."""
    pmap = {p.pid: p for p in plants}
    gen = {"cfd": 0.0, "ro": 0.0}
    for j, b in enumerate(res["blocks"]):        # output by support scheme (as in settle)
        p = pmap.get(b.key) if b.key >= 0 else None
        if p is not None:
            s = p.scheme(year)
            if s in gen:
                gen[s] += float(res["disp"][:, j].sum())
    rec = dict(retail_wholesale_gbp_mwh=float(retail_wholesale),
               gen_cfd_twh=gen["cfd"] / 1e6, gen_ro_twh=gen["ro"] / 1e6,
               firm_profit_bn=sum(p.history[-1][1] for p in plants if p.history and p.history[-1][0] == year) / 1e9)
    for group, routes in ROUTE_GROUPS.items():
        profit = capital = 0.0
        for p in model.plants:
            if p.route not in routes:
                continue
            life = TECHS[p.tech].life
            if p.online <= year <= p.online + life - 1:   # capital is owed over the economic life
                r = hurdle_rate(p.tech, getattr(p.owner, "wacc", None), contracted=p.route != "merchant")
                capital += capex_kw(p.tech, p.online, r) * 1000 * p.mw * crf(r, life)
            if p.history and p.history[-1][0] == year:
                profit += p.history[-1][1]
        rec[f"newbuild_profit_{group}_bn"] = profit / 1e9
        rec[f"newbuild_capital_{group}_bn"] = capital / 1e9
    return rec


# ----------------------------------------------------------------------------- helpers
def _col(df: pd.DataFrame, name: str) -> pd.Series:
    """Column *name*, or NaN where the run did not record it (older results files)."""
    return df[name].astype(float) if name in df else pd.Series(np.nan, index=df.index)


def _pv(series: pd.Series, years: pd.Series, rate: float, base: int) -> float:
    """PV at *base* of an annual series; NaN if any year is missing."""
    if series.isna().any() or len(series) == 0:
        return np.nan
    return present_value(dict(zip(years.astype(int), series.astype(float))), rate, base, 1)


def _at(g: pd.DataFrame, col: str, year: int) -> float:
    row = g[g.year == year]
    return float(row[col].iloc[0]) if len(row) and col in g else np.nan


def _ratio(num: float, den: float) -> float:
    return num / den if np.isfinite(num) and np.isfinite(den) and den != 0 else np.nan


def _tidy(annual: pd.DataFrame) -> pd.DataFrame:
    a = (annual.reset_index() if "year" not in annual.columns else annual).reset_index(drop=True)
    if "run" not in a:
        a.insert(0, "run", "")
    if "seed" not in a:
        a.insert(1, "seed", 0)
    a["year"] = a["year"].astype(int)
    return a


def consumer_costs(annual: pd.DataFrame) -> pd.DataFrame:
    """Per year: what GB consumers pay for electricity (GBP bn/yr) by component, and the household bill
    (GBP/yr at HOUSEHOLD_MWH) by component. The wholesale cost is the demand-weighted price times GB
    consumption; the fixed charges (network other than BSUoS, supplier costs, less any levy rebalancing)
    are the retail price less its modelled parts."""
    a = _tidy(annual)
    dem = a["demand_twh"].astype(float)
    whole_retail = _col(a, "retail_wholesale_gbp_mwh").fillna(a["price_twa"].astype(float))
    levy, bsuos, retail = a["levy_gbp_mwh"].astype(float), a["bsuos_gbp_mwh"].astype(float), a["elec_retail"].astype(float)
    fixed = retail - whole_retail - levy - bsuos
    out = a[["run", "seed", "year"]].copy()
    out["consumer_wholesale_bn"] = a["price_twa"].astype(float) * dem / 1e3
    out["consumer_policy_bn"] = a["cfd_cost_bn"] + a["ro_cost_bn"] + a["cm_cost_bn"]
    out["consumer_bsuos_bn"] = bsuos * dem / 1e3
    out["consumer_fixed_bn"] = fixed * dem / 1e3
    out["consumer_cost_bn"] = out[["consumer_wholesale_bn", "consumer_policy_bn", "consumer_bsuos_bn",
                                   "consumer_fixed_bn"]].sum(axis=1)
    out["demand_twh"] = dem
    for k, v in (("wholesale", whole_retail), ("policy", levy), ("bsuos", bsuos), ("fixed", fixed)):
        out[f"bill_{k}_gbp"] = v * HOUSEHOLD_MWH
    out["bill_gbp"] = retail * HOUSEHOLD_MWH
    return out


# ----------------------------------------------------------------------------- the table
def run_metrics(annual: pd.DataFrame, costs: pd.DataFrame | None = None, firms: pd.DataFrame | None = None,
                rate: float = SOCIAL_DISCOUNT_RATE) -> pd.DataFrame:
    """One row per (run, seed) with the five metrics and their parts. *annual*: the model's annual
    results with run and seed columns (``run_many(...)["annual"]``; a single ``results()`` frame also
    works); *costs*: the gap costs table (adds the gap to the planner); *firms*: a firm panel with run
    and seed columns (used for investors' profit when the annual table has no ``firm_profit_bn``).
    Present values are at the first year, at *rate*, over the years in the annual table. Seed-spread
    columns (risk) are added by ``add_seed_spread``."""
    a = _tidy(annual)
    cc = consumer_costs(a)
    gap = None
    if costs is not None and len(costs):
        from .gap import summarise        # lazy: ukabm.gap imports the model, which imports this module
        gap = summarise(costs, rate).set_index(["run", "seed"])
    rows = []
    for (run, seed), g in a.groupby(["run", "seed"], sort=False):
        g = g.sort_values("year")
        c = cc.loc[g.index]
        yrs, base = g["year"], int(g["year"].iloc[0])
        pv = lambda s: _pv(s, yrs, rate, base)              # noqa: E731
        r = dict(run=run, seed=seed, first_year=base, last_year=int(yrs.iloc[-1]))
        # 1. cost
        r["syscost_pv_bn"] = pv(_col(g, "syscost_bn"))
        if gap is not None and (run, seed) in gap.index:
            s = gap.loc[(run, seed)]
            for k in ("pv_planner_bn", "pv_agents_realised_bn", "gap_total_bn", "gap_investment_bn",
                      "gap_operation_bn", "gap_total_pct"):
                r[k] = float(s[k])
        # 2. bills
        for k in ("wholesale", "policy", "bsuos", "fixed"):
            r[f"consumer_{k}_pv_bn"] = pv(c[f"consumer_{k}_bn"])
        r["consumer_cost_pv_bn"] = pv(c["consumer_cost_bn"])
        r["consumer_price_gbp_mwh"] = 1e3 * _ratio(r["consumer_cost_pv_bn"], pv(c["demand_twh"]))
        r["bill_mean_gbp"] = float(c["bill_gbp"].mean())
        for k in ("wholesale", "policy", "bsuos", "fixed"):
            r[f"bill_{k}_mean_gbp"] = float(c[f"bill_{k}_gbp"].mean())
        r["bill_max_gbp"] = float(c["bill_gbp"].max())
        r["bill_2030_gbp"] = _at(c, "bill_gbp", 2030)
        r["bill_2050_gbp"] = _at(c, "bill_gbp", 2050)
        # 3. emissions
        r["emissions_cum_mt"] = float(g["emissions_mt"].sum())
        r["emissions_2030_mt"] = _at(g, "emissions_mt", 2030)
        r["emissions_2050_mt"] = _at(g, "emissions_mt", 2050)
        r["intensity_2030_g_kwh"] = _at(g, "intensity_neso_g_kwh", 2030)
        r["intensity_2035_g_kwh"] = _at(g, "intensity_neso_g_kwh", 2035)
        if costs is not None and len(costs):
            k = costs[(costs.run == run) & (costs.seed == seed)]
            yy = sorted(k.year.unique())
            step = yy[1] - yy[0] if len(yy) > 1 else 1
            em = k.pivot_table(index="year", columns="kind", values="emissions_mt") if len(k) else pd.DataFrame()
            if {"planner", "agents_realised"} <= set(em.columns):   # each period year stands for *step* years
                r["emissions_agents_period_mt"] = float(em["agents_realised"].sum() * step)
                r["emissions_planner_period_mt"] = float(em["planner"].sum() * step)
                r["emissions_vs_planner_mt"] = r["emissions_agents_period_mt"] - r["emissions_planner_period_mt"]
        # 4. security of supply
        r["unserved_cum_gwh"] = float(g["unserved_gwh"].sum())
        r["lole_mean_h"] = float(g["lole_h"].mean())
        r["lole_max_h"] = float(g["lole_h"].max())
        r["years_over_lole_standard"] = int((g["lole_h"] > LOLE_STANDARD_H).sum())
        r["reserve_short_cum_gwh"] = float(_col(g, "reserve_short_gwh").sum(min_count=1))
        # 5. risk: who carries it
        for k in ("cfd", "ro", "cm"):
            r[f"support_{k}_pv_bn"] = pv(g[f"{k}_cost_bn"])
        r["support_pv_bn"] = r["support_cfd_pv_bn"] + r["support_ro_pv_bn"] + r["support_cm_pv_bn"]
        r["support_share_of_consumer_cost"] = _ratio(r["support_pv_bn"], r["consumer_cost_pv_bn"])
        domestic = float((g["gen_total"] - g["gen_imports"]).sum())
        r["cfd_output_share"] = _ratio(float(_col(g, "gen_cfd_twh").sum(min_count=1)), domestic)
        r["supported_output_share"] = _ratio(float((_col(g, "gen_cfd_twh") + _col(g, "gen_ro_twh")).sum(min_count=1)),
                                             domestic)
        for grp in ROUTE_GROUPS:
            r[f"return_cover_{grp}"] = _ratio(float(_col(g, f"newbuild_profit_{grp}_bn").sum(min_count=1)),
                                              float(_col(g, f"newbuild_capital_{grp}_bn").sum(min_count=1)))
        profit = _col(g, "firm_profit_bn")
        if profit.isna().all() and firms is not None and len(firms):
            f = firms
            if "run" in f and "seed" in f:
                f = f[(f.run == run) & (f.seed == seed)]
            by_year = f.groupby("year")["profit_gbp"].sum() / 1e9
            profit = g["year"].map(by_year).astype(float)
        r["investor_profit_pv_bn"] = pv(profit)
        rows.append(r)
    return add_seed_spread(pd.DataFrame(rows))


SPREAD = {"consumer_cost_pv_bn": "consumer_cost_seed_sd_bn", "investor_profit_pv_bn": "investor_profit_seed_sd_bn",
          "bill_mean_gbp": "bill_seed_sd_gbp", "return_cover_contracted": "return_cover_contracted_seed_sd",
          "return_cover_merchant": "return_cover_merchant_seed_sd"}


def add_seed_spread(table: pd.DataFrame) -> pd.DataFrame:
    """Risk across seeds, per run (repeated on each seed's row): the standard deviation across seeds of
    consumers' cost, investors' profit, the bill and new build's return cover; and the consumers' share
    of the spread, sd(consumer cost) / (sd(consumer cost) + sd(investor profit)). NaN with one seed."""
    t = table.copy()
    if t.empty:
        return t
    grp = t.groupby("run", sort=False)
    n = grp["seed"].transform("nunique")
    for src, dst in SPREAD.items():
        t[dst] = grp[src].transform(lambda s: s.std(ddof=1) if s.notna().sum() > 1 else np.nan).where(n > 1)
    t["consumer_risk_share"] = t["consumer_cost_seed_sd_bn"] / (t["consumer_cost_seed_sd_bn"]
                                                              + t["investor_profit_seed_sd_bn"])
    return t


def metrics_table(out: dict, firms: pd.DataFrame | None = None, rate: float = SOCIAL_DISCOUNT_RATE) -> pd.DataFrame:
    """The metrics table of a gap batch: ``out`` is what ``ukabm.gap.run_many`` returns."""
    annual = out.get("annual")
    if annual is None or len(annual) == 0:
        return pd.DataFrame()
    return run_metrics(annual, out.get("costs"), firms if firms is not None else out.get("firms"), rate)


def model_metrics(model, run: str = "", seed: int | None = None, rate: float = SOCIAL_DISCOUNT_RATE) -> pd.DataFrame:
    """The metrics row of one finished ``GBMarketModel`` run (no planner: no gap columns)."""
    seed = int(getattr(model, "_fe_seed", 0)) if seed is None else seed
    a = model.results().reset_index()
    a.insert(0, "seed", seed)
    a.insert(0, "run", run)
    f = model.firm_panel()
    f.insert(0, "seed", seed)
    f.insert(0, "run", run)
    return run_metrics(a, firms=f, rate=rate)


def summarise_metrics(table: pd.DataFrame, cols=None) -> pd.DataFrame:
    """Per run: the mean across seeds of the headline metrics (seed-spread columns are already per run)."""
    cols = cols or ["gap_total_pct", "syscost_pv_bn", "consumer_cost_pv_bn", "consumer_price_gbp_mwh",
                    "bill_mean_gbp", "emissions_cum_mt", "unserved_cum_gwh", "lole_max_h",
                    "support_share_of_consumer_cost", "cfd_output_share", "return_cover_contracted",
                    "return_cover_merchant", *SPREAD.values(), "consumer_risk_share"]
    cols = [c for c in cols if c in table]
    return table.groupby("run", sort=False)[cols].mean()


def from_csv(prefix: str | Path) -> pd.DataFrame:
    """The metrics table from a saved gap batch: ``{prefix}_annual.csv`` and, if present,
    ``{prefix}_costs.csv`` and ``{prefix}_firms.csv``."""
    prefix = str(prefix)
    annual = pd.read_csv(f"{prefix}_annual.csv")
    costs = pd.read_csv(f"{prefix}_costs.csv") if Path(f"{prefix}_costs.csv").exists() else None
    firms = pd.read_csv(f"{prefix}_firms.csv") if Path(f"{prefix}_firms.csv").exists() else None
    return run_metrics(annual, costs, firms)
