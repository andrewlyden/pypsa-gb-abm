"""Technology, fuel and policy assumptions.

All values are *indicative* and in real 2024 GBP. They are placeholders chosen to be in the
range of public sources (DESNZ Electricity Generation Costs 2023, NESO FES 2025, UK ETS prices)
and MUST be reviewed before quantitative use. See docs/assumptions.md.
"""
import csv
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

PARAMETERS = Path(__file__).resolve().parents[1] / "data" / "parameters"
HISTORY_DIR = Path(__file__).resolve().parents[1] / "data" / "history"


@dataclass(frozen=True)
class Tech:
    name: str
    capex: float          # GBP/kW (overnight, incl. IDC approx.)
    fom: float            # GBP/kW/yr fixed O&M
    vom: float            # GBP/MWh variable O&M
    efficiency: float     # electrical efficiency (thermal); 1 for VRE
    fuel: str | None      # key into fuel prices
    co2_t_per_mwh_fuel: float  # tCO2 per MWh of fuel burnt (after capture)
    life: int             # economic life, years
    lead_time: int        # years from decision to operation
    availability: float   # average availability for thermal / firm plant
    derating: float       # capacity market de-rating factor
    profile: str | None = None   # 'wind_onshore', 'wind_offshore', 'solar' for VRE
    investable: bool = True
    chunk_mw: float = 500.0


GAS_T_PER_MWH = 0.184  # tCO2 per MWh_th natural gas

# Capital cost, fixed O&M, variable O&M, efficiency and life of wind, solar and gas plant are those of
# DESNZ Electricity Generation Costs 2025 for projects commissioning in 2030 (2024 prices), as built
# into data/parameters/cost_paths.csv by scripts/build_costs.py: capital = pre-development +
# construction + infrastructure (overnight; financing during construction is added by capex_kw);
# fixed O&M includes insurance and connection and use-of-system charges. tests/test_costs.py checks
# that the numbers here equal the table. Nuclear, biomass, hydro and storage are not in that edition:
# their values are indicative (ASSUMPTION).
# Capacity Market de-rating factors: NESO, 2030-31 T-4 auction (PyPSA-GB data/market/scarcity/
# neso_cm_derating_factors.csv): CCGT 0.9048, OCGT and engines 0.9297, nuclear 0.7566, biomass 0.8908,
# hydro 0.906, coal 0.804 (2026-27), storage by duration (2 h 0.2231, 8 h and longer 0.9075).
TECHS: dict[str, Tech] = {t.name: t for t in [
    Tech("nuclear", 7000, 120, 8, 0.33, "uranium", 0.0, 60, 10, 0.80, 0.7566, investable=True, chunk_mw=1600),
    Tech("ccgt", 1034.6, 22.9, 5, 0.54, "gas", GAS_T_PER_MWH, 25, 3, 0.90, 0.9048, chunk_mw=800),
    Tech("ocgt", 664.1, 16.4, 5, 0.35, "gas", GAS_T_PER_MWH, 25, 2, 0.92, 0.9297, chunk_mw=300),
    Tech("gas_ccs", 2242.4, 35.5, 6, 0.47, "gas", GAS_T_PER_MWH * 0.1, 25, 6, 0.88, 0.9048, chunk_mw=800),
    Tech("h2_turbine", 1199.1, 21.4, 5, 0.51, "hydrogen", 0.0, 25, 3, 0.92, 0.9048, chunk_mw=300),
    # biomass availability 0.70: GB biomass output 19.9 TWh in 2025 (NESO) = 60 % load factor on the
    # 3.8 GW fleet; Drax flexes its RO units seasonally and has long outages (Drax FY2025 results)
    # November 2026: 0.78 on the 3.0 GW of transmission-connected conversions gives the same 2025 output
    # biomass efficiency 0.39: Drax units 1-3 after the high-pressure turbine upgrade, "improved thermal efficiency -
    # c.39%" (Drax Capital Markets Day 2019, slide 51); 2024-25 output per tonne implies 40.8-41.0 % at 17 GJ/t
    Tech("biomass", 2500, 90, 6, 0.39, "biomass", 0.0, 25, 4, 0.78, 0.8908, investable=False),
    Tech("wind_onshore", 1695.9, 39.9, 0, 1.0, None, 0.0, 35, 3, 1.0, 0.08, profile="wind_onshore", chunk_mw=500),
    Tech("wind_offshore", 2670.0, 141.6, 0, 1.0, None, 0.0, 30, 5, 1.0, 0.10, profile="wind_offshore", chunk_mw=1000),
    Tech("solar", 647.3, 9.1, 0, 1.0, None, 0.0, 38, 1, 1.0, 0.03, profile="solar", chunk_mw=500),
    # hydro availability 0.26: NESO's mix has 3.4-3.6 TWh of hydro a year (2024-25) on the model's 1.5 GW
    Tech("hydro", 3000, 40, 0, 1.0, None, 0.0, 60, 5, 0.26, 0.906, investable=False),
    Tech("battery", 600, 10, 1, 0.85, None, 0.0, 15, 1, 0.95, 0.2231, chunk_mw=500),   # 2h; round-trip eff
    Tech("pumped_hydro", 2500, 25, 1, 0.75, None, 0.0, 60, 8, 0.95, 0.9075, investable=False),
    # Coal: for historical years only (the last GB station closed in September 2024). Indicative values.
    Tech("coal", 1800, 40, 4, 0.36, "coal", 0.34, 45, 6, 0.85, 0.804, investable=False),
    # "Other": the transmission-metered plant NESO's mix reports as OTHER (energy from waste, CHP, oil):
    # 3.3 TWh in 2024, 4.7 TWh in 2025, on about 0.7 GW (DUKES 2026 Table 5.12, other fuels). It runs
    # whatever the price (MUST_RUN_OFFER). Its emissions are outside the model's carbon cost; NESO's
    # carbon intensity counts it at 300 g/kWh (NESO_CI_FACTORS).
    Tech("other", 0, 0, 0, 1.0, "waste", 0.0, 60, 3, 0.65, 0.50, investable=False),
]}
# Who decides, by default (scenario keys of the same names override; README items 1-6). Since November
# 2026: firms bid and invest on their own expectations over the life of the asset, the government
# tracks its capacity targets within a GBP budget, and the system operator sets the Capacity Market
# target from the reliability standard. The benchmark scenario "legacy_rules" has the earlier defaults
# (rules / fixed / formula).
DEFAULTS = {"decision_logic": "expectations", "government": "targets", "system_operator": "standard"}

MUST_RUN_OFFER = -50.0       # GBP/MWh offer of plant that runs whatever the price ("other", nuclear)

# Plant inflexibility in the market (README item 57). Thermal plant commits each day and cannot run
# below its minimum stable generation (share of committed MW) while committed; every MW started
# costs start_cost (GBP per MW per start: fuel to warm up, wear). Used by the agents' market
# (market.commitment_tranches) and, identically, by the evaluator (PyPSA linearised unit
# commitment), so the gap is not biased by it; the planner's investment LP has none.
# ASSUMPTIONS: minimum stable generation of GB CCGTs is typically 40-50 % of capacity; start costs
# are of the order of the lower-bound warm-start costs per MW of capacity in Kumar et al. (2012),
# Power plant cycling costs, NREL/SR-5500-55433 (gas combined cycle ~USD 55/MW, large coal
# ~USD 100/MW, gas turbines less), taken in GBP. min_run_hours: the shortest run over which a
# start is recovered in the offer of capacity that is not yet committed.
INFLEXIBILITY = dict(
    min_stable={"ccgt": 0.45, "gas_ccs": 0.50, "biomass": 0.50, "coal": 0.40, "h2_turbine": 0.45},
    start_cost={"ccgt": 50.0, "gas_ccs": 60.0, "biomass": 80.0, "coal": 100.0, "h2_turbine": 50.0,
                "ocgt": 20.0},
    min_run_hours=4,
)
# Start-up fuel (MWh of fuel per MW of capacity per start), on top of start_cost above (wear: capital and maintenance
# only, Kumar et al. 2012 p.29, which lists start fuel separately), priced at the year's fuel and carbon prices: fuel
# burnt in excess of the heat-rate curve from each start to minimum generation, averaged over all 2008 starts of WECC
# units (CEMS): gas CC 2.0, gas CT 3.5, coal 16.5 MMBtu/MW (Lew et al. 2013, WWSIS-2, NREL/TP-5500-55588, Table 2,
# p.16; x 0.29307 MWh/MMBtu). Gas CCS and hydrogen turbines take the CC value (ASSUMPTION); biomass none (no source).
# Range for sensitivity: CCGT 0.2-1.8 (All Island Grid Study 2008, Table 32-33; DIW Data Documentation 68, Table 25).
START_FUEL = {"ccgt": 0.586, "gas_ccs": 0.586, "h2_turbine": 0.586, "ocgt": 1.026, "coal": 4.836}

