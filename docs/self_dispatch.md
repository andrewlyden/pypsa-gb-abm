# Self-dispatch: how GB firms schedule their plant

Until November 2026 the model's day-ahead stage cleared all energy in one central auction. Thermal plant
committed on that auction's own first pass, which made it a pool: the market knew the price before
anyone committed. GB does not work like that. Under NETA and BETTA (since 2001) each firm self-commits
and self-schedules its own plant, submits physical positions (Final Physical Notifications) to NESO,
and trades the rest on the exchanges and over the counter. NESO only balances what is left in the
Balancing Mechanism.

The maintainer decided (29 Nov 2026) to model GB-style self-dispatch as an agent decision. Every
friction must have a source. Central clearing stays as the scenario option `dispatch: "central"`, so
the effect of self-dispatch on the gap can be measured.

## What the evidence says

**No GB source measures the inefficiency of self-dispatch itself.** The REMA assessment for NESO
(FTI Consulting 2025) puts the gain from moving to central dispatch at £1.9–8.2bn PV over 2030–2040.
It assumes the day-ahead cost is the same under both designs, so that gain comes from network
constraints and forecast errors. The model's network stage (README Phase A) and its forecast error and
balancing (item 58) already represent those.

The only estimates of the pure dispatch effect come from the US. They compare self-commitment with
central unit commitment:
* production cost is 0.5–4 % higher (Ahlqvist, Holmberg and Tangerås 2022, a survey);
* 4.3 % in an ISO-New England case study (Sioshansi, Oren and O'Neill 2009, "The cost of anarchy").

Wolak (2021) gives the cause: "differences among producers in their assessment of the likely market
price". A firm that thinks the price will be high commits plant that then runs at a loss at minimum
stable output. A firm that thinks it will be low leaves plant off that the system needed.

| Friction | Evidence | In the model |
|---|---|---|
| **Commitment on the firm's own price forecast** | US 0.5–4 % (above). GB day-ahead price forecasts in 2023–2025 miss by £8–10/MWh on average (mean absolute error; Frontiers in Energy Research 2025; arXiv 2611.03661) | **Stage 1.** Each firm commits its thermal plant on its own forecast |
| **Cost of trading the residual** | Bid-offer spread on near-term GB power about £0.4/MWh (DESNZ Statutory Security of Supply Report 2025); exchange fees about €0.055/MWh (EPEX SPOT, Nord Pool). GB day-ahead exchange volume about 170 TWh a year, intraday 56 TWh on EPEX (2025) | **Stage 1.** A firm trades away from its position only at a margin |
| **Deliberate imbalance (NIV-chasing)** | Traders without physical assets hold 123–198 MWh per settlement period against the system's imbalance, cutting it by 16–20 % and balancing costs by about 6 % (Cary and Morstyn 2026, Elexon party-level data). Up to 2 GW of NIV-chasing (NESO 2026). Eicke, Ruhnau and Hirth (2021): 2.2 MW per €1/MWh of expected imbalance price | **Stage 2.** A new agent group in balancing; the intraday share of forecast error is re-set against Elexon's net imbalance volume |
| **Self-supply and part-loading** | Real at NETA's start (Ofgem 2002; Newbery 2005), now small: the system ran about 55 MW long after P305 (Ofgem 2018) | **Stage 3.** Suppliers' positions carry a long bias of 55 MW in total. No part-loading |
| **Vertical integration** | "No longer a significant feature" (Ofgem 2024). Self-supply is low and integrated firms trade several times their own volumes (CMA 2016). Integrated firms: EDF, Centrica, ScottishPower, SSE (business), Drax (I&C) | **Stage 3.** Ownership and internal hedging, which take volume off the forward market but do not change dispatch |

## Stage 1: positions on the firm's own forecast

1. **The firm's forecast.** Each firm forecasts the day-ahead price with its own error. The error is
   hourly, autocorrelated like the other forecast errors (0.9 an hour), with a standard deviation of
   14 % of the year's median price (`config.SELF_DISPATCH["price_forecast_sd"]`). That is the GB
   forecasting studies' mean absolute error of £8–10/MWh at prices of £70–90/MWh, converted to a
   standard deviation (× √(π/2)). Scaling with the price level keeps 2022, when prices were twice
   as high, consistent. The errors are independent between firms (`firm_correlation` 0, an
   assumption: no source separates the common part from the firm-specific part; 0.5 is a sensitivity).
2. **Commitment.** Each firm runs the existing commitment heuristic (README item 57; its
   `commitment_policy`) on its own forecast. It expects its plant to run in full where its forecast is
   above its offer and not to run where it is below. Plant of the same type is grouped by owner, so
   each firm's plant commits on that firm's forecast.
3. **The exchange clears the residual.** The day-ahead auction then clears on everyone's offers, as
   before. A firm's committed MW are bought back (turned down) only below its offer less its buy-back
   margin, and its uncommitted MW are sold only above its offer plus its sell margin (and the start
   premium). The margins are a new decision, `exchange_policy`. The rule is half the bid-offer spread
   plus the exchange fee: £0.25/MWh.
4. **What NESO does is unchanged.** NESO keeps plant on for inertia and reserve as before (item 57),
   then intraday and balancing correct the rest.

Wind, solar, nuclear and storage are unchanged. Wind and solar already sell their own forecast
(item 58), and storage already schedules on prices as a price-taker. The friction that matters is
commitment, because a committed plant cannot follow the price down past its minimum stable output and
an uncommitted plant needs a start.

Investors' expected years (`run_market(expected=True)`) stay centrally cleared, as they also have no
forecast error.

**Reported:** `vol_self_traded_twh`, the thermal MWh traded away from self-scheduled positions on the
day-ahead exchange. It is a lower bound on exchange volume: most GB day-ahead volume is plant that puts
its whole output through the auction, and churn is about 3.

**Convergence benchmark.** The competitive benchmark keeps central clearing: textbook conditions
include complete information.

## Stage 1 results

### Back-cast (each year on its own data, seed 42, without the network stage)

Central clearing / self-dispatch (/ self-dispatch with firm errors correlated 0.5):

| | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| mean price (£/MWh; outturn 115, 198, 94, 71, 80) | 105 / 101 / 98 | 176 / 175 / 173 | 88 / 87 / 86 | 71 / 68 / 67 | 78 / 76 / 76 |
| price p95 (£/MWh) | 131 / 134 | 215 / 220 | 118 / 122 | 101 / 103 | 108 / 110 |
| system cost of the year (£bn) | 19.0 / 19.5 / 19.6 | 23.7 / 24.2 / 24.3 | 16.7 / 17.0 / 17.0 | 14.5 / 14.9 / 14.9 | 14.9 / 15.2 / 15.2 |
| **cost of self-dispatch** | **+2.6 % / +3.1 %** | **+2.1 % / +2.2 %** | **+2.0 % / +2.1 %** | **+2.4 % / +2.9 %** | **+2.1 % / +2.3 %** |
| thermal MWh traded away from positions (TWh) | 66 / 76 | 63 / 74 | 52 / 58 | 52 / 58 | 47 / 52 |
| battery margin in balancing (£k/MW) | 5.7 / 7.4 | 6.6 / 7.7 | 4.7 / 5.2 | 4.1 / 5.3 | 2.9 / 3.5 |

* **The cost of self-dispatch is 2.0–2.6 % of the year's system cost** (2.1–3.1 % with correlated
  errors). That is inside the US range of 0.5–4 %, and nothing was fitted to it: the one parameter is
  the forecast error, taken from the GB forecasting studies.
