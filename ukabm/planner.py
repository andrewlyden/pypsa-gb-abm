"""The optimum (Run 1) and the shared evaluator, both on a single GB bus in PyPSA.

* `plan`: least-cost capacity expansion with perfect foresight over 5-year investment periods
  (PyPSA multi-investment-period LP). Same technologies, costs, fuel and carbon paths, weather
  profiles, interconnector markets, electrolysers and starting fleet as the agent-based model, and the
  agent run's realised inflexible demand (base + heat pumps + EVs) in each period, so that only the
  decisions differ. Build rates are limited (config.PLANNER_BUILD_MW_PER_YEAR) and nothing new can
  come online before its lead time.
* `evaluate`: least-cost hourly dispatch (8760 h, perfect foresight) of a given fleet in one year,
  costed with ukabm.costs. Both capacity pathways (the planner's and the agents') go through it, so the
  difference between them is due to what was built, not to two different dispatch models.

Both are copperplate, like the wholesale market in the agent model. Both hold the same reserve and
response requirement (config.RESERVE, README item 9), the services the agents' batteries are paid for
outside the hourly market.

The planner can be held to the same target as the agents' system (README item 10a; scenario key
``planner_target``, or the ``target`` argument of ``plan``):

* ``"none"`` (default): least cost, no emissions or capacity target beyond the carbon price.
* ``"emissions"``: a CO2 budget over the horizon equal to the agents' emissions (each period year
  standing for the years of its period), a PyPSA ``GlobalConstraint`` on primary energy. ukabm.gap
  passes the evaluator's dispatch of the agents' fleet (or, with scenario ``planner_emissions =
  "realised"``, the agents' realised emissions), and scores both fleets with the cap's shadow price
  added to the carbon price (``evaluate(..., co2_adder=)``).
* ``"emissions_period"``: the same, as a cap in each period after the first.
* ``"pathway"``: at least the capacity the government targets in each period (``pathway_minimum_mw``).
"""
from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import (DEFAULTS, capex_kw, fom_kw, CFD_TARGET_GW, PLANNER_EXTREME_DAYS, TECHS, STORAGE_TECHS, VRE_TECHS, SOCIAL_DISCOUNT_RATE,
                     PLANNER_BUILD_MW_PER_YEAR, RESERVE, holding_cost,
                     INFLEXIBILITY, INERTIA, inertia_level)
from .costs import COMPONENTS, Unit, crf, fixed_costs, variable_cost
from .scenarios import PLANNER_TARGETS

log = logging.getLogger(__name__)
# one thread per solve: gap runs are parallelised across processes
HIGHS_OPTIONS = {"output_flag": False, "threads": 1}
NEW_TECHS = ("wind_offshore", "wind_onshore", "solar", "battery", "ccgt", "ocgt", "gas_ccs",
             "h2_turbine", "nuclear")


def _quiet():
    for name in ("pypsa", "linopy", "highspy"):
        logging.getLogger(name).setLevel(logging.ERROR)


def _avail(model, u, hours, weights=None):
    """Availability of *u* in the sampled *hours*. With *weights* (a sample), wind and solar profiles
    are rescaled so their weighted sample mean equals the annual mean (sampling noise removed).
    ``u.online`` selects the fleet or the new-build profile (GBMarketModel.cf_profile)."""
    cf = model.cf_profile(u.tech, u.online)
    if cf is not None:
        x = cf[hours]
        if weights is not None:
            x = np.clip(x * cf.mean() / max(float((x * weights).sum() / weights.sum()), 1e-9), 0, 1)
        return x
    a = TECHS[u.tech].availability if u.availability is None else u.availability
    return np.full(len(hours), a)


def _groups(model, units):
    """Aggregate units with identical cost, availability and profile: {(tech, eff, avail, online): mw},
    where *online* is the first year of one unit of the group (it selects the group's profile)."""
    g, rep = {}, {}
    for u in units:
        eff = None if u.efficiency is None else round(u.efficiency, 2)
        k = (u.tech, eff, u.availability, model.cf_key(u.tech, u.online))
        g[k] = g.get(k, 0.0) + u.mw
        rep.setdefault(k, u.online)
    return {(k[0], k[1], k[2], rep[k]): mw for k, mw in g.items()}


def _trade_and_h2(model, year, hours):
    """Interconnector import offers / export bids and electrolysers as (name, p_nom, price, sign)."""
    imports, exports = model.interconnector_tranches(year)     # along each market's supply curve
    out = []
    for i, b in enumerate(imports):
        out.append((f"import{b.key}_{i}", float(np.max(b.avail)), np.broadcast_to(b.price, (model.H,))[hours], 1))
    for i, b in enumerate(exports):
        out.append((f"export{b.key}_{i}", float(np.max(b.avail)), np.broadcast_to(b.price, (model.H,))[hours], -1))
    h2 = model.h2.capacity_mw(year)
    if h2 > 0:
        out.append(("electrolyser", h2, np.full(len(hours), model.h2.wtp()), -1))
    return out


# ----------------------------------------------------------------------------- reserve and response
def reserve_settings(model) -> dict | None:
    """config.RESERVE with the scenario's ``reserve`` overrides; None when switched off (scale 0)."""
    s = dict(RESERVE)
    s.update(model.scenario.get("reserve", {}) or {})
    k = float(s.pop("scale", 1.0))
    for key in ("response_mw", "vre_share", "load_share", "forecast_z"):
        s[key] = float(s.get(key, 0.0)) * k
    if s["response_mw"] <= 0 and s["vre_share"] <= 0 and s["load_share"] <= 0 and s["forecast_z"] <= 0:
        return None
    return s


