"""Self-dispatch: firms commit on their own day-ahead price forecasts and trade the residual on the
exchange (docs/self_dispatch.md)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel, decisions
from ukabm.config import SELF_DISPATCH
from ukabm.observations import validate

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def _market(scenario=None):
    m = GBMarketModel(scenario or {}, end=2025, network_every=0)
    m.year = 2025
    plants = m.active(2025)
    return m, plants, m.run_market(2025, plants)


def test_firm_price_errors_have_the_set_size_and_differ_between_firms():
    m = GBMarketModel(end=2025, network_every=0)
    p1 = np.full(m.H, 80.0)
    a, b = m.firm_price_error(2025, "A", p1), m.firm_price_error(2025, "B", p1)
    assert a.std() == pytest.approx(SELF_DISPATCH["price_forecast_sd"] * 80.0, rel=0.25)
    assert np.allclose(a, m.firm_price_error(2025, "A", p1))          # reproducible
    assert abs(np.corrcoef(a, b)[0, 1]) < 0.3                          # independent by default
    same = GBMarketModel({"firm_correlation": 1.0}, end=2025, network_every=0)
    assert np.allclose(same.firm_price_error(2025, "A", p1), same.firm_price_error(2025, "B", p1))


def test_exchange_margin_rule_is_half_spread_plus_fee():
    m = GBMarketModel(end=2025, network_every=0)
    firm = next(g for g in m.gencos)
    obs = m.observation(firm, "exchange_policy", tech="ccgt", year=2025)
    act = validate("exchange_policy", decisions.RuleBased().exchange_policy(obs), obs)
    margin = SELF_DISPATCH["half_spread"] + SELF_DISPATCH["exchange_fee"]
    assert act == {"sell_margin": pytest.approx(margin), "buyback_margin": pytest.approx(margin)}


@pytest.mark.slow
def test_self_dispatch_trades_positions_and_central_does_not():
    m, plants, res = _market()
    assert m._positions and res["self_traded_mwh"] > 0
    mc, _, rc = _market({"dispatch": "central"})
    assert not mc._positions and rc["self_traded_mwh"] == 0.0


@pytest.mark.slow
def test_perfect_forecasts_and_free_trading_give_central_prices(monkeypatch):
    """With no forecast error, no trading cost and no long bias, self-dispatch reproduces central clearing."""
    monkeypatch.setattr(decisions.RuleBased, "exchange_policy",
                        lambda self, obs: {"sell_margin": 0.0, "buyback_margin": 0.0})
    _, _, rs = _market({"price_forecast_sd": 0.0, "supplier_long_bias": False})   # no stage-3 long bias
    _, _, rc = _market({"dispatch": "central"})
    # not exact, for two reasons: grouped by owner, equal-priced blocks fill the marginal hour one after another
    # instead of pro rata; and where the scarcity mark-up lifts the price above the marginal offer, a price-taking
    # firm commits all its plant while the central heuristic commits what was dispatched (tight hours; more of
    # them since inertia from demand was counted, 29 Nov 2026). Median difference 0; mean about GBP 1.1-1.4/MWh
    d = rs["price"] - rc["price"]
    assert np.median(np.abs(d)) == pytest.approx(0.0, abs=1e-6) and np.mean(np.abs(d)) < 2.0
