# Evidence register

What we found, where it comes from, and what the model does with it. Started on 29 Nov 2026 and
added to as research and data checks happen. Every number has a source. **Status** says how it was
obtained:
* **data**: computed by us from public data (script or data file named);
* **source**: stated in a published source;
* **inference**: our reading of sources or data, not stated anywhere.

**Use** says where the model uses it: a config value, a rule, a check against outturn, or not (yet) used.
Detail lives in the linked docs; this page is the index of evidence.

## 1. Self-dispatch and dispatch frictions ([self_dispatch.md](self_dispatch.md))

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| Gain from central dispatch in GB (REMA) | £1.9–8.2bn PV 2030–40, all network and forecast error (day-ahead costs assumed equal) | FTI for NESO 2025, core report and update | source | context: not the pure dispatch effect |
| Self-commitment raises production cost | 0.5–4 %; 4.3 % ISO-NE | Ahlqvist, Holmberg & Tangerås 2022; Sioshansi, Oren & O'Neill 2009 | source | check: model back-cast +2.0–2.6 % |
| Cause: "differences among producers in their assessment of the likely market price" | – | Wolak 2021 | source | mechanism of stage 1 |
| GB day-ahead price forecast error | MAE £8–10/MWh (2023–25) | Frontiers in Energy Research 2025; arXiv 2611.03661 | source | `SELF_DISPATCH.price_forecast_sd` 0.14 |
| Near-term bid-offer spread | about £0.4/MWh | DESNZ Statutory Security of Supply Report 2025 | source | `exchange_policy` margin |
| Exchange fees | about €0.055/MWh | EPEX SPOT, Nord Pool | source | `exchange_policy` margin |
| GB exchange volumes | day-ahead about 170 TWh; intraday 56 TWh (EPEX) | EPEX annual results 2025; Nord Pool volumes 2025 | source | check (lower bound) |
| Vertical integration "no longer significant"; integrated firms trade several times their volumes | – | Ofgem CSS decision 2024; CMA 2016 | source | stage 3: internal hedging only, dispatch unchanged |
| System runs long after P305 | about 55 MW | Ofgem 2018, balancing SCR analysis | source | `SUPPLY_LONG_BIAS_MW` |
| NIV-chasing traders | 123–198 MWh per period; imbalance −16–20 %; balancing cost −6 % | Cary & Morstyn 2026 (Elexon party data) | source | check: model −7–8 % (a miss) |
| Response to the expected imbalance price | 2.2 MW per €1/MWh | Eicke, Ruhnau & Hirth 2021 (German data) | source | `NIV_TRADING.response_mw_per_gbp` |
| NIV-chasing capacity | up to 2 GW | NESO 2026 RNP call for input | source | `NIV_TRADING.cap_mw` |

## 2. Imbalance prices and Balancing Mechanism offers ([self_dispatch.md](self_dispatch.md), stage 2)

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| System price − MID, short / long | 2021 +35/−42; 2022 +54/−56; 2023 +34/−29; 2024 +20/−18; 2025 +22/−18 | Elexon system prices and MID (`data/outturn/system_prices_*.csv`, `mid_*.csv`) | data | check |
| Correlation of NIV with system price − MID | 0.26–0.54 | same | data | check |
| Imbalance price uses the most expensive 1 MWh (PAR 1) | since Nov 2018 (was 50) | Elexon P305 pages | source | model's marginal pricing |
| Accepted gas offers against SRMC | × 1.29, weighted by volume | FTI for Ofgem 2023, App. A1 p. 278 (via PyPSA-GB CP30 config) | source | regime `observed`; check for behaviour |
| Mean CCGT uplift in NESO data, 2023 | × 1.6 | FTI for NESO 2025 | source | context |
| Battery offers / bids against MID, 2024 | +£28 / −£44 (medians, 82 units) | Elexon BOD via PyPSA-GB balancing config | source | regime `observed`; check |
| Pumped storage offers / bids against MID | +£50 / −£79 (16 units) | same | source | regime `observed`; check |
| NESO SO-to-SO / GTMA trades at interconnector landing boundaries | MID + £35 (Apr 2023 – Dec 2024) | NESO Historic GTMA trades (via PyPSA-GB) | source | `BM_INTERCONNECTOR_PREMIUM` 35 |
| Interconnector counter-trade price | £128–131/MWh | FTI 2025; NESO GTMA | source | ready for the network stage (not yet used) |
| P305 effect | short prices +£10/MWh, long −£5.4/MWh (2016 against 2015) | Ofgem 2018 | source | context |

