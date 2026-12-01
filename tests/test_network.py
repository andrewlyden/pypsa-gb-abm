import logging
import warnings
from types import SimpleNamespace

import numpy as np
import pytest
import pandas as pd

from ukabm import GBMarketModel
from ukabm.config import RO_BANDS
from ukabm.data import PyPSAGBData
from ukabm.data.pypsagb import AVAIL_B5, AVAIL_SCOT, BOUNDARY_LINKS, BOUNDARY_MW, BOUNDARY_NORTH, HVDC_STEPS
from ukabm.network import redispatch

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def _toy(link_mw, wind_bid=-40.0, gas_offer=80.0, S=3):
    """Zone N: 300 MW wind scheduled, no demand. Zone S: 300 MW demand, idle 500 MW gas."""
    data = SimpleNamespace(buses=pd.DataFrame({"name": ["N", "S"], "x": [0.0, 0.0], "y": [1.0, 0.0]}),
                           zone_demand_share=pd.Series({"N": 0.0, "S": 1.0}))
    plants = [SimpleNamespace(pid=1, zone="N"), SimpleNamespace(pid=2, zone="S")]
    blocks = [SimpleNamespace(key=1), SimpleNamespace(key=2)]
    sched = np.tile([300.0, 0.0], (S, 1))
    avail = np.tile([300.0, 500.0], (S, 1))
    offers = np.tile([0.0, gas_offer], (S, 1))
    bids = np.tile([wind_bid, 40.0], (S, 1))
    links = pd.DataFrame([dict(name="NS", bus0="N", bus1="S", p_nom=link_mw)])
    return redispatch(data, plants, blocks, np.full(S, 300.0), sched, avail, offers, bids, links)


def test_redispatch_toy_constrained_boundary():
    out = _toy(100.0)
    # 200 MW of wind turned down behind the boundary, replaced by 200 MW of gas in the south
    assert np.allclose(out["down"][:, 0], 200.0) and np.allclose(out["up"][:, 1], 200.0)
    assert np.allclose(out["up"].sum(1), out["down"].sum(1))          # energy balance, no shedding
    # cost = offer x up - bid x down = 80*200 + 40*200 (CfD top-up lost on curtailed wind)
    assert np.allclose(out["cost_h"], 24000.0)
    assert np.allclose(out["shed"], 0.0)
    zp = out["zonal_price"].iloc[0]
    assert zp["S"] > zp["N"]                                         # locational signal


def test_redispatch_toy_shedding_reported_not_costed():
    # southern gas only 50 MW: 100 MW over the link + 50 MW gas < 300 MW demand -> 150 MW shed
    from ukabm import network
    data = SimpleNamespace(buses=pd.DataFrame({"name": ["N", "S"], "x": [0.0, 0.0], "y": [1.0, 0.0]}),
                           zone_demand_share=pd.Series({"N": 0.0, "S": 1.0}))
    plants = [SimpleNamespace(pid=1, zone="N"), SimpleNamespace(pid=2, zone="S")]
    blocks = [SimpleNamespace(key=1), SimpleNamespace(key=2)]
    out = network.redispatch(data, plants, blocks, np.array([300.0]), np.array([[300.0, 0.0]]),
                             np.array([[300.0, 50.0]]), np.array([[0.0, 80.0]]), np.array([[-40.0, 40.0]]),
                             pd.DataFrame([dict(name="NS", bus0="N", bus1="S", p_nom=100.0)]))
    assert np.allclose(out["shed"], 150.0)
    assert np.allclose(out["cost_h"], 80.0 * 50 + 40.0 * 200)        # VoLL not in the redispatch cost


def test_redispatch_toy_unconstrained_costs_nothing():
    out = _toy(1000.0)
    assert np.allclose(out["cost_h"], 0.0) and np.allclose(out["up"], 0.0) and np.allclose(out["down"], 0.0)


def test_redispatch_toy_injection_at_landing_zone():
    # a fixed 100 MW interconnector import landing in N (demand_h excludes it) adds 100 MW to the
    # wind that must be turned down behind the 100 MW boundary
    base = _toy(100.0)
    data = SimpleNamespace(buses=pd.DataFrame({"name": ["N", "S"], "x": [0.0, 0.0], "y": [1.0, 0.0]}),
                           zone_demand_share=pd.Series({"N": 0.0, "S": 1.0}))
    plants = [SimpleNamespace(pid=1, zone="N"), SimpleNamespace(pid=2, zone="S")]
    blocks = [SimpleNamespace(key=1), SimpleNamespace(key=2)]
    inj = pd.DataFrame({"N": [100.0], "S": [0.0]})
    out = redispatch(data, plants, blocks, np.array([200.0]), np.array([[300.0, 0.0]]), np.array([[300.0, 500.0]]),
                     np.array([[0.0, 80.0]]), np.array([[-40.0, 40.0]]),
                     pd.DataFrame([dict(name="NS", bus0="N", bus1="S", p_nom=100.0)]), injection=inj)
    assert np.isclose(out["down"][0, 0], base["down"][0, 0] + 100.0)
    assert np.isclose(out["up"][0, 1], 100.0) and np.allclose(out["shed"], 0.0)   # 200 MW demand in S


