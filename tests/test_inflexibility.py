"""Plant inflexibility, start costs and system inertia (README roadmap item 57)."""
import logging
import warnings

import numpy as np
import pandas as pd
import pytest

from ukabm import GBMarketModel
from ukabm.config import INERTIA, INFLEXIBILITY, inertia_level
from ukabm.market import commitment_tranches

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def _two_days(night_price):
    """A 100 MW block (offer 80) that ran 07-22 on two days at 60-100 MW; the price at night is given."""
    H = 48
    disp = np.zeros(H)
    for d in (0, 24):
        disp[d + 7:d + 23] = 60.0
        disp[d + 12] = 100.0
    price = np.where(disp > 0, 90.0, night_price)
    return disp, price


def test_short_gap_is_bridged_at_minimum_stable_output():
    disp, price = _two_days(night_price=75.0)          # loss 0.5 x 5 x 8 h = 20 per MW < start cost 50
    tr, starts, online = commitment_tranches(80.0, 100.0, disp, price, min_stable=0.5, start_cost=50.0)
    ms_price, ms_avail = tr[0]
    assert np.allclose(online[7:23 + 24], 100.0)        # on through the night at the committed MW
    gap = slice(23, 31)
    assert np.allclose(ms_avail[gap], 50.0)
    assert np.allclose(ms_price[gap], 80.0 - 50.0 / (0.5 * 8))   # stays on down to offer - start / (ms x L)
    assert starts == pytest.approx(100.0)                # one start at hour 7 of day 1, none after the night
    assert np.allclose(ms_price[12], 80.0 - 50.0 / 0.5)   # inside a run: guards a one-hour dip


def test_long_gap_shuts_down_and_restart_is_costed():
    disp, price = _two_days(night_price=20.0)          # loss 0.5 x 60 x 8 h = 240 per MW > start cost 50
    tr, starts, online = commitment_tranches(80.0, 100.0, disp, price, min_stable=0.5, start_cost=50.0)
    assert np.allclose(online[23:31], 0.0)
    assert starts == pytest.approx(200.0)               # started on day 1 and again on day 2
    up_price, up_avail = tr[-1]
    assert np.allclose(up_avail[23:31], 100.0)          # all of it uncommitted overnight
    assert np.allclose(up_price[23:31], 80.0 + 50.0 / 4)   # a start recovered over min_run hours
    assert np.allclose(up_price[7:23], 80.0 + 50.0 / 16)   # ... or over the 16-hour run


def test_tranches_add_up_to_availability():
    rng = np.random.default_rng(1)
    disp = np.where(rng.random(240) > 0.5, rng.uniform(0, 80, 240), 0.0)
    price = rng.uniform(0, 150, 240)
    tr, _, online = commitment_tranches(70.0, 90.0, disp, price, 0.45, 50.0)
    total = sum(a for _, a in tr)
    assert np.allclose(total, 90.0)
    assert (online <= 90.0 + 1e-9).all()


@pytest.fixture(scope="module")
def market2025():
    m = GBMarketModel(end=2025, network_every=0)
    plants = m.active(2025)
    return m, plants, m.run_market(2025, plants)


def test_inertia_forces_synchronous_plant_on(market2025):
    m, plants, res = market2025
    forced = res["forced_online"]
    assert forced, "some plant is kept on for inertia in 2025"
    tot = sum(forced.values())
    hs, pf = INERTIA["h_s"], INERTIA["power_factor"]
    req = inertia_level(INERTIA["requirement_gva_s"], 2025) * 1e3
    assert (tot * min(hs[t] for t in INERTIA["committable"]) / pf <= req + 1e-6).all()   # never more than needed
    assert {next(p.tech for p in plants if p.pid == k) for k in forced} <= set(INERTIA["committable"])


def test_forced_plant_is_made_whole_and_starts_are_costed(market2025):
    m, plants, res = market2025
    st = m.settle(2025, plants, res)
    # NESO keeps plant on: made whole at minimum output (neso_actions "day_ahead") or constrained on and paid as an
    # accepted offer in the Balancing Mechanism (default "balancing")
    bal = res.get("balancing") or {}
    assert st["stability_cost"] > 0 or bal.get("forced_pay", 0.0) > 0 or not res["forced_online"]
    c = m.system_cost(2025, plants, res)
    off = GBMarketModel({"inflexibility": False}, end=2025, network_every=0)
    res0 = off.run_market(2025, off.active(2025))
    assert res0["starts_mw"] == {} and res0["forced_online"] == {}
    starts = sum(m.start_cost(next(p.tech for p in plants if p.pid == k)) * v for k, v in res["starts_mw"].items())
    assert starts > 0
    assert c["fuel"] >= starts


