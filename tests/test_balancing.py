"""Forecast error, NESO balancing and imbalance settlement (README roadmap item 58)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel, decisions
from ukabm.balancing import balance, forecast_errors
from ukabm.config import FORECAST_ERROR, IMPLICIT_IC_MARKETS, INTRADAY_ONLY_IC_MARKETS
from ukabm.market import Block

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def test_balance_takes_cheapest_offers_when_short_and_highest_bids_when_long():
    imb = np.array([0.0, 150.0, -150.0, 500.0])
    offers = [Block(0, 50.0, 100.0), Block(1, 80.0, 100.0)]
    bids = [Block(0, 40.0, 100.0), Block(1, -20.0, 100.0)]
    price, up, down, left = balance(imb, offers, bids, cap=6000.0)
    assert price[1] == 80.0 and np.allclose(up[1], [100, 50])        # the marginal offer sets the price
    assert price[2] == -20.0 and np.allclose(down[2], [100, 50])     # highest bid first; marginal bid
    assert price[3] == 6000.0 and left[3] == pytest.approx(300.0)    # flexibility exhausted
    assert np.allclose(up[0], 0) and np.allclose(down[0], 0)


def test_forecast_errors_have_the_set_size_and_persistence():
    rng = np.random.default_rng(0)
    solar = np.tile(np.r_[np.zeros(6), np.ones(12), np.zeros(6)], 365)
    fe = forecast_errors(8760, rng, solar, FORECAST_ERROR)
    assert fe["demand"].std() == pytest.approx(FORECAST_ERROR["demand_sd_mw"], rel=0.2)
    assert fe["wind"].std() == pytest.approx(FORECAST_ERROR["wind_sd_cf"], rel=0.2)
    assert np.corrcoef(fe["wind"][:-1], fe["wind"][1:])[0, 1] == pytest.approx(FORECAST_ERROR["autocorrelation"], abs=0.05)
    assert (fe["solar"][solar == 0] == 0).all()


@pytest.fixture(scope="module")
def year2025(default_market_2025):
    return default_market_2025


def test_real_time_balances_and_settles_imbalances(year2025):
    m, plants, res = year2025
    bal = res["balancing"]
    # a few GWh a year cannot be balanced once storage is held to energy-neutral days (counted unserved)
    assert bal is not None and bal["unserved"].sum() < 1e4
    # wind and solar pay or receive the imbalance price on output minus their day-ahead position
    vre = [p for p in plants if p.tech in ("wind_onshore", "wind_offshore", "solar")]
    assert all(p.pid in bal["vre_imbalance"] for p in vre)
    # the forecast market an investor sees has no forecast error and no balancing stage
    exp = m.run_market(2025, plants, expected=True)
    assert exp["balancing"] is None
    off = GBMarketModel({"balancing": False}, end=2025, network_every=0)
    assert np.allclose(exp["price"], off.run_market(2025, off.active(2025))["price"])


def test_storage_earns_in_balancing(year2025):
    m, plants, res = year2025
    st = m.settle(2025, plants, res)
    assert m.bm_net_battery > 0          # buys low and sells high against the day's value


class ShortPositions(decisions.ExpectationBids):
    """Wind and solar owners who sell 20 % below their forecast day-ahead."""
    name = "short_positions"

    def da_position(self, obs):
        return {"bias": -0.2}


decisions.register("short_positions", ShortPositions)


def test_a_firms_day_ahead_position_is_its_decision(year2025):
    _, _, res = year2025
    m = GBMarketModel({"decision_logic": "short_positions"}, end=2025, network_every=0)
    pl = m.active(2025)
    r2 = m.run_market(2025, pl)
    # selling less day-ahead leaves wind and solar to sell the rest intraday (they trade out the
    # deviation); with intraday trading the real-time imbalance hardly changes
    vol = lambda r: sum(v[0] for v in r["balancing"]["intraday"]["vre_imbalance"].values())
    assert vol(r2) > vol(res) and vol(r2) > 0


# ------------------------------------------------- explicit interconnector allocation (README item 61)
def test_explicit_links_follow_trader_nominations(year2025):
    m, plants, res = year2025
    nom = res["ic_nominations"]
    assert nom and not ((set(IMPLICIT_IC_MARKETS) | set(INTRADAY_ONLY_IC_MARKETS)) & set(nom))   # coupled links are not nominated
    for name, (f_imp, f_exp) in nom.items():
        assert not ((f_imp > 0) & (f_exp > 0)).any()          # one direction per hour
    # the nominated volumes flow whatever the day-ahead price turns out to be
    k = {b.key: j for j, b in enumerate(res["blocks"])}
    names = sorted(m.data.interconnector_mw_by_market(2025))
    for i, name in enumerate(names):
        if name in nom:
            assert np.allclose(res["disp"][:, k[-1 - i]], nom[name][0])


def test_capacity_holders_nominate_partial_flows():
    """With several capacity holders on an explicit link (scenario ic_dispersion "holders"), the nominated flow is
    partial in many hours, as on the real GB links (Elexon FUELHH 2025: BE, NL, DK at 10-90 % of capacity in 30-60 %
    of hours); one holder with the common forecast nominates the full capacity or nothing in most hours."""
    def partial_share(sc):
        m = GBMarketModel(sc, end=2025, network_every=0)
        res = m.run_market(2025, m.active(2025), record=False)
        caps = m.data.interconnector_mw_by_market(2025)
        out = []
        for name, (f_imp, f_exp) in res["ic_nominations"].items():
            u = np.abs(f_imp - f_exp) / caps[name]
            out.append(((u > 0.1) & (u < 0.85)).mean())
        return float(np.mean(out))
    many, one = partial_share({}), partial_share({"ic_dispersion": "off"})
    assert many > 0.25 and many > 2 * one


class Timid(decisions.ExpectationBids):
    """An interconnector trader that only trades very large forecast spreads."""
    name = "timid"

    def ic_nomination(self, obs):
        return {"threshold": 200.0, "share": 0.5}


decisions.register("timid", Timid)


@pytest.mark.slow
def test_traders_decide_and_coupling_is_a_scenario():
    def flows(sc):
        m = GBMarketModel(sc, end=2025, network_every=0)
        return m.run_market(2025, m.active(2025))
    timid = flows({"trader_logic": "timid"})
    rules = flows({})
    vol = lambda r: sum(float(a.sum() + b.sum()) for a, b in r["ic_nominations"].values())
    assert vol(timid) < 0.2 * vol(rules)
    coupled = flows({"interconnector_allocation": "coupled"})
    assert coupled["ic_nominations"] is None


def test_bsuos_recovers_neso_costs_in_the_retail_price():
    m = GBMarketModel(end=2025, network_every=0)
    plants = m.active(2025)
    res = m.run_market(2025, plants)
    res["ancillary"] = m.ancillary_market(2025, plants, res)
    st = m.settle(2025, plants, res)
    cost = m.bsuos(res, st, 0.5)
    # the parts: constraint cost, stability and reserve payments, net balancing spend
    parts = (0.5e9 + st["stability_cost"] + sum(res["ancillary"]["revenue"].values()) + st["bm_paid"]
             + st["imbalance_paid"] + res["balancing"]["ic_bm_pay"]
             - float((res["balancing"]["price_imbalance"] * res["balancing"]["demand_dev"]).sum()))
    assert cost == pytest.approx(parts)
    assert cost > 0.5e9
    from ukabm.config import RETAIL_NETWORK_EXCL_BSUOS
    assert RETAIL_NETWORK_EXCL_BSUOS == 58.0       # GBP 70 network less the assumed 2025 BSUoS of 12


def test_evaluator_commits_on_the_forecast_then_dispatches_the_actual():
    from ukabm.planner import evaluate
    hours = np.arange(24 * 7)
    # one model, so everything but the commitment basis is the same (the neighbours' import curves depend on
    # whether interconnector holders re-trade intraday, which a model without balancing does not)
    m = GBMarketModel(end=2025, network_every=0)
    load = m.demand(2025)[0][: m.H]
    e2 = evaluate(m, 2025, m.active(2025), load, hours=hours)
    m.balancing_on = False                      # commit on the actual
    e1 = evaluate(m, 2025, m.active(2025), load, hours=hours)
    m.balancing_on = True
    total = lambda e: sum(e["costs"].values())
    # committing on a forecast cannot be materially cheaper than on the actual. Not exactly: the real-time stage
    # starts OCGTs without a start cost (planner._evaluate_stage, "OCGT is fast"), worth about 0.02 % in 2025
    assert total(e2) >= total(e1) * (1 - 1e-3)


# ------------------------------------------------------------------- intraday (README item 58)
class NoIntraday(decisions.ExpectationBids):
    """Wind and solar owners who trade nothing intraday."""
    name = "no_intraday"

    def intraday_policy(self, obs):
        return {"trade_share": 0.0, "offer_markup": 0.0, "bid_discount": 0.0}


decisions.register("no_intraday", NoIntraday)


def test_intraday_trading_shrinks_what_neso_balances(year2025):
    _, _, res = year2025
    idr = res["balancing"]["intraday"]
    assert idr["uniform"] and len(idr["vre_imbalance"]) > 0
    m = GBMarketModel({"decision_logic": "no_intraday"}, end=2025, network_every=0)
    r2 = m.run_market(2025, m.active(2025))
    sd = lambda r: float(np.std(r["balancing"]["imbalance"]))
    assert sd(res) < sd(r2)                          # firms' intraday trades leave NESO less to do


def test_ramp_limited_paths_meet_the_link_limits():
    """Interconnector ramp limits (config.IC_RAMP_MW_PER_H; NSL access rules Rule 3.6; the Irish links' 5 MW/min each
    within the all-island limit): the limited path changes by at most the limit and leaves a feasible path unchanged."""
    from ukabm.model import ic_ramp_limit, ramp_limited
    rng = np.random.default_rng(0)
    x = rng.choice([-1260.0, 0.0, 1260.0], 500)
    y = ramp_limited(x, 450.0)
    assert np.abs(np.diff(y)).max() <= 450.0 + 1e-9
    smooth = np.cumsum(rng.uniform(-100, 100, 200))
    assert np.allclose(ramp_limited(smooth, 450.0), smooth)
    assert ic_ramp_limit("NO2", 2025) == 450.0 and ic_ramp_limit("NO2", 2027) == 500.0
    assert ic_ramp_limit("SEM", 2023) == 600.0 and ic_ramp_limit("SEM", 2025) == 900.0
    assert ic_ramp_limit("FR", 2025) is None
