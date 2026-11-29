"""ETYS boundaries on the zonal network and the boundary-model network stage (README Phase A)."""
import numpy as np
import pandas as pd
import pytest

from ukabm import GBMarketModel
from ukabm.boundaries import pypsa_gb_root

pytestmark = pytest.mark.skipif(not (pypsa_gb_root() / "data" / "network").exists(),
                                reason="needs the PyPSA-GB clone (PYPSA_GB_ROOT)")


@pytest.fixture(scope="module")
def mapping():
    from ukabm.boundaries import cuts
    from ukabm.data import PyPSAGBData
    d = PyPSAGBData(profile_year=2025)
    return cuts(d.buses, d.links_for_year(2035), d.zone_demand_share)


def test_scottish_chain_and_b9_map_to_the_expected_zones(mapping):
    scot = {"Z1_1", "Z1_2", "Z1_3", "Z1_4", "Z2", "Z3", "Z4", "Z5", "Z6"}
    assert set(mapping["B2"]["export"]) == {"Z1_1", "Z1_2", "Z1_3", "Z1_4", "Z2"}
    assert set(mapping["B6"]["export"]) == scot
    assert {"Z7", "Z8", "Z9", "Z10", "Z11"} <= set(mapping["B9"]["export"]) and "Z14" not in mapping["B9"]["export"]
    assert "Z7-Z6" in mapping["B6"]["links"]


def test_etys_capability_grows_and_neso_limits_cover_2025():
    from ukabm.boundaries import capability, neso_limit
    assert capability("B6", 2040, "HT") > capability("B6", 2025, "HT") > 0
    times = pd.date_range("2025-01-01", periods=48, freq="h")
    lim = neso_limit("SCOTEX", times)
    assert lim is not None and len(lim) == 48 and (lim > 0).all()
    assert neso_limit("SCOTEX", pd.date_range("2019-01-01", periods=48, freq="h")) is None


def test_boundary_model_limits_flows_and_merges_zones():
    m = GBMarketModel(end=2025, network_every=0)
    links = m.data.links_for_year(2030)
    hours = np.arange(48)
    lk, lpu, bnds = m.network_boundaries(2030, links, hours)
    names = [b for b, _, _ in bnds]
    assert names == ["B2", "B4", "B6", "B7a", "B9"]
    assert (lk.loc[lk.p_nom > 0, "p_nom"] >= 1e5).all()             # links never bind
    assert len(set(m._zone_map.values())) == 6                       # six zones (B7a added 29 Nov 2026)
    for _, _, lim in bnds:
        assert len(lim) == 48 and (lim > 0).all()
