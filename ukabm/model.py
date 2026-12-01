"""GB electricity-market ABM: annual investment/policy loop around an hourly market.

Yearly sequence (each step = one delivery year):
  1. commission pipeline / retire plants
  2. build hourly demand: base (PyPSA-GB ESPENI shape) + heat pumps + EVs + electrolysers
  3. market: GenCo offers -> pass-1 clearing -> storage, smart EV, electrolysers react -> pass-2
  4. settlement: energy, CfD difference payments, RO, Capacity Market; emissions; gas burn
  5. network stage (PyPSA-GB zonal redispatch) on sample hours  [every *network_every* years]
  6. multi-energy feedbacks: retail prices -> heat choice; gas throughput -> gas network tariff
  7. retirement decisions (persistent losses, end of life)
  8. investment: CfD allocation round, T-4 Capacity Market, merchant decisions on forecasts
"""
from __future__ import annotations

import contextlib
import copy
import logging

import numpy as np
import pandas as pd

from .agents import GenCo, ImbalanceTrader, InterconnectorTrader, Plant, Supplier
from .config import (DEFAULTS, PLANNER_BUILD_MW_PER_YEAR, CFD_TARGET_GW, capex_kw, fleet_mw, fom_kw, history_value, INTERCONNECTOR_DERATING, RO_BANDS, BIOMASS_CFD, CFD_MAX_LOAD_FACTOR, SCARCITY_STEPS, EXISTING_LIFE, EXISTING_MIN_YEARS, NEW_BUILD_CF, VRE_PROFILE, SCOTTISH_ZONES, LEGACY_CM_PRICE, CPI_2012_TO_2024, RO_LAST_ONLINE, RO_SCHEME_END, RO_YEARS, TECHS, VRE_TECHS, STORAGE_TECHS, INITIAL_FLEET_MW, EXISTING_FLEET_EFFICIENCY,
                     NESO_CI_FACTORS, Policy, Fuels, BATTERY_ANCILLARY_POT, BATTERY_TRADING_PER_MW_VRE,
                     BATTERY_FLEET_FLOOR_MW, holding_cost, INFLEXIBILITY, INERTIA, inertia_level, MUST_RUN_OFFER,
                     demand_inertia,
                     FORECAST_ERROR, IMPLICIT_IC_MARKETS, INTRADAY_ONLY_IC_MARKETS, RETAIL_NETWORK_EXCL_BSUOS,
                     FUTURE_SHOCKS,
                     SUPPLIERS, HEDGING, INTRADAY_ERROR_SHARE, BM_INTERCONNECTOR_PREMIUM, SELF_DISPATCH,
                     NIV_TRADING, BM_FUNDAMENTALS, BM_OFFERS, BM_STARTS, CONSTRAINT_TRADE_PREMIUM, START_FUEL, INTEGRATED_SUPPLY, IC_NOMINATION_COST, IC_TRADER_DISPERSION, IC_RAMP_MW_PER_H, NEIGHBOUR_RESPONSE, TYNDP_LEVELS, REGO_PRICE,
                     CFD_FROM_AR4_OFFER)
from .data import PyPSAGBData
from .costs import COMPONENTS as COST_COMPONENTS, fixed_costs, variable_cost
from . import decisions
from . import drivers as fes_drivers
from .institutions import CFD_TECHS, SystemOperator, make_government
from .observations import MarketInfo, Observation, Outcome, PlantView, Traits
from .market import Block, clear as _clear, clear_holding, commitment_tranches, merit_order, scarcity_markup, storage_arbitrage
from .scenarios import IDEAL_TRAITS, validate as validate_scenario
from .multienergy import HeatModule, GasNetworkModule, EVModule, HydrogenModule
from . import network as netmod
from .balancing import balance, forecast_errors
from .metrics import year_record

log = logging.getLogger(__name__)


class _Realised:
    """A view of config.Fuels or config.Policy whose gas or carbon price carries the model's drawn future
    (README item 35) while the model is in its realised context (GBMarketModel.realised); otherwise the
    central path, which is what agents expect. Everything else is the wrapped object's."""

    def __init__(self, base, model, kind):
        self._base, self._model, self._kind = base, model, kind

    def __getattr__(self, name):
        return getattr(self._base, name)

    def price(self, fuel, year):                       # Fuels
        p = self._base.price(fuel, year)
        return p * self._model.shock("gas", year) if fuel == "gas" else p

    def carbon_price(self, year):                      # Policy
        return self._base.carbon_price(year) * self._model.shock("carbon", year)

import mesa

ModelBase = mesa.Model
PANEL_ROUTES = ("cfd", "cm", "merchant", "dpa")
DPA_TECHS = ("gas_ccs", "h2_turbine")     # contracted by the government (Dispatchable Power Agreement, hydrogen to power)
H2_BISECTION_STEPS = 8      # electrolysers' part-load volume to 1/256 of capacity
MERGED_KEY = 10 ** 9          # keys of merged offer blocks inside run_market (plant ids are far smaller)

# Interconnector trade (see interconnector_blocks). Price levels are foreign mean price / SRMC of an
# existing GB CCGT, calibrated to 2025: capacity-weighted FR/NL/BE/NO2/DK1 day-ahead averaged
# 0.74 x the GB price (EUR 70.3 vs 94.4/MWh; Energy-Charts/SMARD, Ember) and SEM 1.21 x GB
# (EUR 114.4/MWh, Ember), with the GB price at 0.91 x the modelled CCGT SRMC in 2025 (MID
# GBP 80.9/MWh vs 89.1). The spread is calibrated so that 2025 gross flows match outturn (imports
# 44.0 TWh, exports 14.8 TWh; Elexon FUELHH): it stands for losses, post-Brexit explicit capacity
# allocation (flows respond sluggishly to day-ahead spreads) and GB internal constraints that keep
# Scottish surplus from reaching the southern links.
IC_PRICE_LEVEL = {"continent": 0.68, "SEM": 1.10}
IC_SPREAD = 12.0         # GBP/MWh
IC_AVAILABILITY = 0.9    # GB peak import 2025 was 9.2 GW on 10.5 GW (Elexon FUELHH)

# Storage fleet dispatched in this many sequential tranches (price impact of the fleet's own trading)
STORAGE_TRANCHES = {"battery": 3, "pumped_hydro": 1}

# Network stage: wind-CF strata for representative hours; nuclear BM bid (inflexible plant).
NET_STRATA = 8
NUCLEAR_BM_BID = -300.0

# Existing / committed nuclear: (mw, online, retire, zone, availability). Indicative public dates.
# Availability of the legacy fleet calibrated to outturn: GB nuclear 38.4 TWh (2024) and 34.2 TWh
# (2025, NESO); Sizewell B ran at 99 % in 2025 (10.4 TWh) while the AGRs averaged ~58 % with an
# extended Hartlepool outage (EDF UK nuclear fleet update, Jan 2026; EDF plans ~36-37 TWh in
# 2026-27). AGRs 0.62, Sizewell B 0.88 (18-month refuelling cycle); new EPRs use Tech default.
# Zones matter only for the network stage: Heysham 1 + Hartlepool in England (Z9); Torness in Z6
# (south of B5, like the Western HVDC and EGL1 landings, see ukabm/data/pypsagb.py); Heysham 2 in
# England (Z9), listed last so the owner assignment (i % 2) of the other units is unchanged.
# Closure dates, November 2026: Heysham 1, Hartlepool, Heysham 2 and Torness are scheduled to generate
# until March 2030 (EDF fleet update, Jan 2026; Centrica, July 2026), so 2029 is their last full year;
# Sizewell B 2035. Hunterston B (closed Jan 2022) and Hinkley Point B (Aug 2022) are listed for
# historical years (DUKES 2026 Table 5.11): last full years 2021.
NUCLEAR_UNITS = [(2300, 1983, 2029, "Z9", 0.62), (1200, 1988, 2029, "Z6", 0.62),   # AGRs
                 (1200, 1995, 2035, "Z12", 0.88),                                   # Sizewell B
                 (1630, 2030, 2089, "Z17", None), (1630, 2031, 2090, "Z17", None),  # Hinkley Point C
                 (1600, 2038, 2097, "Z12", None), (1600, 2039, 2098, "Z12", None),  # Sizewell C
                 (1200, 1988, 2029, "Z9", 0.62),                                    # Heysham 2 (AGR)
                 (985, 1976, 2021, "Z5", 0.62), (965, 1976, 2021, "Z17", 0.62)]     # Hunterston B, Hinkley Point B

# Firm types (ASSUMPTION; to be replaced by firms with real portfolios, README item 52). A firm's WACC
# shifts every technology hurdle rate by (wacc - config.REFERENCE_WACC); the spread across types
# (-1.7 to +2.3 points) is of the size of the uncertainty CEPA (2025) gives for its hurdle rates.
# risk_aversion (a haircut on expected margins and a premium on CfD bids) is zero: risk is already priced
# in the hurdle rates and the merchant uplift, and a second premium would count it twice. It remains
# as a lever for scenarios.
# Firms with real portfolios (README item 52). data/fleet/firms.csv lists twelve firms: seven named
# companies and five groups, each with the plants its companies own (DUKES station list; data/fleet/
# owners.csv). What a firm is like is set by its type, not fitted per firm: the five types carry the
# traits of the five stylised firms below (same values), and the technologies a type invests in.
# ASSUMPTION: the types, their traits and their technology sets are the authors' judgement; the
# cost-of-capital spread across types is of the size of CEPA's (2025) uncertainty on hurdle rates.
FIRM_TYPES = {
    "utility": dict(wacc=0.07, expectation="adaptive", markup=0.03, risk_aversion=0.0, budget_gbp=2e9,
                    tech_preference=None),                                   # every technology
    "generator": dict(wacc=0.10, expectation="myopic", markup=0.08, risk_aversion=0.0, budget_gbp=1e9,
                      tech_preference=["ccgt", "ocgt", "gas_ccs", "h2_turbine", "battery"]),
    "major": dict(wacc=0.08, expectation="adaptive", markup=0.02, risk_aversion=0.0, budget_gbp=4e9,
                  tech_preference=["wind_offshore", "solar", "gas_ccs", "h2_turbine", "battery"]),
    "fund": dict(wacc=0.06, expectation="adaptive", markup=0.0, risk_aversion=0.0, budget_gbp=3e9,
                 tech_preference=["wind_offshore", "wind_onshore", "solar", "battery"]),
    "developer": dict(wacc=0.075, expectation="carbon_optimist", markup=0.0, risk_aversion=0.0, budget_gbp=2e9,
                      tech_preference=["wind_onshore", "solar", "battery", "ocgt"]),
}
NUCLEAR_OWNER = "EDF"

GENCO_SPECS = [
    dict(name="IntegratedUtility", wacc=0.07, expectation="adaptive", markup=0.03, risk_aversion=0.0, budget_gbp=4e9),
    dict(name="MerchantIPP", wacc=0.10, expectation="myopic", markup=0.08, risk_aversion=0.0, budget_gbp=1.5e9),
    dict(name="OilMajor", wacc=0.08, expectation="adaptive", markup=0.02, risk_aversion=0.0, budget_gbp=6e9),
    dict(name="InfraFund", wacc=0.06, expectation="adaptive", markup=0.0, risk_aversion=0.0, budget_gbp=3e9),
    dict(name="GreenDeveloper", wacc=0.075, expectation="carbon_optimist", markup=0.0, risk_aversion=0.0, budget_gbp=2e9),
]


def _weighted_median(x, w):
    o = np.argsort(x)
    c = np.cumsum(w[o])
    return float(x[o][np.searchsorted(c, 0.5 * c[-1])])


def ramp_limited(x, r):
    """The flow path *x* (MW by hour) with its hour-to-hour change limited to *r* MW: the mean of a forward pass (each hour
    within r of the hour before) and a backward pass (within r of the hour after). Both meet the limit, so their mean
    does; it starts ramping before a change as well as after it, as an auction that sees the whole day would."""
    x = np.asarray(x, dtype=float)
    f, b = x.copy(), x.copy()
    for t in range(1, len(x)):
        f[t] = min(max(x[t], f[t - 1] - r), f[t - 1] + r)
    for t in range(len(x) - 2, -1, -1):
        b[t] = min(max(x[t], b[t + 1] - r), b[t + 1] + r)
    return 0.5 * (f + b)


def ic_ramp_limit(mkt, year):
    """MW/h ramp limit of market *mkt*'s links in *year* (config.IC_RAMP_MW_PER_H), or None."""
    for last, r in IC_RAMP_MW_PER_H.get(mkt, ()):
        if year <= last:
            return r
    return None


