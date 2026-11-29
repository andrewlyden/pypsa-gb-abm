"""The planner held to the same target as the agents (README item 10a): emissions-matched and
pathway-matched. Short horizons (2025-2030) and a sparse day sample keep the solves to seconds."""
import logging
import warnings

import numpy as np
import pandas as pd
import pytest

from ukabm import GBMarketModel, get_scenario
from ukabm.planner import Plan, pathway_minimum_mw, plan
from ukabm.scenarios import validate

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)

KW = dict(every_nth_day=28, extreme_days=1)


@pytest.fixture(scope="module")
def setup():
    """A model to 2030 with its expected inflexible demand (as the least-cost government plans), and
    the unconstrained plan on it."""
    m = GBMarketModel(get_scenario("baseline"), seed=1, end=2030, network_every=0)
    loads = {}
    for y in (2025, 2030):
        b, heat, ev, _ = m.demand(y)
        loads[y] = np.asarray(b + heat + ev, dtype=float)
    return m, loads, plan(m, loads, **KW)


def test_scenario_key_is_validated():
    validate({"planner_target": "pathway"})
    with pytest.raises(ValueError, match="planner_target"):
        validate({"planner_target": "emission"})
    with pytest.raises(ValueError, match="planner_emissions"):
        validate({"planner_emissions": "market"})


def test_unconstrained_plan_reports_its_emissions(setup):
    _, _, p0 = setup
    assert p0.target == "none" and p0.co2_price == {} and p0.pathway_min_mw == {}
    assert all(v > 0 for v in p0.emissions_t.values())


def test_emissions_target_needs_the_agents_emissions(setup):
    m, loads, _ = setup
    with pytest.raises(ValueError, match="emissions"):
        plan(m, loads, target="emissions", **KW)
    with pytest.raises(ValueError, match="planner_target"):
        plan(m, loads, target="cap", **KW)


def test_cumulative_cap_binds(setup):
    m, loads, p0 = setup
    cap = {y: 0.8 * v for y, v in p0.emissions_t.items()}
    p = plan(m, loads, target="emissions", emissions=cap, **KW)
    # each period year stands for its 5 years, in the budget as in the gap's present value
    budget, used = 5 * sum(cap.values()), 5 * sum(p.emissions_t.values())
    assert used <= budget * (1 + 1e-4)
    assert used >= budget * (1 - 1e-3)              # binds: the unconstrained plan emitted 25 % more
    assert all(v > 0 for v in p.co2_price.values())
    assert p.objective > p0.objective                # a cap costs something
    assert p.emissions_cap_t == cap


def test_per_period_cap_binds_after_the_first_period(setup):
    m, loads, p0 = setup
    cap = {y: 0.8 * v for y, v in p0.emissions_t.items()}
    p = plan(m, loads, target="emissions_period", emissions=cap, **KW)
    assert p.emissions_t[2030] <= cap[2030] * (1 + 1e-4)
    assert p.emissions_t[2030] >= cap[2030] * (1 - 1e-3)
    assert set(p.co2_price) == {2030} and p.co2_price[2030] > 0
    # the first period has no cap: nothing new can be built in it, in either run
    assert np.isclose(p.emissions_t[2025], p0.emissions_t[2025], rtol=0.02)


def test_slack_cap_does_not_bind(setup):
    m, loads, p0 = setup
    cap = {y: 2.0 * v for y, v in p0.emissions_t.items()}
    p = plan(m, loads, target="emissions", emissions=cap, **KW)
    assert np.isclose(p.objective, p0.objective, rtol=1e-6)
    assert all(v < 1e-6 for v in p.co2_price.values())


def test_pathway_minimums_hold(setup):
    m, loads, p0 = setup
    p = plan(m, loads, target="pathway", **KW)
    targets = pathway_minimum_mw(m, [2025, 2030])
    assert set(targets) == {"wind_offshore", "wind_onshore", "solar", "gas_ccs", "h2_turbine"}
    assert p.pathway_target_mw == targets
    for tech, by in p.pathway_min_mw.items():
        for y, mw in by.items():
            assert mw <= targets[tech][y] + 1e-6                      # clipped to what can be built
            assert p.capacity_mw.get(tech, {}).get(y, 0.0) >= mw - 1.0
    # the pathway binds where the unconstrained plan built less: offshore wind and hydrogen power in 2030
    for tech in ("wind_offshore", "h2_turbine"):
        assert p.pathway_min_mw[tech][2030] > p0.capacity_mw.get(tech, {}).get(2030, 0.0) + 1.0
        assert p.capacity_mw[tech][2030] >= p.pathway_min_mw[tech][2030] - 1.0
    assert p.objective >= p0.objective


def test_pathway_minimum_follows_the_scenario(setup):
    m, _, _ = setup
    m2 = GBMarketModel({**get_scenario("baseline"), "cfd_targets_gw": {"solar": {2025: 1.0, 2050: 1.0}},
                        "banned_techs": ["h2_turbine"]}, seed=1, end=2025, network_every=0)
    t = pathway_minimum_mw(m2, [2030])
    assert t["solar"] == {2030: 1000.0} and "h2_turbine" not in t
    legacy = GBMarketModel(get_scenario("legacy_rules"), seed=1, end=2025, network_every=0)
    assert pathway_minimum_mw(legacy, [2030]) == {}       # the fixed government tracks no pathway
    no_cfd = GBMarketModel(get_scenario("no_cfd"), seed=1, end=2025, network_every=0)
    assert set(pathway_minimum_mw(no_cfd, [2030])) == {"gas_ccs", "h2_turbine"}   # tenders, but no CfDs


def test_scenario_key_reaches_the_planner(setup):
    m, loads, _ = setup
    m.scenario["planner_target"] = "pathway"
    try:
        p = plan(m, loads, **KW)
        assert p.target == "pathway"
        assert plan(m, loads, target="none", **KW).target == "none"   # the argument wins (least-cost government)
    finally:
        m.scenario.pop("planner_target")


def test_gap_run_passes_the_agents_emissions(monkeypatch):
    import ukabm.gap as gap
    seen = {}

    def fake_plan(m, loads, **kw):
        seen.update(kw)
        return Plan(sorted(loads), pd.DataFrame(), [])

    def fake_eval(m, y, units, load, hours=None):
        return {"costs": {}, "emissions_t": 123.0, "unserved_mwh": 0.0}

    monkeypatch.setattr(gap, "plan", fake_plan)
    monkeypatch.setattr(gap, "evaluate", fake_eval)
    out = gap.gap_run("baseline", seed=1, end=2025)
    assert seen["emissions"] == {2025: pytest.approx(out["annual"].emissions_mt.iloc[0] * 1e6)}
    gap.gap_run("baseline", seed=1, end=2025, overrides={"planner_emissions": "evaluated"})
    assert seen["emissions"] == {2025: 123.0}                         # the evaluator's dispatch of the agents' fleet