## 3. What explains Balancing Mechanism offers (fundamentals)

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| CCGT part-load efficiency | 58–59 % at full load, 50–52 % at half load | JRC EUR 25406 (2012) p. 19, citing IEA-ETSAP 2010 | source | `BM_FUNDAMENTALS.bid_share` 0.15 |
| OCGT part load | 71 % of design heat at 66.7 % load | GE GER-3567H | source | `bid_share` 0.13 |
| Cycling costs, gas CC (2011 $/MW) | hot start 35, warm 55, cold 79; load-follow 0.64 | Kumar et al. 2012, NREL Table 1-1 | source | start costs; `offer_markup` 0.5 |
| Response headroom must be withheld from the BM | – | NESO response stacking guidance, Nov 2025 | source | no reserve opportunity cost in offers |
| Balancing Reserve keeps its payment when used | – | NESO Balancing Reserve guidance | source | same |
| Pay-as-bid lifts infra-marginal offers towards the expected clearing price | – | NESO pricing proposal; Kahn, Cramton, Porter & Tabors 2001 | source | the reason to mark up at all |
| Pay-as-clear would cost about £48m a year more (static) | – | NESO pricing proposal | source | context |
| Model: full-information pay-as-bid equilibrium, system-wide | CCGT markup +4 % (2022, 2024, 2025) | `ukabm/bm_equilibrium.py` | data (model) | finding: balancing is competitive |
| Model: flexibility on offer against need, 2025 | median need 421 MW against 25 GW on offer; no firm pivotal | model diagnostic | data (model) | finding |
| Model: zonal equilibrium in constraint zones, 2025 | CCGT offers × 1.27 (FTI × 1.29) | `constraint_offers: "equilibrium"` | data (model) | finding: premium is local market power |
| One offer price serves energy balancing and constraint actions | BSC Section Q: up to 10 bid-offer pairs per unit per settlement period, submitted by gate closure; NESO flags afterwards which acceptances resolve constraints. Elexon stacks, 52 days of 2025: where a CCGT had both SO-flagged and unflagged acceptances in the same period (896 unit-periods) the prices were identical (median difference GBP 0.00); by unit, unflagged 1.37 and flagged 1.40 x SRMC estimate | BSC Section Q; NESO flagging methodology; Elexon system-price stacks | source / data | `bm_single_offer` (default): a gas firm chooses one markup against its energy-balancing acceptance plus its expected constraint acceptance (latest network stage) |
| Pay-as-bid bidders mark up even under perfect competition when demand is uncertain | units with costs above a threshold bid "the average of their cost and the marginal cost at maximum demand" (sec. 2.3, eq. 3); "under PAB competitive players will have to raise their bids above costs" (p.29). GB BM: "rational behaviour in a pay as bid market would entail: participants increasing offers up to their expectations of the marginal accepted offer" | Federico & Rahman, J. Regulatory Econ. 24(2) 2003 (Nuffield WP 2001); Frontier Economics for ESO, Review of the Balancing Market (Jul 2022) p.8 | source | the mechanism of `best_response` (acceptance over need scenarios) |
| Costs Ofgem accepts in an offer under the Inflexible Offers Licence Condition | variable costs incl. fuel, emissions, wear and expected plant-failure cost; avoidable fixed costs such as starts; shutdown costs; opportunity costs of increasing generation; a reasonable profit (guidance paras 3.12-3.16); gas units' minimum zero time typically 6 hours (consultation para 1.6); stable export limit 54 % of capacity, SRMC at SEL 109 % of SRMC at full load (LCP for ESO, Balancing Reserve CBA, Jan 2023, pp.30, 34) | Ofgem IOLC guidance (31 Aug 2023) and statutory consultation (29 Jun 2023); LCP Delta for ESO | source | start and minimum-run costs for units synchronised through the BM (open); the intraday price as an offer floor |
| Variable O&M of CCGTs rose with cycling | H-class variable fee GBP 3.78 / 4.44 / 5.10 per MWh (2024 prices), against 1.22-1.83 (2014 prices) in 2016; driven by "fewer operating hours and a greater number of starts" | DESNZ Electricity Generation Cost Study (CEPA/GHD, Mar 2025), Table 3.5 | source | offer cost: with the part-load fuel effect (0.85) about 0.95 x SRMC for a running unit; not the premium |
| Start-up fuel of gas plant (fuel in excess of the heat-rate curve from start to minimum generation) | gas CC 2.0, gas CT 3.5, coal 16.5 MMBtu per MW per start (0.586, 1.026, 4.836 MWh/MW), from all 2008 starts of WECC units (CEMS), start types not split | Lew et al. 2013, WWSIS-2, NREL/TP-5500-55588, Table 2 p.16 (OSTI 1095399); the GenX example system uses the same CC value | source | `config.START_FUEL`, priced at the year's fuel and carbon (CCGT about GBP 25/MW at 2025 prices, on top of GBP 50/MW wear) |
| Other start-fuel values (for the range) | Kumar et al. 2012 Table 1-3: gas CC 0.19 / 0.20 / 0.24 MMBtu/MW hot / warm / cold, but "1 GT and 1 HRSG only, no ST" (not usable for a CCGT); All Island Grid Study 2008 Tables 32-33: Irish CCGTs 0.2-1.8 MWh/MW hot, 0.5-5.4 cold; DIW Data Documentation 68 Table 25: CC 1.5-1.8 hot (from the AIGS), dena 2005 3.5 cold; Schill et al. 2016: CCGT cold 2.8 MWh/MW | NREL (OSTI 1046269); EirGrid/Risø; DIW | source | sensitivity range 0.2-1.8 MWh/MW (the larger values are gross start fuel, which double-counts output while ramping) |
| Start-up classes and times of GB CCGTs | hot start under 8 h off, warm 8-36/48 h, cold beyond; existing CCGT notice to synchronise 15 min, synchronise to full load 35-80 min hot, 190-240 min cold | Parsons Brinckerhoff for DECC (2014), Technical Assessment of the Operation of Coal and Gas Fired Plants, Tables 8-10 | source | `BM_STARTS.hot_hours` 8 (hot start within BM timescales) |

## 4. Market power and its regulation

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| Scottish generators bid lower (cost NESO more) when the Scottish export constraint bound | – | Ofgem / LECG response to market power concerns, 2009 | source | motivation of the zonal equilibrium |
| TCLC (SLC 20A): no "excessive benefit" in transmission constraint periods; bids only since 2024 | – | Ofgem TCLC guidance 2017; decision June 2024 | source | `Policy.bm_tclc` |
| TCLC redress | Beatrice £33.14m; SSE Foyers £9.78m (penalty, Sep 2023); Drax pumped storage £6.12m (2019–22); Dorenell £5.53m; EP SHB (penalty Dec 2023); "fifth action since 2023" | ofgem.gov.uk decisions and press releases (verified 29 Nov 2026) | source | `bm_tclc` default off (enforced after the fact) |
| IOLC (SLC 20B, Oct 2023): clean spark spread in accepted offers | £421/MWh (winter 2022–23) → £75–82; spend £23m → under £3m a winter; 8 Jan 2025 offers £2,900–5,750/MWh legal, £19m to three gas plants | Ofgem, Nov 2025 | source | check for per-period markups |
| BM concentration | HHI mean 2,680, median 2,376 | NESO pricing proposal | source | context |
| Scottish RO wind constraint payments against opportunity cost (107 farms, May 2018 – Sep 2019) | "almost £70" per MWh constrained against an RO value "under £50" (about +40 %); payment HHI 2,767 against output HHI 972 (ScottishPower, SSE about 20 % each); FPNs overstated when constraints were likely; capping at £50 saves £36.6m a year | Intini & Waterson 2023, IJIO (WRAP open copy) | source | check for the constraint-zone equilibrium (wind bid markups) |
| Bid-offer prices are submitted per settlement period | – | BSC / Elexon BOD | source | per-period markups |
| How often GB CCGTs reprice (six units, four weeks of 2025) | first offer changes between consecutive periods 3–15 % of the time; 1.8–6.6 distinct prices a day; a single price on 18–55 % of days; median offers £109–153 (1.3–1.6 x SRMC) | Elexon BOD (`data/outturn/bod_ccgt_repricing_2025.csv`) | data | `bm_markup_period` "day" (default) |
| Model: constraint premia by markup period, 2025 | annual £0.67bn; hourly £0.39bn; **daily £0.52bn** (LCP £0.54bn); constraint cost daily £1.66bn (NESO £1.83bn) | model (`constraint_offers: "equilibrium"`) | data (model) | check; CCGT markup weighted by accepted volume still to compute against FTI 1.29 |

