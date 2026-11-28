# Operating back-cast: model against GB outturn

Baseline, seed 42; each year on its own weather, fleet and prices (money of the day); code at 5c4813e.
Parameters fitted to an operating year were set on 2025; the other years check them.

| metric | 2021 model / outturn | 2022 model / outturn | 2023 model / outturn | 2024 model / outturn | 2025 model / outturn |
|---|---|---|---|---|---|
| price, mean vs day-ahead baseload (GBP/MWh) | 105.1 / 127.5 | 179.3 / 211.8 | 88.6 / 97.3 | 71.4 / 75.7 | 78.7 / 83.9 |
| price, time-weighted mean vs MID (GBP/MWh) | 105.1 / 115.2 | 179.3 / 198.2 | 88.6 / 93.5 | 71.4 / 71.4 | 78.7 / 79.9 |
| price, model demand-weighted vs MID volume-weighted (GBP/MWh) | 107.8 / 120.0 | 183.7 / 202.1 | 91.7 / 96.7 | 73.7 / 73.5 | 80.9 / 80.9 |
| price p05 (GBP/MWh) | 27.8 / 42.1 | 75.4 / 60.8 | 12.0 / 21.1 | 9.1 / 8.9 | 11.2 / 8.7 |
| price p50 (GBP/MWh) | 115.1 / 90.7 | 193.9 / 179.7 | 99.5 / 91.5 | 83.1 / 73.9 | 89.8 / 82.2 |
| price p95 (GBP/MWh) | 131.0 / 248.9 | 214.9 / 399.5 | 119.2 / 161.4 | 100.7 / 110.7 | 107.7 / 123.4 |
| negative-price hours | 43.0 / 32.5 | 25.0 / 65.5 | 123.0 / 214.0 | 97.0 / 247.5 | 73.0 / 244.0 |
| carbon intensity, NESO basis (g/kWh) | 171.9 / 186.7 | 196.1 / 182.6 | 152.0 / 151.2 | 129.1 / 127.7 | 126.5 / 129.7 |
| carbon intensity, NESO basis, after BM redispatch (g/kWh) | 176.5 / 186.7 | 199.4 / 182.6 | 158.5 / 151.2 | 134.3 / 127.7 | 136.3 / 129.7 |
| carbon intensity, direct combustion (g/kWh) | 139.5 / – | 167.4 / – | 121.7 / – | 99.2 / – | 98.1 / – |
| constraint cost (GBP bn) | 0.6 / – | 1.0 / – | 0.6 / – | 0.4 / – | 0.8 / 1.8 |
| constraint cost excl. BM premia (GBP bn) | 0.6 / – | 1.0 / – | 0.6 / – | 0.4 / – | 0.8 / 1.3 |
| renewable curtailment in BM (TWh) | 3.5 / – | 4.7 / – | 4.5 / – | 4.3 / – | 7.1 / 10.4 |
| gas (CCGT+OCGT) (TWh) | 109.5 / 107.3 | 118.0 / 111.2 | 94.0 / 86.7 | 76.9 / 72.6 | 79.1 / 77.3 |
| wind and solar, available (TWh) | 75.8 / 76.3 | 92.2 / 94.4 | 94.0 / 96.8 | 102.8 / 105.0 | 111.3 / 114.7 |
| nuclear (TWh) | 45.3 / 43.4 | 34.7 / 44.7 | 34.6 / 38.3 | 34.6 / 38.4 | 34.7 / 34.2 |
| wind incl. embedded (TWh) | 64.2 / 62.2 | 79.2 / 77.2 | 80.6 / 79.0 | 88.7 / 82.7 | 93.3 / 85.8 |
| gas after BM redispatch (TWh) | 113.7 / 107.3 | 124.9 / 111.2 | 98.4 / 86.7 | 80.8 / 72.6 | 86.2 / 77.3 |
| wind after BM redispatch (TWh) | 60.8 / 62.2 | 74.5 / 77.2 | 76.2 / 79.0 | 84.5 / 82.7 | 86.3 / 85.8 |
| solar (TWh) | 11.6 / 11.8 | 12.9 / 13.3 | 13.4 / 13.6 | 14.1 / 14.1 | 18.0 / 18.7 |
| biomass (TWh) | 20.6 / 19.0 | 20.6 / 15.0 | 20.3 / 13.4 | 20.2 / 18.8 | 20.0 / 19.9 |
| hydro (TWh) | 3.4 / 3.2 | 3.4 / 3.3 | 3.3 / 3.2 | 3.3 / 3.6 | 3.3 / 3.4 |
| pumped storage discharge (TWh) | 0.9 / 1.8 | 1.2 / 1.9 | 1.6 / 1.7 | 2.0 / 1.9 | 1.9 / 1.3 |
| coal (TWh) | 1.8 / 5.0 | 8.2 / 4.3 | 0.3 / 2.8 | 0.2 / 1.6 | 0.0 / 0.0 |
| other (CHP, waste, oil) (TWh) | 4.7 / 1.8 | 4.5 / 2.6 | 4.3 / 2.6 | 4.1 / 3.3 | 4.0 / 4.7 |
| imports (TWh) | 34.2 / 29.2 | 19.8 / 16.2 | 29.9 / 33.5 | 38.3 / 43.9 | 38.1 / 44.0 |
| exports (TWh) | 16.9 / 4.4 | 34.4 / 20.4 | 18.2 / 10.1 | 13.3 / 10.6 | 18.1 / 14.8 |
| net imports (TWh) | 17.3 / 24.8 | -14.6 / -4.2 | 11.6 / 23.4 | 25.0 / 33.3 | 20.0 / 29.1 |
| total supply incl. imports (TWh) | 296.5 / 284.9 | 303.2 / 289.8 | 283.4 / 274.6 | 284.3 / 280.9 | 294.6 / 289.2 |

Outturn: NESO historic generation mix and carbon intensity (GB, incl. embedded wind and solar); Ofgem day-ahead baseload price;
Elexon MID price and FUELHH interconnector flows; constraint cost and curtailment: data/outturn/gb_constraints.csv.
'Wind and solar, available' adds the wind turned down in the Balancing Mechanism to outturn generation.
Rows 'after BM redispatch' add the network stage's redispatch to the wholesale result.