# Units synchronised through the Balancing Mechanism (scenario bm_starts): a gas unit not running can be offered to
# NESO from 0 MW if it can synchronise within BM timescales; its offer recovers a start over its minimum zero time at
# stable export limit, and running at SEL costs more per MWh than at full load.
# * mzt_hours 6: "Gas-fired generators typically have an MZT of six hours" (Ofgem, IOLC statutory consultation,
#   29 Jun 2023, para 1.6).
# * sel_cost_factor 1.09: "SRMC at SEL assumed to be 109% of SRMC at MEL (based on typical parameters for CCGT)"
#   (LCP Delta for ESO, Balancing Reserve CBA, Jan 2023, p.34); SEL is min_stable above.
# * hot_hours 8: a unit can synchronise within BM timescales only if it ran in the last 8 hours: a hot start is under
#   8 h off, with notice to synchronise 15 min (Parsons Brinckerhoff for DECC 2014, Tables 8-9); NESO's BM Start-Up
#   service paid units "unavailable within BM timescales of 89 minutes" (NESO).
BM_STARTS = dict(mzt_hours=6.0, sel_cost_factor=1.09, hot_hours=8)

# System inertia (README item 57). NESO keeps enough synchronous plant online for the system's minimum
# inertia; wind, solar and batteries (grid-following) provide none. Each hour, the inertia of the
# synchronous plant online plus the zero-carbon providers it has contracted must reach the
# requirement; if not, gas plant is committed at minimum stable output until it does (agents' market)
# or the evaluator's unit commitment keeps it on. Inertia of a plant: h_s x MW online / power_factor.
# requirement_gva_s: 140 GVA.s, lowered by NESO to 120 (the 2025 Frequency Risk and Control Report
# reviewed a further cut to 102; Ofgem, 2026); the year of each step is an ASSUMPTION; flat after
# 2027 (no further reduction assumed). contracted_gva_s: synchronous compensators and grid-forming
# plant contracted by NESO: Stability Pathfinder phase 1 (12 synchronous compensators, ASSUMPTION
# 12.5 GVA.s, online by 2022), phase 2 (6.75 GVA.s, NESO), the mid-term stability market from
# 2027-28 (15 GVA.s, NESO tender). h_s: inertia constants on machine rating, typical textbook values
# (Kundur, Power System Stability and Control, 1994: thermal units 2.5-6 s, hydro 2-4 s); ASSUMPTION.
# Demand-side inertia is not counted (conservative). Linear between years, flat outside.
INERTIA = dict(
    requirement_gva_s={2021: 140.0, 2024: 120.0, 2027: 102.0},
    contracted_gva_s={2021: 0.0, 2022: 12.5, 2025: 19.25, 2028: 34.25},
    h_s={"nuclear": 5.0, "ccgt": 5.0, "ocgt": 5.0, "gas_ccs": 5.0, "h2_turbine": 5.0, "biomass": 4.0,
         "coal": 4.0, "hydro": 3.0, "pumped_hydro": 3.0, "other": 3.0},
    power_factor=0.85,
    # technologies committed to meet a shortfall, in this order of preference within the merit order
    committable=("ccgt", "gas_ccs", "h2_turbine", "biomass", "coal", "ocgt"),
    # inertia from demand (motors) and embedded generation, which no unit in the model carries: GVA.s =
    # demand_base + demand_per_gw x GB demand (GW). Estimated from data, not from the model: NESO's "Market
    # Provided Inertia" (System Inertia dataset, half-hourly) less the inertia of transmission plant by fuel
    # (Elexon FUELHH output at the h_s above, CCGT and OCGT at 80 % load), regressed on transmission demand,
    # 2025: 14.4 + 1.64 per GW (mean 59 GVA.s); checked on 2024: 61 against 59 predicted (sd 16). Without
    # it the model's market inertia averaged 122 GVA.s against NESO's 161 (5th percentile 41 against 88).
    demand_base_gva_s=14.4,
    demand_gva_s_per_gw=1.64,
)


def demand_inertia(demand_mw):
    """Inertia (MVA.s) from demand and embedded generation at *demand_mw* (MW, scalar or array; INERTIA)."""
    import numpy as _np
    return (INERTIA["demand_base_gva_s"] + INERTIA["demand_gva_s_per_gw"] * _np.asarray(demand_mw, dtype=float) / 1e3) * 1e3


# Day-ahead forecast error (README item 58): standard deviations of forecast minus actual, AR(1) with
# the hourly autocorrelation given. NESO's reported day-ahead errors (monthly performance reports
# 2024-2026): wind ~3.5-5 % of capacity and national demand ~600 MW, as mean absolute errors; for a
# normal error the standard deviation is 1.25 x the mean absolute error. Solar and the
# autocorrelation are ASSUMPTIONS. Wind errors apply to onshore and offshore alike (one GB error).
# Intraday (README item 58): the error left in the forecast at intraday trading, as a share of the
# day-ahead error's size. CALIBRATED on 2025: the real-time imbalance it leaves has the standard
# deviation of Elexon's hourly net imbalance volume (0.60 GW; data/outturn/system_prices_2025.csv);
# 0.5, the earlier assumption, gave 1.0 GW. Checked on 2021-2024 in the back-cast.
INTRADAY_ERROR_SHARE = 0.31
# Self-dispatch (docs/self_dispatch.md): GB firms self-commit and self-schedule their plant on their own
# day-ahead price forecasts, and trade the residual on the exchanges.
# * price_forecast_sd: standard deviation of a firm's hourly day-ahead price forecast error, as a share of
#   the year's median price. GB day-ahead price forecasts in 2023-2025 have a mean absolute error of
#   about GBP 8-10/MWh at prices of about GBP 70-90/MWh (Frontiers in Energy Research 2025; arXiv
#   2611.03661): MAE/price ~0.11, and sd = MAE x sqrt(pi/2) for a normal error -> 0.14.
# * firm_correlation: correlation of the errors between firms (ASSUMPTION: 0, independent; no source
#   separates the common and the firm-specific part; 0.5 is a sensitivity).
# * half_spread + exchange_fee: the cost of trading away from a position. Bid-offer spread on near-term
#   GB power about GBP 0.4/MWh (DESNZ Statutory Security of Supply Report 2025), half of it paid by the
#   side that crosses; EPEX SPOT and Nord Pool auction fees about EUR 0.055/MWh -> GBP 0.05.
SELF_DISPATCH = dict(price_forecast_sd=0.14, firm_correlation=0.0, half_spread=0.2, exchange_fee=0.05)
# Imbalance traders ("NIV chasing", docs/self_dispatch.md stage 2): traders without plant take intraday
# positions against the imbalance they expect, and are paid the imbalance price in real time.
# * response_mw_per_gbp: MW of position per GBP/MWh of expected spread between the imbalance price and the
#   day-ahead price: 2.2 MW per EUR 1/MWh (Eicke, Ruhnau and Hirth 2021, Energy Economics 102; German
#   balancing) at GBP 1 = EUR 1.16 -> 2.5;
# * cap_mw: the traders' largest position, "up to 2 GW" of NIV chasing (NESO 2026, RNP call for input);
# * persistence: the traders expect last hour's spread to persist at the forecast errors' hourly
#   autocorrelation (config.FORECAST_ERROR);
# * trading_cost: the spread they need first (half the bid-offer spread plus the fee, as SELF_DISPATCH).
# Check, not fitted: imbalance volume reduced by 16-20 % (Cary and Morstyn 2026, Elexon party data).
# Balancing Mechanism offers and bids at the levels observed in GB (decision bm_policy, rule; docs/self_dispatch.md
# stage 2). Not fitted: the direction spread of imbalance prices (system price - MID: +GBP 22 short, -18 long
# in 2025) is the check.
# * offer_share: gas-fired plant offers at SRMC x (1 + 0.29): FTI for Ofgem (2023), App. A1, p.278, accepted
#   gas offers against SRMC weighted by accepted volume ("c.129%"; the uplift NESO and Arup use for CCGT;
#   PyPSA-GB config/defaults/source/CP30.yaml). Bids at cost.
# * storage: offers and bids around the hour's day-ahead price, GBP/MWh, from 2024 Elexon bid-offer data
#   against MID (82 battery and 16 pumped storage BMUs, medians; PyPSA-GB balancing.yaml): battery offers
#   MID + 28 and bids MID - 44; pumped storage MID + 50 and MID - 79.
BM_OFFERS = dict(offer_share={"ccgt": 0.29, "ocgt": 0.29, "gas_ccs": 0.29, "h2_turbine": 0.29},
                 storage={"battery": (28.0, 44.0), "pumped_hydro": (50.0, 79.0)})
