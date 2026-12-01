# Network constraints: which zones, which boundaries, and how actions are priced (Phase A study)

Phase A replaces the model's network stage (`ukabm/network.py`: a redispatch on PyPSA-GB's 20 zones,
on 96 sample hours, every five years) with one that captures GB thermal constraint costs. The
maintainer asked for "the zones we need and no more", tested against NESO, and for PyPSA-GB's code to
be used rather than copied (decisions of 29 Nov 2026). This page records the study. To reproduce it:
`scripts/fetch_neso_constraints.py`, then `scripts/study_boundaries.py` (steps `sides`, `configs`,
`pricing`, `future`). Results are in `results/study_boundaries_*.csv`.

## What NESO's data say

NESO publishes thermal constraint costs and volumes, a cost split by named constraint group, and
half-hourly day-ahead limits and flows for each group (`data/outturn/neso_*`, NESO Open Data Licence):

| | 2024 | 2025 |
|---|---|---|
| thermal constraint cost (£bn) | 1.48 | 1.83 |
| volume turned down (TWh) | 11.0 | 12.5 |
| cost NESO assigns to named groups (£bn) | 0.58 | 0.32 |

The groups that bind are almost all on one north–south chain. Shares of 2025 hours with the flow at
the limit:
* **Scotland:** SSEN_S 44 %, SSE_SP2 41 %, NKILGRMO 40 %;
* **Scotland to England:** SCOTEX 33 %;
* **northern England:** HARSPNBLY 37 %, SSHARN3 31 %;
* **further south:** FLOWSTH 5 %, GM_SNOW5A 4 %, SEIMPPR23 3 %, ESTEX 0 %.

## Which side of each boundary the model's zones are on

Inferring the sides from the model's flows was inconclusive. Every zone's surplus moves with GB-wide
wind, so candidate sides differ by a few per cent. The study therefore uses the ETYS boundary each
NESO group corresponds to: NKILGRMO ≈ B2, SSE_SP2 and SSEN_S ≈ B4, SCOTEX = B6, HARSPNBLY and
SSHARN3 ≈ B7.

On those definitions and NESO's hourly limits, the model's unconstrained surplus north of each
Scottish boundary is over the limit about as often as NESO's flow is at it:
* **B2:** 41 % against 40 %;
* **B4:** 44 % against 42 %;
* **B6:** 29 % against 33 %.

So the model places Scottish generation correctly. Northern England falls short (SSHARN3: 12 %
against 31 %). One zone, Z9, combines the Lancashire and Cumbrian coast (Heysham, Walney) with
Merseyside demand.

## 2025: the network is not what is missing; the price of actions is

Redispatch of every hour of 2025 against NESO (£1.83bn, 12.5 TWh):

| network | cost (£bn) | turned down (TWh) |
|---|---|---|
| copperplate | −0.07 | 6.3 |
| only B6 (2 zones) | 0.53 | 10.3 |
| B4 + B6 (3 zones) | 0.77 | 12.0 |
| B2 + B4 + B6 (4 zones) | 0.79 | 12.1 |
| B2 + B4 + B6 with SSEN_S's tighter limit (4 zones) | 0.90 | 12.8 |
| current 20 zones and links | 0.91 | 13.0 |
| 20 zones with NESO limits on B2, B4, SSEN_S, B6 and B7 | 1.02 | 13.9 |

* **Volume is matched by every network** with the Scottish boundaries. Cost is about half of NESO's.
* **Four zones, the Scottish chain plus the rest of GB as one, capture about 90 %** of what the full
  network finds. Northern and southern English boundaries add almost nothing in 2025.

Pricing of balancing actions, on the NESO-limited chain, using PyPSA-GB's conventions
(`scripts/market/cfd_bm_bids.py`, `market_utils._compute_component_prices`):

| pricing | cost (£bn) | turned down (TWh) |
|---|---|---|
| the model's conventions (a CfD unit bids strike − market price) | 1.02 | 13.9 |
| a CfD unit bids its whole strike | **1.21** | 13.9 |
| + thermal offers at cost + 10 % | 1.30 | 10.4 |
| + thermal bids returning 90 % of the fuel saved | 1.31 | 10.4 |

* **The CfD convention is sourced.** PyPSA-GB's CP30 configuration records that 2024 balancing
  acceptances on CfD wind units averaged £64.6/MWh, near strike, and NESO prices CP30 constraint bids
  from allocation-round data. With it the model is within 7 % of NESO's 2025 cost excluding premia
  (£1.21bn against £1.29bn; premia £0.54bn, LCP Delta 2026).
* **The premia** (LCP: £0.44bn on thermal offers, £0.10bn on renewable bids) are behaviour. They
  belong in the agents' balancing policy, and are the one quantity Phase A would set on 2025 (against
  LCP's figure). A flat 10 % markup adds only about £0.1bn, and it removes swaps between thermal plants.

## Future years: the network has to grow as NESO plans it

The agents' baseline fleet, one week a month:

| network | 2030 | 2035 | 2040 |
|---|---|---|---|
| full 20 zones (£bn / TWh) | 1.24 / 15.7 | 4.19 / 61.8 | 10.0 / 96.5 |
| B2 + B4 + B6 (4 zones) | 1.11 | 2.13 | 6.88 |
| B2 + B4 + B5 + B6 + B7 (6 zones) | | 3.42 | 8.65 |
| Scottish links exact, England copperplate | | 3.20 | 8.31 |
| English links exact (and B6), Scotland copperplate | | 3.22 | 8.62 |

* **2030:** the Scottish chain (with B5) matches the full network.
* **2035–40:** the links out of Z10 (Humber, where Hornsea lands) and Z9 (north-west England, where
  the Western HVDC lands) are at their limit 65–93 % of the time.

That is mostly an artefact. The model's English link capacities are static (only the Scottish
boundaries follow ETYS, and only to 2035), while the agents' offshore wind, about 100 GW by 2050, is
sited in proportion to today's fleet. ETYS 2025 has every boundary's capability by year and FES pathway
(PyPSA-GB `data/network/etys_boundary_capability.csv`), and it grows a lot:

| ETYS capability (GW) | 2025 | 2040 |
|---|---|---|
| B6 | 6.7 | 25.4 |
| B8 | 11 | 33 |
| EC5 (East Anglia) | 3.3 | 12.3 |

Future constraint costs, and so the boundaries that matter, can only be judged once the network
follows those plans.

## Future years with ETYS capacities: five zones

ETYS boundaries are mapped onto the zones by geometry (`ukabm/boundaries.py`): a link crosses a boundary
when the line between its zones intersects the boundary. In a boundary model, every link is
unconstrained and each boundary is limited to its ETYS 2025 capability for the year (Holistic
Transition) × the monthly availability profile. Run on the agents' baseline fleet, one week a month
(`study_boundaries.py etys`):

| boundaries | 2030 (£bn) | 2035 | 2040 |
|---|---|---|---|
| all 16 mapped ETYS boundaries | 1.06 | 3.12 | 3.18 |
| Scottish chain B2, B4, B6 | 0.86 | 0.98 | 2.18 |
| **B2, B4, B6, B9 (5 zones)** | **1.00** | **2.98** | **3.10** |
| + B5 (6 zones) | 1.00 | 2.98 | 3.13 |
| + B5, B8 (7 zones) | 1.00 | 2.98 | 3.13 |

* **The static-network costs were an artefact.** With ETYS's planned capacities the future cost is about
  £3bn a year, not the £4–10bn of the static 20-zone links.
* **Four boundaries capture 94–97 % of all 16 in 2030–2040:**
  * the Scottish chain (B2, B4, B6);
  * B9, the Midlands to the south, at its limit about half the time from 2035 because ETYS grows it
    less than B8.

  In 2025, NESO's limits on the same Scottish chain capture about 90 %, and B9 does not yet bind. So
  the network stage needs five zones: north of B2, B2–B4, B4–B6, B6–B9, and south of B9.
* **Spill behind B9:** 0.7–1.1 TWh a year from 2035, from fixed interconnector imports landing north
  of it. NESO would counter-trade these; PyPSA-GB models it
  (`scripts/market/interconnector_counter_trade.py`).
* **Boundaries inside a single zone:** EC1, EC3, EC5 and NW1–4 lie inside one zone (Z12, Z9) and cannot
  be tested at this resolution. Offshore wind sited off East Anglia or in the Irish Sea could make them
  bind, which the agents' siting rule (proportional to today's fleet) does not test.

## Conclusions and the build

1. **Network:** a boundary model, not a finer zonal one: **five zones, cut by B2, B4, B6 and B9.** The zones are those cut by the boundaries that
   bind. The limits come from:
   * NESO's day-ahead limits for historical years;
   * ETYS capability by year and FES pathway, with NESO's historic derates, for future years (from
     PyPSA-GB's data).

   Today that is the Scottish chain (B2, B4 or SSEN_S, B6). By 2030 it adds B5, and from 2035 B7
   and whichever English boundaries bind once ETYS capacities are in. The selection is repeated with
   those capacities, keeping a boundary only if it moves the cost.
2. **Mapping ETYS boundaries to zones** automatically: a link crosses a boundary if the line between
   its two zones intersects the boundary's line (ETYS boundary geometry,
   `etys_boundaries_mar25_osgb36.geojson`). One zone (Z9) may need splitting so northern England is
   represented properly.
3. **Pricing from PyPSA-GB** (imported: its market modules import cleanly from this model's
   environment):
   * CfD units bid their whole strike;
   * RO units bid the ROC buyout per ROC of banding;
   * the premia go in the agents' balancing policy, set on 2025 against LCP's figure.
4. **Run it on representative weeks every year** (two-step balancing, as decided), feeding constraint
   costs into BSUoS and zonal prices into the location signal. The checks are:
   * 2024 and 2025 against NESO;
   * 2030 against NESO's CP30 estimate (£3.57bn).

Phase B (the network inside the gap) needs the same future capacities, so step 1 serves both phases.

## Built (29 Nov 2026)

The network stage (`GBMarketModel.network_stage`) now has three scenario options, each keeping the
earlier behaviour as an alternative:

* **`network_model`:**
  * `"boundaries"` (default): every link at a capacity that never binds, and B2, B4, B6 and B9
    (`ukabm.boundaries.STAGE_BOUNDARIES`) limited each hour. Zones on the same side of every
    boundary are merged, giving five buses.
    * In a historical year run on its own data, the limits are NESO's day-ahead limits of
      NKILGRMO, SSEN_S and SCOTEX.
    * Otherwise they are ETYS 2025 capability for the year and FES pathway × the monthly
      availability, with the Scottish outage derate of the year. B9 always uses ETYS capability.
  * `"zonal"` keeps the 20-zone links.
* **`network_sample`:** `"year"` (default) runs every hour, solved week by week (about 4 minutes per
  network year). Twelve weeks gave £0.8bn against £1.07bn in 2025, because they miss the windy
  spells. `"weeks"` and `"stratified"` remain as options.
* **`cfd_bm_bid`:** `"strike"` (default) is PyPSA-GB's convention: a CfD unit bids its whole strike
  while the contract pays. `"contract_value"` (strike − price) remains as an option.

**Back-cast (model / NESO thermal constraint cost, £bn; NESO's figures include the premia, which LCP
puts at £0.54bn in 2025):**

| | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| model | 0.4 | 1.0 | 0.5 | 0.8 | 1.1 |
| NESO | 0.84 | 1.71 | 0.98 | 1.48 | 1.83 |

(With five merged buses; the 20-bus boundary model gave 0.5, 1.1 and 0.6 for 2021–2023 and the same
for 2024–2025.)

* **2025, excluding premia:** £1.1bn against £1.29bn. Wind turned down is 7.2 against 10.4 TWh.
* **The 20-zone links give the same answer** (£1.08bn), which confirms the five-zone choice.
* **Before Phase A:** £0.7bn on 96 sampled hours.
* **2021–2023:** these years use 2025 ETYS capabilities, because the NESO limits file covers 2024–25
  only.

**Still to do in Phase A:**
* **Interconnector counter-trading at the boundaries** (PyPSA-GB `interconnector_counter_trade.py`).
  Fixed imports landing behind B9 spill in 2035–40, and the price NESO pays for those trades needs a
  source.
* **The premia (the one quantity to set on 2025).** LCP puts £0.44bn on thermal offers and £0.10bn on
  renewable bids above short-run cost. They would go in the agents' balancing policy (`bm_policy`),
  and are for the maintainer to decide.
* **Northern England:** Z9 combines the Lancashire coast with Merseyside, and the model's surplus
  north of SSHARN3 is low. It matters less with B9 in the stage.
* **Boundaries inside a single zone** (EC5, NW1–4): offshore wind sited off East Anglia or in the
  Irish Sea could make them bind.

## Constraint volume and offers (29 Nov 2026)

* **Volume.** At cost the 2025 network stage turns down 6.9 TWh of wind (Elexon: 10.4 TWh) and costs
  £1.07bn (NESO: £1.29bn excluding premia, £1.83bn in all). About a third of the volume is missing; to
  test next: real-time against day-ahead boundary limits, the Scottish wind profile and capacity behind
  B4 and B6, interconnector counter-trading (sourced at £128–131/MWh in PyPSA-GB), smaller boundaries.
* **Offers.** A pay-as-bid equilibrium within each zone (`constraint_offers: "equilibrium"`) gives CCGT
  offers at x 1.27 of SRMC against x 1.29 measured: [self_dispatch.md](self_dispatch.md).

### What closed most of the volume gap (29 Nov 2026, later)

| 2025, wind turned down (TWh) | offshore | onshore | total | constraint cost at cost |
|---|---|---|---|---|
| Phase A as built | 1.1 | 5.8 | 6.9 | £1.07bn |
| + B7a, regional wind shapes, SEM intraday, inertia | 1.4 | 7.7 | 9.1 | £1.48bn |
| + CfD by project (merchant before start) and CHP | 3.9 | 5.4 | 9.2 | £1.19bn |
| + CfD contract-value bids | 5.0 | 4.3 | 9.3 | £1.13bn |
| outturn (Elexon BOAV; NESO) | 6.2 | 3.9 | 10.2 | £1.29bn excl. premia |

Notes:
* **The constraint groups bind in different hours.** On NESO's own day-ahead flows, the largest excess
  hour by hour across six Scottish and north-England groups is 9.3 TWh. The three mapped first give 7.8.
* **Regional wind shapes put Scottish peaks in the right hours.** Nested boundaries and the GB-average
  wind shape had hidden this.
* **Placement is right; bids decide which farm.** By farm, offshore turn-down follows contract status:
  Seagreen and Moray West were merchant, Moray East is a low-strike CfD, and Beatrice (investment
  contract, £175) stays on.
* **About 1.7 TWh happens in hours with no day-ahead excess** (within-day; open).
* **With daily pay-as-bid markups** in the constraint zones, 2025 premia are £0.52bn against LCP's
  £0.54bn, and the constraint cost is £1.66bn against NESO's £1.83bn.

