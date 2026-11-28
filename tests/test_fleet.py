"""The starting fleet from data/fleet (README roadmap items 18, 52): real vintages, owners and the
contracted pipeline."""
import logging
import warnings

import numpy as np
import pandas as pd
import pytest

from ukabm import GBMarketModel
from ukabm.config import INITIAL_FLEET_MW, TECHS
from ukabm.data import PyPSAGBData
from ukabm.data.pypsagb import FLEET
from ukabm.model import FIRM_TYPES, GENCO_SPECS, NUCLEAR_OWNER, NUCLEAR_UNITS

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


@pytest.fixture(scope="module")
def model():
    return GBMarketModel(end=2025, network_every=0)


def test_fleet_table_shares_and_owners():
    t = pd.read_csv(FLEET / "fleet_2025.csv", keep_default_na=False)
    shares = t.groupby("tech").share.sum()
    np.testing.assert_allclose(shares.values, 1.0, atol=1e-3)
    assert set(t.tech) <= set(INITIAL_FLEET_MW) and "nuclear" not in set(t.tech)   # nuclear: NUCLEAR_UNITS
    assert (t.online <= 2025).all() and (t.mw > 0).all()
    firms = pd.read_csv(FLEET / "firms.csv")
    assert set(t.owner) <= set(firms.firm)
    assert set(firms.type) <= set(FIRM_TYPES) and len(firms) == firms.firm.nunique() == 12
    assert set(t.support) <= {"merchant", "cfd", "ro"}
    cfd = t[t.support == "cfd"]
    assert (cfd.strike_2012 > 0).all() and (cfd.support_end >= 2025).all()


def test_model_firms_are_the_firms_table(model):
    firms = pd.read_csv(FLEET / "firms.csv")
    assert [g.name for g in model.gencos] == list(firms.firm)
    for g, kind in zip(model.gencos, firms.type):
        assert g.wacc == FIRM_TYPES[kind]["wacc"] and g.markup == FIRM_TYPES[kind]["markup"]
        want = FIRM_TYPES[kind]["tech_preference"] or list(TECHS)
        assert list(g.tech_preference) == list(want)
    stylised = GBMarketModel({"firms": "stylised"}, end=2025, network_every=0)
    assert [g.name for g in stylised.gencos] == [s["name"] for s in GENCO_SPECS]


def test_2025_capacity_equals_the_initial_fleet(model):
    cap = {}
    for p in model.plants:
        if p.active(2025):
            cap[p.tech] = cap.get(p.tech, 0.0) + p.mw
    nuclear = sum(mw for mw, on, ret, *_ in NUCLEAR_UNITS if on <= 2025 <= ret)
    assert cap.pop("nuclear") == pytest.approx(nuclear) and nuclear == INITIAL_FLEET_MW["nuclear"]
    want = {k: v for k, v in INITIAL_FLEET_MW.items() if k != "nuclear"}
    assert set(cap) == set(want)
    for tech, mw in want.items():
        assert cap[tech] == pytest.approx(mw, rel=1e-5), tech      # table shares have 6 decimals


def test_plants_go_to_their_real_owners(model):
    t = pd.read_csv(FLEET / "fleet_2025.csv", keep_default_na=False)
    by_owner = {}
    for p in model.plants:
        if p.active(2025) and p.tech in set(t.tech):
            by_owner[(p.owner.name, p.tech)] = by_owner.get((p.owner.name, p.tech), 0.0) + p.mw
    for (owner, tech), share in t.groupby(["owner", "tech"]).share.sum().items():
        assert by_owner.get((owner, tech), 0.0) == pytest.approx(share * INITIAL_FLEET_MW[tech], rel=1e-5)
    assert all(p.owner.name == NUCLEAR_OWNER for p in model.plants if p.tech == "nuclear")


def test_pipeline_is_contracted_and_after_the_start(model):
    pipe = PyPSAGBData().pipeline_table(2025)
    assert (pipe.online > 2025).all()
    planted = [p for p in model.plants if p.route == "pipeline"]
    assert planted and all(p.online > 2025 for p in planted)
    contracted = [p for p in planted if p.support == "cfd"]
    for tech, mw in pipe.groupby("tech").mw.sum().items():
        assert sum(p.mw for p in contracted if p.tech == tech) == pytest.approx(mw)
        # projects go to firms that invest in the technology
        assert all(tech in p.owner.tech_preference for p in contracted if p.tech == tech)
    # random fleet: no pipeline, no table owners
    rnd = GBMarketModel({"fleet": "random"}, end=2025, network_every=0)
    assert not [p for p in rnd.plants if p.route == "pipeline" and p.support == "cfd"]