def forecast_reserve_coeffs(s) -> tuple[float, float, float]:
    """Reserve for forecast error (config.RESERVE forecast_z): MW = a + b x wind MW + c x solar MW in
    daylight hours, with (a, b, c) = forecast_z x the real-time error's standard deviations (demand MW,
    wind and solar per MW of capacity), FORECAST_ERROR x INTRADAY_ERROR_SHARE."""
    from .config import FORECAST_ERROR, INTRADAY_ERROR_SHARE
    z = float(s.get("forecast_z", 0.0)) * INTRADAY_ERROR_SHARE
    return (z * FORECAST_ERROR["demand_sd_mw"], z * FORECAST_ERROR["wind_sd_cf"], z * FORECAST_ERROR["solar_sd_cf"])


def _neso_reserve(model, year):
    """NESO's reserve and response requirement (SystemOperator.reserve_requirement), the one the agents'
    market buys; config.RESERVE with the scenario's overrides for a model without a system operator."""
    op = getattr(model, "operator", None)
    return op.reserve_requirement(year) if op is not None else reserve_settings(model)


def _zeros(a):
    """Zeros shaped like DataArray *a* (variable bounds can be -inf, so not a * 0)."""
    return a.copy(data=np.zeros(a.shape))


def _active(n, c, names):
    """(snapshots x names) array: 1 where the asset exists in the snapshot's investment period."""
    if len(n.investment_periods) == 0:
        return np.ones((len(n.snapshots), len(names)))
    out = np.zeros((len(n.snapshots), len(names)))
    per = n.snapshots.get_level_values(0)
    for p in n.investment_periods:
        out[per == p] = n.get_active_assets(c, p).reindex(names).fillna(False).astype(float).values
    return out


def _capacity(m, n, c, names, factor):
    """Sum over *names* of factor (snapshots x names) x p_nom, as (constant, expression or None) by
    snapshot; extendable assets contribute through their p_nom variable."""
    df = n.static(c) if hasattr(n, "static") else getattr(n, {"Generator": "generators",
                                                              "StorageUnit": "storage_units"}[c])
    ext = df.loc[names, "p_nom_extendable"].values.astype(bool)
    const = (factor[:, ~ext] * df.loc[names, "p_nom"].values[~ext]).sum(axis=1)
    expr = None
    if ext.any():
        en = list(np.asarray(names)[ext])
        tmpl = m[f"{c}-p"].lower.sel(name=en) if c == "Generator" else m[f"{c}-p_dispatch"].lower.sel(name=en)
        expr = (m[f"{c}-p_nom"].sel(name=en) * tmpl.copy(data=factor[:, ext])).sum("name")
    return const, expr


