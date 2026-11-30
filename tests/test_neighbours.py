"""Neighbouring markets: price levels from TYNDP in future years and the price response to GB's trade
(scenario keys neighbour_prices and neighbour_response; config.TYNDP_LEVELS, NEIGHBOUR_RESPONSE)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel, get_scenario
from ukabm.config import NEIGHBOUR_RESPONSE, TYNDP_LEVELS
from ukabm.data import PyPSAGBData

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


@pytest.fixture(scope="module")
def model():
    return GBMarketModel(end=2025, network_every=0)


def test_tyndp_levels_blend_from_the_2025_calibration(model):
    m = model
    lv = m._tyndp_levels()
    assert {"FR", "BE", "NL", "DK1", "NO2", "SEM"} <= set(lv)
    first = TYNDP_LEVELS["anchors"][0][0]
    for mkt in ("FR", "SEM"):
        ref25 = m.interconnector_blocks(2025)[3]
        base = m.neighbour_level(mkt, 2025, ref25)
        assert np.isclose(m.neighbour_level(mkt, first, m.interconnector_blocks(first)[3]), lv[mkt][first])
        mid = m.neighbour_level(mkt, 2027, m.interconnector_blocks(2027)[3])
        ref27 = m.interconnector_blocks(2027)[3]
        w = (2027 - 2025) / (first - 2025)
        base27 = m.neighbour_level(mkt, 2025, ref27)          # the calibrated level at 2027's running cost
        assert np.isclose(mid, (1 - w) * base27 + w * lv[mkt][first])
        assert base > 0
    # held after the last anchor
    assert np.isclose(m.neighbour_level("FR", 2060, 100.0), lv["FR"][2050])


def test_neighbour_curve_slope_follows_elasticity_and_demand(model):
    m = model
    m.interconnector_blocks(2030)
    c = m.neighbour_curve(2030)
    dem = m._neighbour_demand_twh(2030)
    slope, f_obs, group = c["SEM"]
    q = dem["SEM"] * 1e6 / 8760
    assert np.isclose(slope, NEIGHBOUR_RESPONSE["elasticity"] * np.mean(m._ic_fp[2030]["SEM"]) / q)
    assert not np.any(f_obs)                                 # no observed flow in a future year
    assert c["FR"][2] == c["NL"][2] and c["FR"][0] == c["BE"][0]      # one continental price
    assert c["SEM"][0] > 10 * c["FR"][0]                     # a small market moves far more
    off = GBMarketModel({"neighbour_response": False}, end=2025, network_every=0)
    off.interconnector_blocks(2030)
    assert off.neighbour_curve(2030) == {}


def test_backcast_curve_is_anchored_on_observed_flows():
    sc = get_scenario("baseline")
    sc.setdefault("policy", {})["history_basis"] = "nominal"
    sc.setdefault("fuels", {})["history_basis"] = "nominal"
    m = GBMarketModel(sc, data=PyPSAGBData(profile_year=2025), start=2025, end=2025, network_every=0)
    m.interconnector_blocks(2025)
    c = m.neighbour_curve(2025)
    obs = m.data.observed_ic_flows(2025)
    assert np.allclose(c["SEM"][1], obs["SEM"].values[:m.H])
    assert c["SEM"][1].mean() < -500                         # GB exported to Ireland in 2025 (Elexon FUELHH)


def test_planner_trade_offers_rise_along_the_curve(model):
    m = model
    imp, exp = m.interconnector_tranches(2030)
    n = NEIGHBOUR_RESPONSE["tranches"]
    sem_key = -1 - sorted(m.data.interconnector_mw_by_market(2030)).index("SEM")
    sem = [b for b in imp if b.key == sem_key]
    assert len(sem) == n and sum(float(np.max(b.avail)) for b in sem) > 0     # the Irish links now trade
    means = [float(np.mean(b.price)) for b in sem]
    assert means == sorted(means) and means[-1] > means[0]
    sem_x = [float(np.mean(b.price)) for b in exp if b.key == -11 - (-1 - sem_key)]
    assert sem_x == sorted(sem_x, reverse=True)
