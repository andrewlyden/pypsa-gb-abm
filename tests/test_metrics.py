"""The F1 metrics table (ukabm.metrics): synthetic annual and gap tables, and one short model run."""
import logging
import warnings

import numpy as np
import pandas as pd
import pytest

from ukabm import metrics as M
from ukabm.costs import present_value
from ukabm.gap import summarise

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)

YEARS = list(range(2025, 2051))


def _annual(run="a", seed=1, gas=1.0, recorded=True):
    """A synthetic annual table: constant except where a test needs a shape."""
    n = len(YEARS)
    df = pd.DataFrame(dict(
        year=YEARS, run=run, seed=seed, demand_twh=300.0, price_twa=80.0 * gas, elec_retail=200.0,
        levy_gbp_mwh=20.0, bsuos_gbp_mwh=5.0, cfd_cost_bn=4.0, ro_cost_bn=1.0, cm_cost_bn=1.0,
        syscost_bn=30.0, emissions_mt=np.linspace(40.0, 0.0, n), intensity_neso_g_kwh=np.linspace(150, 0, n),
        unserved_gwh=0.0, lole_h=0, reserve_short_gwh=1.0, gen_total=320.0, gen_imports=20.0))
    df.loc[df.year == 2040, ["unserved_gwh", "lole_h"]] = (5.0, 4)
    df.loc[df.year == 2045, ["unserved_gwh", "lole_h"]] = (1.0, 2)
    if recorded:
        df["retail_wholesale_gbp_mwh"] = 85.0
        df["gen_cfd_twh"], df["gen_ro_twh"] = 120.0, 30.0
        df["firm_profit_bn"] = 10.0 * gas
        df["newbuild_profit_contracted_bn"], df["newbuild_capital_contracted_bn"] = 2.0, 2.0
        df["newbuild_profit_merchant_bn"], df["newbuild_capital_merchant_bn"] = 1.0 * gas, 1.25
    return df


def _pv(v, rate=M.SOCIAL_DISCOUNT_RATE):
    return present_value({y: v for y in YEARS}, rate, 2025)


def test_consumer_costs_add_up_to_the_retail_price():
    c = M.consumer_costs(_annual())
    parts = c[["bill_wholesale_gbp", "bill_policy_gbp", "bill_bsuos_gbp", "bill_fixed_gbp"]].sum(axis=1)
    assert np.allclose(parts, 200.0 * M.HOUSEHOLD_MWH) and np.allclose(c.bill_gbp, 200.0 * M.HOUSEHOLD_MWH)
    assert np.allclose(c.bill_fixed_gbp, (200 - 85 - 20 - 5) * M.HOUSEHOLD_MWH)
    # consumers pay the demand-weighted wholesale price, the support, BSUoS and the fixed charges
    assert np.allclose(c.consumer_policy_bn, 6.0)
    assert np.allclose(c.consumer_cost_bn, 300.0 * (80 + 20 + 5 + 90) / 1e3 + 6.0 - 300.0 * 20 / 1e3)
    # without the recorded wholesale part, the demand-weighted price stands in for it
    c0 = M.consumer_costs(_annual(recorded=False))
    assert np.allclose(c0.bill_wholesale_gbp, 80.0 * M.HOUSEHOLD_MWH)
    assert np.allclose(c0.bill_gbp, c.bill_gbp)


