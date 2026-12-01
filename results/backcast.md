# Operating back-cast: model against GB outturn

Baseline, seed 42; each year on its own weather, fleet and prices (money of the day); code at 0afc2a5.
Parameters fitted to an operating year were set on 2025; the other years check them.

| metric | 2021 model / outturn | 2022 model / outturn | 2023 model / outturn | 2024 model / outturn | 2025 model / outturn |
|---|---|---|---|---|---|
| price, mean vs day-ahead baseload (GBP/MWh) | 105.3 / 127.5 | 176.2 / 211.8 | 88.2 / 97.3 | 71.2 / 75.7 | 78.2 / 83.9 |
| price, time-weighted mean vs MID (GBP/MWh) | 105.3 / 115.2 | 176.2 / 198.2 | 88.2 / 93.5 | 71.2 / 71.4 | 78.2 / 79.9 |
| price, model demand-weighted vs MID volume-weighted (GBP/MWh) | 107.9 / 120.0 | 180.5 / 202.1 | 91.0 / 96.7 | 73.3 / 73.5 | 80.3 / 80.9 |
| price p05 (GBP/MWh) | 39.5 / 42.1 | 62.1 / 60.8 | 6.8 / 21.1 | 6.8 / 8.9 | 6.8 / 8.7 |
| price p50 (GBP/MWh) | 115.1 / 90.7 | 193.6 / 179.7 | 99.5 / 91.5 | 83.9 / 73.9 | 89.8 / 82.2 |
| price p95 (GBP/MWh) | 131.2 / 248.9 | 214.9 / 399.5 | 118.1 / 161.4 | 100.7 / 110.7 | 107.9 / 123.4 |
| negative-price hours | 42.0 / 32.5 | 29.0 / 65.5 | 135.0 / 214.0 | 103.0 / 247.5 | 92.0 / 244.0 |
| carbon intensity, NESO basis (g/kWh) | 172.5 / 186.7 | 195.1 / 182.6 | 151.9 / 151.2 | 130.0 / 127.7 | 127.5 / 129.7 |
| carbon intensity, NESO basis, after BM redispatch (g/kWh) | 174.9 / 186.7 | 198.1 / 182.6 | 156.6 / 151.2 | 138.7 / 127.7 | 137.6 / 129.7 |
| carbon intensity, direct combustion (g/kWh) | 140.1 / – | 166.3 / – | 121.4 / – | 99.9 / – | 99.0 / – |
| constraint cost (GBP bn) | 0.4 / – | 1.0 / – | 0.5 / – | 0.8 / – | 1.1 / 1.8 |
| thermal constraint cost, NESO (GBP bn) | 0.4 / 0.8 | 1.0 / 1.7 | 0.5 / 1.0 | 0.8 / 1.5 | 1.1 / 1.8 |
| constraint cost excl. BM premia (GBP bn) | 0.4 / – | 1.0 / – | 0.5 / – | 0.8 / – | 1.1 / 1.3 |
| renewable curtailment in BM (TWh) | 2.1 / – | 3.7 / – | 3.6 / – | 5.8 / – | 7.2 / 10.4 |
| gas (CCGT+OCGT) (TWh) | 109.8 / 107.3 | 118.2 / 111.2 | 94.2 / 86.7 | 77.5 / 72.6 | 79.6 / 77.3 |
| wind and solar, available (TWh) | 75.8 / 76.3 | 92.1 / 94.4 | 93.9 / 96.8 | 102.6 / 105.0 | 111.0 / 114.7 |
| nuclear (TWh) | 45.3 / 43.4 | 34.7 / 44.7 | 34.5 / 38.3 | 34.6 / 38.4 | 34.6 / 34.2 |
| wind incl. embedded (TWh) | 64.2 / 62.2 | 79.2 / 77.2 | 80.5 / 79.0 | 88.5 / 82.7 | 93.2 / 85.8 |
| gas after BM redispatch (TWh) | 113.3 / 107.3 | 124.1 / 111.2 | 97.5 / 86.7 | 83.9 / 72.6 | 87.2 / 77.3 |
| wind after BM redispatch (TWh) | 62.1 / 62.2 | 75.5 / 77.2 | 77.0 / 79.0 | 82.8 / 82.7 | 86.2 / 85.8 |
| solar (TWh) | 11.6 / 11.8 | 12.9 / 13.3 | 13.3 / 13.6 | 14.1 / 14.1 | 17.8 / 18.7 |
| biomass (TWh) | 20.6 / 19.0 | 20.6 / 15.0 | 20.3 / 13.4 | 20.3 / 18.8 | 20.0 / 19.9 |
| hydro (TWh) | 3.4 / 3.2 | 3.4 / 3.3 | 3.4 / 3.2 | 3.4 / 3.6 | 3.4 / 3.4 |
| pumped storage discharge (TWh) | 0.8 / 1.8 | 0.9 / 1.9 | 0.8 / 1.7 | 0.7 / 1.9 | 0.5 / 1.3 |
| coal (TWh) | 1.9 / 5.0 | 7.9 / 4.3 | 0.3 / 2.8 | 0.2 / 1.6 | 0.0 / 0.0 |
| other (CHP, waste, oil) (TWh) | 4.7 / 1.8 | 4.5 / 2.6 | 4.3 / 2.6 | 4.1 / 3.3 | 4.0 / 4.7 |
| imports (TWh) | 33.5 / 29.2 | 20.1 / 16.2 | 30.6 / 33.5 | 38.1 / 43.9 | 37.7 / 44.0 |
| exports (TWh) | 17.2 / 4.4 | 34.8 / 20.4 | 19.1 / 10.1 | 14.2 / 10.6 | 18.7 / 14.8 |
| net imports (TWh) | 16.4 / 24.8 | -14.8 / -4.2 | 11.5 / 23.4 | 23.9 / 33.3 | 19.0 / 29.1 |
| total supply incl. imports (TWh) | 296.4 / 284.9 | 303.3 / 289.8 | 283.8 / 274.6 | 283.8 / 280.9 | 293.8 / 289.2 |
| imbalance volume, sd (GW) | 0.5 / 0.6 | 0.5 / 0.6 | 0.6 / 0.6 | 0.6 / 0.6 | 0.6 / 0.6 |
| imbalance price, mean (GBP/MWh) | 104.0 / 113.3 | 179.6 / 200.1 | 88.2 / 94.6 | 70.5 / 71.2 | 78.5 / 80.6 |
| imbalance price p05 (GBP/MWh) | 36.1 / 20.2 | 82.0 / 35.0 | 12.5 / 0.0 | 10.1 / -3.0 | 11.0 / -2.7 |
| imbalance price p95 (GBP/MWh) | 126.9 / 257.0 | 221.3 / 427.9 | 116.9 / 190.0 | 94.2 / 123.0 | 103.0 / 135.7 |

Outturn: NESO historic generation mix and carbon intensity (GB, incl. embedded wind and solar); Ofgem day-ahead baseload price;
Elexon MID price and FUELHH interconnector flows; constraint cost and curtailment: data/outturn/gb_constraints.csv.
'Wind and solar, available' adds the wind turned down in the Balancing Mechanism to outturn generation.
Rows 'after BM redispatch' add the network stage's redispatch to the wholesale result.
