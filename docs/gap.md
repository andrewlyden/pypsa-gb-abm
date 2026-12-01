# Optimal versus emergent: the gap

The project asks how far the system that many actors build (emergent) is from the one a single planner
would build (optimal), where that gap comes from, and which market designs and plans close it. This page
reports the measurement on the model as it is after the foundations work of November 2026
([review](review_2026-11_foundations.md), [calibration](calibration.md)). **All numbers are
illustrative**: one weather year, copperplate, an investment model that is checked against the first
auctions and the published pathways but not validated, and few seeds.

**What changed since the first measurement (£32bn, 10 %).** The agents are a different model: twelve
real firms with their own plants bid and invest on their own expectations; the government sets CfD
volumes to track the capacity of the FES 2025 Holistic Transition pathway within a budget, and tenders
gas CCS and hydrogen power; the system operator sets the Capacity Market target from the reliability
standard; the starting fleet has real vintages and the contracted pipeline; demand and other drivers
follow the same pathway; costs are DESNZ's 2025 edition with CEPA's hurdle rates; and the firms are held
to the same build-rate limits as the planner. The earlier numbers, and the reserve analysis of README
item 9 that was made on them, are kept further down where they still answer a question; each table
says which model it comes from.

## The two corners over the full horizon (batch of 29 Nov 2026)