* **The mean price falls by £1.5–4/MWh**, away from outturn. Firms that commit plant they did not need
  hold it at minimum stable output, offered below cost, and that pushes the price down; plant left off
  in error has to start through the exchange at a premium. The top of the price range widens a little
  (p95 +£2–5), the direction outturn asks for. The 2025 calibration (interconnector price levels) is
  not re-set: the gap to outturn is reported, not fitted.
* **Batteries earn 10–30 % more in balancing**, from the larger mismatches.
* **Exchange volume:** 47–66 TWh of thermal output is traded away from firms' own positions, against
  GB day-ahead exchange volume of about 170 TWh. The model's figure is only the thermal residual.

### Gap (2025–2054, PV £bn; code at 6039060, results in `results/sd_gap_*.csv`)

| run | optimal | agents | gap | investment | operation | gap % |
|---|---|---|---|---|---|---|
| **baseline, self-dispatch (seeds 1–3; median seed, [range])** | **422** | **531** | **108.9 [104.8–114.3]** | **71.0** | **37.9** | **25.8** |
| seed 1, self-dispatch | 429 | 533 | 104.8 | 65.5 | 39.3 | 24.4 |
| seed 1, central clearing (`dispatch: "central"`) | 429 | 531 | 101.7 | 65.5 | 36.2 | 23.7 |
| seed 1, firm errors correlated 0.5 | 429 | 534 | 105.3 | 65.6 | 39.7 | 24.6 |

