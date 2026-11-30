# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The package version in `pyproject.toml` is
0.1.0; no version has been released or tagged yet.

## [Unreleased]

### Neighbouring markets (30 Nov 2026)

* **Observed SEM prices** in back-cast years (Ember, hours moved back 24 to match ENTSO-E; `scripts/fetch_sem_prices.py`),
  replacing the GB-wind proxy; Elexon flows by link for 2021-2025 (`data/outturn/ic_flows_hourly_<year>.csv`).
* **The neighbours' prices respond to GB's trade** (`neighbour_response`): constant elasticity 1.0 on FES 2025 ES2
  demand, by market group (the continent with Germany, Norway, the SEM), anchored on observed prices and flows in
  back-cast years. Used by the holders' nominations and intraday re-trades, the Irish links' coupled intraday flow (now
  on losses only) and the planner's and evaluator's trade offers (`interconnector_tranches`, which now include the
  Irish links).
* **Future price levels from TYNDP** (`neighbour_prices` "tyndp"): 2025's calibrated level blended into TYNDP 2024
  National Trends 2030, then TYNDP 2026 National Trends+ 2050; each market on its own observed hourly shape. 2050:
  continent GBP 44-62, Norway 16, SEM 14 (the earlier rule: continent about 62, SEM 100).
* **2025 back-cast:** Irish exports 8.6 -> 7.1 TWh (7.2), hours at full export 0.60 -> 0.39 (0.17); gross exports
  17.3 -> 15.5 TWh (14.7).

### Interconnector capacity holders (30 Nov 2026)

* **Several holders per explicitly allocated link** (`ic_dispersion` "holders", default; `off` keeps one holder).
  Each holder buys capacity and commits its GB leg before either day-ahead price is known, so it nominates on its own
  forecast. Their views spread around the common forecast by the error of a good spread forecast: 0.17 of the
  neighbour's mean price day-ahead (Guo and Newbery 2021) and 0.22 intraday (Narajewski and Ziel 2019). Opposite
  nominations are netted.
* **Why:** with one holder the links flowed at full capacity or nothing in 80-85 % of hours. Elexon FUELHH 2025 shows
  Nemo, BritNed and Viking at 10-90 % of capacity in about half the hours (`data/outturn/ic_flows_hourly_2025.csv`).
* **2025 back-cast (seed 42), checks:**
  * partial-flow share: Belgium 0.10 -> 0.60 (0.54), Netherlands 0.11 -> 0.61 (0.47), Denmark 0.12 -> 0.54 (0.73);
  * gross imports 47.6 -> 43.1 TWh (43.8), exports 21.2 -> 17.3 (14.7);
  * day-ahead negative hours 197 -> 175 (IMRP 168), intraday 60 -> 194 (MID 244).
* **Ramp limits** (`ic_ramp`, config `IC_RAMP_MW_PER_H`; sourced, and visible as ceilings in the 2025 flows):
  the Irish links 600 MW/h to 2024 and 900 from 2025 (default); North Sea Link 450 MW/h as an option ("all"), since
  applying it after the clearing makes negative prices where NSL was the marginal block.
* **North Sea Link on losses only** (`ic_implicit_spread` "losses") is an option; the default keeps the GBP 12 spread.
* **Left:** the neighbours' prices do not respond to the flow (SEM, NO2), so the Irish links stay at full export in 55 %
  of hours (17 %).

### Short-run markets on fundamentals and like-for-like outturn (29-30 Nov 2026)

* **Defaults now from fundamentals and behaviour:** Balancing Mechanism offers `best_response` (pay-as-bid
  equilibrium on sourced costs; `observed` kept), constraint offers `equilibrium` (`cost` kept).
* **Like-for-like outturn:**
  * Elexon's MID is near-delivery intraday trading, not a day-ahead price (MIDS: day-ahead auction weighted 0).
  * The day-ahead comparator is LCCC's IMRP (EPEX and N2EX day-ahead auctions; `data/outturn/imrp_hourly.csv`).
  * The intraday price is compared with MID, and imbalance - intraday with system price - MID.
* **Intraday:**
  * explicit continental links re-trade intraday at the neighbour's price +/- GBP 2 (`ic_intraday`);
  * North Sea Link is fixed;
  * storage values energy at its water value (`intraday_storage_value`).
