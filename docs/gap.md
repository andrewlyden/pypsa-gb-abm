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
  agents' emissions (README item 10a) would split the gap into ambition and efficiency; it has not
  been run.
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
  more decarbonisation with the cost of decentralised decisions. A same-emissions optimum (README
  item 10a) is the next run to make.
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