def _add_reserve(n, s):
    """Reserve and response constraints (see config.RESERVE) on a PyPSA network being optimised.
    Assets are identified by their carrier (= ukabm technology)."""
    m = n.model
    gens = n.generators.index[n.generators.carrier.isin(s["generators"])]
    stor = n.storage_units.index[n.storage_units.carrier.isin(s["storage"])]
    vre = n.generators.index[n.generators.carrier.isin(VRE_TECHS)]
    snap = m["Generator-p"].lower.isel(name=0, drop=True)        # template with the snapshot coordinate
    ns = len(n.snapshots)
    load = n.loads_t.p_set.sum(axis=1).values if len(n.loads) else np.zeros(ns)

    w = n.snapshot_weightings.objective.values.astype(float)
    if len(n.investment_periods):
        w = w * n.investment_period_weightings.objective.reindex(n.snapshots.get_level_values(0)).values
    cost = 0

    def hold(var, names):
        """Holding cost (README item 56) of reserve variable *var* over *names*, weighted to the objective."""
        c = np.array([holding_cost(s, n.generators.carrier.get(x, None) or n.storage_units.carrier.get(x, None))
                      for x in names])
        if not c.any():
            return 0
        return (var * var.lower.copy(data=w[:, None] * c[None, :])).sum()

    held = 0
    held_storage_response = 0
    if len(gens):
        p = m["Generator-p"].sel(name=list(gens))
        r = m.add_variables(lower=_zeros(p.lower), name="Generator-reserve")
        pmax = n.get_switchable_as_dense("Generator", "p_max_pu")[gens].values * _active(n, "Generator", gens)
        ext = n.generators.loc[gens, "p_nom_extendable"].values.astype(bool)
        if (~ext).any():
            fx = list(gens[~ext])
            rhs = p.lower.sel(name=fx).copy(data=pmax[:, ~ext] * n.generators.loc[fx, "p_nom"].values)
            m.add_constraints(r.sel(name=fx) + p.sel(name=fx) <= rhs, name="Generator-reserve-headroom-fix")
        if ext.any():
            ex = list(gens[ext])
            f = p.lower.sel(name=ex).copy(data=pmax[:, ext])
            m.add_constraints(r.sel(name=ex) + p.sel(name=ex) - f * m["Generator-p_nom"].sel(name=ex) <= 0,
                              name="Generator-reserve-headroom-ext")
        held = r.sum("name")
        cost = cost + hold(r, list(gens))
    if len(stor):
        pdis = m["StorageUnit-p_dispatch"].sel(name=list(stor))
        psto = m["StorageUnit-p_store"].sel(name=list(stor))
        soc = m["StorageUnit-state_of_charge"].sel(name=list(stor))
        rf = m.add_variables(lower=_zeros(pdis.lower), name="StorageUnit-response")
        rr = m.add_variables(lower=_zeros(pdis.lower), name="StorageUnit-reserve")
        act = _active(n, "StorageUnit", stor)
        ext = n.storage_units.loc[stor, "p_nom_extendable"].values.astype(bool)
        if (~ext).any():
            fx = list(stor[~ext])
            rhs = pdis.lower.sel(name=fx).copy(data=act[:, ~ext] * n.storage_units.loc[fx, "p_nom"].values)
            m.add_constraints(rf.sel(name=fx) + rr.sel(name=fx) + pdis.sel(name=fx) - psto.sel(name=fx) <= rhs,
                              name="StorageUnit-reserve-headroom-fix")
        if ext.any():
            ex = list(stor[ext])
            f = pdis.lower.sel(name=ex).copy(data=act[:, ext])
            m.add_constraints(rf.sel(name=ex) + rr.sel(name=ex) + pdis.sel(name=ex) - psto.sel(name=ex)
                              - f * m["StorageUnit-p_nom"].sel(name=ex) <= 0, name="StorageUnit-reserve-headroom-ext")
        m.add_constraints(s["hours"] * (rf + rr) - soc <= 0, name="StorageUnit-reserve-energy")
        held = held + rr.sum("name")
        held_storage_response = rf.sum("name")
        cost = cost + hold(rf, list(stor)) + hold(rr, list(stor))

    # requirements, each with a penalised shortfall
    if s["response_mw"] > 0:
        short = m.add_variables(lower=_zeros(snap), name="Reserve-response-shortfall")
        m.add_constraints(held_storage_response + short >= snap.copy(data=np.full(ns, s["response_mw"])),
                          name="Reserve-response")
        cost = cost + (short * snap.copy(data=w * s["shortfall_cost"])).sum()
    if s["vre_share"] > 0 or s["load_share"] > 0 or s.get("forecast_z", 0) > 0:
        req = s["load_share"] * load
        lhs = held
        if s["vre_share"] > 0 and len(vre):
            pmax = n.get_switchable_as_dense("Generator", "p_max_pu")[vre].values * _active(n, "Generator", vre)
            const, expr = _capacity(m, n, "Generator", list(vre), pmax)
            req = req + s["vre_share"] * const
            if expr is not None:
                lhs = lhs - s["vre_share"] * expr
        if s.get("forecast_z", 0) > 0:        # forecast error: wind and solar capacity (solar in daylight)
            a, b_w, c_s = forecast_reserve_coeffs(s)
            req = req + a
            pmax_all = n.get_switchable_as_dense("Generator", "p_max_pu")
            for names, coef, daylight in ((n.generators.index[n.generators.carrier.isin(["wind_onshore", "wind_offshore"])], b_w, False),
                                          (n.generators.index[n.generators.carrier == "solar"], c_s, True)):
                if not len(names) or coef <= 0:
                    continue
                fac = _active(n, "Generator", names)
                if daylight:
                    fac = fac * (pmax_all[names].values > 0)
                const, expr = _capacity(m, n, "Generator", list(names), fac)
                req = req + coef * const
                if expr is not None:
                    lhs = lhs - coef * expr
        short = m.add_variables(lower=_zeros(snap), name="Reserve-reserve-shortfall")
        m.add_constraints(lhs + short >= snap.copy(data=req), name="Reserve-reserve")
        cost = cost + (short * snap.copy(data=w * s["shortfall_cost"])).sum()
    m.add_objective(m.objective.expression + cost, overwrite=True)


INERTIA_SHORTFALL_COST = 100.0    # GBP per MVA.s per hour of inertia below the requirement (evaluator)


def _add_inertia(n, model, year):
    """System inertia requirement (config.INERTIA, README item 57) on the evaluator's network, which uses
    linearised unit commitment: committable thermal plant contributes h / power factor per MW online
    (its status times its rating), other synchronous plant per MW it generates, plus NESO's
    contracted providers and half the pumped-storage fleet (as in the agents' market). A shortfall is
    allowed at INERTIA_SHORTFALL_COST."""
    m = n.model
    inr = INERTIA
    pf, hs = inr["power_factor"], inr["h_s"]
    snap = m["Generator-p"].lower.isel(name=0, drop=True)
    ns = len(n.snapshots)
    required, const = (model.operator.inertia_requirement(year) if hasattr(model, "operator") else
                       (inertia_level(inr["requirement_gva_s"], year) * 1e3,
                        inertia_level(inr["contracted_gva_s"], year) * 1e3))
    ps = n.storage_units.index[n.storage_units.carrier == "pumped_hydro"]
    const += hs.get("pumped_hydro", 0.0) * 0.5 * float(n.storage_units.loc[ps, "p_nom"].sum()) / pf
    lhs = 0
    gens = n.generators
    com = gens.index[gens.committable & gens.carrier.isin(list(hs))]
    if len(com):
        c = np.array([hs[x] / pf * gens.at[g, "p_nom"] for g, x in zip(com, gens.loc[com, "carrier"])])
        st = m["Generator-status"].sel(name=list(com))
        lhs = lhs + (st * st.lower.copy(data=np.broadcast_to(c, (ns, len(com))).copy())).sum("name")
    oth = gens.index[~gens.committable & gens.carrier.isin(list(hs))]
    if len(oth):
        c = np.array([hs[x] / pf for x in gens.loc[oth, "carrier"]])
        p = m["Generator-p"].sel(name=list(oth))
        lhs = lhs + (p * p.lower.copy(data=np.broadcast_to(c, (ns, len(oth))).copy())).sum("name")
    short = m.add_variables(lower=snap.copy(data=np.zeros(ns)), name="Inertia-shortfall")
    # inertia from demand and embedded generation at each snapshot's load (config.INERTIA), as in the market
    from .config import demand_inertia
    load = n.loads_t.p_set.sum(axis=1).reindex(n.snapshots).fillna(0.0).values if len(n.loads_t.p_set.columns) \
        else np.zeros(ns)
    req = required - const - demand_inertia(load)
    m.add_constraints(lhs + short >= snap.copy(data=np.broadcast_to(req, (ns,)).copy()), name="Inertia")
    w = n.snapshot_weightings.objective.values.astype(float)
    m.add_objective(m.objective.expression + (short * snap.copy(data=w * INERTIA_SHORTFALL_COST)).sum(),
                    overwrite=True)


