"""Shared fixtures. The default model's 2025 market and its one-year run are computed once per test process
(pytest-xdist worker) and reused by every test that only reads them. A test that changes the model, its plants or
a result in a way another test would see builds its own model instead."""
import logging
import warnings

import pytest

from ukabm import GBMarketModel


@pytest.fixture(scope="session")
def default_market_2025():
    """(model, active plants, run_market result) of the default model in 2025, without the network stage."""
    warnings.filterwarnings("ignore")
    logging.disable(logging.INFO)
    m = GBMarketModel(end=2025, network_every=0)
    m.year = 2025
    plants = m.active(2025)
    return m, plants, m.run_market(2025, plants)


@pytest.fixture(scope="session")
def default_run_2025():
    """The default model after m.run() for 2025 (without the network stage) and its annual record."""
    warnings.filterwarnings("ignore")
    logging.disable(logging.INFO)
    m = GBMarketModel(end=2025, network_every=0)
    r = m.run()
    return m, r
