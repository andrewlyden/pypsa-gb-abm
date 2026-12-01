# External (non-PyPSA-GB) data

| file | source | licence | use in ukabm |
|---|---|---|---|
| `neighbour_prices_<year>.csv`, 2021–2025 | Energy-Charts API (Fraunhofer ISE) day-ahead prices for FR, NL, BE, NO2, DK1, DE-LU, in EUR/MWh; data from Bundesnetzagentur \| SMARD.de. Built by `scripts/fetch_neighbour_prices.py <year>`. Column SEM: Ember hourly wholesale prices, Ireland, moved back 24 hours (`scripts/fetch_sem_prices.py`; checked against ENTSO-E) | CC BY 4.0 (Ember: CC BY 4.0) | the price of each interconnector neighbour in the weather year: the level itself when a historical year is back-cast, the hourly shape in future years |
| `fes2025_es2_demand_twh.csv` | NESO FES 2025 European supply table (ES2, v001), total demand (TWh) 2024–2050 for France, Belgium, the Netherlands, Germany, Denmark, Norway and the SEM, by EU scenario and FES pathway alignment (rows of `data/interconnectors/fes2025_es2_v001.csv` in PyPSA-GB) | NESO Open Data Licence | market size Q of the neighbours' price response (`NEIGHBOUR_RESPONSE`) |
| `tyndp_zone_mean_prices.csv` | Annual mean of the hourly marginal cost (EUR/MWh) by TYNDP node: TYNDP 2024 National Trends 2030 (CY2009), Distributed Energy and Global Ambition 2050 (CY1995, 2008, 2009); TYNDP 2026 draft National Trends+ 2050 (WS091, 092, 106). Computed from the extracts in PyPSA-GB `data/interconnectors/tyndp2024/` (ENTSO-E and ENTSOG TYNDP 2024 Scenarios market model outputs; TYNDP 2026 Scenarios draft NT+ hourly dashboards) | CC BY 4.0 (ENTSO-E and ENTSOG) | neighbours' price levels in future years (`TYNDP_LEVELS`) |
| `gas_sap_daily_2021_2025.csv` | ONS System Average Price (SAP) of gas, daily, from National Gas Transmission; p/kWh x 10 = GBP/MWh | Open Government Licence v3.0 | the daily shape of the gas price when a historical year is back-cast (`GBMarketModel.gas_shape`) |

Outturn data used for calibration and checks is in `data/outturn/` (see `scripts/fetch_outturn.py`).
Every dataset and its licence: [docs/data.md](../../docs/data.md).

`gb_future_benchmarks.csv`: published GB projections for 2030-2050 (wholesale price, constraint cost, curtailment, price
duration, balancing and system cost) by FTI Consulting (for Octopus Energy, NESO and Ofgem), AFRY, LCP Delta and Grant
Thornton (for DESNZ), Aurora (for RenewableUK), DESNZ EEP and the CCC, each row with its document, page or chart,
scenario, price base and comparability note. Compiled for PyPSA-GB (data/market/external_benchmarks, 25 Oct 2026, with
the read-from-chart flag where a value was read off a figure) and copied unchanged. Values are the publishers'; the
table is a compilation for comparison. Used by `scripts/future_scorecard.py`.