* **Self-dispatch adds £3.1bn PV, all in operation** (seed 1, against central clearing); investment
  does not move. That is about 0.6 % of the agents' realised system cost, less than the 2–2.6 % of the
  back-cast years, because thermal commitment matters less as the fleet decarbonises.
* **Correlated forecast errors** add £0.5bn.
* **Central clearing reproduces the re-calibration's seed 1 exactly** (£101.7bn).

## Stage 2: imbalance traders and Balancing Mechanism offers

### What the first version showed

Imbalance traders ("NIV chasing") were added as one agent group: they see the published imbalance
price of the hour before, expect its spread over the day-ahead price to persist, and buy (or sell) in
the intraday market against the imbalance they expect. They barely traded: an average position of
23 MW, at a small loss, with no effect on the imbalance. The reason was in the model's balancing, not
in the traders. **The model's imbalance price did not depend on the direction of the imbalance**
(correlation −0.03): with every offer and bid cost-reflective, the merit order is flat around the
day-ahead price. GB's is not:

| system price − MID (£/MWh; Elexon system prices and MID, half-hourly) | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| when the system is short | +35 | +54 | +34 | +20 | +22 |
| when the system is long | −42 | −56 | −29 | −18 | −18 |
| difference | 76 | 109 | 63 | 38 | 40 |
| model before stage 2 (2025 only) | | | | | −3 |

The re-calibration of 29 Nov had judged balancing premiums "not identified" from the width of the
imbalance price range. The direction spread identifies them directly.

### What was changed

1. **Cross-border flows are fixed at gate closure.** In real time the coupled links (Norway, Ireland)
   no longer re-trade at their day-ahead offers. NESO can change any link's flow only by a trade with
   the neighbouring operator, at the neighbour's price ± £35. NESO's GTMA trades at the
   interconnector landing boundaries bought at MID + 35 (Apr 2023 – Dec 2024); the assumption was £20.
