"""Scenarios: tables of overrides on the model's defaults, read from TOML and checked on use.

The built-in scenarios and benchmarks are in ``ukabm/data/scenarios.toml``; a user file has the same
layout (``get_scenario("my_case", file="my_scenarios.toml")``). ``validate`` raises on any key the
model does not read, so a misspelt key cannot silently leave a default in place.

Agent traits can be idealised per scenario with ``agents_ideal``: a list of trait groups whose values
are replaced by those of a social planner's agent (see IDEAL_TRAITS). The gap ladder (ukabm.gap)
switches the groups on one at a time to attribute the optimal-vs-emergent gap to its sources.
"""
from __future__ import annotations

import copy
import dataclasses
import tomllib
from pathlib import Path

from .config import RESERVE, SOCIAL_DISCOUNT_RATE, Fuels, Policy

BUILTIN = Path(__file__).resolve().parent / "data" / "scenarios.toml"

# Every scenario key the model reads, with what it does. Sub-tables `policy`, `fuels` and `reserve`
# are checked against config.Policy, config.Fuels and config.RESERVE.
SCENARIO_KEYS = {
    "policy": "overrides of config.Policy fields (carbon path, CfD, Capacity Market, grants, VoLL)",
    "fuels": "overrides of config.Fuels fields (gas path or adder, other fuel prices)",
    "multienergy": "keyword arguments of the heat, gas, ev and h2 modules: {heat: {...}, ...}",
    "agents_ideal": "trait groups replaced by an idealised agent's values (IDEAL_TRAITS)",
    "decision_logic": "decision maker by name, for all firms or {firm: name} (ukabm.decisions)",
    "government": "who sets the CfD rounds: fixed | targets | least_cost | bills | political",
    "government_params": "overrides of the government's rule parameters (config.GOVERNMENT_*)",
    "cfd_pots": "fixed government: share of the round volume per technology",
    "cfd_targets_gw": "target-tracking governments: capacity target path per technology",
    "system_operator": "who sets the Capacity Market target: formula | standard",
    "system_operator_params": "overrides of config.SYSTEM_OPERATOR",
    "scarcity_adder": "scarcity mark-up in market clearing: true (default, the stepped curve) | 'ordc' | false",
    "max_merchant_decisions": "merchant investment decisions per year (default 6)",
    "merchant_order": "order of firms in merchant investment: redraw (default) | fixed",
    "cm_new_chunks": "new-build projects per firm and technology offered in a CM auction (default 4)",
    "banned_techs": "technologies nobody may build",
    "base_demand_growth": "annual growth of base demand (default 0.003)",
    "ic_growth": "annual growth factor of interconnector capacity (default 1.0)",
    "locational_signal": "site new plant on zonal prices of the network stage (default false)",
    "network_model": "network stage: 'boundaries' (B2, B4, B6, B9 at NESO or ETYS limits; default) or 'zonal' (20-zone links)",
    "network_sample": "network stage hours: 'year' (every hour; default), 'weeks' (a week a month) or 'stratified' (wind-stratified sample)",
    "constraint_offers": "network stage offers and bids: 'equilibrium' (default since 29 Nov 2026: pay-as-bid equilibrium within each zone; docs/self_dispatch.md), 'cost' (the earlier default) or 'observed' (gas offers x 1.29, config.BM_OFFERS)",
    "constraint_markup_cap": "constraint_offers 'equilibrium': largest markup considered, (share of cost on thermal offers, GBP/MWh otherwise); default (1.5, 150)",
    "bm_markup_period": "pay-as-bid equilibrium markups (BM regime best_response, constraint_offers equilibrium): 'day' (default: one markup a day, as GB CCGTs reprice a few times a day, Elexon BOD 2025), 'hour' (per hour, against the need forecast at gate closure) or 'year'",
    "closure_logic": "plant closure (decision closure): 'forward' (default: plant that come up after two loss-making years close only if their expected margin over the coming years, with the closures already announced, does not cover their fixed costs) or 'losses' (the earlier rule: they all close)",
    "closure_batch_mw": "MW of closures between re-forecasts in closure_logic 'forward' (default 2000)",
    "bm_storage_reference": "the price storage offers and bids in the Balancing Mechanism are set around (bm_offer_regime 'observed'): 'intraday' (default; the measured offsets are against Elexon's MID, which is near-delivery intraday trading) or 'day_ahead' (the earlier basis)",
    "intraday_storage_value": "how storage values its energy in the intraday auction: 'water_value' (default; the hour's value from its own daily schedule, bm_equilibrium.storage_water_values) or 'day_mean' (the earlier rule: the day's mean day-ahead price)",
    "ic_intraday": "interconnectors in the intraday auction: 'traders' (default; explicit continental capacity re-traded at the neighbour's price +/- IC_NOMINATION_COST, North Sea Link fixed, the Irish links as before) or 'bm_premium' (the earlier rule: offered at NESO's cross-border balancing premium)",
    "bm_single_offer": "True (default): a gas unit's Balancing Mechanism offer is one price for energy balancing and constraint actions (BSC Section Q; Elexon stacks 2025: identical prices for flagged and unflagged acceptances of a unit in a period), so its markup is chosen against both, using its latest network stage's constraint acceptance; False: energy balancing alone",
    "bm_starts": "True (default): hot gas units not running are offered in the Balancing Mechanism from 0 MW, a start recovered over the minimum zero time at stable export limit (config.BM_STARTS); False: only committed headroom",
    "start_fuel": "True (default): start costs include start-up fuel at the year's fuel and carbon prices (config.START_FUEL), in the agents' market and the evaluator; False: wear only (the earlier rule)",
    "constraint_commitment": "True (default): in the network stage committable thermal plant turns up only within its committed capacity, and hot units not running start at the energy Balancing Mechanism's start price (config.BM_STARTS); cold units cannot respond within the day. False: every unit up to its availability without a start (the earlier rule)",
    "neso_ic_trades": "how NESO uses trades on the interconnectors in the constraint redispatch (SystemOperator.ic_trade_policy): 'price' (default) in cost order with the Balancing Mechanism, as NESO states; 'last_resort' behind every BM offer and bid, paid at the trade's own price (a sensitivity)",
    "constraint_gas_start_hours": "Hours since a gas unit last ran within which NESO can start it for constraints in the network stage (default 8, BM_STARTS hot_hours: a hot start within BM timescales); e.g. 36 for warm starts, as NESO plans constraints hours ahead (a sensitivity)",
    "constraint_storage_value": "'hourly' (default): storage in the network stage's redispatch at its hourly water value; 'daily': at the day's mean water value, so a deviation that nets to zero within the day costs only its losses and the redispatch cannot re-optimise storage's own schedule",
    "constraint_storage": "'charge' (default): NESO turns batteries and pumped storage down only in the network stage's redispatch (charge more, discharge less; at most half their energy a day), within the power left after their day-ahead position and the response they hold, at their water value x sqrt(efficiency); the energy returns through the market later (evidence: Elexon 2025 system-flagged storage turn-up 0.03 TWh, turn-down 1.39 TWh). True or 'both': also turned up (at the water value / sqrt(efficiency)), deviations netting to zero within each day; False: storage held at its schedule (the earlier rule)",
    "constraint_bm_wind_only": "True (default): in the network stage only BM-registered onshore wind can be turned down, by region (GBMarketModel.bm_onshore_share: Elexon BM units against the fleet; England and Wales onshore is almost all embedded); False: every wind plant (the earlier rule)",
    "network_workers": "processes for the network stage's weekly redispatch LPs (default 1: one by one). The weeks are independent, so more workers give the same results faster; keep 1 inside the gap and ensemble runners, which already run scenarios in parallel",
    "neso_ic_stage": "'ahead' (default): NESO fixes its interconnector trades hours before the BM, on the BM prices it expects (its last equilibrium markups), and the BM clears the residual; 'joint': the trades are re-optimised with the BM in one redispatch (the earlier rule)",
    "constraint_ic_price": "'opportunity' (default): the network stage's interconnector counter-trades at the higher of the GB intraday and the neighbour's price + 43.4 (import more / export less), and the lower - 53.4 GBP/MWh (export more / import less): the counterparty's opportunity plus NESO's system-flagged interconnector trades in 2025 against MID (Elexon DISBSAD; config.CONSTRAINT_TRADE_PREMIUM); 'neighbour': the neighbour's price +/- BM_INTERCONNECTOR_PREMIUM (the earlier rule)",
    "ic_implicit_spread": "'calibrated' (default): North Sea Link's day-ahead blocks at the neighbour's price +/- IC_SPREAD (GBP 12, fitted to 2025 gross flows); 'losses': +/- IC_NOMINATION_COST, its implicit auction flowing on any price difference beyond losses (too many exports until its ramping constraint is modelled)",
    "ic_ramp": "'irish' (default): the Irish links' intraday flow changes by at most config.IC_RAMP_MW_PER_H from hour to hour (600 MW/h to 2024, 900 from 2025); 'all': also North Sea Link's day-ahead flow (450 MW/h), applied after the clearing (creates negative prices where NSL was marginal; a joint clearing is needed); 'off': no limit (the earlier rule)",
    "neighbour_prices": "'tyndp' (default): neighbours' price levels in future years from TYNDP market models (config.TYNDP_LEVELS: 2025's calibrated level blended into TYNDP 2024 National Trends 2030, then to TYNDP 2026 National Trends+ 2050), each on its own observed hourly shape; 'srmc': the earlier rule (GB CCGT running cost x IC_PRICE_LEVEL, falling 25 % by 2050)",
    "neighbour_response": "True (default): GB's trade moves each neighbouring market group's price (config.NEIGHBOUR_RESPONSE, constant elasticity 1.0; anchored on observed prices and flows in back-cast years), for the holders' nominations and intraday re-trades, the Irish links' coupled intraday flow and the planner's and evaluator's trade offers; False: fixed neighbour prices (the earlier rule)",
    "ic_dispersion": "'holders' (default): the capacity of an explicitly allocated link is held by several traders (config.IC_TRADER_DISPERSION), each nominating day-ahead and re-trading intraday on its own view of the neighbour's price, so the link's flow is partial where their views differ; opposite nominations are netted; 'off': one holder with the common forecast (the earlier rule)",
    "constraint_ic_trades": "True (default): the network stage's redispatch can counter-trade on the interconnectors (NESO's SO-to-SO and GTMA trades) at the neighbour's price +/- BM_INTERCONNECTOR_PREMIUM, within each link's capacity; False: interconnector flows fixed (the earlier rule)",
    "cfd_bm_bid": "what a CfD unit bids to be turned down: 'contract_value' (default: strike - price, the difference payment it loses) or 'strike' (PyPSA-GB's convention)",
    "reserve": "overrides of config.RESERVE; `scale` multiplies the requirement (0 = off)",
    "supplier_logic": "decision maker of the supplier agents (default rules; item 59)",
    "uncertain_future": "draw gas and carbon price shocks the agents do not foresee (default true; item 35)",
    "interconnector_allocation": "explicit (default: capacity auctions on FR/BE/NL/DK/DE links, flows nominated by traders on forecasts; item 61) | coupled",
    "trader_logic": "decision maker of the interconnector traders (default rules)",
    "intraday": "an intraday market between day-ahead and balancing (default true; item 58)",
    "neso_actions": "where NESO keeps plant on for inertia and reserve: 'balancing' (default: constrained on in the Balancing Mechanism after the day-ahead market, as in GB; docs/self_dispatch.md) or 'day_ahead' (offered into the day-ahead market as must-run)",
    "dispatch": "self (default: firms commit on their own price forecasts and trade the residual on the exchange; docs/self_dispatch.md) | central (one auction commits on the market's own first pass)",
    "price_forecast_sd": "self-dispatch: a firm's day-ahead price forecast error, share of the median price (config.SELF_DISPATCH)",
    "niv_traders": "self-dispatch stage 2: imbalance traders take intraday positions against the expected imbalance (default true; needs the intraday market)",
    "niv_trader_logic": "decision maker of the imbalance traders (default rules)",
    "supplier_long_bias": "self-dispatch stage 3: suppliers buy day-ahead their forecast plus their share of the measured long bias (config.SUPPLY_LONG_BIAS_MW; default true)",
    "vertical_integration": "self-dispatch stage 3: integrated groups hedge their own supply book from their own generation, off the forward market (config.INTEGRATED_SUPPLY; default true)",
    "firm_correlation": "self-dispatch: correlation of firms' price forecast errors (config.SELF_DISPATCH; default 0)",
    "balancing": "day-ahead on forecasts, NESO balancing in real time, imbalance settlement (default true; item 58)",
    "inflexibility": "thermal minimum stable generation and start costs in the market and the evaluator (default true; item 57)",
    "ancillary": "battery ancillary revenue: market (default, the reserve and response market, item 56) | pot (fixed pot)",
    "new_build_cf": "annual capacity factor of new wind and solar by online year (config.NEW_BUILD_CF)",
    "fleet": "starting fleet: table (default: data/fleet, real vintages and contracted pipeline) | random",
    "fes_pathway": "FES 2025 pathway the exogenous drivers follow (default Holistic Transition; 'none' = earlier assumptions)",
    "build_limits": "MW a year by technology, overriding config.PLANNER_BUILD_MW_PER_YEAR for the planner and the firms",
    "agent_build_limits": "firms face the planner's build-rate limits per technology and year (default true)",
    "firms": "firms: real (default: data/fleet/firms.csv, with their actual plants) | stylised (five firm types)",
    "planner_target": ("the gap's planner held to the agents' target (README item 10a): none (default, least cost) | "
                       "emissions (a CO2 budget over the horizon = the agents' emissions; both sides scored at the carbon price it implies) | emissions_period "
                       "(the same as a cap in each period after the first) | pathway (at least the government's "
                       "pathway capacity of wind, solar, gas CCS and hydrogen power in each period)"),
    "planner_emissions": ("the agents' emissions that cap an emissions-matched planner: evaluated (default, the "
                          "evaluator's least-cost dispatch of the agents' fleet) | realised (from the agents' market)"),
}
PLANNER_TARGETS = ("none", "emissions", "emissions_period", "pathway")   # the values of planner_target
_SUBTABLES = {
    "policy": {f.name for f in dataclasses.fields(Policy)},
    "fuels": {f.name for f in dataclasses.fields(Fuels)},
    "multienergy": {"heat", "gas", "ev", "h2"},
    "reserve": set(RESERVE) | {"scale"},
}


