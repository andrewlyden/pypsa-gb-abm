---
title: The Visible Hand
---
# Agent-based modelling of the GB (multi-)energy market

**What:** a Mesa + PyPSA agent-based model of the GB electricity market (operation + investment + policy),
linked to [PyPSA-GB](https://github.com/andrewlyden/PyPSA-GB), with heat, gas, EV and hydrogen coupling.
**Status:** prototype — 2025 operation calibrated against GB outturn ([assumptions](assumptions.md#2025-calibration-vs-outturn)); 2026-2050 pathway illustrative.

## 1. Research
* [Literature & framework survey](research/literature_review.md) — AMIRIS, EMLab-Generation, ASSUME, PowerACE, ElecSim, AMES, Mesa, CNZ heat ABM, EV & H2 ABMs, PyPSA-GB.
* [Capability vs UK challenge matrix](research/capability_matrix.md) ([CSV](research/capability_matrix.csv))
* [Gap analysis & scope decision](research/gap_analysis.md)
* [Foundations review, Nov 2026](review_2026-11_foundations.md): the model against other approaches
  (investment ABMs, optimum-against-market studies, GB auction evidence, learning and LLM agents,
  standards for reusable models), the assumptions that do not hold up, and a proposed order of work.
  The literature survey's sections 4–8 hold the sources. [Code review, Nov 2026](review_2026-11.md).

* [Evidence register](evidence.md): every sourced number and data check, and what the model does with it.

## 2. Model design
* [Architecture, agents, annual loop, extension hooks](model_design.md)
* [Assumptions & limitations](assumptions.md)

## 3. The question: the mix of planning and markets
GB mixes central decisions (CfD volumes, the Capacity Market target, network and spatial plans, hydrogen
allocation) with market ones (investment, dispatch, trading, household heating). The project asks how the
split of each decision between central bodies and market actors, within and across electricity, heat and
hydrogen, shapes cost, bills, emissions, security of supply and who bears risk:
[research question](research_question.md). [Self-dispatch](self_dispatch.md) is the first row moved.

### Optimal versus emergent (the gap to the all-central corner)
How far the system the agents build is from the least-cost plan, where the gap comes from, and which
market designs close it: [the gap](gap.md). On the current model (illustrative) the baseline costs about
£83bn (20 %) more than the optimum over 2025–54, mostly in what is built. The government now buys the FES
2025 pathway's volumes, so most of that gap is the pathway against a copperplate least-cost plan with no
emissions limit; the agents' system emits less. The next steps are a planner held to the agents'
emissions and a government that chooses volumes on cost: [roadmap](roadmap.md).

![Gap over time](figures/gap_over_time.svg)
![Gap ladder](figures/gap_ladder.svg)

## 4. Results (baseline + 5 scenarios, 2025-2050)
Multi-seed bands (median, min–max of 5 seeds) for baseline, no_cfd and heat_push:
![Ensemble bands](figures/ensemble_bands.svg)

Single seed, all scenarios:
![Scenario comparison](figures/scenario_comparison.svg)
![Capacity](figures/capacity_mix.svg)
![Generation](figures/generation_mix.svg)
![Multi-energy](figures/multienergy.svg)
![Policy & network costs](figures/policy_costs.svg)
![Winter week](figures/winter_week.svg)
![Price duration](figures/price_duration.svg)
![Zonal network](figures/zonal_network.svg)

## 5. Usage
```bash
pip install -e . && pytest -q
python scripts/run_scenarios.py && python scripts/run_gap.py && python scripts/make_plots.py
```
See the [README](https://github.com/andrewlyden/visible-hand#readme) for the STATUS / roadmap.