## 5. Constraints and the network ([network_study.md](network_study.md))

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| NESO thermal constraint cost and turn-down | 2021–25: £0.84/1.71/0.98/1.48/1.83bn; 3.3/4.7/5.1/11.0/12.5 TWh | NESO constraint breakdown (`data/outturn/neso_thermal_constraints.csv`) | source | check |
| Constraint premia, 2025 | £0.54bn | LCP Delta | source | check |
| NESO day-ahead flows are unconstrained forecasts (since 22 Apr 2024) | – | NESO Day Ahead Constraint Flows and Limits | source | comparison with market flows |
| Day-ahead excess over limits, 2025, largest hour by hour across groups | 3 mapped groups 7.8 TWh; all 6 Scottish/N England groups 9.3 TWh | NESO day-ahead flows and limits | data | finding: groups bind in different hours |
| Scottish wind turned down, 2025 | 10.0 TWh; 1.7 TWh in hours with no day-ahead excess | Elexon BOAV against NESO day-ahead | data | check; within-day remainder |
| Model market flows against NESO day-ahead flows, 2025 | B2 2.2/1.9 GW, B6 3.0/3.3 GW, B7a 3.6/4.3 GW | model and NESO | data | check |
| NESO weekly actual limits against forecasts | ratio 0.94–1.19 (48 weeks from Dec 2025) | NESO OTF network congestion data | data | ruled out systematic real-time limit cuts |
| Offshore turned down by farm, 2025 | Seagreen 2.85, Moray East 1.75, Moray West 1.38, NnG 0.11, Beatrice ~0 TWh; English offshore ~0.1 | Elexon BOAV by BM unit | data | check; motivated contract-value bids |
| CfD contract status 2025 | Seagreen CfD 454 MW Pre-Start to 2026-09; Moray West Pre-Start 2027; NnG started 2025-04-16; Moray East live since 2024 (£77.67) | LCCC portfolio and generation data (via PyPSA-GB) | source | `cfd_start`, CfD by project |
| CfD wind BM acceptances averaged £64.6/MWh in 2024 | – | PyPSA-GB (Elexon) | source | option `cfd_bm_bid: "strike"` |
| Scottish wind peaks at other hours than English wind | regional series built from BM units | `scripts/build_profiles.py` | data | regional wind shapes |
| CP30 constraint cost, 2030 | £3.57bn | NESO Clean Power 2030 | source | check for projections |
| LCP Delta projection | £4–6bn around 2030 | LCP Delta | source | check for projections |

## 6. Inertia

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| Minimum inertia | 120 → 102 GVA.s (FRCR 2025, for 2025/26–2026/27) | NESO FRCR 2025; Ofgem decision 2025/26 | source | `INERTIA.requirement_gva_s` |
| Market-provided inertia, 2025 | mean 161, median 153, 5th pct 88, min 71 GVA.s | NESO System Inertia dataset (`data/outturn/neso_system_inertia_2024_2025.csv`) | data | check |
| Market below 102 GVA.s | 17 % of half-hours; mean shortfall 1.9 GVA.s | same | data | check |
| Inertia not explained by transmission plant | 14.4 + 1.64 GVA.s per GW of demand (2025); 2024 check 61 against 59 | NESO inertia less Elexon FUELHH × h_s | data | `INERTIA.demand_*` |
| NESO inertia cost, 2025 | about £43m | NESO data / constraint breakdown | source | check (model £5m) |
| NESO keeps plant on after gate closure, in the BM | – | GB arrangements (BSC) | source | `neso_actions: "balancing"` |