def _start_cost(n, weights) -> float:
    """Start-up cost of the committable plant over the solved snapshots, GBP (weighted to the year)."""
    if "Generator-start_up" not in n.model.variables:
        return 0.0
    su = n.model["Generator-start_up"].solution
    cost = n.generators.loc[su.coords["name"].values, "start_up_cost"].values
    return float((su.values * cost[None, :]).sum() * weights)


def _holding_cost(n, s, weights) -> float:
    """Cost of the reserve and response held over the solved snapshots, GBP (weighted to the year)."""
    tot = 0.0
    for k, comp in (("Generator-reserve", n.generators), ("StorageUnit-response", n.storage_units),
                    ("StorageUnit-reserve", n.storage_units)):
        if k in n.model.variables:
            sol = n.model[k].solution
            c = np.array([holding_cost(s, comp.carrier[x]) for x in sol.coords["name"].values])
            tot += float((sol.values * c[None, :] * np.asarray(weights).reshape(-1, 1)).sum())
    return tot


def _shortfall_mwh(n, weights) -> float:
    """Reserve not held over the solved snapshots, MWh (weighted to the year)."""
    tot = 0.0
    for k in ("Reserve-response-shortfall", "Reserve-reserve-shortfall"):
        if k in n.model.variables:
            tot += float((n.model[k].solution.values * weights).sum())
    return tot


# --------------------------------------------------------------------------------------- evaluator
def evaluate(model, year: int, units, load: np.ndarray, hours=None, co2_adder: float = 0.0) -> dict:
    """Least-cost dispatch of *units* (active in *year*) against *load* (MW, hourly). Returns
    {'costs': {component: GBP/yr}, 'gen': {tech: MWh}, 'unserved_mwh', 'emissions_t'}.

    *co2_adder* (GBP/t): added to the published carbon price of GB plant, in dispatch and in the carbon
    cost. ukabm.gap sets it to the emissions-matched planner's shadow CO2 price (README item 10a), for
    both fleets; interconnector prices are left as they are (the cap is GB's)."""
    import pypsa
    _quiet()
    hours = np.arange(model.H) if hours is None else np.asarray(hours)
    w = model.H / len(hours)
    units = [u for u in units if u.active(year)]
    flex = bool(getattr(model, "inflexibility", False))      # unit commitment and inertia (README item 57)
    # README item 58: with forecast error the plant is committed on the forecasts the agents see, then
    # dispatched on the actual values with that commitment (two stages, below). Commitment is final at the
    # intraday stage when there is an intraday market (the agents may start plant there), else day-ahead.
    fe = None
    if flex and getattr(model, "balancing_on", False):
        fe = model._forecast_errors(year, "intraday" if model.scenario.get("intraday", True) else "day_ahead")
    if fe is None:
        return _evaluate_stage(model, year, units, load, hours, w, flex, co2_adder=co2_adder)
    vre_err = {"wind_onshore": fe["wind"][hours], "wind_offshore": fe["wind"][hours], "solar": fe["solar"][hours]}
    load_fc = np.asarray(load, dtype=float).copy()
    load_fc[hours] = load_fc[hours] + fe["demand"][hours]
    day_ahead = _evaluate_stage(model, year, units, load_fc, hours, w, flex, vre_err=vre_err, co2_adder=co2_adder)
    out = _evaluate_stage(model, year, units, load, hours, w, flex, status=day_ahead["status"], co2_adder=co2_adder)
    out["costs"]["fuel"] += day_ahead["start_cost"]         # starts are decided at the commitment stage
    return out


