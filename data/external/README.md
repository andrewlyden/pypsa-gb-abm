# External (non-PyPSA-GB) data

| file | source | licence | use in ukabm |
|---|---|---|---|
| `neighbour_prices_<year>.csv`, 2021–2025 | Energy-Charts API (Fraunhofer ISE) day-ahead prices for FR, NL, BE, NO2, DK1, DE-LU, in EUR/MWh; data from Bundesnetzagentur \| SMARD.de. Built by `scripts/fetch_neighbour_prices.py <year>` | CC BY 4.0 | the price of each interconnector neighbour in the weather year: the level itself when a historical year is back-cast, the hourly shape in future years |
| `gas_sap_daily_2021_2025.csv` | ONS System Average Price (SAP) of gas, daily, from National Gas Transmission; p/kWh x 10 = GBP/MWh | Open Government Licence v3.0 | the daily shape of the gas price when a historical year is back-cast (`GBMarketModel.gas_shape`) |

Outturn data used for calibration and checks is in `data/outturn/` (see `scripts/fetch_outturn.py`).
Every dataset and its licence: [docs/data.md](../../docs/data.md).

`gb_future_benchmarks.csv`: published GB projections for 2030-2050 (wholesale price, constraint cost, curtailment, price
duration, balancing and system cost) by FTI Consulting (for Octopus Energy, NESO and Ofgem), AFRY, LCP Delta and Grant
Thornton (for DESNZ), Aurora (for RenewableUK), DESNZ EEP and the CCC, each row with its document, page or chart,
scenario, price base and comparability note. Compiled for PyPSA-GB (data/market/external_benchmarks, 25 Oct 2026, with
the read-from-chart flag where a value was read off a figure) and copied unchanged. Values are the publishers'; the
table is a compilation for comparison. Used by `scripts/future_scorecard.py`.