def test_run_metrics_on_a_synthetic_run():
    t = M.run_metrics(_annual())
    assert len(t) == 1
    r = t.iloc[0]
    assert (r.first_year, r.last_year) == (2025, 2050)
    assert np.isclose(r.syscost_pv_bn, _pv(30.0))
    assert np.isclose(r.support_pv_bn, _pv(6.0)) and np.isclose(r.support_cfd_pv_bn, _pv(4.0))
    assert np.isclose(r.consumer_policy_pv_bn, r.support_pv_bn)
    assert np.isclose(r.consumer_price_gbp_mwh, 1e3 * r.consumer_cost_pv_bn / _pv(300.0))
    assert np.isclose(r.support_share_of_consumer_cost, r.support_pv_bn / r.consumer_cost_pv_bn)
    assert np.isclose(r.bill_mean_gbp, 540.0) and np.isclose(r.bill_2030_gbp, 540.0)
    assert np.isclose(r.emissions_cum_mt, 40.0 * len(YEARS) / 2) and r.emissions_2050_mt == 0.0
    assert np.isclose(r.intensity_2030_g_kwh, 150 * (1 - 5 / 25))
    assert r.unserved_cum_gwh == 6.0 and r.lole_max_h == 4 and r.years_over_lole_standard == 1
    assert np.isclose(r.lole_mean_h, 6 / len(YEARS)) and np.isclose(r.reserve_short_cum_gwh, len(YEARS))
    assert np.isclose(r.cfd_output_share, 120 / 300) and np.isclose(r.supported_output_share, 150 / 300)
    assert np.isclose(r.return_cover_contracted, 1.0) and np.isclose(r.return_cover_merchant, 0.8)
    assert np.isclose(r.investor_profit_pv_bn, _pv(10.0))
    # one seed: no spread
    assert np.isnan(r.consumer_cost_seed_sd_bn) and np.isnan(r.consumer_risk_share)
    assert "gap_total_bn" not in t                     # no planner run given


def test_seed_spread_and_who_carries_the_risk():
    # run "a": the gas draw moves the wholesale price and the merchant profit; run "b" has one seed
    a = pd.concat([_annual("a", s, g) for s, g in ((1, 0.8), (2, 1.0), (3, 1.2))] + [_annual("b", 1)])
    t = M.run_metrics(a)
    ta = t[t.run == "a"]
    assert np.allclose(ta.consumer_wholesale_pv_bn, [_pv(300 * 80 * g / 1e3) for g in (0.8, 1.0, 1.2)])
    sd_c = ta.consumer_cost_pv_bn.std(ddof=1)
    sd_i = ta.investor_profit_pv_bn.std(ddof=1)
    assert sd_c > 0 and sd_i > 0
    assert np.allclose(ta.consumer_cost_seed_sd_bn, sd_c) and np.allclose(ta.investor_profit_seed_sd_bn, sd_i)
    assert np.allclose(ta.consumer_risk_share, sd_c / (sd_c + sd_i))
    assert np.allclose(ta.return_cover_merchant_seed_sd, ta.return_cover_merchant.std(ddof=1))
    assert np.allclose(ta.return_cover_contracted_seed_sd, 0.0)    # contracted returns do not move
    assert t[t.run == "b"].consumer_risk_share.isna().all()
    s = M.summarise_metrics(t)
    assert list(s.index) == ["a", "b"] and np.isclose(s.loc["a", "consumer_risk_share"], sd_c / (sd_c + sd_i))


def test_gap_columns_and_emissions_against_the_planner():
    a = pd.concat([_annual("a", 1), _annual("a", 2)])
    rows = []
    for seed in (1, 2):
        for y in range(2025, 2051, 5):
            for kind, tot, em in (("planner", 20.0, 10.0), ("agents_eval", 22.0, 9.0),
                                  ("agents_realised", 25.0, 12.0)):
                rows.append(dict(run="a", seed=seed, year=y, kind=kind, total=tot, emissions_mt=em))
    costs = pd.DataFrame(rows)
    t = M.run_metrics(a, costs)
    g = summarise(costs).set_index(["run", "seed"])
    for _, r in t.iterrows():
        for k in ("pv_planner_bn", "gap_total_bn", "gap_investment_bn", "gap_operation_bn", "gap_total_pct"):
            assert np.isclose(r[k], g.loc[(r.run, r.seed), k])
        assert np.isclose(r.emissions_planner_period_mt, 10.0 * 6 * 5)
        assert np.isclose(r.emissions_vs_planner_mt, 2.0 * 6 * 5)


