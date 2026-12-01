"""Constraint actions from behaviour: the pay-as-bid equilibrium within a zone (docs/self_dispatch.md)."""
import logging
import warnings
from types import SimpleNamespace

import numpy as np

from ukabm import GBMarketModel

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


def _zone(m, owners, S=48):
    """Zone S needs 150-250 MW of turn-up each hour; two 200 MW CCGTs there (owners given) offer at 80; zone N
    has 300 MW of wind turned down at a bid of -40."""
    plants = [SimpleNamespace(pid=1, zone="N", tech="wind_onshore", owner=m.gencos[0]),
              SimpleNamespace(pid=2, zone="S", tech="ccgt", owner=owners[0]),
              SimpleNamespace(pid=3, zone="S", tech="ccgt", owner=owners[1])]
    blocks = [SimpleNamespace(key=p.pid) for p in plants]
    sched = np.tile([300.0, 0.0, 0.0], (S, 1))
    avail = np.tile([300.0, 200.0, 200.0], (S, 1))
    offers = np.tile([0.0, 80.0, 80.0], (S, 1))
    bids = np.tile([-40.0, 70.0, 70.0], (S, 1))
    need = np.random.default_rng(1).uniform(150, 250, S)
    up = np.zeros((S, 3))
    up[:, 1] = np.minimum(need, 200.0)
    up[:, 2] = need - up[:, 1]
    down = np.zeros((S, 3))
    down[:, 0] = need
    return m._constraint_equilibrium(2025, plants, blocks, sched, avail, offers, bids, dict(up=up, down=down), None)


def test_one_owner_marks_up_more_than_two():
    m = GBMarketModel(end=2025, network_every=0)
    o_mono, _ = _zone(m, [m.gencos[1], m.gencos[1]])
    o_duo, _ = _zone(m, [m.gencos[1], m.gencos[2]])
    assert o_mono[:, 1].mean() > o_duo[:, 1:].mean() >= 80.0 - 1e-9


def test_tclc_holds_constraint_bids_at_cost():
    m = GBMarketModel({"policy": {"bm_tclc": True}}, end=2025, network_every=0)
    _, b_reg = _zone(m, [m.gencos[1], m.gencos[2]])
    assert np.allclose(b_reg[:, 0], -40.0)
    m2 = GBMarketModel(end=2025, network_every=0)          # default: not binding up front
    _, b_free = _zone(m2, [m2.gencos[1], m2.gencos[2]])
    assert b_free[:, 0].mean() <= -40.0                    # the wind farm asks NESO for more to turn down
