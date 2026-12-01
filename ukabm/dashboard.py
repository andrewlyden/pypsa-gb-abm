"""Interactive dashboard (Solara): step the model year by year and explore saved results.

    pip install -e .[viz]
    solara run ukabm.dashboard          # http://localhost:8765

Three tabs:

* **Live run**: set policy levers and who decides (government, system operator, firms), then step the
  model a year at a time or run it to the end; the charts fill in as each year clears.
* **Saved scenarios**: results/annual_*.csv from scripts/run_scenarios.py, with the live run alongside.
* **Optimal vs emergent**: results/gap_*.csv from scripts/run_gap.py (planner against agents).

The figure builders below are plain functions of DataFrames (no Solara), so they can be tested and
reused. Technologies are shown in eight groups plus interconnectors: a chart has eight categorical
colours, and the stack order is one whose neighbouring colours stay distinguishable under
colour-vision deficiency in light and dark themes.
"""
from __future__ import annotations

import logging
import threading
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from . import config
from .config import TECHS, Fuels, Policy
from .model import GBMarketModel
from .scenarios import BENCHMARKS, SCENARIOS, get_scenario

RESULTS = Path(__file__).resolve().parents[1] / "results"
# What the model does when a scenario names no government, system operator or decision logic
# (config.DEFAULTS where the model defines it; otherwise the original rules).
MODEL_DEFAULTS = {"government": "fixed", "system_operator": "formula", "decision_logic": "rules",
                  **getattr(config, "DEFAULTS", {})}
START = 2025

# ------------------------------------------------------------------ colours
# Categorical hues (light, dark) and chart chrome. Colour follows the entity everywhere in the app.
HUES = {"blue": ("#257de0", "#338ced"), "orange": ("#f47230", "#e76624"), "aqua": ("#00b894", "#00a888"),
        "yellow": ("#f2a600", "#d28e05"), "magenta": ("#ee7fac", "#e24d8b"), "green": ("#008a17", "#0aac23"),
        "violet": ("#6a4ce2", "#9887ef"), "red": ("#ec4647", "#eb6263"), "grey": ("#a6a6a6", "#767676")}
CHROME = {False: dict(surface="#ffffff", text="#191919", text2="#666666", grid="#e7e7e7", axis="#c2c2c2"),
          True: dict(surface="#1e1e1e", text="#efefef", text2="#9c9c9c", grid="#303030", axis="#474747")}
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

# Technology groups in stack order, bottom to top: (key, label, hue, technologies).
GROUPS = [
    ("biohydro", "Biomass, hydro and waste", "green", ("biomass", "hydro", "other")),
    ("ccs_h2", "Gas CCS and hydrogen", "magenta", ("gas_ccs", "h2_turbine")),
    ("nuclear", "Nuclear", "violet", ("nuclear",)),
    ("gas", "Fossil (unabated)", "orange", ("ccgt", "ocgt", "coal")),
    ("onshore", "Onshore wind", "aqua", ("wind_onshore",)),
    ("solar", "Solar", "yellow", ("solar",)),
    ("offshore", "Offshore wind", "blue", ("wind_offshore",)),
    ("storage", "Storage", "red", ("battery", "pumped_hydro")),
    ("interconnector", "Interconnectors", "grey", ("interconnector", "imports")),
]
GROUP_OF = {t: key for key, _, _, techs in GROUPS for t in techs}
GROUP_LABEL = {key: label for key, label, _, _ in GROUPS}
GROUP_HUE = {key: hue for key, _, hue, _ in GROUPS}

SCENARIO_HUE = dict(zip(SCENARIOS, ["blue", "orange", "aqua", "yellow", "magenta", "green"]))
LIVE = "this run"
SCENARIO_HUE[LIVE] = "violet"

# Annual metrics offered in the scenario comparison: label -> (unit, function of the annual frame).
METRICS = {
    "Wholesale price, demand-weighted": ("£/MWh", lambda d: d.price_twa),
    "Carbon intensity": ("gCO₂/kWh", lambda d: d.intensity_g_kwh),
    "Emissions": ("MtCO₂", lambda d: d.emissions_mt),
    "Policy cost: CfD + RO + Capacity Market": ("£bn/yr", lambda d: d.cfd_cost_bn + d.ro_cost_bn + d.cm_cost_bn),
    "System cost": ("£bn/yr", lambda d: d.syscost_bn),
    "Retail electricity price": ("£/MWh", lambda d: d.elec_retail),
    "Electricity demand": ("TWh", lambda d: d.demand_twh),
    "Homes with heat pumps": ("million", lambda d: d.hp_homes_m),
    "Offshore wind capacity": ("GW", lambda d: d.cap_wind_offshore),
    "Unabated gas generation": ("TWh", lambda d: d.gen_ccgt + d.gen_ocgt),
    "Capacity Market clearing price": ("£/kW/yr", lambda d: d.cm_clearing),
    "Network constraint cost (network-stage years)": ("£bn/yr", lambda d: d.constraint_cost_bn.dropna()),
}


def colour(hue: str, dark: bool) -> str:
    return HUES[hue][1 if dark else 0]


