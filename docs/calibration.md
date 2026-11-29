# How the model's parameters are set, and how they are checked

This page is the record of calibration and checking (the part of a TRACE document that covers data,
parameters and corroboration). The full list of constants is in the [parameter register](parameters.md);
the datasets and their licences are in the [data register](data.md).

## The rule

1. **A published value is used where there is one.** Costs, hurdle rates, de-rating factors, support
   terms, fleets, prices and demand drivers come from official statistics and documents, read from the
   source table and kept in `data/` with the source next to the number.
2. **A measured value is used where the data allow it.** Hourly profiles and the capacity factor of
   new wind farms are computed from metered output.
3. **What is left is calibrated on one operating year, 2025, and checked on four others.** These are a
   handful of operating parameters that no source gives directly (listed below).
4. **Auction results and published pathways are checks, not targets.** No parameter is set so that the
   model reproduces a CfD strike, a Capacity Market price or a pathway's fleet. Where the model misses
   one, the miss is reported, with what it implies about bidders, and left in.

The reason for rule 4 is what the auctions held so far show. There are seven CfD rounds and a dozen
T-4 auctions, held under costs and rules that changed between them, and a model with as many
adjustable numbers as there are rounds can match all of them and learn nothing. More to the point, the
number one would fit is not stable. `python scripts/replay_cfd_rounds.py` sets every cleared strike
beside the official levelised cost of the day ([results/cfd_rounds_replay.md](../results/cfd_rounds_replay.md)):

| Cleared strike / official cost of the day | AR1 2015 | AR2 2017 | AR3 2019 | AR4 2022 | AR5 2023 | AR6 2024 | AR7 2025 |
|---|---|---|---|---|---|---|---|
| offshore wind | 0.84 | 0.63 | 0.42 | 0.78 | no bids under the cap | 1.75 | 0.89 |
| onshore wind | 1.00 | – | – | 1.02 | 1.26 | 1.63 | 1.25 |
| solar | 0.66 | – | – | 1.15 | 1.20 | 1.52 | 1.09 |

A ratio estimated on Rounds 1 to 4 would have been wrong by a factor of two for Round 6. The published
costs lag the market in both directions: too high while costs fell, too low after they rose in
2022–2023. PyPSA-GB's own calibration finds the same instability (capital-cost factors of 0.34 to 0.90
for offshore wind across rounds, `data/public_ownership/financing/private_cost_calibration.csv` there).
So past auctions do tell us something about bidders, but what they tell is a range and a warning, not
a parameter: firms bid on their own view of costs, which the official figures follow with a lag of a
year or two. The sensible use of the auctions is the one made here: take the latest published costs,
do not adjust them, and report how far the model's first round is from the round just held.

## What comes from where

| Input | Source | Built by |
|---|---|---|
| Hourly demand, onshore wind, offshore wind and solar, 2021–2025 | NESO historic demand data and generation mix; Elexon metered output and accepted bid volumes per wind farm | `scripts/build_profiles.py` → `data/profiles/` |
| Starting fleet: capacity by technology | DESNZ, DUKES 2026 Tables 5.12 and 5.16 (mean of end 2024 and end 2025) | `ukabm/config.py`, `data/history/gb_capacity.csv` |
| Starting fleet: vintages, locations, owners | DESNZ, DUKES 2026 Table 5.11 (station list) | `scripts/build_fleet.py` → `data/fleet/` |
| Support of existing plant; contracted pipeline | CfD allocation round results and the LCCC register (via PyPSA-GB); RO closure dates and bandings (Ofgem) | `scripts/build_fleet.py` |
| Capital cost, fixed cost, life, efficiency of new plant | DESNZ, Electricity Generation Costs 2025 | `scripts/build_costs.py` → `data/parameters/cost_paths.csv` |
| Hurdle rates by technology; merchant uplift | CEPA (2025) for DESNZ | `ukabm/config.py` |
| Capacity factor of new wind | measured: GB wind farms commissioned since 2020, mean of 2021–2025; then DESNZ's assumption for 2030–2040 | `data/profiles/wind_cf_by_vintage_*.csv`, `ukabm/config.py` |
| Fuel, carbon and power prices 2010–2025 | Ofgem, DESNZ, UK ETS Authority | `scripts/build_history.py` → `data/history/annual_inputs.csv` |
| Neighbouring markets' hourly prices 2021–2025 | Energy-Charts (Bundesnetzagentur, SMARD.de); ECB exchange rates | `scripts/fetch_neighbour_prices.py` |
| Offers of supported plant; scarcity mark-up; de-rating factors | contract terms as coded in PyPSA-GB; PyPSA-GB's 2024 scarcity curve; NESO de-rating factors | `ukabm/config.py` |
| Demand growth, EVs, electrolysers, interconnectors, nuclear, pumped hydro to 2050 | NESO Future Energy Scenarios 2025, the pathway named by `fes_pathway` | `ukabm/drivers.py`, `data/fes/` |