def test_interconnector_injection_at_landing_zones(default_market_2025):
    m, _, res = default_market_2025
    hours = np.arange(0, m.H, 97)
    inj = m.interconnector_injection(2025, res, hours)
    # the flows after balancing (ic_net_flows: day-ahead flows plus the intraday and NESO re-trades), as metered
    net = sum(np.asarray(v, dtype=float) for v in m.ic_net_flows(2025, res).values())
    assert np.allclose(inj.sum(1).values, net[hours])
    landing = set(m.data._ic_in_service(2025).zone)
    assert set(inj.columns[(inj.abs() > 1e-6).any()]) <= landing
    # north of B6 only Moyle (SEM, Z5) lands; most capacity lands in southern England
    north = [z for z in BOUNDARY_NORTH["B6"] if z in inj]
    assert set(inj.columns[(inj.abs() > 1e-6).any()]) & set(north) <= {"Z5"}


def test_siting_ignores_zonal_prices_under_national_pricing():
    m = GBMarketModel(end=2025, network_every=0)
    zones = m.data.zone_share("wind_offshore").index
    m.network_results = {"zonal_price": pd.Series({z: (0.0 if z in BOUNDARY_NORTH["B6"] else 86.0) for z in zones})}

    def north_share(signal):
        m.scenario = {"locational_signal": signal} if signal is not None else {}
        m.rng = np.random.default_rng(0)
        picks = [m.choose_zone("wind_offshore") for _ in range(2000)]
        return np.mean([z in BOUNDARY_NORTH["B6"] for z in picks])
    resource = m.data.zone_share("wind_offshore")
    expected = resource[[z for z in resource.index if z in BOUNDARY_NORTH["B6"]]].sum() / resource.sum()
    assert abs(north_share(None) - expected) < 0.04          # default: resource share only
    assert north_share(True) < north_share(None) - 0.1       # zonal-pricing sensitivity moves wind south


def test_boundary_capabilities_by_year():
    d = PyPSAGBData()
    prev = None
    for y in range(2025, 2041):
        links = d.links_for_year(y).set_index("name").p_nom
        for bnd, (ac, hvdc) in BOUNDARY_LINKS.items():
            ys, mw = zip(*BOUNDARY_MW[bnd])
            total = links[ac] + sum(links[h] for h in hvdc)
            # boundary total meets the interpolated capability (it can exceed it when an HVDC
            # link energises ahead of the interpolated path, because the AC part never shrinks)
            assert total >= float(np.interp(y, ys, mw)) - 1e-6
            assert links[ac] >= 500.0
        if prev is not None:
            assert (links.reindex(prev.index) >= prev - 1e-6).all()       # no link loses capacity
        prev = links
    l25 = d.links_for_year(2025).set_index("name").p_nom
    assert l25["EGL1"] == 0 and l25["Z7-Z2"] == 0 and l25["WesternHVDC"] == 2250
    l31 = d.links_for_year(2031).set_index("name").p_nom
    assert l31["EGL1"] == 2000 and l31["Z7-Z2"] == 6000
    assert set(HVDC_STEPS) <= set(l31.index)


def test_boundary_cuts_match_listed_crossings():
    # every link with capacity that crosses a boundary cut is listed, so no route bypasses a boundary
    d = PyPSAGBData()
    for y in range(2025, 2041):
        links = d.links_for_year(y)
        links = links[links.p_nom > 0]
        for bnd, north in BOUNDARY_NORTH.items():
            cut = links[links.bus0.isin(north) != links.bus1.isin(north)]
            ac, hvdc = BOUNDARY_LINKS[bnd]
            assert set(cut.name) <= {ac, *hvdc}, (y, bnd, set(cut.name))
            ys, mw = zip(*BOUNDARY_MW[bnd])
            assert cut.p_nom.sum() >= float(np.interp(y, ys, mw)) - 1e-6
    l25 = d.links_for_year(2025).set_index("name")
    b5 = [n for n in l25.index if (l25.bus0[n] in BOUNDARY_NORTH["B5"]) != (l25.bus1[n] in BOUNDARY_NORTH["B5"])
          and l25.p_nom[n] > 0]
    assert np.isclose(l25.p_nom[b5].sum(), 4300.0)            # B5 2025 capability, nothing on top