* **Back-cast years:** the daily gas price (ONS System Average Price; `gas_shape`).
* **Closure:** a forward-looking agent decision (`DecisionMaker.closure`); the earlier rule closed 21.9 GW of
  CCGT in one year in the competitive benchmark.
* **Balancing Mechanism from fundamentals:**
  * One offer per unit for energy balancing and constraint actions (`bm_single_offer`; BSC Section Q). Elexon's
    stacks show identical prices for a unit's flagged and unflagged acceptances in a period.
  * Hot gas units can be synchronised through the BM (`bm_starts`): SEL cost, a start over the 6-hour minimum
    zero time.
  * Start-up fuel in start costs (`START_FUEL`, WWSIS-2), priced at the year's fuel and carbon.
  * Storage's BM energy is settled at its water value.
* **Network stage:**
  * Intraday and BM interconnector trades are in its injections. The redispatch was not energy-balanced
    before (2025: turn-up 15.9 against turn-down 10.3 TWh).
  * NESO counter-trades on the interconnectors (`constraint_ic_trades`). 2025: turn-up 6.6 TWh (NESO 6.3);
    net imports after balancing 29.8 TWh (29.1).
* **Biomass:**
  * Sourced fuel cost by year from Drax's accounts (was an unsourced GBP 25/MWh of fuel), efficiency 39 %.
  * Drax's ROC-capped unit as merchant. 2025 day-ahead mean 77.6 against IMRP 80.7 (was 74.7).
* **Elexon system-price stacks** (`scripts/elexon_stack_*.py`): who sets the price and at what level.
* **Scorecards:**
  * `scripts/short_run_scorecard.py`: price, volume and cost by market against outturn, using NESO balancing
    costs and volumes by category;
  * `scripts/future_scorecard.py`: 2030-2050 against published projections and consistency checks;
  * forward market against LCCC's BMRP.

### Gap hunt against 2021-2025 outturn (29 Nov 2026; branch `roadmap/constraint-volume`)

Each change has a source or a data check; see [docs/evidence.md](docs/evidence.md).

* **Network stage:**
  * B7a (north England, NESO group HARSPNBLY) added.
  * Wind plant in Scottish zones takes the Scottish wind series (regional shapes in the profiles).
  * CfD units bid their contract value (strike - price) by default (`cfd_bm_bid`).
  * 2025: wind turned down 6.9 -> about 9.3 TWh (outturn 10.2), split offshore/onshore 5.0/4.3 (6.2/3.9).
* **Starting fleet:**
  * CfD contracts matched to stations by project (LCCC, `data/fleet/cfd_stations.csv`).
  * A plant is merchant until its CfD starts (`Plant.cfd_start`); Seagreen and Moray West were merchant in 2025.
  * Heat-led CHP CCGTs (DUKES flag) are must-run at 0.30 of capacity (1,188 MW).
* **Inertia:**
  * Inertia from demand and embedded generation: 14.4 + 1.64 GVA.s per GW, from NESO market-provided
    inertia less transmission plant; checked on 2024.
  * NESO keeps plant on in the Balancing Mechanism after the day-ahead market (`neso_actions`).
  * 2025: plant forced on 2.2 -> 0.01 GW.
* **Interconnectors:**
  * GB-SEM links have no day-ahead allocation and are coupled only intraday (`INTRADAY_ONLY_IC_MARKETS`).
  * Explicit capacity holders nominate at variable cost, since capacity is sunk (`IC_NOMINATION_COST` £2).
* **Offers:** wind and solar offer and bid net of REGO value (`REGO_PRICE`).
* **Balancing Mechanism markups:** pay-as-bid markups one a day by default (`bm_markup_period`: day, hour, year),
  from how often GB CCGTs reprice (Elexon BOD). 2025 constraint premia £0.52bn (LCP £0.54bn).
* **Evidence register:** `docs/evidence.md` records every sourced number and data check.
* **Open:**
  * exports too high;
  * prices about 6 % low in 2023-25;
  * negative-price depth (model -£0.5 against -£10.8);
* **Checked and closed:** flows against the price difference match outturn link by link (an earlier figure was a
  bug in the check script).

### Self-dispatch (29 Nov 2026; branch `roadmap/self-dispatch`)