# What sourced fundamentals alone give (Policy.bm_offer_regime "fundamentals"; docs/self_dispatch.md):
# * bid_share: a gas unit turned down burns its remaining output less efficiently, so it saves less than its
#   average fuel cost per MWh: CCGT 58.5 % LHV at full load, 51 % at half load (JRC EUR 25406, 2012, p.19,
#   citing IEA-ETSAP 2010) -> fuel saved per MWh turned down = (1 - 0.5 x 0.585 / 0.51) / 0.5 = 0.85 of the
#   full-load average: bid at SRMC x (1 - 0.15). OCGT: 71 % of design heat at 66.7 % load (GE GER-3567H) ->
#   (1 - 0.71) / 0.333 = 0.87: 0.13.
# * offer_markup: load-following wear, gas CC USD 0.64 per MW per cycle (Kumar et al. 2012, NREL Table 1-1,
#   median, 2011 USD) -> under GBP 0.5/MWh; 0.5.
# * storage: an extra MWh discharged must be bought back with round-trip losses, an extra MWh charged sold
#   with them: offers at price / efficiency, bids at price x efficiency (TECHS round-trip efficiency); no
#   wear cost (a lower bound).
# * reserve: no opportunity cost in the BM: headroom held for response is withheld from the BM (NESO
#   response stacking guidance, Nov 2025; the model already removes it), and Balancing Reserve keeps its
#   payment when used (NESO Balancing Reserve guidance).
BM_FUNDAMENTALS = dict(bid_share={"ccgt": 0.15, "gas_ccs": 0.15, "h2_turbine": 0.15, "ocgt": 0.13},
                       offer_markup={"ccgt": 0.5, "gas_ccs": 0.5, "h2_turbine": 0.5, "ocgt": 0.5})
NIV_TRADING = dict(response_mw_per_gbp=2.5, cap_mw=2000.0, persistence=0.9, trading_cost=0.25)
FORECAST_ERROR = dict(demand_sd_mw=750.0, wind_sd_cf=0.06, solar_sd_cf=0.03, autocorrelation=0.9,
                      foreign_price_sd=0.10)   # neighbours' day-ahead price, share of price (ASSUMPTION)
# Retail electricity price (GBP/MWh): wholesale + network + BSUoS + levies + supplier. The fixed network
# charge was GBP 70 including balancing (BSUoS); since README item 58 BSUoS is modelled (NESO's
# reserve, stability, balancing and constraint costs over GB demand), so the fixed part excludes an
# ASSUMED 2025 BSUoS of GBP 12/MWh (NESO's fixed BSUoS tariff was of that order in 2025/26).
RETAIL_NETWORK_EXCL_BSUOS = 70.0 - 12.0
# Uncertain futures (README item 35): each seed draws annual multipliers on the central gas and carbon
# price paths, log-normal AR(1) from `start` (ASSUMPTION: standard deviations of the log and annual
# autocorrelations; GB gas prices moved by more than a factor of three within 2021-2023). Agents
# expect the central paths; the realised year and the optimum (perfect foresight) see the draw.
FUTURE_SHOCKS = dict(start=2026, gas_sd=0.25, gas_rho=0.6, carbon_sd=0.20, carbon_rho=0.7)
# Suppliers, forwards and PPAs (README item 59). Stylised supplier agents with shares of GB demand; the
# year-ahead baseload forward price is the expected day-ahead average x (1 + forward_premium_slope x
# (hedging demand - forward supply) / the larger of the two), an ASSUMED linear clearing rule; PPAs
# run ppa_years at a fixed price per MWh of output.
SUPPLIERS = ({"name": "BigSupplier", "share": 0.40, "risk_aversion": 0.2},
             {"name": "MidSupplier", "share": 0.35, "risk_aversion": 0.1},
             {"name": "Challenger", "share": 0.25, "risk_aversion": 0.05})
HEDGING = dict(forward_premium_slope=0.10, ppa_years=15)
# Self-dispatch stage 3 (docs/self_dispatch.md). Suppliers' long bias: after P305 (one imbalance price, with
# sharper prices, Nov 2015) the system ran on average 55 MW longer than before and was long in 68 % of
# settlement periods against 62 % (Ofgem 2018, "Analysis of the first phase of the electricity balancing
# significant code review", paras 2.27-2.28). Each supplier's day-ahead demand position is its forecast plus
# its share of SUPPLY_LONG_BIAS_MW (decision supply_policy). ASSUMPTION: all of the shift is the suppliers'
# (Ofgem does not split it by party) and it is the whole long bias (the pre-P305 bias is not measured).
SUPPLY_LONG_BIAS_MW = 55.0
# Vertical integration (stage 3): GenCo groups that own a supply book, the stylised supplier whose demand
# includes it, and the book's share of GB demand (its electricity supply volume over 266 TWh, GB demand in
# 2024, docs/calibration.md; held at that share in later years, an ASSUMPTION). The supplier's forward hedge
# of this book is met first from the group's own expected unsupported output, with no trade and no premium
# (CMA 2016, Energy market investigation final report, paras 7.18-7.19: supply arms buy directly from
# generation arms; SSE's CSS reports internal matching of its own generation and supply). All four books sit
# in BigSupplier (40 %), which stands for the large incumbent groups; together they are 32 % of demand.
# Centrica (British Gas, 28.8 TWh in its CSS 2022) is not integrated in the model: its generation (3 % in CMA
# 2016, mostly its 20 % of the AGRs) is held by EDF (NUCLEAR_OWNER).
INTEGRATED_SUPPLY = {
    # EDF Energy Customers Ltd, Consolidated Segmental Statement 2025: 9.9 TWh domestic + 36.2 TWh non-domestic
    "EDF": ("BigSupplier", 46.1 / 266.0),
    # SSE Business Energy (non-domestic only; SSE's domestic supply was sold to OVO in 2020), CSS year to
    # March 2023: 12.1 TWh
    "SSE": ("BigSupplier", 12.1 / 266.0),
    # Drax Energy Solutions (I&C, and SME until 2025): electricity sales 16.0 TWh in 2024 (Drax ESG Performance
    # Report 2024)
    "Drax": ("BigSupplier", 16.0 / 266.0),
    # ScottishPower Energy Retail: ASSUMPTION, about 4 million domestic and business customers (SPUK 2024
    # accounts) x 2.7 MWh (Ofgem typical domestic consumption) = 11 TWh, plus business: 12 TWh
    "ScottishPower": ("BigSupplier", 12.0 / 266.0),
}
# NESO's cross-border balancing trades (SO-to-SO): GBP/MWh above the neighbour's price it pays to import more,
# or below it accepts to export more. NESO's GTMA trades at the interconnector landing boundaries bought at
# MID + 35 (Historic GTMA Trades, Apr 2023 - Dec 2024; PyPSA-GB config/defaults/source/CP30.yaml); was an
# assumed 20 until self-dispatch stage 2.
BM_INTERCONNECTOR_PREMIUM = 35.0
# NESO's system-flagged trades on the interconnectors (Elexon DISBSAD, 2025; assets I[F2LBNV][DG]-*: IFA, IFA2,
# ElecLink, BritNed, Nemo, Viking), against the GB intraday price of the same settlement period (Elexon MID),
# volume-weighted: NESO bought 0.40 TWh at +43.4 GBP/MWh and sold 0.86 TWh at -53.4 (against the day-ahead IMRP:
# +41.2 / -53.3). The buy premium is +20 to +50 in every band of the day-ahead price (below GBP 20: +40.5 on 11 GWh).
# Corroborated by NESO's interconnector auctions (2025, all purposes: +46.6 / -44.9 against IMRP; 2024: +39.6 / -34.6)
# and its thermal-constraint GTMA trades (2025: +41.7 / -47.7). The counterparty gives up the better of the two
# markets at that lead time (intraday), so NESO pays the higher of the GB intraday and the neighbour's price plus
# the premium to import more (export less), and receives the lower of the two minus the premium to export more
# (import less): the network stage's counter-trades (scenario constraint_ic_price "opportunity").
CONSTRAINT_TRADE_PREMIUM = dict(up=43.4, down=53.4)
# implicitly coupled interconnector markets in the day-ahead market (the rest are explicitly allocated since 2021,
# item 61). North Sea Link: a day-ahead implicit auction coupling N2EX GB and NO2 (NSL access rules, Ofgem 2021;
# no intraday allocation until 2026).
IMPLICIT_IC_MARKETS = ("NO2",)
# markets with no day-ahead allocation, coupled only in intraday auctions: GB-SEM (Moyle, EWIC, Greenlink) since
# GB left EU coupling on 31 Dec 2020 have neither day-ahead allocation nor FTRs; capacity goes only through the
# coupled SEM-GB intraday auctions (IDA1 17:30 D-1, IDA2 08:00 D; Greenlink access rules V2.1, Aug 2025; JAO).
# Multi-region loose volume coupling never went live (EPRG 2026). Until 29 Nov 2026 SEM was coupled day-ahead.
INTRADAY_ONLY_IC_MARKETS = ("SEM",)