def test_b5_available_share_over_whole_cut():
    d = PyPSAGBData()
    hours = np.array([24 * k * 30 + 12 for k in range(12)])
    for y in (2025, 2029, 2031, 2036):
        links = d.links_for_year(y)
        cap = links.set_index("name").p_nom
        a = d.link_availability(y, links, hours)
        ac, hvdc = BOUNDARY_LINKS["B5"]
        total = cap[ac] + sum(cap[h] for h in hvdc)
        avail = a[ac] * cap[ac] + sum(a[h] * cap[h] for h in hvdc)
        month = pd.to_datetime(f"{d.profile_year}-01-01") + pd.to_timedelta(d.profiles.doy.values[hours] - 1, unit="D")
        frac = np.asarray(AVAIL_B5)[month.month - 1] * (0.76 if y == 2025 else 1.0)
        # exact where the AC link can absorb the difference; never above the B5 share
        assert (avail.values <= frac * total + 1e-6).all()
        ok = a[ac].values > 0
        assert np.allclose(avail.values[ok], (frac * total)[ok])


def test_network_sample_skips_empty_strata():
    m = GBMarketModel({"network_sample": "stratified"}, end=2025, network_every=0, network_hours=96)
    m.prof = m.prof.copy()
    m.prof["wind_cf"] = 0.3                                          # flat: every hour in one stratum
    hours, w = m.network_sample(2025)
    assert len(hours) == 12 and np.isclose(w.sum(), m.H)


def test_link_availability_profile():
    d = PyPSAGBData()
    links = d.links_for_year(2025)
    hours = np.array([0, 24 * 200, 24 * 340])      # January, July, December
    a25, a26 = d.link_availability(2025, links, hours), d.link_availability(2026, links, hours)
    assert a25.shape == (3, len(links)) and ((a25 > 0) & (a25 <= 1)).all().all()
    scot = BOUNDARY_LINKS["B6"][0]
    assert np.allclose(a25[scot], 0.76 * a26[scot])                   # 2025 upgrade outages
    assert np.allclose(a26[scot], np.asarray(AVAIL_SCOT)[[0, 6, 11]])
    assert a26[scot].iloc[1] < a26[scot].iloc[0]                      # summer maintenance
    assert np.allclose(a25["Z10-Z8"], a26["Z10-Z8"])                 # English link: no 2025 derate


def test_network_sample_stratified_weights():
    m = GBMarketModel({"network_sample": "stratified"}, end=2025, network_every=0, network_hours=96)
    hours, w = m.network_sample(2025)
    assert len(set(hours)) == len(hours) == 96
    assert np.isclose(w.sum(), m.H)                                   # weights annualise to 8760 h
    cf = m.prof.wind_cf.values
    assert cf[hours].min() < np.quantile(cf, 0.125) and cf[hours].max() > np.quantile(cf, 0.875)


def test_network_sample_default_is_every_hour_and_weeks_option():
    m = GBMarketModel(end=2025, network_every=0)
    hours, w = m.network_sample(2025)
    assert len(hours) == m.H and np.allclose(w, 1.0)
    m2 = GBMarketModel({"network_sample": "weeks"}, end=2025, network_every=0)
    h2, w2 = m2.network_sample(2025)
    assert len(h2) == 12 * 168 and np.isclose(w2.sum(), m2.H)


def test_cfd_units_bid_their_strike_under_the_strike_option():
    """PyPSA-GB's convention (scenario cfd_bm_bid "strike"): a CfD unit bids its whole strike while the contract
    pays, and every wind unit also loses its REGOs (config.REGO_PRICE)."""
    from ukabm.config import REGO_PRICE
    rego = REGO_PRICE[2025]
    m = GBMarketModel({"cfd_bm_bid": "strike"}, end=2025, network_every=0)
    plants = m.active(2025)
    blocks = [SimpleNamespace(key=p.pid) for p in plants]
    bids = m.bm_bids(plants, blocks, np.array([60.0, -5.0]), 2025)
    cfd = [j for j, p in enumerate(plants) if p.scheme(2025) == "cfd" and p.tech.startswith("wind")]
    assert cfd
    for j in cfd:
        p = plants[j]
        assert bids[0, j] == pytest.approx(-p.strike - rego)
        assert bids[1, j] == pytest.approx((-p.strike if p.cfd_paid_negative else 0.0) - rego)
    # a plant whose CfD has not started yet bids as merchant
    later = [j for j, p in enumerate(plants) if p.support == "cfd" and p.tech.startswith("wind") and p.cfd_start > 2025]
    assert later and all(np.allclose(bids[:, j], -rego) for j in later)