## What is calibrated, and on what

Set so that the 2025 operating year matches outturn, and not changed for other years:

| Parameter | Value | Set to match |
|---|---|---|
| Interconnector price level of neighbours against the GB gas plant, and the spread on flows | 0.68 (continent), 1.10 (Irish market); £12/MWh | 2025 gross imports and exports. Used for future years only: historical years use the neighbours' observed prices. Since 29 Nov 2026 the spread applies to offers on coupled links only; explicit capacity holders nominate at `IC_NOMINATION_COST` (£2, capacity sunk), and the Irish links are intraday-only (see [evidence.md](evidence.md)) |
| Availability of the existing nuclear fleet | 0.62 (AGRs), 0.88 (Sizewell B) | nuclear output in 2024 and 2025 |
| Availability of biomass and hydro | 0.78, 0.26 | 2025 output on the capacity in the model |
| Efficiency of existing gas plant by age | 0.54 (new) to 0.46 (oldest) | the fleet's published mean efficiency of about 50 % (DUKES) |
| Battery revenue outside the hourly market | two pots, £128m and £4,780 per MW of wind and solar | the 2025 revenue index for GB batteries (Modo Energy). Since README items 56 and 58 only in the scenario `ancillary: "pot"`: batteries are now paid by the reserve, response and balancing markets |
| Error left in the forecast at intraday, as a share of the day-ahead error (`INTRADAY_ERROR_SHARE`) | 0.31 (0.3 before self-dispatch stage 2) | the standard deviation of Elexon's hourly net imbalance volume in 2025 (0.60 GW); checked on 2021–2024 (0.5–0.6 GW against 0.6) |
| Output of "other" plant (waste, CHP) | 0.7 GW at 0.65 | NESO's 2024 and 2025 mix |

Everything else in the register is `sourced`, `measured` or `assumed`. The `assumed` ones are the
authors' judgement and are where sensitivity tests should start: the five firm types and their traits,
the technologies each type invests in, the build-rate limits, the technical life of existing gas plant,
and the household heat-pump choice model.

## Check 1: operating back-cast, 2021–2025

`python scripts/run_backcast.py` runs each year on its own weather, fleet, fuel and carbon prices and
neighbour prices, and writes [results/backcast.md](../results/backcast.md). Only 2025 was used for
calibration.

What it shows:

* **Wind and solar output** (before curtailment) is within 3 % of outturn in all five years.
* **Net imports** are within 6 TWh in all five years, including 2022, when Great Britain exported on
  balance for the first time (−3 against −4 TWh). Gross flows in both directions are too large in
  2021–2023.
* **Gas generation** after redispatch was within 7 % in all five years before item 57 (2025: 76 against
  77 TWh); since item 57 it is 6–13 % high (2025: 86 against 77), while gas before redispatch is close
  (79 against 77). See the item 57 note below.
* **The mean price** is equal to the day-ahead baseload price in 2023, 6 % high in 2024 and 3 % high in
  2025, and 10 % low in 2021 and 2022, the years of the gas crisis, when prices carried a premium the
  model does not have.