2. **Balancing Mechanism offers by regime** (`Policy.bm_offer_regime`, the regulatory regime firms see;
   decision `bm_policy`, and `bm_markup` under `best_response`):

   | regime | gas plant | storage | status |
   |---|---|---|---|
   | `observed` (**default**) | offers at SRMC x 1.29 (FTI for Ofgem 2023: accepted offers weighted by volume); bids at SRMC x 0.85 (part-load efficiency: bids were not measured) | offers MID + £28 / bids MID − £44 (battery), + £50 / − £79 (pumped storage): Elexon 2024 bid-offer data | measured levels, not fitted |
   | `fundamentals` | offers at SRMC + £0.5 (load-following wear, Kumar et al. 2012); bids at SRMC x 0.85 (CCGT 58.5 % efficient at full load, 51 % at half load: JRC/IEA-ETSAP) | offers at water value / √η, bids at water value x √η; water value from a daily state-of-charge LP on the day-ahead prices | costs only |
   | `best_response` | fundamentals + each firm's markup | fundamentals + each owner's markup | **pay-as-bid equilibrium** (below) |
   | `cost` | cost-reflective | around the day's value of energy | reference |

   Reserve adds no opportunity cost in any regime. Headroom held for response is withheld from the
   Balancing Mechanism, which the model already does (NESO's response stacking guidance, Nov 2025), and
   Balancing Reserve keeps its payment when used.
3. **The intraday share of forecast error re-set** with the traders in place, on 2025 Elexon net
   imbalance volume (sd 0.60 GW): 0.3 → **0.31**.
4. **Imbalance traders** (`ImbalanceTrader`, decision `niv_policy`; scenario `niv_traders`, default on):
   - position = 2.5 MW per £/MWh of expected spread above the £0.25 trading cost, capped at 2 GW
     (`config.NIV_TRADING`);
   - the response is Eicke, Ruhnau and Hirth's 2.2 MW per €1/MWh, from German balancing; the cap is
     NESO's "up to 2 GW";
   - positions are set from the market without their own trades, then the intraday and real-time
     stages are run again with them.

### The pay-as-bid equilibrium (`ukabm/bm_equilibrium.py`)

The Balancing Mechanism pays as bid, so a profit-maximising unit offers above its cost of flexibility by
as much as competition for acceptance allows. In regime `best_response`:
* **Strategic groups:** each firm's gas technologies, and each owner's share of a storage fleet.
* **Residual demand:** what NESO would accept from a group at each candidate price, given its
  competitors' current offers in price order and the hour's imbalance.
* **Decision:** the group's decision maker (`bm_markup`; rule: the markup with the largest
  Σ (price − cost) × accepted MW) chooses one markup on offers and one on bids for the year.
* **Iteration:** all groups respond at once and move half-way, until markups stop moving.

What it shows, against the measured levels (2025):

| | short (outturn +22) | long (outturn −18) | imbalance price p95 (outturn 136) | CCGT markup offer / bid | battery markup offer / bid |
|---|---|---|---|---|---|
| cost-reflective, flows fixed at gate closure | +5 | −3 | 109 | – | – |
| fundamentals (with water value) | +4 | −9 | 102 | – | – |
| **pay-as-bid equilibrium, full information** | **+8** | **−14** | 107 | 0.04 / 0.07 | +£4 / −£8 |
| price-taking best response (each unit ignores its own effect and rivals' reactions) | +27 | −35 | 136 | 0.37 / 0.45 | +£24 / −£22 |
| measured levels (`observed`) | +26 | −20 | 130 | 0.29 measured | MID +28 / −44 measured |

* **Profit maximisation can produce the measured markup.** A price-taking gas plant facing the model's
  own imbalance prices chooses +37 % against the measured +29 %, with nothing fitted.
* **Whether it survives depends on what firms know about each other.** With full knowledge of rivals'
  offers and of the hour's imbalance, twelve firms undercut each other almost to cost (+4 %; the same in
  2022 and 2024). The measured +29 % says real firms behave much closer to price-takers.
* **The missing ingredient is information.** Offers are submitted before gate closure, without
  knowing the imbalance or rivals' exact offers, and as stepped curves: the setting of supply-function
  equilibrium under uncertainty (Klemperer and Meyer 1989; Green and Newbery 1992 for the England
  and Wales pool), where markups lie between the two extremes. The model's hourly, copper-plate
  Balancing Mechanism also has more units able to answer each action than notice times, ramping,
  half-hour dynamics and local constraints allow (README item 60, Phase A).
* **Since 29 Nov 2026 the default is `best_response`** (and `constraint_offers` "equilibrium" in the network
  stage): offers come from sourced costs and each firm's profit-maximising markup, not from a measured
  level, so they carry over to future years and price shocks. `observed` stays as a reference. Against
  like-for-like outturn (imbalance price - intraday price against Elexon's system price - MID, hourly,
  2025): `best_response` +4 short and -16 long, `observed` +29 and -25, outturn +17 and -13. The short side
  is the open gap: which actions set the system price when GB is short is being measured from Elexon's
  system-price stacks (docs/evidence.md, section 11), to find the fundamental the model is missing.