def inertia_level(path: dict, year: int) -> float:
    """Value of a {year: value} path in *year* (linear between points, flat outside)."""
    ys = sorted(path)
    return float(np.interp(year, ys, [path[y] for y in ys]))

# Day-ahead offers of supported renewables, by the terms of their support. These are the rules of
# PyPSA-GB's wholesale stage (scripts/market/curtailment_order.py, revenue_tracking.py), which follow
# the contract terms:
# * Renewables Obligation plant earns its certificates on every MWh, so it offers at minus the
#   certificate value: banding (ROCs/MWh) x ROC price. Bandings: PyPSA-GB data/market/support/
#   support_schemes.csv (Ofgem); biomass conversions 1.0 (Ofgem banding table).
# * CfDs of the investment contracts and allocation rounds 1-3 are paid through negative prices
#   (rounds 2-3 unless six hours run negative), so they offer at minus the strike.
# * CfDs from round 4 on are paid nothing when the price is negative: they offer at zero and receive
#   no difference payment in hours with a negative price.
# * Merchant wind, solar and hydro offer at a small variable cost and give way first.
RO_BANDS = {"wind_onshore": 0.9, "wind_offshore": 2.0, "solar": 1.2, "hydro": 1.0, "biomass": 1.0}

# The biomass conversions after their first support ends on 31 March 2027: low-carbon dispatchable CfDs
# from 1 April 2027 to 31 March 2031. Drax (all four units; signed 5 November 2025): strike GBP 109.90/MWh
# in 2012 prices, generation limited to about 6 TWh a year, a load factor of 0.27 on 2.6 GW (Drax Group,
# "Low-carbon dispatchable CfD contract agreement", 5 Nov 2025). Lynemouth (signed 8 July 2026): the same
# period, "capped to run less than half as often as it does now" (DESNZ summary of the contract); its
# strike is not published and is taken as Drax's. Entered as calendar years 2027-2030.
BIOMASS_CFD = {"end": 2030, "strike_2012": 109.90}
# Output-limited CfDs: the most the plant may generate under the contract, as a load factor. The plant
# sells that output in the dearest hours of the year (GBMarketModel.run_market).
CFD_MAX_LOAD_FACTOR = {"biomass": 0.27}
MERCHANT_RENEWABLE_OFFER = 0.5      # GBP/MWh
# Renewable Energy Guarantees of Origin: a wind or solar generator earns one per MWh, so it runs until the price
# falls below minus their value (offer = -REGO on top of its support terms). GBP/MWh by year, approximate path:
# under GBP 1 while European GoOs counted (to Mar 2023); above GBP 15 by Oct 2023; below GBP 1 by Apr 2025 and
# GBP 0.3-2 later in 2025 (Cornwall Insight, "The rise and fall of REGO prices"; Good Energy; TotalEnergies;
# Drax). Later years: the 2025 level.
REGO_PRICE = {2021: 0.5, 2022: 1.0, 2023: 12.0, 2024: 8.0, 2025: 1.0}
# The variable cost an explicit interconnector capacity holder needs to cover before nominating: capacity is
# use-it-or-lose-it with no compensation (JAO daily allocation rules, e.g. GB-BE Art. 35), so its price is sunk
# at nomination; what remains is losses (ASSUMPTION: about 2.5 % of an GBP 80/MWh price). Was the full
# IC_SPREAD (GBP 12) until 29 Nov 2026. Check: flows against the price difference 9-14 % of hours after
# decoupling (Guo and Newbery, EPRG 2102).
IC_NOMINATION_COST = 2.0
# Capacity holders on an explicitly allocated link (scenario ic_dispersion). A holder buys capacity and commits its
# GB leg before either day-ahead price is known (JAO daily auctions 09:00-10:00 CET; EPEX GB 09:20, N2EX 09:50 UK;
# SDAC 12:00 CET; nomination after both; Nemo Link access rules v4, Frontier/LCP 2021), so each nominates on its own
# forecast. Their views of the neighbour's price spread around the common forecast with standard deviation:
# * day_ahead_sd_share 0.17 of the neighbour's mean price: the error of the best GB-FR spread forecast at that horizon,
#   MAE EUR 5.49 on a 2019 FR mean of EUR 39.5, x 1.25 (normal sd/MAE) (Guo and Newbery 2021, Energy Policy 158,
#   112569, Table 1). ASSUMPTION (inference): holders' views differ by about as much as a good forecast misses; Q2
#   2021 gives 0.29 (Table 5, MAE EUR 14.72), a sensitivity;
# * intraday_sd_share 0.22: the neighbour's intraday price around its day-ahead price, RMSE EUR 7.97 of the day-ahead
#   price as the forecast of the German ID3 index, 2016-18 (Narajewski and Ziel 2019, arXiv 1812.09081), on a mean of
#   about EUR 36.
# holders: 7 equal shares at the normal's quantile midpoints, a discretisation (each JAO auction has many winners).
# Check, not fitted: Elexon FUELHH 2025 per-link flows (hours at 10-90 % of capacity; gross imports and exports).
IC_TRADER_DISPERSION = dict(holders=7, day_ahead_sd_share=0.17, intraday_sd_share=0.22)
# Ramp limits on the implicitly coupled links, MW change of flow from one hour to the next, by the last year each
# applies (scenario ic_ramp):
# * North Sea Link: 450 MW/h, 500 MW/h from delivery day 2 Sep 2026 (NSL access rules v1.0 Rule 3.6: the implicit
#   auction respects "a ramping constraint that limits the step-change in NSL MW flow between consecutive hours"; the
#   value from North Sea Link's "General Information" notice; checked: 2025 hourly change p99 457 MW, Elexon FUELHH).
# * The Irish links (Moyle, EWIC, Greenlink): 5 MW/min each within an all-island limit of 10 MW/min, raised to
#   15 MW/min after trials from 5 Mar to 28 May 2024 (Utility Regulator NI approval; EIDAC consultation): 600 MW/h for
#   the two links to 2024, 900 MW/h for three from 2025 (Greenlink). Checked: 2025 half-hourly change per link p99.9
#   164-172 MW (5 MW/min x 30), all three p99.9 446 MW (15 MW/min x 30).
IC_RAMP_MW_PER_H = {"NO2": ((2026, 450.0), (9999, 500.0)), "SEM": ((2024, 600.0), (9999, 900.0))}
# Neighbouring markets' prices move with GB's trade (scenario neighbour_response): a constant-elasticity supply curve,
# dP/dQ = elasticity x P / Q, linearised on the market's mean price P for the year and its mean demand Q.
# * elasticity 1.0: SEM price elasticity to demand of about 1 on 2008-12 half-hourly data (Swinand and O'Mahoney 2014,
#   MPRA 56246); Germany about 1.6 (Cludius et al. 2014, Energy Economics 44), a high case. As in PyPSA-GB item IC1.
# * groups: France, Belgium, the Netherlands, Denmark and Germany (NeuConnect) clear in one coupled market, so GB's
#   summed flow into them moves one price; North Sea Link moves Norway's; the Irish links the SEM's.
# * demand: total demand of the group's countries, NESO FES 2025 European supply table (ES2), the model's FES pathway
#   (data/external/fes2025_es2_demand_twh.csv; 2024 values before 2024).
# In back-cast years the curve passes through the observed price at the observed flow (data/outturn/ic_flows_hourly_*).
NEIGHBOUR_RESPONSE = dict(
    elasticity=1.0, tranches=5,
    groups={"continent": ("FR", "BE", "NL", "DK1", "DE_LU"), "NO2": ("NO2",), "SEM": ("SEM",)},
    countries={"continent": ("France", "Belgium", "Netherlands", "Germany", "Denmark"), "NO2": ("Norway",),
               "SEM": ("SEM",)})
