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

### Gap

*To be filled in from the gap batch.*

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
* GB day-ahead price forecasting: Frontiers in Energy Research (2025) 10.3389/fenrg.2025.1477248;
  arXiv 2611.03661.
