# Short-run markets: status and plan

Where the day-ahead, intraday, imbalance, balancing, reserve, constraint, interconnector and forward markets
stand against GB outturn, what is open, and the order of work.

The status table below was reviewed on 1 Dec 2026. Update it as checks change. Sourced numbers are in
the [evidence register](evidence.md); the rules for setting and checking parameters are in
[calibration](calibration.md). The scorecards are made by `scripts/short_run_scorecard.py` (back-cast years) and
`scripts/future_scorecard.py` (future years).

## Status, 2025 back-cast (model / outturn)

Integration code of 1 Dec 2026 (constraints, neighbour prices and the dashboard merged; scorecard `m30`, seed 42,
network stage every hour). The dashboard's "Short-run markets" tab shows the same numbers, market by market.

| Market | Price | Volume | Cost | Status |
|---|---|---|---|---|
| Day-ahead | mean 77.4 / 80.7 (IMRP); p50 79.6 / 81.3; p95 128 / 123 | gas 77.6 / 77.3 TWh | – | Good; low tail too high (p05 23 / 13) |
| Intraday | mean 78.8 / 79.9 (MID); p95 125 / 123 | 4.6 / 44 TWh traded (not like-for-like: MID is all near-delivery trading) | – | Price good; negative hours 188 / 244 |
| Imbalance | mean 79.6 / 80.6; minus intraday, short +12.5 / +17 and long −9.5 / −13 | NIV sd 0.61 / 0.60 GW; long 54 % / 54 % | net energy balancing ≈ 0 / ≈ 0 | Good; the short-side spread and the tails (p05 33 / −3) are open |
| Reserve and response | – | – | 0.11 / 0.17 GBP bn | Under by a third |
| Thermal constraints | gas offers ≈ 1.27 × cost behind boundaries (equilibrium) | turn-down 9.4 / 14.0 TWh; turn-up 4.9 / 6.3; by technology below | 1.29 / 1.83 GBP bn | Largest cost gap |
| NESO's interconnector trades | – | bought 4.5 / 0.40 TWh, sold 0.00 / 0.86 (Elexon DISBSAD, system-flagged) | – | Far too many buys, no sells: open |
| Voltage, inertia, largest loss | – | NESO 2025: voltage 3.2, inertia 1.7 TWh, mostly turn-up | ≈ 0.01 / 0.24 GBP bn | Mostly not modelled |
| Interconnectors | neighbours' prices respond to the flow | gross imports 39.1 / 44.0, exports 17.1 / 14.8 TWh; net after balancing 31.5 / 29.1 | – | Fair; net imports after NESO's trades too high |
| Forwards and PPAs | forward premium ex post 21–30 % / ≈ 8 % (BMRP) | new-build fixed-price PPAs: none | – | Weak; not yet reviewed in this pass |
| Total balancing (BSUoS basis) | – | – | 1.40 / 2.29 GBP bn | Constraints, the other system services, reserve |