* **The price distribution.** Before README item 57 it was too narrow in every year: the 5th
  percentile about twice the outturn and no negative prices (244 hours in 2025). Item 57 added thermal
  minimum stable output and start costs, NESO's minimum inertia and the removal of battery charging
  from demand; the 5th percentile is now within £3/MWh of outturn in 2023–2025 and there are 25–123
  negative hours a year (outturn 33–248; 2021 over). The 95th percentile is unchanged, 9–12 % low in
  2024 and 2025 with the scarcity mark-up, which was fitted (by PyPSA-GB) on 2024.
* **Item 57 and the 2025 calibration** (re-checked, not re-fitted). Biomass, hydro, nuclear and
  "other" output are unchanged. The interconnector spread was set on 2025 gross flows, which moved:
  imports 38 against 44 TWh (46 before), exports 18 against 15 (14 before), net imports 20 against 29
  (32 before); gas after redispatch 86 against 77 TWh (76 before); wholesale gas 79 against 77 (67
  before). The spread cannot correct both (it moves imports and exports the same way). The inertia
  requirement is the most uncertain input (textbook inertia constants, no demand-side inertia); a
  lower requirement trades negative hours for better flows (2025, model against outturn):

  | requirement | negative hours | net imports | gas after redispatch | carbon intensity | mean price (MID) |
  |---|---|---|---|---|---|
  | as set (120 GVA.s) | 73 / 244 | 20.0 / 29.1 | 86.2 / 77.3 | 136 / 130 | 78.7 / 79.9 |
  | 15 GVA.s lower | 41 / 244 | 22.7 / 29.1 | 83.3 / 77.3 | 133 / 130 | 80.5 / 79.9 |
  | 30 GVA.s lower | 17 / 244 | 25.0 / 29.1 | 81.2 / 77.3 | 131 / 130 | 81.8 / 79.9 |

  No single value fits both, so the sourced requirement is kept. What else drives Great Britain's
  negative hours is open; candidates are interconnector flows that do not follow price (explicit
  capacity auctions since 2021) and forecast error (README item 58).
* **Carbon intensity** on NESO's basis, after redispatch, is within 8 g/kWh in 2022–2025 and 17 g/kWh
  low in 2021.
* **Constraints in 2025:** £0.9bn against £1.3bn (outturn without Balancing Mechanism premia), and 7.7
  against 10.4 TWh of renewable output turned down.
* **Nuclear output** is right in 2021 and 2025 and 10–20 % low in 2022–2024: availability was set on a
  poor year. Coal and biomass in 2021–2023 are off by a few TWh in both directions.

### Re-calibration of the short-run markets (29 Nov 2026)

After roadmap group G the 2025 back-cast mean price had fallen to £70 against £80. The cause was a
behaviour, not a parameter: interconnector traders forecast GB prices before plant commitment. Fixing
that, the back-cast is (model / outturn):

| | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| mean price against MID (£/MWh) | 105 / 115 | 176 / 198 | 88 / 94 | 71 / 71 | 78 / 80 |
| price p05 (£/MWh) | 40 / 42 | 62 / 61 | 7 / 21 | 7 / 9 | 7 / 9 |
| negative-price hours | 42 / 33 | 29 / 66 | 135 / 214 | 103 / 248 | 92 / 244 |
| net imports (TWh) | 16 / 25 | −15 / −4 | 12 / 23 | 24 / 33 | 19 / 29 |
| imbalance volume, standard deviation (GW; Elexon net imbalance volume) | 0.5 / 0.6 | 0.5 / 0.6 | 0.6 / 0.6 | 0.6 / 0.6 | 0.6 / 0.6 |
| imbalance price p05 / p95 (£/MWh; Elexon system price, hourly) | 36 / 20, 127 / 257 | 82 / 35, 221 / 428 | 13 / 0, 117 / 190 | 10 / −3, 94 / 123 | 11 / −3, 103 / 136 |

