# The metrics table (F1)

Every run reports five metrics, not just the gap ([research question](research_question.md)). The table
has one row per run and seed. `ukabm/metrics.py` builds it from what a run already records:
* the annual results (`GBMarketModel.results()`, or `run_many(...)["annual"]`);
* the gap costs table (`ukabm.gap`), when the run has a planner;
* the firm panel (`firm_panel()`), only as a fallback for investors' profit.

How to get it:
* a gap batch: `run_many` returns `out["metrics"]`, and `scripts/run_gap.py` writes `results/gap_metrics.csv`;
* a saved batch: `python scripts/run_gap.py --metrics-from results/sd_gap` writes `results/sd_gap_metrics.csv`;
* one model run: `ukabm.metrics.model_metrics(model, "label")`;
* per run, the mean over seeds: `ukabm.metrics.summarise_metrics(table)`.

**Conventions.** Money is in real GBP. A present value (PV) is at the first year (2025), at the social
discount rate (3.5 %), over the years of the annual table (2025–2050, every year). The gap columns are
the exception: they come from `ukabm.gap.summarise` and cover 2025–2054 in 5-year steps. "Consumers"
means GB final consumption: homes, business, heat pumps, EVs and electrolysers. Exports are not included.

## 1. System cost

| column | definition | from |
|---|---|---|
| `syscost_pv_bn` | PV of the realised system cost of the agents' run | `syscost_bn` |
| `pv_planner_bn` | PV of the all-central corner: the planner's fleet, dispatched by the evaluator | gap costs, `planner` |
| `pv_agents_realised_bn` | PV of the agents' realised cost, on the gap's horizon | gap costs |
| `gap_total_bn`, `gap_investment_bn`, `gap_operation_bn`, `gap_total_pct` | the gap and its split | `ukabm.gap.summarise` |

System cost is a resource cost ([gap](gap.md), `ukabm.costs`). Transfers such as CfD payments are not
in it.

**Limits.** The gap columns need a planner run, so a single model run has `syscost_pv_bn` only. The
planner is not yet held to the agents' emissions or pathway (F2), so the gap mixes a cost difference
with a difference in what was achieved.

## 2. Consumer bills

What GB consumers pay for electricity, by part. Each year:

| part | GBP bn/yr | per MWh (`elec_retail` splits into these) |
|---|---|---|
| wholesale | `price_twa` × `demand_twh` | `retail_wholesale_gbp_mwh` (the price weighted by the heat-demand shape) |
| policy support (levy) | `cfd_cost_bn` + `ro_cost_bn` + `cm_cost_bn` | `levy_gbp_mwh` |
| BSUoS (NESO's costs) | `bsuos_gbp_mwh` × `demand_twh` | `bsuos_gbp_mwh` |
| fixed charges | fixed part × `demand_twh` | `elec_retail` − the three parts above |

The fixed part is the network charge other than BSUoS (£58/MWh) plus the supplier's costs (£25/MWh),
less any levy moved to gas.

| column | definition |
|---|---|
| `consumer_cost_pv_bn` | PV of the four parts; `consumer_{wholesale,policy,bsuos,fixed}_pv_bn` are the parts |
| `consumer_price_gbp_mwh` | `consumer_cost_pv_bn` / PV of `demand_twh`: the levelised price consumers pay |
| `bill_mean_gbp` | the household electricity bill, mean over the years: `elec_retail` × 2.7 MWh (Ofgem's typical consumption) |
| `bill_{wholesale,policy,bsuos,fixed}_mean_gbp` | its parts |
| `bill_max_gbp`, `bill_2030_gbp`, `bill_2050_gbp` | the worst year, and two years |

**Limits.**
* The network charge other than BSUoS is a fixed £/MWh. TNUoS and DUoS do not respond to the network
  the run builds.
* The bill has no standing charge and no VAT, so it is lower than a real bill. Compare runs with it; do
  not read it as a level.
* The household bill uses the heat-shaped wholesale price for every home. Homes without heat pumps
  would see a flatter price.
* Gas bills and heat-pump running costs are not in the table.
* Results saved before this table (for example `results/sd_gap_*.csv`) have no
  `retail_wholesale_gbp_mwh`. For those, `price_twa` stands in, and the fixed part absorbs the
  difference (about £7/MWh on average in that batch). Totals are unchanged.

## 3. Emissions

| column | definition | from |
|---|---|---|
| `emissions_cum_mt` | CO2 from GB power, summed over 2025–2050 | `emissions_mt` |
| `emissions_2030_mt`, `emissions_2050_mt` | two years | `emissions_mt` |
| `intensity_2030_g_kwh`, `intensity_2035_g_kwh` | carbon intensity on NESO's basis | `intensity_neso_g_kwh` |
| `emissions_agents_period_mt`, `emissions_planner_period_mt`, `emissions_vs_planner_mt` | the agents and the planner on the gap's 5-year steps (each period year counts for five), and the difference | gap costs |

**Limits.** These are power-sector emissions only: gas boilers and hydrogen are not counted. The
planner columns use 5-year steps, so compare `emissions_vs_planner_mt` with the planner, not with
`emissions_cum_mt`.

## 4. Security of supply

| column | definition | from |
|---|---|---|
| `unserved_cum_gwh` | unserved energy, summed over the years | `unserved_gwh` |
| `lole_mean_h`, `lole_max_h` | hours with load lost (over 1 MW unserved), mean and worst year | `lole_h` |
| `years_over_lole_standard` | years above the 3-hour reliability standard | `lole_h` |
| `reserve_short_cum_gwh` | reserve and response held short of NESO's requirement, summed | `reserve_short_gwh` |

**Limits.** Each year is one weather year, so `lole_h` is realised loss of load, not an expectation.
The standard is an expectation over many weather years. Treat a year above 3 hours as a warning, not a
breach. Network shedding is not included (it is recorded only when the network stage runs).

## 5. Risk: who carries it

Two questions: how much of the risk is placed on consumers by contract, and who absorbs the variation
when the future turns out differently. The seeds draw different gas and carbon price paths, forecast
errors and household choices, so the spread across seeds measures exposure to those draws.

**Placed by contract (per run and seed).**

| column | definition | from |
|---|---|---|
| `support_pv_bn`; `support_{cfd,ro,cm}_pv_bn` | PV of the support consumers pay: CfD difference payments, RO and Capacity Market | `cfd_cost_bn`, `ro_cost_bn`, `cm_cost_bn` |
| `support_share_of_consumer_cost` | `support_pv_bn` / `consumer_cost_pv_bn` | |
| `cfd_output_share` | GB generation paid under a CfD / GB generation (imports excluded). On this output consumers carry the wholesale price risk | `gen_cfd_twh`, `gen_total`, `gen_imports` |
| `supported_output_share` | the same with RO output added (RO pays a premium; the generator keeps the price risk) | `gen_ro_twh` |
| `return_cover_contracted`, `return_cover_merchant` | for plant the model built: realised profit / required capital charge, summed over the years | `newbuild_*_bn` |
| `investor_profit_pv_bn` | PV of all generators' profit (after fuel and fixed O&M, with support; before capital) | `firm_profit_bn`, or the firm panel |

Return cover: profit is each plant's realised profit in the year (the same as the firm panel). The
capital charge is the plant's capital, with financing during construction, as an annuity at the owning
firm's hurdle rate over the plant's economic life. It is owed in every year of that life, even after the
plant closes. Cover of 1 means the plant earned exactly its required return. "Contracted" is plant
built through a CfD, a dispatchable power agreement or a multi-year Capacity Market agreement.
"Merchant" is plant built on market revenue, including PPAs. Plant from before the model starts and the
contracted pipeline are left out.

**Who absorbs the variation (per run, the same value on each seed's row).**

| column | definition |
|---|---|
| `consumer_cost_seed_sd_bn` | standard deviation across seeds of `consumer_cost_pv_bn` |
| `investor_profit_seed_sd_bn` | standard deviation across seeds of `investor_profit_pv_bn` |
| `consumer_risk_share` | `consumer_cost_seed_sd_bn` / (`consumer_cost_seed_sd_bn` + `investor_profit_seed_sd_bn`) |
| `bill_seed_sd_gbp` | standard deviation across seeds of `bill_mean_gbp` |
| `return_cover_{contracted,merchant}_seed_sd` | standard deviation across seeds of return cover |

Why these: a CfD moves price risk from the generator to consumers. With more CfD output, a high gas
price raises the wholesale cost but lowers the CfD payments, so consumers' cost varies less, and so
do contracted generators' profits. Merchant generators keep the windfall or the loss. The consumer risk
share compares the two spreads in the same unit (GBP bn, PV).

**Limits.**
* With three seeds a standard deviation is rough. Report it with the seeds, not as a precise number.
* The two spreads do not add up to a fixed total, and they are not independent. The share says who
  moves more, not who owns a fixed amount of risk.
* Return cover is empty when no plant was built by that route.
* Return cover covers the model's horizon only. A plant built in 2045 has six years of profit against
  six years of capital charge, so the ratio is a running rate, not a lifetime return.
* Investors' profit includes the plant from before the model starts, whose capital is sunk. Its
  windfalls are part of the risk investors carry, but they are not returns on new capital.
* Suppliers' hedging gains and losses and interconnector traders' profits are not counted.
* Results saved before this table have no `gen_cfd_twh`, `firm_profit_bn` or `newbuild_*` columns.
  For those, the output shares, return cover and investor spread are empty, and so is the consumer risk
  share.

## Demonstration: the self-dispatch batch

`results/sd_gap_metrics.csv` is built from the saved self-dispatch batch (`results/sd_gap_*.csv`, five
runs). It was saved before this table, so the risk columns that need the new recording are empty.
Means over seeds (the full model has three seeds; the others have one):

| run | gap % | consumer cost PV £bn | £/MWh | bill £/yr | CO2 2025–50 Mt | unserved GWh | worst LOLE h | support share |
|---|---|---|---|---|---|---|---|---|
| + strategic mark-ups (full model) | 25.8 | 1,482 | 200.1 | 540 | 302 | 17.9 | 5.7 | 0.25 |
| self-dispatch off: central clearing | 23.7 | 1,476 | 199.3 | 538 | 294 | 22.3 | 7 | 0.25 |
| firm errors correlated 0.5 | 24.6 | 1,478 | 199.6 | 539 | 308 | 15.6 | 7 | 0.25 |

For the full model, consumers' cost varies by £4.9bn (one standard deviation, PV) across the three
seeds, and the household bill by £4 a year.

**The risk columns on a fresh run.** Three seeds of the baseline (model runs only, no planner, code at
the F1 commit) give the columns the saved batch lacks:
* 68 % of GB generation over 2025–2050 is paid under a CfD; 72 % with the RO added.
* Support is 26 % of what consumers pay (£371bn of £1,427bn, PV).
* New contracted plant earned 0.99–1.00 times its required capital charge. No merchant plant was
  built, so the merchant return cover is empty.
* Across seeds, consumers' cost varies by £4.3bn (standard deviation, PV) and investors' profit by
  £2.5bn: a consumer risk share of 0.63.
