"""Dashboard helpers (ukabm.dashboard): data shaping, settings -> scenario, figure builders.
The Solara page itself is not exercised here; these are the plain functions it draws with."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("solara")
pytest.importorskip("plotly")

from ukabm import dashboard as d  # noqa: E402
from ukabm.config import TECHS, Fuels, Policy  # noqa: E402
from ukabm.scenarios import BENCHMARKS, SCENARIOS, get_scenario  # noqa: E402


def annual(years=(2025, 2026, 2027)):
    """A small annual results frame with the columns the figures read."""
    df = pd.DataFrame(index=pd.Index(years, name="year"))
    for i, tech in enumerate(TECHS):
        df[f"cap_{tech}"] = 1.0 + i
        df[f"gen_{tech}"] = 2.0 * (1 + i)
    df["cap_interconnector"], df["gen_imports"], df["gen_total"] = 10.0, 40.0, 999.0
    return df


def test_every_technology_has_a_group():
    assert set(TECHS) <= set(d.GROUP_OF)
    assert len({hue for _, _, hue, _ in d.GROUPS}) == len(d.GROUPS)      # one colour per group


def test_group_frame_conserves_totals():
    df = annual()
    cap, gen = d.group_frame(df, "cap_"), d.group_frame(df, "gen_")
    assert list(cap.columns) == [k for k, *_ in d.GROUPS]                 # stack order
    assert np.allclose(cap.sum(axis=1), df[[f"cap_{t}" for t in TECHS]].sum(axis=1) + 10.0)
    assert np.allclose(gen.sum(axis=1), df[[f"gen_{t}" for t in TECHS]].sum(axis=1) + 40.0)   # gen_total left out
    assert np.allclose(cap["gas"], sum(df[f"cap_{t}"] for t in ("ccgt", "ocgt", "coal") if t in TECHS))


@pytest.mark.parametrize("preset", list(SCENARIOS) + list(BENCHMARKS))
def test_preset_settings_reproduce_the_scenario(preset):
    """Choosing a preset and touching nothing gives that scenario's policy, fuels and decision makers."""
    ref = get_scenario(preset)
    built = d.build_scenario(d.settings_for(preset))
    assert Policy(**built["policy"]) == Policy(**ref.get("policy", {}))
    assert Fuels(**built["fuels"]) == Fuels(**ref.get("fuels", {}))
    for key, default in d.MODEL_DEFAULTS.items():                         # what the model itself would use
        assert built[key] == ref.get(key, default)
    for key in set(ref) - {"policy", "fuels"}:                            # e.g. agents_ideal, scarcity_adder
        assert built[key] == ref[key]


def test_levers_reach_the_model():
    st = {**d.default_settings(), "cfd": False, "carbon_2050": 300, "gas_adder": 15, "hp_grant": 0,
          "government": "bills", "operator": "standard", "logic": "expectations", "end": 2030, "seed": 7,
          "network_every": 0}
    run = d.LiveRun(st)
    m = run.model
    assert not m.policy.cfd_enabled and m.policy.carbon_price_2050 == 300 and m.policy.hp_grant == 0
    assert m.fuels.gas_adder == 15 and m.end == 2030 and m.network_every == 0
    assert type(m.government).__name__ == "BillsFirst" and m.operator.mode == "standard"
    assert not run.done and run.next_year == d.START and run.annual.empty


def test_fleet_frame_matches_the_starting_fleet():
    run = d.LiveRun({**d.default_settings(), "network_every": 0})
    m, f = run.model, run.fleet
    operating = sum(p.mw for p in m.plants if p.active(m.start)) / 1e3
    pipeline = sum(p.mw for p in m.plants if p.online > m.start) / 1e3
    assert f[f.status == "operating"].gw.sum() == pytest.approx(operating)
    assert f[f.status == "pipeline"].gw.sum() == pytest.approx(pipeline)
    assert set(f.firm) == {g.name for g in m.gencos}
    assert len(d.firms_figure(f).data) > 0


def test_median_seed_rows_add_up():
    s = pd.DataFrame({"run": ["a"] * 3 + ["b"] * 2, "seed": [1, 2, 3, 1, 2],
                      "gap_total_bn": [30.0, 10.0, 20.0, 5.0, 7.0], "gap_investment_bn": [25.0, 8.0, 15.0, 4.0, 5.0],
                      "gap_operation_bn": [5.0, 2.0, 5.0, 1.0, 2.0], "gap_total_pct": [9.0, 3.0, 6.0, 1.0, 2.0]})
    m = d.median_seed(s)
    assert list(m.run) == ["a", "b"] and list(m.seed) == [3, 1]           # median of three; lower of two
    assert np.allclose(m.gap_investment_bn + m.gap_operation_bn, m.gap_total_bn)
    assert len(d.gap_figure(s).data) == 3                                 # investment, operation, labels


def test_figures_build_in_both_themes():
    df = annual()
    df["price"] = [80.0, 120.0, 100.0]
    hourly = {y: pd.DataFrame({"price": np.linspace(-10, 300 + y - 2025, 48)}) for y in df.index}
    for dark in (False, True):
        mix = d.mix_figure(df, "cap_", "GW", dark, last=2030)
        assert [t.name for t in mix.data] == [label for _, label, _, _ in d.GROUPS]
        assert mix.layout.autosize is True                                # needed for charts to fill their cards
        lines = d.lines_figure([("price", df.price, "blue")], "£/MWh", dark, band=("range", df.price - 5, df.price + 5))
        assert len(lines.data) == 3
        assert len(d.duration_figure(hourly, 2027, dark).data) == 2       # first year as reference + the pick
        assert len(d.duration_figure(hourly, 2025, dark).data) == 1


def test_saved_results_load_when_present():
    saved = d.load_saved()
    for name, df in saved.items():
        for _, (unit, fn) in d.METRICS.items():
            assert len(fn(df)) > 0, name
    gap = d.load_gap()
    if gap is not None:
        run = gap["summary"].run.iloc[0]
        assert len(d.gap_capacity_figure(gap["capacity"], run, int(gap["capacity"].year.max())).data) == 2
        assert len(d.gap_cost_figure(gap["costs"], run).data) >= 2
