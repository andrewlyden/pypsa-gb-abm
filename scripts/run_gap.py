"""Optimal vs emergent: planner benchmark, agent runs and the gap between them (ukabm.gap).

    python scripts/run_gap.py                      # ladder (baseline, 4 rungs) + levers + sensitivities, seeds 1-3
    python scripts/run_gap.py --only ladder --seeds 1 --jobs 4
    python scripts/run_gap.py --metrics-from results/sd_gap   # no runs: metrics of a saved batch
Writes results/gap_costs.csv, gap_capacity.csv, gap_annual.csv, gap_summary.csv and gap_metrics.csv
(the five metrics per run and seed: docs/metrics.md).

Memory: each worker holds ~3 GB during its planner solve (full horizon, reserve on, ~30 min), so --jobs
is limited by RAM before cores: 11 jobs is the limit on 32 GB. The full 33-run batch took 4.4 h on 11.
"""
import argparse
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ukabm.gap import ladder_tasks, run_many, summarise  # noqa: E402
from ukabm.metrics import from_csv, summarise_metrics  # noqa: E402

# market-design and policy levers, full model (deck slide 13)
LEVERS = ["no_cfd", "no_capacity_market", "heat_push", "high_carbon", "high_gas"]
# benchmark sensitivities, full model: the reserve and response requirement (config.RESERVE, item 9)
# and "pathway limits": onshore wind and solar held to the highest capacity in any FES 2025 pathway
# (51 GW and 101 GW in 2050: planning and land limits the model does not have), as build rates for the
# planner and the firms alike: (50.7 - 14.8 - 5.0 contracted) / 25 years and (101.0 - 20.3 - 8.2) / 25.
SENSITIVITIES = [("pathway limits", {"build_limits": {"wind_onshore": 1240, "solar": 2900}}),
                 ("reserve off", {"reserve": {"scale": 0}}), ("reserve x2", {"reserve": {"scale": 2}}),
                 # the decision rules that were the defaults before November 2026, on today's model
                 ("previous rules", {"decision_logic": "rules", "government": "fixed", "system_operator": "formula"}),
                 # the agents paid a fixed ancillary pot instead of the reserve and response market (item 56)
                 ("ancillary pot", {"ancillary": "pot"}),
                 # holding cost of reserve on thermal plant (an assumption, GBP 4/MW/h): halved and doubled
                 ("thermal reserve 2", {"reserve": {"holding_cost": {"battery": 3.0, "pumped_hydro": 3.0, "default": 2.0}}}),
                 ("thermal reserve 8", {"reserve": {"holding_cost": {"battery": 3.0, "pumped_hydro": 3.0, "default": 8.0}}})]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--only", choices=["ladder", "levers", "sensitivities"], default=None)
    p.add_argument("--jobs", type=int, default=max((os.cpu_count() or 2) - 2, 1))
    p.add_argument("--end", type=int, default=2050)
    p.add_argument("--metrics-from", default=None, help="prefix of a saved batch ({prefix}_annual.csv, "
                   "_costs.csv): write {prefix}_metrics.csv and stop")
    a = p.parse_args()
    if a.metrics_from:
        t = from_csv(a.metrics_from)
        t.to_csv(f"{a.metrics_from}_metrics.csv", index=False)
        print(summarise_metrics(t).round(2).T.to_string())
        return
    tasks = []
    if a.only in (None, "ladder"):
        tasks += ladder_tasks("baseline", a.seeds)
    if a.only in (None, "levers"):
        tasks += [(s, seed, [], s) for s in LEVERS for seed in a.seeds]
    if a.only in (None, "sensitivities"):
        tasks += [("baseline", seed, [], label, ov) for label, ov in SENSITIVITIES for seed in a.seeds]
    t0 = time.time()
    out = run_many(tasks, jobs=a.jobs, end=a.end)
    res = ROOT / "results"
    for k in ("costs", "capacity", "annual", "metrics"):
        out[k].to_csv(res / f"gap_{k}.csv", index=False)
    for label, seed, err in out["failed"]:
        print(f"FAILED: {label} seed {seed}: {err}")
    s = summarise(out["costs"])
    s.to_csv(res / "gap_summary.csv", index=False)
    print(f"{len(tasks)} runs in {time.time() - t0:.0f}s")
    print(s.groupby("run", sort=False)[["gap_total_bn", "gap_investment_bn", "gap_operation_bn",
                                        "gap_total_pct"]].median().round(1).to_string())


if __name__ == "__main__":   # required: worker processes re-import this file
    main()