**Subsidised biomass in the operation gap**
- The agents run 14.3 TWh of biomass in 2025 (seed 1) under the Renewables Obligation, at its sourced fuel cost of about
  GBP 106/MWh (Drax's accounts, 39 % efficiency).
- The least-cost evaluator runs 0.2 TWh of the same fleet and imports instead.
- That is about GBP 1bn a year of real resource cost, which is part of the operation gap. It was smaller before the
  biomass fuel fix of 30 Nov.
- It should shrink from 2027, when Drax's CfD caps output at a load factor of 0.27.
- `tests/test_gap.py` now allows 8 % (was 7 %) between the realised and the least-cost operating cost of the 2025
  fleet, for this reason.

**Other volumes**
- Biomass: 14.4 / 19.9 TWh. The model has no spot-market opportunity cost for Drax.
- Pumped storage: 0.7 / 1.3 TWh. 1.36 GW is held for ancillary services, and storage has no role in the redispatch.
- Gas after redispatch: 84.7 / 77.3 TWh. Curtailed wind is replaced by gas only.

**Constraint volumes by technology, model / Elexon system-flagged acceptances (TWh, 2025)**

Elexon BOAV joined to BOALF (data/outturn/bm_volumes_by_type_<year>.csv). System-flagged actions are mostly
constraints, with some reserve.

| | Turn-up | Turn-down |
|---|---|---|
| CCGT | 4.49 / 4.72 | 1.02 / 1.22 |
| Wind | 0.03 / 0.01 | 7.67 / 9.86 |
| Pumped storage | 0.00 / 0.02 | 0.72 / 1.06 |
| Batteries | 0.00 / 0.01 | 0.21 / 0.33 |
| Biomass | 0.35 / 0.09 | 0.03 / 0.02 |
| Hydro | 0.00 / 0.01 | 0.79 / 0.52 |
| OCGT (model only) | 0.88 / ≈ 0 | – |

- Storage takes only charge-side constraint actions in the redispatch (`constraint_storage` "charge", the default):
  NESO skips most storage offers (LCP Phase 2 for NESO: 81 % of battery offers skipped after system actions). This
  is a modelling choice from that evidence, flagged for review.
- Biomass is now committed like gas: an off unit cannot be turned up within the hour (Elexon notice to deviate from
  zero: Drax 85–180 min).
- Open: wind turn-down is short by a fifth; OCGT is turned up where real NESO uses almost none; NESO's interconnector
  buys are ten times too many (the table above).

**NESO's interconnector buys: what the 12-week sample says (1 Dec 2026)**

Real NESO replaces the energy it bids off behind constraints mostly with CCGT offers (evidence register: CCGT net
turn-up about 10 TWh in 2025; interconnector buys 0.40). The model buys on the interconnectors instead. Sample
variants (2025, `network_sample` "weeks", weighted to the year):

| Variant | IC buys (TWh) | CCGT up | OCGT up | Biomass up | Thermal bill (GBP bn) |
|---|---|---|---|---|---|
| Default (gas starts only if it ran in the last 8 h) | 2.51 | 3.87 | 0.71 | 0.28 | 0.93 |
| `constraint_gas_start_hours` 36 (warm starts) | 2.26 | 4.53 | 0.42 | 0.27 | 0.87 |
| `constraint_gas_start_hours` 48 | 2.25 | 4.63 | 0.35 | 0.26 | 0.86 |
| `constraint_commitment` false | 1.14 | 5.62 | 0.10 | 0.96 | 0.74 |

- Warm starts move OCGT turn-up to CCGT but leave most of the interconnector buys. Even with no commitment the model
  buys three times NESO's volume, so the trades' price or limits are also at issue.
- How often and how much (2025, system-flagged DISBSAD against scorecard m30): NESO bought in 672 of 17,520 half
  hours (4 %), median 900 MW, 99th percentile 4.4 GW; it sold in 3,052 (17 %), median 650 MW. The model buys in 2,063
  of 8,760 hours (24 %), median 1.9 GW, up to 8.5 GW. The gap is mostly how often, so a cap on each trade would not
  close it (a 1.5 GW cap still leaves 2.4 TWh).
- Next: the price the "ahead" stage sees for the BM (its expected markups) against the trade price (the intraday or
  neighbour price + 43); NESO's practical limits on trades; and the missing sells (south-east import constraints).

**Other years**
- 2024 is close on cost: thermal constraints 1.41 / 1.48; wind turn-down 8.2 / 8.1 TWh; CCGT turn-up 5.0 / 4.0.
- 2023 is weak: constraint cost 0.48 / 0.98; turn-up 1.1 / 6.0 TWh; the imbalance short spread +10 / +25.

**Future years**
- The last 2050 scorecard predates the new defaults and the TYNDP neighbour prices.
- It showed the 2030 price at 85 against 34–62 published, constraint costs of 5.6–12.4 GBP bn in 2035–50 against 2–4,
  and curtailment of 98 TWh in 2050 against 35–53. It needs a re-run.

## Constraints: what the evidence says (30 Nov 2026)

- **LCP Delta's split of the 2025 thermal bill** ("From Bottlenecks to Balance", Mar 2026, p.45), GBP bn:
  - redispatch at running cost 0.81;
  - lost subsidy 0.27;
  - premium on gas offers 0.44;
  - premium on renewable bids 0.10;
  - interconnector redispatch 0.08.
  - Total modelled 1.70, against NESO's 1.83.
  - So the at-cost benchmark is about 1.08, not the 1.29 used before. That figure was NESO's actual minus the premia,
    so it kept 0.13 that LCP does not explain.
- **Markups fitted to constraint actions in FY2011/12–2015/16** (National Grid/Pöyry 2017, Table A1):
  - gas offers 1.63 × running cost, gas bids 0.80 ×;
  - renewable bids at the lost subsidy.
- **Unverified:** "accepted offers c.129 % of SRMC", attributed to FTI for Ofgem (2023) and taken via PyPSA-GB, was not
  found in FTI or Ofgem documents. Check it before using it as a comparator. It underlies `BM_OFFERS` offer_share and
  the "1.27 against 1.29" check.
- **The outturn volumes are not like-for-like.** The scorecard's "constraint turn-down / turn-up" came from NESO's
  balancing-cost categories, where constraints = thermal + voltage + inertia + largest loss. NESO's constraint
  breakdown for 2025 gives:
  - thermal: about 14 TWh turned down, and about 1.4 TWh turned up, so most replacement energy is accounted elsewhere;
  - voltage: 3.2 TWh, turn-up;
  - inertia: 1.7 TWh, turn-up.
  - Remap: thermal against thermal; the model's turn-up against thermal turn-up plus replacement energy; voltage and
    inertia on their own rows.
- **Boundary capability** on B2, B4 and B6 in 2025 was about 50 % of maximum, against NESO's usual 85 % (LCP p.18).
  That is a likely cause of the missing turn-down.
- **Market power.**
  - The Transmission Constraint Licence Condition covers turn-down bids only (Ofgem guidance, Jun 2024).
  - Fines: Beatrice GBP 33m, South Humber Bank GBP 24m, Cruachan GBP 6m, among others.
  - NESO reads the premium on system-flagged offers as market power (Ofgem TCLC call for input, May 2025).
  - No published concentration index was found for any boundary.

## Tolerances (proposed 30 Nov 2026; to be agreed; roadmap item 31)

Fixed before tuning, as the foundations review asks. Set on 2025, checked on 2023 and 2024. A miss outside tolerance
is either fixed from sources or explained here.

| Check | Tolerance |
|---|---|
| Prices: mean (day-ahead vs IMRP, intraday vs MID, imbalance vs system price) | within 5 % |
| Price shape: p05, p95, negative hours | within stated bands (to set per metric) |
| Volumes: generation by fuel, flows, constraint and balancing volumes (by NESO category) | within 15 % |
| Costs: balancing by category, constraints, reserve | within 20 % |

The short-run scorecard will report pass or fail against this table.

## Plan, in order of the cost explained

| # | Item | Estimate | Depends on |
|---|---|---|---|
| 1 | Remap the outturn volumes by NESO category; split the model's constraint bill as LCP does (script ready); check the FTI figure | today | – |
| 2 | Fix whichever dominates: the premium (Pöyry and LCP as anchors; the licence condition caps bids) or the volume (boundary capability first) | 1–2 days | step 1 |
| 3 | Voltage, inertia and largest-loss costs: at least a sourced representation | ≈ 1 day | – |
| 4 | Reserve and response costs; the short-side imbalance spread | ≈ 1 day | – |
| 5 | Biomass and pumped-storage volumes | ≈ 1 day | – |
| 6 | Forwards and PPAs: forward premium and PPA volumes | 1–2 days | – |
| 7 | Merge the neighbour-price branch; re-run the 2050 scorecard and the gap batch | hours of compute | the PyPSA-GB coupling decision |
| 8 | Tolerance table in the scorecard (item 31) | ≈ half a day | the tolerances agreed |