# Neighbours' price levels in future years (scenario neighbour_prices "tyndp"): ENTSO-E/ENTSOG TYNDP market-model mean
# prices by zone (data/external/tyndp_zone_mean_prices.csv, CC BY 4.0): TYNDP 2024 National Trends 2030 (climate year
# 2009) and TYNDP 2026 draft National Trends+ 2050 (weather scenarios 091, 092, 106, equal weights). Price bases: TYNDP
# 2024 EUR 2021 (commodity workbook "Currency 2021 EUR"; the methodology report says EUR 2022, so +/- 8 %), x 1.1697 to
# EUR 2024 (euro-area HICP 126.07 / 107.78, Eurostat prc_hicp_aind); TYNDP 2026 EUR 2024 (methodology report, 5.2).
# Real 2024 GBP at the 2024 exchange rate. 2025 keeps the level calibrated on 2025 (IC_PRICE_LEVEL x the CCGT running
# cost), blended linearly into TYNDP by 2030, then TYNDP interpolated to 2050 and held. Zones: SEM = 2/3 IE00 + 1/3 UKNI
# (EWIC and Greenlink land in Ireland, Moyle in Northern Ireland); Norway NOS0 (2030) / NOS2 (2050).
TYNDP_LEVELS = dict(anchors=((2030, "TYNDP2024", "NT", 1.1697), (2050, "TYNDP2026", "NT+", 1.0)),
                    zones={"FR": {"FR00": 1.0}, "BE": {"BE00": 1.0}, "NL": {"NL00": 1.0}, "DK1": {"DKW1": 1.0},
                           "DE_LU": {"DE00": 1.0},
                           "NO2": {"NOS0": 1.0, "NOS2": 1.0}, "SEM": {"IE00": 2 / 3, "UKNI": 1 / 3}},
                    blend_from=2025)
CFD_FROM_AR4_OFFER = 0.0            # GBP/MWh

# Scarcity mark-up on the day-ahead price as the de-rated margin falls: the stepped curve PyPSA-GB
# fitted to the 2024 gap between N2EX day-ahead prices and its model price, binned on NESO's de-rated
# margin (PyPSA-GB data/market/scarcity/scarcity_curve_2024.json; the step below 1 GW is the BSC
# reserve scarcity price, LoLP x VoLL). (margin below, MW; GBP/MWh). The margin is available GB
# capacity (thermal plant at its availability, wind and solar at output, storage and interconnectors
# at Capacity Market de-rating factors) less demand. DESNZ's Dynamic Dispatch Model prices scarcity the
# same way. Scenario key `scarcity_adder`: true (this curve) | "ordc" (the earlier formula) | false.
SCARCITY_STEPS = ((20000.0, 6.81), (15000.0, 7.99), (12000.0, 10.15), (10000.0, 12.56), (8000.0, 17.16),
                  (6000.0, 38.46), (4000.0, 86.66), (2000.0, 229.49), (1000.0, 1357.2))
INTERCONNECTOR_DERATING = 0.6       # median of NESO's interconnector de-rating factors, 2030-31 T-4

STORAGE_TECHS = {"battery": 2.0, "pumped_hydro": 8.0}   # duration hours

# Technology cost trajectories (README roadmap item 19): capital cost (GBP/kW) and fixed O&M
# (GBP/kW/yr) by the year a plant comes online, real 2024 prices, linear between points and flat
# outside them. A technology or item without a path keeps its TECHS value in every year. The same
# paths serve the agents, the planner and the system-cost accounting, in hindcasts and in future years.
# Values and sources: data/parameters/cost_paths.csv (loaded below) and docs/assumptions.md.
COST_PATHS: dict[str, dict[str, dict[int, float]]] = {}
# Years between the (capital-weighted) spending of the capital cost and the first year of operation:
# pre-development spent halfway through its period, construction halfway through its own (DESNZ
# Electricity Generation Costs 2025 periods). Capital is carried over this lag at the discount rate of
# whoever values the project, which is the financing cost during construction.
BUILD_LAG = {"wind_offshore": 1.8, "wind_onshore": 1.2, "solar": 0.6, "ccgt": 1.5, "ocgt": 1.0, "gas_ccs": 1.5,
             "h2_turbine": 1.6, "nuclear": 4.0, "battery": 0.5}
# Hurdle rates by technology (pre-tax real) for projects with contracted revenue: CEPA (2025) for DESNZ,
# as used in Electricity Generation Costs 2025 (solar and onshore wind 7.6 %, offshore wind and gas
# 8.9 %, batteries 8.9 %, nuclear under RAB 7.6 %, CCUS and hydrogen power 8.9-10.1 %). A project on
# merchant revenue needs MERCHANT_UPLIFT more (CEPA central estimate 1.5 points; survey range 1.5-3).
# A firm's own cost of capital shifts every rate by (its wacc - REFERENCE_WACC). CEPA puts the
# uncertainty of each rate at 1.1-1.7 points.
HURDLE_RATE = {"wind_offshore": 0.089, "wind_onshore": 0.076, "solar": 0.076, "ccgt": 0.089, "ocgt": 0.089,
               "gas_ccs": 0.089, "h2_turbine": 0.089, "battery": 0.089, "nuclear": 0.076}
HURDLE_DEFAULT = 0.089
MERCHANT_UPLIFT = 0.015
REFERENCE_WACC = 0.077       # mean WACC of the five firm types (ukabm.model.FIRM_TYPES, GENCO_SPECS)


def _load_cost_paths(path: Path = PARAMETERS / "cost_paths.csv") -> None:
    """Fill COST_PATHS from the cost table (scripts/build_costs.py); costs before the first published
    year are held at that year's value."""
    if not path.exists():
        return
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for item in ("capex", "fom"):
                COST_PATHS.setdefault(r["tech"], {}).setdefault(item, {})[int(r["online"])] = float(r[item])


def _path_value(tech: str, item: str, online: int | None, default: float) -> float:
    path = COST_PATHS.get(tech, {}).get(item)
    if not path or online is None:
        return default
    ys = sorted(path)
    return float(np.interp(online, ys, [path[y] for y in ys]))


def capex_kw(tech: str, online: int | None = None, rate: float | None = None) -> float:
    """Capital cost (GBP/kW) of *tech* coming online in *online* (None: the TECHS reference value).
    With *rate*, the cost includes financing over the build lag at that rate (BUILD_LAG)."""
    c = _path_value(tech, "capex", online, TECHS[tech].capex)
    return c if rate is None else c * (1 + rate) ** BUILD_LAG.get(tech, 0.0)


def hurdle_rate(tech: str, wacc: float | None = None, contracted: bool = True) -> float:
    """Required return on a *tech* project for a firm with cost of capital *wacc* (None: the reference
    firm), with contracted revenue (CfD, Capacity Market agreement, PPA) or merchant."""
    r = HURDLE_RATE.get(tech, HURDLE_DEFAULT) + (0.0 if wacc is None else wacc - REFERENCE_WACC)
    return max(r + (0.0 if contracted else MERCHANT_UPLIFT), 0.01)


def fom_kw(tech: str, online: int | None = None) -> float:
    """Fixed O&M (GBP/kW/yr) of a *tech* plant that came online in *online*."""
    return _path_value(tech, "fom", online, TECHS[tech].fom)