Elexon's half-hourly imbalance prices and volumes for 2021–2025 are in `data/outturn/system_prices_<year>.csv`
(`scripts/fetch_system_prices.py`).
* **The intraday share of forecast error** is the one new calibrated parameter (table above).
* **Balancing premiums are not identified.** The imbalance price tails are too narrow, and a premium of
  up to £30 on offers and bids closes only £8 of the £46 gap in the 2025 range, because the gap is the
  day-ahead price's own tails. The premium therefore stays 0. *Revised by self-dispatch stage 2
  (29 Nov 2026, [self_dispatch.md](self_dispatch.md)):* the range was the wrong measure. The direction
  spread (system price − MID: +£22 when the system is short, −£18 when long, in 2025) identifies the
  premium directly. With cross-border flows fixed at gate closure and Balancing Mechanism offers at the
  levels measured in GB (FTI's 1.29 x SRMC on gas offers, Elexon's battery and pumped storage levels),
  2023–2025 match without fitting, and the imbalance price p95 is £130 against £136. Offers from
  profit-maximising behaviour (a pay-as-bid equilibrium) are a regime under development.
* **Reserve is sized from a source** (NESO's Dynamic Reserve Setting, the 0.997 quantile of upward
  reserve error), not fitted. The back-cast does not move with it.

## Check 2: the first auctions

`python scripts/check_auctions.py` writes [results/auction_check.md](../results/auction_check.md).
The model starts in 2025, so its first CfD round is the counterpart of Allocation Round 7 and its
first T-4 auction that of the auction for 2029-30.

* **Solar** clears at the Round 7 strike (£65 against £65/MWh).
* **Offshore wind** clears 15 % above it (£105 against £91). With published costs and CEPA's hurdle
  rate the levelised cost of an offshore project commissioning in 2030 is £105/MWh (DESNZ's own figure
  is £103). The model's strike would equal the auction's with capital costs at 0.80 of the published
  ones, or a required return about a point and a half lower, which is within the ±1.1–1.7 points of
  uncertainty that CEPA gives.
* **Onshore wind** clears 22 % below the Round 7 strike (£56 against £72): the published cost is lower
  than what bidders asked, as in every round since 2023.
* **The Capacity Market** clears at £12/kW for 2029 against £27 in the auction held. The target is
  the same (39.6 GW against 39.4 GW), but 47 GW offers in the model against 44 GW that entered the
  auction, and nearly all of the model's existing plant offers at zero because its energy margin
  covers its fixed costs. In the auction about 4 GW left at prices up to £27. The model's plant has
  no refurbishment cost and no cost that differs between stations of one technology and age. The
  auctions held since 2014 have ranged from £6 to £65.

Before the costs were taken from DESNZ's 2025 edition, including connection and use-of-system charges,
the model's offshore bids were £53–66/MWh.

## Check 3: published pathways

`python scripts/compare_pathways.py` writes
[results/pathways_comparison.md](../results/pathways_comparison.md): the baseline in 2030, 2035, 2040
and 2050 against the four FES 2025 pathways, the CCC's Balanced Pathway and the Clean Power 2030 range.
The table marks each quantity as a *driver* (taken from the pathway), a *target* (the government's
target path is the pathway's) or a *result*, because agreement means little for the first two.

Where the baseline is outside the range of the four FES pathways:

* **Heat pumps: 6 million homes in 2050 against 9–24 million.** Households choose on running cost at
  today's grant and price ratio, and the levy that pays for CfDs and capacity is on electricity bills.
  This is a result of the model, not an input, and it is the main difference from published thinking:
  the pathways assume the policy that closes this gap.
* **Offshore wind in 2030: 33 GW against 36–48 GW** (Clean Power 2030: 43–50 GW). The contracted
  pipeline gives 36 GW by 2031; a round held in 2025 delivers in 2030 and no more than 6 GW a year can
  come online. On what is already contracted, the Clean Power 2030 range for offshore wind is out of
  reach in this model.
* **Batteries in 2030 and 2035: 13 and 18 GW against 20–33 GW.** Capacity Market agreements already
  held by batteries not yet built are not in the starting pipeline.

On every other row the baseline is inside the FES range or differs by definition (peak demand in
2030, interconnectors in 2030, electric vehicles in 2040; the comparison file says why). The fleet of
wind, solar, gas CCS and hydrogen power is inside it because the government's targets and tenders
are the pathway's; that is agreement by construction, not a result.

One result has no counterpart in the pathways: **from 2034 the model's Capacity Market clears at its
£75/kW price cap** and buys less than its target for about ten years, because at the published costs
new gas plant bids above the cap ([known inconsistencies](assumptions.md)). The baseline loses no
load all the same. This is a gap in the model's list of entrants (no gas engines, demand-side
response or refurbishment), not a finding about the scheme.

