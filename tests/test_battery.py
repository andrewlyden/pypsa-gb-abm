import logging
import warnings
from types import SimpleNamespace

import numpy as np
import pytest

import ukabm.model as model_mod
from ukabm import GBMarketModel
from ukabm.config import BATTERY_ANCILLARY_POT, BATTERY_FLEET_FLOOR_MW, BATTERY_TRADING_PER_MW_VRE
from ukabm.market import Block, clear, merit_order

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def _fleet(batt_mw, vre_mw):
    return [SimpleNamespace(tech="battery", mw=batt_mw), SimpleNamespace(tech="wind_offshore", mw=vre_mw)]


def test_battery_services_saturate_with_fleet_and_grow_with_vre():
    # the fixed ancillary pot (scenario ancillary "pot"; the default is the reserve and response market)
    f = GBMarketModel({"ancillary": "pot"}, end=2025, network_every=0).battery_services_per_mw
    s10, s20 = f(_fleet(10e3, 50e3)), f(_fleet(20e3, 50e3))
    assert np.isclose(s10, 2 * s20)                         # pots shared: per-MW halves when fleet doubles
    assert f(_fleet(10e3, 100e3)) > s10                     # trading pot grows with wind + solar
    # no extrapolation above the 2025 level for fleets smaller than the 2025 fleet
    assert np.isclose(f(_fleet(1e3, 50e3)), f(_fleet(BATTERY_FLEET_FLOOR_MW, 50e3)))
    assert np.isclose(f(_fleet(1e3, 50e3), extra_mw=10e3), f(_fleet(11e3, 50e3)))
    assert np.isclose(s10, (BATTERY_ANCILLARY_POT + BATTERY_TRADING_PER_MW_VRE * 50e3) / 10e3)


def test_cm_battery_entry_expects_realised_services():
    # Batteries in one T-4 auction share the service pots, so each chunk's bid counts the battery MW
    # ranked ahead of it: the marginal accepted chunk expects the per-MW services the delivery-year
    # fleet actually shares, and bids rise along the battery supply curve.
    # The CM target from the margin formula: under the reliability standard (the default) the real 2025
    # fleet covers the 2029 target and no new build clears (see the xfail test below), so the battery
    # supply curve is exercised with the formula's larger target.
    m = GBMarketModel({"system_operator": "formula"}, end=2025, network_every=0)
    m.last_price = m.run_market(2025, m.active(2025))["price"]
    m.cm_auction(2025)
    last = m.cm_last
    assert last["battery_new_mw"] > 0
    realised = m.battery_services_per_mw(m.active(2029))
    assert np.isclose(last["battery_marginal_services"], realised, rtol=1e-9)
    curve = m._cm_battery_supply([(g, k) for g in m.gencos for k in range(4)],
                                 m.last_price, 2029)
    prices = [o[0] for o in curve]
    assert prices == sorted(prices)
    svc = [o[2][2] for o in curve]
    assert all(a >= b for a, b in zip(svc, svc[1:]))


def _auction_with_offers(m, year=2025):
    """Run the T-4 auction of *year* and return the offers it saw: (price, de-rated MW, who)."""
    seen = []
    bid = type(m.gencos[0]).cm_bid

    def spy(g, plant_or_tech, margin, new):
        out = bid(g, plant_or_tech, margin, new)
        seen.append((out, plant_or_tech, new))
        return out
    for g in m.gencos:
        g.cm_bid = spy.__get__(g)
    m.cm_auction(year)
    return seen


def test_cm_clears_where_supply_crosses_the_demand_curve():
    """Every existing plant that offers below the clearing price holds a full agreement, none that
    offers above it holds one, and the quantity bought is on the demand curve at the clearing price."""
    m = GBMarketModel(end=2025, network_every=0)
    m.last_price = m.run_market(2025, m.active(2025))["price"]
    offers = _auction_with_offers(m)
    last, log = m.cm_last, m.cm_log[-1]
    clearing, cap = last["clearing"], m.policy.cm_price_cap
    existing = [(pr, p) for pr, p, new in offers if not new]
    assert existing
    for pr, p in existing:
        if pr < clearing - 1e-6:
            assert np.isclose(p.cm_share(2029), 1.0)
        elif pr > clearing + 1e-6:
            assert p.cm_share(2029) == 0.0
        if p.cm_held(2029):
            assert np.isclose(p.cm_years[2029][0], clearing)       # pay-as-clear
    hi = log["target_mw"] + 1500
    bought_at = hi - clearing * 3000 / cap                         # MW the curve buys at the clearing price
    assert log["procured_mw"] <= bought_at + 1e-3
    if log["offered"] > hi:                                        # more offered than the curve's end
        assert log["procured_mw"] <= hi + 1e-3


def test_cm_agreements_are_kept_by_delivery_year():
    """A plant that wins the T-4 auctions of two successive years holds both agreements, and is paid
    the price of each in its own delivery year."""
    m = GBMarketModel(end=2026, network_every=0)
    m.last_price = m.run_market(2025, m.active(2025))["price"]
    m.cm_auction(2025)
    first = {p.pid: p.cm_years[2029] for p in m.plants if 2029 in p.cm_years}
    assert first
    m.cm_auction(2026)
    for p in m.plants:
        if p.pid in first:
            assert p.cm_years[2029] == first[p.pid]                # not overwritten by the next auction
            assert np.isclose(p.cm_payment_price(2029), first[p.pid][0] * first[p.pid][1])
    assert any(2030 in p.cm_years and p.pid in first for p in m.plants)