# Battery revenues beyond the model's hourly day-ahead arbitrage (stylised; see docs/assumptions.md).
# Each stream is a pot (GBP/yr) shared across the battery fleet, so revenue per MW falls as the fleet
# grows (saturation). Calibrated to the 2025 GB 2-hour BESS revenue stack: Modo Energy ME BESS GB index
# GBP 73k/MW/yr over the 12 months to April 2026, ~60 % from wholesale + Balancing Mechanism trading;
# frequency response ~GBP 20-25k/MW/yr through 2025 (Modo monthly reports).
# * ancillary (frequency response + reserve): fixed-size market. GBP 100m/yr = GBP 20k/MW on the
#   model's 5 GW 2025 fleet.
# * intraday + BM trading the hourly day-ahead clearing does not see: pot proportional to wind+solar
#   capacity (forecast-error and balancing volume). 3960 GBP/yr per MW of VRE tops the fleet's modelled
#   2025 day-ahead arbitrage (~GBP 5.6k/MW) up to ~GBP 44k/MW of trading revenue on 48.5 GW of VRE.
# Per-MW revenue is not extrapolated above its 2025 level for fleets smaller than the 2025 fleet.
# November 2026: the 2025 fleet is 6.4 GW (DUKES 2026 Table 5.16), not 5 GW, and wind and solar 51.5 GW,
# not 48.5 GW; the pots are re-based so that revenue per MW on the 2025 fleet is unchanged
# (GBP 20k/MW ancillary: 128m on 6.4 GW; GBP 38.4k/MW trading top-up: 246m on 51.5 GW of VRE).
# README item 56: by default the ancillary pot is replaced by the reserve and response market
# (scenario key `ancillary`: "market", the default, or "pot" for this fixed pot). The trading pot
# stays until intraday and the Balancing Mechanism are modelled (item 58).
BATTERY_ANCILLARY_POT = 128e6            # GBP/yr
BATTERY_TRADING_PER_MW_VRE = 4780.0      # GBP/yr per MW of wind + solar capacity
BATTERY_FLEET_FLOOR_MW = 6400.0          # 2025 fleet in INITIAL_FLEET_MW

# Reserve and response in the optimum and the evaluator (README roadmap item 9). The agents' batteries
# are paid for services the hourly market does not see (the two pots above); the system needs those
# services whoever builds it, so the planner and the evaluator must hold them too. Stylised, matched
# to the two pots:
# * response (matches the fixed ancillary pot): a fixed MW of headroom on storage every hour, sized to
#   the largest infrequent infeed loss of the GB SQSS (1,800 MW);
# * reserve: headroom on any flexible plant or storage to cover the forecast error left in real time.
#   NESO's Dynamic Reserve Setting targets the 0.997 quantile of upward reserve error (a 1-in-365 risk
#   appetite; NESO/Smith Institute DRS reports, neso.energy/document/354026). Here: `forecast_z` (2.75,
#   the 0.997 quantile of a normal error) x the real-time error's size, from FORECAST_ERROR scaled by
#   INTRADAY_ERROR_SHARE: demand_sd + wind_sd_cf x wind capacity + solar_sd_cf x solar capacity in
#   daylight hours. The components are added, not combined as a root sum of squares (as if the errors
#   were perfectly correlated; conservative by up to ~50 %), so the rule is linear in capacity and the
#   planner applies exactly the agents' rule (README re-calibration of group G, Nov 2026). The earlier
#   rule, a share of the hour's wind and solar output (`vre_share`) and of load (`load_share`), stays
#   available; both are 0 by default.
# Storage needs `hours` of stored energy behind each MW it holds. Reserve not held costs
# `shortfall_cost` per MWh, so a fleet that cannot meet it is costed rather than infeasible.
# A scenario can override any key with `reserve: {...}`; `scale` multiplies the three sizes (0 = off).
# Holding cost (GBP per MW held per hour, README item 56): the resource cost of keeping a MW of headroom
# available (cycling degradation of storage; part-load efficiency loss and readiness of thermal plant).
# It is charged on both sides of the gap: in the optimum and the evaluator on every MW held, and in
# the agents' reserve and response market, where it is each provider's offer price. Storage: GBP 3,
# the low end of Dynamic Containment clearing prices once batteries saturated the service (~GBP 3-5/MW/h,
# Modo Energy, 2023), which also include the arbitrage the battery forgoes; that opportunity cost is
# not part of the holding cost here, because the agents' market holds reserve on headroom left after
# the energy market. Thermal plant: GBP 4 (assumption; NESO publishes no comparable clearing price
# for reserve on part-loaded plant). A technology not listed holds at the "default" cost.
RESERVE = dict(
    response_mw=1800.0,
    forecast_z=2.75,
    vre_share=0.0,
    load_share=0.0,
    hours=1.0,
    shortfall_cost=1000.0,
    generators=("ccgt", "ocgt", "gas_ccs", "h2_turbine", "biomass", "hydro"),
    storage=("battery", "pumped_hydro"),
    holding_cost={"battery": 3.0, "pumped_hydro": 3.0, "default": 4.0},
)


def holding_cost(settings: dict, tech: str) -> float:
    """Cost (GBP/MW/h) of holding a MW of reserve or response on *tech*, from RESERVE-style settings."""
    hc = settings.get("holding_cost", {}) or {}
    return float(hc.get(tech, hc.get("default", 0.0)))
VRE_TECHS = {"wind_onshore", "wind_offshore", "solar"}
# Column of the hourly profile table that gives each technology's capacity-factor shape.
VRE_PROFILE = {"wind_onshore": "wind_onshore_cf", "wind_offshore": "wind_offshore_cf", "solar": "solar_cf"}
# Regional wind shapes (29 Nov 2026): plant in a Scottish zone takes the Scottish series of its technology
# (column + "_scot"), plant elsewhere the England and Wales series ("_ew"), where the profile file has them
# (scripts/build_profiles.py: BM units by region). Scottish zones: the export side of ETYS B6 on the PyPSA-GB
# zones. Wind north of B6 peaks in different hours from wind in England, which sets when the Scottish
# boundaries bind (docs/network_study.md, "Constraint volume").
SCOTTISH_ZONES = ("Z1_1", "Z1_2", "Z1_3", "Z1_4", "Z2", "Z3", "Z4", "Z5", "Z6")
# Annual capacity factor of new wind and solar by the year a plant comes online (linear between
# points, flat outside). The hourly profiles are measured on the existing fleet; new plant yields more
# (larger rotors, higher hubs, sites further offshore). Empty: new build has the fleet's profile.
# A scenario can override it with `new_build_cf`. Values and sources: docs/assumptions.md.
# Offshore and onshore wind: the first point is measured, the mean 2021-2025 capacity factor (output
# plus turn-down added back) of the GB wind farms commissioned since 2020 (data/profiles/
# wind_cf_by_vintage_<year>.csv: offshore 0.43-0.46, onshore 0.26-0.36); later points are the load
# factors DESNZ Electricity Generation Costs 2025 assumes for projects commissioning in 2030, 2035
# and 2040. Solar: DESNZ's UK load factor of 2022-2025 (0.10-0.11, Energy Trends 6.1), then its 2025
# assumption of 0.12 for large-scale solar.
NEW_BUILD_CF: dict = {
    "wind_offshore": {2026: 0.445, 2030: 0.48, 2035: 0.49, 2040: 0.50},
    "wind_onshore": {2026: 0.315, 2030: 0.36, 2035: 0.37},
    "solar": {2026: 0.11, 2030: 0.12},
}

# GB fleet in 2025 (MW): the mean of installed capacity at the end of 2024 and of 2025 (DESNZ, DUKES
# 2026 Table 5.12, GB, all generators; data/history/gb_capacity.csv), so that the 2025 operating year
# sees the capacity that was there on average. How each total is spread over zones, vintages and
# support schemes comes from data/fleet (scripts/build_fleet.py).
#   wind_offshore 16,140 -> 16,650; wind_onshore 14,728 -> 14,912; solar 19,047 -> 21,517;
#   battery 5,210 -> 7,512 (Table 5.16, UK grid-scale); nuclear 5,883; pumped_hydro 2,900.
# Departures from the table, because generation is compared with NESO's transmission-metered mix
# and embedded thermal plant is netted off NESO demand:
#   ccgt 30,000: between 28.8 GW transmission-connected and 31.2 GW in all;
#   ocgt 3,700: OCGT, gas engines and other gas (3,663); oil-fired plant (1,089) left out;
#   biomass 3,000: the transmission-connected conversions (3,035) of 6.5 GW of bioenergy;
#   hydro 1,500 (1,884 in the table; 775 MW transmission-connected), see Tech availability.
INITIAL_FLEET_MW = {
    "nuclear": 5900, "ccgt": 30000, "ocgt": 3700, "biomass": 3000,
    "wind_onshore": 14800, "wind_offshore": 16400, "solar": 20300, "hydro": 1500,
    "battery": 6400, "pumped_hydro": 2900, "other": 700,
}


def _load_table(path: Path, key: str) -> dict:
    """{key value: {year: number}} from a tidy CSV with a `year` column (empty if the file is missing)."""
    out: dict = {}
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if key in r:                      # long format: year, <key>, mw
                    out.setdefault(r[key], {})[int(r["year"])] = float(r["mw"])
                else:                             # wide format: year, col1, col2, ...
                    for k, v in r.items():
                        if k != "year" and v not in ("", "nan"):
                            out.setdefault(k, {})[int(r["year"])] = float(v)
    return out