def test_bm_bid_prices_by_support():
    from ukabm.config import REGO_PRICE
    rego = REGO_PRICE[2025]
    m = GBMarketModel(end=2025, network_every=0)            # default: CfD units bid their contract value
    plants = m.active(2025)
    blocks = [SimpleNamespace(key=p.pid) for p in plants]
    price = np.full(4, 60.0)
    bids = m.bm_bids(plants, blocks, price, 2025)
    for j, p in enumerate(plants):
        if p.tech == "nuclear":
            assert (bids[:, j] == -300.0).all()
        elif p.tech == "ccgt":
            assert np.allclose(bids[:, j], m.plant_srmc(p, 2025)) and bids[0, j] > 0
        elif p.tech.startswith("wind") and p.scheme(2025) == "ro":
            # RO: the certificates lost, banding x ROC value (config.RO_BANDS), and the REGOs
            assert np.allclose(bids[:, j], -m.policy.ro_value * RO_BANDS[p.tech] - rego)
        elif p.tech.startswith("wind") and p.scheme(2025) == "cfd":
            assert np.allclose(bids[:, j], -(p.strike - 60.0) - rego)
        elif p.tech.startswith("wind"):
            assert np.allclose(bids[:, j], -rego)    # merchant, or contract not started (Seagreen, Moray West)
    # above the strike the CfD bid is positive: turning down saves the payback
    cfd = [j for j, p in enumerate(plants) if p.scheme(2025) == "cfd" and p.tech.startswith("wind")]
    hi = m.bm_bids(plants, blocks, np.full(4, 500.0), 2025)
    assert cfd and all(np.allclose(hi[:, j], 500.0 - plants[j].strike - rego) and hi[0, j] > 0 for j in cfd)


@pytest.mark.slow
def test_network_stage_2025_constraint_cost_and_post_bm_mix():
    r = GBMarketModel(end=2025, network_every=1).run().loc[2025]
    # outturn 2025: GBP 1.83bn incl. ~0.54bn BM premia not modelled, so ~1.29bn comparable; 10.4 TWh
    # renewable turn-down (LCP Delta 2026). Tolerance -50 % / +100 % of 1.29bn: the model is ~45 % low
    # since legacy CfD strikes were corrected (docs/review_2026-11.md A6).
    assert 0.5 * 1.29 < r.constraint_cost_bn < 2.0 * 1.29
    assert 5.0 < r.curtailment_twh < 15.0
    assert r.network_shed_twh < 0.1    # fixed interconnector positions; no IC counter-trading in the stage
    # redispatch turns wind down and gas up, so post-BM CI is higher
    assert r.bm_net_wind_onshore + r.bm_net_wind_offshore < 0 < r.bm_net_ccgt + r.bm_net_ocgt
    assert r.intensity_neso_post_bm_g_kwh > r.intensity_neso_g_kwh


def test_storage_in_the_redispatch_nets_to_zero_within_the_day():
    """Storage in zone S (cheap, 400 MWh) can help a constraint only by shifting energy within the day: its deviation
    from schedule nets to zero each day and stays within half its energy (network.redispatch store_flex)."""
    S = 24
    data = SimpleNamespace(buses=pd.DataFrame({"name": ["N", "S"], "x": [0.0, 0.0], "y": [1.0, 0.0]}),
                           zone_demand_share=pd.Series({"N": 0.0, "S": 1.0}))
    plants = [SimpleNamespace(pid=1, zone="N"), SimpleNamespace(pid=2, zone="S")]
    blocks = [SimpleNamespace(key=1), SimpleNamespace(key=2)]
    wind = np.where(np.arange(S) < 12, 300.0, 100.0)          # windy half the day: the boundary binds
    sched = np.column_stack([wind, 300.0 - wind])
    avail = np.column_stack([wind, np.full(S, 500.0)])
    offers = np.tile([0.0, 80.0], (S, 1))
    bids = np.tile([-40.0, 40.0], (S, 1))
    links = pd.DataFrame([dict(name="NS", bus0="N", bus1="S", p_nom=100.0)])
    st = [("S", "battery", np.full(S, 200.0), np.full(S, 10.0), np.full(S, 200.0), np.full(S, 9.0), 400.0, 1.0)]
    out = redispatch(data, plants, blocks, np.full(S, 300.0), sched, avail, offers, bids, links, store_flex=st)
    up, dn = out["st_up"].get("battery", np.zeros(S)), out["st_down"].get("battery", np.zeros(S))
    assert np.isclose(up.sum(), dn.sum(), atol=1e-3)                       # nets to zero over the day
    assert np.max(np.abs(np.cumsum(dn - up))) <= 200.0 + 1e-3              # within half its energy
    free = redispatch(data, plants, blocks, np.full(S, 300.0), sched, avail, offers, bids, links, store_flex=[st[0][:6]])
    assert free["st_up"]["battery"].sum() > up.sum() + 100                 # without the energy limit it over-helps
