# Starting fleet and contracted pipeline

Built by `python scripts/build_fleet.py` (rules in its docstring; nothing here is tuned to model output).

| File | Content |
|---|---|
| `fleet_2025.csv` | for each technology, the share of its 2025 capacity by zone, vintage (`online`) and support scheme (`support`: merchant, ro, cfd; `strike_2012` in £/MWh, 2012 prices; `support_end`: last year of support; `cfd_start`: first year a CfD pays, before which the plant is merchant, 0 if not a CfD). `mw` is the capacity in the source; the model uses `share` × `ukabm.config.INITIAL_FLEET_MW`. A blank zone means the source has no location (batteries); the model places it. |
| `cfd_stations.csv` | hand-checked match of LCCC CfD units to DUKES 5.11 sites (`site`, blank if not listed; several sites separated by `;`) and to the register row that holds their strike (`register_technology`, `delivery_year`, and `register_note`, a phrase of the row's notes where one delivery year has several rows), with the source of each match. Units not named here take their round's capacity-weighted strike. |
| `pipeline_2025.csv` | capacity with a CfD that was not yet built at the start of 2025: technology, first operating year, allocation round, MW, strike and last contract year. Both the agents' run and the planner start with it. |

## Sources

| Data | Source | Licence |
|---|---|---|
| Stations: technology, capacity, coordinates, year commissioned | DESNZ, *Digest of UK Energy Statistics 2026*, Table 5.11, sheet "5.11 Full list" (major power producers, end of 2025). Downloaded by the script to `raw/` (not committed). | Open Government Licence v3.0 |
| GB capacity at the end of each year, 2011–2025 | `data/history/gb_capacity.csv` (DUKES 2026 Tables 5.12 and 5.16) | Open Government Licence v3.0 |
| CfD contracts: round, technology, delivery year, MW, strike | `data/pypsagb_snapshot/cfd_strike_prices_by_round.csv` (DESNZ allocation round results and the LCCC register, via PyPSA-GB) | Open Government Licence v3.0 (results); PyPSA-GB extract MIT |
| CfD units: status, expected start, contract capacity, first CfD generation, BM units | `data/pypsagb_snapshot/lccc_cfd_units.csv`, extracted by `build_fleet.py --lccc` from PyPSA-GB's copies of LCCC's CfD contract portfolio status, actual CfD generation and payments (daily, to 10 Aug 2026) and CfD to BM unit mapping | LCCC data portal (terms not recorded in PyPSA-GB); PyPSA-GB extract MIT |
| Zone of a station | nearest PyPSA-GB zone bus (`data/pypsagb_snapshot/zonal_buses.csv`) | MIT |

Contains public sector information licensed under the Open Government Licence v3.0.

## What the fleet looks like

GB station list, MW by commissioning period (thermal plant and hydro) and yearly additions to GB capacity
(wind and solar):

| | before 2000 | 2000–09 | 2010–14 | 2015–19 | 2020–25 |
|---|---|---|---|---|---|
| CCGT | 11,369 | 8,010 | 8,644 | 884 | 840 |
| OCGT, engines, other gas | 1,926 | 290 | 50 | 388 | 0 |
| biomass (conversions) | 0 | 0 | 2,580 | 420 | 0 |
| offshore wind | 0 | 674 | 3,349 | 6,387 | 6,214 |
| onshore wind | 0 | 4,349 | 3,527 | 4,773 | 2,262 |
| solar | 0 | 0 | 5,466 | 7,545 | 8,507 |

Support in the 2025 fleet (share of capacity; CfDs matched to stations by project): offshore wind 53 % CfD
(45 % paid in 2025; Seagreen, Moray West and Dogger Bank A hold CfDs that start in 2027-28), 40 % RO, 7 %
merchant; onshore wind 79 % RO, 7 % CfD (5 % paid in 2025: the AR1 farms), 14 % merchant; solar 55 % RO or
feed-in tariff, 3 % CfD, merchant the rest. Scottish offshore wind in 2025: 2.0 GW paid by a CfD (Beatrice,
Moray East, Neart na Gaoithe), 0.3 GW RO, 1.96 GW merchant (Seagreen and Moray West, 0.75 GW of them on CfDs
from 2027-28); biomass RO to the end of 2026 (support for
the conversions ends on 31 March 2027; Lynemouth and one Drax unit hold CfDs to the same date, not
certificates, and are entered as RO because they run in the same way). From 2027 to 2030 the model puts
them on the low-carbon dispatchable CfDs signed in 2025 and 2026, which limit their output
(`ukabm.config.BIOMASS_CFD`).

Contracted pipeline: 18.6 GW of offshore wind (2026–2031), 4.3 GW of onshore wind (2026–2028) and 11.0 GW of solar
(2026–2028).

## Known limits

* CfD contracts are matched to stations by project (`cfd_stations.csv`) for offshore wind and for onshore
  wind farms in the station list. Small onshore wind and solar CfD units that are not listed are placed in
  their technology's zones. A Pre-Start unit whose plant is built but not in the station list (mostly
  solar) is counted twice: as merchant capacity in the yearly additions and as pipeline.
* Strikes stay in 2012 prices from the register; the indexed strikes in LCCC's data are not used.
* Small solar on feed-in tariffs is counted with RO solar. Ofgem's RO report for 2024–25 has 5.8 GW of
  accredited solar; the rule gives 11.8 GW of RO or FiT solar.
* The pipeline assumes every remaining contract is built on time. Known withdrawals are removed (Norfolk
  Boreas; AR4 capacity re-contracted in AR6). Capacity Market agreements for plant not yet built (mostly
  batteries) are not in the pipeline: the model's own auctions and merchant decisions add them.
* Existing gas plant closes on age at 40 (CCGT) or 45 years (`config.EXISTING_LIFE`), an assumption.
