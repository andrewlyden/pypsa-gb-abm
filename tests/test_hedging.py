"""Suppliers, the forward market and PPAs (README roadmap item 59)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel, decisions

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


@pytest.fixture(scope="module")
def model():
    m = GBMarketModel(end=2025, network_every=0)
    m.run()                                   # one year: last year's output exists for forward sales
    return m


def test_forward_market_clears_and_settles_zero_sum(model):
    m = model
    fwd = m.forward_trade(2025)
    assert fwd is not None and fwd["mw"] > 0
    book = m.forward_book[2026]
    assert sum(mw for _, mw, _ in book) == pytest.approx(0.0, abs=1e-6)       # bought = sold
    # more hedging demand than supply puts the forward above the expected price, and vice versa
    assert np.sign(fwd["price"] - fwd["expected"]) == np.sign(fwd["demand_mw"] - fwd["supply_mw"])
    pnl = m.settle_hedges(2026, np.full(m.H, 90.0))
    assert sum(pnl.values()) == pytest.approx(0.0, abs=1e-3)                  # transfers only
    names = {s.name for s in m.suppliers}
    assert all(k in names for k, v in pnl.items() if v * (90.0 - fwd["price"]) > 0)   # buyers gain when spot > F


def test_ppa_plant_earns_a_fixed_price_paid_by_its_supplier(model):
    m = model
    terms = m.ppa_terms(2025)
    assert terms is not None and terms[2] in {s.name for s in m.suppliers}
    g = m.gencos[0]
    p = m.sign_ppa(g, "wind_onshore", 50.0, 2025, np.full(m.H, 80.0), terms)
    assert p.route == "ppa" and p.ppa_price == pytest.approx(80.0 * (1 - terms[0]))
    year = p.online
    plants = [q for q in m.plants if q.active(year)]
    m.year = year
    res = m.run_market(year, plants)
    st = m.settle(year, plants, res)
    j = next(i for i, b in enumerate(res["blocks"]) if b.key == p.pid)
    q = res["disp"][:, j]
    flow = float(((p.ppa_price - res["price"]) * q).sum())
    assert st["ppa_flows"][terms[2]] == pytest.approx(-flow)


class HedgeNothing(decisions.ExpectationBids):
    name = "hedge_nothing"

    def hedge_policy(self, obs):
        return {"forward_share": 0.0, "ppa_share": 0.0, "ppa_discount": 0.5}


decisions.register("hedge_nothing", HedgeNothing)


def test_suppliers_decide():
    m = GBMarketModel({"supplier_logic": "hedge_nothing"}, end=2025, network_every=0)
    m.run()
    assert m.forward_trade(2025) is None          # no hedging demand, no forward trade
    assert m.ppa_terms(2025) is None


def test_ppa_plant_offers_below_zero_and_unsupported_wind_counts_as_route_to_market(model):
    """A pay-as-produced PPA pays the plant per MWh it generates, so it offers at minus the PPA price;
    wind and solar past its support sells through floating PPAs (route to market)."""
    m = model
    terms = m.ppa_terms(2025)
    g = m.gencos[0]
    p = m.sign_ppa(g, "solar", 20.0, 2025, np.full(m.H, 70.0), terms)
    offer = g.offer_price(p, 0.0, p.online)
    from ukabm.config import REGO_PRICE
    rego = REGO_PRICE[min(max(p.online, min(REGO_PRICE)), max(REGO_PRICE))]
    assert offer == pytest.approx(-p.ppa_price - rego)                 # plus the REGO it earns per MWh
    rec = m.records[-1]
    assert rec["vol_route_to_market_twh"] >= rec.get("vol_ppa_twh", 0.0)