The first full-horizon run of the planner held to the agents' target
([item 10a](#the-planner-held-to-the-same-target-item-10a)). Present value 2025–2054, £bn, 3.5 %.
Seeds 1–3, except central clearing (seed 1); median seed [range].

**Code:** 5496fb8 (`roadmap/integration-29nov`). This is before the 30 Nov short-run work:
* best-response BM offers as the default;
* closure as an agent decision;
* intraday interconnector trading;
* start fuel and hot-unit BM offers;
* the biomass fuel path.

Several of those change the future years, so these numbers are superseded once the batch is re-run on the
final code. Outputs are kept outside the repository (they would overwrite `results/gap_*.csv`).

| corner | planner | agents | gap | investment | operation | gap % |
|---|---|---|---|---|---|---|
| none (free planner): baseline | 436 [434–442] | 538 [538–542] | **103 [98–108]** | 72 | 31 | 23.6 |
| planner held to the pathway | 537 [534–550] | 538 [538–542] | **1 [−9 to 6]** | −30 | 31 | 0.2 |
| planner held to the agents' emissions | 453 [453–456] | 557 [555–562] | **104 [99–109]** | 67 | 37 | 23.0 |
| central clearing (seed 1) | 443 | 538 | 96 | 67 | 29 | 21.6 |
| competitive_benchmark (convergence) | 434 [432–434] | 471 [468–483] | 37 [35–51] | 18 | 18 | 8.4 |

Present values in the emissions row include the shadow carbon price on both sides, so they are not
comparable with the other rows; the gap within the row is.

Fleets in 2050, seed 1 (GW):

| | offshore wind | onshore wind | solar | gas CCS | hydrogen | OCGT | batteries |
|---|---|---|---|---|---|---|---|
| free planner | 30 | 67 | 123 | 15 | 0 | 17 | 9 |
| planner held to the pathway | 104 | 48 | 97 | 22 | 26 | 1 | 1 |
| planner held to the agents' emissions | 34 | 67 | 119 | 17 | 0 | 15 | 9 |
| agents | 104 | 47 | 97 | 16 | 21 | 2 | 19 |

**What it shows on this code:**
* **The gap against the free planner is the pathway.** The planner held to the pathway's capacity costs
  £92–117bn more than the free planner, and the agents deliver that pathway at about the same cost
  (gap −£9bn to +£6bn):
  * the agents' investment is £25–40bn cheaper, because they build less of the gas CCS and hydrogen
    capacity that is tendered;
  * their operation is £31bn dearer, the same operation gap as against the free planner.
* **The pathway does not buy its emissions at least cost.** It emits 240–246 Mt over the period, against
  374–410 Mt for the free planner. The planner held to the agents' emissions reaches about the same
  level, 237–255 Mt in its own evaluation, with close to the free planner's fleet:
  * it meets the cap mostly by dispatch, at a shadow carbon price of £48–64/t in 2025 rising to
    £113–152/t in 2050 (each year's money);
  * at that price the gap is unchanged (£99–109bn). The agents' lower emissions are not what the extra
    cost buys; the choice of technologies is.
* **Central dispatch removes £2bn** of the £31bn operation gap on seed 1, so most of the operation gap
  is not self-dispatch. It is forecast error, commitment and balancing, which the yardstick
  re-dispatches with perfect foresight.
* **Convergence is closer but still fails:** 8.1–11.9 %, against 11.1–12.7 % at adc24f2. The merchant
  firms build 20 GW of CCGT and no gas CCS in 2050. They emit 577–640 Mt against the planner's
  366–370 Mt.

**Caveats:**
* **Copperplate and one weather year.** The FES pathway weighs things the planner does not see:
  * network cost and siting;
  * land use and planning consent for onshore wind and solar;
  * security of supply across weather years.

  So "the pathway costs £92–117bn more" is an upper bound on what it costs for no reason.
* **The agents' government is told to track the pathway.** The pathway corner measures how well the
  market delivers a given plan, not whether the plan is right. That second question is the free corner
  and the emissions corner.
* **Pre-fix code.** See above; the re-run is the next batch.

## After the re-calibration of the short-run markets (29 Nov 2026)

One pass over the short-run markets, as the maintainer decided: sources first, a parameter set on 2025
only where no source gives it, and the other years and the volumes as checks
([calibration](calibration.md)). Code at adc24f2; results in `results/gap_*.csv`.

| run | optimal | agents | gap | investment | operation | gap % | vs baseline |
|---|---|---|---|---|---|---|---|
| **baseline** | **422** | **528** | **106 [102–111]** | **71** | **35** | **25.1** | |
| item 56 off: fixed ancillary pot | 429 | 521 | 92 | 64 | 28 | 21.6 | −9.3 |
| intraday off | 430 | 531 | 101 | 66 | 35 | 23.4 | −1.0 |
| item 57 off: no inflexibility | 423 | 507 | 84 | 61 | 23 | 19.9 | −17.7 |
| item 58 off: no forecast error or balancing | 426 | 517 | 91 | 76 | 16 | 21.5 | −10.3 |
| item 61 off: every link coupled | 429 | 533 | 104 | 66 | 38 | 24.2 | +2.1 |
| item 35 off: the central future | 429 | 528 | 99 | 62 | 37 | 23.1 | −2.6 |
| competitive_benchmark (convergence, seeds 1–3) | 423 | 470 | 47 [47–54] | 25 | 22 | 11.2 | |

The baseline is on seeds 1–3 (median seed, [range]); each item switched off is on seed 1, against the
baseline's £101.7bn on that seed.

**What changed:**
* **Interconnector traders nominate on the committed market.** They forecast GB prices from the first
  pass of the market, before plant commitment, so they missed the minimum stable output and
  inertia-forced plant. They imported 3 GW into hours that then cleared below £10, and the 2025
  back-cast mean price fell to £70 against £80 outturn. They now forecast the committed market and
  nominate the flow a coupled market would give on their own forecasts. That is a behavioural
  correction, and no parameter is fitted. The 2025 mean price is now £78.
* **The intraday share of forecast error is set on 2025:** 0.3, where the earlier assumption was 0.5.
  At 0.3 the real-time imbalance has the standard deviation of Elexon's net imbalance volume (0.60 GW).
  The 2021–2024 check gives 0.5–0.6 GW against 0.6 GW every year.
* **Balancing premiums stay at zero.** Elexon's imbalance prices do not identify them: a £30 premium
  widens the imbalance price range by only £8 against a £46 gap. That gap comes from the day-ahead
  price's own tails.
* **Reserve is sized on forecast error.** NESO's Dynamic Reserve Setting targets the 0.997 quantile of
  upward reserve error. The rule is linear in wind and solar capacity and is the same on both sides.
  It replaces 10 % of wind and solar output, which was smallest exactly when the wind dropped. The
  optimum now builds 8 GW of batteries in 2050 (5 GW before); the agents build 22 GW (16 GW before).
* **PPAs are sourced** (README item 59; [calibration](calibration.md), check 4):
  * wind and solar past its support counts as route-to-market volume on floating PPAs;
  * a plant on a pay-as-produced PPA offers below zero;
  * the suppliers' 10 % fixed-price discount stays.

**Effects:**
* **The gap moves little:** £106bn against £108bn, with operation £35bn against £37bn.
* **The coupled run** is now within £2bn of the baseline (£6bn before). It still loses 10–210 GWh a year
  from 2035: batteries hold reserve with an hour of energy behind it, against forecast errors that
  persist for hours.
* **The convergence test still fails:** 11.1–12.7 %. The merchant firms build 28 GW of batteries and
  19 GW of CCGT against the optimum's 8 and 7, and 1 GW of gas CCS against 10.

**Left open:**
* **Battery revenue:** the 2025 stack is £32k/MW against Modo's £73k. The model is hourly (README
  item 60).
* **Day-ahead price tails** are too narrow, and the mean price is about £40–46/MWh from 2035.
* **Net imports** are 8–12 TWh a year low in 2023–2025. This is the trade-off between the inertia
  requirement and interconnector flows; the requirement keeps its sourced value.
* **New-build fixed-price PPAs** are zero, because merchant wind and solar do not pay in the baseline.
* **Constraint costs** (the network stage) are next: README Phase A, on a separate branch.

## With the short-run markets (roadmap group G, 28 Nov 2026; before the re-calibration)

Since the foundations measurement the agents trade in coarse first versions of the GB short-run markets,
every choice an agent decision through `DecisionMaker` (rules as the default):

* a reserve and response market (item 56);
* plant inflexibility, with NESO's inertia requirement (item 57);
* day-ahead forecast error, an intraday auction, balancing with imbalance settlement, and BSUoS (item 58);
* explicit interconnector allocation by trader agents (item 61);
* suppliers with a forward market and a PPA market (item 59);
* a drawn future of gas and carbon prices that the agents do not foresee (item 35).

The optimum gets the same physics:
* the same holding costs;
* linearised unit commitment and the inertia constraint;
* a two-stage evaluation that commits on the forecast and dispatches the actual, with commitment final
  at the intraday stage as for the agents;
* perfect foresight of the drawn future.

Present value 2025–2054 (£bn). The baseline is on seeds 1–3 (median seed, [range]); each item switched
off is on seed 1, compared with the baseline's seed 1 (£103.0bn). Code at f744386; results in
`results/gap_*.csv`.

| run | optimal | agents | gap | investment | operation | gap % | vs baseline |
|---|---|---|---|---|---|---|---|
| **baseline** | **420** | **528** | **108 [103–112]** | **70** | **37** | **25.6** | |
| item 56 off: fixed ancillary pot | 428 | 525 | 96 | 64 | 33 | 22.5 | −6.7 |
| intraday off | 429 | 532 | 103 | 65 | 38 | 24.0 | +0.1 |
| item 57 off: no inflexibility | 421 | 506 | 85 | 62 | 24 | 20.3 | −17.6 |
| item 58 off: no forecast error or balancing | 425 | 517 | 92 | 78 | 14 | 21.6 | −11.1 |
| item 61 off: every link coupled (see caveat) | 429 | 538 | 109 | 65 | 44 | 25.4 | +6.0 |
| item 35 off: the central future | 427 | 528 | 101 | 61 | 40 | 23.6 | −2.2 |
| competitive_benchmark (convergence, seeds 1–3) | 424 | 472 | 49 [48–53] | 23 | 25 | 11.5 | |

* **The gap rises from £83bn to £108bn (20 % to 26 %), and almost all of the rise is operation**
  (£12bn to £37bn). The investment gap is about where it was (£71bn to £70bn). The short-run markets
  bring forecast error, commitment and balancing, which the agents handle with heuristics and the
  optimum re-dispatches exactly. In 2050 the operation gap is about £3.4bn a year:
  * fuel £1.8bn;
  * trade £0.7bn;
  * reserve shortfall £0.5bn;
  * electrolysers £0.3bn.

  The agents' operation also emits more. Over 2025–2054 (each period year standing for five) the
  agents' fleet emits 361 Mt as run, against 287 Mt run optimally (the planner's fleet: 392 Mt).
* **Inflexibility (item 57) is the largest single item (£18bn), and part of it comes from the yardstick.**
  The evaluator's linearised unit commitment is cheaper than any real commitment schedule, so it
  understates what inflexibility costs and overstates this part of the gap.
* **Balancing (item 58) moves the gap from investment to operation.** Balancing revenue replaces the
  fixed trading pot, so the firms build fewer batteries (16 GW in 2050 against 34 GW without
  balancing), and the investment gap falls by £13bn. Running the balancing by heuristics adds £24bn.
* **The reserve market (item 56) adds £7bn against the fixed pot**, mostly in operation. Batteries are 16 GW
  in 2050 against 12 GW with the pot, 36 GW on the foundations model and 5 GW in the optimum.
* **The intraday market hardly moves the gap**, but without it more load is lost in real time
  (118 GWh in 2045 against 7 GWh).
* **The uncertain future (item 35) adds only £2bn,** because the government, not the firms' price
  forecasts, decides most of the agents' fleet.
* **Caveat on the coupled run (item 61 off).** With every link coupled, the day-ahead market uses the
  full import capacity, so NESO has no headroom on the links in real time. Reserve is sized at 10 % of
  wind and solar *output*, which is smallest exactly when the wind drops, so the agents lose 0.1–0.4 TWh
  a year from 2040. The £6bn is therefore not yet a measurement of explicit against implicit
  allocation. Sizing reserve on forecast error belongs to the re-calibration below.

**Checks (nothing fitted; [calibration](calibration.md)).**
* **Prices:**
  * the 2025 mean day-ahead price is £68/MWh, with 208 negative-price hours (outturn 244);
  * from 2035 the mean price is about £45/MWh;
  * the 2025 battery stack is about £33k/MW against Modo's £73k, because balancing offers at cost give
    almost no real-time margin.
* **Contract volumes in 2026** ([check 4](calibration.md)), against demand of 271 TWh:
  * forwards 101 TWh;
  * route-to-market contracts 128 TWh;
  * intraday 10 TWh;
  * balancing 4 TWh.
* **PPAs: no PPA is signed under the default rules**, whereas GB has an active corporate PPA market.
  The emergent PPA market (item 59) fails this check.

**Fixed on the way** (found by the first combined batch):
* coupled links could not cut flows already scheduled in real time (1–2.7 TWh of lost load a year in
  the coupled run);
* electrolysers switched all on or all off around their willingness to pay; they now bid part-load at
  it (the hydrogen part of the operation gap fell from £1.4bn to £0.3bn a year in 2050);
* plant not committed day-ahead could not start in the intraday market.

**Next: one re-calibration of the short-run markets**, as the maintainer decided (done: see the
section above).

The scenario runs further down (no_cfd, heat_push, the ladder and the others) are on the foundations
model and have not been re-run. The figures on this page are not regenerated yet.

## Method: the same system, solved two ways

* **Run 2, many actors.** The agent-based model (`GBMarketModel`, default settings) runs 2025–2050:
  firms invest on their own forecasts and hurdle rates through CfD rounds, the government's tenders,
  the Capacity Market (T-4 and T-1) and merchant decisions; households choose heating; the hourly
  market clears every year. The volumes procured through CfDs and tenders are the government's
  decision, made against the FES pathway's capacities, so the agents' fleet of wind, solar, gas CCS and
  hydrogen power follows the pathway; what the firms decide is who builds, at what price, and the
  merchant and Capacity Market build.
* **Run 1, one planner.** `ukabm.planner.plan` solves a PyPSA capacity expansion over 5-year investment
  periods with perfect foresight at a 3.5 % social discount rate. It starts from the same fleet, faces
  the same technologies, costs, fuel and carbon paths, weather, interconnector markets and electrolysers,
  and meets the *same* realised inflexible demand as the agent run it is compared with. Build rates are
  limited by supply chains (`config.PLANNER_BUILD_MW_PER_YEAR`), net of the contracted pipeline due in
  each year; the firms are held to the same limits (`GBMarketModel.build_room`).
* **One yardstick.** Both capacity pathways are dispatched at least cost over all 8,760 hours of each
  period year by `ukabm.planner.evaluate` and costed with one definition (`ukabm.costs`): new-build
  capex, fixed O&M, fuel, carbon, net trade, unserved energy (and any reserve shortfall) and electrolyser
  value. Transfers (CfD, RO, CM payments, scarcity rents) cancel.
* **Reserve and response on both sides of the yardstick.** The planner and the evaluator hold 1,800 MW of
  frequency response on storage (with an hour of energy behind it) and operating reserve of 10 % of
  available wind and solar on thermal and storage headroom, every hour; a shortfall costs £1,000/MWh
  (`config.RESERVE`, [assumptions](assumptions.md#optimal-vs-emergent-ukabmcosts-ukabmplanner-ukabmgap)).
  The agents' market holds none, so their realised cost carries none of it.

The gap in present value 2025–2054 splits into

| part | definition | what it measures |
|---|---|---|
| investment | evaluator(agents' fleet) − evaluator(planner's fleet) | what was built, where the agents' pathway differs from the optimum |
| operation | agents' realised cost − evaluator(agents' fleet) | how the agents' fleet was run: mark-ups, heuristic storage, EV and electrolyser dispatch |
| total | agents' realised cost − evaluator(planner's fleet) | the price of decentralised decisions under this market design |

Assumptions and limitations: [assumptions.md](assumptions.md#optimal-vs-emergent-ukabmcosts-ukabmplanner-ukabmgap).

Reproduce: `python scripts/run_gap.py --jobs 11` (every run on seeds 1–3; each worker holds ~3 GB
during its planner solve, so 11 is the limit on a 32 GB machine), then `python scripts/make_plots.py`.
The results on this page come from a smaller batch sized to the machine they were run on: the
baseline on seeds 1–3 and every other run on seed 1, with 5 workers. Outputs: `results/gap_costs.csv` (cost components by run, seed, year
and pathway), `gap_capacity.csv`, `gap_annual.csv`, `gap_summary.csv` and
[gap_summary.md](../results/gap_summary.md).

## The planner held to the same target (item 10a)

The default planner has no emissions limit and no capacity target. It sees only the carbon price. The
agents' government follows the FES 2025 Holistic Transition pathway, so the agents emit less, and part
of the gap pays for that. Two "all-central corners" hold the planner to the agents' target instead.
Their difference is what the pathway itself costs, over and above its emissions.

**How to run it.** Set the scenario key `planner_target` (or pass `target=` to `planner.plan`):

| value | the planner must | built with |
|---|---|---|
| `none` (default) | nothing beyond least cost | — |
| `emissions` | emit no more CO2 over the horizon than the agents did | one PyPSA `GlobalConstraint` (primary energy, `co2_emissions` per carrier) |
| `emissions_period` | emit no more than the agents in each period after the first | one `GlobalConstraint` per period |
| `pathway` | have at least the government's capacity in each period | a minimum on existing + active new capacity per technology and period |

For example, a gap run: `gap_run("baseline", seed=1, overrides={"planner_target": "emissions"})`, or a
task `("baseline", 1, [], "emissions-matched", {"planner_target": "emissions"})` in `run_many`.

**Emissions-matched.**
* **Order.** `gap_run` runs the agents first. It then scores the agents' fleet with the evaluator,
  then makes the plan, then scores the plan. (The agents' fleet used to be scored after the plan. The
  evaluator is deterministic, so the order changes no number.) Both kinds of agents' emissions are
  known when the plan is made and are passed to `plan(..., emissions=...)`. No extra run is needed.
* **Which emissions** (scenario key `planner_emissions`; the maintainer chose `evaluated`, 29 Nov 2026):
  * `evaluated` (default): the evaluator's least-cost dispatch of the agents' fleet;
  * `realised`: `emissions_mt` from the agents' own market.

  The planner dispatches at least cost, like the evaluator. So `evaluated` compares like with like:
  the same dispatch, different fleets. The realised emissions also carry the agents' operation
  (forecast error, self-dispatch, balancing), which the planner cannot copy. In the 2025–2035
  demonstration they were 31 % above the evaluated ones, and a cap on them did not bind.
* **Cumulative is the default.** The budget is the sum over period years of 5 × the agents' emissions,
  the same weighting as the present value of cost. Cumulative CO2 is what matters for the climate, and
  it leaves the planner free to choose *when* to abate. A cap per period would also copy the agents'
  timing. `emissions_period` is there for that comparison; it skips the first period, where nothing new
  can be built in either run.
* **What is counted.** Fuel burnt × its CO2 factor after capture, per MWh of output (`TECHS`), as in the
  agents' market and the evaluator. Imports count zero on both sides.
* **What binds.** The cap binds, in the planner's own dispatch, whenever the agents emit less than the
  unconstrained plan. The plan reports the shadow price (`Plan.co2_price`, £/t in each period's
  money). That is the extra carbon price the planner needs to match the agents' emissions.

**Pathway-matched.**
* **Targets** (`planner.pathway_minimum_mw`): the targets the government agent itself uses.
  * Offshore wind, onshore wind and solar: the government's target path (`model.target_gw`: the FES
    pathway, or `config.CFD_TARGET_GW` without one), with the scenario's `cfd_targets_gw`.
  * Gas CCS and hydrogen power: the FES capacity the government tenders for (`dpa_round`).
  * Nuclear and pumped hydro: none needed. Both runs already get them as committed plant.
* **No target, no minimum.** A government that tracks no pathway sets none: no CfDs, the `fixed`
  government, the `least_cost` government (wind and solar), or no FES pathway (gas CCS and hydrogen).
* **Reachable only.** Each minimum is capped at what the build-rate limits allow by that period. The
  firms face the same limits, so the agents cannot reach more either. `Plan.pathway_target_mw` keeps the
  pathway's value and `Plan.pathway_min_mw` the minimum imposed.
* **What binds.** The minimums bind wherever the least-cost plan would build less, for example offshore
  wind and hydrogen power in 2030. The planner may build more than the pathway.

**How each corner is scored.**
* **`none` and `pathway`:** as before. `evaluate` dispatches both fleets at the published carbon price.
* **The emissions corners: both sides at the carbon price the cap implies.** The definition: the
  least-cost system at the carbon price that delivers the agents' emissions, scored on the same basis
  for both sides. In each period year, `gap_run` takes the cap's shadow price (`Plan.co2_price`, £/t in
  that year's money). It then adds the price to the published carbon price:
  * in `evaluate`, for both the planner's fleet and the agents' fleet (`evaluate(..., co2_adder=)`).
    The adder moves dispatch and is counted in the carbon cost;
  * in the agents' realised cost, as the adder × the realised emissions. The market is not re-run.

  So all three rows of the gap (planner, agents evaluated, agents realised) carry the same carbon
  price. The adder applies to GB plant only; interconnector prices stay as published. The `costs` rows
  record it in `co2_adder`. With `emissions_period` there is no adder in the first period.
* **The agents' fleet is scored twice in an emissions run:** once at the published price, to set the
  cap, and once with the adder, for the gap.

**Limitations.**
* **The cap is met exactly only in the planner's own dispatch.** The planner meets it on its sample of
  days, without unit commitment or forecast error. The evaluator sees the same shadow price over the
  full year, so the planner's fleet comes close to the cap there, but not exactly. Each gap row reports
  the evaluated emissions, so this can be checked.
* **The adder is counted as a cost.** It raises each side's carbon cost by the adder × its emissions.
  So the present values of an emissions run are not comparable with those of a `none` run. The gaps
  within the run are comparable, because both sides pay the same price.
* **It is a hard constraint.** A cap the planner cannot reach makes the solve fail with an error. That
  has not happened, but `emissions_period` is the more likely case.
* **One weather year, copperplate.** As for the gap itself.

**Demonstration (short horizon; not the headline).** Setup:
* baseline, seed 1, agents run 2025–2035;
* three period years, so present value covers 2025–2039 at 3.5 %;
* the default day sample;
* every corner on the same agent run, scored as `gap_run` scores it.

Cumulative emissions are 5 × the sum over period years, from the evaluator (the agents' market for
"realised").

| corner | planner PV £bn | agents evaluated | agents realised | gap | investment | operation | Mt: planner / agents evaluated / realised | shadow CO2 price £/t (2025 / 2030 / 2035) |
|---|---|---|---|---|---|---|---|---|
| `none` | 209.3 | 222.7 | 242.1 | 32.7 | 13.3 | 19.4 | 290 / 248 / 327 | — |
| `emissions` (cap 248 Mt) | 212.6 | 225.5 | 245.9 | 33.3 | 12.9 | 20.5 | 259 / 226 / 327 | 12.6 / 14.9 / 17.8 |
| `pathway` | 223.4 | 222.7 | 242.1 | 18.7 | −0.7 | 19.4 | 243 / 248 / 327 | — |

Capacity in 2035:
* **`emissions`:** the same fleet as `none`.
* **`pathway`:** offshore wind 65.5 GW (35.5 in `none`), solar 61.8 (80.3), gas CCS 7.5 (0) and
  hydrogen power 2.6 (0).
* **The agents:** offshore 65.5, solar 60.5, gas CCS 4.0 and hydrogen power 2.4.

What it shows, on this horizon:
* **Matching the agents' emissions is cheap and changes no fleet.** A shadow price of £13–18/t is
  enough. The planner meets it by dispatch alone. At that price the gap is £33.3bn, against £32.7bn
  with no cap. So on 2025–2035 the agents' lower emissions explain almost none of the gap.
* **The emissions match is close but not exact in the evaluator.** The planner's fleet emits 259 Mt
  there, against the 248 Mt cap (4 % over), because it is a full year with unit commitment. At the
  higher price the agents' own fleet also emits less (226 Mt).
* **The pathway explains the investment gap.** The pathway-matched planner costs £14.0bn (6.7 %) more
  than the unconstrained one. Against it, the investment gap is −£0.7bn: the agents' fleet is slightly
  cheaper, because the agents got less gas CCS than the tender asked for (4.0 GW against 7.5). What is
  left, £18.7bn, is operation.
* **Over the full horizon** (see [the batch of 29 Nov](#the-two-corners-over-the-full-horizon-batch-of-29-nov-2026)),
  the cap still changes the fleet little, and the pathway corner closes the gap to within ±£9bn.

Solves on this horizon took 30–180 s each. The full-horizon runs are for the lead agent's batch.

## How large is the gap?

Present value 2025–2054 at 3.5 % (£bn, 2024 prices), for the seed with the median gap; the baseline
on seeds 1–3 [range], every other run on seed 1 ([summary](../results/gap_summary.md)):

| run | optimal | agents | gap | investment | operation | gap % |
|---|---|---|---|---|---|---|
| ideal agents | 419 | 510 | 91 | 78 | 13 | 21.6 |
| + expectations | 419 | 510 | 91 | 78 | 13 | 21.6 |
| + cost of capital and risk | 417 | 500 | 83 | 71 | 11 | 19.9 |
| **+ strategic mark-ups (full model = baseline)** | **417** | **500** | **83 [82–84]** | **71** | **12** | **19.9** |
| baseline, onshore wind and solar held to FES levels ("pathway limits") | 434 | 498 | 65 | 53 | 12 | 14.9 |
| baseline, no reserve requirement | 416 | 499 | 83 | 71 | 12 | 20.0 |
| baseline, previous decision rules (fixed CfD volumes, CM formula, rule-based bids) | 417 | 479 | 62 | 50 | 13 | 14.9 |
| no_cfd | 417 | 459 | 42 | 35 | 7 | 10.1 |
| no_capacity_market | 416 | 494 | 79 | 67 | 11 | 18.9 |
| heat_push | 501 | 568 | 67 | 53 | 14 | 13.3 |
| high_carbon | 414 | 488 | 74 | 59 | 15 | 17.8 |
| high_gas | 453 | 521 | 68 | 52 | 16 | 15.0 |

**The gap is now about £83bn, 20 % of system cost, and it measures something different from the first
measurement.** The agents' fleet of wind, solar, gas CCS and hydrogen power is the government's
decision, taken against the FES 2025 pathway; the planner is a least-cost plan at the model's carbon
prices on a copperplate network. So most of the gap is **the published pathway against the
copperplate least-cost plan**, not decentralised decisions against a planner. Three things follow:

* **The agents' system is cleaner.** It emits 1.4 Mt in 2050 against the optimum's 4.6 Mt, and about
  130 Mt less over 2025–2054 (each period year standing for five). The optimum is held to no emissions limit, only the carbon price path,
  so part of the gap buys decarbonisation that the optimum does not choose. A planner held to the
  agents' emissions (README item 10a) would split the gap into ambition and efficiency; it is now built
  ([below](#the-planner-held-to-the-same-target-item-10a)) but not yet run over the full horizon.
* **The seeds hardly matter** (£82–84bn), because the volumes are the government's.
* **Holding onshore wind and solar to the most any FES pathway has** (51 GW and 101 GW by 2050, for
  the planner and the firms alike) cuts the gap to £65bn: the planner then builds 61 GW of offshore
  wind. Part of the default gap is the planner's freedom to build onshore wind and solar beyond
  anything the pathways consider deliverable; neither side pays for network reinforcement.

![gap over time](figures/gap_over_time.svg)

## How does it move over time?

The annual gap (baseline, seed 1) is £0.2bn in 2025, £0.8bn/yr in 2030, £4.2bn in 2035, £7.7bn in
2040, £9.1bn in 2045 and £11.1bn/yr in 2050. In 2050 the fleets differ by:

| GW in 2050 | offshore wind | onshore wind | solar | batteries | hydrogen power | gas CCS | OCGT |
|---|---|---|---|---|---|---|---|
| agents | 103 | 47 | 96 | 36 | 21 | 16 | 0 |
| optimum | 33 | 67 | 123 | 5 | 0 | 12 | 13 |

* **Offshore wind** is the largest item. The optimum builds none beyond the contracted pipeline: on a
  copperplate network offshore wind carries its grid connection in its fixed cost while onshore wind
  and solar carry none of theirs, and the optimum takes onshore wind to its build limit.
* **Hydrogen power and gas CCS** are tendered by the government to the pathway's capacities. The
  optimum builds no hydrogen turbines and keeps 13 GW of OCGT instead, burning gas in the few hours it
  needs them.
* **Batteries** follow the firms' revenue (Capacity Market, fixed ancillary and trading pots,
  arbitrage); the optimum needs about 5 GW.
* Against that, the agents' system buys less fuel and carbon, exports more and earns more from
  electrolysers: over 2025–2054, £92bn more capital and £76bn more fixed cost are offset by £18bn less
  fuel, £8bn less carbon, £59bn better trade and £11bn more hydrogen value.

![capacity](figures/gap_capacity.svg)

## Where does it come from?

The ladder idealises all agent trait groups (adaptive expectations without bias, a 3.5 % hurdle rate,
no risk aversion or budget limit, no mark-up) and then restores them one group at a time.

![ladder](figures/gap_ladder.svg)

* **The firms' traits move the gap by £8bn at most, because the firms do not decide the volumes.**
  This is the check the project set itself before reading a gap: can the agents move the quantity?
  Here, for wind, solar, gas CCS and hydrogen power, they cannot; the government decides.
* **Idealised firms leave a larger gap (£91bn).** At a 3.5 % hurdle rate more merchant batteries pay
  (47 GW against 36 GW in 2050), and none of the extra is needed. Restoring the firms' cost of
  capital removes £8bn: when the volumes are set elsewhere, dearer capital curbs the one decision
  that is the firms' own.
* **Expectations change nothing in this ladder** (the two top rungs are identical to £0.1bn).
* **Operation (£12bn)** is how the agents' fleet is run: heuristic storage, interconnector, EV and
  electrolyser dispatch and the firms' mark-ups. It is larger than in the first measurement because
  the agents' fleet now holds more storage, interconnection and electrolysis to run.

## Which market designs close it?

![levers](figures/gap_levers.svg)

* **Without new CfDs the gap halves (£42bn, 10.1 %), the opposite of the first measurement.** The
  firms then build onshore wind close to the optimum's 67 GW, but little solar (41 against 121 GW),
  and the system emits more than the optimum (6.6 against 4.8 Mt in 2050; about 30 Mt more over 30 years).
  With the government buying the pathway's volumes, CfDs are the instrument that carries the pathway's
  departures from the copperplate optimum; without them the gap is smaller and the emissions higher.
  Neither run is near the optimum.
* **Without the Capacity Market the gap falls by £4bn**, at the cost of 257 hours of loss of load in
  the agents' own run (seed 42, 2031–2045). After the clearing fix the Capacity Market costs less, and
  from 2034 it is at its £75 cap with batteries the only entrant ([known
  inconsistencies](assumptions.md)).
* **heat_push** (13.3 %), **high_gas** (15.0 %) and **high_carbon** (17.8 %) have smaller gaps than the
  baseline: a larger or dearer system makes the optimum choose more of what the pathway already has.

## What switching the default decision rules does

The defaults changed with this release (the maintainer's decision, 28 Nov 2026): CfD bids from price
expectations, a government that tracks the FES pathway, and a system operator that sets the Capacity
Market target from the reliability standard. The previous rules (fixed CfD volumes, the CM margin
formula, rule-based bids) are kept as the run "previous rules" (seed 1):

* **The gap is £62bn (14.9 %) under the previous rules against £83bn (19.9 %) under the new ones.**
  Both end with about 105 GW of offshore wind in 2050; the difference is the target-tracking
  government buying the pathway's 16 GW of gas CCS and 21 GW of hydrogen power, which the optimum does
  not choose (12 GW of CCS, no hydrogen turbines). Under the previous rules the firms build 15 GW of
  CCGT and 12 GW of OCGT for 2050 instead, and 41 GW of batteries.
* **Neither set of rules is near the optimum**, and the step between them is a change in what the
  government buys, not in how the firms decide.

## Does valuing reserve and response close it?

On the current model, no: switching the requirement off moves the baseline gap by £0.4bn (£83.3bn
against £82.8bn, seed 1). The analysis below was made on the earlier model (README item 9) and its
conclusion still holds.

Review finding B3 was that the agents' batteries earn ancillary-service and trading pots for services
the optimum did not have to provide, so part of the battery build might be system value the yardstick
could not see. README item 9 adds the requirement to both the planner and the evaluator
([method](#method-the-same-system-solved-two-ways)); the sensitivities switch it off and double it
(response 3.6 GW, reserve 20 % of available wind and solar).

| earlier model: baseline, PV £bn (median of 3 seeds, by column) | optimal | agents (evaluated) | gap | 2050 batteries, optimum |
|---|---|---|---|---|
| reserve off | 316.4 | 344.9 | 31.7 | 0.3 GW |
| reserve on (default) | 316.5 | 345.0 | 31.7 | 2.9 GW |
| reserve ×2 | 316.9 | 345.2 | 31.4 | 5.0 GW |

**It does not close the gap.** Holding the requirement costs the optimum about £0.1bn over 30 years
(£0.5bn when doubled), and the agents' fleet, with its 25 GW of batteries and 34 GW of OCGT, holds it at
almost no extra cost. The optimum meets it mostly from headroom on gas plant and existing pumped hydro,
adds 2–3 GW of batteries for response (5 GW when doubled), and from 2035 chooses to run ~20 GWh/yr
short at £1,000/MWh rather than build more. So the system needs a few GW of fast storage for these
services, not 25: **the agents' battery build follows their revenue assumptions (the fixed ancillary
and trading pots, `config.BATTERY_*`, and price arbitrage), not reserve and response value**, and the
£1.3bn/yr of excess batteries in 2050 stays in the gap. The Capacity Market is not needed for it: the
energy-only convergence run below also ends with 26 GW against the optimum's 3 GW. The requirement
has a side effect in the optimum: the batteries it adds also cut unserved energy (100 against 131 GWh in
2050).

Two limits: the requirement is a simple stand-in (a fixed response volume and a share of variable
output, no inertia, no dynamic sizing, no locational constraints), and the agents' ancillary pot is still
a fixed £100m/yr rather than a price for this requirement, so the two sides value the same service in
different ways (README item 0, B3).

## Convergence test: can the agents reach the optimum at all?

Before reading the gap as the cost of a market design, the agents must be able to get close to the
optimum when the textbook conditions hold. `scripts/run_convergence.py` runs the scenario
`competitive_benchmark`: an energy-only market with scarcity priced at VoLL only, no new CfDs and no
CM (legacy contracts run on as transfers), idealised firms (3.5 % hurdle, no risk aversion, budget or
mark-up) investing merchant on lifetime price forecasts (`decision_logic: "expectations"`), held to the
same build-rate limits as the planner. Aim: a gap below 3 % ([summary](../results/convergence_summary.md)).

With the short-run markets (group G) the benchmark also keeps textbook conditions in those markets.
The future is the central one the firms expect (`uncertain_future = false`): the optimum's foresight
of a drawn future would leave a gap by construction. Every link is coupled, as in the optimum.
Forecast error stays, because the optimum is evaluated on the same forecasts.

| seed | optimal | agents | gap | investment | operation | gap % |
|---|---|---|---|---|---|---|
| 1 | 424 | 476 | 52.8 | 26.1 | 26.8 | 12.5 |
| 2 | 424 | 472 | 48.5 | 23.4 | 25.0 | 11.4 |
| 3 | 422 | 471 | 48.7 | 25.5 | 23.2 | 11.5 |

**The test still fails: 11.4–12.5 % against the 3 % aim.** With the drawn future and explicit links
left in, it was 10.2–12.1 %, so it is not those two features that fail it. In 2050 (median of seeds):

| GW in 2050 | batteries | solar | onshore wind | offshore wind | gas CCS | CCGT | OCGT |
|---|---|---|---|---|---|---|---|
| agents | 28 | 92 | 61 | 26 | 0 | 19 | 12 |
| optimum | 5 | 124 | 67 | 33 | 10 | 7 | 15 |

* **Investment (£23–26bn).** The merchant firms build more batteries and CCGT, and less solar and gas
  CCS, than the optimum. Their fleet costs less to build but imports more (£3.7bn a year more by 2050)
  and emits more. Batteries fall from 64 GW (with the fixed pots) to 28 GW, but are still 5 times the
  optimum's.
* **Operation (£23–27bn).** The heuristics for commitment, storage and balancing cost about £1bn of fuel
  and £0.6bn of carbon a year, plus some lost load in real time on the coupled links (the
  reserve-sizing caveat above).

Until the test passes, read the headline gap as an upper bound on the cost of the market design. About
12 % of system cost is the model's own decision procedure, not the design.

*Foundations model, before group G (kept for the record):*

| seed | optimal | agents | gap | investment | operation | gap % |
|---|---|---|---|---|---|---|
| 1 | 413 | 469 | 55.8 | 36.3 | 19.5 | 13.5 |
| 2 | 416 | 469 | 53.1 | 34.3 | 18.8 | 12.8 |
| 3 | 414 | 467 | 52.8 | 34.2 | 18.6 | 12.8 |

**The test fails on this model: 12.8–13.5 % against the 3 % aim** (3.3 % on the earlier model, whose
firms were not held to the planner's build limits and built 98 GW of onshore wind). In 2050 (median of
seeds) the idealised merchant firms have:

| GW in 2050 | batteries | solar | onshore wind | offshore wind | gas CCS | CCGT | OCGT |
|---|---|---|---|---|---|---|---|
| agents | 64 | 78 | 65 | 26 | 1 | 17 | 14 |
| optimum | 5 | 123 | 67 | 33 | 10 | 7 | 14 |

* **Batteries (64 against 5 GW)** are the largest departure. The firms' batteries earn the fixed
  ancillary and trading pots (`config.BATTERY_*`), which no market clears; the optimum needs about
  5 GW for the reserve and response requirement. README items 56 and 58 replace the pots with a reserve
  and response market and with balancing revenue; on those branches this test is the first thing to
  re-run.
* **Solar (78 against 123 GW) and gas CCS (1 against 10 GW)** are built less on merchant forecasts than
  the optimum builds with perfect foresight.
* **Operation is over a third of the gap (£19bn)**: storage, interconnectors and electrolysers are run
  by heuristics, and the agents' much larger battery fleet gives the heuristics more to run.

Until it passes, read the headline gap as an upper bound on the cost of the market design: part of it
is the decision procedure and the revenue the batteries are assumed to earn. The earlier model's
result and its three asymmetries (option sets, battery revenue, heuristic operation) are in the
history of this page; matched build limits (item 20) now hold for both sides.

## How robust is the headline? (foundations review, 27 Nov 2026; earlier model)

The [foundations review](review_2026-11_foundations.md) re-solved the planner under other values of its
own assumptions and costed both fleets under each (one baseline agent run of the **earlier** model,
seed 1; investment gap only; [results/planner_sensitivity.md](../results/planner_sensitivity.md)). It
has not been repeated on the current model; the "pathway limits" run above is the one planner variant
that has. The lessons carry over: the planner's wind mix is its build limits, and the carbon value
and cost of capital move the gap by more than the seeds.

| variant | optimal | agents' fleet | investment gap | gap % | planner 2050: offshore / onshore / solar (GW) |
|---|---|---|---|---|---|
| default | 316 | 345 | 28.5 | 9.0 | 40 / 58 / 45 |
| build limits × 0.5 | 327 | 345 | 18.5 | 5.7 | 60 / 29 / 44 |
| build limits × 2 | 307 | 345 | 37.7 | 12.3 | 16 / 111 / 39 |
| onshore limit lifted | 300 | 345 | 45.3 | 15.1 | 3.5 / 129 / 37 |
| wind and solar at the CfD volumes | 328 | 345 | 17.3 | 5.3 | 63 / 28 / 33 |
| VoLL £16,950/MWh | 314 | 345 | 31.2 | 9.9 | 40 / 58 / 46 |
| carbon at appraisal values (£310 → £450/t) | 335 | 406 | 70.6 | 21.1 | 50 / 58 / 57 |
| capital at 7 % | 373 | 417 | 44.2 | 11.9 | 21 / 58 / 32 |

* **The headline is one point in a range of £17–71bn (5–21 %).** The seed range (±£1bn) is small beside
  the effect of assumptions and conventions.
* **The planner's wind mix is its build limit.** Onshore and offshore wind have the same hourly shape
  in the model (0.75 × and 1.10 × one GB profile), so the planner builds the cheaper one to its limit.
  "88 against 40 GW offshore" above compares a CfD pot share with an assumed limit, not a decision
  with an optimum.
* **About £11bn of the investment gap is the difference between the planner's limits and the CfD
  volumes.** With the planner held to the CfD's annual volumes the gap is £17bn.
* **"The optimum chooses some loss of load" is largely a sampling artefact.** The plan made at a VoLL
  of £16,950 has almost no loss of load and is £2.6bn cheaper than the default plan on the default
  yardstick: the planner's sampled hours understate scarcity. The gap is understated by at least that
  much.
* **Dearer capital and a higher carbon value both widen the gap**, because the agents' fleet is more
  capital-intensive than the planner's and keeps more unabated gas.

The review also found that the modelled Capacity Market clears at its £75 cap in most years after 2029
and does not reproduce the real auctions' entrants or prices (F11), so the Capacity Market lever above
describes this model's CM, not the scheme. Its section 5 sets out how to close the convergence residual
in steps before reading gaps of this size.

## Caveats that bias the gap

* **The two sides are not held to the same emissions.** The optimum faces the carbon price path and
  no limit; the agents' government follows a net-zero pathway. The gap therefore mixes the cost of
  more decarbonisation with the cost of decentralised decisions. The same-emissions and same-pathway
  optima (README item 10a) are now built
  ([the planner held to the same target](#the-planner-held-to-the-same-target-item-10a)); they have not
  been run over the full horizon yet.
* **The government decides the volumes.** The firms' traits cannot move the wind, solar, CCS and
  hydrogen fleet, so the ladder says little about firm behaviour in this configuration. A government
  that chooses volumes on cost (not on the pathway) is the comparison that would test it.

* **Reserve and response are simple stand-ins.** The requirement in the optimum and the evaluator
  ([above](#does-valuing-reserve-and-response-close-it)) has fixed sizes and no inertia or location, and
  the agents' market does not hold it, so their realised cost is slightly understated (about £0.1bn on
  their fleet).
* **One weather year, copperplate (overstates the gap).** The planner's onshore-heavy fleet with
  almost no storage, which accepts some loss of load, is not stress-tested against other years, and
  neither pathway pays for network reinforcement (offshore wind and onshore wind sit in different
  places). README items 26 and 17.
* **Build limits shape the optimum.** The planner may build 2.5 GW/yr of onshore wind and 6 GW/yr of
  solar and reaches the onshore limit; holding both to FES levels (the "pathway limits" run) cuts the
  gap from £83bn to £65bn. The firms are now held to the same limits.
* **Demand is held at the agents' values**, so the optimum does not choose heat-pump uptake or EV
  charging; a multi-energy optimum is README items 14–15.
* **3 seeds; investment model not validated after 2025.** Treat the numbers as an order of magnitude
  and the comparisons between runs as the result.