* **Constraint actions from behaviour:** `constraint_offers` ("cost" default, "observed", "equilibrium").
  The equilibrium is a pay-as-bid equilibrium within each network zone: each firm marks up against the
  volume only its zone can provide. 2025: CCGT offers at 1.27 x SRMC against 1.29 measured, and constraint
  cost £1.71bn against £1.83bn. Provisional: the model has about two thirds of the real-time constraint
  volume. `Policy.bm_tclc` (Ofgem's TCLC as full compliance, off by default) and `constraint_markup_cap`.
* **Stage 3:**
  * suppliers buy their forecast plus a 55 MW long bias day-ahead and hold it to real time (Ofgem 2018);
  * EDF, SSE, Drax and ScottishPower hedge their own supply books from their own generation, off the forward
    market (an upper bound), with dispatch unchanged;
  * new decision `supply_policy`; scenario keys `supplier_long_bias` and `vertical_integration`.
* **F1 metrics table** (`ukabm/metrics.py`, `docs/metrics.md`): every run reports
  * system cost;
  * consumer bills (wholesale, levy, BSUoS, fixed charges, household bill);
  * emissions;
  * security of supply;
  * risk (CfD output share, return cover of new build, consumer risk share across seeds).

  Gap batches write `results/gap_metrics.csv`.
* **Planner held to the agents' target** (README item 10a):
  * `planner_target` ("none" | "emissions" | "emissions_period" | "pathway") and `planner_emissions`
    ("realised" | "evaluated");
  * emissions as a PyPSA CO2 GlobalConstraint, the pathway as minimum capacities;
  * 2025–2035, seed 1: the pathway explains 43 % of the gap; against the pathway corner the investment gap
    is about zero;
  * the emissions-matched corner is scored on both sides at the cap's shadow CO2 price
    (`evaluate(..., co2_adder=)`); `planner_emissions` defaults to "evaluated".

* **Stage 1:** firms commit thermal plant on their own day-ahead price forecasts and trade the residual
  on the exchange (decision `exchange_policy`); scenario key `dispatch` ("self" default, "central").
* **Stage 2:**
  * imbalance traders (`ImbalanceTrader`, decision `niv_policy`, scenario `niv_traders`);
  * cross-border flows fixed at gate closure (NESO trades with neighbouring operators in real time on
    every link);
  * Balancing Mechanism offers by regime (`Policy.bm_offer_regime`): `observed` (default: measured GB levels),
    `fundamentals` (sourced costs; storage at its water value from a daily LP), `best_response` (pay-as-bid
    equilibrium, `ukabm/bm_equilibrium.py`, decision `bm_markup`), `cost`; `bm_policy` gains `offer_share`
    and `bid_share`; SO-to-SO trades at £35 (was £20);
  * `INTRADAY_ERROR_SHARE` 0.3 → 0.31;
  * new data: `data/outturn/mid_<year>.csv` (Elexon MID, half-hourly, 2021–2025);
  * new records: `imbalance_spread_short`, `imbalance_spread_long`, `niv_position_mw_mean`,
    `niv_imbalance_cut`, `niv_profit_m`.

### Re-calibration of the short-run markets (29 Nov 2026; branch `roadmap/recalibration-g`)

* **Interconnector traders** nominate after plant commitment, the flow a coupled market would give on
  their own forecasts (was: full capacity whenever the forecast spread beat the trading cost, from the
  pass before commitment).
* **`INTRADAY_ERROR_SHARE` 0.5 → 0.3**, calibrated on 2025 Elexon net imbalance volume. New data:
  `data/outturn/system_prices_<year>.csv` (Elexon, 2021–2025).
* **Reserve sized on forecast error:** `RESERVE["forecast_z"] = 2.75` (NESO Dynamic Reserve Setting),
  with `vre_share` now 0.
* **PPAs:**
  * wind and solar past its support counts as route-to-market volume;
  * pay-as-produced PPA plant offers at minus its PPA price;
  * `PlantView` gains `ppa_price` and `ppa_end`.
* **Back-cast table** gains the imbalance volume and price against Elexon.

### Short-run markets (roadmap group G, 28 Nov 2026; branches `roadmap/56-*` to `roadmap/58-59-intraday-volumes`)

Coarse first versions of every item, each choice an agent decision through `DecisionMaker`:
* reserve and response market (item 56);
* plant inflexibility and inertia, with battery charging removed from the demand profiles (item 57);
* forecast error, intraday, balancing, imbalance settlement and BSUoS (item 58);
* explicit interconnector allocation (item 61);
* suppliers, forwards and PPAs (item 59);
* uncertain futures (item 35).

The optimum is evaluated in two stages, with linearised unit commitment and the inertia constraint.
The convergence benchmark keeps textbook conditions in the short-run markets.

**Every annual result differs from the foundations model.** The gap is re-measured in `docs/gap.md`.
The fixed network charge in the retail price drops from £70 to £58/MWh now that BSUoS is modelled.

Changes on the branch `foundations/implementation` relative to `main` (merge commit 8cd61b6).

**Breaking changes, in short.** A model built with default settings is a different model from the one
on `main`: firms bid and invest on their own expectations, the government tracks capacity targets
within a budget, the system operator sets the Capacity Market target from the reliability standard,
the firms are twelve real companies and groups with their actual plants, the starting fleet has real
vintages and a contracted pipeline, demand and other exogenous inputs follow a NESO FES 2025 pathway,
and costs, hurdle rates and hourly profiles come from new published and measured sources. Every
annual result differs from `main`. An unknown scenario key now raises an error, Mesa is a required
dependency, and Python 3.11 or later is required. The benchmark scenario `legacy_rules` restores the
earlier decision rules, firms and fleet, but on today's data, so it does not reproduce earlier numbers.

### Added

* **Exogenous drivers from NESO FES 2025** (`ukabm/drivers.py`, `data/fes/fes2025_drivers.csv`;
  scenario key `fes_pathway`, default "Holistic Transition", "none" for the earlier assumptions):
  growth of demand other than EVs, heat pumps and electrolysis; EV stock and energy; electrolyser,
  interconnector, nuclear and pumped-hydro capacity; and the government's wind and solar targets.
  Heat pumps remain the households' choice.
* **Government tender for gas CCS and hydrogen power** (`GBMarketModel.dpa_round`, `Policy.dpa_enabled`):
  the government contracts the capacity of its FES pathway and pays each project its missing money,
  standing for Dispatchable Power Agreements and the hydrogen-to-power business model.
* **Build-rate limits for firms** (scenario key `agent_build_limits`, default on): CfD awards, Capacity
  Market new build and merchant projects coming online in one year are limited by
  `config.PLANNER_BUILD_MW_PER_YEAR`, as in the planner. Scenario key `build_limits` overrides the limits
  for the planner and the firms together; `scripts/run_gap.py` adds a "pathway limits" sensitivity
  (onshore wind and solar held to the highest FES 2025 pathway).
* **Twelve firms with real portfolios** (`data/fleet/firms.csv`, `owners.csv`; scenario key `firms`:
  "real" or "stylised"): seven named companies and five groups own the plants their companies own in
  the DUKES station list. Traits come from five firm types, each with the technologies it invests in;
  firms bid only for those.
* **Real starting fleet and contracted pipeline** (`scripts/build_fleet.py`, `data/fleet/fleet_2025.csv`,
  `pipeline_2025.csv`; scenario key `fleet`: "table" or "random"): vintages, zones, owners and support
  schemes from DUKES 2026 and the CfD register; 32 GW of wind and solar contracted but not built.
* **Open hourly profiles for 2021–2025** (`scripts/build_profiles.py`, `data/profiles/`): GB demand,
  separate onshore and offshore wind (available output, metered plus Balancing Mechanism turn-down)
  and solar, from NESO and Elexon open data, checked against DESNZ and NESO figures.
* **Capacity factors of new wind and solar by online year** (`config.NEW_BUILD_CF`, scenario key
  `new_build_cf`): measured on farms built since 2020, then DESNZ's assumptions to 2040.
* **Technology cost paths by commissioning year** (`config.COST_PATHS`, `data/parameters/cost_paths.csv`,
  `scripts/build_costs.py`) from DESNZ *Electricity Generation Costs 2025*, with financing during
  construction over a build lag (`config.BUILD_LAG`). `data/history/desnz_generation_costs.csv` holds
  the 2013–2025 editions.
* **Technology hurdle rates** (CEPA 2025 for DESNZ) and a 1.5-point merchant uplift
  (`config.HURDLE_RATE`, `MERCHANT_UPLIFT`, `hurdle_rate`); a firm's cost of capital shifts them.
* **Operating back-cast 2021–2025** (`scripts/run_backcast.py`, `results/backcast.md`): each year on its
  own weather, fleet (`config.fleet_mw`), neighbour prices and money-of-the-day fuel and carbon prices
  (`Policy.history_basis`, `Fuels.history_basis`). Historical inputs in `data/history/` with
  `scripts/build_history.py`; neighbour prices for 2021–2025; outturn for 2021–2023.
* **Coal and "other" (waste, CHP) plant** for historical years and the 2025 mix; nuclear and "other"
  offer as must-run.
* **Offers by support terms and a stepped scarcity mark-up** (`config.RO_BANDS`, `CFD_FROM_AR4_OFFER`,
  `SCARCITY_STEPS`; scenario key `scarcity_adder`: true, "ordc" or false).
* **Reserve and response in the planner and the evaluator** (`config.RESERVE`, scenario key `reserve`;
  "reserve off" and "reserve × 2" sensitivities in `scripts/run_gap.py`).
* **Planner day sample with extreme days** (`config.PLANNER_EXTREME_DAYS`, `planner.sample_days`).
* **Firm panel and auction table**: `GBMarketModel.firm_panel()` (a Mesa `DataCollector`, one row per
  firm and year) and `GBMarketModel.auctions()` (one row per auction pot and year); plants carry the
  route by which they were built.
* **Scenarios as TOML** (`ukabm/data/scenarios.toml`): users can keep their own file and load it with
  `get_scenario(name, file=...)`. Benchmarks `legacy_rules` and `competitive_benchmark`.
* **Checks against observations**: `scripts/check_auctions.py` (first CfD round against AR7, first T-4
  against 2029/30; `results/auction_check.md`), `scripts/replay_cfd_rounds.py` (every cleared CfD strike
  since 2015 against the official levelised cost of the day; `results/cfd_rounds_replay.md`) and
  `scripts/compare_pathways.py` (future years against FES 2025, the CCC and Clean Power 2030;
  `results/pathways_comparison.md`). `docs/calibration.md` records what is sourced, what is calibrated
  on 2025 and what the checks show.
* **Planner sensitivity** (`scripts/run_planner_sensitivity.py`, `results/planner_sensitivity.*`) and the
  foundations review (`docs/review_2026-11_foundations.md`, literature review sections 4–8).
* **Reference documentation**: data register (`docs/data.md`), parameter register
  (`docs/parameters.md`), ODD+D model description (`docs/odd.md`), disclosure of AI use
  (`docs/ai_use.md`), `CITATION.cff`, `CONTRIBUTING.md` and this changelog.
* New columns in the annual results, among them generation and capacity of coal and "other",
  `cap_electrolyser`, `peak_demand_gw` and `hours_zero_or_less`.

### Changed

* **Default decision makers** (`config.DEFAULTS`): `decision_logic` "expectations" (was "rules"),
  `government` "targets" (was "fixed"), `system_operator` "standard" (was "formula"), which adds a T-1
  Capacity Market auction each year.
* **Default firms, fleet and drivers**: `firms` "real", `fleet` "table", `fes_pathway` "Holistic
  Transition", `agent_build_limits` true. Firms have new names (RWE, SSE, …); a `decision_logic`
  table keyed by the old names (IntegratedUtility, MerchantIPP, …) applies only with
  `firms = "stylised"`.
* **Merchant investment order**: the order in which firms are asked is drawn again before every
  decision (`merchant_order` "redraw"; "fixed" keeps the earlier one order per year).
* **Scarcity pricing**: `scarcity_adder: true` now means the stepped curve on the de-rated margin; the
  earlier operating-reserve formula is `scarcity_adder: "ordc"`.
* **Default profile**: the open NESO/Elexon profile of the weather year replaces the ESPENI-derived
  profile, which is used only with `PyPSAGBData(profiles="espeni")`.
* **Unknown scenario keys raise `ValueError`**, also inside the `policy`, `fuels`, `reserve` and
  `multienergy` sub-tables. Valid keys are listed in `ukabm.scenarios.SCENARIO_KEYS`.
* **Python ≥ 3.11** (`requires-python`, for `tomllib`); **Mesa is a required dependency** (the fallback
  shims are removed).
* **Inputs**: capital and fixed costs of wind, solar and gas plant from DESNZ EGC 2025 (fixed O&M now
  includes insurance and connection and use-of-system charges); CfD bids use technology hurdle rates
  instead of the firm's WACC less 2.5 points; risk aversion is zero for every firm type (risk is in the
  rates); `INITIAL_FLEET_MW` re-based on DUKES 2026 (for example batteries 6.4 GW, solar 20.3 GW);
  battery service pots re-based so that revenue per MW on the 2025 fleet is unchanged; existing gas
  plant closes on age at 40 (CCGT) or 45 (OCGT) years; 2025 gas and carbon prices set to outturn
  (£29.4/MWh_th and £65/t, 2024 prices); AGR closures moved to March 2030; biomass 3.0 GW at 0.78
  availability, hydro at 0.26; Capacity Market de-rating factors from NESO's 2030-31 T-4 auction.