## Check 4: volume by market (README items 58, 59, 61)

Each year the model reports how much energy goes through each market: forwards, PPAs, route-to-market
contracts (the output of CfD and RO plant, sold bilaterally at an index price), the intraday market,
the Balancing Mechanism and the interconnectors' nominated flows (`vol_*_twh` in the annual results).
**These volumes are outcomes of the agents' decisions, not inputs: nothing is set or tuned to match
them.** They are compared with GB data to find which market or which agent's behaviour is off, and
the fix is to the behaviour or the market, never a parameter fitted to the volume.

GB reference points: exchange day-ahead and intraday trading are each about a fifth of demand (EPEX
SPOT, 2024: ~52 TWh day-ahead and ~46 TWh intraday in GB, against ~266 TWh of demand); total traded
volume is several times demand (churn of ~3.5–4), mostly over the counter, through brokers; most of
a year's demand is bought forward by suppliers 12–18 months ahead.

First comparison (baseline, 2026): ~85 % of demand contracted ahead (forwards 101 TWh, route to market
127 TWh, of 271 TWh); intraday 13 TWh and balancing 6 TWh of net position changes. What it says so far:
the share contracted ahead is of the right order; intraday is smaller than on the exchanges because the
model has no re-trading (churn) and one intraday stage; the forward volume is limited by what the
generators offer. One change was prompted by this comparison: RO plant may sell forward (they are
exposed to the wholesale price; a CfD already hedges its plant), a behavioural correction rather than
a fit.

**Bilateral contracts and PPAs (re-calibration, 29 Nov 2026).** In GB most energy is sold
bilaterally (over the counter, or directly between two parties), not on an exchange. The model's
bilateral contracts are its year-ahead forwards, its PPAs and its route-to-market contracts. They are
settled financially against the day-ahead price, while physical dispatch clears in the day-ahead
auction. That is equivalent when contract prices follow the expected day-ahead price and dispatch
stays efficient.

The PPA check failed: no PPA was ever signed. Wider evidence on the discount:
* **Greencoat UK Wind, half-year report 2026, p. 13:** 39 operating GB wind farms (4.5 TWh a year,
  mostly on the RO) on floating PPAs, at a 5 % generation-weighted discount to market (median 6.5 %,
  range 1–16 %, expiries 2027–2040);
* **KYOS, PPA Insights, June 2026:** a "conservative 20% risk discount" on 10-year fixed-price capture
  prices (P25);
* **Chatziandreou and Karbach (2026):** the pure fixed-price risk premium is small once the production
  profile is accounted for.

GB's PPA market is mostly floating route-to-market contracts on operating plant, so:
* wind and solar past its support now counts as route-to-market volume (the floating discount pays for
  balancing and shape, which the model settles as imbalance);
* the suppliers' 10 % fixed-price discount sits inside the evidence and stays;
* new-build fixed-price PPAs remain zero because merchant wind and solar does not pay in the baseline,
  which is a result, not a fit.

## What has not been done

* No parameter has been estimated statistically; nothing here has a confidence interval.
* The firms' behavioural traits (cost-of-capital spread by type, expectation rule, mark-up) are
  assumptions. The auction check suggests which direction they are wrong in for offshore and onshore
  wind, but one round per technology cannot identify them.
* A hindcast of investment from 2015 (starting the model from the 2015 fleet and letting the firms bid
  in every round since) has not been run. The data for it are in `data/history/`.
* Seeds vary the firms' draws only. Weather is one year (2024) in the forward runs; profiles for
  2021–2025 are available for a weather-year sensitivity.