def _evaluate_stage(model, year, units, load, hours, w, flex, vre_err=None, status=None, co2_adder=0.0) -> dict:
    """One least-cost dispatch for evaluate(). *vre_err*: forecast errors added to wind and solar
    availability (the day-ahead stage). *status*: committed share of each committable generator by hour,
    fixed (the real-time stage: no unit commitment or inertia constraint, which the commitment met)."""
    import pypsa
    n = pypsa.Network()
    n.set_snapshots(pd.RangeIndex(len(hours)))
    # objective and generator energy scale with the sampling weight; storage steps one hour per snapshot
    n.snapshot_weightings = n.snapshot_weightings.astype(float).assign(objective=w, generators=w, stores=1.0)
    n.add("Bus", "GB")
    n.add("Load", "load", bus="GB", p_set=load[hours])
    n.add("Generator", "shed", bus="GB", p_nom=1e6, marginal_cost=model.policy.voll)
    info = {}
    for i, ((tech, eff, av, online), mw) in enumerate(_groups(model, units).items()):
        name = f"{tech}_{i}"
        if tech in STORAGE_TECHS:
            e = np.sqrt(TECHS[tech].efficiency)
            n.add("StorageUnit", name, bus="GB", carrier=tech, p_nom=mw, max_hours=STORAGE_TECHS[tech],
                  efficiency_store=e, efficiency_dispatch=e, marginal_cost=TECHS[tech].vom,
                  cyclic_state_of_charge=True)
        else:
            u = Unit(tech, mw, online, year, eff, av)
            mc = model.srmc(tech, year, efficiency=eff) + co2_adder * _co2_rate(tech, eff)
            uc = {}
            pmax = _avail(model, u, hours)
            if vre_err is not None and tech in vre_err:
                pmax = np.clip(pmax + vre_err[tech], 0.0, 1.0)
            committable = flex and (tech in INFLEXIBILITY["min_stable"] or tech in INFLEXIBILITY["start_cost"])
            if committable and status is None:
                # README item 57: the same minimum stable output and start costs as the agents' market
                uc = dict(committable=True, p_min_pu=INFLEXIBILITY["min_stable"].get(tech, 0.0),
                          start_up_cost=model.start_cost(tech, year) * mw)    # wear + start fuel, as the agents
            elif committable and name in status and tech != "ocgt":   # committed day-ahead (OCGT is fast)
                on = np.clip(status[name], 0.0, 1.0)
                uc = dict(p_min_pu=INFLEXIBILITY["min_stable"].get(tech, 0.0) * on)
                pmax = np.minimum(pmax, on)
            n.add("Generator", name, bus="GB", carrier=tech, p_nom=mw, p_max_pu=pmax,
                  marginal_cost=mc, **uc)
        info[name] = (tech, eff)
    trade = {}
    for name, p_nom, price, sign in _trade_and_h2(model, year, hours):
        if sign > 0:
            n.add("Generator", name, bus="GB", p_nom=p_nom, marginal_cost=price)
        else:
            n.add("Generator", name, bus="GB", p_nom=p_nom, p_max_pu=0.0, p_min_pu=-1.0, marginal_cost=price)
        trade[name] = price
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rs = _neso_reserve(model, year)

        def extra(n_, s_):
            if rs:
                _add_reserve(n_, rs)
            if uc_stage:
                _add_inertia(n_, model, year)
        uc_stage = flex and status is None
        ok, cond = n.optimize(solver_name="highs", solver_options=HIGHS_OPTIONS, progress=False,
                              extra_functionality=extra if (rs or uc_stage) else None,
                              linearized_unit_commitment=uc_stage)
    if ok != "ok":
        raise RuntimeError(f"evaluator dispatch failed in {year}: {ok} {cond}")
    short = _shortfall_mwh(n, w) if rs else 0.0
    gp, sp = n.generators_t.p, n.storage_units_t.p
    c = dict.fromkeys(COMPONENTS, 0.0)
    c.update(fixed_costs(units, year, model.start))
    gen, em = {}, 0.0
    for name, (tech, eff) in info.items():
        if tech in STORAGE_TECHS:
            dis = float(sp[name].clip(lower=0).sum()) * w
            c["fuel"] += TECHS[tech].vom * dis
            gen[tech] = gen.get(tech, 0.0) + dis
            continue
        e = float(gp[name].sum()) * w
        for k, v in variable_cost(tech, eff, e, year, model.fuels, model.policy).items():
            c[k] += v
        gen[tech] = gen.get(tech, 0.0) + e
        t = TECHS[tech]
        if t.fuel is not None:
            e_t = e / (eff or t.efficiency) * t.co2_t_per_mwh_fuel
            em += e_t
            c["carbon"] += co2_adder * e_t
    for name, price in trade.items():
        val = float((gp[name].values * price).sum()) * w
        if name == "electrolyser":
            c["h2_value"] += val
        else:
            c["trade"] += val
            if name.startswith("import"):
                gen["imports"] = gen.get("imports", 0.0) + float(gp[name].sum()) * w
    shed = float(gp["shed"].sum()) * w
    # reserve not held is costed with unserved energy (it is a reliability shortfall)
    c["unserved"] = shed * model.policy.voll + (short * rs["shortfall_cost"] if rs else 0.0)
    c["fuel"] += _holding_cost(n, rs, w) if rs else 0.0     # holding reserve, as in the agents' market
    starts = _start_cost(n, w) if uc_stage else 0.0         # starts (README item 57)
    committed = {}
    if uc_stage and "Generator-status" in n.model.variables:
        sol = n.model["Generator-status"].solution
        committed = {g: sol.sel(name=g).values for g in sol.coords["name"].values}
    if vre_err is None:          # a real-time or single-stage dispatch counts its own starts, if any
        c["fuel"] += starts
    return {"costs": c, "gen": gen, "unserved_mwh": shed, "emissions_t": em, "reserve_shortfall_mwh": short,
            "status": committed, "start_cost": starts}


# ----------------------------------------------------------------------------------------- planner
@dataclass
class Plan:
    periods: list
    built_mw: pd.DataFrame                     # index period, columns tech: new capacity built in period
    units: list = field(default_factory=list)  # new-build Units (online = period)
    objective: float = float("nan")
    hours: np.ndarray | None = None
    target: str = "none"                       # planner_target the plan was held to (README item 10a)
    emissions_t: dict = field(default_factory=dict)       # {period: tCO2 a year} in the planner's own dispatch
    emissions_cap_t: dict = field(default_factory=dict)   # {period: tCO2 a year} the agents' emissions (cap)
    co2_price: dict = field(default_factory=dict)         # {period: GBP/t} shadow price of the cap, period money
    pathway_target_mw: dict = field(default_factory=dict)  # {tech: {period: MW}} the government's pathway
    pathway_min_mw: dict = field(default_factory=dict)     # {tech: {period: MW}} the minimum imposed (reachable)
    capacity_mw: dict = field(default_factory=dict)        # {tech: {period: MW}} existing + built, active


def planner_target(model, target: str | None = None) -> str:
    """The target the planner is held to: *target*, else the scenario's ``planner_target`` (default none)."""
    t = model.scenario.get("planner_target", "none") if target is None else target
    if t not in PLANNER_TARGETS:
        raise ValueError(f"planner_target must be one of {PLANNER_TARGETS}, not {t!r}")
    return t