### Results with the earlier default (`observed`; back-cast, seed 42, without the network stage; model / outturn)

| | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| short − long spread (£/MWh) | 37 / 76 | 41 / 109 | 48 / 63 | 43 / 38 | 46 / 40 |
| short side / long side (£/MWh) | +15 −22 / +35 −42 | +22 −19 / +54 −56 | +29 −19 / +34 −29 | +24 −19 / +20 −18 | +26 −20 / +22 −18 |
| imbalance price p95 (£/MWh, hourly) | 134 / 257 | 260 / 428 | 144 / 190 | 117 / 123 | 130 / 136 |
| imbalance volume sd (GW) | 0.48 / 0.6 | 0.50 / 0.6 | 0.55 / 0.6 | 0.58 / 0.6 | 0.59 / 0.6 (set to 0.60 with an earlier version of the offers) |
| imbalance volume cut by traders (Cary and Morstyn: 16–20 %) | 7 % | 8 % | 8 % | 7 % | 7 % |

* **2023–2025 match without fitting.** The crisis years 2021–2022 are too low: the measured storage
  margins are fixed £ amounts from 2024, and a behavioural markup would scale with prices.
* **The imbalance price tails are much closer:** p95 £130 against £136 in 2025 (was £103). The low
  tail (p05 £7 against −£3) is still too high: the model has few negative imbalance prices.
* **The traders cut the imbalance by 7–8 %, against 16–20 % measured,** with positions of about
  50 MW against Cary and Morstyn's 250–400 MW. The response is a German estimate; GB traders respond
  more. This is reported as a miss, not fitted: volumes are checks.
* **The system cost moves by less than 0.2 %.** Balancing payments are mostly transfers between NESO
  and the units it calls on; they matter for bills, BSUoS and battery revenue.

### Constraint actions: local market power (network stage)

The system-wide Balancing Mechanism is competitive in the model. In 2025 NESO needs a median 421 MW
of turn-up against 25 GW on offer, and no firm is ever pivotal, so the equilibrium undercuts almost to
cost. Behind a network boundary it is different: only the units in that zone can help.

**The method** (scenario `constraint_offers: "equilibrium"`; `GBMarketModel._constraint_equilibrium`):
1. The network stage first solves at cost.
2. In each zone, the volume it accepted up (down) there is what only that zone's units can provide.
3. Each firm's technology in the zone chooses a markup against that residual demand (decision `bm_markup`),
   iterated to the pay-as-bid equilibrium. This applies to thermal offers, and to bids from any plant
   except nuclear.
4. The stage then solves again with those prices.

A pivotal unit has no competitive limit, so markups are capped (`constraint_markup_cap`, default
x 2.5 of cost on thermal offers and £150/MWh otherwise) until Ofgem's rules are modelled.

**2025 back-cast** (seed 42; NESO thermal constraint cost £1.83bn; premia £0.54bn, LCP):

| constraint offers | constraint cost | over cost |
|---|---|---|
| at cost (default) | £1.07bn | – |
| gas offers at the measured x 1.29 | £1.33bn | £0.26bn |
| **equilibrium** | **£1.71bn** | **£0.64bn** |
| equilibrium, cap doubled | £1.75bn | £0.69bn |
| equilibrium with Ofgem's TCLC fully complied with (bids at cost) | £1.31bn | £0.24bn |

The markups that emerge, with nothing measured put in:
* **CCGT offers:** median **x 1.27** of SRMC (range 1.13–2.49), against **x 1.29** measured (FTI for
  Ofgem 2023, accepted gas offers).
* **OCGT offers:** x 1.70.
* **Onshore wind bids:** £30/MWh beyond lost support.
* **Scottish hydro bids:** £90/MWh.
* **Offshore wind and solar:** none (their CfD bids are already at strike).

