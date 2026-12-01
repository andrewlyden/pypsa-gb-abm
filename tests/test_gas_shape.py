"""The daily gas price shape in back-cast years (GBMarketModel.gas_shape; data/external/gas_sap_daily_2021_2025.csv)."""
import numpy as np

from ukabm import GBMarketModel, get_scenario
from ukabm.data import PyPSAGBData


def _model(nominal):
    sc = get_scenario("baseline")
    if nominal:
        sc.setdefault("policy", {})["history_basis"] = "nominal"
        sc.setdefault("fuels", {})["history_basis"] = "nominal"
    return GBMarketModel(sc, data=PyPSAGBData(profile_year=2025), start=2025, end=2025, seed=1, network_every=0)


def test_back_cast_year_takes_the_daily_gas_price():
    m = _model(True)
    shape = m.gas_shape(2025)
    assert shape is not None and len(shape) == m.H
    assert np.mean(shape) == np.float64(1.0) or abs(np.mean(shape) - 1.0) < 1e-9
    assert shape[:24 * 31].mean() > 1.3          # January 2025 at about 1.4 x the year's mean (ONS SAP)
    s, s_h = m.srmc("ccgt", 2025), m.srmc_h("ccgt", 2025)
    assert np.ndim(s_h) == 1 and abs(float(np.mean(s_h)) - s) < 1e-6   # the annual price is kept
    assert np.ndim(m.srmc_h("nuclear", 2025)) == 0                       # only gas plant are shaped
    assert m.gas_shape(2026) is None                                     # other years: the annual price


def test_real_terms_runs_keep_the_annual_gas_price():
    m = _model(False)
    assert m.gas_shape(2025) is None and np.ndim(m.srmc_h("ccgt", 2025)) == 0
