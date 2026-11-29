"""The agents' reserve and response market (README roadmap item 56)."""
import logging
import warnings

import numpy as np
import pandas as pd
import pytest

from ukabm import GBMarketModel
from ukabm.config import RESERVE, holding_cost
from ukabm.market import Block, clear_holding
from ukabm.planner import _add_reserve, _holding_cost

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def test_holding_auction_merit_order_pro_rata_and_shortfall():
    req = np.array([0.0, 50.0, 150.0, 400.0])
    offers = [Block(1, 3.0, 100.0), Block(2, 3.0, 100.0), Block(3, 5.0, 100.0)]
    price, held, short = clear_holding(req, offers, shortfall_price=1000.0)
    assert price[0] == 0.0 and held[0].sum() == 0.0                       # nothing required
    assert price[1] == 3.0 and np.allclose(held[1], [25, 25, 0])          # equal offers share pro rata
    assert price[2] == 3.0 and np.allclose(held[2], [75, 75, 0])
    assert price[3] == 1000.0 and np.allclose(held[3], [100, 100, 100])   # all held, the rest short
    assert np.allclose(short, [0, 0, 0, 100])
    # the dearer offer sets the price once the cheap headroom is used
    p, h, _ = clear_holding(np.array([250.0]), offers, 1000.0)
    assert p[0] == 5.0 and np.allclose(h[0], [100, 100, 50])


def test_holding_cost_lookup():
    assert holding_cost(RESERVE, "battery") == RESERVE["holding_cost"]["battery"]
    assert holding_cost(RESERVE, "ccgt") == RESERVE["holding_cost"]["default"]


@pytest.fixture(scope="module")
def year2025():
    m = GBMarketModel(end=2025, network_every=0)
    m.run()
    return m


def test_competitive_market_pays_holding_cost_only(year2025):
    m = year2025
    r = pd.DataFrame(m.records).set_index("year").loc[2025]
    hc = RESERVE["holding_cost"]
    # the storage fleet is far larger than the 1.8 GW requirement: no shortfall, price = holding cost
    assert r.reserve_short_gwh == pytest.approx(0.0, abs=1e-6)
    assert r.response_price_mean == pytest.approx(hc["battery"])
    # almost no rent: only in the few hours where thermal plant (dearer) sets the reserve price
    assert r.ancillary_holding_cost_bn <= r.ancillary_payments_bn <= 1.01 * r.ancillary_holding_cost_bn
    assert 0 <= m.ancillary_net_battery <= 0.01 * r.ancillary_payments_bn * 1e9
    held_storage = r.ancillary_held_battery_gw + r.ancillary_held_pumped_hydro_gw
    assert held_storage >= RESERVE["response_mw"] / 1e3 - 1e-9                       # response always held
    # the holding cost is part of the realised system cost, as in the evaluator
    assert r.syscost_fuel_bn > r.ancillary_holding_cost_bn > 0


def test_response_capacity_does_not_arbitrage():
    m = GBMarketModel(end=2025, network_every=0)
    plants = m.active(2025)
    held = m.response_held(plants)
    assert sum(held.values()) == pytest.approx(RESERVE["response_mw"])
    res = m.run_market(2025, plants)
    for tech, net in res["storage"].items():
        mw = sum(p.mw for p in plants if p.tech == tech)
        assert net.max() <= mw - held.get(tech, 0.0) + 1e-6       # discharge within the capacity left
    # the fixed-pot scenario holds nothing back
    pot = GBMarketModel({"ancillary": "pot"}, end=2025, network_every=0)
    assert pot.response_held(pot.active(2025)) == {}


def test_scarce_response_is_priced_costed_and_signals_investment():
    m = GBMarketModel({"reserve": {"response_mw": 20000.0}}, end=2025, network_every=0)
    plants = m.active(2025)
    res = m.run_market(2025, plants)
    anc = m.ancillary_market(2025, plants, res)
    s = m.reserve_settings()
    storage = sum(p.mw for p in plants if p.tech in s["storage"])
    assert storage < 20000.0
    assert np.allclose(anc["price_response"], s["shortfall_cost"])      # short every hour
    assert anc["short_response"].mean() == pytest.approx(20000.0 - storage)
    res["ancillary"] = anc
    c = m.system_cost(2025, plants, res)
    assert c["unserved"] >= anc["short_mwh"] * s["shortfall_cost"]
    # batteries earn a margin above their holding cost, which firms expect for new batteries
    net = sum(anc["revenue"][p.pid] - anc["cost"][p.pid] for p in plants if p.tech == "battery")
    assert net > 0
    before = m.battery_services_per_mw(plants)
    m.ancillary_net_battery = net
    assert m.battery_services_per_mw(plants) > before


def test_optimum_pays_the_holding_cost():
    import pypsa
    n = pypsa.Network()
    n.set_snapshots(pd.RangeIndex(4))
    n.add("Bus", "b")
    n.add("Load", "l", bus="b", p_set=50.0)
    n.add("Generator", "shed", bus="b", p_nom=1e4, marginal_cost=6000.0)
    n.add("Generator", "ccgt", bus="b", carrier="ccgt", p_nom=100.0, marginal_cost=50.0)
    n.add("Generator", "wind", bus="b", carrier="wind_onshore", p_nom=100.0, p_max_pu=0.5, marginal_cost=0.0)
    n.add("StorageUnit", "bat", bus="b", carrier="battery", p_nom=10.0, max_hours=2.0, cyclic_state_of_charge=True)
    s = dict(RESERVE, response_mw=3.0, vre_share=0.1, forecast_z=0.0,   # the output-share rule
             holding_cost={"battery": 3.0, "default": 4.0})
    status, _ = n.optimize(solver_name="highs", solver_options={"output_flag": False},
                           extra_functionality=lambda n_, _s: _add_reserve(n_, s))
    assert status == "ok"
    # 3 MW of response on the battery, 5 MW of reserve (10 % of 50 MW of wind) on the cheaper battery
    cost = _holding_cost(n, s, 1.0)
    assert cost == pytest.approx(4 * (3.0 * 3.0 + 5.0 * 3.0), rel=1e-6)
    assert n.objective == pytest.approx(cost, rel=1e-6)     # wind serves the load at zero cost