Ofgem's Transmission Constraint Licence Condition cases are exactly wind and hydro bids in constraint
periods (redress: Beatrice £33.1m, SSE Foyers £9.8m, Drax pumped storage £6.1m, Dorenell £5.5m, EP SHB).

**Reading it, and what is provisional.**
* **The markup levels are the robust result.** They are prices per MWh, and they match the measured
  gas uplift.
* **The totals are not yet.** At cost the model turns down 6.9 TWh of wind against 10.4 TWh measured
  (Elexon), and has £1.07bn of constraint cost against £1.29bn excluding premia: **about a third of
  the constraint volume is missing**, so part of the equilibrium's £0.64bn makes up for missing
  volume.
* **Until the volume gap is closed** (README Phase A follow-up: real-time against day-ahead limits,
  Scottish wind, interconnector counter-trading, smaller boundaries), neither the size of the premia
  nor how much the TCLC binds can be read from the totals.
* `Policy.bm_tclc` is off by default: the rule is enforced after the fact and selectively, and full
  compliance is a lever. Enforcement as an expected cost needs an Ofgem agent (roadmap).

### Per-period markups

Bid-offer prices in the Balancing Mechanism are set for each settlement period, an hour or so before
delivery. So the markups are now chosen hour by hour (scenario `bm_markup_period`: `"hour"`, the default,
or `"year"` for one markup a year).

**How a group chooses each hour's markup:**
* It does not know the hour's need for certain. It forecasts it at gate closure from the hour before:
  the need persists, with the autocorrelation the need series shows, around its mean.
* The rest is uncertain, so the group weighs five equally likely values of the need.
* For each candidate price it counts the MW NESO would accept, given its rivals' current prices for that
  hour, averaged over the five values.
* It picks the price with the largest expected profit, (price − cost) × accepted MW.
* All groups iterate as before, hour by hour.

**What it changes (2025, seed 42, network stage on, `constraint_offers: "equilibrium"`):**

| | one markup a year | a markup per hour | outturn |
|---|---|---|---|
| constraint cost (at cost: £1.14bn) | £1.81bn | £1.53bn | £1.83bn (NESO) |
| premia over cost | £0.67bn | £0.39bn | £0.54bn (LCP) |
| CCGT offer markup, median | 0.28 | 0.00 | 0.29 measured (FTI) |
| wind bid markup, median | £10/MWh | £0 | – |
| system BM, short / long spread | +12 / −11 | +9 / −7 | +22 / −18 |

* **Per hour, most hours are competitive.** Rivals can undercut each other hour by hour, so the median
  markup is zero. The premia come from the hours in which a group is pivotal on the forecast need, where
  it prices up to the cap.
* **One markup a year fits the measured levels better** (1.28 against 1.29, £1.81bn against £1.83bn). A
  yearly markup cannot be undercut hour by hour, so it behaves like a price firms stick to. That is closer
  to how often GB bid-offer prices actually change. It is not evidence that firms reprice every hour.
* **Which is right is open.** Evidence on how often units change their bid-offer prices would settle it
  (Elexon bid-offer data). Until then both are options. The default is "hour", as agreed.


## Stage 3: suppliers' long bias and vertical integration

### Suppliers' long bias

After P305 (one imbalance price, sharper prices, November 2015) the GB system ran on average 55 MW
longer than before. It was long in 68 % of settlement periods, against 62 % before (Ofgem 2018,
paras 2.27–2.28). Ofgem expected this: a single, sharper price makes being short riskier than being long.

* **A supplier decision.** Each supplier chooses its day-ahead demand position in a new decision,
  `supply_policy` (`long_mw`). The rule contracts its share of the 55 MW above its forecast demand
  (`config.SUPPLY_LONG_BIAS_MW`): 22, 19 and 14 MW for the three suppliers.
* **Day-ahead.** The exchange clears on forecast demand plus the 55 MW.
* **Real time.** Suppliers keep the position through intraday, so demand arrives 55 MW long and NESO
  balances it. Demand is paid the imbalance price for the energy it spills.