def test_older_results_without_the_new_columns():
    t = M.run_metrics(_annual(recorded=False).drop(columns=["reserve_short_gwh"]))
    r = t.iloc[0]
    for k in ("cfd_output_share", "return_cover_merchant", "investor_profit_pv_bn", "reserve_short_cum_gwh"):
        assert np.isnan(r[k])
    assert np.isfinite(r.consumer_cost_pv_bn) and np.isfinite(r.support_pv_bn)
    # the firm panel stands in for investors' profit
    firms = pd.DataFrame([dict(run="a", seed=1, year=y, firm=f, profit_gbp=4e9) for y in YEARS for f in "xy"])
    r = M.run_metrics(_annual(recorded=False), firms=firms).iloc[0]
    assert np.isclose(r.investor_profit_pv_bn, _pv(8.0))


def test_metrics_table_from_run_many(monkeypatch):
    import ukabm.gap as gap

    def fake(args):
        scenario, seed, ideal, label, overrides, kw = args
        if seed == 9:
            return {"failed": (label, seed, "boom")}
        a = _annual(label, seed)
        c = pd.DataFrame([dict(run=label, seed=seed, year=y, kind=k, total=20.0, emissions_mt=5.0)
                          for y in (2025, 2030) for k in gap.KINDS])
        return {"costs": c, "capacity": pd.DataFrame(), "annual": a}

    monkeypatch.setattr(gap, "_task", fake)
    out = gap.run_many([("baseline", 1, [], "x"), ("baseline", 2, [], "x"), ("baseline", 9, [], "x")])
    m = out["metrics"]
    assert list(m.seed) == [1, 2] and set(m.run) == {"x"} and np.allclose(m.gap_total_bn, 0.0)
    assert out["failed"] == [("x", 9, "boom")]
    assert M.metrics_table({"annual": pd.DataFrame()}).empty


def test_from_csv_round_trip(tmp_path):
    a = pd.concat([_annual("a", 1), _annual("a", 2, 1.1)])
    a.to_csv(tmp_path / "x_annual.csv", index=False)
    t = M.from_csv(tmp_path / "x")
    assert len(t) == 2 and "gap_total_bn" not in t
    pd.testing.assert_frame_equal(t, M.run_metrics(a), check_dtype=False)


@pytest.fixture(scope="module")
def short_run():
    from ukabm import GBMarketModel, get_scenario
    m = GBMarketModel(get_scenario("baseline"), seed=1, end=2026, network_every=0)
    return m, m.run()


@pytest.mark.slow
def test_model_records_what_the_metrics_need(short_run):
    m, r = short_run
    for c in ("retail_wholesale_gbp_mwh", "gen_cfd_twh", "gen_ro_twh", "firm_profit_bn",
              "newbuild_profit_contracted_bn", "newbuild_capital_merchant_bn"):
        assert c in r and r[c].notna().all()
    # investors' profit is the firm panel's
    fp = m.firm_panel().groupby("year").profit_gbp.sum() / 1e9
    assert np.allclose(r.firm_profit_bn, fp.loc[r.index])
    # supported output is part of GB generation; the legacy CfD and RO fleets produce
    dom = r.gen_total - r.gen_imports
    assert ((r.gen_cfd_twh + r.gen_ro_twh) <= dom + 1e-9).all() and (r.gen_cfd_twh > 0).all() and (r.gen_ro_twh > 0).all()
    # the retail price splits into its parts with a fixed remainder (network excl. BSUoS + supplier)
    fixed = r.elec_retail - r.retail_wholesale_gbp_mwh - r.levy_gbp_mwh - r.bsuos_gbp_mwh
    assert np.allclose(fixed, fixed.iloc[0]) and fixed.iloc[0] > 0
    t = M.model_metrics(m, "baseline")
    assert len(t) == 1 and t.seed.iloc[0] == 1 and t.run.iloc[0] == "baseline"
    assert np.isclose(t.investor_profit_pv_bn.iloc[0], present_value(fp.to_dict(), M.SOCIAL_DISCOUNT_RATE, 2025))
