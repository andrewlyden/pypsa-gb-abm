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


def scorecard():
    """A small short-run scorecard in the layout of scripts/short_run_scorecard.py."""
    rows = {"day-ahead price, mean vs IMRP (GBP/MWh)": ("Day-ahead", 90.0, 94.0, 77.0, 80.0),
            "thermal constraint cost, NESO (GBP bn)": ("Constraints", 1.3, 1.5, 1.0, 1.8),
            "constraint turn-up, CCGT (TWh; Elexon system-flagged)": ("Constraints", 5.0, 4.0, 6.5, 4.7),
            "constraint turn-down, wind (TWh; Elexon system-flagged)": ("Constraints", 8.0, 9.0, 7.3, 9.9)}
    cols = ["section", "model 2024", "outturn 2024", "model 2025", "outturn 2025"]
    return pd.DataFrame.from_dict(rows, orient="index", columns=cols).rename_axis("metric")


def test_scorecards_load_newest_first(tmp_path):
    import os
    sc = scorecard()
    for k, tag in enumerate(("old", "new")):
        p = tmp_path / f"short_run_scorecard_{tag}.csv"
        sc.to_csv(p)
        os.utime(p, (1_000_000 + k, 1_000_000 + k))
    cards = d.load_scorecards(tmp_path)
    assert list(cards) == ["new", "old"]
    assert d.scorecard_years(cards["new"]) == [2024, 2025]
    assert d.headline(cards["new"], "day-ahead price, mean vs IMRP (GBP/MWh)", 2025) == (77.0, 80.0)
    assert all(np.isnan(v) for v in d.headline(cards["new"], "missing", 2025))


def test_scorecard_table_and_long_form():
    sc = scorecard()
    t = d.scorecard_table(sc, "Day-ahead")
    assert list(t.index) == ["day-ahead price, mean vs IMRP (GBP/MWh)"]
    assert np.isclose(t["diff % 2025"].iloc[0], (77 - 80) / 80 * 100)
    long = d.scorecard_long(sc)
    assert len(long) == len(sc) * 2 and set(long.year) == {2024, 2025}


@pytest.mark.parametrize("dark", [False, True])
def test_short_run_figures_draw_every_check(dark):
    sc = scorecard()
    fig = d.scorecard_figure(sc, "Constraints", dark, other=sc, other_name="earlier")
    names = {t.name for t in fig.data}
    assert names == {"Outturn", "Model", "Model: earlier"}
    assert len(fig.data) == 3 * 3                                          # three checks x three series
    assert fig.layout.autosize is True
    bars = d.constraint_volume_figure(sc, 2025, dark)
    assert [t.name for t in bars.data] == ["Outturn (Elexon)", "Model"]
    assert list(bars.data[1].x) == [6.5, 7.3]
    assert list(bars.data[0].y) == ["turn-up, CCGT", "turn-down, wind"]


def hourly(days=3):
    """The model's markets by hour (GBMarketModel.market_hours layout), for *days* days."""
    h = np.arange(24 * days)
    df = pd.DataFrame({"price": 80 + 10 * np.sin(h / 4), "price_intraday": 82 + 10 * np.sin(h / 4),
                       "price_imbalance": 90 + 20 * np.sin(h / 3), "niv": 300 * np.cos(h / 5),
                       "da_wind": 10000.0, "da_gas": 8000.0, "da_nuclear": 4000.0, "da_storage": 0.0,
                       "ic_net_import": 3000.0}, index=h)
    df["constraint_down"] = np.where(h // 24 == 1, 2000.0, 100.0)       # day 1 has the most turned down
    df["constraint_up"] = df["constraint_down"] * 0.9
    df["neso_ic_trades"] = 50.0
    return df


def test_market_chain_takes_scorecard_and_annual_values():
    sc = scorecard()
    annual = pd.DataFrame({"forward_price_next": [90.0], "bsuos_gbp_mwh": [5.3]}, index=[2025])
    chain = d.market_chain(sc, annual, 2025)
    assert [st["key"] for st in chain] == [st["key"] for st in d.MARKET_CHAIN]
    da = next(st for st in chain if st["key"] == "day_ahead")
    assert da["values"][0][1:3] == (77.0, 80.0)                                  # model, outturn
    fw = next(st for st in chain if st["key"] == "forwards")
    assert fw["values"][0][1] == 90.0 and np.isnan(fw["values"][0][2])          # model only, from the annual records
    assert chain[-1]["passes"] is None and all(st["passes"] for st in chain[:-1])


def test_outturn_hours_on_utc_hours(tmp_path):
    pd.DataFrame({"date": ["2025-01-01"] * 2, "sp": [1, 2], "start_utc": ["2025-01-01T00:00Z", "2025-01-01T01:00Z"],
                  "price": [50.0, 60.0]}).to_csv(tmp_path / "imrp_hourly.csv", index=False)
    # summer: local midnight is 23:00 UTC the day before, so periods 3-4 are 00:00-01:00 UTC on 1 July
    pd.DataFrame({"settlementDate": ["2025-07-01"] * 4, "settlementPeriod": [1, 2, 3, 4],
                  "system_price": [10.0, 20.0, 30.0, 50.0], "niv_mwh": [100.0, 50.0, -20.0, -30.0]}
                 ).to_csv(tmp_path / "system_prices_2025.csv", index=False)
    o = d.outturn_hours(2025, tmp_path)
    assert o.loc[0, "imrp"] == 50.0 and o.loc[1, "imrp"] == 60.0
    h0 = (pd.Timestamp("2025-07-01", tz="UTC") - pd.Timestamp("2025-01-01", tz="UTC")) // pd.Timedelta(hours=1)
    assert o.loc[h0 - 1, "system_price"] == 15.0 and o.loc[h0 - 1, "niv"] == 150.0
    assert o.loc[h0, "system_price"] == 40.0 and o.loc[h0, "niv"] == -50.0


@pytest.mark.parametrize("dark", [False, True])
def test_day_figures(dark):
    h = hourly()
    assert d.notable_days(h)["Most turned down for constraints"] == 1
    out = pd.DataFrame({"imrp": 70.0, "system_price": 95.0, "niv": 0.0}, index=np.arange(72))
    fig = d.day_prices_figure(h, out, 1, dark)
    assert {t.name for t in fig.data} == {"Model", "Outturn"}
    assert len([t for t in fig.data if t.name == "Model"]) == 4                  # four markets
    assert all(len(t.x) == 24 and min(t.x) == 0 for t in fig.data)
    flows = d.day_flows_figure(h, 1, dark)
    names = [t.name for t in flows.data]
    assert "Wind" in names and "Net imports" in names and "Turned down" in names
    down = next(t for t in flows.data if t.name == "Turned down")
    assert np.allclose(down.y, -2.0)                                             # GW, below the axis