* **Demand after 2025** follows the FES pathway instead of 0.3 % a year; interconnector capacity is
  raised to the pathway's after 2030.
* **Benchmark `competitive_benchmark`**: five identical stylised firms that may build any technology,
  and no government tender for gas CCS or hydrogen power.
* **`scripts/compare_outturn.py`** runs 2025 on its own weather year, as the back-cast does.
* **Network stage**: plants of one zone with identical bids and offers are merged before the
  redispatch LP and the result shared pro rata (same result, far fewer generators).
* **Results**: every annual result differs from `main`. All results in `results/` and the numbers
  quoted from them in `README.md`, `docs/gap.md` and `docs/calibration.md` were produced on this
  branch, on the code as committed: back-cast, auction check, CfD rounds replay, pathway comparison,
  scenarios (seed 42), ensembles (seeds 1–5), the gap batch (baseline seeds 1–3, other runs seed 1)
  and the convergence test (seeds 1–3).

### Fixed

* **Capacity Market clearing.** `cm_auction` stopped at the first offer that did not fit under the
  demand curve and priced from the curve at that point, so cheaper offers behind a large block were
  rejected and the price was too high whenever more was offered at zero than the curve buys. It now
  clears where supply crosses the curve; existing plant tied at the clearing price shares what is
  left pro rata. (Also on `main`.)