def pathway_minimum_mw(model, periods) -> dict:
    """{tech: {period: MW}}: the capacity the government targets in each period, which the pathway-matched
    planner must at least reach. Wind and solar: the government's target path (``model.target_gw``, the
    FES pathway, with the scenario's ``cfd_targets_gw``), as TargetTracking uses it. Gas CCS and hydrogen
    power: the pathway's capacity that the government tenders for (``GBMarketModel.dpa_round``), under the
    same conditions. Nuclear and pumped hydro are not here: both runs get them as committed plant.

    A government that tracks no pathway sets no minimum: no CfDs (``policy.cfd_enabled`` false), the
    ``fixed`` government (a fixed volume a year) and the ``least_cost`` one (which tracks the unconstrained
    plan) for wind and solar; ``fixed`` and no FES pathway for gas CCS and hydrogen power."""
    from .institutions import CFD_TECHS
    from .model import DPA_TECHS
    sc = model.scenario
    gov = sc.get("government", DEFAULTS["government"])
    out = {}
    if model.policy.cfd_enabled and gov not in ("fixed", "least_cost"):
        paths = {t: model.target_gw(t) for t in CFD_TECHS}
        paths.update(sc.get("cfd_targets_gw", {}) or {})
        for tech, path in paths.items():
            ys = sorted(path)
            out[tech] = {p: 1000 * float(np.interp(p, ys, [path[y] for y in ys])) for p in periods}
    drivers = getattr(model, "drivers", None)
    if drivers is not None and model.policy.dpa_enabled and gov != "fixed":
        for tech in DPA_TECHS:
            out[tech] = {p: drivers.dispatchable_mw(tech, p) for p in periods}
    banned = set(sc.get("banned_techs", []) or [])
    return {t: v for t, v in out.items() if t not in banned}


def _co2_rate(tech, eff=None) -> float:
    """tCO2 per MWh of electricity, as the evaluator and the agents' market count it."""
    t = TECHS[tech]
    return 0.0 if t.fuel is None else t.co2_t_per_mwh_fuel / (eff or t.efficiency)


def _add_pathway(n, mins):
    """Minimum active capacity by technology and period (the pathway-matched planner): existing plant
    plus the new-build assets active in the period. *mins*: {tech: {period: MW}}, already reachable."""
    m = n.model
    g = n.generators
    for tech, by_period in mins.items():
        for p, mw in by_period.items():
            act = n.get_active_assets("Generator", p)
            names = g.index[(g.carrier == tech) & act.reindex(g.index).fillna(False).values.astype(bool)]
            ext = [x for x in names if g.at[x, "p_nom_extendable"]]
            fixed = float(g.loc[[x for x in names if not g.at[x, "p_nom_extendable"]], "p_nom"].sum())
            if mw <= fixed + 1e-6 or not ext:
                continue
            m.add_constraints(m["Generator-p_nom"].sel(name=ext).sum() >= mw - fixed,
                              name=f"Pathway-{tech}-{p}")


def reference_net_load(model, period: int, load: np.ndarray) -> np.ndarray:
    """Hourly load net of wind and solar for a reference fleet: the government's capacity target path
    (config.CFD_TARGET_GW) at *period*, on the fleet profiles. Used only to find the days on which any
    plausible fleet is short of energy, so the reference does not depend on the agents' run or on the
    plan being made."""
    net = np.asarray(load, dtype=float).copy()
    for tech in CFD_TARGET_GW:
        path = model.target_gw(tech)
        ys = sorted(path)
        gw = float(np.interp(period, ys, [path[y] for y in ys]))
        net -= gw * 1000 * model.cf_profile(tech, model.start)
    return net


def sample_days(model, loads: dict, every: int = 7, extreme: int | None = None):
    """A stratified sample of days. Returns (ordinary days, extreme days), each sorted.

    * extreme days: for each period, the *extreme* days with the highest daily peak of the reference
      net load and the *extreme* days with the highest daily mean (``reference_net_load``). They are
      the days that set firm capacity and the cost of unserved energy; each stands for itself.
    * ordinary days: one day in every *every* of the rest, the position within each block rotating so
      that the weekdays are sampled about equally often (exactly so before the extreme days are
      taken out); they share the weight of all non-extreme days.

    A plain one-in-seven sample holds few or none of the scarcity days, so a plan made on it is short
    of firm capacity on the full year (foundations review F3)."""
    extreme = PLANNER_EXTREME_DAYS if extreme is None else extreme
    days = model.H // 24
    ext = set()
    for period, load in loads.items():
        net = reference_net_load(model, period, load)[:days * 24].reshape(days, 24)
        if extreme > 0:
            ext |= set(np.argsort(net.max(axis=1))[-extreme:].tolist())
            ext |= set(np.argsort(net.mean(axis=1))[-extreme:].tolist())
        else:                              # the earlier rule: the single peak day of each period
            ext.add(int(np.argmax(net.max(axis=1))))
    ordinary = {b + (k % every) for k, b in enumerate(range(0, days - every + 1, every))}
    return sorted(ordinary - ext), sorted(ext)


def sample_hours(model, loads: dict, every: int = 7, extreme: int | None = None) -> np.ndarray:
    ordinary, peak = sample_days(model, loads, every, extreme)
    return np.concatenate([np.arange(d * 24, d * 24 + 24) for d in sorted(ordinary + peak)])


def sample_weights(model, loads: dict, every: int = 7, extreme: int | None = None) -> np.ndarray:
    """Hours represented by each sampled hour (same order as ``sample_hours``): an extreme day stands
    for itself (weight 1); the ordinary days share the rest of the year. Sums to model.H."""
    ordinary, peak = sample_days(model, loads, every, extreme)
    w_ord = (model.H - 24 * len(peak)) / (24 * len(ordinary))
    return np.concatenate([np.full(24, 1.0 if d in peak else w_ord) for d in sorted(ordinary + peak)])


