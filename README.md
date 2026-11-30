# The Visible Hand

*Planning and markets in GB's energy system: an agent-based model of GB electricity markets, set against a
least-cost plan.*

> Adam Smith's invisible hand coordinates through prices. Coase asked why we ever coordinate any other way;
> Chandler's *The Visible Hand* showed that where assets are large, interlocked and long-lived, deliberate
> coordination often wins. Power systems are the textbook case. This model asks how much visible hand GB's
> energy system needs: many market actors are set against a least-cost plan, and every decision can be moved
> between the two.

*Formerly `pypsa-gb-abm`. The Python package is still `ukabm`; it will be renamed `visible_hand`.*

A Python (Mesa + PyPSA) agent-based model of the **GB electricity market**: hourly operation (offers,
dispatch, prices) and annual investment (CfD rounds, Capacity Market auctions, merchant projects) by
twelve firms with the plants their companies own, a government and a system operator, compared with a
least-cost plan for the same system. It is linked to [PyPSA-GB](https://github.com/andrewlyden/PyPSA-GB)
for the zonal network and for market rules and data, and has **multi-energy coupling** to heat
(household heat-pump agents), gas networks, EVs and hydrogen.

**Research question** ([docs/research_question.md](docs/research_question.md)): *in GB's mix of planning
and markets across electricity, heat and hydrogen, how does the split of each decision between central
bodies and market actors, within and across energy vectors, shape cost, bills, emissions, security of
supply and who bears risk, and which split works best?* GB is neither planned nor a market: the
government sets CfD volumes from a pathway, NESO sets the Capacity Market target and plans the network
and (from 2026) siting, and firms invest, bid, self-dispatch and trade. Every one of those choices is an
agent decision here, so each can be moved between central and market by changing that agent's rule: in
effect, the market arrangements reviewed in REMA together with the planning side. The least-cost plan
(the all-central corner) is one reference point; the gap to it is one of five metrics.

> ⚠️ Research prototype. The operating model is calibrated on 2025 and checked on 2021–2024; the first
> auctions and the 2030–2050 fleet are compared with the auctions held and with published pathways, and
> nothing is fitted to them ([how parameters are set and checked](docs/calibration.md)). Numbers are not
> forecasts. See [assumptions](docs/assumptions.md).

* Design: [model design](docs/model_design.md) · [description by the ODD protocol](docs/odd.md) ·
  [assumptions & limitations](docs/assumptions.md)
* Evidence: [evidence register](docs/evidence.md) (every sourced number and data check, and what the model does with it) · [calibration and checks](docs/calibration.md) · [parameter register](docs/parameters.md) ·
  [data register and licences](docs/data.md)
* Question: [the mix of planning and markets](docs/research_question.md) · [the gap to the all-central
  corner](docs/gap.md) · [self-dispatch](docs/self_dispatch.md) · [roadmap: what the model is missing](docs/roadmap.md)
* Reviews: [foundations review](docs/review_2026-11_foundations.md) (how the model compares with other
  approaches; a table at its top says what was done about each finding) · [code review](docs/review_2026-11.md)
* Research: [literature review](docs/research/literature_review.md) ·
  [what this model takes from other models](docs/research/what_we_take.md) ·
  [capability-vs-challenge matrix](docs/research/capability_matrix.md) ·
  [gap analysis](docs/research/gap_analysis.md)
* Project: [changelog](CHANGELOG.md) · [contributing](CONTRIBUTING.md) · [citation](CITATION.cff) ·
  [use of AI tools](docs/ai_use.md)

## Quick start
```bash
pip install -e .            # Python >= 3.11; numpy pandas scipy matplotlib mesa pypsa highspy
pytest -q                   # 125 tests, about 14 minutes (they include planner solves)
python scripts/run_scenarios.py baseline --end 2030      # ~1 min
python scripts/run_scenarios.py                          # all 6 scenarios 2025-2050 (~3 min each)
python scripts/run_backcast.py                           # 2021-2025 against GB outturn -> results/backcast.md
python scripts/check_auctions.py                         # first CfD round and T-4 against AR7 and 2029-30
python scripts/compare_pathways.py                       # 2030-2050 against FES, CCC, Clean Power 2030
python scripts/run_ensemble.py                           # baseline, no_cfd, heat_push x 5 seeds
python scripts/run_gap.py                                # optimal vs emergent: planner, ladder, levers (hours)
python scripts/run_convergence.py                        # convergence test: competitive benchmark vs the optimum
python scripts/run_planner_sensitivity.py                # the optimum under other build limits, VoLL, carbon value, cost of capital
python scripts/make_plots.py                             # -> docs/figures/
python scripts/build_docs.py --open                      # README and docs/ as HTML in a browser (pip install markdown)
pip install -e .[viz] && solara run ukabm.dashboard      # interactive dashboard: step the model live, compare saved runs, short-run markets
# rebuild the inputs from their sources (public data, no key)
python scripts/build_profiles.py 2024                    # hourly demand, wind, solar from NESO and Elexon
python scripts/build_fleet.py                            # starting fleet, owners and pipeline from DUKES and the CfD register
python scripts/build_costs.py                            # technology costs from DESNZ generation costs
python scripts/build_history.py                          # annual fuel, carbon and power prices 2010-2025
python scripts/fetch_outturn.py 2021 2022 2023 2024 2025 && python scripts/fetch_neighbour_prices.py 2024
# optional: rebuild the PyPSA-GB snapshot / run on a live clone
python scripts/extract_pypsagb_snapshot.py /path/to/PyPSA-GB
python scripts/run_scenarios.py baseline --pypsa-gb /path/to/PyPSA-GB
```
```python
from ukabm import GBMarketModel, get_scenario
m = GBMarketModel(get_scenario("heat_push"), end=2040, seed=1)
df = m.run()            # annual metrics: prices, mix, emissions, policy costs, HP/EV stock, gas tariffs
m.firm_panel()          # one row per firm and year: profit, capacity by technology, MW committed by route
m.auctions()            # one row per auction and year: CfD pots, Capacity Market, government tenders

sc = get_scenario("baseline")
sc["fes_pathway"] = "Falling Behind"        # exogenous drivers from another FES 2025 pathway
sc["policy"] = {"hp_grant": 10000.0}        # any key the model does not read raises an error
legacy = get_scenario("legacy_rules")       # the model as it was before November 2026
```

## Layout
```
ukabm/config.py        technologies, costs, hurdle rates, policy parameters, defaults (docs/parameters.md)
ukabm/agents.py        firms (Mesa agents) and their plants
ukabm/decisions.py     decision interface: DecisionMaker; ExpectationBids (default), RuleBased; registry
ukabm/observations.py  what a firm may know (Observation), action spaces, rewards (Outcome)
ukabm/institutions.py  government (CfD round settings; targets | fixed | least_cost | bills | political), system operator
ukabm/market.py        vectorised hourly clearing, scarcity mark-up, storage arbitrage, valley-filling
ukabm/model.py         GBMarketModel: annual loop, auctions, tenders, settlement, investment, firm panel
ukabm/drivers.py       exogenous drivers from a FES 2025 pathway
ukabm/multienergy.py   HeatModule (household agents), GasNetworkModule, EVModule, HydrogenModule
ukabm/network.py       BM-style redispatch (bids/offers) on the PyPSA-GB zonal network, ETYS boundary limits
ukabm/data/pypsagb.py  data adapter: PyPSA-GB snapshot, profiles, fleet tables
ukabm/scenarios.py     scenarios from ukabm/data/scenarios.toml, validated
ukabm/outturn.py       model-vs-outturn comparison
ukabm/ensemble.py      multi-seed runs (run_ensemble, parallel) and per-year bands
ukabm/costs.py         system-cost accounting shared by every run (resource cost; transfers cancel)
ukabm/planner.py       the optimum: PyPSA multi-period capacity expansion; least-cost evaluator dispatch
ukabm/gap.py           optimal vs emergent: gap runs, investment/operation split, ladder of agent frictions
ukabm/dashboard.py     Solara dashboard: live run with policy levers, saved scenarios, optimal vs emergent, short-run markets
data/                  profiles, fleet, parameters, history, fes, outturn, external, pypsagb_snapshot (docs/data.md)
```

## Checks against data (nothing is fitted to these)
Operating back-cast, each year on its own weather, fleet and prices; only 2025 was used for calibration
([full table](results/backcast.md), [how parameters are set](docs/calibration.md)):

| model / outturn | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| mean price against day-ahead baseload (£/MWh) | 105 / 127 | 179 / 212 | 89 / 97 | 71 / 76 | 79 / 84 |
| wind and solar before curtailment (TWh) | 76 / 76 | 92 / 94 | 94 / 97 | 103 / 105 | 111 / 115 |
| gas after redispatch (TWh) | 114 / 107 | 125 / 111 | 98 / 87 | 81 / 73 | 86 / 77 |
| net imports (TWh) | 17 / 25 | −15 / −4 | 12 / 23 | 25 / 33 | 20 / 29 |
| carbon intensity after redispatch, NESO basis (g/kWh) | 177 / 187 | 199 / 183 | 159 / 151 | 134 / 128 | 136 / 130 |
| price p05 / p95 (£/MWh), model | 28 / 131 | 75 / 215 | 12 / 119 | 9 / 101 | 11 / 108 |
| price p05 / p95 (£/MWh), outturn (Elexon MID) | 42 / 249 | 61 / 400 | 21 / 161 | 9 / 111 | 9 / 123 |
| hours with a negative price | 43 / 33 | 25 / 66 | 123 / 214 | 97 / 248 | 73 / 244 |

Since item 57 (plant inflexibility, system inertia, battery charging out of demand) the cheap end of the
price distribution and negative prices appear; net imports are now too low and gas too high after
redispatch ([docs/calibration.md](docs/calibration.md)).

The first auctions of a run that starts in 2025, against the auctions held ([results/auction_check.md](results/auction_check.md)):

| | model (median of 5 seeds) | held |
|---|---|---|
| CfD strike, offshore wind (£/MWh, 2024 prices) | 105 | 91 (Allocation Round 7) |
| CfD strike, onshore wind | 56 | 72 |
| CfD strike, solar | 65 | 65 |
| Capacity Market T-4 for 2029 (£/kW) | 12 | 27 |

Why the auctions are a check and not a target: over the seven rounds held, the cleared offshore wind
strike has been anywhere from 0.42 to 1.75 times the official levelised cost of the day
([results/cfd_rounds_replay.md](results/cfd_rounds_replay.md)).

The baseline in 2030–2050 is inside the range of the four FES 2025 pathways on fleet and demand, with
three exceptions: heat pumps (6 million homes in 2050 against 9–24 million), offshore wind in 2030
(33 GW against 36–48 GW) and batteries to 2035 ([results/pathways_comparison.md](results/pathways_comparison.md)).

## Optimal versus emergent: the gap (illustrative)
The same system solved two ways: the agents (many actors, today's market design) and a PyPSA
multi-period least-cost plan (one planner, perfect foresight, 3.5 %), both costed by one least-cost
dispatch over 8,760 h, both holding the same reserve and response requirement
([method and results](docs/gap.md)). Present value of system cost 2025–2054, £bn, for the seed with
the median gap; the baseline on seeds 1–3 [range], other runs on seed 1:

**The two corners over the full horizon (batch of 29 Nov 2026; code before the 30 Nov short-run
work, to be re-run):**
* **Free planner:** the gap is £103bn [98–108], 23.6 %.
* **Planner held to the pathway's capacity:** the gap is £1bn [−9 to 6]. The pathway costs
  £92–117bn more than the free plan, and the agents deliver it at about that cost.
* **Planner held to the agents' emissions:** the gap is £104bn [99–109]. It meets the cap mostly by
  dispatch, with close to the free planner's fleet.

So on this model the gap is the pathway's choice of technologies, not the market's delivery of it.
The model is copperplate with one weather year, so it does not see the network, siting or
weather-security reasons for that choice ([docs/gap.md](docs/gap.md)).

**After the re-calibration of the short-run markets (29 Nov 2026):** baseline **£106bn [102–111], 25.1 %**
(investment 71, operation 35), convergence 11.1–12.7 %. The changes: interconnector traders forecast
the committed market (the 2025 back-cast mean price is £78 against £80 outturn), the intraday share of
forecast error is set on 2025 Elexon imbalance volumes, reserve is sized on forecast error (NESO's
Dynamic Reserve Setting), and PPAs are sourced. Details, the table and what is left open:
[docs/gap.md](docs/gap.md). The table below is from before the re-calibration.

**With the short-run markets (roadmap group G, 28 Nov 2026):** every item has a coarse first version,
and every choice in it is an agent decision:
* reserve and response;
* inflexibility and inertia;
* forecast error, intraday, balancing and BSUoS;
* explicit interconnector allocation;
* forwards and PPAs;
* an uncertain future.

The baseline is on seeds 1–3; each item switched off is on seed 1, against the baseline's £103bn on that
seed.

| run | optimal | agents | gap | of which investment / operation | gap % |
|---|---|---|---|---|---|
| baseline (full agents) | 420 | 528 | 108 [103–112] | 70 / 37 | 25.6 |
| item 56 off: fixed ancillary pot | 428 | 525 | 96 | 64 / 33 | 22.5 |
| intraday off | 429 | 532 | 103 | 65 / 38 | 24.0 |
| item 57 off: no inflexibility | 421 | 506 | 85 | 62 / 24 | 20.3 |
| item 58 off: no forecast error or balancing | 425 | 517 | 92 | 78 / 14 | 21.6 |
| item 61 off: every link coupled (caveat in docs/gap.md) | 429 | 538 | 109 | 65 / 44 | 25.4 |
| item 35 off: the central future | 427 | 528 | 101 | 61 / 40 | 23.6 |
| competitive_benchmark (convergence test) | 424 | 472 | 49 [48–53] | 23 / 25 | 11.5 |

* **The gap rises from £83bn to £108bn, and almost all of the rise is operation** (£12bn to £37bn):
  * the agents handle forecast error, commitment and balancing with heuristics, which the optimum
    re-dispatches exactly;
  * inflexibility (£18bn) and balancing (£11bn net) are the largest items;
  * part of the inflexibility item comes from the yardstick, whose linearised unit commitment is
    cheaper than any real schedule.
* **Batteries fall to 16 GW in 2050** (36 GW on the foundations model; the optimum builds 5 GW), now that
  a reserve market and balancing revenue replace the fixed pots.
* **The convergence test still fails: 11.4–12.5 %**, with textbook conditions also in the short-run
  markets. The merchant firms build 28 GW of batteries and 19 GW of CCGT against the optimum's 5 and 7,
  and no gas CCS against 10 GW. Operation is half the gap. Until it passes, read the headline gap as an
  upper bound on the cost of the market design.
* **PPAs:** no PPA is signed under the default rules, so the PPA market fails the volume check. It is
  on the list for the single re-calibration, with balancing premiums, the mean price (£45/MWh from
  2035) and reserve sizing on forecast error.

On the foundations model (before group G) the baseline gap was £83bn [82–84], 19.9 %. The scenario
runs there (no_cfd £42bn, the pathway limits £65bn, the previous decision rules £62bn, and others)
and what they show are in [docs/gap.md](docs/gap.md); they have not been re-run with the short-run
markets.

The first measurement (£32bn, 10 %, on the model before November 2026, with fixed CfD volumes and
stylised firms) is kept in the history of [docs/gap.md](docs/gap.md); the numbers are not comparable.

The figures below are from the foundations model and are not yet regenerated:

![gap over time](docs/figures/gap_over_time.svg)
![gap ladder](docs/figures/gap_ladder.svg)

## Scenario results (illustrative)
Ensembles, median [min–max] of seeds 1–5 ([results/ensemble_summary.md](results/ensemble_summary.md)). Seeds vary
agent and path draws, not weather, demand, fuel or carbon paths.

| scenario | price 2030 (£/MWh) | price 2050 (£/MWh) | CI 2050 (g/kWh) | loss of load 2025–50 (h) | heat-pump homes 2050 (m) | offshore wind 2050 (GW) | batteries 2050 (GW) |
|---|---|---|---|---|---|---|---|
| baseline | 83 [83–84] | 32 [31–32] | 1.9 | 0 | 6.0 [5.1–6.3] | 103 | 36 [36–37] |
| heat_push | 91 [90–96] | 45 | 4.6 [4.5–4.6] | 136 [132–154] | 26.9 [26.5–27.0] | 103 | 40 |
| no_cfd | 95 [94–95] | 77 [76–77] | 10.8 [10.5–10.9] | 19 [14–26] | 5.8 [5.0–6.0] | 26 | 28 [24–30] |

All scenarios, seed 42:

| scenario | price 2030 / 2050 (£/MWh) | CI 2050 (g/kWh), direct (NESO basis) | loss of load 2025–50 (h) | heat-pump homes 2050 | batteries 2030 / 2050 (GW) | unabated gas 2050 (GW) |
|---|---|---|---|---|---|---|
| baseline | 83 / 32 | 2 (5) | 0 | 6.1 m | 14 / 36 | 7 |
| high_carbon (£300/t in 2050) | 89 / 37 | 2 (5) | 0 | 5.9 m | 14 / 46 | 7 |
| no_cfd | 95 / 77 | 11 (21) | 27 | 6.0 m | 10 / 29 | 18 |
| no_capacity_market | 83 / 32 | 1 (4) | 257 | 5.4 m | 12 / 26 | 0 |
| heat_push (£11.5k grant, £25/MWh levy rebalancing) | 92 / 45 | 5 (8) | 137 | 26.8 m | 17 / 40 | 24 |
| high_gas (central gas path + £15/MWh_th) | 107 / 44 | 2 (5) | 8 | 13.0 m | 16 / 54 | 9 |

* **The baseline follows the government's target path**, which is the FES 2025 Holistic Transition
  pathway: 103 GW of offshore wind, 47 GW of onshore wind and 96 GW of solar by 2050, with
  16 GW of gas CCS and 21 GW of hydrogen power under government contracts. Wholesale prices fall
  from £83/MWh in 2030 to £32 in 2050 while the levy that pays for the contracts rises from
  £21 to £67/MWh. The seeds barely move it, because the volumes are the government's.
* **Without new CfDs** firms build onshore wind and little else (26 GW offshore, the contracted
  pipeline), prices stay at £77/MWh and emissions in 2050 are 5 times the baseline's.
* **The Capacity Market reaches its £75/kW price cap in 2034** and stays there for 11 years: at
  the published costs new gas plant bids above the cap, so batteries are the only entrant. The baseline
  still loses no load. Without the Capacity Market 257 hours are lost over 2031–2045; with the
  heat-pump push (27 million homes) 137 hours are lost even with it. The model has no gas
  engines, demand-side response or plant refurbishment, which is what cleared under the cap in the
  auctions held ([known inconsistencies](docs/assumptions.md)), so read these loss-of-load numbers as a
  property of this model's Capacity Market, not of the scheme.
* **Heat pumps stay far below the pathways** (6 million homes in 2050 against 9–24 million) unless the
  grant and the levy are changed; a high gas price doubles uptake.

The central gas path includes the 2026 spike (£55/MWh_th in 2026, £63 in 2027, easing to £35 by 2030;
[assumptions](docs/assumptions.md)), so wholesale prices peak at about £142/MWh in 2027 in every scenario.

![scenarios](docs/figures/scenario_comparison.svg)
![capacity](docs/figures/capacity_mix.svg)

## STATUS / roadmap

| area | status |
|---|---|
| Hourly GB market clearing (offers by support terms, scarcity mark-up on the de-rated margin) | ✅ works, unit-tested; prices can be negative. ⚠️ Distribution too narrow: no negative-price hours in 2021–2025 (244 in 2025), p05 about twice outturn, p95 10–12 % low |
| Interconnectors: per-market import offers and export bids | ✅ historical years on the neighbours' observed prices; future years on price shapes with levels calibrated to 2025 flows. Net imports within 4 TWh of outturn in 2021–2025 |
| Operating back-cast 2021–2025 (`scripts/run_backcast.py`) | ✅ calibrated on 2025 only: wind and solar within 3 %, gas within 10 %, mean price within 3 % (2023–25) and 12 % low (2021–22). [results/backcast.md](results/backcast.md) |
| Hourly profiles (`scripts/build_profiles.py`) | ✅ demand, onshore and offshore wind (available output) and solar for 2021–2025 from NESO and Elexon open data, checked against DESNZ load factors. ⚠️ forward runs use one weather year (2024); regional wind profiles built but not used |
| Starting fleet, owners, contracted pipeline (`scripts/build_fleet.py`) | ✅ DUKES 2026 station list and capacities, CfD register, RO rules; 32 GW of contracted wind and solar. ⚠️ contracts matched to plant by round and year, not by project; no attrition; Capacity Market agreements of unbuilt batteries not included |
| Firms | ✅ twelve firms with real portfolios (`data/fleet/firms.csv`); firm panel (`firm_panel()`, Mesa DataCollector). ⚠️ traits by five types are assumptions |
| Costs and required returns | ✅ DESNZ Electricity Generation Costs 2025 by commissioning year; CEPA 2025 hurdle rates by technology, merchant uplift. ⚠️ battery, nuclear, biomass costs indicative |
| Storage arbitrage (battery, pumped hydro), smart EV valley-filling, electrolysers | ✅ works (heuristic, perfect intra-day foresight; storage fleet dispatched in price-aware tranches) |
| Decision interface (`ukabm.decisions`, `ukabm.observations`) | ✅ every firm decision behind one `DecisionMaker` with a declared information set; `expectations` by default, `rules` for the earlier model; ready for learning and LLM decision makers |
| CfD allocation rounds | ✅ government sets volume, £ budget and caps to a target path (the FES pathway's capacity); firms bid the lowest strike that meets their required return. [Auction check](results/auction_check.md): offshore +20 %, onshore −13 %, solar 0 % against Round 7, unfitted. ⚠️ every award is built |
| Capacity Market (T-4 and T-1) | ✅ target from the reliability standard, NESO de-rating factors, build-rate limits; first T-4 £12/kW against £27 in the auction held; at the £75 cap from 2034. ⚠️ no small engines, demand response or refurbishment; at DESNZ 2025 costs new gas plant is above the price cap, so new capacity is mostly batteries |
| Government tender for gas CCS and hydrogen power (`dpa_round`) | ⚠️ stylised: contracts the pathway's capacity at each project's missing money (stands for Dispatchable Power Agreements and hydrogen to power) |
| Exogenous drivers (`ukabm/drivers.py`) | ✅ a FES 2025 pathway sets non-heat demand growth, EVs, electrolysers, interconnectors, nuclear and pumped hydro. [Comparison with published pathways](results/pathways_comparison.md) |
| Retirement on persistent losses / end of life | ✅ works; existing gas plant on a 40/45-year technical life (assumed) |
| PyPSA-GB link | ✅ zonal network, interconnector register, CfD and Capacity Market data (bundled snapshot or live clone); rules for offers under support, the scarcity curve and de-rating factors reused. ⚠️ PyPSA-GB's station-level registers (LCCC contract status, RO accreditation, Capacity Market register) are not yet read |
| Network stage: BM-style redispatch on PyPSA-GB zones with dated ETYS boundary capabilities, 96 wind-stratified hours | ✅ 2025: £0.9bn against £1.3bn outturn without BM premia; 7.7 against 10.4 TWh turned down; gas and wind after redispatch within 2 TWh. ⚠️ one GB wind shape for all zones; redispatch is reported only, not settled or passed to consumers |
| Heat-pump household agents + gas network tariff feedback | ✅ works (stylised, synthetic temperature). ⚠️ 5 million heat-pump homes in 2050 in the baseline against 9–24 million in FES 2025 |
| Hydrogen: electrolysers + H2 turbine tech | ⚠️ stub-level: exogenous H2 price, no H2 storage/network |
| Batteries: revenue stack (day-ahead arbitrage + ancillary and intraday/BM pots shared across the fleet + CM) | ✅ pots calibrated to the 2025 revenue index. ⚠️ stylised pots, not charged to consumers; 13 GW in 2030 against 20–25 GW in FES 2025 |
| Strategic BM bidding, nodal/ETYS network in loop, RL agents | ❌ not started |
| Multi-seed runs (`run_ensemble`, band plots) | ✅ 5 seeds for baseline, no_cfd, heat_push; other scenarios seed 42. Seeds vary firms' draws, not the world |
| System cost and planner benchmark (`ukabm.planner`) | ✅ PyPSA multi-period LP on the same inputs, stratified hour sample with extreme days; least-cost evaluator for both pathways; reserve and response in both. ⚠️ copperplate, one weather year, electricity only |
| Gap ladder and policy levers (`ukabm.gap`, `scripts/run_gap.py`) | ✅ see [docs/gap.md](docs/gap.md) |
| Scenarios and inputs as data | ✅ scenarios in TOML, unknown keys are errors; costs, fleet, profiles, drivers, history in `data/` with sources. ⚠️ policy constants still in `config.py` |
| Investment hindcast from 2015; sensitivity analysis; uncertain futures | ❌ not started (data for the hindcast in `data/history/`) |

**Next (priority order)**

**Since 29 Nov 2026 the work is ordered by the research question** ([docs/research_question.md](docs/research_question.md)):
(1) finish self-dispatch and Phase A; (2) foundations: a metrics table for every run (items 13, 40), the
planner held to the same target (10a), convergence below 3 % (7, 42); (3) the rows of the planning and
markets matrix as agent rules: risk (37), what is built and firm capacity (2, 5, 6, 22), where and the
network (Phase B); (4) multi-energy: the planner with heat and hydrogen (14, 15), a hydrogen market with
allocation rounds as a government rule, siloed or joint planning across vectors; (5) the matrix
experiments (20–22). The item list below keeps its numbers.

Before that, the project's focus was the gap between the optimal and the emergent system ([docs/gap.md](docs/gap.md)):
how large it is, where it comes from, and which market designs and plans close it. The first measurement
showed that the model cannot yet say where the gap comes from, because the CfD volume, the Capacity
Market target and the carbon price are fixed parameters rather than decisions anyone makes. The roadmap
therefore starts by making those decisions real. Rationale for every item: [docs/roadmap.md](docs/roadmap.md).

The daily agent takes the highest unfinished item it can complete in one run; a large item may be split
over several PRs, each leaving the model working. After any item that changes agent or planner behaviour,
re-run `scripts/run_gap.py` and update [docs/gap.md](docs/gap.md).

*A. Who decides*

0. **Fix the verified findings of the 27 Nov code review** ([docs/review_2026-11.md](docs/review_2026-11.md)).
   Fixed with tests (`tests/test_review_fixes.py`): CM bids and agreements (A1, A2), smart-EV energy (A3),
   sunk capex (A4), RO end (A5), legacy CfD strikes (A6), margin price years (A7), long-horizon forecasts
   (A8–A10), budgets (A11), the planner's storage time step and sample (D1, D2), and B1, B2, B5, B6, B10,
   D6, D7, D9. Still open: B3 (item 9), B4 curtailment ties, B7 interconnector CM payments, B8, B9 zonal
   demand shares, D4 planner mothballing, D5 annual costing, calibration honesty and result provenance
   (section C). Then re-run scenarios, ensembles, the gap and the convergence test.
1. ✅ **Decision interface (deck slide 16).** Done: `ukabm/decisions.py`. GenCo offers, carbon
   expectations, merchant investment, CfD and CM bids go through a `DecisionMaker`; scenario key
   `decision_logic` selects one by name, for all or named GenCos; `RuleBased` reproduces the earlier
   results exactly (`tests/test_decisions.py`). Items 2, 5, 6, 24 and 25 plug into it.
2. ✅ **Government agent and a £-budget CfD auction.** Done: `ukabm/institutions.py` (`fixed`, the
   original 6 GW/yr rule and default; `targets`, tracking `config.CFD_TARGET_GW` with a £ budget per pot
   at the expected strike, caps raised after a failed round, budgets cut above a £30/MWh levy). Tests in
   `tests/test_government.py`. `targets` becomes the default once items 3–6 are in, and the gap is
   re-run then.
3. ✅ **CfD bids from expectations.** Done: `decision_logic: "expectations"` (`ExpectationBids` in
   `ukabm/decisions.py`): lowest strike meeting the hurdle rate over a 20-year CfD plus a merchant tail
   valued at the firm's own capture-price view; risk premium; firms abstain above the cap. Withdrawal
   after winning waits for cost trajectories (item 19). Becomes the default with item 2's `targets`.
4. ✅ **Merchant and PPA renewables; lifetime forecasts.** Done in `decision_logic: "expectations"`:
   NPV on a margin path (t+3, t+8, t+13; `GBMarketModel.forecast_horizons`, with an adequate fleet and
   wind/solar growing at their recent rate), wind and solar buildable merchant or on a 15-year PPA
   alongside CfDs. Becomes the default with items 2–3 after items 5–6.
5. ✅ **System operator agent for the Capacity Market.** Done: `ukabm.institutions.SystemOperator`,
   `system_operator: "standard"` sets the T-4 target from the 3 h LOLE standard on delivery-year net
   demand (supported wind and solar by their hourly output) with 5 % held back for a T-1 auction:
   39.5 GW at T-4 for delivery 2029 against 39.4 GW published (the old formula: 49.4 GW). Default
   stays `formula` until items 2–6 switch together.
6. ✅ **Government objectives as levers.** Done: `government: "least_cost"` (tracks the planner's
   wind and solar pathway; the ideal-government rung), `"bills"` (lowest levy, slips when bills
   rise) and `"political"` (ambitious announcements, little funding before elections). Parameters in
   `config.GOVERNMENT_*`, documented in `docs/model_design.md`.
7. ✅ **Convergence test.** Done: scenario `competitive_benchmark` (`scenarios.BENCHMARKS`; energy-only,
   VoLL scarcity only, idealised firms on the `expectations` logic) and `scripts/run_convergence.py`.
   *On the November 2026 foundations model the test fails: 12.8–13.5 % (64 against 5 GW of batteries,
   paid by fixed revenue pots; [docs/gap.md](docs/gap.md#convergence-test-can-the-agents-reach-the-optimum-at-all)).*
   Earlier model, 3 seeds to 2050: gap 2.6–4.1 % (median 3.3 %), mostly operation, with very different fleets at
   nearly the same cost (item 10). An upper bound: build limits differ (item 20), battery services
   (item 9) and heuristic storage dispatch ([docs/gap.md](docs/gap.md#convergence-test-can-the-agents-reach-the-optimum-at-all)).

*B. A fair benchmark*

8. **Speed.** Profile a gap run (forecast market clearings, planner LP, evaluator) and halve the batch
   time, e.g. by caching or reduced-hour forecasts. Items 14–17 and section D need many more runs.
9. ✅ **Reserve and response in the optimum.** Done: `planner.plan` and `planner.evaluate` hold 1,800 MW
   of frequency response on storage (an hour of energy behind it) and operating reserve of 10 % of
   available wind and solar (sized on forecast error since the re-calibration of 29 Nov 2026) on thermal
   and storage headroom, shortfall at £1,000/MWh (`config.RESERVE`,
   scenario key `reserve`). It removes none of the gap (£31.7bn on, off and ~£31.4bn doubled): the
   optimum adds 3 GW of batteries (5 GW doubled) against the agents' 25 GW, so the agents' batteries follow
   their revenue pots, not system value ([docs/gap.md](docs/gap.md#does-valuing-reserve-and-response-close-it)). Planner
   solve ~3× slower (~30 min).
10. **Same-outcome optimum and the near-optimal space.** (a) Planner variants with the agents' emissions
    per period as a cap, and with the agents' loss of load as a constraint: the gap at equal emissions
    separates efficiency from ambition. (b) Map the near-optimal space: for cost slack of 2 % and 5 %,
    the minimum and maximum capacity of offshore, onshore, solar, batteries and gas (PyPSA
    `optimize_mga`). Report each emergent run as inside or outside those bands, alongside the £ gap. The
    convergence trial (item 7) cost 1.7 % more than the optimum with a very different fleet, so the
    planner's exact mix is not a target; the question is whether a design keeps the system inside the
    near-optimal region.
11. **Planner with the agents' information.** A rolling-horizon planner that plans each period with one or
    two periods of foresight and only the fuel and carbon prices known at the time. Perfect-foresight gap
    minus rolling-horizon gap = the value of information.
12. **FES: inputs and the planned benchmark.** *(a) and (b) done, Nov 2026:* `ukabm/drivers.py` reads FES 2025 from `data/fes/` (scenario key `fes_pathway`); the government's targets are the pathway's capacities. *(c) open.* Use NESO's Future Energy Scenarios (via PyPSA-GB, which
    already builds its future years from FES; extend `scripts/extract_pypsagb_snapshot.py`) in three
    roles, kept apart to avoid circularity: (a) exogenous drivers, replacing today's "FES-like" guesses:
    base demand by year, EV stock, electrolyser and hydrogen demand, interconnector and nuclear pipeline,
    with a scenario key `fes_pathway`; (b) the government's target path (`config.CFD_TARGET_GW` after 2030);
    (c) a third benchmark: cost the FES capacity pathways (and the Clean Power 2030 action plan) with the
    evaluator and report optimal vs planned vs emergent. FES capacity mixes are never calibration targets
    for the agents: they are what the agents' outcome is compared with.
13. **Who pays.** For both pathways, report consumer cost, producer surplus, policy cost (CfD, CM, RO) and
    carbon revenue, pricing the planner's fleet through the agents' market clearing.
14. **Multi-energy optimum (a): heat.** The planner also chooses how homes are heated each period (heat
    pumps vs gas boilers, using the household stock and heat demand of `HeatModule`), paying household
    heating capex, gas supply and gas network cost. `ukabm.costs` adds the same heat-side costs to the
    agents' system cost, so household decisions become a source of the gap. Follow heat in PyPSA-GB
    (Lyden et al. 2024b).
15. **Multi-energy optimum (b): hydrogen.** Make electrolysers, hydrogen storage and hydrogen turbines
    endogenous in the planner, with hydrogen demand (industry, power) per period; on the agents' side
    replace the exogenous electrolyser path and hydrogen price with merchant electrolyser investment and a
    hydrogen price that clears supply and demand (Dergunova and Lyden 2024).

*A2. How firms decide (the deck's "limited information", "cost of capital and risk" and "strategic
behaviour" sources; items are numbered 34–39 so existing numbers stay stable, and their place here is
their priority)*

34. ✅ **Information sets and action spaces.** Done: `ukabm/observations.py`. Decisions receive an
    `Observation` (own traits and plants, public market information and tools, the decision's fields)
    instead of the model; answers are checked against declared action spaces; `learn(outcome)` gives
    each firm its realised profit once a year. Rules and `expectations` reproduce earlier results
    exactly (`tests/test_observations.py`). Q-learning (24) and LLM (25) agents now plug in here.
35. **Uncertain futures.** *Coarse first version, Nov 2026:* each seed draws log-normal AR(1)
    multipliers on the central gas and carbon price paths from 2026 (`config.FUTURE_SHOCKS`, assumed
    sizes); agents expect the central paths, the model year and the optimum see the draw
    (`GBMarketModel.realised`), so the optimum has perfect foresight of it and the gap includes the
    value of foresight. Scenario `uncertain_future`. Still open: demand growth, weather years,
    policy events, a stochastic planner. Each seed draws a future the agents do not know in advance: fuel and carbon
    price shocks around the central paths, demand growth, weather year (with item 17), and policy
    events. The planner keeps perfect foresight of the drawn future, or plans over the distribution
    (stochastic planner, with item 11). Ensembles then vary the world, not only the agents.
36. **Expectation formation and learning.** Firms forecast with their own errors and biases and update
    from what they observe (realised capture prices, auction clearing prices, competitors' builds):
    adaptive, trend-following and model-based forecasters, with heterogeneous information. The ladder's
    "expectations" rung then measures limited information, not only a carbon-price belief.
37. **Risk-based investment and calibrated hurdle rates.** Value each project over the scenarios of
    item 35 with a risk measure (mean–CVaR or mean–variance) instead of a flat haircut; a cost of
    capital that rises with merchant exposure and falls with contracted revenue (CfD, CM, PPA); hurdle
    rates per technology calibrated to published estimates (DESNZ Electricity Generation Costs hurdle
    rates, cost-of-capital studies). This is where CfDs and the CM show their value as insurance.
38. **Portfolio and strategic investment.** Firms value a project with its effect on their own fleet
    (cannibalising their existing plants), may withhold or delay investment in a tight market, pre-empt
    rivals, and shade bids in pay-as-clear auctions. Simple rules first, to test whether strategic
    investment moves the gap at all; Q-learning (24) and LLM agents (25) then search for strategies.
39. **Supplier agents and an emergent PPA market.** Suppliers with retail books hedge with PPAs and
    forward contracts, so the PPA price and volume emerge (replacing the assumed 10 % discount);
    extend to household flexibility adoption (smart tariffs, home batteries) and EV purchase decisions.

*C. Evidence*

16. **Auction back-cast.** *Partly, Nov 2026:* auction results 2014–2026 are in `data/history/sources/`; `scripts/check_auctions.py` compares the model's first round and first T-4 with Round 7 and the 2029-30 auction, unfitted. Running the firms through every round since 2015 is item 43. Add CfD AR1–AR6 (LCCC) and CM T-4 2014–2025 (EMR Delivery Body) clearing prices
    and volumes by technology to `data/outturn`. Run the government and firm logic of items 2–6 over
    2014–2025 with the historical budgets and targets; compare prices and volumes; set tolerance bands and
    a test.
17. **Weather years.** *Partly, Nov 2026:* profiles for 2021–2025 are built from NESO and Elexon data (`scripts/build_profiles.py`) with neighbour prices for the same years, and used in the operating back-cast; the planner and the forward runs still use one year. Extract demand, wind and solar profiles for 4–6 historical years from PyPSA-GB
    (ESPENI and atlite, via `scripts/extract_pypsagb_snapshot.py` with `profile_year`), including a cold,
    still year (e.g. 2010) and a low-wind year (2021). The planner optimises over all years (weighted);
    agents and the evaluator draw a year per simulation year with a seed; gap results report the spread
    across years. Neighbour price shapes exist only for 2024: rescale, or fetch more years.
18. **Developer pipeline.** *Partly, Nov 2026:* the starting fleet carries the contracted pipeline (CfD awards not yet built; `data/fleet/pipeline_2025.csv`). Consent, connection and attrition are not modelled. Projects pass through leasing, consent and grid connection with sunk costs and
    attrition; only consented projects may bid. Initial pipeline from the TEC register and Crown Estate
    leasing rounds.
19. **Technology cost trajectories.** *Done for wind, solar and gas plant, Nov 2026:* `data/parameters/cost_paths.csv` (DESNZ Electricity Generation Costs 2025) by commissioning year, in both runs. Batteries, nuclear and electrolysers open. Year-dependent capex and FOM for solar, wind, batteries, gas CCS and
    electrolysers (DESNZ Electricity Generation Costs 2023; NREL ATB) in both runs, so the timing of
    investment matters.

*D. Experiments (the deck's questions)*

20. **Gap robustness.** *Partly, Nov 2026:* the firms face the planner's build-rate limits (`agent_build_limits`). 5 seeds (currently 3); planner build limits ×0.5 and ×2
    (`config.PLANNER_BUILD_MW_PER_YEAR`); the planner restricted to the agents' option set per period.
21. **Ladder with government and firm rungs.** Idealise the government (`"least_cost"`, the reliability
    standard met exactly) and the firms separately, run every order of the rungs and report each source's
    range (Shapley-style). Replaces the single-order ladder.
22. **Design levers.** Sweep the CfD budget and pot split, the reliability standard, an energy-only market,
    the government objectives of item 6, and REMA options (deemed-generation CfD, centralised
    reliability options); zonal pricing once item 26 exists.
23. **Patterns over time (deck slide 12).** (a) Tipping point: sweep `hp_grant` (£0–15k, 7 values,
    3 seeds) and plot 2050 heat-pump homes and the gap against the grant. (b) Lock-in: years between
    heat-pump/boiler lifecycle-cost parity and heat pumps passing 50 % of replacements. (c) Multiple
    equilibria: seed spread of the 2050 flexibility mix (batteries vs OCGT vs demand response).
24. **Q-learning agents** (needs items 8 and 34). Q-learning implementations of firms' CfD bids, CM bids and offer mark-ups
    behind the item 1 interface (state: recent clearing prices, own margins; reward: profit), trained
    over repeated runs with fixed seeds. Compare their gap, prices and bids with the rule-based firms;
    check for tacit collusion. *Foundations review F22–F23:* a run gives about 25 rewards per firm,
    against hundreds of thousands of periods for tabular Q-learning to converge in a stationary game, so
    either learn mark-ups in a fast stage game with the fleet frozen or present the table as an adaptive
    heuristic with parameter sweeps; "collusion" needs Nash and monopoly benchmarks, forced-deviation
    tests and an exploration sweep before the word is used. To be decided before this item starts.
    Record each firm's states, actions and rewards per year with a Mesa `DataCollector` (agent
    reporters), the panel that items 24 and 25 are compared on.
25. **LLM agents on open-weight models, compared with rules and Q-learning** (needs item 34). LLM implementations of the
    government's round settings and firms' investment and bid decisions behind the item 1 interface.
    * *Models:* open-weight, Apache-2.0 by default (e.g. Qwen3, gpt-oss, Mistral Small), with the model
      name and revision pinned in the scenario. One client for the OpenAI-compatible API, so the same code
      runs Ollama on a laptop, vLLM on a GPU cluster, or Claude as an optional comparison.
    * *Division of labour:* the model computes NPVs, forecasts and the option set; the LLM chooses among
      options (which projects, bid strategy, risk stance) and returns JSON validated against a schema,
      falling back to the rule-based decision if invalid. One call per decision maker per year (~175 per
      run).
    * *Reproducibility:* temperature 0 and a seed; every response cached by (model, prompt) hash in
      `results/llm_cache/`, so a cached run repeats exactly and the cache can be published.
    * *Framework:* evaluate Mesa-LLM (the Mesa extension for LLM-reasoning agents; LiteLLM, so Ollama
      and hosted models; early, API may change) as the engine behind an LLM `DecisionMaker`, with the
      item 34 `Observation`, action spaces and `validate` as the boundary, so the model never depends on
      its API.
    * *Tests:* a fake client with canned responses, so CI needs no model. Development runs use a 4-bit
      7–8B model under Ollama (~1–3 h per run on a CPU laptop).
    * *Experiments:* rules vs Q-learning vs LLM on the scenarios of items 21–22, and a model-size ladder
      (~8B, ~30B, ≥100B) as a bounded-rationality lever. Larger models and full sweeps need a GPU (university
      HPC with vLLM): the maintainer arranges access; until then run the small model locally.
    * *Foundations review F24, to be decided before this item starts:* the literature does not support
      model size as a scale of bounded rationality (small models are near random on economic-rationality
      tests, not human-like), so treat the model as a nuisance factor and use item 55's behavioural
      parameters as the lever; temperature 0 does not give reproducible outputs, so the cache is the
      guarantee (pin weight hash, quantisation and runtime); add a gate on single-firm tasks with a
      known optimum, permuted option order and paraphrased prompts, a fictional-country variant to test
      for leakage of GB history, and the correlation of decisions across firms that share weights.

*E. Realism*

26. **Network in the gap.** Add the redispatch cost to the agents' system cost in network years and give
    the planner the PyPSA-GB zones with dated ETYS boundaries, so siting enters the gap; then a
    zonal-pricing scenario (settle at the network stage's zonal prices).
27. Network follow-ups: constraint cost ~£0 in 2030–35 (LCP Delta projects £4–6bn in 2030); offshore build
    rate vs the 2030 pipeline; East Anglia (EC5) constraint; zonal wind profiles; interconnector
    counter-trades; post-BM CI in the headline (by 2050 redispatch adds up to ~30 g/kWh); constraint costs
    and the battery service pots are not recovered from consumers (no BSUoS in the retail price); a
    TNUoS-style zonal generation charge as the GB-consistent locational signal under national pricing.
28. Neighbouring markets: replace the fixed 2024 price shapes with 2030–2050 paths (ENTSO-E TYNDP or
    PyPSA-Eur) so Europe decarbonises too; net trade is worth £17bn PV to the optimum. Interconnector
    capacity is flat at 14.7 GW from 2031 (FAB Link) to 2050, below FES net-zero pathways: add dated
    pipeline projects (LionLink, Nautilus, MaresConnect, Tarchon, …) from the NESO/Ofgem pipeline, or a
    sourced `ic_growth` path.
29. Demand flexibility and long-duration storage: heat-pump and industrial demand response and
    non-hydrogen long-duration storage, available to both runs.
30. Price distribution too narrow. *Partly, Nov 2026:* offers by support terms, an empirical scarcity
    curve and must-run plant are in, and the zero floor on prices was a bug, now removed; p95 is 10–12 %
    low and there are still no negative-price hours in 2021–2025 (in the cheapest hours the model imports
    at the neighbours' price plus the interconnector spread). Next: minimum stable generation and a
    smaller spread at low prices. Battery capex (£600/kW for 2 h) needs a 2025 source.
31. Validation check: tolerance bands on the `ukabm.outturn.compare` table and a test, so regressions
    show up in CI. *Partly, Nov 2026:* the five-year back-cast (`scripts/run_backcast.py`) is the table;
    bands and a CI test are open.
32. Finance: cost of capital that depends on each firm's mix of merchant, contracted and capacity revenue;
    firm entry and exit.
33. Carbon price from a UK ETS cap; nuclear and transmission investment as government decisions.

*F. Foundations and platform (from the [foundations review](docs/review_2026-11_foundations.md),
27 Nov 2026; finding numbers F1–F33 refer to it). The review proposes an order of work in its section 9:
benchmark first (41, 40, 20, 10, 9, 17, 11), then the residual (42, 45), then calibration and hindcast
(44, 16, 43), with the platform items (48, 47, 51, 49, 50) in parallel because they do not change
results. The priority among these and the items above is for the maintainer to set; they are listed
last only to keep the numbering stable.*

40. **Yardstick table (F2, F3).** Report every gap under the alternatives to its normative choices:
    (a) discount rate: the Green Book rate (3.0 % since October 2026; the code has 3.5 %) and technology
    hurdle rates (CEPA 2025 for DESNZ) for both the planner and the costing; (b) carbon: the market
    price path and the Green Book appraisal values (£260 → £378/t, 2020 prices); (c) unserved energy:
    £6,000/MWh and the £16,950/MWh behind the 3 h standard, or a planner constrained to the standard.
    One table with each results release. First numbers: review section 2.
41. **Separate wind profiles (F1).** ✅ *Done, Nov 2026:* measured onshore and offshore profiles (and Scottish and English and Welsh series, not yet used) from Elexon per-unit output; new build on `config.NEW_BUILD_CF`. Onshore, offshore and at least northern and southern profiles
    from atlite through PyPSA-GB, in the agents, the planner and the evaluator. Today onshore and
    offshore wind share one hourly shape, so the planner's mix is set by its build limits. No statement
    about the wind mix before this. Extends items 17 and 27.
42. **Close the convergence residual in steps (F17).** (i) Same fleet, market against evaluator: under
    0.5 % of system cost, by replacing the storage, interconnector and electrolyser heuristics in the
    benchmark; (ii) equal build limits and battery services on both sides (items 20, 9); (iii)
    investment: under 1 %. A test for each tolerance. No gap is read below the residual.
43. **Investment hindcast 2015–2025 (F20).** *Data ready, Nov 2026:* `data/history/` (prices, capacity by year, auctions, closures, costs as published at the time); the operating back-cast 2021–2025 is done (`scripts/run_backcast.py`). The investment hindcast itself is not run. Start the model from the 2015 fleet with historical fuel
    and carbon prices and auction parameters; compare the 2025 fleet, prices and auction results with
    outturn. Before tuning, fix a table of patterns and tolerances: fleet by technology, CfD and T-4
    clearing prices and volumes, negative-price hours, capture-price discounts, battery revenue against
    fleet size, heat-pump installations (literature review section 6). Extends item 16.
44. **Calibrate costs and hurdle rates to the auctions (F10, F11).** *Done differently, Nov 2026:* costs and hurdle rates are the published ones (DESNZ 2025, CEPA 2025) and the auctions are a check, not a target ([docs/calibration.md](docs/calibration.md)): the cost factor that would reproduce a cleared strike is not stable across rounds (0.34–0.90 for offshore wind in PyPSA-GB's calibration). 2025 technology costs and
    technology hurdle rates (CEPA 2025: 7.6 % solar and onshore, 8.9 % offshore and gas; CfD worth
    0.8–1.5 points) such that modelled AR6 and AR7 strikes and T-4 prices are within tolerance. Capacity
    Market: small engines, demand response and refurbishment as entrants, de-rating of batteries by
    duration, non-delivery. Before item 19.
45. **Investment procedure (F8, F9).** *Partly, Nov 2026:* the order of firms is redrawn before every decision. The entry-consistent projection and the sweep over horizons are open. Re-draw the order of firms at every decision. Add a price
    projection that is consistent with entry (iterate until no firm wants to enter, or fill the horizon
    with least-cost additions). Run the convergence test across forecast horizons (t+3, t+5, t+8),
    projection rules and block sizes, and report the spread (Tao et al. 2021).
46. **Parameter register, sensitivity analysis, replications (F21).** *Register done, Nov 2026:* [docs/parameters.md](docs/parameters.md). Sensitivity analysis open. One table of every assumed or
    calibrated constant with its status (sourced, calibrated to what, assumed) and range. One factor at
    a time, then Morris screening, then Sobol indices on the gap and on the 2050 fleet (SALib). Choose
    the number of seeds from the stability of the outputs; report distributions. Needs item 8.
47. **Inputs as data (F27).** *Partly, Nov 2026:* scenarios in `ukabm/data/scenarios.toml`, validated; costs, fleet, firms, profiles, drivers and history in `data/`. Policy constants are still in `config.py`. Technology costs, policy parameters, calibration constants and scenarios
    in YAML or TOML with defaults, overrides and a schema; an unknown scenario key is an error.
48. **Data licences (F28).** *Mostly done, Nov 2026:* the default profile is built from NESO and Elexon open data; [docs/data.md](docs/data.md) lists every dataset with its licence and what the maintainer still has to confirm. The bundled 2024 profile comes from ESPENI, whose current versions are
    CC BY-NC 4.0, in an MIT repository: rebuild it from Elexon and NESO data or fetch it at build time.
    A table of every dataset with version, source, licence and attribution. *Needs human* to confirm
    with the data owners.
49. **Releases, citation, provenance, documentation (F29, F31).** *Partly, Nov 2026:* `CITATION.cff`, `CHANGELOG.md`, `CONTRIBUTING.md`; new result files carry the commit. No release, DOI or hosted documentation. `CITATION.cff`, `CHANGELOG`,
    `CONTRIBUTING`, a tagged release with a Zenodo DOI; git hash, arguments, seed and data version
    stamped in every output; results rebuilt by one command and archived, not committed by hand; a
    hosted documentation site with a five-minute example and an API reference; the roadmap moved out of
    this README; a statement of what the model can and cannot be used for.
50. **ODD+D description and TRACE record (F30).** ✅ *Done, Nov 2026:* [docs/odd.md](docs/odd.md) and [docs/calibration.md](docs/calibration.md). The model described by the ODD protocol with the
    ODD+D additions for decisions (the theoretical and empirical basis of each rule) and a table from
    description to code; a TRACE document recording calibration, verification and corroboration.
51. **Verification pack and AI-use disclosure (F32).** *Partly, Nov 2026:* [docs/ai_use.md](docs/ai_use.md); the back-cast, auction check and pathway comparison. Invariants, mutation testing and an independent replication are open. Analytical benchmarks (a merit order checked by
    hand; item 42's tolerances); invariants asserted in every run (energy balance; payments equal
    receipts across firms, levy and consumers; capacity stock and flow); mutation testing of the test
    suite; a disclosure of which code was written with AI tools and how a person verified it; one
    independent replication of a headline number (e.g. dispatch in ASSUME or PyPSA-GB).
52. **Real firm portfolios (F14).** ✅ *Done, Nov 2026:* twelve firms with the plants their companies own (`data/fleet/`); traits by type. Map the initial fleet to its actual owners (DUKES, REPD, TEC
    register) and firm types, so that portfolio effects and market power can be studied.
53. **Mesa: use it or drop it (F26).** ✅ *Done, Nov 2026:* used; the firm panel is a Mesa DataCollector. Either agents, data collection and batch runs through Mesa, or
    remove the dependency and say what the model is built on.
54. **Equilibrium cross-check for the risk rung (F6).** A small stochastic equilibrium model with
    CVaR investors and complete or incomplete risk trading (e.g. by ADMM) on the model's technologies,
    as the exact answer that items 35 and 37 are compared with.
55. **Behavioural decision arm (F25).** Decision makers with a hurdle-rate premium, payback rules,
    limited foresight and imitation, behind the item 1 interface, as the baseline that Q-learning and
    LLM agents are compared with. Before items 24 and 25.

*G. Short-run markets (the GB trading sequence)*

GB trades electricity in a sequence of markets: long-term contracts (CfD, CM, RO, bilateral PPAs),
forwards and futures (OTC and exchange, months to ~3 years ahead), day-ahead auctions (EPEX hourly and
half-hourly, N2EX), intraday auctions and continuous trading to gate closure, the Balancing Mechanism
with imbalance settlement (single cash-out price per half hour), and NESO's response and reserve
services (Dynamic Containment, Moderation and Regulation; Balancing, Quick and Slow Reserve). The model
has the long-term contracts and one hourly day-ahead clearing with perfect foresight; the rest is
stood in for by battery revenue pots. Each market changes the gap only through what is built or how
it runs, so the items below add what makes them matter (a real requirement, forecast error,
inflexibility, hedging demand) along with the market. Run 1 must face the same conditions (item 9 for
reserve; stochastic or rolling dispatch for forecast error).

56. ✅ **Reserve and response market.** Done: hourly holding auctions for the item 9 requirement in the
    agents' world (`GBMarketModel.ancillary_market`, `market.clear_holding`). Response (1.8 GW) is
    auctioned before the energy market on storage ratings, and that capacity does not arbitrage;
    reserve (sized on forecast error since the re-calibration; 10 % of available wind and solar before) after it, on thermal and storage headroom. Providers
    offer at their holding cost (`config.RESERVE["holding_cost"]`: storage £3/MW/h, the low end of
    Dynamic Containment prices after saturation; thermal £4), the price is the marginal offer, and a
    shortfall clears at £1,000/MWh and is costed with unserved energy. The holding cost is a resource
    cost on both sides of the gap (the optimum and the evaluator pay it too). Replaces the fixed
    £128m/yr ancillary pot (scenario `ancillary: "pot"` keeps it); firms expect last year's net
    margin in the market, which is near zero while the storage fleet exceeds the requirement, so
    response and reserve no longer drive battery investment unless they are scarce. The trading pot
    (intraday/BM) stays until item 58.
57. ✅ **Plant inflexibility and system inertia.** Done (forecast error moved to item 58): thermal
    plant commits in running periods from the first clearing and bridges a gap at minimum stable
    output when that costs less than a new start (`market.commitment_tranches`; maintainer's choice of
    a merit-order heuristic over a unit-commitment MILP); start costs (`config.INFLEXIBILITY`). NESO's
    minimum inertia (`config.INERTIA`: 120 GVA.s in 2025, 102 from 2027, less contracted synchronous
    compensators; textbook inertia constants) keeps the cheapest gas on at minimum stable output as
    must-run, made whole in settlement (maintainer's choice of an explicit requirement over a
    calibrated must-run). The evaluator has the same unit commitment (PyPSA linearised) and inertia
    constraint. The demand profiles no longer count battery charging twice (metered batteries,
    35–60 % of capacity). Back-cast: negative-price hours 25–123 a year against 33–248 (none
    before), p05 near outturn in 2023–2025, wholesale gas within 3 % in 2025; but net imports now 8–12
    TWh low in 2023–2025 and gas after redispatch 7–13 % high. A lower requirement (demand-side
    inertia) trades negative hours for better flows; nothing is fitted ([docs/calibration.md](docs/calibration.md)).
58. ✅ (coarse) **Forecast error, balancing and imbalance settlement.** Done as a first version
    (`ukabm/balancing.py`): AR(1) day-ahead forecast errors of demand, wind and solar sized to NESO's
    reported day-ahead errors (`config.FORECAST_ERROR`, synthetic and seeded; NESO's forecast archive
    is for the final calibration); the day-ahead market clears on the forecasts, wind and solar
    offered at each owner's day-ahead position (GenCo decision `da_position`). In real time NESO
    balances the actual values with the remaining flexibility: committed thermal headroom and OCGT,
    curtailment, storage (valued at the day's mean price), the implicitly coupled links; offers and
    bids from the GenCo decision `bm_policy` (rules: cost-reflective); accepted actions paid as bid;
    one imbalance price, at which wind and solar settle their imbalance. Balancing revenue replaces the
    battery trading pot. BSUoS (reserve, stability, net balancing spend, constraints) goes into the
    retail price. The evaluator commits plant on the same forecasts, then dispatches the actual
    values, so forecast error costs the optimum too. Intraday trading is folded into the one
    real-time stage. Not yet: intraday as its own market, the network stage settled through the
    Balancing Mechanism, Balancing Mechanism premiums (rules offer at cost, so imbalance prices are
    too tame and battery trading revenue low: 2025 stack ~GBP 46k/MW against Modo's 73k).
    *Intraday added (28 Nov, maintainer's request):* between day-ahead and balancing, on an intraday forecast
    with 30 % of the day-ahead error left (`INTRADAY_ERROR_SHARE`, set on 2025 Elexon imbalance volumes; first assumed 50 %), wind and solar owners trade out a share of their expected
    deviation (GenCo decision `intraday_policy`, rules: all of it) and demand its expected change; flexible
    units clear it at one price; NESO balances only the rest (2025: imbalance sd 1.0 GW, from 2.1).
    Commitment is final at the intraday stage: plant not committed day-ahead may start there (offer +
    markup + start cost over the minimum run), and the optimum commits on the intraday forecast.
    Electrolysers bid their capacity at their willingness to pay (part-load where marginal).
59. ✅ (coarse) **Suppliers, forwards and futures, and an emergent PPA market** (reworks item 39).
    Built as a first version: three stylised `Supplier` agents (`config.SUPPLIERS`) with the decision
    `hedge_policy` (forward share, PPA share, PPA discount; rules 0.7, 0.15, 0.10); GenCos'
    `forward_policy` (share of expected unsupported output sold forward; rules 0.5). A year-ahead
    baseload forward clears each year (price = expected spot x (1 + slope x imbalance of hedging
    demand over supply), settled financially, zero-sum). The PPA discount and volume come from the
    suppliers; a firm building on a PPA gets a contracted plant whose output is settled at the PPA
    price, paid by its supplier (fixes review finding B2). Contract volumes: generators sell forward the
    output of all plant without a CfD (RO plant too); each year's volume by venue is reported
    (`vol_forward_twh`, `vol_ppa_twh`, `vol_route_to_market_twh`, `vol_intraday_twh`, `vol_balancing_twh`): in
    2026 ~85 % of demand is contracted ahead (forwards 101 TWh, route to market 127 TWh of 271). Volumes
    are an outcome of the agents' decisions and a check on the markets (docs/calibration.md, check 4),
    never a target. The check fails for PPAs: no PPA is signed under the default rules (for the
    re-calibration). Not yet: season/month and peak products,
    hedging that changes the cost of capital (item 37), retail books and tariffs, PPAs for existing
    plant. Original scope (needs items 35 and 37): Supplier agents with retail books hedge 12–18 months ahead in baseload and peak forward
    products (season, quarter, month), settled financially against day-ahead, and sign PPAs;
    generators sell forward and take PPAs to lower their cost of capital. Forward prices = expected
    spot plus a risk premium that clears hedging demand and supply. The PPA price and volume emerge,
    replacing the assumed 10 % discount and fixing review finding B2 (PPA revenue settled).
60. **Half-hourly resolution** (optional). GB settles in 30-minute periods; the market, storage
    dispatch and forecasts at half-hourly resolution, if items 57–58 show the hourly step matters.

**Network constraints (Phase A, in progress on `roadmap/phaseA-constraints`, 29 Nov 2026).** The network
stage is now a boundary model on five zones: B2, B4, B6 and B9, which capture 94–97 % of all mapped ETYS
boundaries in 2030–2040 and about 90 % in 2025. Limits come from NESO's day-ahead limits in historical
years and from ETYS capability by FES pathway in future years. It runs every hour, and CfD units bid
their whole strike (PyPSA-GB's convention). 2025: £1.1bn against NESO's £1.29bn excluding premia.
Study and status: [docs/network_study.md](docs/network_study.md). Next: interconnector counter-trading,
and the premia (the maintainer's decision).

62. **Self-dispatch** (in progress on `roadmap/self-dispatch`, 29 Nov 2026; [docs/self_dispatch.md](docs/self_dispatch.md)).
    GB firms self-commit and self-schedule; the day-ahead stage was a pool. *Stage 1 done:* each firm
    commits its thermal plant on its own day-ahead price forecast (error from GB forecasting studies) and
    trades the residual on the exchange at a margin (decision `exchange_policy`); `dispatch: "central"`
    keeps the pool. Back-cast 2021–2025: +2.0–2.6 % on the year's system cost (US evidence 0.5–4 %).
    *Next:* stage 2, NIV-chasing traders in balancing (Cary and Morstyn 2026), with the intraday share of
    forecast error re-set on 2025 Elexon imbalance volume; stage 3, vertical integration and the
    suppliers' long bias.

61. ✅ (coarse) **Interconnector capacity markets.** Built as a first version: one
    `InterconnectorTrader` agent per explicitly allocated link (FR, BE, NL, DK1, DE) with the decision
    `ic_nomination` (threshold, share; rules: full capacity when the forecast spread beats the £12
    trading cost), flows fixed before the day-ahead auction; NO2 and SEM coupled; scenario
    `interconnector_allocation: coupled` recouples every link. 2025: negative-price hours 75 → 182
    (outturn 244), imports 37 → 41.5 TWh (44); decoupling costs ~£0.12bn/yr. With every link coupled,
    the agents lose 0.1–0.4 TWh a year from 2040: the day-ahead market uses the full import capacity,
    and reserve sized on wind and solar output leaves NESO too little headroom when the wind drops
    (reserve sizing is for the re-calibration). Not yet: long-term
    capacity products, capacity prices and cap-and-floor rents, neighbours' prices responding.
    Original scope: Since 2021 Great Britain is outside EU day-ahead market
    coupling. Capacity on the links to France, Belgium, the Netherlands and Denmark is sold in explicit
    auctions (long-term, and day-ahead auctions that close before the power auctions), so traders fix
    flows on a forecast of the price spread; the Norwegian and Irish links stay implicitly coupled.
    Since then flows follow price far less closely, capacity is left unused despite large spreads and
    flows sometimes run against the spread (Frontier Economics; Elia, 2024). The model treats every
    border as perfectly coupled, which is the likely reason the back-cast exports too much in GB surplus
    hours and has too few negative prices (item 57). Add: capacity holders who bid for capacity and
    nominate flows on forecast spreads (needs the price forecasts with error of item 58), unused and
    adverse flows as a result, congestion rents to interconnector owners (cap-and-floor regime, a
    transfer), and a "recoupled" scenario (the 2025 UK–EU agreement to work towards it) to cost
    decoupling in the gap. Later: neighbours' prices that respond to GB flows; interconnector
    investment from rents instead of the FES path.

*Decided by the maintainer (26 Nov 2026)*: the government agent gets several objectives, compared as
levers (items 2, 6); the optimum becomes multi-energy with heat and hydrogen (items 14–15); validation
extends to auction back-casts and weather years (items 16–17), not yet to 2020–24 operation back-casts;
Q-learning and LLM agents are both built and compared (items 24–25), the LLM agents on open-weight
models first, with Claude as an optional comparison.

## Credits
Data: NESO and Elexon open data (hourly demand, wind and solar; prices; balancing), DESNZ (DUKES station
list and capacity, Electricity Generation Costs, CfD and Capacity Market parameters), NESO Future Energy
Scenarios 2025, the LCCC CfD register, Ofgem, Energy-Charts (neighbour prices), and extracts and market rules
from PyPSA-GB (MIT). Every dataset, its licence and what is still to confirm: [docs/data.md](docs/data.md);
what is taken from which model: [docs/research/what_we_take.md](docs/research/what_we_take.md).
Framework: Mesa, PyPSA, HiGHS.
