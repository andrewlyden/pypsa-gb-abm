"""Self-dispatch stage 2: imbalance traders and the Balancing Mechanism premium (docs/self_dispatch.md)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel, decisions
from ukabm.config import NIV_TRADING
from ukabm.observations import validate

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


@pytest.fixture(scope="module")
def year2025():
    m = GBMarketModel(end=2025, network_every=0)
    m.year = 2025
    plants = m.active(2025)
    return m, m.run_market(2025, plants)


def test_traders_position_against_last_hours_spread_within_their_cap(year2025):
    m, res = year2025
    bal = res["balancing"]
    x = bal["niv"]["position"]
    assert np.abs(x).max() <= NIV_TRADING["cap_mw"] + 1e-6 and np.abs(x).mean() > 0
    # the position is bought intraday: real time is that much less short (traders long where they expected
    # a short system); positions follow the sign of last hour's spread of the market without them
    assert x[0] == 0.0


def test_short_system_prices_above_long_system_prices(year2025):
    m, res = year2025
    bal = res["balancing"]
    imb, sp = np.asarray(bal["imbalance"]), np.asarray(bal["price_imbalance"]) - np.asarray(res["price"])
    assert sp[imb > 1].mean() > 5.0 and sp[imb < -1].mean() < -5.0


def test_niv_policy_rule_and_switch():
    m = GBMarketModel(end=2025, network_every=0)
    tr = m.imbalance_trader()
    obs = m.observation(tr, "niv_policy", year=2025)
    act = validate("niv_policy", decisions.RuleBased().niv_policy(obs), obs)
    assert act["response_mw_per_gbp"] == pytest.approx(NIV_TRADING["response_mw_per_gbp"])
    off = GBMarketModel({"niv_traders": False}, end=2025, network_every=0)
    off.year = 2025
    assert "niv" not in off.run_market(2025, off.active(2025))["balancing"]


def test_bm_premium_applies_to_flexible_plant_only():
    # the measured levels apply under the "observed" regime (the default is "best_response", docs/self_dispatch.md)
    m = GBMarketModel({"policy": {"bm_offer_regime": "observed"}}, end=2025, network_every=0)
    g = m.gencos[0]
    ccgt = validate("bm_policy", decisions.RuleBased().bm_policy(m.observation(g, "bm_policy", tech="ccgt", year=2025)),
                    m.observation(g, "bm_policy", tech="ccgt", year=2025))
    wind = decisions.RuleBased().bm_policy(m.observation(g, "bm_policy", tech="wind_offshore", year=2025))
    assert ccgt["offer_share"] == pytest.approx(0.29) and wind["offer_share"] == 0.0
    batt = decisions.RuleBased().bm_policy(m.observation(g, "bm_policy", tech="battery", year=2025))
    assert (batt["offer_markup"], batt["bid_discount"]) == (28.0, 44.0)