## 7. Interconnectors

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| North Sea Link: implicit day-ahead auction coupling N2EX GB and NO2 (09:50 UK); ramping constraint; no intraday allocation in 2025 | – | NSL access rules (Ofgem 2021, 2026); Statnett consultation; Nord Pool | source | NO2 coupled day-ahead |
| NSL capacity cap | 1,100 MW (Statnett, Mar 2023); NESO NTC 2025 "no restriction" | Statnett; NESO NSL data | source | not used (2025 flows reach 1,420 MW) |
| NSL flows, 2025 | imports 9.4, exports 0.5 TWh; in GB-negative hours −235 MW mean | Elexon FUELHH | data | check |
| GB–SEM (Moyle, EWIC, Greenlink): no day-ahead allocation since 31 Dec 2020; coupled intraday auctions only (IDA1 17:30, IDA2 08:00) | – | Greenlink access rules V2.1; JAO; Ofgem/UR feedback 2024; EPRG 2026 | source | `INTRADAY_ONLY_IC_MARKETS` |
| Continental links explicit day-ahead in 2025; recoupling only "explored" | – | JAO; UK–EU summit May 2025; UK govt Mar 2026 | source | explicit traders |
| Daily explicit capacity is use-it-or-lose-it, so its cost is sunk at nomination | – | JAO daily rules (GB–BE, Art. 35) | source | `IC_NOMINATION_COST` |
| Flows against the price difference after decoupling | 13.8 % (Q1 2021), 8.7 % (Q2 2021); 2–4.5 % when coupled | Guo & Newbery, EPRG 2102 | source | check for traders |
| Flows by link, 2025 (import/export TWh) | France 22.6/0.7; NSL 9.4/0.5; Nemo 3.7/1.8; BritNed 2.9/2.5; Viking 4.8/2.2; Ireland 0.5/7.2 | Elexon FUELHH | data | check |
| French links in GB-negative hours | still importing about 1.1 GW | Elexon FUELHH, MID | data | check |
| Flows against the price difference, 2025 (all flowing hours; spread above £5 in brackets) | France 16.5 % (12.1); Norway 13.6 % (10.6); Belgium 27.5 % (23.2); Netherlands 30.6 % (25.5); Denmark 23.3 % (17.8). Model (2025, seed 42): 15.0 (11.4) / 16.8 (15.7) / 19.9 (15.5) / 18.6 (13.7) / 17.3 (13.0) % | Elexon FUELHH, MID, ENTSO-E neighbour prices | data | check: passes; the model's traders flow against price a little less often than real ones on Belgium, Netherlands and Denmark. An earlier figure (43.8 / 51.2 / 42.0 %) was a bug in the check script: explicit-link import blocks sit at the exchange floor after nomination, and the script read that floor as the neighbour's price |
| Flows by link, 2025, model (import/export TWh) | France 22.0/4.6; NSL 8.3/0.7; Nemo 3.8/3.0; BritNed 3.3/3.5; Viking 5.5/3.9; Ireland 0.8/7.6 | model, seed 42 | data | check. Corrected 30 Nov 2026: the export excess was trader behaviour after all. One holder per link nominated the full capacity or nothing, see the rows below |
| Day-ahead sequence on the explicit GB links: capacity bought, and the GB leg committed, before either day-ahead price is known; the EU leg after the GB price but before SDAC's; nomination after both | JAO daily auctions 08:50-10:00 (BritNed GMT; IFA, Nemo CET); EPEX GB 09:20 and N2EX 09:50 UK; SDAC 12:00 CET; nomination BritNed 10:30-13:30 GMT, Nemo 12:05-14:00 CET | Nemo Link access rules v4 (Art. 6, 26); JAO IFA day-ahead rules 2022 (Art. 27.1); Frontier/LCP "Brexit and interconnectors: a GBP 45m problem?" (Mar 2021) p.2; BEIS consultation Sep 2021 para 23 | source | holders nominate on forecasts (`ic_dispersion`) |
| Partial flows on the explicit links, 2025: share of hours at 10-90 % of capacity (either direction) | Belgium 0.54, Netherlands 0.47, Denmark 0.73; every link reaches full capacity in every month (no outage explains it); France 0.68 (IFA1 at 1.5 GW Oct-Dec, ElecLink out in Jan). Model with one holder per link: 0.10 / 0.11 / 0.12 (full capacity or nothing in 80-85 % of hours, hourly ramps to 1.9 x capacity) | Elexon FUELHH (`scripts/fetch_ic_flows.py`, `data/outturn/ic_flows_hourly_2025.csv`) | data | check for `ic_dispersion` |
| GB-FR spread forecast error at the D-1 horizon | MAE EUR 5.49 (best ARX, Jan 2019-Jan 2020; simpler methods 6.96-8.33); EUR 14.72 in Q2 2021 | Guo and Newbery 2021, "The cost of uncoupling GB interconnectors", Energy Policy 158, 112569 (EPRG 2102), Tables 1 and 5 | source | `IC_TRADER_DISPERSION` day_ahead_sd_share 0.17 (2019, x 1.25 sd/MAE on a EUR 39.5 FR mean); 0.29 (Q2 2021) a sensitivity |
| Neighbour intraday price around its day-ahead price | RMSE EUR 7.97 (MAE 5.00) of the day-ahead price as the forecast of the German ID3 index, hourly, 2016 - Sep 2018 | Narajewski and Ziel 2019, arXiv 1812.09081 | source | intraday_sd_share 0.22 (on a mean of about EUR 36); no 2021-25 or FR/NL/BE figure found |
| Interconnector ramp limit | 100 MW/min per HVDC link unless agreed otherwise (GC0154, Ofgem decision 15 Mar 2024; 50 MW/min rejected) | Ofgem GC0154 decision letter | source | not binding hourly (a full reversal of 1 GW takes 20 min); not modelled |
| Risk discounts at which explicit traders break even | IFA EUR 2.35, BritNed 0.85, Nemo 3.19 per MWh (2019) | Guo and Newbery 2021, Table 2 | source | not used; of the order of `IC_NOMINATION_COST` (GBP 2) |
| Several holders per explicit link (`ic_dispersion` "holders", default): each nominates day-ahead and re-trades intraday on its own view of the neighbour's price (sd 0.17 and 0.22 of the neighbour's mean price), opposite nominations netted | 2025, seed 42, one holder -> holders (outturn): hours at 10-90 % of capacity BE 0.10 -> 0.60 (0.54), NL 0.11 -> 0.61 (0.47), DK 0.12 -> 0.54 (0.73); gross imports 47.6 -> 43.1 TWh (43.8), exports 21.2 -> 17.3 (14.7); day-ahead negative hours 197 -> 175 (IMRP 168); intraday negative hours 60 -> 194 (MID 244); flows against price BE 21 -> 19 %, NL 19 -> 17 % (27.5, 30.6) | model; Elexon | data | default. Left: Ireland (intraday-only, implicit coupling: 60 % of hours at full export against 17 %; the SEM price does not respond to the flow) and North Sea Link (imports 6.6 against 9.4 TWh) |
| North Sea Link with losses only (`ic_implicit_spread` "losses"; default stays the GBP 12 `IC_SPREAD`, fitted to 2025 gross flows) | 2025, seed 42: imports 6.6 -> 8.2 TWh (9.4), hours near zero 27 -> 6 % (6 %), exports 0.8 -> 1.5 TWh (0.5); day-ahead p05 24.2 -> 17.8 (IMRP 13.0). Outturn: GB below NO2 by more than GBP 2 in 11.7 % of hours, with NSL averaging -62 MW in them (exporting over 500 MW in a third of them); the model exports at full capacity in 99 % of them | Elexon FUELHH; LCCC IMRP; Energy-Charts NO2; model | data | option, not default: the missing piece is NSL's ramping constraint in its implicit auction (value not yet sourced) |

