"""Uncertain futures (README roadmap item 35)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel
from ukabm.config import FUTURE_SHOCKS

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def test_each_seed_draws_a_reproducible_future_around_the_central_paths():
    a = GBMarketModel(seed=1, end=2025, network_every=0)
    b = GBMarketModel(seed=1, end=2025, network_every=0)
    c = GBMarketModel(seed=2, end=2025, network_every=0)
    assert a.future == b.future and a.future != c.future
    g = np.array([GBMarketModel(seed=s, end=2025, network_every=0).future["gas"][2040] for s in range(40)])
    assert g.mean() == pytest.approx(1.0, abs=0.15)          # centred on the central path
    assert a.future["gas"].get(FUTURE_SHOCKS["start"] - 1) is None   # history untouched


def test_agents_expect_the_central_path_and_the_realised_year_sees_the_draw():
    m = GBMarketModel(seed=1, end=2025, network_every=0)
    y = 2030
    central = m.fuels.price("gas", y)
    with m.realised():
        drawn = m.fuels.price("gas", y)
        carbon = m.policy.carbon_price(y)
    assert drawn == pytest.approx(central * m.future["gas"][y])
    assert carbon == pytest.approx(m.policy.carbon_price(y) * m.future["carbon"][y])
    assert m.fuels.price("gas", y) == central                  # back outside the realised context
    off = GBMarketModel({"uncertain_future": False}, seed=1, end=2025, network_every=0)
    with off.realised():
        assert off.fuels.price("gas", y) == pytest.approx(central)
