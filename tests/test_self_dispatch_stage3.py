"""Self-dispatch stage 3: suppliers' long bias and vertical integration (docs/self_dispatch.md)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel
from ukabm.config import INTEGRATED_SUPPLY, SUPPLIERS, SUPPLY_LONG_BIAS_MW
from ukabm.observations import Observation, validate

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def _market(scenario):
    m = GBMarketModel(scenario, end=2025, network_every=0)
    m.year = 2025
    return m, m.run_market(2025, m.active(2025))


@pytest.fixture(scope="module")
def long_on_off():
    return _market({}), _market({"supplier_long_bias": False})


def test_suppliers_choose_their_share_of_the_long_bias():
    m = GBMarketModel(end=2025, network_every=0)
    m._ensure_suppliers()
    pols = {s.name: s.supply_policy(2025) for s in m.suppliers}
    for s in SUPPLIERS:
        assert pols[s["name"]]["long_mw"] == pytest.approx(s["share"] * SUPPLY_LONG_BIAS_MW)
        assert pols[s["name"]]["internal_share"] == 1.0
    assert m.supplier_long_mw(2025) == pytest.approx(SUPPLY_LONG_BIAS_MW * sum(s["share"] for s in SUPPLIERS))
    obs = Observation(kind="supply_policy", traits=None, market=None)
    with pytest.raises(ValueError):
        validate("supply_policy", {"long_mw": 55.0, "internal_share": 1.5}, obs)
    assert GBMarketModel({"supplier_long_bias": False}, end=2025, network_every=0).supplier_long_mw(2025) == 0.0


@pytest.mark.slow
def test_long_bias_makes_real_time_longer(long_on_off):
    (m_on, r_on), (m_off, r_off) = long_on_off
    assert m_on._long_mw == pytest.approx(SUPPLY_LONG_BIAS_MW) and m_off._long_mw == 0.0
    # demand arrives in real time long by the bias: the imbalance (+ short) falls by about the bias; the
    # imbalance traders and the intraday market take some of it back
    shift = float(np.mean(r_on["balancing"]["imbalance"]) - np.mean(r_off["balancing"]["imbalance"]))
    assert -1.3 * SUPPLY_LONG_BIAS_MW < shift < -0.5 * SUPPLY_LONG_BIAS_MW
    # and the imbalance price is lower on average
    assert np.mean(r_on["balancing"]["price_imbalance"]) < np.mean(r_off["balancing"]["price_imbalance"])


def test_no_long_bias_under_central_clearing():
    m, _ = _market({"dispatch": "central"})
    assert m._long_mw == 0.0


@pytest.fixture(scope="module")
def integration_on_off():
    out = {}
    for on in (True, False):
        m = GBMarketModel({"vertical_integration": on}, end=2026, network_every=0)
        m.run()
        out[on] = m
    return out


@pytest.mark.slow
def test_integration_takes_hedges_off_the_forward_market(integration_on_off):
    on, off = integration_on_off[True], integration_on_off[False]
    assert sum(v for _, v, _ in on.internal_book[2026]) == pytest.approx(0.0, abs=1e-6)     # within the group
    assert off.internal_book[2026] == []
    big = next(s for s in on.suppliers if s.name == "BigSupplier")
    bought_in = sum(v for n, v, _ in on.internal_book[2026] if n == big.name)
    assert bought_in > 0
    # only integrated groups sell internally, each at most its own expected unsupported output
    sellers = {n for n, v, _ in on.internal_book[2026] if v < 0}
    assert sellers and sellers <= set(INTEGRATED_SUPPLY)
    r_on, r_off = on.results().loc[2026], off.results().loc[2026]
    assert r_on["vol_forward_twh"] < r_off["vol_forward_twh"]
    assert r_on["vol_internal_hedge_twh"] > 0 and r_off["vol_internal_hedge_twh"] == 0
    # the hedges settle to zero overall (transfers only)
    pnl = on.settle_hedges(2026, np.full(on.H, 90.0))
    assert sum(pnl.values()) == pytest.approx(0.0, abs=1e-3)


@pytest.mark.slow
def test_integration_does_not_change_dispatch(integration_on_off):
    on, off = integration_on_off[True], integration_on_off[False]
    for y in (2025, 2026):
        assert np.array_equal(on.hourly[y]["price"].values, off.hourly[y]["price"].values)
        assert np.array_equal(on.hourly[y]["demand"].values, off.hourly[y]["demand"].values)
    for k in ("gen_ccgt", "gen_nuclear", "gen_imports", "syscost_bn", "imbalance_mean_mw"):
        assert on.results().loc[2026, k] == off.results().loc[2026, k]