def test_cm_award_adds_shares_at_the_weighted_price():
    from ukabm.agents import Plant
    p = Plant(1, None, "ccgt", "Z1", 100.0, 2000, 2040)
    p.cm_award(2030, 20.0, 0.5)
    p.cm_award(2030, 60.0, 0.25)
    price, share = p.cm_years[2030]
    assert np.isclose(share, 0.75) and np.isclose(price, (20 * 0.5 + 60 * 0.25) / 0.75)
    assert np.isclose(p.cm_payment_price(2030), 20 * 0.5 + 60 * 0.25)
    assert p.cm_held(2030) and not p.cm_held(2031)


def test_support_that_has_ended_no_longer_keeps_a_plant_out_of_the_cm():
    from ukabm.agents import Plant
    p = Plant(1, None, "ccgt", "Z1", 100.0, 2013, 2040, support="ro", ro_end=2026)
    assert p.supported(2026) and not p.supported(2027)
    # a plant on the RO with a follow-on CfD moves to it when the certificates end
    p = Plant(1, None, "biomass", "Z1", 100.0, 2013, 2040, support="ro", ro_end=2026, strike=150.0, cfd_end=2030)
    assert [p.scheme(y) for y in (2026, 2027, 2030, 2031)] == ["ro", "cfd", "cfd", None]


def test_merchant_options_leave_out_technologies_without_build_room():
    """A firm whose best technology has reached its build-rate limit for the online year takes its
    next-best option instead of building nothing."""
    from ukabm.config import TECHS
    m = GBMarketModel({"build_limits": {"wind_onshore": 0}}, end=2025, network_every=0)
    g = next(g for g in m.gencos if "wind_onshore" in g.tech_preference)
    obs = m.observation(g, "merchant_investment")
    assert "wind_onshore" not in obs.options
    assert all(m.build_room(t, 2025 + TECHS[t].lead_time) >= TECHS[t].chunk_mw for t in obs.options)


@pytest.mark.slow
def test_biomass_output_is_limited_under_the_follow_on_cfd():
    """2027-2030: the conversions are outside the Capacity Market and run about a quarter of the year."""
    from ukabm.config import CFD_MAX_LOAD_FACTOR
    m = GBMarketModel(end=2025, network_every=0)
    bio = [p for p in m.plants if p.tech == "biomass"]
    ro = [p for p in bio if p.support == "ro"]
    # Drax's ROC-capped unit (scripts/build_fleet.cap_roc_units) is merchant until the 2027 dispatchable CfD
    assert ro and all(p.scheme(2026) == "ro" for p in ro)
    assert all(p.scheme(2028) == "cfd" and p.scheme(2031) is None for p in bio)
    out = {}
    for y, group in ((2026, ro), (2028, bio)):
        plants = m.active(y)
        res = m.run_market(y, plants, record=False)
        cols = [j for j, b in enumerate(res["blocks"]) if b.key in {p.pid for p in group}]
        out[y] = res["disp"][:, cols].sum() / (sum(p.mw for p in group) * m.H)
    assert out[2026] > 0.5                                           # on certificates: runs most of the year
    assert out[2028] < CFD_MAX_LOAD_FACTOR["biomass"] + 0.1          # under the limit, about


def test_clear_with_reused_merit_order_is_identical():
    rng = np.random.default_rng(0)
    blocks = [Block(i, rng.uniform(0, 100, 48), rng.uniform(50, 500)) for i in range(1, 30)]
    d = rng.uniform(1000, 6000, 48)
    curve = merit_order(blocks, 48)
    for a, b in zip(clear(d, blocks), clear(d, blocks, curve=curve)):
        np.testing.assert_array_equal(a, b)
    p2, _, _ = clear(d * 0.9, blocks, curve=curve)
    np.testing.assert_array_equal(p2, clear(d * 0.9, blocks)[0])


@pytest.mark.slow
def test_storage_tranches_keep_fleet_arbitrage_positive(monkeypatch):
    def battery_arbitrage(tranches):
        monkeypatch.setitem(model_mod.STORAGE_TRANCHES, "battery", tranches)
        m = GBMarketModel(end=2025, network_every=0)
        plants = m.active(2025)
        for p in plants:            # a large fleet makes the fleet's own price impact visible
            if p.tech == "battery":
                p.mw *= 3
        st = m.settle(2025, plants, m.run_market(2025, plants))
        return st["battery"]["arbitrage"]
    one, three = battery_arbitrage(1), battery_arbitrage(3)
    assert three > 0 and three > one


def test_2025_battery_revenue_stack_and_investment_signal():
    # Modo ME BESS GB 2-hour index: ~GBP 73k/MW/yr over the 12 months to April 2026 (incl. CM). The
    # trading pot was calibrated to it; with balancing modelled (item 58) the pot is replaced by
    # balancing revenue, which is lower until Balancing Mechanism premiums are calibrated (the final
    # calibration step), so the band is checked without balancing.
    m = GBMarketModel({"balancing": False}, end=2025, network_every=0)
    r = m.run().loc[2025]
    total = r.battery_arbitrage_k_per_mw + r.battery_services_k_per_mw + r.battery_cm_k_per_mw
    assert 50 < total < 80
    mb = GBMarketModel(end=2025, network_every=0)
    rb = mb.run().loc[2025]
    assert rb.battery_bm_k_per_mw > 0             # batteries earn in balancing
    stack = rb.battery_arbitrage_k_per_mw + rb.battery_services_k_per_mw + rb.battery_cm_k_per_mw + rb.battery_bm_k_per_mw
    assert 25 < stack < 80                         # below Modo's index without BM premiums (known)
    # expected margin of a new battery falls as more batteries are in the pipeline (saturation)
    price = m.hourly[2025].price.values
    g = m.gencos[0]
    before = m.expected_margin_per_mw("battery", price, g)
    m.new_plant(g, "battery", "Z9", 5000, 2026)
    assert m.expected_margin_per_mw("battery", price, g) < before