* **Capacity Market agreements of existing plant** were overwritten by the next year's T-4 before
  their delivery year, so from 2029 existing plant was not paid for agreements it had won and the
  T-1 bought the capacity again. Agreements are kept by delivery year (`Plant.cm_years`,
  `cm_share`, `cm_award`). (Also on `main`.)
* **Plant whose CfD or RO has ended** is eligible for the Capacity Market and is no longer counted as
  supported (`Plant.scheme`, `Plant.supported`).
* **The planner's build limits** are net of the contracted pipeline, year by year, as the firms' are.
* **Merchant investment under build limits.** A firm whose best technology had no build room left for
  its online year was skipped instead of taking its next-best option, so with identical firms merchant
  investment stopped for the year. Technologies without build room are now left out of the firm's
  options (found by the convergence test).
* **Biomass conversions**: RO to 2026 (was 2032–36), then the low-carbon dispatchable CfDs of
  2027–2030 with output limited to a load factor of 0.27 (`config.BIOMASS_CFD`).

* `market.clear` no longer floors every hourly price at zero; prices can be negative where negative
  offers are marginal.
* The first firm drawn in a year no longer takes every merchant project until its NPV or budget runs
  out (foundations review F9).
* The planner's day sample now includes the days with the highest net-load peak and mean, so plans are
  no longer short of firm capacity on the full year (foundations review F3).
* Onshore and offshore wind no longer share one hourly shape scaled by a factor (foundations review F1).
* Offshore wind CfD bids are no longer £25–40/MWh below the AR7 result for want of connection and
  use-of-system charges in fixed costs. (The first modelled round now clears about 20 % above AR7 for
  offshore wind; see `results/auction_check.md`.)
* The planner and evaluator now hold the reserve and response the agents' batteries are paid for, so
  those batteries are no longer counted as pure cost in the gap (README roadmap item 9).
* The bundled default profile is no longer derived from a non-commercially licensed source (ESPENI,
  CC BY-NC 4.0); the file itself is still in the repository (see `docs/data.md`).
