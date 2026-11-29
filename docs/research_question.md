# Research question: the mix of planning and markets

*Agreed with the maintainer on 29 Nov 2026. It replaces "optimal versus emergent: the gap" as the
project's framing. The gap is still measured, but as one tool among several, not the headline.*

## The question

> **In GB's mix of planning and markets across electricity, heat and hydrogen, how does the split of
> each decision between central bodies and market actors, within and across energy vectors, shape cost,
> bills, emissions, security of supply and who bears risk? Which split works best?**

GB is neither a planned system nor a market. Some decisions are central:
* the government sets CfD volumes from a pathway (Clean Power 2030, FES) and runs the hydrogen
  allocation rounds;
* NESO sets the Capacity Market target and reserve, and plans the network (ETYS, the strategic network
  plan) and, from 2026, where things go (the Strategic Spatial Energy Plan);
* Ofgem sets the rules.

Other decisions are left to markets: firms invest, bid, self-dispatch and trade; households choose how
to heat their homes. The reforms of the last few years ran on two tracks:
* the market arrangements (REMA): national or zonal pricing, CfD and Capacity Market reform, dispatch;
* the planning side: Clean Power 2030, the SSEP and the network plan, connections reform.

REMA's own studies held the planning side fixed. This project asks how the two work **together**: in
effect, REMA plus planning.

## The design space

Each decision sits somewhere between central and market. The model represents each one as an agent
decision (government, NESO, firms, suppliers, households, traders), so it can be moved along its row by
changing that agent's rule.

| Decision | More central | GB today (baseline) | More market | In the model |
|---|---|---|---|---|
| **What is built** | the planner chooses the mix | government CfD volumes by technology from a pathway, plus merchant investment | technology-neutral auctions, or energy-only | government rules `targets`, `least_cost`, `bills`, `political`; scenario `no_cfd` |
| **Firm capacity** | a planned reserve margin | NESO target from the reliability standard, Capacity Market auction | scarcity pricing only | NESO rules `standard`, `formula`; scenario `no_capacity_market` |
| **Where** | planned siting (SSEP) | network charges (TNUoS), connection queue | zonal or nodal prices | Phase B (TNUoS for agents, zonal pricing); SSEP siting as a NESO rule (new) |
| **Running plant** | central unit commitment | self-dispatch, NESO balances | — | `dispatch: "self"` or `"central"` ([self_dispatch.md](self_dispatch.md)) |
| **Network** | the planner's network | ETYS, the strategic network plan | merchant links | ETYS limits (Phase A); the planner on the network (Phase B) |
| **Risk** | consumers carry it (CfD, regulated returns) | mixed | investors carry it (merchant, PPAs) | item 37; CfD reform options (capacity-based, deemed generation) |
| **Hydrogen** | allocation rounds (HAR), regulated transport and storage | HAR in progress | hydrogen market | a stub today; hydrogen market and HAR as a government rule (new) |
| **Heat** | heat network zoning, mandates | grants (Boiler Upgrade Scheme), Clean Heat Market Mechanism, levies | household choice on prices | household agents, `hp_grant`, levy rebalancing |
| **Across vectors** | joint planning of electricity, heat and hydrogen | each vector planned on its own | — | a siloed or joint setting of the government's rules (new) |

**Reference corners.** The **all-central corner** is the planner held to the same target as the
agents' system: the same emissions, or the same pathway (README item 10a). The gap is the distance from
that corner. A **market-led corner** moves every row to the right.

**Metrics.** Every run reports (definitions, columns and limits: [metrics](metrics.md)):
* system cost against the all-central corner;
* consumer bills, including levies and network charges;
* emissions;
* security of supply (loss of load);
* risk: who carries it (consumers through CfDs and the Capacity Market, or investors), and how much
  returns vary across seeds.

## How the work is ordered

| Step | Work | README items |
|---|---|---|
| **1. Finish what is open** | self-dispatch stages 1–3; the Phase A loose ends | 62 (new), Phase A |
| **2. Foundations** | **F1 metrics table**: the five metrics for every run ([metrics](metrics.md)) | 13, 40 |
| | **F2 planner held to the same target**: emissions-matched and pathway-matched | 10a |
| | **F3 convergence below 3 %**: why merchant firms build too many batteries and CCGT | 7, 42 |
| **3. Matrix rows as agent rules** | risk: contracts lower the cost of capital; CfD reform; merchant with PPAs | 37 |
| | what is built and firm capacity: the government and NESO rule settings above | 2, 5, 6, 22 |
| | where and network: the network inside the gap, TNUoS, zonal pricing, SSEP siting | Phase B (26, 27) |
| **4. Multi-energy** | **F4 multi-energy planner**: heat and hydrogen optimised jointly with electricity | 14, 15 |
| | **F5 hydrogen market**: price from supply and demand, storage, HAR as a government rule | 15 |
| | the cross-vector setting: siloed or joint; levy rebalancing | 23 |
| **5. Experiments** | every row moved one at a time from the baseline, plus chosen interactions (zonal pricing × SSEP siting; CfD reform × heavy planning; siloed × joint), three seeds each | 20–22 |

The order matters:
* the metrics table comes first, so every later run is scored the same way;
* the planner with the same target removes the objective mismatch from the gap (on the 28 Nov
  defaults most of the gap was the government following a pathway the copperplate optimum did not have);
* convergence makes the friction decomposition credible;
* the multi-energy planner is needed before the cross-vector axis means anything.

**Decisions for the maintainer along the way:**
* the target for F2 (emissions, pathway, or both);
* the Phase A loose ends (interconnector counter-trading, premia on constraint actions);
* whether the matrix runs go to the university HPC.
