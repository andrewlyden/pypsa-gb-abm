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
    assert set(t.support) <= {"merchant", "cfd", "ro", "chp"}          # chp: heat-led must-run CCGT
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


# ---------------------------------------------------------------------- CfD contracts by project
def _build_fleet():
    """scripts/build_fleet.py as a module (its matching and start-year rules need no DUKES download)."""
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" / "build_fleet.py"
    spec = importlib.util.spec_from_file_location("build_fleet", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SCOTLAND = {"Z1_1", "Z1_2", "Z1_3", "Z1_4", "Z2", "Z3", "Z4", "Z5", "Z6"}


def test_cfd_start_year_rounds_part_years_at_mid_year():
    bf = _build_fleet()
    assert bf.cfd_start_year("2025-04-16") == 2025      # Neart na Gaoithe: first CfD generation
    assert bf.cfd_start_year("2025-06-30") == 2025
    assert bf.cfd_start_year("2025-07-01") == 2026
    assert bf.cfd_start_year("2026-09-30") == 2027      # Seagreen phase 1: expected start


def test_a_cfd_plant_is_merchant_until_its_contract_starts():
    from ukabm.agents import Plant
    from ukabm.observations import PlantView
    p = Plant(1, None, "wind_offshore", "Z2", 454.0, 2022, 2051, support="cfd", strike=60.0, cfd_end=2041,
              cfd_start=2027)
    assert [p.scheme(y) for y in (2025, 2026, 2027, 2041, 2042)] == [None, None, "cfd", "cfd", None]
    assert not p.supported(2026) and p.supported(2027)
    v = PlantView.of(p)
    assert v.cfd_start == 2027 and v.scheme(2026) is None and v.scheme(2027) == "cfd"
    # without a start year the contract pays from the start, as before
    q = Plant(2, None, "wind_offshore", "Z2", 100.0, 2022, 2051, support="cfd", strike=60.0, cfd_end=2036)
    assert q.scheme(2022) == "cfd"


def test_split_station_places_contracts_by_project():
    bf = _build_fleet()
    stn = dict(tech="wind_offshore", year=2022, mw=1075.0, zone="Z2", owner="SSE")
    cons = pd.DataFrame(dict(cfd_id=["a", "b", "c"], mw=[138.0, 158.0, 158.0], strike_2012=41.611,
                             cfd_start=[2027, 2027, 2028], paid_negative=1,
                             start_date=pd.to_datetime(["2026-09-30", "2027-03-30", "2028-03-29"])))
    rows, placed = bf.split_station(stn, cons)
    cfd = [r for r in rows if r["support"] == "cfd"]
    assert sum(r["mw"] for r in cfd) == pytest.approx(454.0) and placed == {"a": 138.0, "b": 158.0, "c": 158.0}
    rest = [r for r in rows if r["support"] != "cfd"]
    assert len(rest) == 1 and rest[0]["support"] == "merchant" and rest[0]["mw"] == pytest.approx(621.0)
    # contracts within COVER_TOLERANCE of the station cover all of it (contract vs installed capacity)
    stn = dict(tech="wind_offshore", year=2021, mw=950.0, zone="Z2", owner="InfrastructureFunds")
    cons = pd.DataFrame(dict(cfd_id=["x", "y"], mw=[470.0, 467.6], strike_2012=57.5, cfd_start=2024,
                             paid_negative=1, start_date=pd.to_datetime(["2024-03-04", "2024-03-04"])))
    rows, placed = bf.split_station(stn, cons)
    assert all(r["support"] == "cfd" for r in rows) and sum(r["mw"] for r in rows) == pytest.approx(950.0)
    assert placed == {"x": 470.0, "y": 467.6}
    # a partly built farm takes its first phases; the rest of its contracts stays in the pipeline
    stn = dict(tech="wind_offshore", year=2024, mw=616.0, zone="Z8", owner="SSE")
    cons = pd.DataFrame(dict(cfd_id=["p1", "p2", "p3"], mw=[302.4, 441.0, 456.6], strike_2012=39.65,
                             cfd_start=2027, paid_negative=1,
                             start_date=pd.to_datetime(["2026-11-30", "2027-01-31", "2027-03-31"])))
    rows, placed = bf.split_station(stn, cons)
    assert placed == pytest.approx({"p1": 302.4, "p2": 313.6}) and len(rows) == 2


def test_every_cfd_unit_in_the_map_has_a_register_row_and_a_start():
    bf = _build_fleet()
    m = pd.read_csv(FLEET / "cfd_stations.csv", keep_default_na=False)
    u = bf.contracts(bf.lccc_units(), 2025)
    assert m.cfd_id.is_unique and set(m.cfd_id) <= set(u.cfd_id)
    got = u[u.cfd_id.isin(m.cfd_id)]
    assert got.strike_2012.notna().all() and (got.strike_2012 > 0).all()
    assert (u.cfd_start >= 2016).all()
    # every offshore unit with CfD generation is matched to a station by project
    off = u[(u.tech == "wind_offshore") & u.first_generation.notna()]
    assert set(off.cfd_id) <= set(m.cfd_id[m.site != ""])
    # investment contracts at their own strike (NAO 2014: Beatrice and Hornsea 140, the others 150)
    strike = u.set_index("cfd_id").strike_2012
    assert strike["INV-BEA-001"] == 140.0 and strike["INV-HOR-002"] == 140.0 and strike["INV-WAL-002"] == 150.0


def test_scottish_offshore_wind_carries_its_own_contracts():
    """LCCC: in 2025 Beatrice (investment contract), Moray East (AR2, from 2024) and Neart na Gaoithe
    (AR1, from April 2025) are paid; Seagreen (454 of 1,075 MW, AR3) and Moray West (294 of 882 MW, AR4
    and AR6) are contracted but their CfDs start in 2027-28, so both farms are merchant in 2025."""
    t = pd.read_csv(FLEET / "fleet_2025.csv", keep_default_na=False)
    sc = t[(t.tech == "wind_offshore") & t.zone.isin(SCOTLAND)]
    paid = sc[(sc.support == "cfd") & (sc.cfd_start <= 2025)]
    later = sc[(sc.support == "cfd") & (sc.cfd_start > 2025)]
    assert paid.mw.sum() == pytest.approx(588.0 + 950.0 + 448.0, abs=1.0)
    assert later.mw.sum() == pytest.approx(454.0 + 294.0, abs=1.0) and set(later.cfd_start) == {2027, 2028}
    assert sc[sc.support == "merchant"].mw.sum() == pytest.approx(621.0 + 588.0, abs=1.0)
    assert (t.cfd_start[t.support != "cfd"] == 0).all()
    assert (t.support_end[t.support == "cfd"] == t.cfd_start[t.support == "cfd"] + 14).all()


def test_the_model_reads_contract_start_years(model):
    later = [p for p in model.plants if p.route == "initial" and p.support == "cfd" and p.cfd_start > 2025]
    assert later and all(p.scheme(2025) is None and p.scheme(p.cfd_start) == "cfd" for p in later)
    t = pd.read_csv(FLEET / "fleet_2025.csv", keep_default_na=False)
    for tech in ("wind_offshore", "wind_onshore", "solar"):
        share = t[(t.tech == tech) & (t.support == "cfd") & (t.cfd_start > 2025)].share.sum()
        mw = sum(p.mw for p in later if p.tech == tech)
        assert mw == pytest.approx(share * INITIAL_FLEET_MW[tech], rel=1e-5)


def test_pipeline_is_at_most_the_unbuilt_lccc_contracts():
    bf = _build_fleet()
    u = bf.contracts(bf.lccc_units(), 2025)
    pipe = PyPSAGBData().pipeline_table(2025)
    not_generating = u.first_generation.isna() | (u.first_generation > pd.Timestamp("2025-12-31"))
    unbuilt = u[not_generating].groupby(["cfd_round", "tech"]).mw.sum()     # an upper bound
    for (rnd, tech), mw in pipe.groupby(["cfd_round", "tech"]).mw.sum().items():
        assert mw <= unbuilt.get((rnd, tech), 0.0) + 0.1, (rnd, tech)
    # Hornsea 4 (AR6, 2,400 MW) was terminated in 2025
    assert pipe[(pipe.cfd_round == "AR6") & (pipe.tech == "wind_offshore")].mw.sum() < 2600


def test_cfd_negative_price_rules_by_round():
    """paid_negative: 0 AR4+ (never paid at negative prices), 1 investment contracts and AR1 (always paid),
    2 AR2-3 (not paid in runs of 6+ negative hours; BEIS 2020)."""
    t = pd.read_csv(FLEET / "fleet_2025.csv")
    cfd = t[t.support == "cfd"]
    assert set(cfd.paid_negative) <= {0, 1, 2}
    assert cfd[(cfd.tech == "wind_offshore") & (cfd.paid_negative == 2)].mw.sum() > 3000   # Moray East, Hornsea 2, Triton Knoll