class GBMarketModel(ModelBase):
    # Mesa >= 3.5 defines Model.scenario (a mesa Scenario object, set in Model.__init__). This model
    # uses `scenario` for its own dict of overrides, so keep Mesa's object in `_scenario` and the
    # dict in `_ukabm_scenario`.
    @property
    def scenario(self) -> dict:
        return self.__dict__.get("_ukabm_scenario", {})

    @scenario.setter
    def scenario(self, value):
        if isinstance(value, dict):
            self._ukabm_scenario = value
        else:
            self._scenario = value

    def __init__(self, scenario: dict | None = None, data: PyPSAGBData | None = None,
                 start: int = 2025, end: int = 2050, seed: int = 42,
                 network_every: int = 5, network_hours: int = 96):
        super().__init__(seed=seed)
        self.scenario = validate_scenario(scenario or {})    # an unknown key is an error
        self.rng = np.random.default_rng(seed)
        self._fe_seed = int(seed)             # forecast errors draw from their own generator (item 58)
        self.traders = {}                     # interconnector traders by market (item 61), made on first use
        self.suppliers = []                   # supplier agents (item 59), made once the firms exist
        self.forward_book = {}                # delivery year -> [(party, MW baseload, GBP/MWh)] (item 59)
        # self-dispatch stage 3: hedges met inside an integrated group, delivery year -> [(party, MW, GBP/MWh)]
        self.internal_book = {}
        self.data = data or PyPSAGBData()
        self.prof = self.data.profiles
        self.H = len(self.prof)
        nb = self.scenario.get("new_build_cf", NEW_BUILD_CF)
        self._new_build_cf = dict(nb) if nb else {}
        self._cf_cache = {}
        self.drivers = fes_drivers.make(self.scenario)      # exogenous drivers of a FES pathway, or None
        self.policy = _Realised(Policy(**self.scenario.get("policy", {})), self, "carbon")
        self.fuels = _Realised(Fuels(**self.scenario.get("fuels", {})), self, "gas")
        # README item 35: the future this seed draws (gas and carbon multipliers by year), applied only in
        # the realised context; agents' expectations and forecasts use the central paths
        self._realised = False
        self.future = self._draw_future(seed) if self.scenario.get("uncertain_future", True) else {}
        self.start, self.end, self.year = start, end, start
        self.network_every, self.network_hours = network_every, network_hours
        firms = self.data.firms_table() if self.scenario.get("firms", "real") == "real" else None
        if firms is None:
            specs = [dict(s) for s in GENCO_SPECS]
        else:
            specs = [dict(name=r.firm, **FIRM_TYPES[r.type]) for r in firms.itertuples()]
        for grp in self.scenario.get("agents_ideal", []):   # idealised trait groups (scenarios.IDEAL_TRAITS)
            for s in specs:
                s.update(IDEAL_TRAITS[grp])
        # decisions go through ukabm.decisions (scenario 'decision_logic': a name, or {genco: name})
        self.gencos = [GenCo(self, decider=decisions.for_genco(self.scenario, s["name"]), **s) for s in specs]
        self.government = make_government(self)   # runs the CfD rounds (scenario "government")
        self.operator = SystemOperator(self)       # sets the CM target (scenario "system_operator")
        # scarcity mark-up in market clearing: True = the empirical stepped curve (config.SCARCITY_STEPS),
        # "ordc" = the earlier VoLL x LoLP formula, False = none
        self.scarcity_mode = self.scenario.get("scarcity_adder", True)
        self.ancillary_mode = self.scenario.get("ancillary", "market")   # README item 56
        self.inflexibility = bool(self.scenario.get("inflexibility", True))   # README item 57
        self.balancing_on = bool(self.scenario.get("balancing", True))         # README item 58
        self.dispatch = str(self.scenario.get("dispatch", "self"))              # docs/self_dispatch.md
        if self.dispatch not in ("self", "central"):
            raise ValueError(f"scenario dispatch must be 'self' or 'central', not {self.dispatch!r}")
        self._sd_now = False      # self-dispatch in the market being cleared (set by run_market)
        # the battery fleet's net margin (GBP/yr) in the Balancing Mechanism last year (adaptive
        # expectation for new batteries, replacing the trading pot); None before the first year
        self.bm_net_battery = None
        if self.ancillary_mode not in ("market", "pot"):
            raise ValueError(f"scenario ancillary must be 'market' or 'pot', not {self.ancillary_mode!r}")
        # the battery fleet's net margin (GBP/yr) in the reserve and response market last year, which
        # firms expect to share again (adaptive); none before the first market year
        self.ancillary_net_battery = 0.0
        self.scarcity_on = bool(self.scarcity_mode)
        self.cfd_last = dict(awarded_mw=0.0, budget_gbp=np.nan)
        self.plants: list[Plant] = []
        self._pid = 0
        self.network_results = {}
        self._init_fleet()
        # the fleet as it stood at the start (incl. committed nuclear), before any agent decision:
        # the planner benchmark starts from the same fleet
        self.initial_fleet = [copy.copy(p) for p in self.plants]
        me = self.scenario.get("multienergy", {})
        self.heat = HeatModule(self, rng=np.random.default_rng(seed + 1), **me.get("heat", {}))
        self.gas = GasNetworkModule(**me.get("gas", {}))
        self.ev = EVModule(**{"drivers": self.drivers, **me.get("ev", {})})
        self.h2 = HydrogenModule(**{"drivers": self.drivers, **me.get("h2", {})})
        self.base_growth = self.scenario.get("base_demand_growth", 0.003)
        self.levy = 20.0            # GBP/MWh policy cost pass-through (updated endogenously)
        self.last_price = None
        self.cm_clearing = 30.0
        self.records, self.hourly = [], {}
        self.network_results = {}
        self.auction_log: list[dict] = []        # one row per auction pot and year (see auctions())
        # Mesa DataCollector: one row per firm and year (see firm_panel())
        fields = (["year", "profit_gbp", "capacity_mw", "retired_mw"] + [f"added_{r}_mw" for r in PANEL_ROUTES]
                  + [f"cap_{t}_mw" for t in TECHS])
        self.datacollector = mesa.DataCollector(
            agent_reporters={k: (lambda a, k=k: a.panel.get(k, 0.0)) for k in fields})

    # ------------------------------------------------------------------ fleet
    def new_plant(self, owner, tech, zone, mw, online, retire=None, **kw):
        self._pid += 1
        p = Plant(self._pid, owner, tech, zone, mw, online,
                  retire if retire is not None else online + TECHS[tech].life - 1, **kw)
        self.plants.append(p)
        return p

    def _init_fleet(self):
        """The fleet at the start: capacity by technology from config.INITIAL_FLEET_MW, distributed
        over zones, vintages and support schemes by the fleet table (real stations; scripts/build_fleet.py)
        where there is one for the start year, plus the contracted pipeline; otherwise, or with scenario
        ``fleet: "random"``, the earlier rule (zone shares, two random vintages per zone)."""
        table = None if self.scenario.get("fleet", "table") == "random" else self.data.fleet_table(self.start)
        mean_strike = self.legacy_cfd_strikes()
        fleet = fleet_mw(self.start)
        by_name = {g.name: g for g in self.gencos}
        k = 0

        def owner_of(name):                 # the plant's real owner if it is one of the model's firms
            nonlocal k
            k += 1
            return by_name.get(name) or self.gencos[(k - 1) % len(self.gencos)]
        for tech, total in fleet.items():
            rows = None if table is None else table[table.tech == tech]
            if tech == "nuclear" or rows is None or rows.empty:
                continue
            life = EXISTING_LIFE.get(tech, TECHS[tech].life)
            for r in rows.itertuples():
                if r.zone:
                    zones = {r.zone: 1.0}
                else:                               # no location in the source: the technology's main zones
                    zs = self.data.zone_share(tech)
                    zs = zs[zs > 0.10]
                    zones = (zs / zs.sum()).to_dict()
                online = int(r.online)
                kw = {}
                if r.support == "cfd":
                    kw = dict(support="cfd", strike=float(r.strike_2012) * CPI_2012_TO_2024, cfd_end=int(r.support_end),
                              cfd_paid_negative=bool(getattr(r, "paid_negative", 0)),
                              cfd_start=int(getattr(r, "cfd_start", 0) or 0))   # merchant before the contract starts
                elif r.support == "chp":            # heat-led CHP CCGT: minimum stable output, must-run
                    kw = dict(must_run=True)
                elif r.support == "ro":
                    kw = dict(support="ro", ro_end=int(r.support_end))
                    if tech == "biomass":           # then the low-carbon dispatchable CfD
                        kw.update(strike=BIOMASS_CFD["strike_2012"] * CPI_2012_TO_2024, cfd_end=BIOMASS_CFD["end"],
                                  cfd_paid_negative=False)
                elif tech == "biomass" and r.support == "merchant":   # Drax's ROC-capped unit: merchant, then the CfD
                    kw = dict(support="cfd", strike=BIOMASS_CFD["strike_2012"] * CPI_2012_TO_2024, cfd_end=BIOMASS_CFD["end"],
                              cfd_paid_negative=False, cfd_start=2027)
                if tech in ("hydro", "pumped_hydro"):
                    retire = 2100
                else:
                    retire = max(online + life - 1, self.start + EXISTING_MIN_YEARS - 1)
                if tech in EXISTING_FLEET_EFFICIENCY:
                    new, old = EXISTING_FLEET_EFFICIENCY[tech]
                    kw["efficiency"] = new + (old - new) * min(max(self.start - online, 0) / (life - 1), 1.0)
                for zone, s in zones.items():
                    self.new_plant(owner_of(getattr(r, "owner", None)), tech, zone, total * r.share * s, online, retire, **kw)
        for tech, total in fleet.items():
            if tech == "nuclear" or (table is not None and (table.tech == tech).any()):
                continue
            share = self.data.zone_share(tech)
            share = share[share > 0.02]
            share = share / share.sum()
            life = TECHS[tech].life
            for k, (zone, s) in enumerate(share.items()):
                owner = self.gencos[k % len(self.gencos)]
                for v in range(2):   # two vintages per zone
                    age = int(self.rng.integers(0, life))
                    online = self.start - age
                    kw = {}
                    if tech in VRE_TECHS:
                        if self.rng.random() < 0.5 and online <= RO_LAST_ONLINE:
                            kw = dict(support="ro", ro_end=min(online + RO_YEARS - 1, RO_SCHEME_END))
                        elif online <= RO_LAST_ONLINE:
                            kw = dict(support="cfd", strike=mean_strike.get(tech, 80.0), cfd_end=online + 14)
                        else:
                            kw = dict(support="cfd", strike=mean_strike.get(tech, 80.0), cfd_end=online + 14)
                    retire = 2100 if tech in ("hydro", "pumped_hydro") else online + life - 1
                    if tech in EXISTING_FLEET_EFFICIENCY:
                        new, old = EXISTING_FLEET_EFFICIENCY[tech]
                        kw["efficiency"] = new + (old - new) * age / (life - 1)
                    self.new_plant(owner, tech, zone, total * s / 2, online, retire, **kw)
        # agreements from T-4 auctions held before the model starts (delivery years before its first T-4)
        for p in self.plants:
            if p.tech not in VRE_TECHS and p.support not in ("cfd", "ro"):
                p.cm_legacy = {y: c for y, c in LEGACY_CM_PRICE.items() if y < self.start + 4 and p.active(y)}
        for i, (mw, on, ret, zone, av) in enumerate(NUCLEAR_UNITS):
            if ret < self.start:
                continue
            kw = dict(support="cfd", strike=92.50 * CPI_2012_TO_2024, cfd_end=on + 34) if on >= 2030 else {}
            self.new_plant(by_name.get(NUCLEAR_OWNER, self.gencos[i % 2]), "nuclear", zone, mw, on, ret, availability=av, **kw)
        self._pathway_fleet(by_name)
        # contracted pipeline: CfD awards not yet built at the start (both runs start with it)
        pipe = None if table is None else self.data.pipeline_table(self.start)
        for r in ([] if pipe is None else pipe.itertuples()):
            t = TECHS[r.tech]
            n = max(int(round(r.mw / t.chunk_mw)), 1)
            # who holds the contracts is not in the sources used: projects go to the firms that invest in
            # the technology, in proportion to what they already own of it (largest remainder first)
            able = [g for g in self.gencos if r.tech in g.tech_preference] or self.gencos
            own = np.array([sum(p.mw for p in self.plants if p.owner is g and p.tech == r.tech) + 1.0 for g in able])
            quota = own / own.sum() * n
            given = np.zeros(len(able))
            for _ in range(n):
                j = int(np.argmax(quota - given))
                given[j] += 1
                self.new_plant(able[j], r.tech, self.choose_zone(r.tech), r.mw / n,
                               int(r.online), support="cfd", strike=float(r.strike_2012) * CPI_2012_TO_2024,
                               cfd_end=int(r.support_end), route="pipeline",
                               cfd_paid_negative=bool(getattr(r, "paid_negative", 0)))

    def target_gw(self, tech):
        """The government's capacity target path for wind or solar, {year: GW}: the FES pathway's
        capacity (ukabm.drivers) if the scenario follows one, else config.CFD_TARGET_GW."""
        return self.drivers.target_gw(tech) if self.drivers is not None else CFD_TARGET_GW[tech]

    def _pathway_fleet(self, by_name):
        """Nuclear and pumped-hydro capacity that the FES pathway has beyond the listed stations: decisions
        of governments and regulated schemes (RAB, cap and floor), so given to both runs as committed
        plant. Added in the year the pathway first exceeds what is there, in blocks of at least 400 MW."""
        if self.drivers is None:
            return
        for tech, path, owner in (("nuclear", self.drivers.nuclear_mw, by_name.get(NUCLEAR_OWNER)),
                                  ("pumped_hydro", self.drivers.pumped_hydro_mw, None)):
            holders = [g for g in self.gencos if any(p.owner is g and p.tech == tech for p in self.plants)] or self.gencos
            for y in range(max(self.start + 1, 2026), 2051):
                have = sum(p.mw for p in self.plants if p.tech == tech and p.active(y))
                gap = path(y) - have
                if gap >= 400.0:
                    g = owner or holders[y % len(holders)]
                    self.new_plant(g, tech, self.choose_zone(tech), gap, y, route="pipeline")

    def build_room(self, tech, online):
        """MW of *tech* that can still be committed to come online in *online*: the build-rate limit
        (config.PLANNER_BUILD_MW_PER_YEAR, the same as the planner's) less what is already due that
        year. Unlimited for technologies without a limit or with scenario agent_build_limits false."""
        limit = {**PLANNER_BUILD_MW_PER_YEAR, **(self.scenario.get("build_limits", {}) or {})}.get(tech)
        if limit is None or not self.scenario.get("agent_build_limits", True):
            return float("inf")
        due = sum(p.mw for p in self.plants if p.tech == tech and p.online == online and p.online > self.start)
        return max(limit - due, 0.0)

    def dpa_round(self, year, price_fc):
        """Government tender for contracted low-carbon dispatchable plant. Gas CCS and hydrogen power are
        built in GB only under a bilateral contract (a Dispatchable Power Agreement; the hydrogen to
        power business model), so with a FES pathway the government contracts the capacity its pathway
        has in the delivery year, within the build-rate limit. A project is paid its missing money per
        de-rated kW over its life (the availability payment), recorded like a Capacity Market agreement
        and recovered through the levy. Firms that invest in the technology take the projects in turn."""
        if (self.drivers is None or not self.policy.dpa_enabled
                or self.scenario.get("government", DEFAULTS["government"]) == "fixed"):
            return []
        built = []
        for tech in DPA_TECHS:
            if tech in self.scenario.get("banned_techs", []):
                continue
            t = TECHS[tech]
            dy = year + t.lead_time
            have = sum(p.mw for p in self.plants if p.tech == tech and p.active(dy))
            need = min(self.drivers.dispatchable_mw(tech, dy) - have, self.build_room(tech, dy))
            n = int(need // t.chunk_mw)
            able = [g for g in self.gencos if tech in g.tech_preference] or self.gencos
            new = []
            for i in range(n):
                g = able[(self._pid + i) % len(able)]
                r = g.hurdle.get(tech, g.wacc)
                margin = self.expected_margin_per_mw(tech, price_fc, g, include_cm=False) / 1000
                annuity = capex_kw(tech, dy, r) * r / (1 - (1 + r) ** -t.life)
                pay = max(annuity + fom_kw(tech, dy) - margin, 0.0) / t.derating
                new.append(self.new_plant(g, tech, self.choose_zone(tech), t.chunk_mw, dy, cm_price=pay, cm_start=dy,
                                          cm_end=dy + t.life - 1, route="dpa"))
            built += new
            self.auction_log.append(dict(year=year, auction="dpa", tech=tech, delivery=dy, limit_mw=max(need, 0.0),
                                         accepted_mw=sum(p.mw for p in new),
                                         clearing=float(np.mean([p.cm_price for p in new])) if new else np.nan,
                                         cap=np.nan, budget_gbp=np.nan, new_mw=sum(p.mw for p in new), bids_over_cap=0))
        return built

    def legacy_cfd_strikes(self):
        """Capacity-weighted strike (GBP/MWh, 2024 prices) of CfD contracts delivering by the start year."""
        s = self.data.cfd_strikes
        s = s[(s.capacity_mw > 0) & (s.delivery_year.astype(str).str[:4].astype(int) <= self.start)]
        out = {}
        for tech, k in [("wind_offshore", "offshore"), ("wind_onshore", "onshore"), ("solar", "solar")]:
            t = s[s.technology == k]
            if len(t):
                out[tech] = float((t.strike_price_gbp_per_mwh_2012 * t.capacity_mw).sum() / t.capacity_mw.sum()
                                  * CPI_2012_TO_2024)
        return out

    def active(self, year):
        return [p for p in self.plants if p.active(year)]

    # ---------------------------------------------------------------- physics
    def cf_key(self, tech, online=None):
        """Annual capacity factor that a wind or solar plant coming online in *online* is built for
        (config.NEW_BUILD_CF, scenario key ``new_build_cf``), or None for the measured fleet shape.
        *online* None means a project decided this year. Plants online by the start year are the fleet
        the profiles were measured on."""
        path = self._new_build_cf.get(tech)
        if not path:
            return None
        if online is None:
            online = self.year + TECHS[tech].lead_time
        if online <= self.start:
            return None
        ys = sorted(path)
        return round(float(np.interp(online, ys, [path[y] for y in ys])), 3)

    def region_col(self, tech, zone):
        """The profile column for *tech* in *zone*: the Scottish or the England and Wales series where the
        profile file has it (config.SCOTTISH_ZONES), else the GB series; None for non-VRE."""
        col = VRE_PROFILE.get(tech)
        if col is None or zone is None:
            return col
        reg = col.replace("_cf", "_scot_cf" if zone in SCOTTISH_ZONES else "_ew_cf")
        return reg if reg in self.prof.columns else col

    def cf_profile(self, tech, online=None, zone=None):
        """Hourly capacity factor of a wind or solar plant (None for other technologies): the measured
        shape of the weather year for the existing fleet; for new build the same shape raised to the
        new-build annual capacity factor (see ``cf_key``) by a power transform, which lifts low and
        medium output most, as larger rotors and higher hubs do, and keeps the values in [0, 1]."""
        col = self.region_col(tech, zone)
        if col is None:
            return None
        base = self.prof[col].values
        target = self.cf_key(tech, online)
        if target is None:
            return base
        key = (col, target)
        if key not in self._cf_cache:
            lo, hi = 0.05, 5.0                      # mean(base ** a) falls as a rises
            for _ in range(50):
                a = 0.5 * (lo + hi)
                lo, hi = (a, hi) if float((base ** a).mean()) > target else (lo, a)
            self._cf_cache[key] = base ** (0.5 * (lo + hi))
        return self._cf_cache[key]

    def capacity_factor(self, tech, online=None):
        cf = self.cf_profile(tech, online)
        return float(cf.mean()) if cf is not None else TECHS[tech].availability

    def srmc(self, tech, year, carbon=None, efficiency=None):
        t = TECHS[tech]
        c = self.policy.carbon_price(year) if carbon is None else carbon
        if t.fuel is None:
            return t.vom
        eff = efficiency or t.efficiency
        return (self.fuels.price(t.fuel, year) + t.co2_t_per_mwh_fuel * c) / eff + t.vom

    def plant_srmc(self, p, year, carbon=None):
        return self.srmc(p.tech, year, carbon, p.efficiency)

    def gas_shape(self, year):
        """Hourly multiplier (mean 1) on the gas price, or None. A historical year back-cast in money of the day
        on its own weather takes the observed daily gas price (data.gas_daily_shape: ONS System Average Price),
        as it takes the neighbours' observed prices; other years use the annual price."""
        shape = getattr(self.data, "gas_daily_shape", None)
        if shape is None or self.policy.history_basis != "nominal" or year != self.data.profile_year:
            return None
        return shape if len(shape) == self.H else None

    def srmc_h(self, tech, year, carbon=None, efficiency=None):
        """SRMC as an hourly array when the gas price has a daily shape this year (gas_shape), else the scalar."""
        s = self.srmc(tech, year, carbon, efficiency)
        shape = self.gas_shape(year)
        if shape is None or TECHS[tech].fuel != "gas":
            return s
        return s + self.fuels.price("gas", year) * (shape - 1.0) / (efficiency or TECHS[tech].efficiency)

    def plant_srmc_h(self, p, year, carbon=None):
        return self.srmc_h(p.tech, year, carbon, p.efficiency)

    def ic_spread(self, mkt):
        """GBP/MWh between the neighbour's price and a link's day-ahead import offer (export bid). IC_SPREAD (GBP 12)
        by default (scenario ic_implicit_spread "calibrated"): fitted to 2025 gross flows when it also stood for
        explicit allocation and GB's internal constraints, both now modelled; it stays on North Sea Link until the
        link's ramping constraint in its implicit auction is modelled. "losses": the implicitly coupled link
        (config.IMPLICIT_IC_MARKETS) flows on any price difference beyond losses (IC_NOMINATION_COST). 2025: NSL
        imports 6.6 -> 8.2 TWh (9.4), hours near zero 27 -> 6 % (6 %), but exports 0.8 -> 1.5 TWh (0.5): in 2025 GB
        was below NO2 by GBP 2 in 12 % of hours and NSL still averaged -62 MW in them. Other links keep IC_SPREAD in
        their blocks: the explicit links nominate on IC_NOMINATION_COST (_ic_nominations)."""
        if mkt in IMPLICIT_IC_MARKETS and self.scenario.get("ic_implicit_spread", "calibrated") == "losses":
            return IC_NOMINATION_COST
        return IC_SPREAD

    def neighbour_level(self, mkt, year, ref):
        """Mean price (real GBP/MWh) of neighbouring market *mkt* in a future *year* (scenario neighbour_prices
        "tyndp"; config.TYNDP_LEVELS): to 2025 the level calibrated on 2025 (IC_PRICE_LEVEL x the CCGT running cost
        *ref* x the market's relative level in the profile year), blended linearly into TYNDP's 2030 level, then
        TYNDP's levels interpolated to 2050 and held."""
        shape = self.data.neighbour_price_shape
        base = ref * IC_PRICE_LEVEL[mkt if mkt in IC_PRICE_LEVEL else "continent"] * float(np.mean(shape[mkt].values))
        t = self._tyndp_levels().get(mkt)
        y0 = TYNDP_LEVELS["blend_from"]
        if not t or year <= y0:
            return base
        ys = sorted(t)
        if year < ys[0]:
            w = (year - y0) / (ys[0] - y0)
            return (1 - w) * base + w * t[ys[0]]
        return float(np.interp(year, ys, [t[y] for y in ys]))

    def _tyndp_levels(self):
        """{market: {anchor year: real 2024 GBP/MWh}} from data/external/tyndp_zone_mean_prices.csv."""
        if getattr(self, "_tyndp_cache", None) is None:
            from pathlib import Path
            f = Path(__file__).resolve().parents[1] / "data" / "external" / "tyndp_zone_mean_prices.csv"
            t = pd.read_csv(f)
            gbp = history_value("gbp_per_eur", 2024, "raw")
            out = {}
            for year, edition, scen, to_2024 in TYNDP_LEVELS["anchors"]:
                rows = t[(t.edition == edition) & (t.scenario == scen) & (t.year == year)]
                node = rows.groupby("node").mean_eur_mwh.mean()          # weather years or scenarios, equal weights
                for mkt, w in TYNDP_LEVELS["zones"].items():
                    have = {n: x for n, x in w.items() if n in node.index}
                    if have:
                        lv = sum(node[n] * x for n, x in have.items()) / sum(have.values())
                        out.setdefault(mkt, {})[year] = float(lv) * to_2024 * gbp
            self._tyndp_cache = out
        return self._tyndp_cache

    def neighbour_curve(self, year):
        """GB's trade moves each neighbouring market's price (scenario neighbour_response; config.NEIGHBOUR_RESPONSE):
        {market: (slope GBP/MWh per MW of GB's net import from the market's group, the group's observed net import by
        hour (back-cast years, else 0), the group's markets)}. Needs interconnector_blocks(year) first. Empty when off."""
        fps = (getattr(self, "_ic_fp", None) or {}).get(year)
        if not self.scenario.get("neighbour_response", True) or not fps:
            return {}
        cfg = NEIGHBOUR_RESPONSE
        dem = self._neighbour_demand_twh(year)
        obs = self.data.observed_ic_flows(self.data.profile_year) if self._ic_observed.get(year) else None
        out = {}
        for g, mkts in cfg["groups"].items():
            have = [m for m in mkts if m in fps]
            q = sum(dem.get(c, 0.0) for c in cfg["countries"][g]) * 1e6 / 8760.0
            if not have or q <= 0:
                continue
            level = float(np.mean([np.mean(fps[m]) for m in have]))
            slope = float(cfg["elasticity"]) * max(level, 1.0) / q
            f_obs = np.zeros(self.H)
            if obs is not None:
                f_obs = sum((obs[m].values[:self.H] for m in have if m in obs), np.zeros(self.H))
            for m in have:
                out[m] = (slope, f_obs, tuple(have))
        return out

    def _neighbour_demand_twh(self, year):
        """Annual demand (TWh) by country from FES 2025 ES2 for the model's FES pathway (2024 before 2024)."""
        if getattr(self, "_es2_cache", None) is None:
            from pathlib import Path
            self._es2_cache = pd.read_csv(Path(__file__).resolve().parents[1] / "data" / "external" /
                                          "fes2025_es2_demand_twh.csv")
        t = self._es2_cache
        pw = str(self.scenario.get("fes_pathway", "Holistic Transition"))
        pw = {"Ten Year Forecast": "10YF", "none": "Holistic Transition"}.get(pw, pw)
        rows = t[t["FES Pathway Alignment"].str.split(", ").apply(lambda xs: pw in xs)]
        col = str(min(max(int(year), 2024), 2050))
        return {c: float(r[col]) for c, r in rows.groupby("Country").first().iterrows() if pd.notna(r[col])}

    def interconnector_blocks(self, year):
        """Interconnector trade, one import offer and one export bid per neighbouring market.

        Foreign price per market = reference CCGT SRMC x level x hourly shape (observed 2024
        day-ahead prices for continental borders, same weather year as the GB profile; wind proxy for
        SEM). Imports are offered at foreign price + spread. Exports are bids at foreign price - spread,
        modelled as "buy-back" blocks: the export volume is added to demand and offered back at the
        bid price, so it is curtailed exactly when the GB price exceeds the bid (uniform-price
        equivalent of a price-responsive export bid). Returns (imports, exports, cap, ref).
        """
        g = self.scenario.get("ic_growth", 1.0) ** max(year - 2025, 0)
        caps = {k: v * g for k, v in self.data.interconnector_mw_by_market(year).items()}
        if self.drivers is not None and year > 2030:     # beyond the project register: the pathway's capacity
            up = max(self.drivers.interconnector_mw(year) / max(sum(caps.values()), 1.0), 1.0)
            caps = {k: v * up for k, v in caps.items()}
        # ASSUMPTION: foreign prices are anchored on the SRMC of an existing-fleet GB CCGT and fall
        # 25 % relative to it by 2050 (continental decarbonisation).
        ref = self.srmc("ccgt", year, efficiency=float(np.mean(EXISTING_FLEET_EFFICIENCY["ccgt"])))
        decarb = 1 - 0.25 * min(max((year - 2025) / 25, 0), 1)
        shape = self.data.neighbour_price_shape
        # a historical year run in money of the day on its own weather: the continental prices are the
        # observed ones, converted at the year's exchange rate, not a level tied to the GB gas plant
        fx = history_value("gbp_per_eur", year, "raw") if (
            self.policy.history_basis == "nominal" and year == self.data.profile_year) else None
        observed = self.data.neighbour_prices_eur if fx else None
        self.__dict__.setdefault("_ic_observed", {})[year] = observed is not None   # back-cast: anchored on observed flows
        imports, exports = [], []
        for k, (mkt, mw) in enumerate(sorted(caps.items())):
            if observed is not None and mkt in observed:
                fp = observed[mkt].values * fx
            elif self.scenario.get("neighbour_prices", "tyndp") == "tyndp":
                own = shape[mkt].values / float(np.mean(shape[mkt].values))   # the market's own hourly shape
                fp = self.neighbour_level(mkt, year, ref) * own
            else:                       # the earlier rule (neighbour_prices "srmc")
                fp = ref * decarb * IC_PRICE_LEVEL[mkt if mkt in IC_PRICE_LEVEL else "continent"] * shape[mkt].values
            self.__dict__.setdefault("_ic_fp", {}).setdefault(year, {})[mkt] = np.broadcast_to(
                np.asarray(fp, dtype=float), (self.H,))
            # links with no day-ahead allocation (config.INTRADAY_ONLY_IC_MARKETS) carry nothing day-ahead; their
            # capacity is cleared at the intraday stage (GBMarketModel._balance)
            da = 0.0 if mkt in INTRADAY_ONLY_IC_MARKETS else 1.0
            self.__dict__.setdefault("_ic_intraday_cap", {})[mkt] = IC_AVAILABILITY * mw
            sp = self.ic_spread(mkt)
            imports.append(Block(-1 - k, fp + sp, da * IC_AVAILABILITY * mw))
            exports.append(Block(-11 - k, fp - sp, da * IC_AVAILABILITY * mw, demand_bid=True))
        return imports, exports, sum(caps.values()), ref

    def interconnector_tranches(self, year):
        """The interconnector offers for the planner and the evaluator: each market's import offer and export bid in
        NEIGHBOUR_RESPONSE["tranches"] equal tranches along the market group's supply curve (neighbour_curve; one block
        each without it), the links coupled only intraday (the Irish links) at their intraday capacity. Returns
        (imports, exports) lists of Blocks keyed as interconnector_blocks."""
        imports, exports, _, _ = self.interconnector_blocks(year)
        curve = self.neighbour_curve(year)
        names = sorted(self.data.interconnector_mw_by_market(year))
        icap = self.__dict__.get("_ic_intraday_cap", {})
        cap_of = {name: (icap.get(name, 0.0) if name in INTRADAY_ONLY_IC_MARKETS else float(np.max(imports[k].avail)))
                  for k, name in enumerate(names)}
        gcap = {}
        for name, (slope, f_obs, g) in curve.items():
            gcap[g] = gcap.get(g, 0.0) + cap_of.get(name, 0.0)
        n = int(NEIGHBOUR_RESPONSE["tranches"])
        imp_t, exp_t = [], []
        for k, name in enumerate(names):
            ib, xb, cap = imports[k], exports[k], cap_of[name]
            if name not in curve:
                imp_t.append(Block(ib.key, ib.price, cap))
                exp_t.append(Block(xb.key, xb.price, cap, demand_bid=True))
                continue
            slope, f_obs, g = curve[name]
            cg = gcap[g]
            for i in range(n):
                q = (i + 0.5) / n * cg
                imp_t.append(Block(ib.key, np.asarray(ib.price) + slope * (q - f_obs), cap / n))
                exp_t.append(Block(xb.key, np.asarray(xb.price) - slope * (q + f_obs), cap / n, demand_bid=True))
        return imp_t, exp_t

    def blocks(self, plants, year, carbon=None):
        out = []
        for p in plants:
            if p.tech in STORAGE_TECHS:
                continue
            t = TECHS[p.tech]
            prof = self.cf_profile(p.tech, p.online, p.zone)
            if prof is None:
                prof = t.availability if p.availability is None else p.availability
            avail = p.mw * prof
            srmc = self.plant_srmc(p, year, carbon)
            offer = p.owner.offer_price(p, srmc, year)
            srmc_h = self.plant_srmc_h(p, year, carbon)
            if np.ndim(srmc_h):         # the day's gas price passes through at cost (gas_shape)
                offer = offer + (srmc_h - srmc)
            out.append(Block(p.pid, offer, avail))
        return out

    def demand(self, year, price_forecast=None, residual=None):
        if self.drivers is None:
            growth = (1 + self.base_growth) ** (year - self.data.profile_year)
        else:       # to 2025 at the base rate, then the pathway's demand other than EVs, heat pumps and electrolysis
            growth = ((1 + self.base_growth) ** (min(year, 2025) - self.data.profile_year)
                      * self.drivers.other_demand_index(year))
        base = self.prof.demand_mw.values * growth
        heat = self.heat.hourly_load(year, self.prof) - self.heat.hourly_load(year, self.prof) * 0  # explicit
        heat_extra = heat * max(1 - 0.6e6 / max(self.heat.hp_homes, 1), 0)  # 2024 HPs already in base
        ev_sig = residual if residual is not None else price_forecast
        ev_extra = self.ev.hourly_load(year, self.prof, ev_sig) * (1 - self.ev.share_in_profile(year))
        h2 = self.h2.hourly_load(year, price_forecast) if price_forecast is not None else 0 * base
        return base, heat_extra, ev_extra, h2

    def _merge_blocks(self, plants, blocks):
        """Merge plant offers that the clearing cannot tell apart: the same offer price and the same
        availability shape (e.g. all CfD offshore wind of one vintage class). Returns the merged blocks
        and, for each, the plant blocks in it with their shares, so dispatch can be split back pro rata.
        Clearing the merged offers gives the same prices and totals with far fewer blocks to sort."""
        pmap = {p.pid: p for p in plants}
        groups = {}
        for j, b in enumerate(blocks):
            p = pmap[b.key]
            prof = self.cf_profile(p.tech, p.online, p.zone)
            if prof is None:
                shape = ("flat", TECHS[p.tech].availability if p.availability is None else p.availability)
            else:
                shape = ("profile", self.region_col(p.tech, p.zone), self.cf_key(p.tech, p.online))
            pol = ()
            if self.inflexibility and (p.tech in INFLEXIBILITY["min_stable"] or p.tech in INFLEXIBILITY["start_cost"]):
                c = self._policy(p, "commitment_policy")
                pol = (float(c["bridge_factor"]), float(c["min_stable_discount"]))
                if self._sd_now:       # self-dispatch: each firm schedules its own plant
                    pol = pol + (p.owner.name,)
            pk = float(b.price) if np.ndim(b.price) == 0 else ("h", np.asarray(b.price, dtype=float).tobytes())
            groups.setdefault((pk, shape, pol), []).append(j)
        merged, members = [], []
        for g, idx in enumerate(groups.values()):
            avail = sum(blocks[j].avail for j in idx)
            mw = np.array([pmap[blocks[j].key].mw for j in idx])
            merged.append(Block(MERGED_KEY + g, blocks[idx[0]].price, avail))
            members.append((idx, mw / mw.sum()))
        return merged, members

    def start_cost(self, tech, year=None):
        """GBP per MW started: wear (config.INFLEXIBILITY start_cost) plus, with *year*, the start-up fuel
        (config.START_FUEL) at that year's fuel and carbon prices."""
        c = float(INFLEXIBILITY["start_cost"].get(tech, 0.0))
        f = START_FUEL.get(tech, 0.0) if self.scenario.get("start_fuel", True) else 0.0
        if year is not None and f > 0:
            t = TECHS[tech]
            c += f * (self.fuels.price(t.fuel, year) + t.co2_t_per_mwh_fuel * self.policy.carbon_price(year))
        return c

    def _commit(self, plants, plant_blocks, blocks, members, disp1, p1, year, res_storage=None):
        """README item 57: split each merged thermal block into commitment tranches
        (market.commitment_tranches) from the pass-1 dispatch *disp1* (columns of *blocks* first) and
        price *p1*, then commit more plant where the synchronous plant online falls short of the system
        inertia requirement (config.INERTIA): the cheapest committable blocks with spare capacity are
        kept on at minimum stable output, offered at MUST_RUN_OFFER (NESO keeps them on whatever the
        price; they are made whole in settlement). Returns (tranche blocks, merged-block index of each
        tranche, MW started by plant, MW forced online by plant and hour)."""
        pmap = {p.pid: p for p in plants}
        H = self.H
        ms_all = INFLEXIBILITY["min_stable"]
        sc_all = {t: self.start_cost(t, year) for t in INFLEXIBILITY["start_cost"]}    # wear + start fuel
        inr = INERTIA
        pf, hs = inr["power_factor"], inr["h_s"]
        tech_of = [pmap[plant_blocks[members[g][0][0]].key].tech for g in range(len(blocks))]
        online, plain = {}, {}
        positions = {}           # self-dispatch: each committable block's scheduled position (MW by hour)
        for g, b in enumerate(blocks):
            tech = tech_of[g]
            if tech in sc_all or tech in ms_all:
                p0 = pmap[plant_blocks[members[g][0][0]].key]
                pol = self._policy(p0, "commitment_policy")
                d_g, p_g = disp1[:, g], p1
                if self._sd_now:
                    # self-dispatch: the firm commits on its own forecast of the day-ahead price, and expects
                    # to run its plant in full where that forecast is above its offer, not where below
                    p_g = p1 + self.firm_price_error(year, p0.owner.name, p1)
                    o = np.broadcast_to(np.asarray(b.price, dtype=float), (H,))
                    a = np.broadcast_to(np.asarray(b.avail, dtype=float), (H,))
                    d_g = np.where(p_g > o, a, np.where(p_g < o, 0.0, disp1[:, g]))
                tr, st, on = commitment_tranches(b.price, b.avail, d_g, p_g, ms_all.get(tech, 0.0),
                                                 sc_all.get(tech, 0.0), INFLEXIBILITY["min_run_hours"],
                                                 float(pol["bridge_factor"]), float(pol["min_stable_discount"]))
                if self._sd_now:
                    # the residual is traded on the exchange: committed MW are bought back (turned down) only
                    # below the offer less the firm's buy-back margin, uncommitted MW sold only above the
                    # offer plus its sell margin (decision exchange_policy)
                    ex = self._policy(p0, "exchange_policy")
                    tr = ([(pr - float(ex["buyback_margin"]), av) for pr, av in tr[:-1]]
                          + [(tr[-1][0] + float(ex["sell_margin"]), tr[-1][1])])
                    positions[g] = np.where(d_g > 0, np.minimum(d_g, on), ms_all.get(tech, 0.0) * on)
                online[g] = (tr, st, on)
            else:
                plain[g] = b
        self._positions = positions
        # inertia online: committed thermal at its committed MW, other synchronous plant at its output
        required, contracted = self.operator.inertia_requirement(year)    # NESO's decision, MVA.s
        # plus inertia from demand and embedded generation, at the day-ahead demand forecast (config.INERTIA)
        dem_f = getattr(self, "_inertia_demand", None)
        have = np.full(H, contracted) + (demand_inertia(dem_f) if dem_f is not None else 0.0)
        for g, b in enumerate(blocks):
            tech = tech_of[g]
            if tech not in hs:
                continue
            mw = online[g][2] if g in online else disp1[:, g]
            have = have + hs[tech] * mw / pf
        for tech in ("pumped_hydro",):
            mw = sum(p.mw for p in plants if p.tech == tech)
            have = have + hs.get(tech, 0.0) * 0.5 * mw / pf      # ASSUMPTION: half the fleet spinning (pump or turbine)
        short = np.clip(required - have, 0.0, None)
        forced = {}
        if short.any():
            order = sorted((g for g in online if tech_of[g] in inr["committable"]),
                           key=lambda g: (inr["committable"].index(tech_of[g]), float(np.mean(blocks[g].price))))
            for g in order:
                if not short.any():
                    break
                tr, st, on = online[g]
                spare = np.clip(np.broadcast_to(blocks[g].avail, (H,)) - on, 0.0, None)
                add = np.minimum(spare, short * pf / hs[tech_of[g]])
                if not add.any():
                    continue
                forced[g] = add
                short = np.clip(short - add * hs[tech_of[g]] / pf, 0.0, None)
        # NESO also keeps enough headroom committed for the reserve requirement (README items 56, 58; the
        # optimum's day-ahead stage holds it as a constraint): headroom of committed thermal plant, all spare
        # fast plant (OCGT) and storage less response must reach it; where short, the cheapest committable
        # gas is kept on at minimum stable output (its headroom is the rest of the MW kept on)
        s_res = self.reserve_settings(year)
        if s_res is not None and (s_res["vre_share"] > 0 or s_res.get("forecast_z", 0) > 0):
            pmap_c = {p.pid: p for p in plants}
            vre_fc = sum((np.broadcast_to(b.avail, (H,)) for b in plant_blocks
                          if pmap_c[b.key].tech in VRE_TECHS), np.zeros(H))
            req = s_res["vre_share"] * vre_fc + self.forecast_reserve(s_res, plants)
            head = np.zeros(H)
            for g, b in enumerate(blocks):
                if tech_of[g] not in s_res["generators"]:
                    continue
                avail = np.broadcast_to(np.asarray(b.avail, dtype=float), (H,))
                if tech_of[g] == "ocgt" or g not in online:
                    head = head + np.clip(avail - disp1[:, g], 0.0, None)
                else:
                    on = online[g][2] + forced.get(g, 0.0)
                    head = head + np.clip(np.minimum(on, avail) - disp1[:, g], 0.0, None)
            sto_mw = sum(p.mw for p in plants if p.tech in s_res["storage"]) - sum(self.response_held(plants).values())
            short_r = np.clip(req - head - 0.5 * max(sto_mw, 0.0), 0.0, None)
            if short_r.any():
                order = sorted((g for g in online if tech_of[g] in inr["committable"] and tech_of[g] != "ocgt"),
                               key=lambda g: float(np.mean(blocks[g].price)))
                for g in order:
                    if not short_r.any():
                        break
                    ms = ms_all.get(tech_of[g], 0.0)
                    on = online[g][2] + forced.get(g, 0.0)
                    spare = np.clip(np.broadcast_to(blocks[g].avail, (H,)) - on, 0.0, None)
                    add = np.minimum(spare, short_r / max(1.0 - ms, 0.1))
                    if not add.any():
                        continue
                    forced[g] = forced.get(g, 0.0) + add
                    short_r = np.clip(short_r - add * (1.0 - ms), 0.0, None)
        out, owner, starts, forced_pid, online_pid = [], [], {}, {}, {}
        for g, b in enumerate(blocks):
            if g in plain:
                out.append(b)
                owner.append(g)
                continue
            tr, st, on = online[g]
            ms = ms_all.get(tech_of[g], 0.0)
            if g in forced:     # forced-on MW: minimum stable output as must-run, the rest at cost
                add = forced[g]
                if self.scenario.get("neso_actions", "balancing") == "day_ahead":
                    uncommitted = tr[-1]
                    tr = tr[:-1] + [(uncommitted[0], np.clip(uncommitted[1] - add, 0.0, None))]
                    tr.append((np.full(H, MUST_RUN_OFFER), max(ms, 1e-3) * add))
                    tr.append((np.broadcast_to(np.asarray(b.price, dtype=float), (H,)).copy(), (1 - max(ms, 1e-3)) * add))
                # under "balancing" the day-ahead market does not see NESO's needs: the plant is constrained on in
                # the Balancing Mechanism (GBMarketModel._balance, *forced*)
                tot = on + add
                st = float(np.clip(np.diff(tot, prepend=tot[0]), 0.0, None).sum())
            for price, avail in tr:
                out.append(Block(b.key, price, avail))
                owner.append(g)
            idx, share = members[g]
            for j, s in zip(idx, share):
                pid = plant_blocks[j].key
                starts[pid] = starts.get(pid, 0.0) + st * s
                if g in forced:
                    forced_pid[pid] = forced[g] * s
                online_pid[pid] = (on + forced.get(g, 0.0)) * s
        self._online_pid = online_pid          # committed MW by plant and hour (balancing, item 58)
        return out, owner, starts, forced_pid

    def firm_price_error(self, year, firm, p1):
        """Self-dispatch (docs/self_dispatch.md): the error of *firm*'s own day-ahead price forecast in *year*,
        GBP/MWh by hour. Hourly AR(1) (config.FORECAST_ERROR autocorrelation) with standard deviation
        config.SELF_DISPATCH price_forecast_sd x the year's median price of *p1*; a share firm_correlation of
        the variance is common to all firms. Drawn from generators of their own (seed, year, 62, firm) so
        other draws are unchanged."""
        import zlib
        cache = self.__dict__.setdefault("_firm_err", {})
        rho = float(FORECAST_ERROR["autocorrelation"])
        c = float(self.scenario.get("firm_correlation", SELF_DISPATCH["firm_correlation"]))

        def ar1(rng):
            e = rng.standard_normal(self.H)
            x = np.empty(self.H)
            x[0] = e[0]
            for h in range(1, self.H):
                x[h] = rho * x[h - 1] + np.sqrt(1 - rho ** 2) * e[h]
            return x
        key = (int(year), firm)
        if key not in cache:
            common = ar1(np.random.default_rng([int(self._fe_seed), int(year), 62, 0]))
            own = ar1(np.random.default_rng([int(self._fe_seed), int(year), 62, zlib.crc32(firm.encode()) + 1]))
            cache[key] = np.sqrt(c) * common + np.sqrt(1 - c) * own
        sd = float(self.scenario.get("price_forecast_sd", SELF_DISPATCH["price_forecast_sd"]))
        return sd * max(float(np.median(p1)), 10.0) * cache[key]

    def _draw_future(self, seed):
        """{"gas": {year: multiplier}, "carbon": {...}}: log-normal AR(1) multipliers from FUTURE_SHOCKS["start"]
        to 2070, from a generator of their own (seed, 35) so other random draws are unchanged."""
        f = FUTURE_SHOCKS
        rng = np.random.default_rng([int(seed), 35])
        out = {}
        for kind in ("gas", "carbon"):
            sd, rho = f[f"{kind}_sd"], f[f"{kind}_rho"]
            x, path = 0.0, {}
            for y in range(int(f["start"]), 2071):
                x = rho * x + np.sqrt(1 - rho ** 2) * sd * rng.standard_normal()
                path[y] = float(np.exp(x - 0.5 * sd ** 2))        # mean 1
            out[kind] = path
        return out

    def _realised_price(self, kind, year):
        with self.realised():
            return self.policy.carbon_price(year) if kind == "carbon" else self.fuels.price("gas", year)

    def shock(self, kind, year):
        """Multiplier on the central *kind* price in *year*: the drawn future in the realised context, else 1."""
        if not self._realised or not self.future:
            return 1.0
        return self.future[kind].get(int(year), 1.0)

    @contextlib.contextmanager
    def realised(self):
        """Prices as they turn out (the drawn future): the model year's market, settlement and system
        cost, and the optimum's plan and evaluation (perfect foresight of the drawn future)."""
        prev, self._realised = self._realised, True
        try:
            yield self
        finally:
            self._realised = prev

    def _forecast_errors(self, year, stage="day_ahead"):
        """Forecast errors of *year* at *stage* ("day_ahead" or "intraday", the latter INTRADAY_ERROR_SHARE
        of the size), drawn from generators of their own (seed, year, stage) so other draws are unchanged."""
        cache = self.__dict__.setdefault("_fe_cache", {})
        key = (year, stage)
        if key not in cache:
            k = 58 if stage == "day_ahead" else 59
            params = dict(FORECAST_ERROR)
            if stage != "day_ahead":
                for f in ("demand_sd_mw", "wind_sd_cf", "solar_sd_cf"):
                    params[f] = params[f] * INTRADAY_ERROR_SHARE
            rng = np.random.default_rng([int(self._fe_seed), int(year), k])
            cache[key] = forecast_errors(self.H, rng, self.prof.solar_cf.values, params)
        return cache[key]

    def run_market(self, year, plants, record=True, expected=False):
        """One year's market. With balancing (scenario ``balancing``, README item 58) and not *expected*,
        the day-ahead market clears on forecast demand and on the wind and solar output owners sell
        day-ahead; NESO then balances the actual values in real time (``_balance``). *expected*: the
        year as an investor forecasts it (no forecast error, no balancing stage)."""
        self._tech_of = {p.pid: p.tech for p in plants}
        plant_blocks = self.blocks(plants, year)
        fe = self._forecast_errors(year) if (self.balancing_on and not expected) else None
        # self-dispatch (docs/self_dispatch.md) in the year's market with forecast error (README item 58), not
        # in investors' expected years nor with balancing off (no forecast error of any kind)
        self._sd_now = self.dispatch == "self" and self.inflexibility and fe is not None
        self._positions = {}
        actual_avail, offered = {}, {}
        if fe is not None:     # wind and solar offered day-ahead at the owner's position on the forecast
            pmap0 = {p.pid: p for p in plants}
            for b in plant_blocks:
                p = pmap0[b.key]
                if p.tech in VRE_TECHS:
                    a = np.broadcast_to(b.avail, (self.H,)).astype(float)
                    actual_avail[b.key] = a
                    cf = a / max(p.mw, 1e-9) + fe["solar" if p.tech == "solar" else "wind"]
                    bias = float(self._policy(p, "da_position")["bias"])
                    b.avail = np.clip(cf, 0.0, 1.0) * p.mw * (1.0 + bias)
                    offered[b.key] = b.avail
        blocks, members = self._merge_blocks(plants, plant_blocks)
        ic_blocks, x_blocks, ic_cap, ref = self.interconnector_blocks(year)
        allb = blocks + ic_blocks + x_blocks
        x_max = sum(b.avail for b in x_blocks)          # export bids enter demand at full volume
        curve = merit_order(allb, self.H)                # offers are fixed within the year
        base, heat, ev0, _ = self.demand(year)
        e_dem = fe["demand"] if fe is not None else 0.0      # the day-ahead demand forecast's error
        # self-dispatch stage 3 (docs/self_dispatch.md): suppliers buy day-ahead their forecast plus a long bias,
        # which they still hold in real time; under central clearing the market schedules forecast demand
        long_mw = self.supplier_long_mw(year) if (fe is not None and self.dispatch == "self") else 0.0
        self._long_mw = long_mw
        e_pos = e_dem + long_mw                            # day-ahead demand position less actual demand
        base = base + e_pos
        d1 = base + heat + ev0
        # de-rated supply for the scarcity mark-up: GB plant as offered (thermal at its availability, wind
        # and solar at output), storage and interconnectors at their Capacity Market de-rating factors
        firm = sum(np.broadcast_to(b.avail, (self.H,)) for b in plant_blocks) if plant_blocks else np.zeros(self.H)
        firm = firm + sum(p.mw * TECHS[p.tech].derating for p in plants if p.tech in STORAGE_TECHS)
        firm = firm + INTERCONNECTOR_DERATING * ic_cap
        curve_mode = self.scarcity_mode is True

        def clear(d, *a, **kw):                          # d includes the export bids (x_max)
            if curve_mode:
                kw["adder"] = scarcity_markup(firm - (d - x_max), SCARCITY_STEPS)
            return _clear(d, *a, **kw)
        p1, disp1, _ = clear(d1 + x_max, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)
        # output-limited CfDs: the plant may generate only a share of the year, and sells it in the
        # dearest hours. Those are found from this first pass: its offer is raised to the price that
        # is exceeded in that share of hours.
        limited = {p.pid: min(CFD_MAX_LOAD_FACTOR[p.tech] / (p.availability or TECHS[p.tech].availability), 1.0)
                   for p in plants if p.tech in CFD_MAX_LOAD_FACTOR and p.scheme(year) == "cfd"}   # share of hours
        # AR2-3 CfDs (paid_negative 2): not paid in runs of 6+ negative hours, so in hours the pass-1 forecast puts
        # inside such a run they offer as an AR4 unit would (docs/evidence.md, CfD negative-price rules)
        six = {p.pid for p in plants if int(getattr(p, "cfd_paid_negative", 0) or 0) == 2 and p.scheme(year) == "cfd"}
        if six:
            neg = np.asarray(p1) < 0
            in_long = np.zeros(self.H, bool)
            start = None
            for h in range(self.H + 1):
                if h < self.H and neg[h]:
                    start = h if start is None else start
                elif start is not None:
                    if h - start >= 6:
                        in_long[start:h] = True
                    start = None
            if in_long.any():
                pmap6 = {p.pid: p for p in plants}
                for b in plant_blocks:
                    if b.key in six:
                        p6 = pmap6[b.key]
                        ys = sorted(REGO_PRICE)
                        rego = float(REGO_PRICE[min(max(int(year), ys[0]), ys[-1])])
                        b.price = np.where(in_long, CFD_FROM_AR4_OFFER - rego,
                                           np.broadcast_to(np.asarray(b.price, dtype=float), (self.H,)))
                limited = limited or {}
                limited.setdefault("__six__", None)
        if limited:
            limited.pop("__six__", None)
            for b in plant_blocks:
                if b.key in limited:
                    b.price = np.maximum(b.price, float(np.quantile(p1, 1.0 - limited[b.key])))
            blocks, members = self._merge_blocks(plants, plant_blocks)
            allb = blocks + ic_blocks + x_blocks
            curve = merit_order(allb, self.H)
            p1, disp1, _ = clear(d1 + x_max, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)
        # README item 57: thermal plant commits each day on the pass-1 outcome and offers in tranches
        # (minimum stable output below cost, committed capacity at cost, the rest with a start premium)
        tranche_of, starts = None, {}
        if self.inflexibility:
            self._inertia_demand = d1                    # GB demand forecast (exports are bid separately)
            tblocks, tranche_of, starts, forced = self._commit(plants, plant_blocks, blocks, members, disp1, p1,
                                                               year, res_storage=None)
            allb = tblocks + ic_blocks + x_blocks
            curve = merit_order(allb, self.H)
        # README item 61: on explicitly allocated links the traders nominate flows before the auction, on
        # their forecast of the GB market: the day-ahead forecasts, with thermal plant committed and offering
        # in tranches (minimum stable output below cost), as traders see it the day before
        ic_nom = None
        if fe is not None and self.scenario.get("interconnector_allocation", "explicit") == "explicit":
            base_b = tblocks if tranche_of is not None else blocks

            def flows_on(fc_ic, fc_x):                   # the coupled flows on the traders' forecasts
                ab = base_b + fc_ic + fc_x
                xm = sum(np.broadcast_to(b.avail, (self.H,)) for b in fc_x)
                _, dd, _ = clear(d1 + xm, ab, self.policy.voll, scarcity_on=self.scarcity_on,
                                 curve=merit_order(ab, self.H))
                nb, ni = len(base_b), len(fc_ic)
                xcap = np.stack([np.broadcast_to(b.avail, (self.H,)) for b in fc_x], 1)
                return dd[:, nb:nb + ni], xcap - dd[:, nb + ni:]
            ic_blocks, x_blocks, ic_nom = self._ic_nominations(year, ic_blocks, x_blocks, p1, flows_on)
            allb = base_b + ic_blocks + x_blocks
            x_max = sum(np.broadcast_to(b.avail, (self.H,)) for b in x_blocks)
            curve = merit_order(allb, self.H)
        # flexibility reacts to pass-1 prices
        vre = sum(np.broadcast_to(b.avail, (self.H,)) for b in plant_blocks
                  if self._tech_of.get(b.key) in VRE_TECHS)
        base, heat, ev, h2 = self.demand(year, p1, residual=d1 - vre)
        base = base + e_pos
        # storage: the fleet is dispatched in tranches, each a price-taker on the price left by the flexible
        # demand and the tranches before it; a tranche skips days on which its own trades would lose money
        # at the price they produce, so the fleet does not trade away its own spread
        stor = {}
        net_st = np.zeros(self.H)
        flex = base + heat + ev + h2 + x_max
        resp = self.response_held(plants)       # MW of each storage technology held for response (item 56)
        for tech, hrs in STORAGE_TECHS.items():
            mw = sum(p.mw for p in plants if p.tech == tech) - resp.get(tech, 0.0)
            k = STORAGE_TRANCHES.get(tech, 1)
            for _ in range(k if mw > 0 else 0):
                pk, _, _ = clear(flex - net_st, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)
                nk = storage_arbitrage(pk, mw / k, hrs, TECHS[tech].efficiency)
                after, _, _ = clear(flex - net_st - nk, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)
                daily = (after * nk)[:self.H // 24 * 24].reshape(-1, 24).sum(1)
                nk[:len(daily) * 24] *= np.repeat(daily > 0, 24)
                stor[tech] = stor.get(tech, 0.0) + nk
                net_st += nk
        d2 = base + heat + ev + h2 - net_st
        price, disp, uns = clear(d2 + x_max, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)
        # pass 3: electrolysers bid their capacity at their willingness to pay (a price-responsive demand,
        # like the export bids): all of it where the price with them running stays at or below it, none
        # where the price without them is above it, and in between the volume that brings the price to
        # their bid (found by bisection), where they are marginal and set the price
        cap_h2 = self.h2.capacity_mw(year)
        if cap_h2 > 0:
            wtp = self.h2.wtp()
            d0 = base + heat + ev - net_st + x_max

            def p_at(f):
                return clear(d0 + f * cap_h2, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)[0]
            p_full, p_none = p_at(np.ones(self.H)), p_at(np.zeros(self.H))
            part = (p_full > wtp) & (p_none < wtp)
            lo, hi = np.zeros(self.H), np.ones(self.H)
            for _ in range(H2_BISECTION_STEPS if part.any() else 0):
                mid = 0.5 * (lo + hi)
                ok = p_at(mid) <= wtp
                lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
            f = np.where(p_full <= wtp, 1.0, np.where(part, lo, 0.0))
            h2 = f * cap_h2
            d2 = base + heat + ev + h2 - net_st
            price, disp, uns = clear(d2 + x_max, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)
            price = np.where(part & (f > 0), wtp, price)
        # North Sea Link's implicit auction respects the link's ramping constraint (scenario ic_ramp; config
        # IC_RAMP_MW_PER_H): its flow from this clearing, limited from hour to hour, is fixed and the market cleared
        # again (Euphemia meets the limit within the auction; this is one correction after it). Scenario ic_ramp "all"
        # only: in hours where NSL was the marginal block, moving it off that level sends the stepped GB merit order to
        # the next step (2025: day-ahead negative hours 175 -> 562), which the joint auction, with smoother curves and
        # the whole day in view, does not do
        if self.scenario.get("ic_ramp", "irish") == "all":
            names_r = sorted(self.data.interconnector_mw_by_market(year))
            nb0 = len(allb) - len(ic_blocks) - len(x_blocks)
            ramped = False
            for k, name in enumerate(names_r):
                r = ic_ramp_limit(name, year)
                if name not in IMPLICIT_IC_MARKETS or r is None:
                    continue
                ji, jx = nb0 + k, nb0 + len(ic_blocks) + k
                ib, xb = allb[ji], allb[jx]
                xa = np.broadcast_to(np.asarray(xb.avail, dtype=float), (self.H,))
                net0 = disp[:, ji] - (xa - disp[:, jx])
                net = ramp_limited(net0, r)
                fix = np.abs(net - net0) > 1.0             # hours where the limit binds; elsewhere the link stays
                if not fix.any():                          # price-responsive, as in the joint auction
                    continue
                sp = self.ic_spread(name)
                pi = np.broadcast_to(np.asarray(ib.price, dtype=float), (self.H,))
                px = np.broadcast_to(np.asarray(xb.price, dtype=float), (self.H,))
                ia = np.broadcast_to(np.asarray(ib.avail, dtype=float), (self.H,))
                ic_blocks[k] = Block(ib.key, np.where(fix, -500.0, pi), np.where(fix, np.clip(net, 0.0, None), ia),
                                     value=pi)
                x_blocks[k] = Block(xb.key, np.where(fix, self.policy.voll * 0.999, px),
                                    np.where(fix, np.clip(-net, 0.0, None), xa), demand_bid=True, value=px)
                ramped = True
            if ramped:
                allb = allb[:nb0] + ic_blocks + x_blocks
                x_max = sum(np.broadcast_to(b.avail, (self.H,)) for b in x_blocks)
                curve = merit_order(allb, self.H)
                price, disp, uns = clear(d2 + x_max, allb, self.policy.voll, scarcity_on=self.scarcity_on, curve=curve)
                if cap_h2 > 0:
                    price = np.where(part & (f > 0), wtp, price)
        self_traded = 0.0
        if tranche_of is not None:                       # tranches back to their merged blocks
            nt = len(tranche_of)
            dm = np.zeros((self.H, len(blocks)))
            for k, g in enumerate(tranche_of):
                dm[:, g] += disp[:, k]
            # self-dispatch: MWh thermal plant traded away from its own scheduled position on the exchange
            self_traded = float(sum(np.abs(dm[:, g] - pos).sum() for g, pos in self._positions.items()))
            disp = np.concatenate([dm, disp[:, nt:]], axis=1)
            allb = blocks + ic_blocks + x_blocks
        xj = [j for j, b in enumerate(allb) if b.key <= -11]
        export = x_max - disp[:, xj].sum(1)              # bought-back volume = export not taken
        # back to one column per plant: a merged block's dispatch is shared in proportion to capacity
        full = np.empty((self.H, len(plant_blocks) + len(ic_blocks) + len(x_blocks)))
        for g, (idx, share) in enumerate(members):
            full[:, idx] = disp[:, [g]] * share[None, :]
        full[:, len(plant_blocks):] = disp[:, len(blocks):]
        disp, allb = full, plant_blocks + ic_blocks + x_blocks
        bal = None
        if fe is not None:     # README item 58: NESO balances the actual values in real time
            base = base - e_pos
            # a shortfall in the day-ahead market (on forecasts) is not yet lost load: the intraday market and
            # then NESO have to cover it, and only what balancing cannot cover is unserved
            # intraday (README item 58): on the intraday forecast, wind and solar owners trade out a share of
            # their expected deviation and demand its expected change; flexible units clear it at one price
            fid = self._forecast_errors(year, "intraday") if self.scenario.get("intraday", True) else None
            pmap_i = {p.pid: p for p in plants}
            target = dict(offered)
            for pid, a in (actual_avail.items() if fid is not None else ()):
                p = pmap_i[pid]
                id_av = np.clip(a / max(p.mw, 1e-9) + fid["solar" if p.tech == "solar" else "wind"], 0.0, 1.0) * p.mw
                s = float(self._policy(p, "intraday_policy")["trade_share"])
                target[pid] = offered[pid] + s * (id_av - offered[pid])
            # links coupled only in the intraday auctions (config.INTRADAY_ONLY_IC_MARKETS): their flows follow the
            # spread between the neighbour's price and the GB day-ahead price beyond the trading spread, up to the
            # link's capacity; GB's flexible units meet them in the intraday auction (sem_net: export - import)
            sem_net = np.zeros(self.H)
            if fid is not None:
                names_ic = sorted(self.data.interconnector_mw_by_market(year))
                disp = disp.copy()
                for k, name in enumerate(names_ic):
                    if name not in INTRADAY_ONLY_IC_MARKETS:
                        continue
                    ji, jx = len(plant_blocks) + k, len(plant_blocks) + len(ic_blocks) + k
                    fp = np.broadcast_to(np.asarray(allb[ji].price, dtype=float), (self.H,)) - IC_SPREAD
                    cap_i = self.__dict__.get("_ic_intraday_cap", {}).get(name, 0.0)
                    nc = self.neighbour_curve(year).get(name)
                    if nc is not None:
                        # the coupled intraday auction (scenario neighbour_response): the SEM's price rises with GB's
                        # import (slope, anchored on the observed price at the observed flow in back-cast years), so the
                        # flow stops where the two prices meet, beyond losses (IC_NOMINATION_COST)
                        slope, f_obs, _ = nc
                        c = IC_NOMINATION_COST
                        anchor = fp - slope * f_obs
                        f = np.where(price - c > anchor, (price - c - anchor) / slope,
                                     np.where(price + c < anchor, (price + c - anchor) / slope, 0.0))
                        f = np.clip(f, -cap_i, cap_i)
                        f_imp, f_exp = np.clip(f, 0.0, None), np.clip(-f, 0.0, None)
                    else:
                        f_imp = np.where(fp + IC_SPREAD < price, cap_i, 0.0)
                        f_exp = np.where(fp - IC_SPREAD > price, cap_i, 0.0)
                    r = ic_ramp_limit(name, year)
                    if r is not None and self.scenario.get("ic_ramp", "irish") in ("irish", "all"):   # ramp limit
                        net = ramp_limited(f_imp - f_exp, r)
                        f_imp, f_exp = np.clip(net, 0.0, None), np.clip(-net, 0.0, None)
                    disp[:, ji] += f_imp
                    disp[:, jx] -= f_exp              # export buy-back below zero = exported
                    sem_net = sem_net + f_exp - f_imp
            online0, starts0, disp_da, stor_da0 = dict(getattr(self, "_online_pid", {})), dict(starts), disp, stor
            # NESO's inertia and reserve actions in real time (scenario neso_actions "balancing"): the forced plant's
            # minimum stable output, by plant
            forced_ms = None
            if self.inflexibility and self.scenario.get("neso_actions", "balancing") == "balancing" and forced:
                pt = {p.pid: p.tech for p in plants}
                forced_ms = {pid: INFLEXIBILITY["min_stable"].get(pt.get(pid, ""), 0.0) * np.asarray(v, dtype=float)
                             for pid, v in forced.items()}

            def rt_stages(x):
                """Intraday (with the imbalance traders' positions *x*, MW bought) and real-time balancing."""
                self._online_pid = dict(online0)
                st, d_, s_ = dict(starts0), disp_da, stor_da0
                if fid is not None:
                    idr = self._balance(year, plants, allb, d_, price, s_, resp, target, offered,
                                        fid["demand"] - e_dem + uns + x + sem_net, len(plant_blocks), len(ic_blocks),
                                        policy_kind="intraday_policy", uniform=True)
                    d_, s_ = idr["disp"], idr["storage"]
                    # what the traders bought intraday was generated: real time is that much less short;
                    # suppliers keep their long position to real time (stage 3)
                    rt = -fid["demand"] - x - long_mw + idr["unresolved"]
                    # plant started in the intraday auction is online in real time; its starts are counted
                    for pid, v in idr["started"].items():
                        self._online_pid[pid] = self._online_pid.get(pid, 0.0) + v
                        st[pid] = st.get(pid, 0.0) + float(np.clip(np.diff(v, prepend=0.0), 0.0, None).sum())
                else:              # no intraday market: NESO balances the whole day-ahead error
                    idr, rt = None, -e_pos + uns
                ref_id = (np.asarray(idr["price_imbalance"], dtype=float) if idr is not None and
                          self.scenario.get("bm_storage_reference", "intraday") == "intraday" else None)
                b_ = self._balance(year, plants, allb, d_, price, s_, resp, actual_avail, target,
                                   rt, len(plant_blocks), len(ic_blocks), h2=h2, forced=forced_ms, ref_price=ref_id)
                b_["intraday"] = idr
                return b_, st
            bal, starts = rt_stages(0.0)
            if fid is not None and self.scenario.get("niv_traders", True):
                # stage 2 (docs/self_dispatch.md): imbalance traders see the published imbalance price of the
                # hour before (from the market without their own trades), expect its spread over the
                # day-ahead price to persist, and buy (sell) intraday where they expect the system short (long)
                pol = self.imbalance_trader().niv_policy(year)
                spread = np.asarray(bal["price_imbalance"], dtype=float) - np.asarray(price, dtype=float)
                fc = float(NIV_TRADING["persistence"]) * np.concatenate([[0.0], spread[:-1]])
                x = np.sign(fc) * np.clip(pol["response_mw_per_gbp"] * (np.abs(fc) - pol["trading_cost"]),
                                          0.0, pol["cap_mw"])
                imb0 = np.asarray(bal["imbalance"], dtype=float)
                bal, starts = rt_stages(x)
                p_id = np.asarray(bal["intraday"]["price_imbalance"], dtype=float)
                profit = float((x * (np.asarray(bal["price_imbalance"]) - p_id)).sum()
                               - pol["trading_cost"] * np.abs(x).sum())
                bal["niv"] = dict(position=x, profit=profit, imbalance_before=imb0)
            disp, stor = bal["disp"], bal["storage"]
            h2 = bal["h2"]                        # electrolysers after balancing
            for b in allb:                        # wind and solar blocks: back to what was physically available
                if b.key in actual_avail:
                    b.avail = actual_avail[b.key]
            uns = bal["unserved"]
            export = x_max - disp[:, [j for j, b in enumerate(allb) if b.key <= -11]].sum(1)
            net_st = sum(stor.values()) if stor else np.zeros(self.H)
            d2 = base + heat + ev + h2 - net_st
        # demand = everything GB generation/imports serve (incl. exports, net storage), for the network
        # stage; demand_domestic = GB final consumption, the volume policy costs are recovered from
        return dict(price=price, disp=disp, unserved=uns, blocks=allb, demand=d2 + export, export=export,
                    starts_mw=starts, forced_online=forced if self.inflexibility else {}, self_traded_mwh=self_traded,
                    demand_domestic=base + heat + ev + h2, balancing=bal, ic_nominations=ic_nom, supplier_long_mw=long_mw,
                    base=base, heat=heat, ev=ev, h2=h2, storage=stor, ic_cap=ic_cap)

    def storage_water_value(self, year, tech, price_da, mw):
        """Water value (GBP/MWh) of the *tech* fleet's stored energy by hour (bm_equilibrium.storage_water_values),
        cached for the year and price series."""
        from .bm_equilibrium import storage_water_values
        cache = self.__dict__.setdefault("_wv_cache", {})
        pd_ = np.asarray(price_da, dtype=float)
        key = (int(year), tech, round(float(pd_.sum()), 3), round(float(mw), 3))
        if key not in cache:
            cache[key] = storage_water_values(pd_, max(mw, 0.0), STORAGE_TECHS[tech], TECHS[tech].efficiency)
        return cache[key]

    def _bm_equilibrium(self, year, plants, allb, offers, bids, o_ref, b_ref, imbalance):
        """BM regime "best_response" (docs/self_dispatch.md): the pay-as-bid equilibrium of the strategic groups,
        each firm's gas technologies (markup as a share of cost) and each owner's share of a storage fleet
        (markup in GBP/MWh), on offers when the system is short and bids when it is long. Each group's decision
        maker (bm_markup) chooses against its residual demand; bm_equilibrium.equilibrium iterates. Returns
        the offers and bids at the equilibrium prices."""
        from .bm_equilibrium import equilibrium
        H = self.H
        pmap = {p.pid: p for p in plants}
        gas = ("ccgt", "ocgt", "gas_ccs", "h2_turbine")
        own_sto = {}
        for p in plants:
            if p.tech in STORAGE_TECHS:
                own_sto.setdefault(p.tech, {}).setdefault(p.owner, 0.0)
                own_sto[p.tech][p.owner] += p.mw
        out = []
        for side, blocks, refs, need in (("offer", offers, o_ref, np.clip(imbalance, 0.0, None)),
                                         ("bid", bids, b_ref, np.clip(-imbalance, 0.0, None))):
            members = {}                        # (owner, tech) -> [(block index, weight)]
            for k, (kind, ref) in enumerate(refs):
                if kind == "plant":
                    p = pmap.get(allb[ref].key)
                    if p is not None and p.tech in gas:
                        members.setdefault((p.owner, p.tech), []).append((k, 1.0))
                elif kind == "storage":
                    tot = sum(own_sto.get(ref, {}).values())
                    for owner, mw in own_sto.get(ref, {}).items():
                        if tot > 0:
                            members.setdefault((owner, ref), []).append((k, mw / tot))
            strategic = {k for v in members.values() for k, _ in v}
            fixed = [b for k, b in enumerate(blocks) if k not in strategic]
            fP = np.column_stack([np.broadcast_to(np.asarray(b.price, dtype=float), (H,)) for b in fixed]) if fixed else None
            fQ = np.column_stack([np.broadcast_to(np.asarray(b.avail, dtype=float), (H,)).clip(0) for b in fixed]) if fixed else None
            keys = list(members)
            groups = []
            for (owner, tech) in keys:
                v = np.zeros(H)
                pv = np.zeros(H)
                pr = []
                for k, w in members[(owner, tech)]:
                    q = w * np.broadcast_to(np.asarray(blocks[k].avail, dtype=float), (H,)).clip(0)
                    pk = np.broadcast_to(np.asarray(blocks[k].price, dtype=float), (H,))
                    v, pv = v + q, pv + q * pk
                    pr.append(pk)
                cost = np.where(v > 1e-9, pv / np.maximum(v, 1e-9), np.mean(pr, 0))
                sto = tech in STORAGE_TECHS
                ol = getattr(self, "_constraint_outlook", None)
                gas_grid = ol["grid"] if ol is not None else np.linspace(0, 1.5, 31)
                groups.append(dict(cost=cost, vol=v, mode="abs" if sto else "share",
                                   grid=np.linspace(0, 100, 26) if sto else gas_grid))

            period_m = self.scenario.get("bm_markup_period", "day")
            per_hour = period_m in ("hour", "day")

            ol = getattr(self, "_constraint_outlook", None)
            single = self.scenario.get("bm_single_offer", True) and ol is not None and side == "offer"

            def decide(k, g, prices, accepted, side=side):
                owner, tech = keys[k]
                market = dict(side=side, mode=g["mode"], grid=g["grid"], cost=g["cost"], prices=prices, accepted=accepted,
                              period=period_m)
                if single and g["mode"] == "share" and (owner.name, tech) in ol["cv"]:
                    # one offer price for energy balancing and constraint actions (BSC Section Q): the same markup
                    # also earns the firm's expected constraint acceptance (its latest network stage)
                    cv = np.asarray(ol["cv"][(owner.name, tech)])
                    if cv.shape == (H, len(g["grid"])):
                        market["extra_profit"] = np.asarray(g["grid"])[None, :] * cv
                return owner.bm_markup(tech, year, market)
            m, _ = equilibrium(groups, fP, fQ, need, side, decide, per_hour=per_hour)
            new = list(blocks)
            sto_mk = {}
            for (owner, tech), mk, g in zip(keys, m, groups):
                for k, w in members[(owner, tech)]:
                    if g["mode"] == "abs":      # storage: one fleet block, at the owners' MW-weighted markup
                        sto_mk[k] = sto_mk.get(k, 0.0) + w * mk
                    else:
                        b = blocks[k]
                        f = (1 + mk) if side == "offer" else (1 - mk)
                        new[k] = Block(b.key, np.asarray(b.price, dtype=float) * f, b.avail)
            for k, mk in sto_mk.items():
                b = blocks[k]
                new[k] = Block(b.key, np.asarray(b.price, dtype=float) + (mk if side == "offer" else -mk), b.avail)
            self._bm_markups = getattr(self, "_bm_markups", {})
            self._bm_markups[(year, side)] = {f"{o.name}/{t}": float(np.median(x)) for (o, t), x in zip(keys, m)}
            self.__dict__.setdefault("_bm_markups_h", {})[(year, side)] = {f"{o.name}/{t}": np.asarray(x)
                                                                           for (o, t), x in zip(keys, m)}
            out.append(new)
        return out[0], out[1]

    def imbalance_trader(self):
        """The imbalance traders (docs/self_dispatch.md stage 2), made on first use."""
        if getattr(self, "_niv_trader", None) is None:
            self._niv_trader = ImbalanceTrader(self, decider=self.scenario.get("niv_trader_logic", "rules"))
        return self._niv_trader

    def _holder_quantiles(self):
        """Standard-normal quantile midpoints, one per capacity holder on an explicit link (scenario ic_dispersion
        "holders", the default; "off": a single holder at 0)."""
        if self.scenario.get("ic_dispersion", "holders") != "holders":
            return np.zeros(1)
        from scipy.stats import norm
        n = int(IC_TRADER_DISPERSION["holders"])
        return norm.ppf((np.arange(n) + 0.5) / n)

    @staticmethod
    def _holder_sd(stage, fp):
        """GBP/MWh spread of the capacity holders' views of the neighbour's price at *stage* ("day_ahead" or
        "intraday"): config.IC_TRADER_DISPERSION's share of the neighbour's mean price *fp* over the year (at least
        GBP 10, so the spread does not vanish at low prices)."""
        return float(IC_TRADER_DISPERSION[f"{stage}_sd_share"]) * max(float(np.mean(fp)), 10.0)

    def _ic_nominations(self, year, ic_blocks, x_blocks, gb_forecast, flows_on=None):
        """README item 61: each explicitly allocated link's trader (InterconnectorTrader) nominates, for every
        hour, the flow a coupled market would give on its own forecasts: the GB day-ahead market cleared
        with the link offered at the trader's forecast of the neighbour's price +/- its required spread
        (its ic_nomination policy: threshold, and share of that flow it nominates). Competitive traders'
        combined flows close the spread, so they do not all nominate the full capacity; the flows differ
        from the coupled optimum through the error in the neighbour's price forecast
        (config.FORECAST_ERROR foreign_price_sd) and the GB forecast error. *flows_on(imports, exports)*
        returns those coupled flows by link; without it (tests) a trader nominates share x capacity where
        its forecast spread *gb_forecast* - neighbour exceeds the threshold. The nominated flows enter the
        day-ahead auction as fixed volumes: an import offered at the floor price, an export as demand
        bought back only at the value of lost load; both keep their value at the neighbour's price for
        the system cost. Returns the new blocks and {market: (import MW, export MW)}."""
        H = self.H
        names = sorted(self.data.interconnector_mw_by_market(year))
        rng = np.random.default_rng([int(self._fe_seed), int(year), 61])
        sd = float(FORECAST_ERROR.get("foreign_price_sd", 0.0))
        rho = float(FORECAST_ERROR["autocorrelation"])
        nom, links = {}, {}
        ic_blocks, x_blocks = list(ic_blocks), list(x_blocks)
        fc_ic, fc_x = list(ic_blocks), list(x_blocks)
        for k, name in enumerate(names):
            if name in IMPLICIT_IC_MARKETS or name in INTRADAY_ONLY_IC_MARKETS:
                continue
            imp, exp = ic_blocks[k], x_blocks[k]
            fp = np.broadcast_to(np.asarray(imp.price, dtype=float), (H,)) - IC_SPREAD
            cap = np.broadcast_to(np.asarray(imp.avail, dtype=float), (H,))
            xcap = np.broadcast_to(np.asarray(exp.avail, dtype=float), (H,))
            e = rng.standard_normal(H)
            err = np.empty(H)
            err[0] = e[0]
            for h in range(1, H):
                err[h] = rho * err[h - 1] + np.sqrt(1 - rho ** 2) * e[h]
            f_fc = fp * (1 + sd * err)
            trader = self.traders.setdefault(name, InterconnectorTrader(
                self, name, decider=self.scenario.get("trader_logic", "rules")))
            pol = trader.ic_nomination(year, IC_NOMINATION_COST)   # capacity cost is sunk at nomination
            thr, share = float(pol["threshold"]), float(pol["share"])
            links[k] = (name, fp, f_fc, cap, xcap, thr, share)
        # the link's capacity holders (scenario ic_dispersion, config IC_TRADER_DISPERSION): each holds an equal
        # share and offers at its own forecast of the neighbour's price, the common forecast + sd x z_i at the
        # quantile midpoints of a standard normal, so the coupled flows on their forecasts are partial where
        # their forecasts disagree; "off": one holder with the common forecast
        z = self._holder_quantiles()
        cols = {}
        fc_ic = [b for j, b in enumerate(fc_ic) if j not in links]
        fc_x = [b for j, b in enumerate(fc_x) if j not in links]
        # GB's summed flow into a market group moves its price (scenario neighbour_response): the i-th holder by its
        # view imports at the group's i-th share of capacity, so its offer carries that price rise (and the
        # export side the fall), measured from the observed flow in back-cast years
        curve = self.neighbour_curve(year)
        gcap = {}
        for k, (name, fp, f_fc, cap, xcap, thr, share) in links.items():
            if name in curve:
                g = curve[name][2]
                gcap[g] = gcap.get(g, 0.0) + cap
        n = len(z)
        for k, (name, fp, f_fc, cap, xcap, thr, share) in links.items():
            sdv = self._holder_sd("day_ahead", fp) if len(z) > 1 else 0.0
            slope, f_obs, g = curve.get(name, (0.0, 0.0, None))
            cg = gcap.get(g, cap)
            cols[k] = []
            for i, zi in enumerate(z):
                up = slope * ((i + 0.5) / n * cg - f_obs)
                down = slope * ((n - i - 0.5) / n * cg + f_obs)
                cols[k].append(len(fc_ic))
                fc_ic.append(Block(ic_blocks[k].key, f_fc + thr + sdv * zi + up, cap / n))
                fc_x.append(Block(x_blocks[k].key, f_fc - thr + sdv * zi - down, xcap / n, demand_bid=True))
        flows = flows_on(fc_ic, fc_x) if (flows_on is not None and links) else None
        for k, (name, fp, f_fc, cap, xcap, thr, share) in links.items():
            if flows is not None:
                net = share * (np.clip(flows[0][:, cols[k]].sum(1), 0.0, cap)
                               - np.clip(flows[1][:, cols[k]].sum(1), 0.0, xcap))
                # holders nominating opposite directions are netted by the link operator: one physical flow
                f_imp, f_exp = np.clip(net, 0.0, None), np.clip(-net, 0.0, None)
            else:
                spread = gb_forecast - f_fc
                f_imp = np.where(spread > thr, share * cap, 0.0)
                f_exp = np.where(-spread > thr, share * cap, 0.0)
            nom[name] = (f_imp, f_exp)
            ic_blocks[k] = Block(ic_blocks[k].key, np.full(H, -500.0), f_imp, value=fp + IC_SPREAD)   # exchange price floor
            # nominated exports flow unless GB would otherwise lose load: NESO can curtail them in an
            # emergency, so they are bought back only at the value of lost load
            x_blocks[k] = Block(x_blocks[k].key, np.full(H, self.policy.voll * 0.999), f_exp, demand_bid=True,
                                value=fp - IC_SPREAD)
        return ic_blocks, x_blocks, nom

    def _balance(self, year, plants, allb, disp, price_da, stor_da, resp, actual_avail, offered, dem_dev,
                 n_plant, n_import, policy_kind="bm_policy", uniform=False, h2=None, forced=None, ref_price=None):
        """README item 58: real-time balancing by NESO after the day-ahead market.

        The system is short by the demand above forecast plus the wind and solar output below what was
        sold day-ahead. Upward flexibility (offers): committed thermal headroom and fast plant (OCGT) at
        their offer + the owner's offer_markup; storage headroom at the day-ahead price + markup; imports
        on the implicitly coupled links at their offer, or less export at its bid. Downward (bids): thermal output above minimum
        stable at offer - bid_discount; wind and solar at their day-ahead offer (what curtailment costs
        them); storage at the day-ahead price - discount; more exports on the coupled links at their
        bid, or less import at its offer. balancing.balance clears it; accepted actions are paid as bid, imbalances at the imbalance
        price. Returns the actual dispatch and storage, the imbalance price and settlement terms.

        The same engine clears the intraday auction (README item 58) with *policy_kind* "intraday_policy"
        and *uniform* pricing: every accepted volume at the clearing price; *actual_avail* is then the
        wind and solar owners' traded target and *dem_dev* demand's traded change."""
        H = self.H
        pmap = {p.pid: p for p in plants}
        names = sorted(self.data.interconnector_mw_by_market(year))
        disp = disp.copy()
        q_da = disp.copy()
        # NESO constrains plant on for inertia and reserve (neso_actions "balancing"): its minimum stable output is
        # an accepted offer at the plant's BM offer, and the system is that much longer, so NESO must also bid
        # other units down
        forced_up, forced_pay = np.zeros(H), {}
        if forced:
            pm_f = {p.pid: p for p in plants}
            for j in range(n_plant):
                pid = allb[j].key
                if pid in forced and pid in pm_f:
                    f = np.broadcast_to(np.asarray(forced[pid], dtype=float), (H,))
                    if not f.any():
                        continue
                    pol_f = self._policy(pm_f[pid], "bm_policy")
                    off = np.broadcast_to(np.asarray(allb[j].price, dtype=float), (H,))
                    off = off + float(pol_f.get("offer_share", 0.0)) * np.abs(off) + float(pol_f["offer_markup"])
                    disp[:, j] = disp[:, j] + f
                    forced_up = forced_up + f
                    forced_pay[pid] = (float(f.sum()), float((off * f).sum()))
        offers, bids, o_ref, b_ref = [], [], [], []      # refs: ("plant", col) / ("storage", tech) / ("ic", col)
        # wind and solar: output follows the weather unless curtailed day-ahead
        out_pre = {}
        dev_vre = np.zeros(H)
        for j in range(n_plant):
            pid = allb[j].key
            if pid in actual_avail:
                q = disp[:, j]
                curtailed = q < offered[pid] - 1e-6
                out_pre[j] = np.where(curtailed, np.minimum(q, actual_avail[pid]), actual_avail[pid])
                dev_vre += out_pre[j] - q
        imbalance = dem_dev - dev_vre - forced_up
        out_pre0 = {j: v.copy() for j, v in out_pre.items()}
        online = getattr(self, "_online_pid", {})
        ms_all = INFLEXIBILITY["min_stable"]
        for j in range(n_plant):
            b = allb[j]
            p = pmap.get(b.key)
            if p is None:
                continue
            pol = self._policy(p, policy_kind)
            offer = np.broadcast_to(np.asarray(b.price, dtype=float), (H,))
            q = disp[:, j]
            if j in out_pre:                         # curtail wind and solar at their offer
                bids.append(Block(len(bids), offer - float(pol["bid_discount"]), out_pre[j]))
                b_ref.append(("plant", j))
                continue
            if p.tech in ("nuclear", "other"):
                continue
            avail = np.broadcast_to(np.asarray(b.avail, dtype=float), (H,))
            on = online.get(p.pid)
            if p.tech == "ocgt" or on is None:       # fast plant, or not committable
                up_mw, down_mw = avail - q, q
            else:
                up_mw = np.clip(np.minimum(on, avail) - q, 0.0, None)
                down_mw = np.clip(q - ms_all.get(p.tech, 0.0) * on, 0.0, None)
            k_o = float(pol.get("offer_share", 0.0)) * np.abs(offer)      # bm_policy's share of the offer
            k_b = float(pol.get("bid_share", 0.0)) * np.abs(offer)
            offers.append(Block(len(offers), offer + k_o + float(pol["offer_markup"]), np.clip(up_mw, 0.0, None)))
            o_ref.append(("plant", j))
            if policy_kind == "intraday_policy" and on is not None and p.tech != "ocgt":
                # hours ahead, plant not committed day-ahead can still start: its offer carries a start
                # recovered over the minimum run (commitment becomes final at the intraday stage)
                extra = np.clip(avail - np.maximum(np.minimum(on, avail), q), 0.0, None)
                if extra.any():
                    premium = self.start_cost(p.tech, year) / max(INFLEXIBILITY["min_run_hours"], 1)
                    offers.append(Block(len(offers), offer + float(pol["offer_markup"]) + premium, extra))
                    o_ref.append(("start", j))
            if (policy_kind == "bm_policy" and on is not None and self.scenario.get("bm_starts", True)
                    and p.tech in ("ccgt", "gas_ccs", "h2_turbine")):
                # synchronised through the BM (config.BM_STARTS): hot capacity not running offers from 0 MW, a start
                # recovered over the minimum zero time at stable export limit, at the SEL cost per MWh
                onv = np.broadcast_to(np.asarray(on, dtype=float), (H,))
                k_hot = int(BM_STARTS["hot_hours"])
                hot = np.zeros(H, bool)
                ran = onv > 1e-6
                for lag in range(1, k_hot + 1):
                    hot[lag:] |= ran[:-lag]
                extra = np.clip(avail - np.maximum(np.minimum(onv, avail), q), 0.0, None) * hot
                if extra.any():
                    ms = max(ms_all.get(p.tech, 0.45), 1e-3)
                    premium = self.start_cost(p.tech, year) / (ms * float(BM_STARTS["mzt_hours"]))
                    offers.append(Block(len(offers), offer * float(BM_STARTS["sel_cost_factor"]) + premium
                                        + float(pol["offer_markup"]), extra))
                    o_ref.append(("start", j))
            bids.append(Block(len(bids), offer - k_b - float(pol["bid_discount"]), np.clip(down_mw, 0.0, None)))
            b_ref.append(("plant", j))
        # storage values energy at the day's mean day-ahead price (what it buys back or sells at, see
        # carry below), less or plus its round-trip losses, and adds its own margin
        D = H // 24
        pday = np.repeat(np.asarray(price_da, dtype=float)[:D * 24].reshape(D, 24).mean(1), 24)
        pday = np.concatenate([pday, np.asarray(price_da, dtype=float)[D * 24:]])
        lam_by = {}                                   # storage tech -> water value by hour, where offers use it
        for tech, net in stor_da.items():
            sp = [p for p in plants if p.tech == tech]
            mw = sum(p.mw for p in sp) - resp.get(tech, 0.0)
            pol = self._policy(sp[0], policy_kind) if sp else {"offer_markup": 5.0, "bid_discount": 5.0}
            e = np.sqrt(TECHS[tech].efficiency)
            if policy_kind == "bm_policy" and self.policy.bm_offer_regime in ("fundamentals", "best_response"):
                # the value of the stored energy in the hour, from the fleet's own daily schedule (water value):
                # discharging a MWh more gives up water value / sqrt(eff), charging one more gains x sqrt(eff)
                lam = self.storage_water_value(year, tech, price_da, mw)
                ref_o, ref_b = lam / e, lam * e
                lam_by[tech] = lam
                pol = dict(pol, offer_share=0.0, bid_share=0.0)
            elif policy_kind == "bm_policy":
                # in the Balancing Mechanism storage prices around the hour's price (Elexon 2024: offers and bids
                # against MID; config.BM_OFFERS). MID is near-delivery intraday trading (Elexon MIDS), so the
                # reference is the intraday price when an intraday stage ran (*ref_price*; scenario
                # bm_storage_reference "intraday", default), else the day-ahead price
                ref_o = ref_b = np.asarray(price_da if ref_price is None else ref_price, dtype=float)
            elif self.scenario.get("intraday_storage_value", "water_value") == "water_value":
                # intraday: the value of the stored energy in the hour, from the fleet's own daily schedule (water
                # value), with round-trip losses. (The earlier rule, "day_mean", valued it at the day's mean
                # day-ahead price, which flattened intraday prices towards it: +GBP 33 in the cheapest tenth of
                # 2025 hours, -11 in the dearest, where GB's MID follows the day-ahead price hour by hour)
                lam = self.storage_water_value(year, tech, price_da, mw)
                ref_o, ref_b = lam / e, lam * e
                lam_by[tech] = lam
            else:     # intraday, "day_mean": the value of the day's energy, with round-trip losses
                ref_o, ref_b = pday / e, pday * e
            s_o, s_b = float(pol.get("offer_share", 0.0)), float(pol.get("bid_share", 0.0))
            offers.append(Block(len(offers), ref_o + s_o * np.abs(ref_o) + float(pol["offer_markup"]),
                                np.clip(mw - net, 0.0, None)))
            o_ref.append(("storage", tech))
            bids.append(Block(len(bids), ref_b - s_b * np.abs(ref_b) - float(pol["bid_discount"]),
                              np.clip(mw + net, 0.0, None)))
            b_ref.append(("storage", tech))
        caps = self.data.interconnector_mw_by_market(year)
        # the market groups' nominated net import and spare capacity, for the price response of intraday re-trades
        id_curve, g_net, g_up, g_dn = {}, {}, {}, {}
        if policy_kind == "intraday_policy":
            id_curve = self.neighbour_curve(year)
            gro = self.scenario.get("ic_growth", 1.0) ** max(year - 2025, 0)
            for k, name in enumerate(names):
                if name in id_curve and allb[n_plant + k].value is not None:
                    g = id_curve[name][2]
                    fi = np.broadcast_to(np.asarray(allb[n_plant + k].avail, dtype=float), (H,))
                    fe = np.broadcast_to(np.asarray(allb[n_plant + n_import + k].avail, dtype=float), (H,))
                    cp = IC_AVAILABILITY * caps.get(name, 0.0) * gro
                    g_net[g] = g_net.get(g, 0.0) + fi - fe
                    g_up[g] = g_up.get(g, 0.0) + np.clip(cp - fi + fe, 0.0, None)
                    g_dn[g] = g_dn.get(g, 0.0) + np.clip(cp - fe + fi, 0.0, None)
        for k, name in enumerate(names):             # implicitly coupled links re-trade in real time
            ji, jx = n_plant + k, n_plant + n_import + k
            if name in INTRADAY_ONLY_IC_MARKETS and policy_kind == "intraday_policy":
                # coupled in the intraday auctions only: import more (or export less) and export more (or import
                # less) within the link's capacity, at the neighbour's price +/- the spread
                imp, exp = allb[ji], allb[jx]
                cap_i = self.__dict__.get("_ic_intraday_cap", {}).get(name, 0.0)
                imp_now = np.clip(disp[:, ji], 0.0, None)
                exp_now = np.clip(np.broadcast_to(np.asarray(exp.avail, dtype=float), (H,)) - disp[:, jx], 0.0, None)
                p_imp = np.broadcast_to(np.asarray(imp.price, dtype=float), (H,))
                p_exp = np.broadcast_to(np.asarray(exp.price, dtype=float), (H,))
                offers.append(Block(len(offers), p_imp, np.clip(cap_i - imp_now, 0.0, None)))
                o_ref.append(("ic", ji))
                offers.append(Block(len(offers), p_exp, exp_now))
                o_ref.append(("ic", jx))
                bids.append(Block(len(bids), p_exp, np.clip(cap_i - exp_now, 0.0, None)))
                b_ref.append(("ic", jx))
                bids.append(Block(len(bids), p_imp, imp_now))
                b_ref.append(("ic", ji))
                continue
            if policy_kind == "intraday_policy" and self.scenario.get("ic_intraday", "traders") == "traders":
                # intraday (scenario ic_intraday "traders", default): North Sea Link has no intraday allocation (its
                # access rules: implicit day-ahead only); on the explicitly allocated continental links (IFA, IFA2,
                # ElecLink, Nemo, BritNed, Viking) capacity holders re-trade the capacity left after their day-ahead
                # nominations in JAO's intraday allocation, at the neighbour's price +/- the same nomination cost as
                # day-ahead (IC_NOMINATION_COST). The earlier rule ("bm_premium") offered them at NESO's
                # cross-border balancing premium (BM_INTERCONNECTOR_PREMIUM) in the intraday auction too
                if name in IMPLICIT_IC_MARKETS:
                    continue
                imp, exp = allb[ji], allb[jx]
                if imp.value is not None:
                    cap = IC_AVAILABILITY * caps.get(name, 0.0) * self.scenario.get("ic_growth", 1.0) ** max(year - 2025, 0)
                    f_imp = np.broadcast_to(np.asarray(imp.avail, dtype=float), (H,))
                    f_exp = np.broadcast_to(np.asarray(exp.avail, dtype=float), (H,))
                    v_imp = np.broadcast_to(np.asarray(imp.value, dtype=float), (H,))
                    v_exp = np.broadcast_to(np.asarray(exp.value, dtype=float), (H,))
                    fp = v_imp - IC_SPREAD                          # the neighbour's price
                    # each holder re-trades its share at its own view of the neighbour's intraday price
                    # (the day-ahead price + intraday_sd x z_i; scenario ic_dispersion)
                    z = self._holder_quantiles()
                    sdv = self._holder_sd("intraday", fp) if len(z) > 1 else 0.0
                    up, dn = np.clip(cap - f_imp + f_exp, 0.0, None), np.clip(cap - f_exp + f_imp, 0.0, None)
                    slope, f_obs, g = id_curve.get(name, (0.0, 0.0, None))
                    gn = g_net.get(g, 0.0)
                    n = len(z)
                    for i, zi in enumerate(z):
                        # the neighbour's price at the group's flow after this holder's share (from the observed flow)
                        rise = slope * (gn + (i + 0.5) / n * g_up.get(g, 0.0) - f_obs)
                        fall = slope * (gn - (n - i - 0.5) / n * g_dn.get(g, 0.0) - f_obs)
                        offers.append(Block(len(offers), fp + IC_NOMINATION_COST + sdv * zi + rise, up / n))
                        o_ref.append(("xtrade", (v_imp, name)))
                        bids.append(Block(len(bids), fp - IC_NOMINATION_COST + sdv * zi + fall, dn / n))
                        b_ref.append(("xtrade", (v_exp, name)))
                    continue
            if name not in IMPLICIT_IC_MARKETS or policy_kind == "bm_policy":
                # explicitly allocated links, and in real time every link (cross-border flows are fixed at gate
                # closure; docs/self_dispatch.md): the flows stand; NESO may trade across them (SO-to-SO),
                # importing more or exporting more within the link, at the neighbour's price +/- a premium
                imp, exp = allb[ji], allb[jx]
                cap = IC_AVAILABILITY * caps.get(name, 0.0) * self.scenario.get("ic_growth", 1.0) ** max(year - 2025, 0)
                if name in IMPLICIT_IC_MARKETS or name in INTRADAY_ONLY_IC_MARKETS:   # the scheduled flows
                    # (North Sea Link's blocks carry the neighbour's price in value where its ramp limit fixed them)
                    f_imp = np.clip(disp[:, ji], 0.0, None)
                    f_exp = np.clip(np.broadcast_to(np.asarray(exp.avail, dtype=float), (H,)) - disp[:, jx], 0.0, None)
                    v_imp = np.broadcast_to(np.asarray(imp.price if imp.value is None else imp.value, dtype=float), (H,))
                    v_exp = np.broadcast_to(np.asarray(exp.price if exp.value is None else exp.value, dtype=float), (H,))
                elif imp.value is not None:          # explicit: the nominated flows, valued at the neighbour's price
                    f_imp = np.broadcast_to(np.asarray(imp.avail, dtype=float), (H,))
                    f_exp = np.broadcast_to(np.asarray(exp.avail, dtype=float), (H,))
                    v_imp = np.broadcast_to(np.asarray(imp.value, dtype=float), (H,))
                    v_exp = np.broadcast_to(np.asarray(exp.value, dtype=float), (H,))
                else:
                    continue
                offers.append(Block(len(offers), v_imp + BM_INTERCONNECTOR_PREMIUM,
                                    np.clip(cap - f_imp + f_exp, 0.0, None)))
                o_ref.append(("xtrade", (v_imp, name)))
                bids.append(Block(len(bids), v_exp - BM_INTERCONNECTOR_PREMIUM,
                                  np.clip(cap - f_exp + f_imp, 0.0, None)))
                b_ref.append(("xtrade", (v_exp, name)))
                continue
            imp, exp = allb[ji], allb[jx]
            offers.append(Block(len(offers), np.broadcast_to(imp.price, (H,)),
                                np.clip(np.broadcast_to(imp.avail, (H,)) - disp[:, ji], 0.0, None)))
            o_ref.append(("ic", ji))
            bids.append(Block(len(bids), np.broadcast_to(exp.price, (H,)), np.clip(disp[:, jx], 0.0, None)))
            b_ref.append(("ic", jx))
            # and cut flows already scheduled: exports when GB is short (more bought back, at the export's
            # bid), imports when GB is long (at the import's offer)
            offers.append(Block(len(offers), np.broadcast_to(exp.price, (H,)),
                                np.clip(np.broadcast_to(exp.avail, (H,)) - disp[:, jx], 0.0, None)))
            o_ref.append(("ic", jx))
            bids.append(Block(len(bids), np.broadcast_to(imp.price, (H,)), np.clip(disp[:, ji], 0.0, None)))
            b_ref.append(("ic", ji))
        if h2 is not None and self.h2.capacity_mw(year) > 0:
            # electrolysers: stop (an offer of less demand) at their willingness to pay when the system is
            # short; run more, up to capacity, when it is long (a bid)
            h2a = np.broadcast_to(np.asarray(h2, dtype=float), (H,))
            wtp = np.full(H, self.h2.wtp())
            offers.append(Block(len(offers), wtp, h2a.copy()))
            o_ref.append(("h2", None))
            bids.append(Block(len(bids), wtp, np.clip(self.h2.capacity_mw(year) - h2a, 0.0, None)))
            b_ref.append(("h2", None))
        if policy_kind == "bm_policy" and self.policy.bm_offer_regime == "best_response":
            offers, bids = self._bm_equilibrium(year, plants, allb, offers, bids, o_ref, b_ref, imbalance)
        price, up, down, unresolved = balance(imbalance, offers, bids, self.policy.voll)
        # storage is energy-limited: balancing moves its state of charge away from the day-ahead plan, by at
        # most half its energy capacity either way, carried from day to day (what it lends one day it must
        # recover before lending more). Each day's first-pass volumes are cut back to stay in that band, as
        # caps, and the system is balanced again (other units take the rest).
        D = H // 24
        st_o = [k for k, (kind, _) in enumerate(o_ref) if kind == "storage"]
        st_b = [k for k, (kind, _) in enumerate(b_ref) if kind == "storage"]
        if st_o and D > 0:
            tail = np.ones(H - D * 24)
            for ko, kb in zip(st_o, st_b):           # one offer and one bid per technology, same order
                tech = o_ref[ko][1]
                eff = TECHS[tech].efficiency
                mw = sum(p.mw for p in plants if p.tech == tech) - resp.get(tech, 0.0)
                band = 0.5 * max(mw, 0.0) * STORAGE_TECHS[tech]
                u = up[:D * 24, ko].reshape(D, 24).sum(1)
                d = down[:D * 24, kb].reshape(D, 24).sum(1)
                fu, fd, s = np.ones(D), np.ones(D), 0.0
                for k in range(D):
                    if s + d[k] * eff - u[k] > band and d[k] > 0:     # too full: charge less
                        fd[k] = float(np.clip((band - s + u[k]) / (d[k] * eff), 0.0, 1.0))
                    elif s + d[k] * eff - u[k] < -band and u[k] > 0:  # too empty: discharge less
                        fu[k] = float(np.clip((s + band + d[k] * eff) / u[k], 0.0, 1.0))
                    s += d[k] * fd[k] * eff - u[k] * fu[k]
                offers[ko] = Block(offers[ko].key, offers[ko].price,
                                   up[:, ko] * np.concatenate([np.repeat(fu, 24), tail]))
                bids[kb] = Block(bids[kb].key, bids[kb].price,
                                 down[:, kb] * np.concatenate([np.repeat(fd, 24), tail]))
            price, up, down, unresolved = balance(imbalance, offers, bids, self.policy.voll)
        price = np.where(np.abs(imbalance) < 1e-6, price_da, price)
        stor = {t: v.copy() for t, v in stor_da.items()}
        bm = {}                                       # pid -> dict(up, up_pay, down, down_pay)
        for pid, (vol, pay) in forced_pay.items():    # NESO's constrained-on plant (inertia, reserve)
            bm[pid] = dict(up=vol, up_pay=pay, down=0.0, down_pay=0.0)
        store_bm = {t: 0.0 for t in stor}
        ic_pay = 0.0                                  # NESO's net payments to the coupled links
        h2_after = None if h2 is None else np.broadcast_to(np.asarray(h2, dtype=float), (H,)).copy()
        xtrade = 0.0                                  # value of NESO's cross-border trades on explicit links
        ic_adj = {}                                   # link -> MW of net import added after the day-ahead (intraday, BM)
        started = {}                                  # pid -> MW started at the intraday stage, by hour
        for k, (kind, ref) in enumerate(o_ref):
            v = up[:, k]
            pay = float((v * (price if uniform else np.broadcast_to(offers[k].price, (H,)))).sum())
            if kind in ("plant", "start"):
                disp[:, ref] += v
                d = bm.setdefault(allb[ref].key, dict(up=0.0, up_pay=0.0, down=0.0, down_pay=0.0))
                d["up"] += float(v.sum())
                d["up_pay"] += pay
                if kind == "start" and v.any():
                    started[allb[ref].key] = v.copy()
            elif kind == "storage":
                stor[ref] = stor[ref] + v
                store_bm[ref] += pay
            elif kind == "xtrade":
                vr, nm = ref
                xtrade += float((v * vr).sum())      # imports bought at the neighbour's price
                ic_adj[nm] = ic_adj.get(nm, np.zeros(H)) + v
                ic_pay += pay
            elif kind == "h2":
                h2_after = h2_after - v              # electrolysers stopped
                ic_pay += pay
            else:
                disp[:, ref] += v
                ic_pay += pay
        for k, (kind, ref) in enumerate(b_ref):
            v = down[:, k]
            pay = float((v * (price if uniform else np.broadcast_to(bids[k].price, (H,)))).sum())
            if kind == "plant":
                if ref in out_pre:
                    out_pre[ref] = out_pre[ref] - v
                else:
                    disp[:, ref] -= v
                d = bm.setdefault(allb[ref].key, dict(up=0.0, up_pay=0.0, down=0.0, down_pay=0.0))
                d["down"] += float(v.sum())
                d["down_pay"] += pay
            elif kind == "storage":
                stor[ref] = stor[ref] - v
                store_bm[ref] -= pay
            elif kind == "xtrade":
                vr, nm = ref
                xtrade -= float((v * vr).sum())      # exports sold at the neighbour's price
                ic_adj[nm] = ic_adj.get(nm, np.zeros(H)) - v
                ic_pay -= pay
            elif kind == "h2":
                h2_after = h2_after + v              # electrolysers run more
                ic_pay -= pay
            else:
                disp[:, ref] -= v                    # export bid: less bought back = more exported
                ic_pay -= pay
        # wind and solar: their imbalance is output (before any curtailment NESO bought) minus the
        # day-ahead position; curtailment is a balancing action, settled at their bid
        imb = {}                                      # pid -> (MWh, GBP) of imbalance
        for j, out in out_pre.items():
            disp[:, j] = out
            vol = out_pre0[j] - q_da[:, j]
            imb[allb[j].key] = (float(vol.sum()), float((price * vol).sum()))
        # what storage still owes (or holds) at the end of the year against its day-ahead plan, at the year's
        # mean day-ahead price: energy discharged in balancing and not recovered is bought back
        carry = {}
        pmean = float(np.mean(price_da))
        for tech in stor:
            extra = stor[tech] - stor_da[tech]
            if tech in lam_by:
                # offers and bids at the water value: each hour's extra discharge (charge) gives up (adds) stored energy
                # worth the hour's water value, with round-trip losses split as in the offers
                e = np.sqrt(TECHS[tech].efficiency)
                carry[tech] = float((lam_by[tech] * (np.clip(extra, 0.0, None) / e - np.clip(-extra, 0.0, None) * e)).sum())
                continue
            s_end = float((np.clip(-extra, 0.0, None) * TECHS[tech].efficiency).sum() - np.clip(extra, 0.0, None).sum())
            carry[tech] = -s_end * pmean
        return dict(disp=disp, storage=stor, storage_da=stor_da, price_imbalance=price, imbalance=imbalance,
                    bm=bm, carry=carry, ic_bm_pay=ic_pay, xtrade=xtrade, ic_adj=ic_adj, h2=h2_after,
                    storage_bm=store_bm, vre_imbalance=imb, unserved=np.clip(unresolved, 0.0, None),
                    unresolved=unresolved, uniform=uniform, started=started, forced_up=forced_up,
                    forced_pay=sum(p_ for _, p_ in forced_pay.values()),
                    q_da=q_da, demand_dev=dem_dev)

    # ------------------------------------------------------------ settlement
    def settle(self, year, plants, res):
        price = res["price"]
        anc = res.get("ancillary")
        bal = res.get("balancing")
        bm_paid = imb_paid = 0.0
        ppa_flows = {}
        rt_margin = {}
        pmap = {p.pid: p for p in plants}
        acc = []
        cfd_cost = ro_cost = cm_cost = stability_cost = 0.0
        gen_by_tech, em = {}, 0.0
        gas_burn = 0.0
        for j, b in enumerate(res["blocks"]):
            q = res["disp"][:, j]
            if b.key < 0:
                if b.key > -10:   # import tranches; export buy-back blocks (<= -11) are not generation
                    gen_by_tech["imports"] = gen_by_tech.get("imports", 0) + q.sum()
                continue
            p = pmap[b.key]
            t = TECHS[p.tech]
            e = q.sum()
            if bal is None:
                rev = float((price * q).sum())
            else:      # README item 58: day-ahead position + balancing actions (paid as bid) + imbalance
                rev = float((price * bal["q_da"][:, j]).sum())
                d = bal["bm"].get(p.pid)
                if d is not None:
                    rev += d["up_pay"] - d["down_pay"]
                    bm_paid += d["up_pay"] - d["down_pay"]
                    if p.tech not in VRE_TECHS:   # margin on balancing actions over the energy they cost
                        srmc_p = self.plant_srmc(p, year)
                        rt_margin[p.tech] = rt_margin.get(p.tech, 0.0) + d["up_pay"] - d["down_pay"] \
                            - srmc_p * (d["up"] - d["down"])
                if p.pid in bal["vre_imbalance"]:
                    rev += bal["vre_imbalance"][p.pid][1]
                    imb_paid += bal["vre_imbalance"][p.pid][1]
                idr = bal.get("intraday")
                if idr is not None:   # intraday trades at the intraday price (README item 58)
                    rev = rev - float((price * bal["q_da"][:, j]).sum()) + float((price * idr["q_da"][:, j]).sum())
                    d = idr["bm"].get(p.pid)
                    if d is not None:
                        rev += d["up_pay"] - d["down_pay"]
                    if p.pid in idr["vre_imbalance"]:
                        rev += idr["vre_imbalance"][p.pid][1]
            var = float(np.sum(self.plant_srmc_h(p, year) * q)) + self.start_cost(p.tech, year) * res.get("starts_mw", {}).get(p.pid, 0.0)
            extra = 0.0
            p.energy_mwh_last = float(e)
            if p.ppa_end >= year and p.ppa_buyer:      # PPA (README item 59): a fixed price for the output
                flow = float(((p.ppa_price - price) * q).sum())
                extra += flow
                ppa_flows[p.ppa_buyer] = ppa_flows.get(p.ppa_buyer, 0.0) - flow
            scheme = p.scheme(year)
            if scheme == "cfd":
                paid = q if p.cfd_paid_negative else np.where(price < 0, 0.0, q)   # round 4 on: nothing at negative prices
                diff = float(((p.strike - price) * paid).sum())
                extra += diff
                cfd_cost += diff
            elif scheme == "ro":
                roc = self.policy.ro_value * RO_BANDS.get(p.tech, 1.0) * e
                extra += roc
                ro_cost += roc
            forced = res.get("forced_online", {}).get(p.pid)
            if bal is not None and bal.get("forced_pay", 0.0):
                forced = None         # constrained on in the Balancing Mechanism and paid there (neso_actions)
            if forced is not None:    # kept on for inertia (item 57): NESO makes good the loss at minimum output
                ms = INFLEXIBILITY["min_stable"].get(p.tech, 0.0)
                mw = float((np.clip(self.plant_srmc_h(p, year) - price, 0.0, None) * ms * forced).sum())
                extra += mw
                stability_cost += mw
            if anc is not None and p.pid in anc["revenue"]:     # reserve held on headroom, net of its cost
                extra += anc["revenue"][p.pid] - anc["cost"][p.pid]
            cm = p.cm_payment_price(year) * 1000 * p.mw * t.derating
            cm_cost += cm
            profit = rev + extra + cm - var - fom_kw(p.tech, p.online) * 1000 * p.mw
            acc.append((p, profit, cm))
            gen_by_tech[p.tech] = gen_by_tech.get(p.tech, 0) + e
            if t.fuel is not None:
                fuel_mwh = e / (p.efficiency or t.efficiency)
                em += fuel_mwh * t.co2_t_per_mwh_fuel
                if t.fuel == "gas":
                    gas_burn += fuel_mwh
        batt = dict(arbitrage=0.0, services=0.0, cm=0.0, holding=0.0)   # GBP/MW/yr, battery fleet average
        for tech, net in res["storage"].items():
            sp = [p for p in plants if p.tech == tech]
            tot = sum(p.mw for p in sp)
            net_da = net if bal is None else (bal["intraday"]["storage_da"][tech] if bal.get("intraday")
                                              else bal["storage_da"][tech])    # day-ahead schedule
            rev = float((price * net_da).sum()) - TECHS[tech].vom * float(np.clip(net, 0, None).sum())
            if bal is not None:      # balancing modelled (item 58): its revenue, net of buying back
                bm_t = bal["storage_bm"].get(tech, 0.0) - bal["carry"].get(tech, 0.0)
                if bal.get("intraday"):
                    bm_t += bal["intraday"]["storage_bm"].get(tech, 0.0) - bal["intraday"]["carry"].get(tech, 0.0)
                rev += bm_t
                bm_paid += bal["storage_bm"].get(tech, 0.0)
                if tech == "battery":
                    self.bm_net_battery = bm_t
            if anc is None and bal is None:
                svc = self.battery_services_per_mw(plants) if tech == "battery" else 0.0
            elif bal is None:  # trading pot (batteries) + this year's reserve and response market
                svc = self.battery_trading_per_mw(plants) if tech == "battery" else 0.0
            else:              # balancing replaces the trading pot
                svc = 0.0
            cm_t = anc_rev = anc_cost = 0.0
            for p in sp:
                rev_p = rev * p.mw / tot + svc * p.mw
                if anc is not None:
                    rev_p += anc["revenue"].get(p.pid, 0.0) - anc["cost"].get(p.pid, 0.0)
                    anc_rev += anc["revenue"].get(p.pid, 0.0)
                    anc_cost += anc["cost"].get(p.pid, 0.0)
                cm = p.cm_payment_price(year) * 1000 * p.mw * TECHS[tech].derating
                cm_cost += cm
                cm_t += cm
                acc.append((p, rev_p + cm - fom_kw(tech, p.online) * 1000 * p.mw, cm))
            gen_by_tech[tech] = float(np.clip(net, 0, None).sum())
            if tech == "battery" and tot > 0:
                batt = dict(arbitrage=rev / tot, services=svc + anc_rev / tot, cm=cm_t / tot,
                            holding=anc_cost / tot)
        if bal is not None:      # last year's real-time margin per MW of each technology (investment)
            caps_t = {}
            for p in plants:
                caps_t[p.tech] = caps_t.get(p.tech, 0.0) + p.mw
            self.rt_margin_per_mw = {t: v / caps_t[t] for t, v in rt_margin.items() if caps_t.get(t, 0) > 0}
        for p, profit, cm in acc:
            p.history.append((year, profit))
            p.energy_history.append((year, profit - cm))
            p.loss_years = p.loss_years + 1 if profit < 0 else 0
        return dict(cfd_cost=cfd_cost, ro_cost=ro_cost, cm_cost=cm_cost, stability_cost=stability_cost,
                    bm_paid=bm_paid, imbalance_paid=imb_paid, ppa_flows=ppa_flows, gen=gen_by_tech,
                    emissions_t=em, gas_burn_twh=gas_burn / 1e6, battery=batt)

    def system_cost(self, year, plants, res):
        """Annual system cost (GBP) of the realised market outcome, by component (ukabm.costs)."""
        c = dict.fromkeys(COST_COMPONENTS, 0.0)
        c.update(fixed_costs(plants, year, self.start))
        pmap = {p.pid: p for p in plants}
        for j, b in enumerate(res["blocks"]):
            q = res["disp"][:, j]
            price = np.broadcast_to(b.price if b.value is None else b.value, q.shape)
            if b.key > 0:
                p = pmap[b.key]
                for k, v in variable_cost(p.tech, p.efficiency, float(q.sum()), year, self.fuels, self.policy).items():
                    c[k] += v
                gs = self.gas_shape(year) if TECHS[p.tech].fuel == "gas" else None
                if gs is not None:       # the day's gas price (gas_shape)
                    c["fuel"] += self.fuels.price("gas", year) * float(((gs - 1.0) * q).sum()) / (p.efficiency or TECHS[p.tech].efficiency)
            elif b.key > -10:                                   # import tranche
                c["trade"] += float((price * q).sum())
            else:                                               # export bid: exported = offered - bought back
                c["trade"] -= float((price * (np.broadcast_to(b.avail, q.shape) - q)).sum())
        for pid, mw in res.get("starts_mw", {}).items():      # start costs (README item 57)
            c["fuel"] += self.start_cost(pmap[pid].tech, year) * mw
        for tech, net in res["storage"].items():
            c["fuel"] += TECHS[tech].vom * float(np.clip(net, 0, None).sum())
        bal = res.get("balancing")
        if bal is not None:    # storage's net balancing energy, bought back at the day-ahead price
            c["fuel"] += sum(bal["carry"].values())
            c["trade"] += bal.get("xtrade", 0.0)      # NESO's trades across the explicit links
            if bal.get("intraday"):
                c["fuel"] += sum(bal["intraday"]["carry"].values())
                c["trade"] += bal["intraday"].get("xtrade", 0.0)
        c["unserved"] = float(res["unserved"].sum()) * self.policy.voll
        anc = res.get("ancillary")
        if anc is not None:    # as in the evaluator: holding cost with variable costs, shortfall as unserved
            c["fuel"] += sum(anc["cost"].values())
            c["unserved"] += anc["short_mwh"] * anc["shortfall_cost"]
        c["h2_value"] = -float(np.sum(res["h2"])) * self.h2.wtp()
        return c

    def battery_services_per_mw(self, plants, extra_mw=0.0):
        """Battery revenue (GBP/MW/yr) beyond the hourly day-ahead arbitrage, as firms expect it for the
        battery fleet of *plants* plus *extra_mw* (a candidate project): the intraday/BM trading pot
        (battery_trading_per_mw) plus ancillary services. Ancillary: with the reserve and response
        market (scenario ancillary "market", the default) the fleet's net margin in that market last
        year, shared over the expected fleet; with ancillary "pot" the fixed pot (config.BATTERY_*).
        The fleet is floored at its 2025 size."""
        fleet = max(sum(p.mw for p in plants if p.tech == "battery") + extra_mw, BATTERY_FLEET_FLOOR_MW)
        anc = BATTERY_ANCILLARY_POT if self.ancillary_mode == "pot" else self.ancillary_net_battery
        if self.balancing_on and self.bm_net_battery is not None:   # last year's balancing margin (item 58)
            return (self.bm_net_battery + anc) / fleet
        return self.battery_trading_per_mw(plants, extra_mw) + anc / fleet

    @staticmethod
    def battery_trading_per_mw(plants, extra_mw=0.0):
        """Intraday and Balancing Mechanism trading revenue (GBP/MW/yr) the hourly day-ahead clearing
        does not see: a pot proportional to wind and solar capacity (config.BATTERY_TRADING_PER_MW_VRE),
        shared across the battery fleet of *plants* plus *extra_mw*, floored at its 2025 size."""
        fleet = sum(p.mw for p in plants if p.tech == "battery") + extra_mw
        vre = sum(p.mw for p in plants if p.tech in VRE_TECHS)
        return BATTERY_TRADING_PER_MW_VRE * vre / max(fleet, BATTERY_FLEET_FLOOR_MW)

    # ------------------------------------------------ reserve and response market (README item 56)
    def forecast_reserve(self, s, plants):
        """Hourly reserve for forecast error (config.RESERVE forecast_z; planner.forecast_reserve_coeffs):
        the same linear rule the optimum uses, on this fleet's wind and solar capacity."""
        from .planner import forecast_reserve_coeffs
        if not s or s.get("forecast_z", 0) <= 0:
            return np.zeros(self.H)
        a, b_w, c_s = forecast_reserve_coeffs(s)
        wind = sum(p.mw for p in plants if p.tech in ("wind_onshore", "wind_offshore"))
        solar = sum(p.mw for p in plants if p.tech == "solar")
        day = np.asarray(self.prof.solar_cf.values) > 0
        return a + b_w * wind + c_s * solar * day

    def reserve_settings(self, year=None):
        """NESO's reserve and response requirement for *year* (SystemOperator.reserve_requirement)."""
        return self.operator.reserve_requirement(self.year if year is None else year)

    def _policy(self, plant, kind, **kw):
        """A plant owner's decision for this model year (README items 56-57), asked once per year and
        cached: the market runs many times a year (forecasts) and the strategy is the year's."""
        cache = self.__dict__.setdefault("_policy_cache", {})
        by_tech = kind in ("commitment_policy", "da_position", "bm_policy", "intraday_policy", "exchange_policy")
        key = (self.year, kind, id(plant.owner), plant.tech if by_tech else plant.pid)
        if key not in cache:
            if by_tech:
                cache[key] = getattr(plant.owner, kind)(plant.tech, self.year)
            else:
                cache[key] = plant.owner.reserve_offer(plant, kw["holding_cost"], self.year)
        return cache[key]

    def response_held(self, plants):
        """MW of each storage technology held for frequency response, which the energy market cannot use
        (README item 56). Response is auctioned before the energy market, as NESO's response auctions
        run day-ahead; storage offers its full rating at its holding cost, so the cheapest storage
        holds it, sharing pro rata at equal cost. Empty when the market is off."""
        s = self.reserve_settings() if self.ancillary_mode == "market" else None
        if s is None or s["response_mw"] <= 0:
            return {}
        sto = [p for p in plants if p.tech in s["storage"] and p.mw > 0]
        if not sto:
            return {}
        offer = {p.pid: self._policy(p, "reserve_offer", holding_cost=holding_cost(s, p.tech)) for p in sto}
        _, held, _ = clear_holding(np.array([s["response_mw"]]),
                                   [Block(p.pid, offer[p.pid], p.mw) for p in sto], s["shortfall_cost"])
        out = {}
        for k, p in enumerate(sto):
            out[p.tech] = out.get(p.tech, 0.0) + float(held[0, k])
        return out

    def ancillary_market(self, year, plants, res):
        """Hourly reserve and response holding auctions, cleared after the energy market on the headroom
        it leaves. The requirement is the optimum's (config.RESERVE, README item 9): response on storage,
        reserve on flexible thermal plant and on the storage headroom left after response. Each
        provider offers at its holding cost (config.RESERVE['holding_cost']); the price is the marginal
        offer, or the shortfall cost where the offers run out (uniform price, so a provider earns a
        margin only when a dearer one, or a shortfall, sets the price). Response is held before the
        energy market on storage power ratings (response_held; that capacity does not arbitrage);
        reserve after it, on the headroom left: thermal availability minus output, storage rating minus
        response held minus net discharge. Storage state of charge is not tracked.
        Returns None with scenario ancillary "pot" or no requirement."""
        s = self.reserve_settings() if self.ancillary_mode == "market" else None
        if s is None:
            return None
        H = self.H
        pmap = {p.pid: p for p in plants}
        gen_head, vre = {}, np.zeros(H)
        for j, b in enumerate(res["blocks"]):
            if b.key <= 0 or b.key not in pmap:
                continue
            tech = pmap[b.key].tech
            avail = np.broadcast_to(b.avail, (H,))
            if tech in s["generators"]:
                # committable plant holds reserve only on capacity it has committed (it cannot start in
                # time otherwise); fast plant (OCGT) and the rest on all of it (README items 57-58)
                on = getattr(self, "_online_pid", {}).get(b.key) if self.inflexibility and tech != "ocgt" else None
                cap = avail if on is None else np.minimum(avail, on)
                gen_head[b.key] = np.clip(cap - res["disp"][:, j], 0.0, None)
            elif tech in VRE_TECHS:
                vre = vre + avail
        sto = [p for p in plants if p.tech in s["storage"] and p.mw > 0]
        hc = {pid: holding_cost(s, pmap[pid].tech) for pid in list(gen_head) + [p.pid for p in sto]}
        # each owner offers its plant's headroom (README item 56; rules: at the holding cost, which stays
        # the resource cost whatever the offer)
        bid = {pid: self._policy(pmap[pid], "reserve_offer", holding_cost=c) for pid, c in hc.items()}
        # response, held before the energy market on storage ratings (the same clearing as response_held)
        ids_f = [p.pid for p in sto]
        pf, held_f, short_f = clear_holding(np.full(H, s["response_mw"]),
                                            [Block(p.pid, bid[p.pid], p.mw) for p in sto], s["shortfall_cost"])
        # reserve: thermal headroom, and storage headroom left after response and the energy market.
        # The energy market dispatched each technology's rating minus response held, pro rata by plant.
        left = {}
        for tech in s["storage"]:
            sp = [(k, p) for k, p in enumerate(sto) if p.tech == tech]
            tot = sum(p.mw for _, p in sp)
            net = res["storage"].get(tech, np.zeros(H))
            for k, p in sp:   # discharging uses headroom; charging can stop, which adds to it
                left[p.pid] = np.clip(p.mw - held_f[:, k] - net * p.mw / tot, 0.0, None)
        head_r = {**gen_head, **left}
        ids_r = list(head_r)
        load = res["base"] + res["heat"] + res["ev"]
        req_r = s["vre_share"] * vre + s["load_share"] * load + self.forecast_reserve(s, plants)
        pr, held_r, short_r = clear_holding(req_r, [Block(i, bid[i], head_r[i]) for i in ids_r],
                                            s["shortfall_cost"])
        revenue = {i: 0.0 for i in ids_r}
        cost = {i: 0.0 for i in ids_r}
        held_tech = {}
        for price, held, ids in ((pf, held_f, ids_f), (pr, held_r, ids_r)):
            for k, i in enumerate(ids):
                mwh = float(held[:, k].sum())
                revenue[i] += float(price @ held[:, k])
                cost[i] += hc[i] * mwh
                held_tech[pmap[i].tech] = held_tech.get(pmap[i].tech, 0.0) + mwh
        return dict(price_response=pf, price_reserve=pr, short_response=short_f, short_reserve=short_r,
                    short_mwh=float(short_f.sum() + short_r.sum()), shortfall_cost=s["shortfall_cost"],
                    requirement_reserve=req_r, revenue=revenue, cost=cost, held_mwh_by_tech=held_tech)

    def neso_basis_ci(self, gen, st):
        """Carbon intensity (g/kWh) on NESO's accounting basis: NESO factors for CCGT/OCGT/biomass/
        imports, model direct emissions for gas_ccs, zero otherwise. Denominator = generation incl.
        imports and storage discharge, as in NESO's historic generation mix."""
        g = sum(NESO_CI_FACTORS.get(k, 0.0) * v for k, v in gen.items())   # MWh * g/kWh = kg
        ccs = gen.get("gas_ccs", 0.0)
        g += ccs / TECHS["gas_ccs"].efficiency * TECHS["gas_ccs"].co2_t_per_mwh_fuel * 1e3
        return g / max(sum(gen.values()), 1)

    # ------------------------------------------------------------- forecasts
    def forecast(self, target_year, extra=()):
        plants = [p for p in self.plants if p.active(target_year)] + list(extra)
        return self.run_market(target_year, plants, expected=True)["price"]

    # ------------------------------------------------------- observations (roadmap item 34)
    def _market_info(self, genco):
        """Public information and tools for *genco*, cached while the public state is unchanged."""
        cfd = getattr(self, "last_cfd", {}) or {}
        key = (id(genco), id(self.rng), self.year, id(self.last_price), self.cm_clearing, tuple(sorted(cfd.items())))
        cache = genco.__dict__.setdefault("_market_cache", {})
        if cache.get("key") != key:
            last = None
            if self.last_price is not None:
                last = np.asarray(self.last_price).view()
                last.flags.writeable = False
            cache["key"], cache["info"] = key, MarketInfo(
                year=self.year, policy=self.policy, banned_techs=tuple(self.scenario.get("banned_techs", [])),
                last_price=last, cm_clearing=self.cm_clearing, cfd_clearing=dict(cfd), rng=self.rng,
                capacity_factor=lambda tech: self.capacity_factor(tech),
                cf_profile=lambda tech: self.cf_profile(tech),
                expected_margin=lambda tech, price, **kw: self.expected_margin_per_mw(tech, price, genco, **kw),
                forecast_horizons=lambda: self.forecast_horizons())
        return cache["info"]

    def observation(self, genco, kind, **fields):
        """What *genco* may know for a decision of *kind* (ukabm.observations.Observation)."""
        left = getattr(genco, "budget_left", genco.budget)
        traits = Traits(genco.name, genco.wacc, genco.expectation, genco.markup, genco.risk_aversion,
                        genco.budget, left, tuple(genco.tech_preference), genco.hurdle, genco.merchant_uplift)
        own = ()
        if kind in ("merchant_investment", "cfd_bid", "cm_bid"):
            own = tuple(PlantView.of(p) for p in self.plants
                        if p.owner is genco and p.retire >= self.year)
        if kind == "merchant_investment":
            banned = self.scenario.get("banned_techs", [])
            # options: what the firm may build, can afford, and can still get built for its online year
            # (the build-rate limit less what is already due then: public, like a connection queue)
            fields["options"] = tuple(
                t for t in genco.tech_preference
                if TECHS[t].investable and t not in banned and t != "nuclear"
                and capex_kw(t, self.year + TECHS[t].lead_time) * 1000 * TECHS[t].chunk_mw <= left
                and self.build_room(t, self.year + TECHS[t].lead_time) >= TECHS[t].chunk_mw)
        return Observation(kind=kind, traits=traits, market=self._market_info(genco), own=own, **fields)

    def forecast_horizons(self, offsets=(8, 13)):
        """Long-horizon price forecasts for investment decisions, cached per model year. Fleet: the
        pipeline at t+3 held, plus wind and solar growing at their recent build rate (cannibalisation),
        plus peaking capacity that keeps the de-rated margin at the CM target (investors expect the system
        to stay adequate). Fuel, carbon and demand are those of the horizon year."""
        key = (self.year, offsets, self._pid)          # refreshed after every new plant
        cache = getattr(self, "_horizon_cache", None)
        if cache is not None and cache[0] == key:
            return cache[1]
        y0 = self.year + 3
        margin = self.policy.cm_reliability_margin if self.policy.cm_enabled else 0.0
        out = {}
        for off in offsets:
            h = self.year + off
            base = [p for p in self.plants if p.active(h)]     # committed plant online at h, retirements out
            extra = []
            for tech in sorted(VRE_TECHS):
                now = sum(p.mw for p in self.plants if p.tech == tech and p.active(y0))
                before = sum(p.mw for p in self.plants if p.tech == tech and p.active(y0 - 5))
                add = max(now - before, 0.0) / 5 * (h - y0)
                if add > 0:
                    extra.append(Plant(-1 - len(extra), self.gencos[0], tech, "GB", add, h, h + 50,
                                       support="cfd", cfd_end=h + 50))
            b, heat, ev, _ = self.demand(h)
            peak = float((b + heat + ev).max())
            _, _, ic_cap, _ = self.interconnector_blocks(h)
            firm = sum(p.mw * TECHS[p.tech].derating for p in base + extra) + 0.45 * ic_cap
            short = peak * (1 + margin) - firm     # energy-only market: firm capacity just meets peak
            if short > 0:
                extra.append(Plant(-1 - len(extra), self.gencos[0], "ocgt", "GB", short / TECHS["ocgt"].derating,
                                   self.year, h + 50))
            out[h] = self.run_market(h, base + extra, expected=True)["price"]
        self._horizon_cache = (key, out)
        return out

    def expected_margin_per_mw(self, tech, price, agent, include_cm=True, fleet_year=None, extra_mw=None,
                               price_year=None, vre_haircut=0.15):
        """Expected annual margin per MW on the hourly *price* series for *price_year* (default t+3, the
        year of the model's investment forecast): fuel and carbon costs are taken in that same year, with
        the agent's carbon belief. *fleet_year*: year whose (pipeline) battery fleet shares the battery
        service pots; default = first operating year (CM new build passes its delivery year).
        *extra_mw*: new battery MW added to that fleet (default: the candidate chunk itself).
        *vre_haircut*: discount on wind and solar capture value standing in for cannibalisation over the
        asset's life when only one forecast year is used (0 when the forecasts already include it)."""
        t = TECHS[tech]
        yr = self.year + t.lead_time                    # first operating year
        py = self.year + 3 if price_year is None else price_year
        if tech in STORAGE_TECHS:
            net = storage_arbitrage(price, 1.0, STORAGE_TECHS[tech], t.efficiency)
            m = float((price * net).sum()) - t.vom * np.clip(net, 0, None).sum()
            if tech == "battery":   # services at the fleet expected when the project comes online
                fy = fleet_year or yr
                extra = t.chunk_mw if extra_mw is None else extra_mw
                m += self.battery_services_per_mw([p for p in self.plants if p.active(fy)], extra)
        elif tech in VRE_TECHS:
            m = float((price * self.cf_profile(tech)).sum()) * (1 - vre_haircut)
        else:
            srmc = self.srmc(tech, py, agent.expected_carbon(py))
            m = float(np.clip(price - srmc, 0, None).sum()) * t.availability
            # what the technology earned per MW in balancing last year (adaptive; the expected market
            # has no forecast error, so the real-time value of flexibility comes from experience)
            m += getattr(self, "rt_margin_per_mw", {}).get(tech, 0.0)
        if include_cm and self.policy.cm_enabled and tech not in VRE_TECHS:
            m += self.cm_clearing * 1000 * t.derating
        return m

    # ----------------------------------------------------------- policy auctions
    def cfd_round(self, year, price_fc):
        """CfD allocation round. The government (ukabm.institutions) sets each technology pot's volume
        limit, administrative strike price and GBP budget; bids clear pay-as-clear per pot within them."""
        self.cfd_last = dict(awarded_mw=0.0, budget_gbp=np.nan)
        if not self.policy.cfd_enabled:
            return []
        pots = self.government.round_settings(year, price_fc)
        for tech, pot in pots.items():           # no more than can be built for the delivery year
            pot.max_mw = min(pot.max_mw, self.build_room(tech, year + TECHS[tech].lead_time))
        bids, over_cap = [], {}
        for g in self.gencos:
            for tech in CFD_TECHS:
                if tech in self.scenario.get("banned_techs", []) or tech not in g.tech_preference:
                    continue
                for _ in range(2):
                    s = g.cfd_bid(tech, price_fc)
                    if s is None:                       # the firm abstains
                        continue
                    cap = pots[tech].cap if tech in pots else self.policy.cfd_admin_strike_cap[tech]
                    if s <= cap:
                        bids.append((s, g, tech))
                    elif tech in pots:
                        over_cap[tech] = over_cap.get(tech, 0) + 1
        bids.sort(key=lambda x: x[0])
        won, mw = [], {k: 0.0 for k in pots}
        for s, g, tech in bids:   # technology pots (AR-style ring-fenced)
            pot = pots.get(tech)
            if pot is None or mw[tech] >= pot.max_mw:
                continue
            chunk = TECHS[tech].chunk_mw
            # pay-as-clear: with this bid as the clearing strike, all accepted MW are paid it
            if pot.budget_gbp is not None and (mw[tech] + chunk) * pot.support_per_mw(s) > pot.budget_gbp + 1e-6:
                continue
            won.append((s, g, tech))
            mw[tech] += chunk
        clearing = {}
        for s, g, tech in won:
            clearing[tech] = max(clearing.get(tech, 0), s)
        built = []
        for s, g, tech in won:
            t = TECHS[tech]
            zone = self.choose_zone(tech)
            on = year + t.lead_time
            built.append(self.new_plant(g, tech, zone, t.chunk_mw, on, support="cfd",
                                        strike=clearing[tech], cfd_end=on + 19, route="cfd"))
        self.last_cfd = clearing
        result = {tech: dict(max_mw=pot.max_mw, accepted_mw=mw[tech], over_cap=over_cap.get(tech, 0),
                             clearing=clearing.get(tech), cap=pot.cap, budget_gbp=pot.budget_gbp)
                  for tech, pot in pots.items()}
        self.government.observe(year, result)
        for tech, r in result.items():
            self.auction_log.append(dict(year=year, auction="cfd", tech=tech, delivery=year + TECHS[tech].lead_time,
                                         limit_mw=r["max_mw"], accepted_mw=r["accepted_mw"], clearing=r["clearing"],
                                         cap=r["cap"], budget_gbp=r["budget_gbp"], new_mw=r["accepted_mw"],
                                         bids_over_cap=r["over_cap"]))
        budgets = [pot.budget_gbp for pot in pots.values() if pot.budget_gbp is not None]
        self.cfd_last = dict(awarded_mw=sum(mw.values()), budget_gbp=sum(budgets) if budgets else np.nan)
        return built

    def bsuos(self, res, st, constraint_cost_bn):
        """NESO's costs in the year (GBP), recovered from GB demand as BSUoS (README item 58): reserve and
        response payments (item 56), payments to plant kept on for inertia (item 57), net balancing spend
        (accepted actions, payments to wind and solar for their imbalance, the coupled links, less what
        demand pays for its own forecast error at the imbalance price) and constraint costs (the network
        stage; the last year it ran)."""
        cost = float(constraint_cost_bn) * 1e9 + st.get("stability_cost", 0.0)
        anc = res.get("ancillary")
        if anc is not None:
            cost += sum(anc["revenue"].values())
        bal = res.get("balancing")
        if bal is not None:
            cost += st.get("bm_paid", 0.0) + st.get("imbalance_paid", 0.0) + bal.get("ic_bm_pay", 0.0)
            cost -= float((bal["price_imbalance"] * bal["demand_dev"]).sum())
        return cost

    # ------------------------------------------------- suppliers, forwards and PPAs (README item 59)
    def _ensure_suppliers(self):
        if not self.suppliers:
            logic = self.scenario.get("supplier_logic", "rules")
            self.suppliers = [Supplier(self, s["name"], s["share"], s["risk_aversion"], decider=logic)
                              for s in SUPPLIERS]

    def _supplier_policy(self, s, year, kind="hedge_policy"):
        cache = self.__dict__.setdefault("_policy_cache", {})
        key = (year, kind, id(s))
        if key not in cache:
            cache[key] = getattr(s, kind)(year)
        return cache[key]

    def supplier_long_mw(self, year):
        """Self-dispatch stage 3 (docs/self_dispatch.md): MW by which suppliers together buy more day-ahead than
        their forecast demand (each supplier's supply_policy; 0 with scenario ``supplier_long_bias`` false)."""
        if not self.scenario.get("supplier_long_bias", True):
            return 0.0
        self._ensure_suppliers()
        return float(sum(float(self._supplier_policy(s, year, "supply_policy")["long_mw"]) for s in self.suppliers))

    def ppa_terms(self, year):
        """The PPA market this year: (discount, MWh a year still wanted, buyer). Each supplier wants PPAs up
        to its ppa_share of its demand, less what it holds; a seller takes the lowest discount asked by a
        supplier with room. None if no supplier wants more."""
        self._ensure_suppliers()
        dem = float(self.demand(year)[0].sum())
        held = {}
        for p in self.plants:
            if p.ppa_end >= year and p.ppa_buyer:
                held[p.ppa_buyer] = held.get(p.ppa_buyer, 0.0) + p.mw * self.capacity_factor(p.tech) * self.H
        asks = []
        for s in self.suppliers:
            pol = self._supplier_policy(s, year)
            room = float(pol["ppa_share"]) * s.share * dem - held.get(s.name, 0.0)
            if room > 0:
                asks.append((float(pol["ppa_discount"]), room, s.name))
        if not asks:
            return None
        return min(asks)

    def sign_ppa(self, g, tech, mw, y, price_fc, terms):
        """A new wind or solar plant on a PPA with the supplier of *terms*: a fixed price per MWh of output,
        the t+3 capture price less the supplier's discount, for HEDGING["ppa_years"] from online."""
        t = TECHS[tech]
        cf = self.cf_profile(tech, y + t.lead_time)
        capture = float((price_fc * cf).sum() / max(cf.sum(), 1e-9)) if cf is not None else float(np.mean(price_fc))
        disc, _, buyer = terms
        on = y + t.lead_time
        return self.new_plant(g, tech, self.choose_zone(tech), mw, on, route="ppa",
                              ppa_price=capture * (1 - disc), ppa_buyer=buyer, ppa_end=on + HEDGING["ppa_years"] - 1)

    def forward_trade(self, y):
        """At the end of year *y*, the year-ahead baseload forward for y + 1: suppliers buy forward_share of
        their expected demand, GenCos sell sell_share of their expected unsupported output (last year's),
        the price is the expected day-ahead average x (1 + slope x imbalance), the volume the smaller side,
        shared pro rata. Recorded in forward_book for settlement in y + 1.

        Vertical integration (docs/self_dispatch.md stage 3; scenario ``vertical_integration``): the forward
        hedge of an integrated group's supply book (config.INTEGRATED_SUPPLY) is met first from the group's
        own expected unsupported output, at the expected price (no premium) and off the market (internal_book).
        The supplier buys only the rest on the market, and the group's generator sells there only what its
        sell_share leaves beyond the internal hedge. Hedges are financial: dispatch does not change."""
        self._ensure_suppliers()
        dy = y + 1
        expected = float(np.mean(self.forecast(dy)))
        dem_mw = float(np.mean(self.demand(dy)[0]))
        pol = {s.name: self._supplier_policy(s, y) for s in self.suppliers}
        buy = {s.name: float(pol[s.name]["forward_share"]) * s.share * dem_mw for s in self.suppliers}
        sell, out_of = {}, {}
        for g in self.gencos:
            # plant exposed to the wholesale price: merchant and RO plant (a CfD already hedges its plant)
            out = sum(p.energy_mwh_last for p in self.plants if p.owner is g and p.scheme(dy) != "cfd"
                      and not (p.ppa_end >= dy and p.ppa_buyer)
                      and p.retire >= dy and getattr(p, "energy_mwh_last", 0.0)) / self.H
            if out > 0:
                sell[g.name] = float(g.forward_policy(y)["sell_share"]) * out
                out_of[g.name] = out
        internal = []
        if self.scenario.get("vertical_integration", True):
            by_name = {s.name: s for s in self.suppliers}
            for gname, (sname, book_share) in INTEGRATED_SUPPLY.items():
                if gname not in out_of or sname not in by_name:
                    continue
                share_in = float(self._supplier_policy(by_name[sname], y, "supply_policy")["internal_share"])
                want = share_in * float(pol[sname]["forward_share"]) * book_share * dem_mw
                x = min(want, out_of[gname], buy[sname])
                if x <= 0:
                    continue
                buy[sname] -= x
                sell[gname] = max(sell[gname] - x, 0.0)
                internal += [(sname, x, expected), (gname, -x, expected)]
        self.internal_book[dy] = internal
        internal_mw = sum(v for _, v, _ in internal if v > 0)
        D, S = sum(buy.values()), sum(sell.values())
        if D <= 0 or S <= 0:
            if not internal:
                return None
            self.forward_book[dy] = []
            return dict(price=expected, expected=expected, mw=0.0, demand_mw=D, supply_mw=S, internal_mw=internal_mw)
        F = expected * (1 + HEDGING["forward_premium_slope"] * (D - S) / max(D, S))
        V = min(D, S)
        book = [(n, v * V / D, F) for n, v in buy.items()] + [(n, -v * V / S, F) for n, v in sell.items()]
        self.forward_book[dy] = book
        return dict(price=F, expected=expected, mw=V, demand_mw=D, supply_mw=S, internal_mw=internal_mw)

    def settle_hedges(self, y, price):
        """Forwards for *y* and this year's PPA flows, settled against the realised day-ahead price (both are
        financial). Returns {party: GBP}: buyers of a forward gain (average price - F) x MWh, sellers the
        reverse; a PPA buyer pays (PPA price - price) on the plant's output (the generator's side is in
        settle())."""
        pnl = {}
        avg = float(np.mean(price))
        for party, mw, F in self.forward_book.get(y, []) + self.internal_book.get(y, []):
            pnl[party] = pnl.get(party, 0.0) + mw * self.H * (avg - F)
        return pnl

    def _trader_profits(self, year, res):
        """Realised profit of each interconnector trader (README item 61): the day-ahead spread on its
        nominated flows less the cost of trading (IC_SPREAD); fed to its decision maker."""
        nom = res.get("ic_nominations") or {}
        price = res["price"]
        names = sorted(self.data.interconnector_mw_by_market(year))
        imp_blocks = {b.key: b for b in res["blocks"] if -10 < b.key < 0}
        out = {}
        for k, name in enumerate(names):
            if name not in nom or (-1 - k) not in imp_blocks:
                continue
            fp = np.broadcast_to(imp_blocks[-1 - k].value, price.shape) - IC_SPREAD
            f_imp, f_exp = nom[name]
            pr = float((f_imp * (price - fp - IC_SPREAD)).sum() + (f_exp * (fp - price - IC_SPREAD)).sum())
            out[name] = pr
            tr = self.traders[name]
            tr.profit_history.append((year, pr))
            tr.decider.learn(Outcome(year=year, profit=pr, by_plant={}))
        return out

    def _learn(self, year, plants):
        """Give each firm's decision maker its realised profit this year (the reward for learning agents)."""
        for g in self.gencos:
            by_plant = {p.pid: p.history[-1][1] for p in plants
                        if p.owner is g and p.history and p.history[-1][0] == year}
            g.decider.learn(Outcome(year=year, profit=float(sum(by_plant.values())), by_plant=by_plant))

    CLOSABLE = ("ccgt", "ocgt", "biomass", "battery", "gas_ccs", "h2_turbine")

    def closures(self, y, plants):
        """Plant that close at the end of year *y*. A plant comes up for closure after two loss-making years
        without a Capacity Market agreement in the next four; its owner then decides (``closure``) on its expected
        gross margin over the coming years against its fixed costs. Scenario "closure_logic": "forward" (default)
        or "losses" (the earlier rule: every plant that came up closes).

        Forward: the margin is the mean over the forecasts for y+1 and y+3, with the plant already closing
        out of the fleet. Owners decide in turn, worst expected margin first, and the forecasts are run again
        after each CLOSURE_BATCH_MW of closures, so each owner sees the closures announced before it (as merchant
        investment re-forecasts after each project): many plant with the same losses do not all leave at once
        when the market they would leave is short. Returns the MW closed."""
        cands = [p for p in plants if p.tech in self.CLOSABLE and p.loss_years >= 2 and p.retire > y
                 and not any(p.cm_held(z) for z in range(y + 1, y + 5))]
        if not cands:
            return 0.0
        if self.scenario.get("closure_logic", "forward") == "losses":
            for p in cands:
                p.retire = y
            return float(sum(p.mw for p in cands))
        batch = float(self.scenario.get("closure_batch_mw", self.CLOSURE_BATCH_MW))
        closed = 0.0
        self.__dict__.setdefault("closure_log", [])
        while cands:
            fc = {k: self.forecast(k) for k in (y + 1, y + 3)}
            m = {p.pid: float(np.mean([self.going_forward_margin_kw(p, fc[k], k) for k in fc])) for p in cands}
            cands.sort(key=lambda p: m[p.pid] - fom_kw(p.tech, p.online))
            this, stay = 0.0, []
            for p in cands:
                if this < batch and p.owner.closure(p, m[p.pid], y):
                    p.retire = y
                    this += p.mw
                    self.closure_log.append(dict(year=y, pid=p.pid, tech=p.tech, mw=p.mw, margin_kw=m[p.pid],
                                                 fom_kw=fom_kw(p.tech, p.online)))
                else:
                    stay.append(p)
            closed += this
            if this == 0.0 or len(stay) == len(cands):
                break
            # owners decided after the batch limit wait for the next forecast
            cands = [p for p in stay]
        return closed

    CLOSURE_BATCH_MW = 2000.0

    def going_forward_margin_kw(self, p, price, year):
        """Expected gross margin of existing plant *p* in *year* on the hourly *price* forecast, GBP/kW/yr, before
        fixed costs and excluding Capacity Market payments: energy (storage: arbitrage and services), plus what its
        technology earned in balancing last year, plus Renewables Obligation certificates where it holds them."""
        t = TECHS[p.tech]
        if p.tech in STORAGE_TECHS:
            return self.expected_margin_per_mw(p.tech, price, p.owner, include_cm=False, fleet_year=year,
                                               extra_mw=0.0) / 1000
        srmc = self.plant_srmc(p, year)
        if p.scheme(year) == "ro":
            srmc = srmc - self.policy.ro_value * RO_BANDS.get(p.tech, 1.0)
        avail = p.availability if p.availability is not None else t.availability
        m = float(np.clip(np.asarray(price) - srmc, 0, None).sum()) * avail
        m += getattr(self, "rt_margin_per_mw", {}).get(p.tech, 0.0)
        return m / 1000

    def existing_gross_margin_kw(self, p, price_fc):
        """Expected annual gross margin (before FOM, excluding CM payments) of an existing plant, GBP/kW:
        the mean of its last two years, or, without history, its margin on the price forecast."""
        t = TECHS[p.tech]
        fom = fom_kw(p.tech, p.online)
        if p.energy_history:
            net = float(np.mean([h for _, h in p.energy_history[-2:]]))
            return net / (p.mw * 1000) + fom
        if price_fc is None:
            return fom
        if p.tech in STORAGE_TECHS:
            return self.expected_margin_per_mw(p.tech, price_fc, p.owner, include_cm=False) / 1000
        srmc = self.plant_srmc(p, self.year + 3)
        avail = p.availability if p.availability is not None else t.availability
        return float(np.clip(price_fc - srmc, 0, None).sum()) * avail / 1000

    def cm_auction(self, year, price_fc=None, ahead=4):
        """T-4 (ahead=4) or T-1 (ahead=1) Capacity Market auction. The system operator
        (ukabm.institutions.SystemOperator) sets the target; plant still paid by a CfD or the RO in the
        delivery year is outside the CM but counts towards security of supply.

        Clearing: offers are taken in price order up to the quantity the demand curve buys at their
        price, so the clearing price is where supply crosses the curve. Existing plant is divisible:
        offers tied at the clearing price share what is left pro rata (GB's auction takes whole units
        and settles ties by rule; pro rata is the neutral equivalent here). New-build blocks are taken
        whole or not at all. Every accepted offer is paid the clearing price."""
        if not self.policy.cm_enabled:
            return []
        dy = year + ahead
        target, peak = self.operator.cm_target(year, dy, ahead)
        offers = []   # (price, derated_mw, plant or (genco, tech))
        if ahead == 4:
            _, _, ic_cap, _ = self.interconnector_blocks(dy)
            offers.append((0.0, 0.45 * ic_cap, None))
        for p in self.plants:
            if p.active(dy) and not p.supported(dy):
                if p.tech in VRE_TECHS:
                    continue
                free = 1.0 - p.cm_share(dy)            # the part without an agreement covering dy
                if free <= 1e-9:
                    continue
                t = TECHS[p.tech]
                bid = p.owner.cm_bid(p, self.existing_gross_margin_kw(p, price_fc), new=False)
                offers.append((min(bid, self.policy.cm_price_cap), p.mw * t.derating * free, p))
        # new-build bids are priced on the investment forecast (t+3, known fuel and carbon paths) when
        # given, not on the latest outturn year, which mis-prices plant delivered 4 years later after a
        # fuel-price spike
        if price_fc is None:
            price_fc = self.last_price if self.last_price is not None else np.full(self.H, 60.0)
        n_chunks = self.scenario.get("cm_new_chunks", 4)   # up to 4 projects per GenCo and technology
        batt = []
        for g in self.gencos:
            for tech in ("ocgt", "battery", "ccgt", "h2_turbine", "gas_ccs"):
                if (tech in self.scenario.get("banned_techs", []) or TECHS[tech].lead_time > ahead
                        or tech not in g.tech_preference):
                    continue
                if tech == "battery":
                    batt += [(g, k) for k in range(n_chunks)]
                    continue
                t = TECHS[tech]
                m = self.expected_margin_per_mw(tech, price_fc, g, include_cm=False, fleet_year=dy) / 1000
                bid = g.cm_bid(tech, m, new=True)
                if bid <= self.policy.cm_price_cap:
                    for k in range(n_chunks):
                        offers.append((bid * (1 + 0.03 * k), t.chunk_mw * t.derating, (g, tech)))
        offers += self._cm_battery_supply(batt, price_fc, dy)
        offers.sort(key=lambda x: x[0])
        room = {}                                 # new build within the build-rate limit, cheapest first
        kept = []
        for o in offers:
            if isinstance(o[2], tuple):
                tech = o[2][1]
                left = room.setdefault(tech, self.build_room(tech, dy))
                if left < TECHS[tech].chunk_mw:
                    continue
                room[tech] = left - TECHS[tech].chunk_mw
            kept.append(o)
        offers = kept
        if ahead == 1 and target <= 0:          # nothing missing: no T-1 auction
            return []
        lo, hi, cap = target - 1500, target + 1500, self.policy.cm_price_cap

        def demand_price(q):  # linear sloping demand curve (PyPSA-GB parameters style)
            return float(np.clip(cap * (hi - q) / (hi - lo), 0, cap))
        def demanded(pr):     # MW the curve buys at price pr
            return hi - pr * (hi - lo) / cap
        q, clearing, accepted, i = 0.0, None, [], 0      # accepted: (who, share of the offer taken)
        while i < len(offers):
            pr = offers[i][0]
            j = i
            while j < len(offers) and offers[j][0] - pr < 1e-9:       # offers tied at this price
                j += 1
            room = demanded(pr) - q
            if room <= 1e-6:                    # the curve crosses between two offers
                clearing = demand_price(q)
                break
            tied = offers[i:j]
            total = sum(mw for _, mw, _ in tied)
            if total <= room + 1e-6:            # all of them fit under the curve
                accepted += [(who, 1.0) for _, _, who in tied]
                q += total
                i = j
                continue
            # the curve crosses within this price: existing plant shares the room pro rata, then
            # new-build blocks are taken whole while they fit
            existing_mw = sum(mw for _, mw, who in tied if not isinstance(who, tuple))
            share = min(room / existing_mw, 1.0) if existing_mw > 0 else 0.0
            accepted += [(who, share) for _, _, who in tied if not isinstance(who, tuple)]
            q += share * existing_mw
            for _, mw, who in tied:
                if isinstance(who, tuple) and q + mw <= demanded(pr) + 1e-6:
                    accepted.append((who, 1.0))
                    q += mw
            clearing = pr
            break
        if clearing is None:                    # every offer accepted: the price is the curve's
            clearing = demand_price(q)
        clearing = float(np.clip(clearing, 0, cap))
        new, batt_svc = [], None
        for who, share in accepted:
            if isinstance(who, Plant):          # one-year agreement for the share taken
                who.cm_award(dy, clearing, share * (1.0 - who.cm_share(dy)))
            elif isinstance(who, tuple):
                g, tech = who[:2]
                if tech == "battery":
                    batt_svc = who[2]      # expected services of the marginal accepted battery chunk
                new.append(self.new_plant(g, tech, self.choose_zone(tech), TECHS[tech].chunk_mw, dy,
                                          cm_price=clearing, cm_start=dy, cm_end=dy + 14, route="cm"))
        self.cm_log = getattr(self, "cm_log", [])
        self.cm_log.append(dict(year=dy, clearing=clearing, procured_mw=q, target_mw=target, peak=peak, n_offers=len(offers), offered=sum(o[1] for o in offers), ahead=ahead))
        name = f"cm_t{ahead}"
        self.auction_log.append(dict(year=year, auction=name, tech="all", delivery=dy, limit_mw=target,
                                     accepted_mw=q, clearing=clearing, cap=cap, budget_gbp=np.nan,
                                     new_mw=sum(p.mw for p in new), bids_over_cap=0))
        for tech in sorted({p.tech for p in new}):
            self.auction_log.append(dict(year=year, auction=name, tech=tech, delivery=dy, limit_mw=np.nan,
                                         accepted_mw=sum(p.mw * TECHS[tech].derating for p in new if p.tech == tech),
                                         clearing=clearing, cap=cap, budget_gbp=np.nan,
                                         new_mw=sum(p.mw for p in new if p.tech == tech), bids_over_cap=0))
        if ahead != 4:
            return new
        self.cm_clearing = clearing
        self.cm_last = dict(year=dy, clearing=clearing, procured_mw=q, target_mw=target, new_mw=sum(p.mw for p in new),
                            battery_new_mw=sum(p.mw for p in new if p.tech == "battery"),
                            battery_marginal_services=batt_svc)
        return new

    def _cm_battery_supply(self, candidates, price_fc, dy):
        """New-build battery CM offers as a stepwise supply curve. Batteries share the service pots, so
        each chunk's expected services revenue counts all battery MW ranked ahead of it in this auction
        plus itself (chunks are added cheapest bid first; bids rise as the expected fleet grows).
        Accepted chunks are a prefix of this curve, so the marginal accepted chunk expects exactly the
        per-MW services the delivery-year fleet will share. *candidates*: (GenCo, project index k)."""
        if not candidates:
            return []
        t = TECHS["battery"]
        fleet = [p for p in self.plants if p.active(dy)]
        g0 = candidates[0][0]
        arb = (self.expected_margin_per_mw("battery", price_fc, g0, include_cm=False, fleet_year=dy, extra_mw=0.0)
               - self.battery_services_per_mw(fleet))      # GenCo-independent arbitrage margin, GBP/MW/yr
        out, cum, left = [], 0.0, list(candidates)
        while left:
            svc = self.battery_services_per_mw(fleet, cum + t.chunk_mw)
            bids = [g.cm_bid("battery", (arb + svc) / 1000, new=True) * (1 + 0.03 * k) for g, k in left]
            i = int(np.argmin(bids))
            if bids[i] > self.policy.cm_price_cap:
                break
            g, _ = left.pop(i)
            out.append((bids[i], t.chunk_mw * t.derating, (g, "battery", svc)))
            cum += t.chunk_mw
        return out

    def choose_zone(self, tech):
        """Locational choice by resource share (PyPSA-GB DUKES split). GB keeps national wholesale
        pricing (REMA decision, July 2025), so by default generators see no zonal price signal.
        Sensitivity `locational_signal=True` (zonal pricing): share x zonal price / mean, clipped to
        [0.2, 2], with zonal prices from the last network-stage redispatch."""
        share = self.data.zone_share(tech).copy()
        zp = self.network_results.get("zonal_price") if self.network_results else None
        if zp is not None and self.scenario.get("locational_signal", False):
            rel = (zp.reindex(share.index).fillna(zp.mean()) / max(zp.mean(), 1.0)).clip(0.2, 2.0)
            share = share * rel
        share = share.clip(lower=0) + 1e-9
        return self.rng.choice(share.index, p=(share / share.sum()).values)

    # ------------------------------------------------------------ main step
    def warm_constraint_outlook(self, y, plants):
        """Firms' first outlook of constraint acceptance (bm_single_offer): a pass of the year's market and network
        stage before the year is run, when no earlier network stage exists (the first year of a run). Its results
        are discarded except the outlook."""
        with self.realised():
            res0 = self.run_market(y, plants)
            self.network_stage(y, plants, res0)

    def step(self):
        y = self.year
        plants = self.active(y)
        n_before = len(self.plants)
        if (self.scenario.get("bm_single_offer", True) and self.policy.bm_offer_regime == "best_response"
                and self.balancing_on and self.network_every and (y - self.start) % self.network_every == 0
                and self.scenario.get("constraint_offers", "equilibrium") == "equilibrium"
                and getattr(self, "_constraint_outlook", None) is None):
            self.warm_constraint_outlook(y, plants)
        with self.realised():          # README item 35: this year's prices as drawn
            res = self.run_market(y, plants)
            res["ancillary"] = self.ancillary_market(y, plants, res)
            st = self.settle(y, plants, res)
            trader_profit = self._trader_profits(y, res)
            hedge = self.settle_hedges(y, res["price"])
        anc = res["ancillary"]
        if anc is not None:
            self.ancillary_net_battery = sum(anc["revenue"][p.pid] - anc["cost"][p.pid]
                                             for p in plants if p.tech == "battery" and p.pid in anc["revenue"])
        self._learn(y, plants)
        with self.realised():
            sc = self.system_cost(y, plants, res)
        price = res["price"]
        self.last_price = price
        dem_d = res["demand_domestic"]
        dem = dem_d.sum()
        # policy cost pass-through to consumers (GBP/MWh): CfD/RO/CM are recovered from GB supplier
        # volumes only, not from interconnector exports
        self.levy = (st["cfd_cost"] + st["ro_cost"] + st["cm_cost"]) / dem
        # network stage
        net = {}
        if self.network_every and (y - self.start) % self.network_every == 0:
            with self.realised():
                net = self.network_stage(y, plants, res)
        constraint_cost = net.get("constraint_cost_bn", np.nan)
        if np.isfinite(constraint_cost):
            self.last_constraint_cost_bn = constraint_cost
        bsuos = self.bsuos(res, st, getattr(self, "last_constraint_cost_bn", 0.0)) / dem
        # multi-energy feedbacks
        twavg = float((price * dem_d).sum() / dem)
        hp_price = float((price * self.heat.heat_shape(self.prof)).sum())
        reb = self.policy.gas_levy_rebalancing
        if self.balancing_on:      # README item 58: BSUoS modelled, the rest of network charges fixed
            elec_retail = hp_price + RETAIL_NETWORK_EXCL_BSUOS + bsuos + self.levy + 25 - reb
        else:
            elec_retail = hp_price + 70 + self.levy + 25 - reb
        gasr = self.gas.update(y, self.heat.gas_homes, float(np.mean(self.heat.heat_mwh)), st["gas_burn_twh"])
        gas_retail = self.fuels.price("gas", y) + gasr["gas_network_tariff"] + 12 + reb * 0.35
        hr = self.heat.update(y, elec_retail, gas_retail, self.policy.hp_grant)
        # closures (agent decision ``closure``)
        retired = self.closures(y, plants)
        # investment
        invested = self.invest(y)
        fwd = self.forward_trade(y)            # next year's forward (README item 59)
        # hedging profit and loss: suppliers (forwards + PPAs) and GenCos (forwards)
        self._ensure_suppliers()
        for s in self.suppliers:
            s.pnl[y] = hedge.get(s.name, 0.0) + st["ppa_flows"].get(s.name, 0.0)
            s.decider.learn(Outcome(year=y, profit=s.pnl[y], by_plant={}))
        for g in self.gencos:
            g.hedge_pnl = getattr(g, "hedge_pnl", {})
            g.hedge_pnl[y] = hedge.get(g.name, 0.0)
        gen = st["gen"]
        rec = dict(year=y, price_twa=twavg, price_mean=float(price.mean()), price_max=float(price.max()),
                   hours_negative=int((price < 0).sum()), unserved_gwh=float(res["unserved"].sum() / 1e3),
                   lole_h=int((res["unserved"] > 1).sum()),
                   demand_twh=dem / 1e6, heat_twh=res["heat"].sum() / 1e6, ev_twh=res["ev"].sum() / 1e6,
                   h2_twh=float(np.sum(res["h2"])) / 1e6, export_twh=res["export"].sum() / 1e6,
                   emissions_mt=st["emissions_t"] / 1e6,
                   intensity_g_kwh=st["emissions_t"] / max(sum(gen.values()), 1) * 1e3,
                   intensity_neso_g_kwh=self.neso_basis_ci(gen, st),
                   cfd_cost_bn=st["cfd_cost"] / 1e9, ro_cost_bn=st["ro_cost"] / 1e9, cm_cost_bn=st["cm_cost"] / 1e9,
                   levy_gbp_mwh=self.levy, bsuos_gbp_mwh=bsuos, cm_clearing=self.cm_clearing,
                   constraint_cost_bn=constraint_cost,
                   carbon_price=self._realised_price("carbon", y), gas_price=self._realised_price("gas", y),
                   elec_retail=elec_retail, gas_retail=gas_retail, gas_network_tariff=gasr["gas_network_tariff"],
                   gas_throughput_twh=gasr["gas_throughput_twh"], power_gas_twh=st["gas_burn_twh"],
                   hp_homes_m=hr["hp_homes"] / 1e6, ev_stock_m=self.ev.stock(y) / 1e6,
                   retired_mw=retired, invested_mw=invested,
                   cfd_awarded_mw=self.cfd_last["awarded_mw"], cfd_budget_bn=self.cfd_last["budget_gbp"] / 1e9)
        for k, v in sc.items():               # system cost by component, GBP bn/yr (ukabm.costs)
            rec[f"syscost_{k}_bn"] = v / 1e9
        rec["syscost_bn"] = sum(sc.values()) / 1e9
        for k, v in st["battery"].items():   # battery revenue stack, kGBP/MW/yr (fleet average)
            rec[f"battery_{k}_k_per_mw"] = v / 1e3
        # services paid to batteries (not yet passed to retail prices or the levy)
        rec["battery_services_bn"] = st["battery"]["services"] * sum(p.mw for p in plants if p.tech == "battery") / 1e9
        # the metrics table (ukabm.metrics): retail wholesale part, output by support scheme, profits and returns
        rec.update(year_record(self, y, plants, res, hp_price))
        # suppliers, forwards and PPAs (README item 59)
        rec["forward_price_next"] = fwd["price"] if fwd else np.nan
        rec["forward_premium_next"] = (fwd["price"] / fwd["expected"] - 1) if fwd else np.nan
        rec["forward_volume_next_twh"] = fwd["mw"] * self.H / 1e6 if fwd else np.nan
        rec["supplier_hedge_pnl_bn"] = sum(s.pnl.get(y, 0.0) for s in self.suppliers) / 1e9
        rec["ppa_mw"] = sum(p.mw for p in plants if p.ppa_end >= y and p.ppa_buyer) / 1e3
        gen_p = {p.pid: getattr(p, "energy_mwh_last", 0.0) for p in plants}
        rec["vol_forward_twh"] = sum(mw for _, mw, _ in self.forward_book.get(y, []) if mw > 0) * self.H / 1e6
        # self-dispatch stage 3: hedges met inside integrated groups, off the forward market
        rec["vol_internal_hedge_twh"] = sum(mw for _, mw, _ in self.internal_book.get(y, []) if mw > 0) * self.H / 1e6
        rec["internal_hedge_next_twh"] = fwd["internal_mw"] * self.H / 1e6 if fwd else np.nan
        rec["vol_ppa_twh"] = sum(gen_p[p.pid] for p in plants if p.ppa_end >= y and p.ppa_buyer) / 1e6
        # route to market (bilateral, at an index price): the output of CfD and RO plant, and of wind and
        # solar past its support (or merchant) and not on a fixed-price PPA, which in GB sells through
        # floating PPAs (Greencoat UK Wind, half-year report 2026: a 5 % discount to market)
        rec["vol_route_to_market_twh"] = sum(
            gen_p[p.pid] for p in plants
            if p.scheme(y) in ("cfd", "ro")
            or (p.tech in VRE_TECHS and not (p.ppa_end >= y and p.ppa_buyer))) / 1e6
        if res.get("ic_nominations"):   # explicit interconnector allocation (README item 61)
            rec["ic_trader_profit_bn"] = sum(trader_profit.values()) / 1e9
            nomv = res["ic_nominations"].values()
            rec["ic_explicit_import_twh"] = sum(float(a.sum()) for a, _ in nomv) / 1e6
            rec["ic_explicit_export_twh"] = sum(float(b.sum()) for _, b in nomv) / 1e6
        bal = res.get("balancing")
        if bal is not None:      # forecast error and balancing (README item 58)
            ip = bal["price_imbalance"]
            rec["imbalance_sd_gw"] = float(np.std(bal["imbalance"])) / 1e3
            # mean net imbalance (MW, + short, as Elexon's net imbalance volume) and suppliers' long bias (stage 3)
            rec["imbalance_mean_mw"] = float(np.mean(bal["imbalance"]))
            rec["imbalance_long_share"] = float(np.mean(np.asarray(bal["imbalance"]) < 0))
            rec["supplier_long_mw"] = float(res.get("supplier_long_mw", 0.0))
            rec["imbalance_price_mean"] = float(np.mean(ip))
            rec["imbalance_price_p95"] = float(np.percentile(ip, 95))
            rec["imbalance_price_p05"] = float(np.percentile(ip, 5))
            rec["imbalance_price_negative_hours"] = int((ip < 0).sum())
            # the imbalance price against the day-ahead price when the system is short and when it is long
            # (Elexon: system price - MID, GBP +22 and -18 in 2025)
            imb_v, sp_da = np.asarray(bal["imbalance"]), np.asarray(ip) - np.asarray(res["price"])
            rec["imbalance_spread_short"] = float(sp_da[imb_v > 1].mean()) if (imb_v > 1).any() else 0.0
            rec["imbalance_spread_long"] = float(sp_da[imb_v < -1].mean()) if (imb_v < -1).any() else 0.0
            rec["bm_payments_bn"] = st["bm_paid"] / 1e9
            rec["vre_imbalance_paid_bn"] = st["imbalance_paid"] / 1e9
            nb = sum(p.mw for p in plants if p.tech == "battery")
            rec["battery_bm_k_per_mw"] = (self.bm_net_battery or 0.0) / max(nb, 1.0) / 1e3
            idr = bal.get("intraday")
            if idr is not None:
                pid_ = np.asarray(idr["price_imbalance"])
                rec["intraday_price_mean"] = float(np.mean(pid_))
                rec["intraday_price_p05"] = float(np.percentile(pid_, 5))
                rec["intraday_price_p50"] = float(np.percentile(pid_, 50))
                rec["intraday_price_p95"] = float(np.percentile(pid_, 95))
                rec["intraday_price_negative_hours"] = int((pid_ < 0).sum())
                # Elexon's spread is system price - MID, and MID is near-delivery intraday trading (EPEX half-hour
                # to 4-hour products traded within 8 hours of the submission deadline; the day-ahead auction is
                # excluded: Elexon MIDS review 2023), so the like-for-like model spread is against the intraday price
                sp_id = np.asarray(ip) - pid_
                rec["imbalance_spread_id_short"] = float(sp_id[imb_v > 1].mean()) if (imb_v > 1).any() else 0.0
                rec["imbalance_spread_id_long"] = float(sp_id[imb_v < -1].mean()) if (imb_v < -1).any() else 0.0
            # volume by venue (TWh): what was contracted ahead and what was traded near delivery
            rec["vol_intraday_twh"] = (sum(d["up"] + d["down"] for d in idr["bm"].values())
                                       + sum(abs(v[0]) for v in idr["vre_imbalance"].values())) / 1e6 if idr else 0.0
            rec["vol_balancing_twh"] = sum(d["up"] + d["down"] for d in bal["bm"].values()) / 1e6
        niv = (bal or {}).get("niv")
        if niv is not None:          # docs/self_dispatch.md stage 2: imbalance traders
            rec["niv_position_mw_mean"] = float(np.mean(np.abs(niv["position"])))
            rec["niv_profit_m"] = niv["profit"] / 1e6
            rec["niv_imbalance_cut"] = 1.0 - float(np.mean(np.abs(bal["imbalance"]))) / max(
                float(np.mean(np.abs(niv["imbalance_before"]))), 1e-9)
            self.imbalance_trader().profit_history.append((y, niv["profit"]))
        if self.dispatch == "self":   # docs/self_dispatch.md: thermal MWh traded away from self-scheduled positions
            rec["vol_self_traded_twh"] = res.get("self_traded_mwh", 0.0) / 1e6
        if self.inflexibility:   # plant inflexibility and inertia (README item 57)
            fo = res.get("forced_online", {})
            tot = sum(fo.values()) if fo else np.zeros(self.H)
            rec["inertia_forced_gw_mean"] = float(np.mean(tot)) / 1e3
            rec["inertia_forced_hours"] = int((tot > 1.0).sum())
            rec["starts_gw"] = sum(res.get("starts_mw", {}).values()) / 1e3
            tech_of = {p.pid: p.tech for p in plants}
            rec["start_cost_bn"] = sum(self.start_cost(tech_of[k], y) * v for k, v in res.get("starts_mw", {}).items()) / 1e9
            rec["stability_payments_bn"] = st["stability_cost"] / 1e9
            # NESO's constrain-on payments for inertia and reserve in the Balancing Mechanism (neso_actions)
            rec["inertia_bm_pay_bn"] = float((res.get("balancing") or {}).get("forced_pay", 0.0)) / 1e9
        anc = res["ancillary"]
        if anc is not None:   # reserve and response market (README item 56)
            rec["response_price_mean"] = float(anc["price_response"].mean())
            rec["reserve_price_mean"] = float(anc["price_reserve"].mean())
            rec["reserve_short_gwh"] = anc["short_mwh"] / 1e3
            rec["ancillary_payments_bn"] = sum(anc["revenue"].values()) / 1e9
            rec["ancillary_holding_cost_bn"] = sum(anc["cost"].values()) / 1e9
            for tech, v in anc["held_mwh_by_tech"].items():
                rec[f"ancillary_held_{tech}_gw"] = v / self.H / 1e3     # mean GW held
        for tech in TECHS:
            rec[f"cap_{tech}"] = sum(p.mw for p in plants if p.tech == tech) / 1e3
            rec[f"gen_{tech}"] = gen.get(tech, 0.0) / 1e6
        rec["gen_imports"] = gen.get("imports", 0.0) / 1e6
        # metered-basis flows: after the intraday and Balancing Mechanism re-trades (ic_net_flows)
        icf = self.ic_net_flows(y, res)
        rec["imports_after_balancing_twh"] = sum(float(np.clip(v, 0, None).sum()) for v in icf.values()) / 1e6
        rec["exports_after_balancing_twh"] = sum(float(np.clip(-v, 0, None).sum()) for v in icf.values()) / 1e6
        # NESO's cross-border counter-trades in the network stage (TWh; up = more net import)
        rec["ic_counter_up_twh"] = net.get("ic_counter_up_twh", np.nan)
        rec["ic_counter_down_twh"] = net.get("ic_counter_down_twh", np.nan)
        for t in TECHS:                               # turn-up and turn-down in the constraint redispatch (TWh)
            for side in ("up", "down"):
                rec[f"constraint_{t}_{side}_twh"] = net.get(f"constraint_{t}_{side}_twh", np.nan if not net else 0.0)
        rec["net_imports_metered_twh"] = (rec["imports_after_balancing_twh"] - rec["exports_after_balancing_twh"]
                                          + np.nan_to_num(rec["ic_counter_up_twh"]) - np.nan_to_num(rec["ic_counter_down_twh"]))
        rec["gen_total"] = sum(gen.values()) / 1e6
        # Balancing Mechanism redispatch from the network stage (NaN in years without it):
        # net change by technology (TWh, + = turned up) and the post-redispatch NESO-basis CI
        rec["curtailment_twh"] = net.get("curtailment_twh", np.nan)
        rec["network_shed_twh"] = net.get("shed_twh", np.nan)   # demand behind constraints not met
        for tech in TECHS:
            rec[f"bm_net_{tech}"] = net["bm_net"].get(tech, 0.0) / 1e6 if net else np.nan
        post = {k: gen.get(k, 0.0) + (net["bm_net"].get(k, 0.0) if net else 0.0) for k in set(gen) | set(TECHS)}
        rec["intensity_neso_post_bm_g_kwh"] = self.neso_basis_ci(post, st) if net else np.nan
        for q in (5, 50, 95):
            rec[f"price_p{q:02d}"] = float(np.percentile(price, q))
        rec["cap_interconnector"] = res["ic_cap"] / 1e3
        rec["cap_electrolyser"] = self.h2.capacity_mw(y) / 1e3
        rec["peak_demand_gw"] = float((res["base"] + res["heat"] + res["ev"]).max()) / 1e3    # inflexible load
        rec["hours_zero_or_less"] = int((price <= 0).sum())
        self.records.append(rec)
        self.hourly[y] = pd.DataFrame({"price": price, "demand": res["demand"], "heat": res["heat"],
                                       "ev": res["ev"], "h2": res["h2"], "export": res["export"],
                                       "load": res["base"] + res["heat"] + res["ev"]})   # inflexible load
        self.hourly[y] = self.hourly[y].join(self.market_hours(y, plants, res, net))
        self._firm_rows(y, plants, n_before)
        self.datacollector.collect(self)
        self.year += 1

    def _firm_rows(self, y, plants, n_before):
        """This year's row of the firm panel for every firm: realised profit, operating capacity by
        technology, capacity closed this year, and capacity committed this year by route (CfD award,
        Capacity Market award, merchant decision)."""
        for g in self.gencos:
            own = [p for p in plants if p.owner is g]
            row = dict(year=y, profit_gbp=float(sum(p.history[-1][1] for p in own if p.history and p.history[-1][0] == y)),
                       capacity_mw=float(sum(p.mw for p in own)),
                       retired_mw=float(sum(p.mw for p in own if p.retire == y)))
            for tech in TECHS:
                row[f"cap_{tech}_mw"] = float(sum(p.mw for p in own if p.tech == tech))
            new = [p for p in self.plants[n_before:] if p.owner is g]
            for r in PANEL_ROUTES:
                row[f"added_{r}_mw"] = float(sum(p.mw for p in new if p.route == r))
            g.panel = row

    def firm_panel(self) -> pd.DataFrame:
        """One row per firm and year, from the Mesa DataCollector: profit (GBP), operating capacity (MW,
        total and by technology), MW closed, and MW committed that year by route."""
        df = self.datacollector.get_agent_vars_dataframe().reset_index()
        names = {g.unique_id: g.name for g in self.gencos}
        df = df[df["AgentID"].isin(names)]          # firms only (interconnector traders are agents too)
        df.insert(0, "firm", df["AgentID"].map(names))
        df["year"] = df["year"].astype(int)
        return df.drop(columns=[c for c in ("Step", "AgentID") if c in df]).sort_values(["year", "firm"]).reset_index(drop=True)

    def auctions(self) -> pd.DataFrame:
        """One row per auction pot and year. CfD rounds: one row per technology (volume limit, accepted
        MW, clearing strike, cap, GBP budget). Capacity Market (cm_t4, cm_t1): a row with tech 'all'
        (target, procured de-rated MW, clearing price, price cap, new-build MW) and one row per
        new-build technology."""
        cols = ["year", "auction", "tech", "delivery", "limit_mw", "accepted_mw", "clearing", "cap", "budget_gbp",
                "new_mw", "bids_over_cap"]
        return pd.DataFrame(self.auction_log, columns=cols)

    def invest(self, y):
        before = sum(p.mw for p in self.plants if p.online > y)
        price_fc = self.forecast(y + 3)
        self.cfd_round(y, price_fc)
        self.dpa_round(y, price_fc)
        self.cm_auction(y, price_fc)
        if self.operator.t1:
            self.cm_auction(y, price_fc, ahead=1)
        # merchant: sequential, re-forecast after each decision (captures others' pipeline). The order
        # in which firms are asked is drawn again before every decision, so no firm has the first call
        # on every project of the year (scenario "merchant_order": "redraw" | "fixed", the earlier rule
        # of one order per year, under which the first firm took projects until its NPV or budget ran out).
        redraw = self.scenario.get("merchant_order", "redraw") == "redraw"
        order = list(self.rng.permutation(len(self.gencos)))
        budgets = {g.name: g.budget for g in self.gencos}
        for k in range(self.scenario.get("max_merchant_decisions", 6)):
            price_fc = self.forecast(y + 3)
            done = False
            if redraw and k > 0:
                order = list(self.rng.permutation(len(self.gencos)))
            for i in order:
                g = self.gencos[i]
                g.budget_left = budgets[g.name]
                terms = self.ppa_terms(y)
                d = g.decide_investment(price_fc, ppa=terms[:2] if terms else None)
                if d and budgets[g.name] > 0:
                    tech, mw, npv = d[:3]
                    t = TECHS[tech]
                    if self.build_room(tech, y + t.lead_time) < mw:
                        continue                    # nothing more of it can be built for that year
                    if len(d) > 3 and d[3] == "ppa" and terms:
                        self.sign_ppa(g, tech, mw, y, price_fc, terms)
                    else:
                        self.new_plant(g, tech, self.choose_zone(tech), mw, y + t.lead_time, route="merchant")
                    budgets[g.name] -= capex_kw(tech, y + t.lead_time) * 1000 * mw
                    done = True
                    break
            if not done:
                break
        return sum(p.mw for p in self.plants if p.online > y) - before

    def market_hours(self, y, plants, res, net):
        """Each short-run market by hour, for the dashboard's day view (MW, GBP/MWh): the day-ahead dispatch by
        group, the intraday and imbalance prices, the net imbalance volume, net imports after balancing, and the
        network stage's actions where it ran this year (NaN in other hours)."""
        H = self.H
        tech = {p.pid: p.tech for p in plants}
        groups = {"nuclear": ("nuclear",), "wind": ("wind_onshore", "wind_offshore"), "solar": ("solar",),
                  "gas": ("ccgt", "ocgt", "gas_ccs", "coal", "h2_turbine"), "biomass_hydro": ("biomass", "hydro", "other")}
        of = {t: g for g, ts in groups.items() for t in ts}
        disp = np.asarray(res["disp"], dtype=float)
        cols = {}
        for j, b in enumerate(res["blocks"]):
            g = of.get(tech.get(b.key, ""))
            if g is not None and not getattr(b, "demand_bid", False):
                cols[g] = cols.get(g, 0.0) + disp[:, j]
        out = {f"da_{g}": np.broadcast_to(np.asarray(v, dtype=float), (H,)) for g, v in cols.items()}
        st_net = sum((np.broadcast_to(np.asarray(v, dtype=float), (H,)) for v in res.get("storage", {}).values()),
                     np.zeros(H))
        out["da_storage"] = st_net                       # net discharge (storage is not among the blocks)
        bal = res.get("balancing") or {}
        if bal:
            out["price_imbalance"] = np.asarray(bal["price_imbalance"], dtype=float)
            out["niv"] = np.asarray(bal["imbalance"], dtype=float)
            idp = (bal.get("intraday") or {}).get("price_imbalance")
            if idp is not None:
                out["price_intraday"] = np.asarray(idp, dtype=float)
        icf = self.ic_net_flows(y, res)
        if icf:
            out["ic_net_import"] = sum(np.asarray(v, dtype=float) for v in icf.values())
        df = pd.DataFrame(out, index=range(H))
        nr = getattr(self, "network_results", None)
        if net and nr is not None and nr.get("year") == y and "hourly" in nr:
            df = df.join(nr["hourly"].groupby(level=0).mean())
        return df

    def ic_net_flows(self, y, res):
        """Net interconnector flow (imports - exports, MW) of each neighbouring market by hour, after balancing: the
        day-ahead flows (import offers, keys -1-k; export buy-back bids, -11-k), with the Irish links' intraday flows
        already in them, plus what was re-traded across the links after the day-ahead (intraday traders and NESO's
        cross-border trades, bal["ic_adj"])."""
        disp = res["disp"]
        col = {b.key: j for j, b in enumerate(res["blocks"]) if b.key < 0}
        bal = res.get("balancing") or {}
        out = {}
        for k, mkt in enumerate(sorted(self.data.interconnector_mw_by_market(y))):   # as interconnector_blocks
            net = disp[:, col[-1 - k]].copy()
            xb = res["blocks"][col[-11 - k]]
            net -= np.broadcast_to(xb.avail, (self.H,)) - disp[:, col[-11 - k]]   # export taken
            for stage in (bal, bal.get("intraday") or {}):
                adj = (stage.get("ic_adj") or {}).get(mkt)
                if adj is not None:
                    net = net + np.asarray(adj, dtype=float)
            out[mkt] = net
        return out

    def interconnector_injection(self, y, res, hours):
        """Net interconnector injection (imports - exports, MW) by GB landing zone for the sample hours, after
        balancing (ic_net_flows); each market's flow is split across its landing zones by capacity."""
        share = self.data.interconnector_landing_share(y)
        inj = pd.DataFrame(0.0, index=range(len(hours)), columns=list(self.data.buses.name))
        for mkt, net in self.ic_net_flows(y, res).items():
            for z, s in share[mkt].items():
                inj[z] += net[hours] * s
        return inj

    def network_sample(self, y):
        """Hours for the network stage. Default ("year"): every hour, solved week by week. "weeks": one week
        a month, each hour weighted to the year (in 2025 it gave GBP 0.8bn against 1.07bn for the full
        year: twelve weeks miss the windy spells). "stratified": hours stratified by GB wind CF (constraint costs are driven by wind),
        equal hours per stratum, with weights = stratum size / sampled hours."""
        if self.scenario.get("network_sample", "year") == "year":
            return np.arange(self.H), np.ones(self.H)
        if self.scenario.get("network_sample", "year") == "weeks":
            starts = [int(d) * 24 for d in np.linspace(0, self.H // 24 - 7, 12)]
            hours = np.concatenate([np.arange(s, s + 168) for s in starts])
            hours = hours[hours < self.H]
            return hours, np.full(len(hours), self.H / len(hours))
        rng = np.random.default_rng(y)
        w = self.prof.wind_cf.values
        edges = np.quantile(w, np.linspace(0, 1, NET_STRATA + 1))
        strata = np.clip(np.searchsorted(edges, w, side="right") - 1, 0, NET_STRATA - 1)
        per = max(self.network_hours // NET_STRATA, 1)
        hours, weights = [], []
        for s in range(NET_STRATA):
            idx = np.flatnonzero(strata == s)
            if len(idx) == 0:      # repeated quantile edges (e.g. many zero-wind hours) leave strata empty
                continue
            k = min(per, len(idx))
            hours += list(rng.choice(idx, k, replace=False))
            weights += [len(idx) / k] * k
        order = np.argsort(hours)
        return np.asarray(hours)[order], np.asarray(weights)[order]

    def bm_bids(self, plants, blocks, price, year, hours=None):
        """Balancing Mechanism bid prices (GBP/MWh paid by the plant to be turned down; negative =
        the system pays it). Thermal: SRMC (fuel saved). RO renewables: -ROC value. CfD renewables:
        -(strike - market price), the difference payment lost on curtailed output (positive above the
        strike, where turning down saves the generator's payback). Merchant VRE/hydro: 0.
        Nuclear: NUCLEAR_BM_BID (inflexible, effectively never turned down). Biomass: the fuel saved less the support
        lost (RO: the ROC value x its band; CfD: strike - price), as for wind."""
        pmap = {p.pid: p for p in plants}
        bids = np.zeros((len(price), len(blocks)))
        for j, b in enumerate(blocks):
            p = pmap[b.key]
            if p.tech == "nuclear":
                bids[:, j] = NUCLEAR_BM_BID
            elif p.tech in VRE_TECHS or p.tech == "hydro":
                rego = float(REGO_PRICE[min(max(int(year), min(REGO_PRICE)), max(REGO_PRICE))])   # lost REGOs too
                if p.scheme(year) == "ro":
                    bids[:, j] = -self.policy.ro_value * RO_BANDS.get(p.tech, 1.0) - rego
                elif p.scheme(year) != "cfd":
                    bids[:, j] = -rego
                elif p.scheme(year) == "cfd":
                    # default "contract_value": a CfD unit turned down keeps its day-ahead sale and loses the difference
                    # payment, strike - price (2025 Elexon BOAV: Moray East, AR2 at GBP 78, was turned down 1.75 TWh,
                    # like the merchant farms beside it; Beatrice at GBP 175 hardly at all). "strike": PyPSA-GB's
                    # convention (2024 accepted CfD bids averaged GBP 64.6, an average over high strikes)
                    if self.scenario.get("cfd_bm_bid", "contract_value") == "strike":
                        # PyPSA-GB's convention (scripts/market/cfd_bm_bids.foregone_rate, bid basis
                        # "strike"): a CfD unit bids its whole strike while the contract pays (2024 BM
                        # acceptances on CfD wind averaged GBP 64.6/MWh, near strike); nothing in hours
                        # the contract does not pay (price below zero, unless paid at negative prices)
                        pays = (np.asarray(price) >= 0) | bool(getattr(p, "cfd_paid_negative", False))
                        bids[:, j] = np.where(pays, -p.strike, 0.0)
                    else:
                        bids[:, j] = -(p.strike - price)  # > 0 above the strike: turn-down saves the payback
                    bids[:, j] = bids[:, j] - rego
            else:
                sh = self.plant_srmc_h(p, year)
                if np.ndim(sh) and hours is not None and np.size(sh) != len(price):
                    sh = np.asarray(sh)[hours]           # the hourly cost at the network stage's sample hours
                bids[:, j] = sh
                if p.tech == "biomass":   # turned down, a supported conversion saves its fuel but loses its support
                    sch = p.scheme(year)
                    if sch == "ro":
                        bids[:, j] = bids[:, j] - self.policy.ro_value * RO_BANDS.get("biomass", 1.0)
                    elif sch == "cfd" and getattr(p, "strike", None):
                        bids[:, j] = bids[:, j] - (p.strike - np.asarray(price, dtype=float))
        return bids

    def bm_onshore_share(self, plants):
        """Share of the onshore wind fleet registered in the Balancing Mechanism, which NESO can instruct, by region
        ("scot", "ew"): BM onshore capacity (data/profiles/wind_units_<year>.csv, Elexon BM units; the profile year,
        else 2025) over the model's onshore capacity in that region's zones (SCOTTISH_ZONES). The rest is embedded in
        distribution networks. 2025: Scotland 7.9 GW BM-registered, England and Wales 0.28 GW. Later years keep the
        shares (ASSUMPTION)."""
        if getattr(self, "_bm_share", None) is None:
            from pathlib import Path
            root = Path(__file__).resolve().parents[1] / "data" / "profiles"
            f = root / f"wind_units_{self.data.profile_year}.csv"
            if not f.exists():
                f = root / "wind_units_2025.csv"
            u = pd.read_csv(f)
            bm = u[u.tech == "onshore"].groupby("region").capacity_mw.sum()
            on = [p for p in plants if p.tech == "wind_onshore"]
            fleet = {"scot": sum(p.mw for p in on if p.zone in SCOTTISH_ZONES),
                     "ew": sum(p.mw for p in on if p.zone not in SCOTTISH_ZONES)}
            self._bm_share = {r: (min(float(bm.get(r, 0.0)) / fleet[r], 1.0) if fleet[r] > 0 else 1.0)
                              for r in ("scot", "ew")}
        return self._bm_share

    def expected_constraint_prices(self, plants, blocks, offers, bids, zmap, fixed_cols=()):
        """The BM prices NESO expects when it decides its interconnector trades hours ahead: each unit's cost-basis
        offer and bid with the equilibrium markup its firm and technology chose in that zone at the last network stage
        (adaptive; none before the first)."""
        log = getattr(self, "_constraint_markups", {}) or {}
        thermal = ("ccgt", "ocgt", "gas_ccs", "h2_turbine", "coal", "biomass")
        pm = {p.pid: p for p in plants}
        eo, eb = offers.copy(), bids.copy()
        for j, b in enumerate(blocks):
            if j in fixed_cols:
                continue
            p = pm[b.key]
            z = (zmap or {}).get(p.zone, p.zone)
            name = getattr(p.owner, "name", str(p.owner))
            mo = float(log.get(f"{z}/offer/{name}/{p.tech}", 0.0))
            mb = float(log.get(f"{z}/bid/{name}/{p.tech}", 0.0))
            eo[:, j] = eo[:, j] * (1 + mo) if p.tech in thermal else eo[:, j] + mo
            eb[:, j] = eb[:, j] - mb
        return np.maximum(eo, eb), eb

    def _constraint_equilibrium(self, y, plants, blocks, sched, avail, offers, bids, out, zmap, store_flex=None,
                                fixed_cols=None):
        """Network stage, constraint_offers "equilibrium" (docs/self_dispatch.md): in each zone, the volume the
        redispatch at cost accepted up (down) there is what only that zone's units can provide. Each firm's
        technology in the zone chooses a markup on its offers (bids) against that residual demand (decision
        bm_markup; thermal offers as a share of cost, everything else in GBP/MWh), iterated to the pay-as-bid
        equilibrium (bm_equilibrium.equilibrium). Returns the offers and bids at the equilibrium prices."""
        from .bm_equilibrium import equilibrium
        pmap = {p.pid: p for p in plants}
        S = sched.shape[0]
        thermal = ("ccgt", "ocgt", "gas_ccs", "h2_turbine", "coal", "biomass")
        zone = [(zmap or {}).get(pmap[b.key].zone, pmap[b.key].zone) for b in blocks]
        offers, bids = offers.copy(), bids.copy()
        log_mk, log_h = {}, {}
        # the largest markup considered (a share of cost on thermal offers, GBP/MWh otherwise): a pivotal unit has
        # no competitive limit, so this stands in for regulation until Ofgem's licence conditions are modelled
        cap_s, cap_a = self.scenario.get("constraint_markup_cap", (1.5, 150.0))
        for side in ("offer", "bid"):
            if side == "bid" and self.policy.bm_tclc:
                continue        # Ofgem's TCLC: bids in constraint periods held to their cost (Policy.bm_tclc)
            acc = np.asarray(out["up"] if side == "offer" else out["down"])
            vol_all = np.clip(avail - sched, 0.0, None) if side == "offer" else np.clip(sched, 0.0, None)
            price_all = offers if side == "offer" else bids
            for z in sorted(set(zone)):
                cols = [j for j in range(len(blocks)) if zone[j] == z]
                need = acc[:, cols].sum(1)
                if need.sum() <= 1.0:
                    continue
                members = {}
                fixed = []
                for j in cols:
                    p = pmap[blocks[j].key]
                    strategic = (j not in (fixed_cols or ())) and p.tech != "nuclear" and (side == "bid" or p.tech in thermal)
                    if strategic:
                        members.setdefault((p.owner, p.tech), []).append(j)
                    else:
                        fixed.append(j)
                keys = list(members)
                groups = []
                for (owner, tech) in keys:
                    js = members[(owner, tech)]
                    v = vol_all[:, js].sum(1)
                    c = np.where(v > 1e-9, (vol_all[:, js] * price_all[:, js]).sum(1) / np.maximum(v, 1e-9),
                                 price_all[:, js].mean(1))
                    share = side == "offer" and tech in thermal
                    groups.append(dict(cost=c, vol=v, mode="share" if share else "abs",
                                       grid=np.linspace(0, cap_s, 31) if share else np.linspace(0, cap_a, 31)))
                fP = price_all[:, fixed] if fixed else None
                fQ = vol_all[:, fixed] if fixed else None
                # storage in the zone competes in the same stack at its water value (non-strategic)
                sp_, sq_ = [], []
                for z0, _t, u_, pu_, d_, pd_ in (e_[:6] for e_ in (store_flex or [])):
                    if (zmap or {}).get(z0, z0) != z:
                        continue
                    sp_.append(np.asarray(pu_ if side == "offer" else pd_, dtype=float))
                    sq_.append(np.asarray(u_ if side == "offer" else d_, dtype=float))
                if sp_:
                    fP = np.column_stack(([fP] if fP is not None else []) + sp_)
                    fQ = np.column_stack(([fQ] if fQ is not None else []) + sq_)
                v_by = {key: g["vol"] for key, g in zip(keys, groups)}

                period_m = self.scenario.get("bm_markup_period", "day")
                per_hour = period_m in ("hour", "day")

                def decide(k, g, prices, accepted, side=side, keys=keys, per_hour=per_hour):
                    owner, tech = keys[k]
                    market = dict(side=side, mode=g["mode"], grid=g["grid"], cost=g["cost"], prices=prices,
                                  accepted=accepted, period=period_m)
                    return owner.bm_markup(tech, y, market)
                m, _ = equilibrium(groups, fP, fQ, need, side, decide, per_hour=per_hour)
                if side == "offer" and S == self.H:
                    # each firm's constraint acceptance at every markup, at the others' equilibrium offers: what the
                    # same offer price earns in constraint actions, for the energy Balancing Mechanism (one offer
                    # serves both, BSC Section Q; bm_single_offer)
                    from .bm_equilibrium import candidate_prices, price_at, residual_acceptance, stack
                    now = [np.broadcast_to(price_at(g["cost"], m[k], side, g["mode"]), (S,)) for k, g in enumerate(groups)]
                    P_ = np.column_stack(([fP] if fP is not None else []) + now)
                    Q_ = np.column_stack(([fQ] if fQ is not None else []) + [g["vol"] for g in groups])
                    Ps_, cum_ = stack(P_, Q_)
                    out_l = self.__dict__.setdefault("_constraint_outlook_new", {})
                    for k, ((owner, tech), g) in enumerate(zip(keys, groups)):
                        if g["mode"] != "share" or tech not in ("ccgt", "ocgt", "gas_ccs", "h2_turbine"):
                            continue
                        cand = candidate_prices(g["cost"], g["grid"], side, g["mode"])
                        acc_k = residual_acceptance(Ps_, cum_, now[k], g["vol"], need, cand, side)
                        cv = np.asarray(g["cost"], dtype=float)[:, None] * acc_k      # profit per unit of markup
                        key = (owner.name, tech)
                        out_l[key] = out_l.get(key, 0.0) + cv
                for (owner, tech), mk, g in zip(keys, m, groups):
                    for j in members[(owner, tech)]:
                        if side == "offer":
                            offers[:, j] = offers[:, j] * (1 + mk) if g["mode"] == "share" else offers[:, j] + mk
                        else:
                            bids[:, j] = bids[:, j] - mk
                    log_mk[f"{z}/{side}/{owner.name}/{tech}"] = float(np.median(mk))
                    log_h[f"{z}/{side}/{owner.name}/{tech}"] = (np.asarray(mk), need.copy(), v_by.get((owner, tech)))
        self._constraint_markups = log_mk
        self._constraint_markups_h = log_h      # per group: (markup by hour, zone need by hour, group volume by hour)
        new_l = self.__dict__.pop("_constraint_outlook_new", None)
        if new_l:      # the firms' outlook of constraint acceptance: the latest network stage (adaptive)
            self._constraint_outlook = dict(grid=np.linspace(0, cap_s, 31), year=y, cv=new_l)
        return np.maximum(offers, bids), bids

    def network_boundaries(self, y, links, hours):
        """The boundary model (docs/network_study.md): every link at a capacity that never binds, and the
        stage's ETYS boundaries (ukabm.boundaries.STAGE_BOUNDARIES, mapped to the zones by geometry)
        limited to NESO's day-ahead limit of the matching constraint group when the year is a historical
        one run on its own data, otherwise to the ETYS 2025 capability of the year and FES pathway x the
        monthly availability (Scottish or English and Welsh profile; Scottish outage derate of the year).
        Returns (links, link availability, [(boundary, export zones, limit per hour)])."""
        from .boundaries import STAGE_BOUNDARIES, SCOTTISH, PATHWAY_CODE, capability, cuts, neso_limit
        from .data.pypsagb import AVAIL_SCOT, AVAIL_EW, SCOT_OUTAGE_DERATE
        cmap = cuts(self.data.buses, links, self.data.zone_demand_share)
        lk = links.copy()
        lk["p_nom"] = np.where(lk["p_nom"] > 0, 1e5, 0.0)
        lpu = pd.DataFrame({n_: np.ones(len(hours)) for n_ in lk["name"]})
        py = self.data.profile_year
        times = pd.Timestamp(f"{py}-01-01") + pd.to_timedelta(np.asarray(hours), unit="h")
        month = times.month.values - 1
        history = self.policy.history_basis == "nominal" and y == py
        pathway = PATHWAY_CODE.get(str(self.scenario.get("fes_pathway", "Holistic Transition")), "HT")
        out = []
        for b, group in STAGE_BOUNDARIES.items():
            if b not in cmap:
                continue
            lim = neso_limit(group, times) if (history and group) else None
            if lim is None:
                cap = capability(b, y, pathway)
                if cap is None:
                    continue
                prof = np.asarray(AVAIL_SCOT if b in SCOTTISH else AVAIL_EW)[month]
                lim = cap * prof * (SCOT_OUTAGE_DERATE.get(y, 1.0) if b in SCOTTISH else 1.0)
            out.append((b, cmap[b]["export"], np.asarray(lim, dtype=float)))
        # zones on the same side of every boundary are interchangeable: one bus each
        sig = {z: tuple(z in side for _, side, _ in out) for z in self.data.buses["name"]}
        groups = {}
        for z, s in sig.items():
            groups.setdefault(s, []).append(z)
        self._zone_map = {z: "G" + "".join("1" if x else "0" for x in s) for s, zs in groups.items() for z in zs}
        return lk, lpu, out

    def network_stage(self, y, plants, res):
        """BM-style zonal redispatch on representative hours. Returns annualised constraint cost,
        curtailment and net redispatch volume by technology (empty dict if the stage fails)."""
        hours, wts = self.network_sample(y)
        cols = [j for j, b in enumerate(res["blocks"]) if b.key > 0]
        blocks = [res["blocks"][j] for j in cols]
        bc = lambda v: np.broadcast_to(v, (self.H,))[hours]
        inj = self.interconnector_injection(y, res, hours)
        sched = res["disp"][np.ix_(hours, cols)]
        avail = np.stack([bc(b.avail) for b in blocks], 1)
        offers = np.stack([bc(b.price) for b in blocks], 1)
        bids = self.bm_bids(plants, blocks, res["price"][hours], y, hours=hours)
        # BSC rule: a unit's offer may not be below its bid, so the redispatch cannot turn the same
        # unit down and up for profit. Binds only for CfD plant above the strike, whose turn-up would
        # add payback: their offer is raised to the bid (price - strike).
        offers = np.maximum(offers, bids)
        # what can respond within the day (scenario constraint_commitment, default True): committable thermal plant turns
        # up only within its committed capacity; hot units not running (ran within BM_STARTS hot_hours) can start,
        # offered as in the energy Balancing Mechanism (at SEL cost x sel_cost_factor plus a start over the minimum zero
        # time); cold units cannot. False: every unit up to its availability without a start (the earlier rule)
        if self.scenario.get("constraint_commitment", True) and self.inflexibility:
            on_all = getattr(self, "_online_pid", {})
            pm = {p.pid: p for p in plants}
            ms_all = INFLEXIBILITY["min_stable"]
            extra = []
            for j, b in enumerate(blocks):
                p = pm[b.key]
                on = on_all.get(p.pid)
                # every technology the market commits (INFLEXIBILITY min_stable): biomass too, a steam plant whose
                # notice to deviate from zero is 85-180 min (Elexon NDZ, Drax units, June 2025; CCGT 60-89)
                if p.tech not in INFLEXIBILITY["min_stable"] or on is None:
                    continue
                onv = np.broadcast_to(np.asarray(on, dtype=float), (self.H,))
                hot = np.zeros(self.H, bool)
                ran = onv > 1e-6
                # scenario constraint_gas_start_hours (default BM_STARTS hot_hours, 8): gas units that ran within this
                # many hours can be started for constraints (a sensitivity: NESO plans constraints hours ahead, and a
                # warm start, 8-36/48 h off, takes 2-3 h; Parsons Brinckerhoff for DECC 2014, Tables 8-10)
                k_start = int(BM_STARTS["hot_hours"])
                if p.tech in ("ccgt", "ocgt"):
                    k_start = int(self.scenario.get("constraint_gas_start_hours", k_start))
                for lag in range(1, k_start + 1):
                    hot[lag:] |= ran[:-lag]
                committed = np.maximum(np.minimum(onv[hours], avail[:, j]), sched[:, j])
                hot_mw = np.clip(avail[:, j] - committed, 0.0, None) * hot[hours] * ~ran[hours]
                avail[:, j] = committed
                if hot_mw.any():
                    ms = max(ms_all.get(p.tech, 0.45), 1e-3)
                    prem = self.start_cost(p.tech, y) / (ms * float(BM_STARTS["mzt_hours"]))
                    extra.append((b, hot_mw, offers[:, j] * float(BM_STARTS["sel_cost_factor"]) + prem))
            if extra:
                blocks = blocks + [b for b, _, _ in extra]
                z = np.zeros((len(hours), len(extra)))
                sched = np.column_stack([sched, z])
                avail = np.column_stack([avail] + [h[:, None] for _, h, _ in extra])
                xo = np.column_stack([o for _, _, o in extra])
                offers = np.column_stack([offers, xo])
                bids = np.column_stack([bids, xo])        # nothing to turn down: started units are not scheduled
        # only BM-registered wind can be instructed (scenario constraint_bm_wind_only, default True): each onshore wind
        # plant's output is split by its region's BM-registered share (bm_onshore_share); the embedded part is held at
        # its schedule (priced out of the redispatch) and kept out of the bidding equilibrium
        non_bm = set()
        if self.scenario.get("constraint_bm_wind_only", True):
            share = self.bm_onshore_share(plants)
            pm_w = {p.pid: p for p in plants}
            split = []
            for j, b in enumerate(blocks):
                p = pm_w[b.key]
                if p.tech != "wind_onshore":
                    continue
                s = share["scot" if p.zone in SCOTTISH_ZONES else "ew"]
                if s < 0.999:
                    split.append((j, s))
            if split:
                k0 = len(blocks)
                blocks = blocks + [blocks[j] for j, _ in split]
                xs = np.column_stack([sched[:, j] * (1 - s) for j, s in split])
                xa = np.column_stack([avail[:, j] * (1 - s) for j, s in split])
                for j, s in split:
                    sched[:, j] = sched[:, j] * s
                    avail[:, j] = avail[:, j] * s
                sched = np.column_stack([sched, xs])
                avail = np.column_stack([avail, xa])
                far = np.full((len(hours), len(split)), 4999.0)
                offers = np.column_stack([offers, far])
                bids = np.column_stack([bids, -far])
                non_bm = set(range(k0, k0 + len(split)))
        links = self.data.links_for_year(y)
        lpu = self.data.link_availability(y, links, hours)
        bnds, zmap = None, None
        if self.scenario.get("network_model", "boundaries") == "boundaries":
            links, lpu, bnds = self.network_boundaries(y, links, hours)
            zmap = self._zone_map
        dem = (res["demand"] - res["export"])[hours]
        # NESO's cross-border counter-trades (SO-to-SO, GTMA): at each link's landing zones, import more (export less)
        # or export more (import less) within the link's capacity; scenario constraint_ic_trades. Priced (scenario
        # constraint_ic_price) at the counterparty's opportunity: the higher (lower) of the GB day-ahead and the
        # neighbour's price, + (-) what NESO paid on its 2025 interconnector trades (CONSTRAINT_TRADE_PREMIUM; default
        # "opportunity"), or at the neighbour's price +/- BM_INTERCONNECTOR_PREMIUM ("neighbour", the earlier rule; its
        # premium was measured against MID)
        ic_flex = None
        if self.scenario.get("constraint_ic_trades", True):
            ic_flex = []
            caps_y = self.data.interconnector_mw_by_market(y)
            g_ic = self.scenario.get("ic_growth", 1.0) ** max(y - 2025, 0)
            share = self.data.interconnector_landing_share(y)
            kb = {b.key: b for b in res["blocks"] if -10 < b.key < 0}
            for k, (mkt, net) in enumerate(self.ic_net_flows(y, res).items()):
                b = kb.get(-1 - k)
                # NESO trades only on the explicitly auctioned links (IFA, IFA2, ElecLink, BritNed, Nemo, Viking), not
                # on North Sea Link or the Irish links (NESO Operational Transparency Forum, 3 Jun 2026)
                if b is None or mkt in IMPLICIT_IC_MARKETS or mkt in INTRADAY_ONLY_IC_MARKETS:
                    continue
                v = b.value if b.value is not None else b.price
                fp = np.broadcast_to(np.asarray(v, dtype=float), (self.H,))[hours] - self.ic_spread(mkt)
                cap = IC_AVAILABILITY * caps_y.get(mkt, 0.0) * g_ic
                nh = np.asarray(net, dtype=float)[hours]
                if self.scenario.get("constraint_ic_price", "opportunity") == "opportunity":
                    idp = ((res.get("balancing") or {}).get("intraday") or {}).get("price_imbalance")
                    gb = np.asarray(idp if idp is not None else res["price"], dtype=float)[hours]   # GB intraday
                    p_up = np.maximum(gb, fp) + CONSTRAINT_TRADE_PREMIUM["up"]
                    p_dn = np.minimum(gb, fp) - CONSTRAINT_TRADE_PREMIUM["down"]
                else:
                    p_up, p_dn = fp + BM_INTERCONNECTOR_PREMIUM, fp - BM_INTERCONNECTOR_PREMIUM
                for z, s in share[mkt].items():
                    ic_flex.append((z, s * np.clip(cap - nh, 0.0, None), p_up, s * np.clip(cap + nh, 0.0, None), p_dn))
        # batteries and pumped storage in the redispatch: within the power left after their day-ahead position and the
        # response they hold, discharge more (charge less) at their water value / sqrt(efficiency) and charge more
        # (discharge less) at x sqrt(efficiency), as in the energy Balancing Mechanism (storage_water_value); energy
        # limits in network.redispatch.
        # NESO's use of storage for constraints (scenario constraint_storage): "charge" (default) turns storage down
        # only (charge more or discharge less), the energy returning through the market later; True ("both") also
        # turns it up, deviations netting to zero within the day; False leaves storage out. Evidence: Elexon 2025
        # system-flagged acceptances turned storage up 0.03 TWh and down 1.39 TWh (pumped storage 1.06, batteries
        # 0.33; data/outturn/bm_volumes_by_type_2025.csv); NESO lists the "length of time the asset can produce
        # energy" among the operational constraints on its dispatch, batteries' in-merit energy offers went unused
        # 81 % of the time (bids 77 %; LCP Delta for NESO, Nov 2024) and pumped storage is held for reserve and
        # response (NESO, Defining, measuring and addressing skip rates, 2024; LCP Delta, BM Skip Rates Phase 2)
        store_flex = None
        mode_st = self.scenario.get("constraint_storage", "charge")
        mode_st = "both" if mode_st is True else mode_st
        if mode_st in ("both", "charge"):
            store_flex = []
            held = self.response_held(plants)
            for tech in STORAGE_TECHS:
                sp = [p for p in plants if p.tech == tech and p.mw > 0]
                tot = sum(p.mw for p in sp)
                mw = tot - float(held.get(tech, 0.0))
                if not sp or mw <= 1.0:
                    continue
                net = np.broadcast_to(np.asarray(res["storage"].get(tech, 0.0), dtype=float), (self.H,))
                lam = self.storage_water_value(y, tech, res["price"], mw)
                if self.scenario.get("constraint_storage_value", "hourly") == "daily":
                    # one water value per day (its mean): a deviation the day nets to zero then costs its losses,
                    # so the redispatch cannot re-optimise storage's own schedule against an hourly value
                    nd = len(lam) // 24
                    lam = np.concatenate([np.repeat(lam[:nd * 24].reshape(nd, 24).mean(1), 24), lam[nd * 24:]])
                e = np.sqrt(TECHS[tech].efficiency)
                up = np.clip(mw - net, 0.0, None)[hours]
                dn = np.clip(mw + net, 0.0, None)[hours]
                charge_only = mode_st == "charge"
                if charge_only:
                    up = np.zeros_like(up)
                share = {}
                for p in sp:
                    share[p.zone] = share.get(p.zone, 0.0) + p.mw / tot
                for z, s in share.items():
                    store_flex.append((z, tech, s * up, (lam / e)[hours], s * dn, (lam * e)[hours],
                                       s * mw * float(STORAGE_TECHS[tech]), float(e), charge_only))
        mode = self.scenario.get("constraint_offers", "equilibrium")
        if mode == "observed":     # gas offers at the uplift measured on accepted BM offers (config.BM_OFFERS)
            for j, b in enumerate(blocks):
                s = BM_OFFERS["offer_share"].get(self._tech_of.get(b.key, ""), 0.0)
                if s:
                    offers[:, j] = offers[:, j] * (1 + s)
            offers = np.maximum(offers, bids)

        last_resort = bool(ic_flex) and self.operator.ic_trade_policy(y).get("mode") == "last_resort"   # a sensitivity

        def ranked(ic, offers, bids):
            """NESO's last resort: every trade ranked behind every BM action of the hour (just above the dearest
            offer, just below the lowest bid), paid at its own price."""
            if not last_resort:
                return ic
            hi = np.minimum(np.max(offers, axis=1) + 1.0, 5000.0)    # below the LP's load-shedding price (6000)
            lo = np.maximum(np.min(bids, axis=1) - 1.0, -5000.0)
            return [(z_, u, np.maximum(uc, hi), d, np.minimum(dc, lo), uc, dc) for z_, u, uc, d, dc in ic]

        def solve(offers, bids):   # solved week by week (168 hours) so each LP stays small
            parts = []
            icr = ranked(ic_flex, offers, bids) if ic_flex else None
            jobs = []
            for k in range(0, len(hours), 168):
                sl = slice(k, k + 168)
                b_k = [(n_, side, lim[sl]) for n_, side, lim in bnds] if bnds else None
                jobs.append(((dem[sl], sched[sl], avail[sl], offers[sl], bids[sl], links,
                              lpu.iloc[sl].reset_index(drop=True)),
                             dict(injection=inj.iloc[sl].reset_index(drop=True), boundaries=b_k, zone_map=zmap,
                                  ic_flex=[tuple(a[sl] if isinstance(a, np.ndarray) else a for a in e)
                                           for e in icr] if icr else None,
                                  store_flex=[tuple(a[sl] if isinstance(a, np.ndarray) else a for a in e)
                                              for e in store_flex] if store_flex else None)))
            # the weeks are independent LPs: scenario network_workers > 1 solves them in parallel processes (the
            # same results; keep 1 inside the gap and ensemble runners, which already run one process per scenario)
            parts = netmod.redispatch_many(self.data, plants, blocks, jobs,
                                           workers=int(self.scenario.get("network_workers", 1)))
            o = {key: np.concatenate([p_[key] for p_ in parts]) for key in ("cost_h", "up", "down", "shed", "ic_up", "ic_down")}
            for key in ("st_up", "st_down"):
                techs_ = sorted({t for p_ in parts for t in p_[key]})
                o[key] = {t: np.concatenate([np.broadcast_to(p_[key].get(t, 0.0), (len(p_["cost_h"]),)) for p_ in parts])
                          for t in techs_}
            names_ = sorted({k_ for p_ in parts for k_ in p_.get("ic_g", {})})
            o["ic_g"] = {k_: np.concatenate([np.broadcast_to(p_.get("ic_g", {}).get(k_, 0.0), (len(p_["cost_h"]),))
                                             for p_ in parts]) for k_ in names_}
            o["zonal_price"] = pd.concat([p_["zonal_price"] for p_ in parts], ignore_index=True)
            o["flows"] = pd.concat([p_["flows"] for p_ in parts], ignore_index=True)
            return o
        try:
            # NESO's interconnector trades (scenario neso_ic_stage "ahead", default): agreed in its own auctions hours
            # before BM gate closure (NESO OTF 3 Jun 2026; DISBSAD), on the BM prices NESO expects (its last network
            # stage's equilibrium markups, expected_constraint_prices), then fixed: the BM clears the residual need
            ic_fx = None
            if ic_flex and not last_resort and self.scenario.get("neso_ic_stage", "ahead") == "ahead":
                eo, eb = self.expected_constraint_prices(plants, blocks, offers, bids, zmap, non_bm)
                pre = solve(eo, eb)
                g = pre.get("ic_g", {})
                inj = inj.copy()
                cost_ic, up_fx, dn_fx = np.zeros(len(hours)), np.zeros(len(hours)), np.zeros(len(hours))
                for k_, e_ in enumerate(ic_flex):
                    z_ = e_[0]
                    if z_ not in inj.columns:
                        inj[z_] = 0.0
                    gu, gd = g.get(f"icu{k_}"), g.get(f"icd{k_}")
                    if gu is not None:
                        inj[z_] = inj[z_].values + gu
                        cost_ic += np.asarray(e_[2], dtype=float) * gu
                        up_fx += gu
                    if gd is not None:
                        inj[z_] = inj[z_].values + gd
                        cost_ic += np.asarray(e_[4], dtype=float) * gd
                        dn_fx -= gd
                ic_fx = (cost_ic, up_fx, dn_fx)
                ic_flex = None
            out = solve(offers, bids)
            if mode == "equilibrium":
                # the pay-as-bid equilibrium within each zone, on the volumes the redispatch at cost needed there, with
                # storage among the competitors and the embedded wind outside it
                offers, bids = self._constraint_equilibrium(y, plants, blocks, sched, avail, offers, bids, out, zmap,
                                                            store_flex=store_flex, fixed_cols=non_bm)
                out_cost = out
                out = solve(offers, bids)
                self._constraint_cost_at_cost = float(wts @ out_cost["cost_h"]) / 1e9
            if ic_fx is not None:
                out["cost_h"] = out["cost_h"] + ic_fx[0]
                out["ic_up"], out["ic_down"] = ic_fx[1], ic_fx[2]
        except Exception as e:  # keep the annual loop robust
            log.warning("network stage failed: %s", e)
            return {}
        if out is None:
            return {}
        tech = {p.pid: p.tech for p in plants}
        up, down = wts @ out["up"], wts @ out["down"]          # MWh/yr per block
        bm_net, curtail = {}, 0.0
        st_twh = {}                                            # turn-up and turn-down by technology (TWh)
        for j, b in enumerate(blocks):
            t = tech[b.key]
            bm_net[t] = bm_net.get(t, 0.0) + up[j] - down[j]
            curtail += down[j] if t in VRE_TECHS else 0.0
            st_twh[f"constraint_{t}_up_twh"] = st_twh.get(f"constraint_{t}_up_twh", 0.0) + up[j] / 1e6
            st_twh[f"constraint_{t}_down_twh"] = st_twh.get(f"constraint_{t}_down_twh", 0.0) + down[j] / 1e6
        for t, v in out.get("st_up", {}).items():
            bm_net[t] = bm_net.get(t, 0.0) + float(wts @ v)
            st_twh[f"constraint_{t}_up_twh"] = st_twh.get(f"constraint_{t}_up_twh", 0.0) + float(wts @ v) / 1e6
        for t, v in out.get("st_down", {}).items():
            bm_net[t] = bm_net.get(t, 0.0) - float(wts @ v)
            st_twh[f"constraint_{t}_down_twh"] = st_twh.get(f"constraint_{t}_down_twh", 0.0) + float(wts @ v) / 1e6
        zp = out["zonal_price"].apply(lambda c: _weighted_median(c.values, wts))   # robust to shedding hours
        vre = np.array([tech[b.key] in VRE_TECHS for b in blocks])
        st_u = sum((np.asarray(v, dtype=float) for v in out.get("st_up", {}).values()), np.zeros(len(hours)))
        st_d = sum((np.asarray(v, dtype=float) for v in out.get("st_down", {}).values()), np.zeros(len(hours)))
        self.network_results = {"zonal_price": zp, "flows": out["flows"], "year": y,
                                "hours": hours, "weights": wts,
                                # by hour of the sample (MW; GBP): what NESO did for the network
                                "hourly": pd.DataFrame({
                                    "constraint_cost": out["cost_h"],
                                    "constraint_up": out["up"].sum(axis=1) + st_u,
                                    "constraint_down": out["down"].sum(axis=1) + st_d,
                                    "curtailment": out["down"][:, vre].sum(axis=1),
                                    "neso_ic_trades": np.asarray(out["ic_up"], dtype=float) - np.asarray(out["ic_down"], dtype=float),
                                    "storage_constraint": st_u - st_d}, index=np.asarray(hours))}
        return dict(constraint_cost_bn=float(wts @ out["cost_h"]) / 1e9, curtailment_twh=curtail / 1e6,
                    shed_twh=float(wts @ out["shed"]) / 1e6, bm_net=bm_net,
                    ic_counter_up_twh=float(wts @ out["ic_up"]) / 1e6, ic_counter_down_twh=float(wts @ out["ic_down"]) / 1e6,
                    **st_twh)

    def run(self):
        while self.year <= self.end:
            self.step()
        return self.results()

    def results(self):
        return pd.DataFrame(self.records).set_index("year")