* **Only under self-dispatch.** With `dispatch: "central"` the market schedules forecast demand, so the
  bias is zero. Investors' expected years have no forecast error and no bias.
* **Assumptions.** Ofgem does not split the shift by party, so all of it goes to suppliers. The 55 MW is a
  change, not a level: the bias before P305 is not measured.
* **Switch:** scenario `supplier_long_bias: false`.

### Vertical integration

Ofgem (2024) calls vertical integration "no longer a significant feature". The CMA (2016) found that
self-supply is low and that integrated firms hedge with traded products, not with internal ones. Supply
arms can still buy directly from their own generation arms (CMA 2016, paras 7.18–7.19), and SSE and Drax
both report internal sales from generation to supply.

* **Ownership.** Four GenCos in the model own a supply book (`config.INTEGRATED_SUPPLY`). Each book is its
  electricity supply volume over 266 TWh of GB demand:

  | group | supply book | share of demand | source |
  |---|---|---|---|
  | EDF | 46.1 TWh (9.9 domestic, 36.2 non-domestic) | 17.3 % | EDF Consolidated Segmental Statement 2025 |
  | Drax | 16.0 TWh (I&C, and SME until 2025) | 6.0 % | Drax ESG Performance Report 2024 |
  | SSE | 12.1 TWh (business only) | 4.5 % | SSE Consolidated Segmental Statement 2022/23 |
  | ScottishPower | 12 TWh | 4.5 % | ASSUMPTION: about 4 million customers (SPUK 2024 accounts) × 2.7 MWh |

* **Which supplier.** All four books sit inside `BigSupplier` (40 % of demand), which stands for the large
  incumbent groups. Together they are 32 % of demand.
* **Internal hedging.** At the year-ahead forward, the forward hedge of a group's book (the supplier's
  `forward_share` × the book) is met first from the group's own expected unsupported output. That part
  is not traded: it is priced at the expected day-ahead average, with no premium, and settled inside the
  group (`internal_book`). The supplier buys only the rest on the forward market. The group's generator
  sells there only what its own `sell_share` leaves beyond the internal hedge.
* **A supplier decision.** The share met internally is `supply_policy`'s `internal_share`. The rule is 1.
  That is an upper bound: the CMA found that integrated firms trade several times their own volumes.
* **Dispatch does not change.** Hedges are financial, so the day-ahead market, balancing and the system
  cost are identical with and without integration (tested over two years).
* **Not represented.** Centrica (British Gas, 28.8 TWh in its 2022 statement) is not a GenCo in the model:
  its generation, mostly 20 % of the AGRs, is held by EDF. With `firms: "stylised"` no GenCo matches a
  group, so nothing is hedged internally.
* **Switch:** scenario `vertical_integration: false`.