# ------------------------------------------------------------------ data shaping
def group_frame(df: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """Columns ``<prefix><tech>`` of an annual results frame summed into the technology groups
    (columns = group keys in stack order; groups without data are left out)."""
    out = {}
    for key, _, _, techs in GROUPS:
        cols = [prefix + t for t in techs if prefix + t in df.columns]
        if cols:
            out[key] = df[cols].sum(axis=1)
    return pd.DataFrame(out, index=df.index)


def fleet_frame(model: GBMarketModel) -> pd.DataFrame:
    """Capacity (GW) by firm, technology group and status in the last simulated year (the start year
    before the first step): 'operating', or 'pipeline' for plant committed but not yet online."""
    y = max(model.year - 1, model.start)
    rows = [(p.owner.name, GROUP_OF[p.tech], "operating" if p.active(y) else "pipeline", p.mw / 1e3)
            for p in model.plants if p.active(y) or p.online > y]
    f = pd.DataFrame(rows, columns=["firm", "group", "status", "gw"])
    return f.groupby(["firm", "group", "status"], as_index=False).gw.sum()


def default_settings() -> dict:
    return settings_for("baseline")


def settings_for(preset: str) -> dict:
    """Dashboard settings that reproduce scenario *preset* (levers at that scenario's values)."""
    s = get_scenario(preset)
    pol, fuels = Policy(**s.get("policy", {})), Fuels(**s.get("fuels", {}))
    logic = s.get("decision_logic", MODEL_DEFAULTS["decision_logic"])
    return dict(preset=preset, cfd=pol.cfd_enabled, cm=pol.cm_enabled, carbon_2050=int(pol.carbon_price_2050),
                gas_adder=int(fuels.gas_adder), hp_grant=int(pol.hp_grant), rebalancing=int(pol.gas_levy_rebalancing),
                government=s.get("government", MODEL_DEFAULTS["government"]),
                operator=s.get("system_operator", MODEL_DEFAULTS["system_operator"]),
                logic=logic if isinstance(logic, str) else MODEL_DEFAULTS["decision_logic"],
                seed=42, end=2050, network_every=5)


def build_scenario(st: dict) -> dict:
    """Scenario dict for GBMarketModel from dashboard settings: the preset with the levers applied."""
    s = get_scenario(st["preset"])
    s.setdefault("policy", {}).update(
        cfd_enabled=bool(st["cfd"]), cm_enabled=bool(st["cm"]), carbon_price_2050=float(st["carbon_2050"]),
        hp_grant=float(st["hp_grant"]), gas_levy_rebalancing=float(st["rebalancing"]))
    s.setdefault("fuels", {})["gas_adder"] = float(st["gas_adder"])
    s.update(government=st["government"], system_operator=st["operator"], decision_logic=st["logic"])
    return s


def load_saved(results: Path = RESULTS) -> dict[str, pd.DataFrame]:
    """Saved annual results by scenario name (results/annual_<name>.csv), SCENARIOS order first."""
    found = {p.stem[len("annual_"):]: p for p in sorted(results.glob("annual_*.csv"))}
    names = [n for n in SCENARIOS if n in found] + [n for n in found if n not in SCENARIOS]
    return {n: pd.read_csv(found[n], index_col=0) for n in names}


def load_gap(results: Path = RESULTS) -> dict[str, pd.DataFrame] | None:
    """Gap results (scripts/run_gap.py): summary, capacity and costs frames, or None if not run."""
    files = {k: results / f"gap_{k}.csv" for k in ("summary", "capacity", "costs")}
    if not all(p.exists() for p in files.values()):
        return None
    return {k: pd.read_csv(p) for k, p in files.items()}


def median_seed(summary: pd.DataFrame) -> pd.DataFrame:
    """One row per run: the seed with the median total gap (so investment + operation = total), as in
    results/gap_summary.md. Runs keep their order in the file."""
    rows = []
    for _, g in summary.groupby("run", sort=False):
        g = g.sort_values("gap_total_bn")
        rows.append(g.iloc[(len(g) - 1) // 2])
    return pd.DataFrame(rows).reset_index(drop=True)


# ------------------------------------------------------------------ figures
def _style(fig: go.Figure, dark: bool, unit: str, x_range=None, height: int = 300, hovermode="x unified"):
    c = CHROME[dark]
    fig.update_layout(   # autosize must be explicit: without it Plotly pins the width of the first draw
        autosize=True, height=height, margin=dict(l=58, r=14, t=10, b=34), paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", font=dict(family=FONT, size=12, color=c["text2"]), hovermode=hovermode,
        hoverlabel=dict(bgcolor=c["surface"], bordercolor=c["axis"], font=dict(family=FONT, color=c["text"])),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(color=c["text2"]),
                    traceorder="normal"),
        bargap=0.18, separators=".,")
    fig.update_xaxes(showgrid=False, linecolor=c["axis"], tickcolor=c["axis"], ticks="outside", ticklen=4,
                     range=x_range, zeroline=False)
    fig.update_yaxes(title_text=unit, gridcolor=c["grid"], zerolinecolor=c["axis"], rangemode="tozero")
    return fig


def _years(first=START, last=2050):
    return [first - 0.6, last + 0.6]


def mix_figure(df: pd.DataFrame, prefix: str, unit: str, dark: bool = False, last: int = 2050) -> go.Figure:
    """Stacked bars per year of capacity (prefix 'cap_') or generation ('gen_') by technology group."""
    g = group_frame(df, prefix)
    fig = go.Figure()
    for key in g.columns:
        fig.add_bar(x=g.index, y=g[key], name=GROUP_LABEL[key],
                    marker=dict(color=colour(GROUP_HUE[key], dark), line=dict(color=CHROME[dark]["surface"], width=1)),
                    hovertemplate="%{y:.1f} " + unit)
    _style(fig, dark, unit, _years(last=last), height=340)
    # nine groups: a vertical legend beside the plot, listed in the order of the stack (top first)
    fig.update_layout(barmode="relative", legend=dict(orientation="v", yanchor="top", y=1, x=1.02,
                                                      traceorder="reversed"))
    return fig


def lines_figure(series: list[tuple], unit: str, dark: bool = False, last: int = 2050, band: tuple | None = None,
                 height: int = 300, fmt: str = ".1f") -> go.Figure:
    """Lines over years. *series*: (name, pandas Series indexed by year, hue). *band*: (label, low, high)
    Series drawn as a shaded range behind the first line."""
    fig = go.Figure()
    if band is not None:
        label, lo, hi = band
        hue = series[0][2]
        r, g, b = (int(colour(hue, dark)[i:i + 2], 16) for i in (1, 3, 5))
        fig.add_scatter(x=list(lo.index), y=lo.values, mode="lines", line=dict(width=0), showlegend=False,
                        hoverinfo="skip")
        fig.add_scatter(x=list(hi.index), y=hi.values, mode="lines", line=dict(width=0), fill="tonexty",
                        fillcolor=f"rgba({r},{g},{b},0.18)", name=label, customdata=lo.values,
                        hovertemplate="%{customdata:" + fmt + "} to %{y:" + fmt + "} " + unit)
    for name, s, hue in series:
        s = s.dropna()
        fig.add_scatter(x=list(s.index), y=s.values, name=name, mode="lines+markers",
                        line=dict(color=colour(hue, dark), width=2), marker=dict(size=5),
                        hovertemplate="%{y:" + fmt + "} " + unit)
    fig.update_layout(showlegend=len(series) > 1 or band is not None)
    return _style(fig, dark, unit, _years(last=last), height=height)


def firms_figure(fleet: pd.DataFrame, dark: bool = False) -> go.Figure:
    """Capacity by firm and technology group: operating plant and the committed pipeline, side by side."""
    firms = sorted(fleet.firm.unique(), key=lambda f: -fleet[fleet.firm == f].gw.sum())[::-1]
    fig = make_subplots(1, 2, shared_yaxes=True, horizontal_spacing=0.04,
                        subplot_titles=("Operating", "Committed, not yet online"))
    for col, status in enumerate(("operating", "pipeline"), start=1):
        part = fleet[fleet.status == status].pivot_table(index="firm", columns="group", values="gw", aggfunc="sum")
        part = part.reindex(firms).fillna(0.0)
        for key, label, hue, _ in GROUPS:
            if key not in fleet.group.values:
                continue
            x = part[key] if key in part.columns else pd.Series(0.0, index=firms)
            fig.add_bar(y=firms, x=x.values, orientation="h", name=label, legendgroup=key, showlegend=col == 1,
                        marker=dict(color=colour(hue, dark), line=dict(color=CHROME[dark]["surface"], width=1)),
                        hovertemplate=label + ": %{x:.1f} GW<extra></extra>", row=1, col=col)
    fig.update_layout(barmode="stack")
    _style(fig, dark, "", height=170 + 26 * len(firms), hovermode="closest")   # room for every firm
    c = CHROME[dark]
    fig.update_xaxes(title_text="GW", showgrid=True, gridcolor=c["grid"], range=None, rangemode="tozero")
    fig.update_yaxes(showgrid=False, title_text="")
    fig.update_annotations(font=dict(size=12, color=c["text2"]))
    fig.update_layout(margin=dict(l=150, t=30, b=96), legend=dict(yanchor="top", y=-60 / (26 * len(firms))))
    return fig


def duration_figure(hourly: dict[int, pd.DataFrame], year: int, dark: bool = False) -> go.Figure:
    """Price-duration curve of *year* against the first simulated year. The y-axis stops at the higher
    of 250 and the 99th percentile; scarcity peaks above it are reported in the hover."""
    first = min(hourly)
    fig = go.Figure()
    top = 250.0
    for y, hue in ([(first, "grey")] if first != year else []) + [(year, "blue")]:
        p = np.sort(hourly[y].price.values)[::-1]
        top = max(top, float(np.percentile(p, 99)))
        fig.add_scatter(x=np.arange(1, len(p) + 1) / len(p) * 100, y=p, name=str(y), mode="lines",
                        line=dict(color=colour(hue, dark), width=2), hovertemplate="%{y:.0f} £/MWh")
    _style(fig, dark, "£/MWh", height=300)
    fig.update_xaxes(title_text="% of hours at or above this price", range=[0, 100], ticksuffix="")
    fig.update_yaxes(range=[min(0.0, min(float(h.price.min()) for h in hourly.values())), top * 1.05])
    fig.update_layout(showlegend=first != year)
    return fig


def gap_figure(summary: pd.DataFrame, dark: bool = False) -> go.Figure:
    """Gap (GBP bn, present value) per run, split into investment and operation (median-gap seed)."""
    m = median_seed(summary).iloc[::-1]
    fig = go.Figure()
    for col, label, hue in (("gap_investment_bn", "Investment", "aqua"), ("gap_operation_bn", "Operation", "yellow")):
        fig.add_bar(y=m.run, x=m[col], orientation="h", name=label,
                    marker=dict(color=colour(hue, dark), line=dict(color=CHROME[dark]["surface"], width=1)),
                    hovertemplate=label + ": £%{x:.1f}bn<extra></extra>")
    c = CHROME[dark]
    fig.add_scatter(y=m.run, x=m.gap_total_bn, mode="text", showlegend=False, hoverinfo="skip", cliponaxis=False,
                    text=[f"  £{t:.0f}bn · {p:.1f} %" for t, p in zip(m.gap_total_bn, m.gap_total_pct)],
                    textposition="middle right", textfont=dict(color=c["text"], size=12))
    fig.update_layout(barmode="stack")
    _style(fig, dark, "", height=60 + 34 * len(m), hovermode="closest")
    fig.update_xaxes(title_text="gap, £bn present value 2025–2054", showgrid=True, gridcolor=c["grid"],
                     range=[0, float(m.gap_total_bn.max()) * 1.28])
    fig.update_yaxes(showgrid=False, title_text="")
    fig.update_layout(margin=dict(l=230))
    return fig


def gap_capacity_figure(capacity: pd.DataFrame, run: str, year: int, dark: bool = False) -> go.Figure:
    """Capacity by technology group in *year*: the planner's optimum against the agents (mean of seeds)."""
    c = capacity[(capacity.run == run) & (capacity.year == year)].copy()
    c["group"] = c.tech.map(GROUP_OF)
    g = c.groupby(["pathway", "seed", "group"]).gw.sum().groupby(["pathway", "group"]).mean().unstack("pathway")
    keys = [k for k, *_ in GROUPS if k in g.index]
    fig = go.Figure()
    for col, label, hue in (("planner", "Optimal (planner)", "blue"), ("agents", "Emergent (agents)", "orange")):
        if col in g.columns:
            fig.add_bar(x=[GROUP_LABEL[k] for k in keys], y=g[col].reindex(keys).fillna(0.0), name=label,
                        marker=dict(color=colour(hue, dark)), hovertemplate="%{y:.1f} GW")
    fig.update_layout(barmode="group", bargroupgap=0.08)
    _style(fig, dark, "GW", height=320)
    fig.update_xaxes(range=None)
    return fig


def gap_cost_figure(costs: pd.DataFrame, run: str, dark: bool = False) -> go.Figure:
    """Annual system cost (GBP bn, undiscounted) of the optimum and of the agents' system (mean of seeds)."""
    c = costs[costs.run == run].groupby(["kind", "year"]).total.mean().unstack("kind")
    kinds = (("planner", "Optimal (planner)", "blue"), ("agents_realised", "Emergent (agents, as realised)", "orange"),
             ("agents_eval", "Agents' fleet, least-cost dispatch", "aqua"))
    return lines_figure([(label, c[k], hue) for k, label, hue in kinds if k in c.columns], "£bn/yr", dark,
                        last=int(c.index.max()), height=320)


# ------------------------------------------------------------------ short-run markets
# Model against GB outturn for back-cast years: results/short_run_scorecard_<tag>.csv from
# scripts/short_run_scorecard.py (one row per check; columns section, "model <year>", "outturn <year>").
# Colour follows the entity: outturn grey (the reference), the model orange, a second model run aqua.
SHORT_RUN_SECTIONS = ["Day-ahead", "Intraday", "NESO's interconnector trades", "Imbalance", "Balancing and reserve",
                      "Constraints",
                      "Generation and flows", "Other"]
# Headline checks: (label, scorecard metric, unit, digits)
SHORT_RUN_HEADLINES = [
    ("Day-ahead price", "day-ahead price, mean vs IMRP (GBP/MWh)", "£/MWh", 1),
    ("Intraday price", "intraday price, mean vs MID (GBP/MWh)", "£/MWh", 1),
    ("Balancing cost", "balancing cost, total (GBP bn; model: BSUoS cost; NESO: all categories)", "£bn", 2),
    ("Thermal constraint cost", "thermal constraint cost, NESO (GBP bn)", "£bn", 2),
    ("Net imports", "net imports (TWh)", "TWh", 1),
]
ELEXON_SO = "(TWh; Elexon system-flagged)"


def load_scorecards(results: Path = RESULTS) -> dict[str, pd.DataFrame]:
    """Short-run scorecards by tag (results/short_run_scorecard_<tag>.csv), newest file first."""
    files = sorted(results.glob("short_run_scorecard_*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
    return {p.stem[len("short_run_scorecard_"):]: pd.read_csv(p, index_col=0) for p in files}


def scorecard_years(sc: pd.DataFrame) -> list[int]:
    return sorted({int(c.split()[-1]) for c in sc.columns if c.startswith("model ")})


def scorecard_long(sc: pd.DataFrame) -> pd.DataFrame:
    """One row per check and year: metric, section, year, model, outturn."""
    rows = []
    for metric, r in sc.iterrows():
        for y in scorecard_years(sc):
            rows.append(dict(metric=metric, section=r["section"], year=y, model=r.get(f"model {y}", np.nan),
                             outturn=r.get(f"outturn {y}", np.nan)))
    return pd.DataFrame(rows)


def scorecard_table(sc: pd.DataFrame, section: str | None = None) -> pd.DataFrame:
    """The scorecard with the model's difference from outturn (% of outturn, where outturn is not near zero)."""
    t = sc if section is None else sc[sc.section == section]
    out = t.copy()
    for y in scorecard_years(sc):
        m, o = t[f"model {y}"].astype(float), t[f"outturn {y}"].astype(float)
        out[f"diff % {y}"] = np.where(o.abs() > 1e-9, (m - o) / o.abs() * 100, np.nan)
    return out


def _wrap(text: str, width: int = 42) -> str:
    words, lines, line = text.split(), [], ""
    for w in words:
        if line and len(line) + len(w) + 1 > width:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    return "<br>".join(lines + [line])


def scorecard_figure(sc: pd.DataFrame, section: str, dark: bool = False, other: pd.DataFrame | None = None,
                     other_name: str = "", cols: int = 3) -> go.Figure:
    """Small multiples, one per check of *section*: outturn and the model by back-cast year (and a second model
    run, *other*, when given). Each panel has its own scale: the checks are in different units."""
    t = sc[sc.section == section]
    years = scorecard_years(sc)
    n = max(len(t), 1)
    rows = -(-n // cols)
    fig = make_subplots(rows, cols, subplot_titles=[_wrap(m) for m in t.index], vertical_spacing=0.5 / rows + 0.04,
                        horizontal_spacing=0.07)
    series = [("Outturn", "outturn", sc, "grey"), ("Model", "model", sc, "orange")]
    if other is not None:
        series.append((f"Model: {other_name}", "model", other, "aqua"))
    for i, metric in enumerate(t.index):
        r, c = i // cols + 1, i % cols + 1
        for name, kind, frame, hue in series:
            if metric not in frame.index:
                continue
            ys = [frame.loc[metric].get(f"{kind} {y}", np.nan) for y in years]
            fig.add_scatter(x=years, y=ys, name=name, legendgroup=name, showlegend=i == 0, mode="lines+markers",
                            line=dict(color=colour(hue, dark), width=2, dash="dot" if kind == "outturn" else None),
                            marker=dict(size=8), hovertemplate=name + ": %{y:,.2f}<extra></extra>", row=r, col=c)
    _style(fig, dark, "", height=90 + 230 * rows, hovermode="x unified")
    c_ = CHROME[dark]
    fig.update_xaxes(tickmode="array", tickvals=years, range=[years[0] - 0.4, years[-1] + 0.4] if years else None)
    fig.update_yaxes(title_text="", rangemode="normal")
    fig.update_annotations(font=dict(size=11, color=c_["text2"]))
    fig.update_layout(margin=dict(t=70, l=50))
    return fig


def constraint_volume_figure(sc: pd.DataFrame, year: int, dark: bool = False) -> go.Figure:
    """Constraint turn-up and turn-down by technology in *year*: the model's network stage against Elexon's
    system-flagged acceptances (scorecard rows '... (TWh; Elexon system-flagged)')."""
    t = sc[sc.index.str.endswith(ELEXON_SO)]
    labels = [m.replace(" " + ELEXON_SO, "").replace("constraint ", "") for m in t.index]
    fig = go.Figure()
    for kind, name, hue in (("outturn", "Outturn (Elexon)", "grey"), ("model", "Model", "orange")):
        col = f"{kind} {year}"
        if col in t.columns:
            fig.add_bar(y=labels, x=t[col].astype(float).values, orientation="h", name=name,
                        marker=dict(color=colour(hue, dark)), hovertemplate=name + ": %{x:.2f} TWh<extra></extra>")
    fig.update_layout(barmode="group", bargroupgap=0.06)
    _style(fig, dark, "", height=80 + 30 * max(len(labels), 1), hovermode="closest")
    c = CHROME[dark]
    fig.update_xaxes(title_text="TWh", showgrid=True, gridcolor=c["grid"], range=None, rangemode="tozero")
    fig.update_yaxes(showgrid=False, autorange="reversed", title_text="")
    fig.update_layout(margin=dict(l=210))
    return fig


def headline(sc: pd.DataFrame, metric: str, year: int) -> tuple[float, float]:
    """(model, outturn) of one check in one year; NaN where missing."""
    if metric not in sc.index:
        return np.nan, np.nan
    r = sc.loc[metric]
    return float(r.get(f"model {year}", np.nan)), float(r.get(f"outturn {year}", np.nan))


# The short-run markets in the order they close, and what each passes to the next. Each stage lists checks as
# (label, scorecard metric or None, annual-record column or None, unit, digits): the model's value comes from the
# scorecard (with its outturn) or else from the annual record of the run (model only).
MARKET_CHAIN = [
    dict(key="forwards", name="Forwards and PPAs", when="months to years ahead", section=None,
         passes="contract positions",
         about="Suppliers hedge and generators sell forward; PPAs fix a price for renewables. Back-casts start "
               "from one year, so they carry no forward book (no traded volume is shown).",
         checks=[("Forward price for next year", None, "forward_price_next", "£/MWh", 1)]),
    dict(key="day_ahead", name="Day-ahead auction", when="day before, 11:00 CET", section="Day-ahead",
         passes="schedules and interconnector flows",
         about="Firms offer each plant against a price forecast; the auction clears GB and its neighbours.",
         checks=[("Price, mean", "day-ahead price, mean vs IMRP (GBP/MWh)", None, "£/MWh", 1),
                 ("Price, 95th percentile", "day-ahead price p95 vs IMRP (GBP/MWh)", None, "£/MWh", 0),
                 ("Negative-price hours", "day-ahead negative-price hours vs IMRP", None, "h", 0)]),
    dict(key="intraday", name="Intraday", when="until an hour before delivery", section="Intraday",
         passes="positions after forecast updates",
         about="Wind and demand forecasts improve; traders and storage re-trade the difference.",
         checks=[("Price, mean", "intraday price, mean vs MID (GBP/MWh)", None, "£/MWh", 1),
                 ("Traded volume", "intraday traded volume (TWh; Elexon: MID volume, EPEX near delivery)", None,
                  "TWh", 1)]),
    dict(key="neso_ic", name="NESO's interconnector trades", when="2 to 5 hours ahead",
         section="NESO's interconnector trades", passes="flows fixed across the borders",
         about="NESO buys and sells across six links in its own auctions, at the BM prices it expects. "
               "Outturn: Elexon DISBSAD, system-flagged.",
         checks=[("NESO bought", "NESO interconnector trades, bought (TWh; Elexon DISBSAD system-flagged)", None,
                  "TWh", 2),
                 ("NESO sold", "NESO interconnector trades, sold (TWh; Elexon DISBSAD system-flagged)", None,
                  "TWh", 2)]),
    dict(key="bm", name="Balancing Mechanism: energy", when="gate closure to delivery", section="Imbalance",
         passes="the system's net imbalance",
         about="NESO accepts offers and bids to match supply and demand; the marginal action sets the "
               "imbalance price.",
         checks=[("Imbalance price, mean", "imbalance price, mean (GBP/MWh)", None, "£/MWh", 1),
                 ("Short-side spread over intraday",
                  "imbalance price - intraday, system short (GBP/MWh; Elexon: system price - MID)", None, "£/MWh", 1),
                 ("Imbalance volume, sd", "imbalance volume, sd (GW)", None, "GW", 2)]),
    dict(key="constraints", name="Balancing Mechanism: constraints", when="gate closure to delivery",
         section="Constraints", passes="redispatch around network limits",
         about="Where the network cannot carry the market's flows, NESO turns wind down behind the limit and "
               "gas up in front of it, pay-as-bid.",
         checks=[("Thermal constraint cost", "thermal constraint cost, NESO (GBP bn)", None, "£bn", 2),
                 ("Turned down", "constraint turn-down (TWh; NESO constraint bids)", None, "TWh", 1),
                 ("Turned up", "constraint turn-up (TWh; NESO constraint offers)", None, "TWh", 1)]),
    dict(key="bill", name="Reserve, settlement and the bill", when="after delivery", section="Balancing and reserve",
         passes=None,
         about="Imbalance is settled at the imbalance price; NESO recovers balancing, constraint and reserve "
               "costs through BSUoS.",
         checks=[("Balancing cost, total", "balancing cost, total (GBP bn; model: BSUoS cost; NESO: all categories)",
                  None, "£bn", 2),
                 ("Reserve and response",
                  "reserve and response (GBP bn; NESO positive + negative reserve + frequency control)", None,
                  "£bn", 2),
                 ("BSUoS", None, "bsuos_gbp_mwh", "£/MWh", 2)]),
]


def market_chain(sc: pd.DataFrame, annual: pd.DataFrame | None, year: int) -> list[dict]:
    """The market chain with *year*'s values: each stage's checks as (label, model, outturn, unit, digits), the
    model from the scorecard *sc* (with its outturn) or else from the run's annual records *annual*."""
    out = []
    for st in MARKET_CHAIN:
        checks = []
        for label, metric, col, unit, digits in st["checks"]:
            if metric is not None:
                m, o = headline(sc, metric, year)
            else:
                o = np.nan
                m = (float(annual.loc[year, col]) if annual is not None and year in annual.index
                     and col in annual.columns else np.nan)
            checks.append((label, m, o, unit, digits))
        out.append({**st, "values": checks})
    return out


# ------------------------------------------------------------------ a day through the markets
OUTTURN_DIR = Path(__file__).resolve().parents[1] / "data" / "outturn"
DAY_GROUPS = [("nuclear", "Nuclear", "violet"), ("biomass_hydro", "Biomass, hydro and waste", "green"),
              ("gas", "Fossil (unabated)", "orange"), ("wind", "Wind", "blue"), ("solar", "Solar", "yellow"),
              ("storage", "Storage (net)", "red"), ("ic_net_import", "Net imports", "grey")]


def load_hourly(results: Path, tag: str, year: int) -> pd.DataFrame | None:
    """The run's markets by hour of *year* (results/short_run_hourly_<tag>_<year>.csv.gz), or None."""
    p = results / f"short_run_hourly_{tag}_{year}.csv.gz"
    return pd.read_csv(p, index_col=0) if p.exists() else None


def _hour_index(ts_utc: pd.Series, year: int) -> np.ndarray:
    t0 = pd.Timestamp(f"{year}-01-01", tz="UTC")
    return ((ts_utc - t0) // pd.Timedelta(hours=1)).to_numpy()


def _settlement_utc(dates: pd.Series, periods: pd.Series) -> pd.Series:
    """UTC start of GB settlement periods: half hours from local midnight (46 or 50 on clock-change days)."""
    midnight = pd.to_datetime(dates).dt.tz_localize("Europe/London").dt.tz_convert("UTC")
    return midnight + pd.to_timedelta((periods.astype(int) - 1) * 30, unit="min")


def outturn_hours(year: int, data: Path = OUTTURN_DIR) -> pd.DataFrame:
    """GB outturn by UTC hour of *year*: the day-ahead auction price (LCCC IMRP), the intraday price (Elexon MID,
    volume-weighted), the system price and the net imbalance volume (Elexon; MW, + short). Missing files are
    left out."""
    cols = {}
    p = data / "imrp_hourly.csv"
    if p.exists():
        d = pd.read_csv(p)
        h = _hour_index(pd.to_datetime(d["start_utc"].str[:16], utc=True), year)
        s = pd.Series(d["price"].values, index=h)
        cols["imrp"] = s[(s.index >= 0) & (s.index < 8784)].groupby(level=0).mean()
    p = data / f"mid_{year}.csv"
    if p.exists():
        d = pd.read_csv(p)
        d = d[d["volume"] > 0]
        h = _hour_index(_settlement_utc(d["settlementDate"], d["settlementPeriod"]), year)
        pv = pd.DataFrame({"pv": d["price"].values * d["volume"].values, "v": d["volume"].values}, index=h)
        g = pv.groupby(level=0).sum()
        cols["mid"] = g["pv"] / g["v"]
    p = data / f"system_prices_{year}.csv"
    if p.exists():
        d = pd.read_csv(p)
        h = _hour_index(_settlement_utc(d["settlementDate"], d["settlementPeriod"]), year)
        g = pd.DataFrame({"sp": d["system_price"].values, "niv": d["niv_mwh"].values}, index=h).groupby(level=0)
        cols["system_price"] = g["sp"].mean()
        cols["niv"] = g["niv"].sum()          # MWh in the hour = mean MW
    return pd.DataFrame(cols)


def notable_days(model_h: pd.DataFrame) -> dict[str, int]:
    """Days worth a look (day of year, 0-based): most turned down for constraints, highest and lowest day-ahead
    price, largest imbalance."""
    days = {}
    d = model_h.groupby(model_h.index // 24)
    if "constraint_down" in model_h and model_h["constraint_down"].notna().any():
        days["Most turned down for constraints"] = int(d["constraint_down"].sum().idxmax())
    days["Highest day-ahead price"] = int(d["price"].mean().idxmax())
    days["Lowest day-ahead price"] = int(d["price"].mean().idxmin())
    if "niv" in model_h:
        days["Largest imbalance"] = int(d["niv"].apply(lambda s: s.abs().mean()).idxmax())
    return days


def _day(frame: pd.DataFrame | None, day: int) -> pd.DataFrame:
    if frame is None:
        return pd.DataFrame()
    return frame.loc[(frame.index >= day * 24) & (frame.index < day * 24 + 24)]


def day_prices_figure(model_h: pd.DataFrame, out_h: pd.DataFrame | None, day: int, dark: bool = False) -> go.Figure:
    """One day's prices in each market and the imbalance volume: the model against outturn, hour by hour (UTC).
    One panel per market; each panel has its own scale."""
    m, o = _day(model_h, day), _day(out_h, day)
    panels = [("Day-ahead price, £/MWh (outturn: IMRP auction)", "price", "imrp"),
              ("Intraday price, £/MWh (outturn: Elexon MID)", "price_intraday", "mid"),
              ("Imbalance price, £/MWh (outturn: Elexon system price)", "price_imbalance", "system_price"),
              ("Net imbalance volume, MW (+ system short; outturn: Elexon NIV)", "niv", "niv")]
    panels = [p for p in panels if p[1] in m.columns]
    fig = make_subplots(len(panels), 1, shared_xaxes=True, vertical_spacing=0.07,
                        subplot_titles=[p[0] for p in panels])
    for i, (_, mc, oc) in enumerate(panels, start=1):
        if oc in o.columns:
            fig.add_scatter(x=o.index - day * 24, y=o[oc].values, name="Outturn",
                            legendgroup="o", showlegend=i == 1, mode="lines+markers",
                            line=dict(color=colour("grey", dark), width=2, dash="dot"), marker=dict(size=5),
                            hovertemplate="outturn %{y:,.0f}<extra></extra>", row=i, col=1)
        fig.add_scatter(x=m.index - day * 24, y=m[mc].values, name="Model", legendgroup="m", showlegend=i == 1,
                        mode="lines+markers", line=dict(color=colour("orange", dark), width=2), marker=dict(size=5),
                        hovertemplate="model %{y:,.0f}<extra></extra>", row=i, col=1)
    _style(fig, dark, "", height=130 + 170 * len(panels))
    fig.update_yaxes(title_text="", rangemode="normal")
    fig.update_xaxes(tickmode="array", tickvals=list(range(0, 24, 3)), ticktext=[f"{h:02d}:00" for h in range(0, 24, 3)],
                     range=[-0.5, 23.5])
    fig.update_xaxes(title_text="hour (UTC)", row=len(panels), col=1)
    fig.update_annotations(font=dict(size=12, color=CHROME[dark]["text2"]))
    fig.update_layout(margin=dict(t=60))
    return fig


def day_flows_figure(model_h: pd.DataFrame, day: int, dark: bool = False) -> go.Figure:
    """One day in the model: what the day-ahead auction scheduled, by group (GW), and what NESO then did for the
    network (GW turned up and turned down, and its interconnector trades)."""
    m = _day(model_h, day)
    x = m.index - day * 24
    has_net = "constraint_up" in m.columns and m["constraint_up"].notna().any()
    rows = 2 if has_net else 1
    fig = make_subplots(rows, 1, shared_xaxes=True, vertical_spacing=0.1, row_heights=[0.62, 0.38][:rows],
                        subplot_titles=["Scheduled day-ahead by group, GW",
                                        "NESO's network actions, GW (+ turned up, − turned down)"][:rows])
    surface = CHROME[dark]["surface"]
    for key, label, hue in DAY_GROUPS:
        col = key if key == "ic_net_import" else f"da_{key}"
        if col not in m.columns:
            continue
        fig.add_bar(x=x, y=m[col].values / 1e3, name=label, marker=dict(color=colour(hue, dark), line=dict(color=surface, width=1)),
                    hovertemplate=label + ": %{y:.1f} GW<extra></extra>", row=1, col=1)
    if has_net:
        ink = CHROME[dark]["text2"]
        fig.add_bar(x=x, y=m["constraint_up"].values / 1e3, name="Turned up", showlegend=False,
                    marker=dict(color=ink, line=dict(color=surface, width=1)),
                    hovertemplate="turned up %{y:.1f} GW<extra></extra>", row=2, col=1)
        fig.add_bar(x=x, y=-m["constraint_down"].values / 1e3, name="Turned down", showlegend=False,
                    marker=dict(color=ink, opacity=0.55, line=dict(color=surface, width=1)),
                    hovertemplate="turned down %{y:.1f} GW<extra></extra>", row=2, col=1)
        if "neso_ic_trades" in m.columns:
            fig.add_scatter(x=x, y=m["neso_ic_trades"].values / 1e3, name="NESO's interconnector trades",
                            mode="lines", line=dict(color=colour("grey", dark), width=2, dash="dash"),
                            hovertemplate="NESO interconnector trades %{y:.1f} GW<extra></extra>", row=2, col=1)
    fig.update_layout(barmode="relative", bargap=0.12)
    _style(fig, dark, "", height=520 if has_net else 360)
    fig.update_yaxes(title_text="", rangemode="normal")
    fig.update_xaxes(tickmode="array", tickvals=list(range(0, 24, 3)), ticktext=[f"{h:02d}:00" for h in range(0, 24, 3)],
                     range=[-0.5, 23.5])
    fig.update_annotations(font=dict(size=12, color=CHROME[dark]["text2"]))
    fig.update_layout(margin=dict(t=60), legend=dict(traceorder="normal"))
    return fig


# ------------------------------------------------------------------ live run
class LiveRun:
    """One model run stepped from the dashboard. Charts read the snapshots taken after each year
    (``annual``, ``fleet``), never the model while it is mid-step."""

    def __init__(self, settings: dict):
        self.settings = dict(settings)
        self.model = GBMarketModel(build_scenario(settings), start=START, end=int(settings["end"]),
                                   seed=int(settings["seed"]), network_every=int(settings["network_every"]))
        self.stop = threading.Event()
        self.error: str | None = None
        self.annual = pd.DataFrame()
        self.fleet = fleet_frame(self.model)

    @property
    def done(self) -> bool:
        return self.model.year > self.model.end

    @property
    def next_year(self) -> int:
        return self.model.year

    def step(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.model.step()
        self.annual = self.model.results()
        self.fleet = fleet_frame(self.model)


# Solara is imported last and only the UI below needs it, so the helpers above work without it.
import ipyvue  # noqa: E402
import solara  # noqa: E402
import solara.lab  # noqa: E402
import traitlets  # noqa: E402
from plotly.graph_objs import FigureWidget  # noqa: E402

for _name in ("pypsa", "linopy"):
    logging.getLogger(_name).setLevel(logging.WARNING)

class _Figure(FigureWidget):
    """Plotly widget that follows the width of its container (Plotly's ``responsive`` option, which
    must be set before the first draw)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._config = {**self._config, "responsive": True, "displaylogo": False}


class _PageHelper(ipyvue.VueTemplate):
    """Browser-side helper, polled a few times a second.

    * ``dark``: whether the page is showing the dark theme, for the chart colours. Read from the page's
      own text colour, so it follows the theme toggle and the operating-system setting alike.
    * Keeps the charts as wide as their cards. A responsive Plotly chart re-measures itself only on a
      window resize event, and the widget is first drawn before its card has a width; this fires that
      event whenever a visible chart's drawn width differs from its container's.
    """
    dark = traitlets.Bool(False).tag(sync=True)
    template = traitlets.Unicode("""
<template><span style="display:none"></span></template>
<script>
module.exports = {
  mounted() {
    this._timer = setInterval(() => {
      const ink = (getComputedStyle(this.$el.parentElement || document.body).color.match(/[0-9.]+/g) || []).map(Number);
      const dark = ink.length >= 3 && 0.299 * ink[0] + 0.587 * ink[1] + 0.114 * ink[2] > 140;   // light text
      if (dark !== this.dark) this.dark = dark;
      for (const el of document.querySelectorAll(".js-plotly-plot")) {
        const width = el.getBoundingClientRect().width;
        if (width > 0 && el._fullLayout && Math.abs(el._fullLayout.width - width) > 2) {
          window.dispatchEvent(new Event("resize"));
          break;
        }
      }
    }, 300);
  },
  beforeUnmount() { clearInterval(this._timer); },
};
</script>
""").tag(sync=True)


@solara.component
def Plot(fig: go.Figure, dependencies: list):
    """Draw *fig*, replacing the chart's traces and layout only when *dependencies* change."""
    # autosize from the very first draw: a chart drawn without it keeps the default 700 px width
    element = _Figure.element(layout={"autosize": True})

    def update():
        widget = solara.get_widget(element)
        widget.layout = fig.layout
        # Plotly.relayout pins the width whenever it is given a height. Clear the width again so the
        # chart goes back to following its card (there is no public call that sends an unchanged None).
        widget._send_relayout_msg({"width": None})
        old = len(widget.data)
        widget.add_traces(fig.data)
        widget.data = list(widget.data)[old:]

    solara.use_effect(update, dependencies)
    return element


settings = solara.reactive(default_settings())
live = solara.reactive(None)          # LiveRun of this browser session
tick = solara.reactive(0)             # bumped after every simulated year and on reset
status = solara.reactive("")
tab = solara.reactive(0)

GOVERNMENT_CHOICES = ["fixed", "targets", "bills", "political"]   # "least_cost" solves the planner first: slow
PRESETS = list(SCENARIOS) + list(BENCHMARKS)


def _set(key):
    def setter(value):
        settings.value = {**settings.value, key: value}
    return setter


def new_run():
    live.value = LiveRun(settings.value)
    status.value = ""
    tick.value += 1


@solara.lab.task
def advance(years: int):
    """Simulate up to *years* more years in a background thread, publishing each year as it clears."""
    run = live.value
    run.stop.clear()
    run.error = None
    try:
        for _ in range(years):
            if run.done or run.stop.is_set() or live.value is not run:
                break
            status.value = f"Simulating {run.next_year}…"
            run.step()
            tick.value += 1
    except Exception as e:   # show the failure in the page instead of losing it in the server log
        logging.getLogger(__name__).exception("model step failed")
        run.error = f"{type(e).__name__}: {e}"
    status.value = ""
    tick.value += 1


@solara.component
def Chart(title: str, fig: go.Figure, key, note: str = ""):
    """A titled card holding one Plotly figure, redrawn only when *key* changes."""
    with solara.Card(title, margin=0, style={"height": "100%"}):
        if note:
            solara.Text(note, style={"font-size": "12px", "opacity": "0.7"})
        Plot(fig, [key])


@solara.component
def Kpi(label: str, value: str, sub: str = ""):
    with solara.Card(margin=0, style={"flex": "1 1 150px", "min-width": "150px"}):
        solara.Text(label, style={"font-size": "12px", "opacity": "0.7", "display": "block"})
        solara.Text(value, style={"font-size": "26px", "font-weight": "600", "display": "block", "line-height": "1.3"})
        solara.Text(sub or " ", style={"font-size": "12px", "opacity": "0.7", "display": "block"})


def _delta(now: float, then: float, unit: str, digits: int = 0) -> str:
    d = now - then
    return f"{'+' if d >= 0 else '−'}{abs(d):.{digits}f} {unit} since {START}"


@solara.component
def Lever(label: str, unit: str, key: str, lo: int, hi: int, step: int, busy: bool):
    value = settings.value[key]
    shown = f"{value:,}" if unit else str(value)
    solara.Text(f"{label}: {shown} {unit}".rstrip(), style={"display": "block", "font-size": "14px", "margin-top": "6px"})
    solara.SliderInt("", value=value, min=lo, max=hi, step=step, on_value=_set(key), disabled=busy, thumb_label=False)


@solara.component
def Settings(busy: bool):
    st = settings.value
    run = live.value
    with solara.Card("Run settings", margin=0):
        solara.Select("Scenario preset", values=PRESETS, value=st["preset"], disabled=busy,
                      on_value=lambda name: settings.set({**settings_for(name), "seed": st["seed"], "end": st["end"],
                                                          "network_every": st["network_every"]}))
        solara.Text("Policy levers", style={"font-weight": "600", "display": "block", "margin-top": "8px"})
        solara.Switch(label="CfD allocation rounds", value=st["cfd"], on_value=_set("cfd"), disabled=busy)
        solara.Switch(label="Capacity Market", value=st["cm"], on_value=_set("cm"), disabled=busy)
        Lever("Carbon price in 2050", "£/t", "carbon_2050", 60, 400, 10, busy)
        Lever("Gas price adder", "£/MWh thermal", "gas_adder", 0, 40, 5, busy)
        Lever("Heat pump grant", "£", "hp_grant", 0, 15000, 500, busy)
        Lever("Levies moved from electricity to gas bills", "£/MWh", "rebalancing", 0, 40, 5, busy)
        solara.Text("Who decides, and how", style={"font-weight": "600", "display": "block", "margin-top": "8px"})
        solara.Select("Government (CfD rounds)", values=GOVERNMENT_CHOICES, value=st["government"],
                      on_value=_set("government"), disabled=busy)
        solara.Select("System operator (CM target)", values=["formula", "standard"], value=st["operator"],
                      on_value=_set("operator"), disabled=busy)
        solara.Select("Firms' decision logic", values=["rules", "expectations"], value=st["logic"],
                      on_value=_set("logic"), disabled=busy)
        solara.Text("Run", style={"font-weight": "600", "display": "block", "margin-top": "8px"})
        Lever("Last year simulated", "", "end", 2030, 2050, 1, busy)
        solara.InputInt("Random seed", value=st["seed"], on_value=_set("seed"), disabled=busy)
        solara.Select("Network stage (zonal redispatch) every … years; 0 = off", values=[0, 1, 5],
                      value=st["network_every"], on_value=_set("network_every"), disabled=busy)
        if run is not None and run.settings != st:
            solara.Info("Settings changed. Start a new run to apply them.", dense=True, outlined=True)


@solara.component
def Controls(busy: bool):
    run = live.value
    changed = run is not None and run.settings != settings.value
    with solara.Row(gap="8px", style={"align-items": "center", "flex-wrap": "wrap"}):
        solara.Button("Step one year", icon_name="mdi-skip-next", on_click=lambda: advance(1),
                      disabled=busy or run is None or run.done, outlined=True)
        solara.Button("Run to end", icon_name="mdi-play", on_click=lambda: advance(100), color="primary",
                      disabled=busy or run is None or run.done)
        solara.Button("Pause", icon_name="mdi-pause", on_click=lambda: run.stop.set(), disabled=not busy, outlined=True)
        solara.Button("New run", icon_name="mdi-restart", on_click=new_run, disabled=busy,
                      color="primary" if changed else None, outlined=not changed)
        if busy:
            pausing = run is not None and run.stop.is_set()
            solara.Text((status.value or "Working…") + (" Pausing after this year." if pausing else ""))
        elif run is not None and run.done:
            solara.Text(f"Finished: {START}–{run.model.end}.")
        elif run is not None and len(run.annual):
            solara.Text(f"Paused before {run.next_year}.")
        else:
            solara.Text(f"Ready to simulate {START}. The first year and network-stage years take about "
                        "40 s, other years about 4 s.")
    solara.ProgressLinear(busy)


@solara.component
def LiveTab(dark: bool):
    year_pick = solara.use_reactive(None)
    solara.use_effect(lambda: new_run() if live.value is None else None, [])
    run = live.value
    busy = advance.pending
    key = (tick.value, dark)
    if run is None:
        solara.Text("Building the model…")
        return
    df, last = run.annual, run.model.end
    with solara.Columns([3, 9], gutters_dense=True):
        Settings(busy)
        with solara.Column(gap="12px"):
            Controls(busy)
            if run.error:
                solara.Error(f"The model stopped: {run.error}")
            if not len(df):
                Chart("Starting fleet by firm (GW)", firms_figure(run.fleet, dark), key)
                return
            now, first, y = df.iloc[-1], df.iloc[0], int(df.index[-1])
            cap = group_frame(df, "cap_").drop(columns="interconnector", errors="ignore").sum(axis=1)
            policy = df.cfd_cost_bn + df.ro_cost_bn + df.cm_cost_bn
            with solara.Row(gap="12px", style={"flex-wrap": "wrap"}):
                Kpi("Year simulated", str(y), f"of {START}–{last}")
                Kpi("Wholesale price", f"£{now.price_twa:.0f}/MWh", _delta(now.price_twa, first.price_twa, "£/MWh"))
                Kpi("Carbon intensity", f"{now.intensity_g_kwh:.0f} g/kWh",
                    _delta(now.intensity_g_kwh, first.intensity_g_kwh, "g/kWh"))
                Kpi("Installed capacity", f"{cap.iloc[-1]:.0f} GW", _delta(cap.iloc[-1], cap.iloc[0], "GW"))
                Kpi("Policy cost", f"£{policy.iloc[-1]:.1f}bn/yr", _delta(policy.iloc[-1], policy.iloc[0], "£bn", 1))
                Kpi("Unserved energy", f"{df.unserved_gwh.sum():.1f} GWh", f"total, {int(df.lole_h.sum())} h of shortfall")
            with solara.Columns([1, 1], gutters_dense=True):
                Chart("Installed capacity (GW)", mix_figure(df, "cap_", "GW", dark, last), key)
                Chart("Generation and imports (TWh)", mix_figure(df, "gen_", "TWh", dark, last), key)
            with solara.Columns([1, 1], gutters_dense=True):
                Chart("Wholesale price (£/MWh)", lines_figure(
                    [("Demand-weighted mean", df.price_twa, "blue")], "£/MWh", dark, last,
                    band=("5th to 95th percentile of hours", df.price_p05, df.price_p95), fmt=".0f"), key)
                Chart("Carbon intensity of generation (gCO₂/kWh)",
                      lines_figure([("Carbon intensity", df.intensity_g_kwh, "blue")], "gCO₂/kWh", dark, last, fmt=".0f"), key)
            with solara.Columns([1, 1], gutters_dense=True):
                Chart("Policy cost paid by consumers (£bn/yr)", lines_figure(
                    [("CfD", df.cfd_cost_bn, "blue"), ("Renewables Obligation", df.ro_cost_bn, "orange"),
                     ("Capacity Market", df.cm_cost_bn, "aqua")], "£bn/yr", dark, last, fmt=".2f"), key)
                Chart("Heat pumps and electric vehicles (million)", lines_figure(
                    [("Homes with heat pumps", df.hp_homes_m, "blue"), ("Electric vehicles", df.ev_stock_m, "orange")],
                    "million", dark, last), key)
            Chart(f"Who owns what: capacity by firm after {y} (GW)", firms_figure(run.fleet, dark), key)
            years = sorted(run.model.hourly)
            pick = year_pick.value if year_pick.value in years else years[-1]
            with solara.Card("Hourly prices", margin=0):
                solara.Select("Year", values=years, value=pick, on_value=year_pick.set)
                peak = float(run.model.hourly[pick].price.max())
                solara.Text(f"Price-duration curve; highest hour in {pick}: £{peak:,.0f}/MWh.",
                            style={"font-size": "12px", "opacity": "0.7"})
                Plot(duration_figure(run.model.hourly, pick, dark), [key, pick])
            with solara.Details("Table: annual results of this run"):
                solara.DataFrame(df.round(3).reset_index(), items_per_page=10)
                solara.FileDownload(lambda: df.to_csv().encode(), filename="annual_live_run.csv",
                                    label="Download CSV")


@solara.component
def SavedTab(dark: bool):
    saved = solara.use_memo(load_saved, [])
    metric = solara.use_reactive(next(iter(METRICS)))
    shown = solara.use_reactive(list(saved))
    with_live = solara.use_reactive(True)
    mix_of = solara.use_reactive(next(iter(saved), None))
    run = live.value
    has_live = run is not None and len(run.annual) > 0
    if not saved:
        solara.Info("No saved results yet. Run `python scripts/run_scenarios.py` to create results/annual_*.csv.")
        return
    unit, fn = METRICS[metric.value]
    series = [(n, fn(saved[n]), SCENARIO_HUE.get(n, "grey")) for n in saved if n in shown.value]
    if has_live and with_live.value:
        series.append((LIVE, fn(run.annual), "violet"))
    key = (metric.value, tuple(shown.value), with_live.value, tick.value if with_live.value else 0, dark)
    with solara.Card(margin=0):
        with solara.Row(gap="16px", style={"align-items": "center", "flex-wrap": "wrap"}):
            with solara.Div(style={"min-width": "340px", "flex": "1"}):
                solara.Select("Metric", values=list(METRICS), value=metric.value, on_value=metric.set)
            with solara.Div(style={"min-width": "340px", "flex": "2"}):
                solara.SelectMultiple("Scenarios", values=shown.value, all_values=list(saved), on_value=shown.set)
            solara.Switch(label="Show the live run", value=with_live.value, on_value=with_live.set,
                          disabled=not has_live)
    Chart(f"{metric.value} ({unit})", lines_figure(series, unit, dark, height=380) if series else go.Figure(), key,
          note="Saved runs: results/annual_*.csv (scripts/run_scenarios.py)."
               + ("" if has_live else " Step the model in the Live run tab to compare it here."))
    with solara.Card(margin=0):
        solara.Select("Technology mix of", values=list(saved), value=mix_of.value, on_value=mix_of.set)
    with solara.Columns([1, 1], gutters_dense=True):
        Chart(f"{mix_of.value}: installed capacity (GW)", mix_figure(saved[mix_of.value], "cap_", "GW", dark),
              (mix_of.value, dark))
        Chart(f"{mix_of.value}: generation and imports (TWh)", mix_figure(saved[mix_of.value], "gen_", "TWh", dark),
              (mix_of.value, dark))
    with solara.Details("Table: selected metric by scenario"):
        solara.DataFrame(pd.DataFrame({n: s for n, s, _ in series}).round(2).rename_axis("year").reset_index(),
                         items_per_page=26)


@solara.component
def GapTab(dark: bool):
    gap = solara.use_memo(load_gap, [])
    run = solara.use_reactive("+ strategic mark-ups (full model)")
    year = solara.use_reactive(2050)
    if gap is None:
        solara.Info("No gap results yet. Run `python scripts/run_gap.py` (takes hours) to create results/gap_*.csv.")
        return
    runs = list(gap["summary"].run.unique())
    pick = run.value if run.value in runs else runs[-1]
    years = sorted(int(y) for y in gap["capacity"].year.unique())
    yr = year.value if year.value in years else years[-1]
    Chart("The gap: emergent system cost above the optimum, by run", gap_figure(gap["summary"], dark), dark,
          note="Present value of system cost 2025–2054 at 3.5 %, seed with the median gap. Investment: both fleets "
               "under the same least-cost dispatch. Operation: the agents' realised dispatch against the least-cost "
               "dispatch of their own fleet. The first four runs are the ladder from ideal agents to the full model.")
    with solara.Card(margin=0):
        with solara.Row(gap="16px", style={"align-items": "center", "flex-wrap": "wrap"}):
            with solara.Div(style={"min-width": "340px", "flex": "1"}):
                solara.Select("Run", values=runs, value=pick, on_value=run.set)
            with solara.Div(style={"min-width": "340px", "flex": "1"}):
                solara.SliderValue("Year", value=yr, values=years, on_value=year.set)
    with solara.Columns([1, 1], gutters_dense=True):
        Chart(f"Capacity in {yr}: optimal and emergent (GW)", gap_capacity_figure(gap["capacity"], pick, yr, dark),
              (pick, yr, dark))
        Chart("Annual system cost, undiscounted (£bn/yr)", gap_cost_figure(gap["costs"], pick, dark), (pick, dark))
    with solara.Details("Table: gap by run and seed"):
        solara.DataFrame(gap["summary"].round(2), items_per_page=30)


def _fmt(v: float, unit: str, digits: int) -> str:
    if not np.isfinite(v):
        return "–"
    return f"£{v:,.{digits}f}{unit[1:]}" if unit.startswith("£") else f"{v:,.{digits}f} {unit}"


@solara.component
def StageCard(stage: dict, dark: bool, selected: bool, on_pick):
    """One market in the chain: when it closes, the model's values against outturn, and a button that shows the
    stage's checks below."""
    c = CHROME[dark]
    border = colour("orange", dark) if selected else c["grid"]
    with solara.Card(margin=0, style={"flex": "1 1 190px", "min-width": "190px", "max-width": "260px",
                                      "border-top": f"4px solid {border}", "display": "flex",
                                      "flex-direction": "column"}):
        solara.Text(stage["when"].upper(), style={"font-size": "10px", "letter-spacing": "0.08em", "opacity": "0.65",
                                                   "display": "block"})
        solara.Text(stage["name"], style={"font-size": "16px", "font-weight": "600", "display": "block",
                                          "line-height": "1.25", "margin": "2px 0 6px"})
        for label, m, o, unit, digits in stage["values"]:
            pct = f"{(m - o) / abs(o) * 100:+.0f} %" if np.isfinite(m) and np.isfinite(o) and abs(o) > 1e-9 else ""
            solara.Text(label, style={"font-size": "11px", "opacity": "0.7", "display": "block", "margin-top": "4px"})
            solara.Text(_fmt(m, unit, digits), style={"font-size": "20px", "font-weight": "600", "display": "block",
                                                      "line-height": "1.2"})
            if np.isfinite(o):
                solara.Text(f"outturn {_fmt(o, unit, digits)}  {pct}".rstrip(),
                            style={"font-size": "11px", "opacity": "0.7", "display": "block"})
        solara.Text(stage["about"], style={"font-size": "11px", "opacity": "0.6", "display": "block",
                                           "margin-top": "8px", "flex": "1"})
        if stage["section"]:
            solara.Button("Showing its checks" if selected else "Show its checks", text=True, small=True,
                          on_click=on_pick, style={"margin-top": "6px", "align-self": "flex-start"})


@solara.component
def Arrow(label: str):
    with solara.Div(style={"display": "flex", "flex-direction": "column", "align-items": "center",
                           "justify-content": "center", "flex": "0 0 70px", "min-width": "70px"}):
        solara.Text("→", style={"font-size": "28px", "opacity": "0.5", "line-height": "1"})
        solara.Text(label, style={"font-size": "10px", "opacity": "0.6", "text-align": "center", "line-height": "1.2"})


@solara.component
def ShortRunTab(dark: bool):
    cards = solara.use_memo(load_scorecards, [])
    pick = solara.use_reactive(next(iter(cards), None))
    other = solara.use_reactive("none")
    year = solara.use_reactive(None)
    all_checks = solara.use_reactive(False)
    sections = solara.use_reactive(["Day-ahead", "Intraday", "Imbalance", "Constraints"])
    day_pick = solara.use_reactive(None)
    tag = pick.value if pick.value in cards else next(iter(cards), None)
    years = scorecard_years(cards[tag]) if tag else []
    yr = year.value if year.value in years else (years[-1] if years else None)
    annual_path = RESULTS / f"short_run_{tag}.csv"
    annual = solara.use_memo(lambda: pd.read_csv(annual_path, index_col=0) if tag and annual_path.exists() else None,
                             [tag])
    model_h = solara.use_memo(lambda: load_hourly(RESULTS, tag, yr) if tag else None, [tag, yr])
    out_h = solara.use_memo(lambda: outturn_hours(yr) if yr else None, [yr])
    if not cards:
        solara.Info("No short-run scorecard yet. Run `python scripts/short_run_scorecard.py 2023 2024 2025 --tag NAME` "
                    "to create results/short_run_scorecard_NAME.csv (about 15 minutes a year).")
        return
    sc = cards[tag]
    if not all_checks.value:        # the day-ahead price against MID (intraday trading) is kept only for reference
        sc = sc[~sc.index.str.contains("not like-for-like")]
    oth = cards.get(other.value) if other.value != tag else None
    with solara.Card(margin=0):
        with solara.Row(gap="16px", style={"align-items": "center", "flex-wrap": "wrap"}):
            with solara.Div(style={"min-width": "220px", "flex": "1"}):
                solara.Select("Scorecard run", values=list(cards), value=tag, on_value=pick.set)
            with solara.Div(style={"min-width": "220px", "flex": "1"}):
                solara.Select("Compare with run", values=["none"] + [k for k in cards if k != tag], value=other.value,
                              on_value=other.set)
            with solara.Div(style={"min-width": "200px", "flex": "1"}):
                solara.SliderValue("Year", value=yr, values=years, on_value=year.set)
            solara.Switch(label="Show checks that are not like-for-like", value=all_checks.value,
                          on_value=all_checks.set)
        solara.Text("Back-casts: each year with its own weather, fuel prices and fleet, seed 42, network stage every "
                    "hour (scripts/short_run_scorecard.py). Outturn: IMRP day-ahead auctions, Elexon MID and system "
                    "prices, NESO balancing costs and volumes, Elexon BM acceptances, NESO and Elexon generation. "
                    "Volumes are checks, never calibration targets.",
                    style={"font-size": "12px", "opacity": "0.7", "display": "block", "margin-top": "6px"})

    # the chain: each market in the order it closes, and what it hands on to the next
    solara.Text(f"The short-run markets in {yr}, in the order they close",
                style={"font-size": "18px", "font-weight": "600", "display": "block", "margin": "4px 0 -4px"})
    chain = market_chain(sc, annual, yr)
    with solara.Div(style={"display": "flex", "flex-wrap": "wrap", "gap": "8px 0", "align-items": "stretch"}):
        for st in chain:
            selected = st["section"] is not None and sections.value == [st["section"]]
            StageCard(st, dark, selected, on_pick=(lambda s=st["section"]: sections.set([s])))
            if st["passes"]:
                Arrow(st["passes"])

    # a day through the markets: the same hours in every market
    if model_h is not None:
        notable = notable_days(model_h)
        n_days = len(model_h) // 24
        day = day_pick.value if day_pick.value is not None and 0 <= day_pick.value < n_days \
            else next(iter(notable.values()))
        date = (pd.Timestamp(f"{yr}-01-01") + pd.Timedelta(days=day)).strftime("%a %d %B %Y")
        with solara.Card(f"A day through the markets: {date}", margin=0):
            with solara.Row(gap="8px", style={"flex-wrap": "wrap", "align-items": "center"}):
                for label, d in notable.items():
                    solara.Button(label, small=True, outlined=d != day, color="primary" if d == day else None,
                                  on_click=lambda d=d: day_pick.set(d))
                with solara.Div(style={"min-width": "260px", "flex": "1"}):
                    solara.SliderInt("Day of the year", value=day, min=0, max=n_days - 1, on_value=day_pick.set,
                                     thumb_label=False)
            solara.Text("The same hours in every market: what the day-ahead auction scheduled, where intraday "
                        "trading and the imbalance price then went, and what NESO did for the network. Model in "
                        "orange; outturn grey where GB publishes it hour by hour.",
                        style={"font-size": "12px", "opacity": "0.7", "display": "block"})
            with solara.Columns([1, 1], gutters_dense=True):
                Plot(day_prices_figure(model_h, out_h, day, dark), [tag, yr, day, dark])
                Plot(day_flows_figure(model_h, day, dark), [tag, yr, day, dark, "flows"])
    else:
        solara.Info(f"No hourly results for {tag} {yr}: re-run scripts/short_run_scorecard.py with --tag {tag} to "
                    "see a day through the markets.", dense=True)

    if sc.index.str.endswith(ELEXON_SO).any():
        Chart(f"Constraint volumes by technology, {yr}: model against Elexon (TWh)",
              constraint_volume_figure(sc, yr, dark), (tag, yr, dark),
              note="Elexon BOAV acceptances joined to BOALF flags: system-flagged actions, mostly constraints "
                   "(some reserve). Model: the network stage's redispatch.")
    present = [s for s in SHORT_RUN_SECTIONS if (sc.section == s).any()]
    with solara.Card(margin=0):
        solara.SelectMultiple("Checks shown, by market", values=[s for s in sections.value if s in present],
                              all_values=present, on_value=sections.set)
    for section in [s for s in present if s in sections.value]:
        Chart(f"{section}: model and outturn by year", scorecard_figure(sc, section, dark, oth, other.value),
              (tag, other.value, section, dark, all_checks.value))
    with solara.Details("Table: the scorecard, with the model's difference from outturn (%)"):
        t = scorecard_table(sc).round(2).reset_index()
        with solara.Div(style={"overflow-x": "auto", "max-width": "100%"}):     # wide: scroll, not the page
            solara.DataFrame(t, items_per_page=25)


@solara.component
def Page():
    dark_page = solara.use_reactive(False)
    dark = dark_page.value
    solara.Title("pypsa-gb-abm dashboard")
    _PageHelper.element(on_dark=dark_page.set)
    with solara.AppBar():
        solara.lab.ThemeToggle()
    with solara.AppBarTitle():
        solara.Text("GB electricity market ABM")
    with solara.Column(gap="12px", style={"padding": "12px 16px", "max-width": "1700px", "margin": "0 auto"}):
        with solara.lab.Tabs(value=tab):
            solara.lab.Tab("Live run")
            solara.lab.Tab("Saved scenarios")
            solara.lab.Tab("Optimal vs emergent")
            solara.lab.Tab("Short-run markets")
        if tab.value == 0:
            LiveTab(dark)
        elif tab.value == 1:
            SavedTab(dark)
        elif tab.value == 2:
            GapTab(dark)
        else:
            ShortRunTab(dark)