## 8. Negative prices and renewable bidding

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| GB negative day-ahead hours, 2025 | 190 h (min −£30.5); 305 negative half-hours; MID-based 244 h | Electricity Maps; Modo; our MID count | source / data | check (counts differ by series) |
| CfD negative-price rules | investment contracts and AR1: paid; AR2–3: no payment in runs of 6+ negative hours; AR4+: no payment in any negative hour | DECC 2015 consultation; BEIS 2020 AR4 consultation; Modo | source | offer rules (AR1–3 bid −strike) |
| RO buy-out price | £64.73 (2024–25); £67.06 (2025–26) | Ofgem | source | `Policy.ro_value` |
| REGO prices | under £1 to Mar 2023; above £15 by Oct 2023; under £1 by Apr 2025; £0.3–2 late 2025 | Cornwall Insight; Good Energy; TotalEnergies; Drax | source | `REGO_PRICE` |
| FiT capacity | about 6.5 GW, 99 % rooftop PV | Ofgem FiT annual report 2024 | source | not yet used |
| Minimum half-hourly CCGT output | 2.5 GW (2019) → 1.2 GW (2025) | NESO data via pv-magazine, Jun 2026 | source | CHP must-run share 0.30 |
| CCGTs in GB-negative hours, 2025 | 2.7 GW (model 0.3) | Elexon FUELHH | data | motivated CHP must-run |
| CHP CCGTs | Grain 1,404, VPI Immingham 1,252, Saltend 1,200, Fellside 105 MW | DUKES 5.11 (CHP flag) | source | `support: chp` |
| Who sets GB negative prices | no published bid-curve analysis; drivers: subsidised renewables, nuclear must-run, interconnectors (Modo 2024); REGOs keep "most negative prices above −£5/MWh"; interconnectors increasingly set the most negative prices at midday | Modo Sep 2024 (teaser); Aurora; Watt-Logic May 2025 | source | merchant offer at −REGO; midday interconnector tail open |
| Embedded benefits at negative prices | about £0–1/MWh: avoided BSUoS ended Apr 2021 (CMP333), BSUoS off generators Apr 2023 (CMP308); TNUoS embedded export tariff only in Triads; AAHEDC £0.41/MWh | Ofgem CMP333; NESO BSUoS, AAHEDC | source | ruled out as a source of negative-price depth |
| Embedded capacity 2025 | wind 6.6 GW; solar 17.2 → 21.6 GW; FiT 6.49 GW (99 % solar) | NESO embedded forecasts; Ofgem FiT report | source | not yet used (price-taking small solar) |
| Price forecast accuracy, state of the art | MAE about 10–14 % of price (EPEX-DE benchmarks); no evidence that generators forecast better than public models | Lago et al. 2021; Ben Amor et al. 2024 | source | keeps `SELF_DISPATCH.price_forecast_sd` 0.14 |
| Negative-price runs (MID, hourly) | share of negative hours in runs of 6 h or more: 41 % (2023), 42 % (2024), 54 % (2025); median run 2–4 h | Elexon MID | data | AR2–3 CfD 6-hour rule matters about half the time (open: run-aware AR2–3 offers) |
| CfD negative-price rule by round | investment contracts and AR1 paid at negative prices; AR2–3 not paid in runs of 6+ hours; AR4+ never | DECC 2015 consultation; BEIS 2020 | source | model: IC/AR1–3 bid −strike; AR2–3 should bid about 0 in expected long runs (open) |
| Depth of negative prices, 2025 | MID: 488 negative half-hours, mean −£10.8, 10th percentile −£26, min −£103. Model: 212 negative hours, all at −£0.5 (merchant wind's offer less its £1 REGO); with REGO at 0 the model has 4 | Elexon MID; model | data | open: the count matches only through near-zero offers; the depth is missing (candidate: embedded benefits, untested) |
| 2025 price decomposition (no network) | all fixes £74.2; SEM back in day-ahead +£3.3; central dispatch +£3.1; traders at £12 +£0.9; NESO actions in day-ahead 0 | model | data (model) | the 6 % shortfall against MID is SEM intraday-only and self-dispatch over-commitment |
| Day-ahead baseload price | 2021–25: £127.5 / 211.8 / 97.3 / 75.7 / 83.9 (nominal) | data/history/annual_inputs.csv | source | comparator besides MID (MID 2025: £79.9) |

## 9. PPAs and contracts ([calibration.md](calibration.md))

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| Floating PPA discount, operating GB wind | 5 % (generation-weighted), median 6.5 %, range 1–16 % | Greencoat UK Wind half-year report 2026, p. 13 | source | route-to-market volume |
| Fixed-price PPA risk discount | 20 % (P25, 10-year) | KYOS PPA Insights, June 2026 | source | supplier 10 % discount within range |
| Pure fixed-price risk premium small | – | Chatziandreou & Karbach 2026 | source | context |
| GB season-ahead baseload forward (LCCC BMRP, LEBA broker trades) against the day-ahead prices that followed (IMRP), by season | summer 2021 48.5 against 101.1; winter 2021/22 102.5 / 201.9; summer 2022 168.2 / 224.8; winter 2022/23 405.3 / 148.7; summer 2023 207.1 / 83.6; winter 2023/24 128.8 / 73.6; summer 2024 80.5 / 67.4 (+19.5 %); winter 2024/25 86.0 / 97.5 (-11.8 %); summer 2025 83.5 / 72.1 (+15.8 %); winter 2025/26 84.8 / 74.4 to December (+13.9 %) | LCCC (BMRP via the Drax investment contract; IMRP), OGL | data | check on the forward market: in calm years the season-ahead price has been about 8 % above the day-ahead prices that followed (2024-25); 2021-23 are dominated by the gas crisis (the forecast error, not a premium). `data/outturn/bmrp_daily.csv` (`scripts/fetch_bmrp.py`) |

## 10. Reserve

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| Dynamic Reserve Setting targets the 0.997 quantile of upward reserve error | z = 2.75 | NESO | source | `RESERVE.forecast_z` |
| Imbalance volume (NIV) standard deviation | 0.60 GW hourly (2025) | Elexon | data | `INTRADAY_ERROR_SHARE` 0.31 |

## 11. Fuel prices and the shape of the day-ahead price

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| What Elexon's MID is | EPEX half-hour, 1-, 2- and 4-hour products traded within 8 hours of the submission deadline (timebands 1–5 weighted 1, 6–12 weighted 0); day-ahead auction, overnight, peak and extended-peak products weighted 0; individual liquidity threshold 25 MWh; window moved from gate closure to the submission deadline by P377 (2019). Nord Pool's MID volume is zero (Elexon API, 2025) | Elexon, MIDS review 2023 (Table 1.1); Ofgem P377 decision; Elexon CP1359 (2011: the day-ahead auction "is not used" for MID) | source | MID is near-delivery intraday trading, not a day-ahead price: the model's day-ahead price is compared with Ofgem's day-ahead baseload series, its intraday price with MID, and its imbalance price - intraday price with Elexon's system price - MID (`ukabm/outturn.py`, since 29 Nov 2026). Checks made against MID before then (price level "about 6 % low", the hourly shape, negative hours, flows against price) are to be redone |
| Like-for-like price checks, model / outturn (seed 42, daily gas price, no network stage) | day-ahead against Ofgem day-ahead baseload: 2023 88.5 / 97.3; 2024 67.0 / 75.7; 2025 75.0 / 83.9 (about 10 % low). Intraday against MID: 92.3 / 93.5; 74.8 / 71.4; 83.0 / 79.9. Imbalance - intraday, short / long, against system price - MID: 2023 30.8 / -26.0 against 33.5 / -29.1; 2024 27.7 / -25.4 against 19.6 / -18.2; 2025 29.9 / -25.0 against 22.2 / -17.6. Intraday negative hours 34 / 56 / 62 against MID 214 / 248 / 244 | model; Ofgem; Elexon | data | the model's intraday level is right and its day-ahead about 10 % low: in the model intraday averages about GBP 8 above day-ahead (2024-25). GB intraday and day-ahead prices are highly correlated and close (Modo Energy, 2024), so an average spread of that size is one competitive traders would arbitrage. Imbalance spreads are 35-40 % too wide in 2024-25 on the like-for-like basis (the earlier match was against day-ahead) |
| Inputs measured against MID (via PyPSA-GB, which treats MID as the day-ahead price) | storage BM offsets (battery MID +28 / -44, pumped storage +50 / -79; `BM_OFFERS`); interconnector BM premium (MID + 35; `BM_INTERCONNECTOR_PREMIUM`) | PyPSA-GB balancing.yaml, CP30.yaml | source | storage offsets now apply around the model's intraday price (`bm_storage_reference` "intraday"); 2024-25 imbalance spreads move by under GBP 1. The interconnector premium is applied to the neighbour's price, not a GB price: open |
| Intraday interconnector trading (`ic_intraday` "traders"): explicit continental capacity re-traded intraday at the neighbour's price +/- GBP 2 (JAO intraday allocation on IFA, IFA2, Nemo, BritNed; BritNed intraday buy-now from 2024), North Sea Link fixed (no intraday allocation) | 2025: intraday mean 83.1 -> 80.2 (MID 79.9); imbalance price mean 83.4 -> 80.4 (system price 80.6); intraday - day-ahead in the cheapest tenth of hours +31 -> +22 (GB +2); correlation with MID 0.61 -> 0.66 | JAO intraday allocation rules; BritNed access rules 2024 and participant forum 2024; model | source / data | default; the earlier rule offered the links intraday at NESO's cross-border balancing premium (GBP 35) |
| Imbalance spreads by Balancing Mechanism regime, 2025, hourly (imbalance - intraday when short / long) | observed (gas offers at 1.29 x SRMC): +29 / -25; best_response (pay-as-bid equilibrium): +4 / -16; outturn (system price - MID, hourly means): +17 / -13 (half-hourly: +22 / -18) | model; Elexon | data | the two regimes bracket outturn on the short side. FTI's 1.29 is over all accepted gas offers, constraint actions included, while system-wide energy balancing is competitive (section 3): the energy-balancing markup lies between. Being measured from Elexon's system-price stacks (which actions set the price, flagged or not, by fuel), not fitted |
| Who sets the system price, and at what level (Elexon system-price stacks, 52 sample days of 2025, one in seven; energy actions = not SO-flagged with NIV-tagged volume; price setter = PAR volume > 0) | short (offers): price setter CCGT in 67 % of periods, batteries and unclassified units (mostly batteries) 27 %, pumped storage 3 %; price setter at MID + 19.7 (median 18.1). CCGT energy offers at 1.33 x an SRMC estimate (daily SAP gas, 52 % efficiency, carbon GBP 67.4/t), uniform across units (each top unit 1.28-1.36, incl. Keadby 2 at about 63 % efficiency: about 1.6 x its own cost), little dependence on tightness (quartiles 1.27-1.33) or hour (1.17-1.43). Batteries MID + 16, pumped storage + 21. Long (bids): price setter CCGT 36 %, batteries 13 %, pumped storage 13 %, wind 12 %; at MID - 15.9; CCGT bids at 0.81 x SRMC | Elexon Insights API, balancing/settlement/stack (BMRS licence); Elexon BMU reference | data | the bid side matches the part-load fundamental (0.85). The offer premium is in energy balancing, not only constraint actions, and is common to units of different cost: pricing towards a shared level, as pay-as-bid theory predicts for inframarginal units, not cost-based. The model's best_response gives near-cost offers because its up-offers come from headroom on units at or above the day-ahead margin; the missing fundamental is being researched (sources first) |
| 2025 short-run checks after the interconnector and single-offer fixes (seed 42, network stage every hour; model / outturn) | network stage now energy-balanced (turn-up 10.8 TWh, turn-down 10.8; before 15.9 against 10.3, intraday and BM interconnector trades were missing from its injections); imbalance - intraday hourly: observed regime +29.3 / -25.4, best_response +4.4 / -15.9, best_response with one offer for energy and constraints +9.1 / -13.7, outturn +17.4 / -13.4 (hourly means; half-hourly +22.2 / -17.6); imbalance price mean 77.3 / 80.6; pumped storage 0.63 / 1.31 TWh; gas after redispatch 84.5 / 77.3 TWh; exports after balancing 22.0 / 14.8 TWh | model; Elexon; NESO | data | the long side matches from fundamentals; the short side is halfway (open: start and minimum-run costs of units synchronised in the BM, the intraday price as an offer floor); the redispatch replaces curtailed wind with CCGT only (NESO also uses interconnectors, pumped storage and batteries; open) |
| Units synchronised through the BM (`bm_starts`): hot gas units not running offer from 0 MW at SEL cost (1.09 x SRMC) plus a start over the minimum zero time (6 h) | 2025: imbalance - intraday short +8.95 (+9.08 without); the start offers are rarely reached because committed headroom covers the need | Ofgem IOLC consultation para 1.6; LCP for ESO CBA p.34; model | source / data | kept (the mechanism exists in GB); the short-side gap (+9 against +17) stays open |
| 2025 effect of start-up fuel (config.START_FUEL) | day-ahead mean 75.0 -> 74.7 (IMRP 80.7): more bridging at minimum output offsets the higher start premium at peaks; gas 74.0 -> 75.4 TWh (outturn 77.3). Day-ahead distribution against IMRP: p05 6.5 / 13.0, p50 78.8 / 81.3, p95 128.2 / 122.9, negative hours 216 / 168 | model; LCCC | data | the day-ahead gap is in surplus hours (too cheap, too often negative), not at peaks (open) |
| NESO counter-trades on the interconnectors in the redispatch (`constraint_ic_trades`): import more or export less (export more or import less) within each link's capacity at the neighbour's price +/- BM_INTERCONNECTOR_PREMIUM (GBP 35, GTMA trades) | 2025: constraint turn-up 10.8 -> 6.6 TWh (NESO constraint offers 6.3); counter-trades 4.5 TWh up, 1.0 down; net imports after balancing and counter-trades 17.9 -> 26.9 TWh (outturn 29.1); gas after redispatch 86.0 -> 81.7 (77.3); NESO-basis carbon intensity after redispatch 136.8 -> 132.6 g/kWh (129.7); constraint cost 1.49 -> 1.28 GBP bn (NESO thermal 1.83, 1.29 excluding premia); turn-down 10.0 TWh (NESO bids 14.0) | NESO historic GTMA trades; PyPSA-GB CP30.yaml; FTI for Octopus 2025 (2050: "constrained-on is mostly interconnectors"); model | source / data | default; the premium is measured against MID (a GB price) but applied to the neighbour's price (open) |
| GB day-ahead auction prices, hourly | LCCC's IMRP: volume-weighted EPEX GB 60-minute and N2EX GB hourly day-ahead auctions (CfD Standard Terms, Condition 21.2); complete 2021–2025; annual means £117.8 / 204.7 / 94.1 / 72.5 / 80.7. Checks: NESO's copy of the N2EX auction (from 20 Sep 2021, UTC hours) within ±£0.5 a year; Ember's UK series is IMRP in euros. Not usable: Nord Pool (licence; API 401), ENTSO-E (GB publication stopped 15 Jun 2021), EPEX pages (403; terms) | LCCC data portal (OGL); NESO data portal; Ember; ENTSO-E notice of 1 Jul 2021 | data | `data/outturn/imrp_hourly.csv`: the day-ahead comparator in `ukabm/outturn.py` |
| IMRP scrutinised (definition, history, conventions) | Condition 21.2 (AR3, AR4, AR6 terms; AR1 19.2 equivalent): the published price if the sources agree, else the volume-weighted average; fallback to the same hour 7 days before; same calculation for all intermittent CfDs (Annex 5 principle A). From 1 Jan 2021 GB's two day-ahead auctions decoupled (EPEX 09:20, N2EX 09:50 UK) and the IMRP became their volume-weighted average (LCCC notice, 18 Dec 2020). N2EX became a GB-NO2 implicit auction from 1 Oct 2021. Period 1 starts at 00:00 UK (23 and 25 periods on clock-change days). Actuals are a separate dataset from forecast IMRP; no revision clause; no fallback days found (no day equal to the week before). Half-hourly auctions excluded. IMRP - N2EX: median absolute GBP 0.87, 95th percentile 5.56, larger in 2021-22 (mean absolute 3.70 and 2.93). No better free source (Ofgem's monthly series is OTC broker trades; LCCC BMRP is season-ahead; Elexon has no auction price) | CfD Standard Terms; LCCC notices and data portal; EPEX and Nord Pool notices; DESNZ recoupling response (Aug 2023) | source / data | IMRP is the day-ahead comparator, described as the volume-weighted GB hourly day-ahead auction price; the IMRP-N2EX gap is its measurement uncertainty. File checksum (sha256) b148a821179ea0e4404ad3329f9a875c4cca6ddb7071c235f3d1c4dee03c74e4 |
| MID against the day-ahead auction (IMRP), hourly | mean difference 2021 -5.3, 2022 -6.6, 2023 -0.6, 2024 -1.1, 2025 -0.8 GBP/MWh; hourly MAE 10-33; correlation 0.74-0.89. MIDS reviews 2024 and 2025: the day-ahead auction is 75 % and 72 % of exchange volume and weighted 0; no day-ahead product trades in MID's 8-hour window; Nord Pool's MID defaults to zero in over 99 % of periods | Elexon MIDS v9.0 and reviews 2023-2025; LCCC; Elexon | data / source | MID is close to the day-ahead price on average in 2023-25 but is a different market hour by hour. PyPSA-GB validates its day-ahead stage against MID (and labels APXMIDP as N2EX in `scripts/market/elexon_data.py`, which is EPEX) |
| Biomass-conversion fuel cost (delivered wood pellets) | Drax "generation fuel costs" over biomass output: 2022 GBP 107.3, 2023 117.1, 2024 116.8, 2025 109.9 per MWh electric (2021 about 87 net of coal and gas); by tonnage at Drax Power Station GBP 224.9/t (2024) and 212.9/t (2025), 47.6 and 45.1 per MWh of fuel at 4.722 MWh/t; Drax "biomass generation cost >GBP 100/MWh" for 2023; efficiency "c.39%" after the turbine upgrade (implied 38.5-41.0 %) | Drax FY2022 results p.3 and slides p.42; FY2024 slides p.32; FY2025 slides p.33; ESG Performance Reports 2024 p.6, 2025 p.18; Capital Markets Day 2019 slides 39, 42, 51; Argus Biomass Markets (MWh/t ratio) | source | `BIOMASS_FUEL_NOMINAL` (34 / 42 / 46 / 46 / 43 per MWh of fuel, 2021-25) and efficiency 0.39: SRMC about GBP 116 in 2025 and RO offer about GBP 51 (was GBP 7 with an unsourced GBP 25 fuel price, which matches BEIS's long-run "mid" pre-combustion scenario quoted by Ember) |
| Drax units' support 2021-2025 | unit 1: investment-contract CfD (strike GBP 132.47 at end 2023, 138.16 end 2024; reference: season-ahead baseload); units 2-3: RO at 1.0 ROC/MWh; unit 4: RO capped at 125,000 ROCs a year (about 2 % of its output), "partly on RO credits and partly in the balancing market"; Lynemouth: investment-contract CfD (GBP 145.02 Apr 2024 - Mar 2025) | CfD register (Nov 2019); DESNZ 2018 government response on biomass conversion (Annex C p.33, p.7); Drax announcement 20 Aug 2018; Argus 15 Jan 2025 pp.9-10; Drax FY2024 results p.46 | source | unit 4 (645 MW) entered as merchant until the 2027 dispatchable CfD; unit 1 and Lynemouth stay entered as RO (both baseload; at 2025 costs their CfD offer is within about GBP 10 of the RO offer) |
| 2025 effect of the biomass fuel cost (model before / after / outturn) | day-ahead mean 74.7 / 77.6 / 80.7 (IMRP); p05 6.5 / 23.1 / 13.0; net imports after balancing 26.9 / 29.8 / 29.1 TWh; gas day-ahead 75.4 / 77.9 / 77.3 TWh; imbalance price mean 77.1 / 79.8 / 80.6; biomass output 20.0 / 14.4 / 19.9 TWh | model; LCCC; NESO; Elexon | data | open: biomass now runs too little. Pellets bought under long-term contracts have an opportunity cost near the spot price, at or below Drax's average cost in 2024-25 (Argus CIF NW Europe USD 193-204/t), and Drax described "baseload ROC generation" (FY2022 results p.3); a spot-based marginal cost needs a sourced USD/GBP series |
| 2025 model day-ahead against IMRP (seed 42, daily gas price) | mean £75.0 against £80.7; MAE 15.3; correlation 0.74 (0.65 against MID); negative hours 219 against 168; evening peak (16:00-18:00 UTC) £13-23 low in both seasons; summer mornings £9-13 low | model; LCCC | data | check |
| 2025 model intraday against day-ahead, by hour | intraday - day-ahead +£11-13 at night and midday, +£1-3 at the evening peak; by day-ahead decile +£33 (cheapest) to -£11 (dearest). GB (MID - IMRP): within ±£5 in every hour | model; LCCC; Elexon | data | the model's intraday auction flattened prices: storage valued its energy at the day's mean day-ahead price. Now its water value (`intraday_storage_value` "water_value") |
| GB gas System Average Price, daily, 2021–2025 | annual means £39.0 / 71.2 / 34.4 / 28.7 / 30.4 per MWh; 2025 January–February at 1.4× the annual mean, November–December 0.8×; 2021 from 0.4× (February) to 2.4× (December) | ONS, System Average Price of gas (National Gas Transmission), dataset of 26 Nov 2026 | data | `gas_shape`: the daily price in back-cast years (the model's 2025 annual gas price, £30.45, is the same as the SAP mean) |
| 2025 model price against MID with a flat annual gas price | mean £74.2 against £79.9; January £97 against £114; top decile £110 against £136; hours 7–10 and 17–22 £8–13 low | Elexon MID; model seed 42 (no network stage) | data | check |
| The same with the daily gas price | mean £75.0; January £112, February £110 (outturn 114, 103); top decile £122; summer months (April–September) still £7–12 low; peak hours still £8–13 low | Elexon MID; model | data | check: the winter level is closed; summer and peaks are open |
| 2025 gas fleet SRMC (gas £30.4, carbon £67.4) | CCGT £85–98 per MWh (efficiency 0.46–0.54); OCGT £127 | model fleet | data | real summer prices (about £70) sit below every CCGT's cost; peaks above the whole CCGT stack |

## 12. Investment and closure dynamics (convergence, F3)

| Claim | Number | Source | Status | Use |
|---|---|---|---|---|
| Expected against realised margins of merchant new build, competitive benchmark seed 1 to 2040 (median ratio over years) | battery 3.3, CCGT 0.06, gas CCS 0.76, hydrogen turbine 0.40, OCGT 0.00, solar 1.2, offshore 1.2, onshore 1.3 | model (`ExpectationBids.margin_path` against `Plant.history`) | data | diagnostic: the battery overbuild and thermal underbuild |
| Why: plant closure was a shared backward-looking rule | every plant with two loss-making years and no Capacity Market agreement closed: 21.9 GW of CCGT in 2032 (competitive benchmark, no CM), then 743 hours of lost load and a mean price of £511 in 2033, and 18–22 GW of new build a year in 2033–36. Batteries then realised £37k/MW in 2035 against £509k expected in 2032: the t+3 forecast saw 850 scarcity hours before the build of the following years, and the realised scarcity hours are those with storage empty | model | data | closure made an agent decision |
| Closure as a forward-looking agent decision (`DecisionMaker.closure`) | economic exit: close when the expected gross margin (t+1 and t+3 forecasts, announced closures out) does not cover FOM; owners decide in turn with re-forecasts every 2 GW. Competitive benchmark: no closures in 2032; 2033 mean price £69 and 38 hours of lost load; CCGT 26 GW in 2037 (8 GW before); lost load 20–100 hours a year in 2031–37 (no Capacity Market) | standard exit rule (sunk capital ignored); model | data | default `closure_logic` "forward"; "losses" keeps the earlier rule |
| Capacity cycles under energy-only markets are an observed phenomenon | cycles documented in deregulated markets | Arango & Larsen (2011), Energy Policy 39(5) 2457–2466 | source | context: cycles are plausible, a 22 GW single-year exit was an artefact of identical rules |

## Back-cast checks after the gap hunt (29 Nov 2026; model / outturn)

All fixes of 29 Nov in (`roadmap/constraint-volume`), seed 42, network stage every hour:

| | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| negative-price hours (MID; 2025 day-ahead about 190) | 0 / 33 | 7 / 66 | 63 / 214 | 110 / 248 | 212 / 244 |
| imports (TWh) | 34.6 / 29.2 | 23.1 / 16.2 | 38.9 / 33.5 | 45.3 / 43.9 | 43.6 / 44.0 |
| exports (TWh) | 17.6 / 4.4 | 36.0 / 20.4 | 24.2 / 10.1 | 19.0 / 10.6 | 23.3 / 14.8 |
| mean price (£/MWh; MID) | 101 / 115 | 176 / 198 | 87 / 94 | 67 / 71 | 74 / 80 |
| constraint cost at cost (£bn; NESO incl. premia) | 0.20 / 0.84 | 0.84 / 1.71 | 0.40 / 0.98 | 1.28 / 1.48 | 1.14 / 1.83 |
| wind turned down (TWh; NESO all turn-down) | 1.6 / 3.3 | 4.6 / 4.7 | 3.1 / 5.1 | 10.8 / 11.0 | 9.5 / 12.5 |

Open after these checks: exports too high (French exports follow from GB prices about 6 % low in 2023–25;
flows against price pass the check, see section 7);
constraint cost at cost below NESO in 2021–23
(premia, within-day volume).

## Open questions the evidence does not yet settle

* **North Sea Link's ramping constraint** (MW per hour in the N2EX-NO2 implicit auction): with it, NSL could drop the fitted GBP 12 spread for losses only (`ic_implicit_spread`). **The Irish links** need the observed SEM price (SEMOpx) and its response to the flow; the SEM price is a GB-wind proxy, and the links sit at full export in 60 % of hours against 17 %.
* Who sets GB's shallow negative prices (£0 to −£30): no source found.
* Why North Sea Link rarely exports: no source found. The auction timing (09:50, before the main GB auction) is the likely reason.
* Hourly markups by wind farm in constraint periods: Intini & Waterson give averages (+40 % over the RO value), not hourly patterns.
* The 1.7 TWh of 2025 Scottish turn-down in hours with no day-ahead excess: within-day (NESO BMU wind forecasts by region are a usable source).
* 2025 prices in summer (April–September, £5–20 low all day) and at the evening peak (£10–20 low in both seasons) after the daily gas price (section 11). Candidate fundamentals, not yet sourced: seasonal plant availability (CCGT and nuclear maintenance falls in summer; the model holds availability flat; REMIT outage data would source it) and start-up fuel, which the cycling costs used for start costs (Kumar et al. 2012; PyPSA-GB £45 per MW) may exclude. Not to be fitted.
* Short-run gaps open after 30 Nov 2026 (2025, model / outturn): the short-side imbalance spread (+10 / +17 hourly;
  the long side matches) from fundamentals alone; biomass runs too little at average pellet cost (14.4 / 19.9 TWh;
  spot-based opportunity cost needs a sourced USD/GBP series); day-ahead exports (22.8 / 14.8 TWh) while net imports
  after balancing match; pumped storage (0.7 / 1.3 TWh: half its capacity held for reserve and response, and no role
  in the network stage's redispatch, where NESO uses storage); negative imbalance and intraday prices (model p05 +33
  and +17, outturn -3 and +9); reserve and response costs (0.11 / 0.17 GBP bn); the interconnector premium applied to
  the neighbour's price though measured against MID.