**Reported:** `imbalance_mean_mw` (mean net imbalance, + short, as Elexon's net imbalance volume),
`supplier_long_mw`, `vol_internal_hedge_twh` and `internal_hedge_next_twh` (hedges met inside groups).

### Check (2025 back-cast, seed 42, without the network stage)

| | both on | long bias off | integration off | both off | outturn 2025 |
|---|---|---|---|---|---|
| mean net imbalance (MW, + short) | −39 | +12 | −39 | +12 | −78 |
| mean imbalance price (£/MWh) | 77.7 | 79.7 | 77.7 | 79.7 | 80.6 |
| forward volume for 2026 (TWh) | 67.5 | 67.5 | 105.6 | 105.6 | |
| hedged inside groups (TWh) | 58.6 | 58.6 | 0 | 0 | |
| forward premium | 4.9 % | 4.9 % | 4.5 % | 4.5 % | |

* **The long bias moves the mean imbalance by −51 MW**, from +12 to −39 MW, towards the
  measured 78 MW long. The imbalance traders take a little of it back. The mean imbalance price falls by
  £2.0/MWh, because the system is long more often, and NESO's net Balancing Mechanism payments fall from
  £28m to £5m. The day-ahead price rises by under £0.1/MWh and the system cost moves by less than 0.01 %.
* **Integration takes 38 TWh off the forward market** (105.6 to 67.5 TWh, −36 %). 58.6 TWh
  is hedged inside the groups. The market falls by less than that: generators' sales are the smaller
  side of the market, and some groups' supply books are larger than the half of their output they would
  have sold forward. The forward premium rises a little (4.5 % to 4.9 %), because hedging demand now exceeds
  forward supply by a larger share.
* **The day-ahead outcome is identical** with and without integration.
* The outturn column is a check, not a target: Elexon's net imbalance volume includes all parties, and
  2021–2022 were short on average (+77 and +27 MW).

## Sources

* FTI Consulting for NESO (2025), REMA scheduling and dispatch: core report and update.
* NESO (2026), REMA Scheduling and Dispatch Assessment; RNP call for input.
* Ahlqvist, Holmberg and Tangerås (2022), "A survey comparing centralized and decentralized electricity
  markets", Energy Strategy Reviews 40.
* Sioshansi, Oren and O'Neill (2009), "The cost of anarchy in self-commitment-based electricity markets".
* Wolak (2021), "Wholesale electricity market design".
* DESNZ (2025), Statutory Security of Supply Report.
* Ofgem (2023), Call for Input on power market liquidity; (2024) CSS decision; (2018) analysis of the
  first phase of the electricity balancing significant code review.
* EPEX SPOT (2026), annual trading results 2025; Nord Pool (2026), yearly volumes 2025.
* CMA (2016), Energy market investigation, final report.
* Cary and Morstyn (2026), arXiv 2610.28075.
* Eicke, Ruhnau and Hirth (2021), Energy Economics 102.
* FTI Consulting for Ofgem (2023), App. A1 (accepted gas offers against SRMC); NESO GTMA trades
  (Apr 2023 – Dec 2024); Elexon 2024 bid-offer data (battery and pumped storage); via PyPSA-GB's
  sourced config (`config/defaults/source/CP30.yaml`, `config/defaults/base/market/balancing.yaml`).
* JRC (2012), EUR 25406, p.19 (CCGT part-load efficiency, citing IEA-ETSAP 2010); GE GER-3567H (OCGT).
* Kumar et al. (2012), Power Plant Cycling Costs, NREL/SR-5500-55433, Table 1-1.
* NESO (Nov 2025), frequency response stacking guidance; NESO Balancing Reserve guidance.
* Ofgem (2024), TCLC guidance decision; Ofgem (Nov 2025), response to balancing costs in winter 2024–25
  (Inflexible Offers Licence Condition).
* Ofgem TCLC decisions: Beatrice (2025), SSE Foyers penalty notice (July 2023), Drax Pumped Storage,
  Dorenell, EP SHB penalty notice (Dec 2023): ofgem.gov.uk.
* Klemperer and Meyer (1989), Econometrica 57; Green and Newbery (1992), Journal of Political Economy 100.
* Elexon Insights API: system prices and net imbalance volume (`data/outturn/system_prices_<year>.csv`),
  Market Index Data (`data/outturn/mid_<year>.csv`), 2021–2025.
* GB day-ahead price forecasting: Frontiers in Energy Research (2025) 10.3389/fenrg.2025.1477248;
  arXiv 2611.03661.
* Stage 3 supply books: EDF Energy (2026), Consolidated Segmental Statement for the year ended
  31 December 2025; SSE (2023), Consolidated Segmental Statement for the year ended 31 March 2023;
  Centrica (2023), Consolidated Segmental Statement 2022; Drax Group (2025), ESG Performance Report 2024
  (electricity sales 16.0 TWh) and (2026) full-year results 2025 (internal sales from generation to Energy
  Solutions); ScottishPower UK (2025), Annual Report and Accounts 2024 (customer numbers); Ofgem, typical
  domestic consumption values (2,700 kWh of electricity).