def test_negative_prices_appear_with_inflexibility(market2025):
    _, _, res = market2025
    off = GBMarketModel({"inflexibility": False}, end=2025, network_every=0)
    p0 = off.run_market(2025, off.active(2025))["price"]
    assert (res["price"] < 0).sum() > (p0 < 0).sum()


def test_evaluator_commits_plant_for_inertia():
    from ukabm.planner import evaluate
    m = GBMarketModel(end=2025, network_every=0)
    hours = np.arange(24 * 7)
    load = m.demand(2025)[0][: m.H]
    on = evaluate(m, 2025, m.active(2025), load, hours=hours)
    off_model = GBMarketModel({"inflexibility": False}, end=2025, network_every=0)
    off = evaluate(off_model, 2025, off_model.active(2025), load, hours=hours)
    total = lambda e: sum(e["costs"].values())
    assert total(on) >= total(off)                   # minimum output, starts and inertia cost something
    assert on["costs"]["fuel"] > off["costs"]["fuel"]


# --------------------------------------------------------------- agents decide (README items 56-57)
from ukabm import decisions as _decisions   # noqa: E402


class NeverBridge(_decisions.ExpectationBids):
    """Shuts down at every gap and bids minimum stable output at cost."""
    name = "never_bridge"

    def commitment_policy(self, obs):
        return {"bridge_factor": 0.0, "min_stable_discount": 0.0}


class MarkupReserve(_decisions.ExpectationBids):
    """Offers reserve at twice its holding cost."""
    name = "markup_reserve"

    def reserve_offer(self, obs):
        return 2.0 * obs.holding_cost


_decisions.register("never_bridge", NeverBridge)
_decisions.register("markup_reserve", MarkupReserve)


@pytest.mark.slow
def test_firms_commitment_policy_changes_starts_and_prices():
    rules = GBMarketModel(end=2025, network_every=0)
    res_r = rules.run_market(2025, rules.active(2025))
    other = GBMarketModel({"decision_logic": "never_bridge"}, end=2025, network_every=0)
    res_o = other.run_market(2025, other.active(2025))
    assert sum(res_o["starts_mw"].values()) > sum(res_r["starts_mw"].values())   # more restarts
    assert (res_o["price"] < 0).sum() <= (res_r["price"] < 0).sum()              # no below-cost bids


@pytest.mark.slow
def test_reserve_offers_are_the_firms_and_holding_cost_stays_the_resource_cost():
    rules = GBMarketModel(end=2025, network_every=0)
    pl = rules.active(2025)
    a_r = rules.ancillary_market(2025, pl, rules.run_market(2025, pl))
    mk = GBMarketModel({"decision_logic": "markup_reserve"}, end=2025, network_every=0)
    pl2 = mk.active(2025)
    a_m = mk.ancillary_market(2025, pl2, mk.run_market(2025, pl2))
    assert a_m["price_response"].mean() == pytest.approx(2 * a_r["price_response"].mean())
    assert sum(a_m["revenue"].values()) > 1.5 * sum(a_r["revenue"].values())
    assert sum(a_m["cost"].values()) == pytest.approx(sum(a_r["cost"].values()), rel=0.05)


def test_neso_sets_the_requirements_both_sides_read():
    m = GBMarketModel(end=2025, network_every=0)
    req, contracted = m.operator.inertia_requirement(2025)
    assert req == pytest.approx(inertia_level(INERTIA["requirement_gva_s"], 2025) * 1e3)

    class Relaxed(type(m.operator)):
        def inertia_requirement(self, year):
            return 0.0, 0.0
    m.operator.__class__ = Relaxed
    res = m.run_market(2025, m.active(2025))
    assert res["forced_online"] == {}                 # nothing kept on when NESO requires no inertia
    assert m.reserve_settings(2025) == m.operator.reserve_requirement(2025)