# GB installed capacity at the end of each year 2011-2025 by technology (DUKES 2026 Tables 5.12, 5.16),
# and annual fuel, carbon and power prices 2010-2025; both built by scripts/build_history.py.
GB_CAPACITY = _load_table(HISTORY_DIR / "gb_capacity.csv", "tech")
HISTORY = _load_table(HISTORY_DIR / "annual_inputs.csv", "")


def history_value(name: str, year: int, basis: str = "real") -> float | None:
    """Historical annual value of *name* (gas, coal, carbon, power_day_ahead) in *year*: in 2024 prices
    (basis "real") or in money of the day ("nominal"); basis "raw" reads a column as it is (e.g.
    gbp_per_eur). None if the year is not in the table."""
    key = name if basis == "raw" else f"{name}_{'2024' if basis == 'real' else 'nominal'}"
    v = HISTORY.get(key, {}).get(year)
    return None if v is None else float(v)


def fleet_mw(year: int) -> dict:
    """GB fleet (MW by technology) for a model that starts in *year*: INITIAL_FLEET_MW for 2025 and
    later; for an earlier year the same definitions applied to that year's capacity table (mean of the
    end of the previous year and of the year). Nuclear is set by ukabm.model.NUCLEAR_UNITS."""
    if year >= 2025 or not GB_CAPACITY:
        return dict(INITIAL_FLEET_MW)

    def mean(k, y=year):
        s = GB_CAPACITY.get(k, {})
        vals = [s[t] for t in (y - 1, y) if t in s]
        return sum(vals) / len(vals) if vals else 0.0
    out = dict(INITIAL_FLEET_MW)
    for k in ("wind_offshore", "wind_onshore", "solar", "ocgt", "coal"):
        out[k] = mean(k)
    out["battery"] = mean("battery_uk")
    out["biomass"] = mean("biomass_transmission")
    out["other"] = mean("other_fuels")
    out["ccgt"] = INITIAL_FLEET_MW["ccgt"] * mean("ccgt") / mean("ccgt", 2025)
    return {k: v for k, v in out.items() if v > 0}
# Technical life (years) of plant in the starting fleet where it differs from the economic life of
# new build in TECHS: GB CCGTs of the 1990s are still operating (DUKES 2026 Table 5.11 lists 11.4 GW
# commissioned before 2000), so existing gas plant closes on age only at 40 (CCGT) or 45 (peaking
# plant) years; before that it closes when it loses money (model retirement rule). A plant already past
# this age at the start stays EXISTING_MIN_YEARS more years. ASSUMPTION.
EXISTING_LIFE = {"ccgt": 40, "ocgt": 45}
EXISTING_MIN_YEARS = 5
# Existing-fleet performance that differs from new-build Tech values (calibration to 2025 outturn).
# CCGT: GB fleet thermal efficiency ~50 % (GCV) — DUKES Table 5.10 (CCGT stations, 2023-24); the
# 0.54 in TECHS is new-build. Initial-fleet CCGTs get an efficiency that falls linearly with age
# from 0.54 (new) to 0.46 (end of life), fleet mean ~0.50, which gives the merit order a realistic
# slope instead of one cost step. (newest, oldest) per tech:
EXISTING_FLEET_EFFICIENCY = {"ccgt": (0.54, 0.46)}

# Emission factors (gCO2/kWh) used by NESO's carbon-intensity methodology, so that model output can
# be compared like-for-like with NESO's published CI (which counts biomass at 120 and imports at
# per-country factors). Source: NESO Carbon Intensity API methodology (CCGT 394, OCGT 651, biomass
# 120). Imports: 65 = average implied by NESO's 2024-25 half-hourly CI after removing gas, biomass
# and "other" (57 in 2024, 74 in 2025; computed from data/outturn source data). Technologies not
# listed count as zero (gas_ccs uses its direct factor in the model).
NESO_CI_FACTORS = {"ccgt": 394.0, "ocgt": 651.0, "biomass": 120.0, "imports": 65.0, "coal": 937.0, "other": 300.0}



# Capacity target path for the target-tracking government (ukabm.institutions, GW installed), used
# only without a FES pathway (scenario fes_pathway "none"); with one, the targets are the pathway's
# capacities (ukabm.drivers). 2025: the starting fleet as it was before November 2026. 2030: lower ends of the Clean Power 2030 Action Plan ranges (DESNZ,
# Dec 2024: offshore 43-50 GW, onshore 27-29 GW, solar 45-47 GW). 2035 and 2050: indicative
# (ASSUMPTION, FES-like; to be sourced from FES 2025). Linear between points, flat after 2050.
CFD_TARGET_GW = {
    "wind_offshore": {2025: 15.5, 2030: 43.0, 2035: 60.0, 2050: 90.0},
    "wind_onshore": {2025: 15.0, 2030: 27.0, 2035: 32.0, 2050: 40.0},
    "solar": {2025: 18.0, 2030: 45.0, 2035: 60.0, 2050: 80.0},
}
# Target-tracking government's rules (override per scenario with "government_params").
GOVERNMENT_TARGETS = dict(
    levy_threshold=30.0,     # GBP/MWh policy levy above which round budgets are cut
    levy_budget_scale=0.6,   # budget multiplier while the levy is above the threshold
    cap_step=0.15,           # cap rise after a round that failed for lack of bids under the cap
    cap_ceiling=2.0,         # caps never exceed this multiple of the policy cap
    budget_headroom=1.1,     # budget = missing MW x expected support x this
)
# Bills-first government: overrides GOVERNMENT_TARGETS (ASSUMPTION, illustrative).
GOVERNMENT_BILLS = dict(levy_threshold=20.0, levy_budget_scale=0.4, cap_step=0.05)
# Political government (ASSUMPTION, illustrative): UK general elections every 5 years, next by 2029.
GOVERNMENT_POLITICAL = dict(
    first_election=2029, election_every=5,
    pre_election_years=2,        # rounds held in the two years before an election are cut back
    pre_election_scale=0.3,      # share of the missing capacity funded before an election
    post_election_scale=1.3,     # budget uplift in the other years (catch-up)
    target_ambition=1.15,        # announced targets above the target path
)
# System operator's reliability standard (ukabm.institutions.SystemOperator, "standard" mode).
SYSTEM_OPERATOR = dict(
    lole_h=3,                # GB reliability standard: 3 hours loss of load expectation a year
    weather_margin=0.0,      # extra de-rated capacity for weather beyond the model's one year (share)
    t1_holdback=0.025,       # share of the target left to the T-1 auction (~1.0 of 40.1 GW, 2029/30)
)


# CPI 2012 -> 2024 prices for CfD strikes: AR7 offshore GBP 65.45 (2012) = GBP 91.20 (2024), DESNZ 2025.
CPI_2012_TO_2024 = 1.393
# T-4 Capacity Market clearing prices (GBP/kW/yr, nominal) for delivery years auctioned before 2025:
# 2024/25 18.00, 2025/26 30.59, 2026/27 63.00, 2027/28 65.00, 2028/29 60.00 (NESO Capacity Market
# auction static data; data/history/sources/cm_auctions.csv). The model gives existing
# dispatchable plant these one-year agreements for the delivery years before its own first T-4 auction.
LEGACY_CM_PRICE = {2025: 30.59, 2026: 63.00, 2027: 65.00, 2028: 60.00}
# Renewables Obligation: closed to new capacity in 2017, support for at most 20 years, scheme ends 2037.
RO_LAST_ONLINE, RO_YEARS, RO_SCHEME_END = 2017, 20, 2037


