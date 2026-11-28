"""Exogenous drivers from a FES 2025 pathway (README roadmap item 12a, ukabm.drivers)."""
import logging
import warnings

import numpy as np
import pytest

from ukabm import GBMarketModel
from ukabm import drivers as fes

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def test_holistic_transition_series():
    d = fes.Drivers("Holistic Transition")
    assert d.pathway == fes.DEFAULT == "Holistic Transition"
    assert d.other_demand_index(2025) == 1.0 and d.other_demand_index(2020) == 1.0    # 1 in the base year and before
    idx = [d.other_demand_index(y) for y in range(2025, 2051)]
    assert all(np.isfinite(idx)) and min(idx) > 0.5 and max(idx) < 3.0
    assert d.other_demand_index(2050) > 1.0                       # demand other than EVs, heat pumps, H2 grows
    assert d.other_demand_twh(2025) == pytest.approx(
        d.value("demand_total_system", 2025) - d.value("demand_road_transport", 2025)
        - d.value("demand_residential_heat_pumps", 2025) - d.value("demand_networked_electrolysis", 2025))
    assert d.ev_twh(2040) > d.ev_twh(2025) > 0 and d.ev_stock(2040) > d.ev_stock(2025)
    assert d.electrolyser_mw(2040) >= d.electrolyser_mw(2025) >= 0
    assert d.interconnector_mw(2035) > d.interconnector_mw(2025) > 5000
    assert d.nuclear_mw(2025) > 0 and d.pumped_hydro_mw(2025) > 0
    for tech in ("gas_ccs", "h2_turbine"):
        assert d.dispatchable_mw(tech, 2050) >= d.dispatchable_mw(tech, 2025) >= 0
    for tech in ("wind_offshore", "wind_onshore", "solar"):
        path = d.target_gw(tech)
        assert min(path) == 2025 and max(path) == 2050 and path[2050] > path[2025]
    # interpolation is flat outside the table's years
    assert d.value("capacity_interconnector", 2060) == d.value("capacity_interconnector", 2050)


def test_every_pathway_loads_and_unknown_raises():
    for name in fes.PATHWAYS:
        assert fes.Drivers(name).other_demand_index(2030) > 0
    with pytest.raises(KeyError, match="unknown FES pathway"):
        fes.Drivers("No Such Pathway")
    assert fes.make({}).pathway == fes.DEFAULT
    assert fes.make({"fes_pathway": "Falling Behind"}).pathway == "Falling Behind"
    assert fes.make({"fes_pathway": "none"}) is None


def test_none_reproduces_the_base_growth_demand():
    m = GBMarketModel({"fes_pathway": "none"}, end=2025, network_every=0)
    assert m.drivers is None and m.ev.drivers is None and m.h2.drivers is None
    py = m.data.profile_year
    for year in (2025, 2030, 2040):
        base = m.demand(year)[0]
        np.testing.assert_allclose(base, m.prof.demand_mw.values * (1 + m.base_growth) ** (year - py))
    # with the default pathway: the base rate to 2025, then the pathway's index of other demand
    d = GBMarketModel(end=2025, network_every=0)
    assert d.drivers.pathway == fes.DEFAULT
    base = d.demand(2040)[0]
    want = d.prof.demand_mw.values * (1 + d.base_growth) ** (2025 - py) * d.drivers.other_demand_index(2040)
    np.testing.assert_allclose(base, want)
    np.testing.assert_allclose(d.demand(2025)[0], m.demand(2025)[0])     # identical in the start year