def validate(scenario: dict) -> dict:
    """Raise ValueError if *scenario* has a key the model does not read. Returns the scenario."""
    unknown = sorted(set(scenario) - set(SCENARIO_KEYS))
    if unknown:
        raise ValueError(f"unknown scenario key(s) {unknown}; valid keys: {sorted(SCENARIO_KEYS)}")
    for table, allowed in _SUBTABLES.items():
        bad = sorted(set(scenario.get(table) or {}) - allowed)
        if bad:
            raise ValueError(f"unknown key(s) {bad} in scenario['{table}']; valid keys: {sorted(allowed)}")
    if scenario.get("planner_target", "none") not in PLANNER_TARGETS:
        raise ValueError(f"planner_target must be one of {PLANNER_TARGETS}, not {scenario['planner_target']!r}")
    if scenario.get("planner_emissions", "evaluated") not in ("realised", "evaluated"):
        raise ValueError(f"planner_emissions must be 'realised' or 'evaluated', not {scenario['planner_emissions']!r}")
    return scenario


def _year_keys(x):
    """TOML keys are strings: turn all-digit keys back into years, at any depth."""
    if isinstance(x, dict):
        return {(int(k) if isinstance(k, str) and k.isdigit() else k): _year_keys(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_year_keys(v) for v in x]
    return x


def load_scenarios(file=None) -> tuple[dict, dict]:
    """(scenarios, benchmarks) from a TOML *file* (default: the built-in file), validated."""
    with open(file or BUILTIN, "rb") as f:
        raw = _year_keys(tomllib.load(f))
    out = raw.get("scenarios", {}), raw.get("benchmarks", {})
    for group in out:
        for name, sc in group.items():
            try:
                validate(sc)
            except ValueError as e:
                raise ValueError(f"scenario '{name}' in {file or BUILTIN}: {e}") from None
    return out


SCENARIOS, BENCHMARKS = load_scenarios()

# Trait groups and the values an idealised agent takes. Groups follow the candidate gap sources
# (deck slide 11): expectations ~ limited information, capital ~ risk and cost of capital,
# strategic ~ strategic behaviour. What remains with every group idealised is the market and plan
# design plus the agents' decision procedure itself (t+3 price forecasts, lumpy projects, sequential
# decisions) and path dependence.
IDEAL_TRAITS = {
    "expectations": {"expectation": "adaptive"},              # carbon path known, no myopia/optimism
    "capital": {"wacc": SOCIAL_DISCOUNT_RATE, "risk_aversion": 0.0, "budget_gbp": float("inf"),
                "tech_hurdle": False},     # one rate for every project: the social discount rate
    "strategic": {"markup": 0.0},
}

# Cumulative ladder from idealised agents to the full model (order matters; see docs/gap.md).
LADDER = [
    ("ideal agents", ["expectations", "capital", "strategic"]),
    ("+ expectations", ["capital", "strategic"]),
    ("+ cost of capital and risk", ["strategic"]),
    ("+ strategic mark-ups (full model)", []),
]


def get_scenario(name: str, file=None) -> dict:
    """A copy of the scenario or benchmark called *name*, from the built-in file or from *file*."""
    scenarios, benchmarks = (SCENARIOS, BENCHMARKS) if file is None else load_scenarios(file)
    for group in (scenarios, benchmarks):
        if name in group:
            return copy.deepcopy(group[name])
    raise KeyError(f"unknown scenario {name!r}; available: {sorted(scenarios) + sorted(benchmarks)}")


def with_ideal(scenario: dict, groups) -> dict:
    s = copy.deepcopy(scenario)
    s["agents_ideal"] = list(groups)
    return s