@dataclass
class Policy:
    carbon_price_2025: float = 65.0      # GBP/t, UK ETS + Carbon Price Support: 2025 outturn GBP 67.4 = 65.1 in 2024 prices
    carbon_price_2050: float = 180.0
    cfd_enabled: bool = True
    cfd_budget_gw_per_year: float = 6.0  # capacity procured per allocation round
    cfd_admin_strike_cap: dict = field(default_factory=lambda: {
        "wind_offshore": 113.0, "wind_onshore": 89.0, "solar": 85.0, "nuclear": 110.0})
    cm_enabled: bool = True
    cm_net_cone: float = 49.0            # GBP/kW/yr (PyPSA-GB cm_auction_parameters)
    cm_price_cap: float = 75.0
    cm_reliability_margin: float = 0.06  # target derated margin over peak
    ro_value: float = 65.0               # GBP per ROC: buy-out price 2024-25 GBP 64.73 (Ofgem); x config.RO_BANDS per MWh
    hp_grant: float = 7500.0             # Boiler Upgrade Scheme GBP
    gas_levy_rebalancing: float = 0.0    # GBP/MWh moved from electricity to gas bills
    voll: float = 6000.0
    dpa_enabled: bool = True             # government tenders gas CCS and hydrogen power to its pathway (with fes_pathway)
    history_basis: str = "real"          # historical years: 2024 prices ("real") or money of the day ("nominal")
    # Balancing Mechanism offers (docs/self_dispatch.md stage 2), the regulatory regime firms see:
    # "best_response" (default since 29 Nov 2026: costs = config.BM_FUNDAMENTALS; each firm marks up to maximise
    # expected profit under pay-as-bid against its outlook of imbalance prices), "observed" (GB levels,
    # config.BM_OFFERS: a reference, the earlier default), "fundamentals" (the costs alone: as if offers were held
    # to them) or "cost"
    bm_offer_regime: str = "best_response"
    # Ofgem's Transmission Constraint Licence Condition (standard licence condition 20A, since 2012; guidance
    # decision June 2024): a generator's bids in constraint periods must not be excessive against its cost of
    # being turned down (lost support, less fuel saved). Since 2024 it covers bids only. True: constraint-period
    # bids are held to that cost (full compliance) in the network stage's equilibrium; offers stay free. False
    # (default): enforced after the fact and selectively (redress cases: Beatrice GBP 33m, EP SHB 24m, SSE Foyers
    # 10m, Drax pumped storage 6m, Dorenell 6m), so not binding up front; 2025 constraint cost GBP 1.71bn
    # against 1.83 outturn (full compliance 1.31). Enforcement as an expected cost is the Ofgem agent (to come).
    bm_tclc: bool = False

    def carbon_price(self, year: int) -> float:
        if year < 2025 or self.history_basis == "nominal":        # outturn (config.HISTORY) where there is one
            h = history_value("carbon", year, self.history_basis)
            if h is not None:
                return h
        f = min(max((year - 2025) / 25, 0), 1)
        return self.carbon_price_2025 + f * (self.carbon_price_2050 - self.carbon_price_2025)


# Central wholesale gas price path (GBP/MWh_th, NBP; 1 p/therm = 0.3412 GBP/MWh_th), linear between
# points and flat after the last. Re-based in November 2026 for the 2026 price spike:
# * 2025 = 29.4: NBP day-ahead outturn 89.2 p/therm = GBP 30.45/MWh, 29.4 in 2024 prices (Ofgem);
# * 2026 = 55: spot rose from ~80 p/therm at the start of the year to 218-234 p/therm in November
#   (Trading Economics, 26 Nov 2026); annual mean is an ASSUMPTION;
# * 2027 = 63: forward curve 25 Nov 2026, Q1-27 ~223 p/therm (GBP 76), Summer-27 ~160 p/therm (GBP 55)
#   (Catalyst Commercial UK wholesale gas prices), Q4-27 assumed between the two;
# * 2028 = 45, 2030 = 35: ASSUMPTION, easing as the spike unwinds (no reliable 2028 quote found);
# * 2035 onwards: the pre-spike central path (32 -> 25 by 2050, interpolated).
GAS_PATH_CENTRAL = {2025: 29.4, 2026: 55.0, 2027: 63.0, 2028: 45.0, 2030: 35.0, 2035: 29.2, 2050: 25.0}

# Social discount rate for system-cost accounting and the planner benchmark (HM Treasury Green Book
# STPR, 3.5 %). Both runs are costed at this rate, so the gap measures misallocation, not who finances it.
SOCIAL_DISCOUNT_RATE = 0.035

# Build-rate limits (MW of new capacity per year, by technology). Supply-chain limits that apply to any
# decision-maker: the planner, and since November 2026 the firms too (auction awards and merchant
# projects coming online in one year; scenario key agent_build_limits). ASSUMPTION, of the order of the
# fastest rates in NESO FES 2025 Holistic Transition / Clean Power 2030. New nuclear is limited to what
# the committed units already give both runs (Hinkley C, Sizewell C), because agents cannot build it.
PLANNER_BUILD_MW_PER_YEAR = {
    "wind_offshore": 6000, "wind_onshore": 2500, "solar": 6000, "battery": 5000,
    "ccgt": 3000, "ocgt": 2000, "gas_ccs": 1500, "h2_turbine": 1500, "nuclear": 0,
}


# The planner is solved on a sample of days: one in seven, plus for every investment period this many
# days with the highest daily peak and this many with the highest daily mean of load net of wind and
# solar (ukabm.planner.sample_days). 0 = the earlier rule (one peak day per period).
PLANNER_EXTREME_DAYS = 8


# Delivered biomass (wood pellet) fuel cost at GB conversion stations, GBP/MWh of fuel, money of the day: Drax Group
# "generation fuel costs" over biomass output (FY2022 slides p.42; FY2024 p.32; FY2025 p.33: GBP 107.3 / 117.1 / 116.8
# / 109.9 per MWh electric in 2022-25; 2021 about 87, net of its coal and gas output) x 0.39 efficiency. Checked against
# Drax Power Station's tonnage (ESG Performance Reports 2024 p.6, 2025 p.18): GBP 47.6 and 45.1/MWh fuel in 2024-25 at
# 4.722 MWh/t (Argus). Average accounting costs, not marginal: in 2022-23 spot pellets were dearer (Argus CIF NW
# Europe USD 333/t in 2022). Years after 2025 hold the 2025 value in real terms. The earlier GBP 25 matches the BEIS
# long-run "mid" pre-combustion scenario (quoted by Ember, Jan 2024), not outturn.
BIOMASS_FUEL_NOMINAL = {2021: 34.0, 2022: 42.0, 2023: 46.0, 2024: 46.0, 2025: 43.0}


@dataclass
class Fuels:
    gas_2025: float | None = None   # if both set: linear gas path 2025 -> 2050 instead of the central path
    gas_2050: float | None = None
    gas_adder: float = 0.0          # GBP/MWh_th added to every year of the gas path (high_gas scenario)
    gas_path: dict = field(default_factory=lambda: dict(GAS_PATH_CENTRAL))
    uranium: float = 2.5          # GBP/MWh_th
    biomass: float = 25.0           # used only with biomass_history False (the earlier, unsourced value)
    biomass_history: bool = True    # delivered pellet cost by year (BIOMASS_FUEL_NOMINAL)
    hydrogen: float = 80.0        # GBP/MWh_th delivered (hook: could be endogenous)
    coal: float = 14.0            # GBP/MWh_th where there is no outturn (2024: 13.99, DESNZ QEP 3.2.1)
    waste: float = 0.0            # fuel of the must-run "other" plant
    history_basis: str = "real"   # historical years: 2024 prices ("real") or money of the day ("nominal")

    def _history(self, name: str, year: int) -> float | None:
        if year < 2025 or self.history_basis == "nominal":
            return history_value(name, year, self.history_basis)
        return None

    def gas(self, year: int) -> float:
        h = self._history("gas", year)
        if h is not None:
            return h + self.gas_adder
        if self.gas_2025 is not None and self.gas_2050 is not None:
            f = min(max((year - 2025) / 25, 0), 1)
            base = self.gas_2025 + f * (self.gas_2050 - self.gas_2025)
        else:
            ys = sorted(self.gas_path)
            base = float(np.interp(year, ys, [self.gas_path[y] for y in ys]))
        return base + self.gas_adder

    def price(self, fuel: str | None, year: int) -> float:
        if fuel is None:
            return 0.0
        if fuel == "gas":
            return self.gas(year)
        if fuel == "coal":
            h = self._history("coal", year)
            return self.coal if h is None else h
        if fuel == "biomass" and self.biomass_history:
            ys = sorted(BIOMASS_FUEL_NOMINAL)
            y = min(max(int(year), ys[0]), ys[-1])
            v = BIOMASS_FUEL_NOMINAL[y]
            if self.history_basis == "nominal" and int(year) <= ys[-1]:
                return v
            d = HISTORY.get("deflator_2024", {}).get(y)
            return v / float(d) if d else v
        return getattr(self, fuel)


_load_cost_paths()


# Local clone of PyPSA-GB, whose code and network data the network stage uses (README Phase A; the
# maintainer chose to import PyPSA-GB rather than copy it). Overridden by the environment variable
# PYPSA_GB_ROOT; None = the default location in ukabm.boundaries.
PYPSA_GB_ROOT = None