def plan(model, loads: dict, rate: float = SOCIAL_DISCOUNT_RATE, build_limits: dict | None = None,
         every_nth_day: int = 7, extreme_days: int | None = None, target: str | None = None,
         emissions: dict | None = None) -> Plan:
    """Least-cost capacity expansion over investment periods = sorted(loads) (e.g. 2025, 2030, ...),
    starting from model.initial_fleet. loads: {period: hourly inflexible load (MW)}. Solved on a
    stratified sample of days (``sample_days``).

    *target* (default: the scenario's ``planner_target``, else "none") holds the plan to the agents'
    target (README item 10a; see the module docstring). *emissions*: {period: tCO2 a year}, the agents'
    realised emissions, needed by the emissions targets and ignored otherwise."""
    import pypsa
    _quiet()
    target = planner_target(model, target)
    if target.startswith("emissions"):
        if emissions is None or any(p not in emissions for p in loads):
            raise ValueError(f"planner_target {target!r} needs the agents' emissions in every period {sorted(loads)}")
    limits = dict(PLANNER_BUILD_MW_PER_YEAR if build_limits is None else build_limits)
    limits.update(model.scenario.get("build_limits", {}) or {})       # the scenario's limits bind both runs
    periods = sorted(loads)
    step = periods[1] - periods[0] if len(periods) > 1 else 5
    hours = sample_hours(model, loads, every_nth_day, extreme_days)
    w = sample_weights(model, loads, every_nth_day, extreme_days)   # hours each sampled hour represents
    n = pypsa.Network()
    snaps = pd.MultiIndex.from_product([periods, range(len(hours))], names=["period", "timestep"])
    n.set_snapshots(snaps)
    n.investment_periods = periods
    # objective and generator energy scale with the sampling weight; storage steps one hour per snapshot
    wt = np.tile(w, len(periods))
    n.snapshot_weightings = n.snapshot_weightings.astype(float).assign(objective=wt, generators=wt, stores=1.0)
    start = periods[0]
    n.investment_period_weightings["years"] = float(step)
    n.investment_period_weightings["objective"] = [
        sum((1 + rate) ** -(p - start + k) for k in range(step)) for p in periods]
    n.add("Bus", "GB")
    n.add("Load", "load", bus="GB", p_set=pd.Series(np.concatenate([loads[p][hours] for p in periods]), index=snaps))
    n.add("Generator", "shed", bus="GB", p_nom=1e6, marginal_cost=model.policy.voll, build_year=start, lifetime=1000)

    def per_period(f):   # time series over all snapshots from a per-period function of the period
        return pd.Series(np.concatenate([np.broadcast_to(f(p), (len(hours),)) for p in periods]), index=snaps)

    # existing and committed fleet, aggregated by (tech, efficiency, availability, active periods)
    agg, online = {}, {}
    for u in model.initial_fleet:
        act = [p for p in periods if u.active(p)]
        if not act:
            continue
        eff = None if u.efficiency is None else round(u.efficiency, 2)
        k = (u.tech, eff, u.availability, act[0], act[-1] - act[0] + step, model.cf_key(u.tech, u.online))
        agg[k] = agg.get(k, 0.0) + u.mw
        online.setdefault(k, u.online)
    for i, (k, mw) in enumerate(agg.items()):
        tech, eff, av, by, life, _ = k
        name = f"old_{tech}_{i}"
        u = Unit(tech, mw, online[k], by, eff, av)       # online: selects the fleet or new-build profile
        if tech in STORAGE_TECHS:
            e = np.sqrt(TECHS[tech].efficiency)
            n.add("StorageUnit", name, bus="GB", carrier=tech, p_nom=mw, max_hours=STORAGE_TECHS[tech],
                  efficiency_store=e, efficiency_dispatch=e, marginal_cost=TECHS[tech].vom, build_year=by, lifetime=life,
                  cyclic_state_of_charge=True, cyclic_state_of_charge_per_period=True)
        else:
            # efficiency enters only the CO2 cap (primary energy = output / efficiency); costs are in srmc
            n.add("Generator", name, bus="GB", carrier=tech, p_nom=mw, build_year=by, lifetime=life,
                  efficiency=eff or TECHS[tech].efficiency,
                  p_max_pu=per_period(lambda p: _avail(model, u, hours, w)),
                  marginal_cost=per_period(lambda p: model.srmc(tech, p, efficiency=eff)))
    due = {}                                  # contracted pipeline: MW by (tech, online year)
    for u in model.initial_fleet:
        if u.online > start:
            due[(u.tech, u.online)] = due.get((u.tech, u.online), 0.0) + u.mw
    # new build: one extendable asset per technology and period
    for p in periods:
        for tech in NEW_TECHS:
            t = TECHS[tech]
            # years of decisions that can be online by period p: decisions from the start year onwards,
            # online after the lead time, within this period's step (offshore: only 2025 decisions reach 2030)
            years = min(step, p - start - t.lead_time + 1)
            # the limit of each of those years less the contracted pipeline due online in it, as for
            # the firms (GBMarketModel.build_room)
            cap = sum(max(limits.get(tech, 0) - due.get((tech, y), 0.0), 0.0)
                      for y in range(p - max(years, 0) + 1, p + 1))
            if p == start or p < start + t.lead_time or cap <= 0 or not t.investable:
                continue
            if tech in model.scenario.get("banned_techs", []):
                continue
            cc = capex_kw(tech, p, rate) * 1000 * crf(rate, t.life) + fom_kw(tech, p) * 1000
            name = f"new_{tech}_{p}"
            if tech in STORAGE_TECHS:
                e = np.sqrt(t.efficiency)
                n.add("StorageUnit", name, bus="GB", carrier=tech, p_nom_extendable=True, p_nom_max=cap,
                      capital_cost=cc,
                      max_hours=STORAGE_TECHS[tech], efficiency_store=e, efficiency_dispatch=e,
                      marginal_cost=t.vom, build_year=p, lifetime=t.life,
                      cyclic_state_of_charge=True, cyclic_state_of_charge_per_period=True)
            else:
                u = Unit(tech, 1.0, p, p)
                n.add("Generator", name, bus="GB", carrier=tech, p_nom_extendable=True, p_nom_max=cap,
                      capital_cost=cc, efficiency=t.efficiency,
                      build_year=p, lifetime=t.life, p_max_pu=per_period(lambda q: _avail(model, u, hours, w)),
                      marginal_cost=per_period(lambda q: model.srmc(tech, q)))
    # trade and electrolysers: one asset per period (capacity and prices change by period)
    for p in periods:
        for name, p_nom, price, sign in _trade_and_h2(model, p, hours):
            mc = per_period(lambda q: price if q == p else 0.0)
            kw = dict(p_max_pu=0.0, p_min_pu=-1.0) if sign < 0 else {}
            n.add("Generator", f"{name}_{p}", bus="GB", p_nom=p_nom, marginal_cost=mc, build_year=p,
                  lifetime=step, **kw)
    # README item 10a: hold the plan to the agents' target
    years_w = n.investment_period_weightings["years"]
    cap_t, targets, mins = {}, {}, {}
    if target.startswith("emissions"):
        cap_t = {p: float(emissions[p]) for p in periods}
        for tech in sorted(set(n.generators.carrier) - {""}):
            n.add("Carrier", tech, co2_emissions=TECHS[tech].co2_t_per_mwh_fuel if TECHS[tech].fuel else 0.0)
        # PyPSA weights each period's emissions by its years, so a period's cap is years x the annual cap
        if target == "emissions":           # one budget over the horizon (each period year for its period)
            n.add("GlobalConstraint", "co2_budget", type="primary_energy", carrier_attribute="co2_emissions",
                  sense="<=", constant=sum(years_w[p] * cap_t[p] for p in periods))
        else:                               # a cap in each period in which the planner can build
            for p in periods[1:]:
                n.add("GlobalConstraint", f"co2_cap_{p}", type="primary_energy", carrier_attribute="co2_emissions",
                      sense="<=", constant=years_w[p] * cap_t[p], investment_period=p)
    elif target == "pathway":
        targets = pathway_minimum_mw(model, periods)
        g = n.generators
        for tech, by_period in targets.items():
            mins[tech] = {}
            for p in periods:
                act = n.get_active_assets("Generator", p).reindex(g.index).fillna(False).values.astype(bool)
                sel = g[(g.carrier == tech) & act]
                reach = float(sel.p_nom.where(~sel.p_nom_extendable.astype(bool), sel.p_nom_max).sum())
                mins[tech][p] = min(by_period[p], reach)       # no more than the build limits allow
    rs = None

    def extra(n_, s_):
        if rs:
            _add_reserve(n_, rs)
        if mins:
            _add_pathway(n_, mins)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rs = _neso_reserve(model, model.year)
        status, cond = n.optimize(multi_investment_periods=True, solver_name="highs",
                                  solver_options=HIGHS_OPTIONS, progress=False,
                                  extra_functionality=extra if (rs or mins) else None)
    if status != "ok":
        raise RuntimeError(f"planner failed (planner_target {target!r}): {status} {cond}")
    built = pd.DataFrame(0.0, index=periods, columns=list(NEW_TECHS))
    units = []
    for df in (n.generators, n.storage_units):
        for name, row in df[df.index.str.startswith("new_")].iterrows():
            tech, p = name[4:].rsplit("_", 1)
            mw = float(row.p_nom_opt)
            if mw < 1.0:
                continue
            built.loc[int(p), tech] += mw
            units.append(Unit(tech, mw, int(p), int(p) + TECHS[tech].life - 1))
    # the plan's own annual emissions by period (generator weightings: the sample stands for the year)
    g = n.generators
    rate_t = np.array([_co2_rate(c, e) if c else 0.0 for c, e in zip(g.carrier, g.efficiency)])
    per = n.snapshots.get_level_values(0)
    e_t = (n.generators_t.p[g.index].values * rate_t[None, :]).sum(axis=1) * n.snapshot_weightings.generators.values
    emis = {p: float(e_t[per == p].sum()) for p in periods}
    # shadow price of the cap in each period's money: the objective counts a period's GBP with its
    # discount weight, the constraint its tonnes with its years
    co2 = {}
    gc = n.global_constraints
    for p in periods:
        name = "co2_budget" if "co2_budget" in gc.index else f"co2_cap_{p}"
        if name in gc.index:
            co2[p] = abs(float(gc.at[name, "mu"])) * years_w[p] / n.investment_period_weightings.at[p, "objective"]
    cap_mw = {}
    for df in (n.generators, n.storage_units):
        p_opt = df.p_nom_opt
        for p in periods:
            act = n.get_active_assets("Generator" if df is n.generators else "StorageUnit", p).reindex(df.index)
            act = act.fillna(False).values.astype(bool)
            for tech, mw in p_opt[act].groupby(df.carrier[act]).sum().items():
                if tech:
                    cap_mw.setdefault(tech, {})[p] = float(mw)
    return Plan(periods, built, units, float(n.objective), hours, target=target, emissions_t=emis,
                emissions_cap_t=cap_t, co2_price=co2, pathway_target_mw=targets, pathway_min_mw=mins,
                capacity_mw=cap_mw)
