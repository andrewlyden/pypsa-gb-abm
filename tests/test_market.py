import numpy as np

from ukabm.config import SCARCITY_STEPS
from ukabm.market import Block, clear, scarcity_markup, storage_arbitrage, valley_fill


def test_merit_order_price_and_dispatch():
    d = np.array([50.0, 150.0, 260.0])
    blocks = [Block(1, 10.0, 100.0), Block(2, 50.0, 100.0), Block(3, 90.0, 50.0)]
    p, disp, uns = clear(d, blocks, voll=1000, scarcity_on=False)
    assert list(p) == [10.0, 50.0, 1000.0]
    assert np.allclose(disp.sum(1), [50, 150, 250])
    assert np.allclose(uns, [0, 0, 10])


def test_hourly_varying_offer_prices():
    d = np.array([100.0, 100.0])
    blocks = [Block(1, np.array([10.0, 90.0]), 100.0), Block(2, 50.0, 100.0)]
    p, disp, _ = clear(d, blocks, scarcity_on=False)
    assert list(p) == [10.0, 50.0]
    assert np.allclose(disp[:, 0], [100, 0])


def test_storage_buys_low_sells_high():
    price = np.tile(np.r_[np.full(12, 10.0), np.full(12, 100.0)], 2)
    net = storage_arbitrage(price, 10.0, 2, 0.9)
    assert (price * net).sum() > 0
    assert net.min() == -10.0


def test_valley_fill_conserves_energy():
    sig = np.tile(np.r_[np.arange(12), np.arange(12)[::-1]], 3).astype(float)
    load = valley_fill(np.array([30.0, 30.0, 30.0]), sig, 10.0)
    assert np.isclose(load.sum(), 90.0, rtol=1e-3)
    assert load.max() <= 10.0 + 1e-9


def test_negative_marginal_offer_gives_a_negative_price():
    # no floor at zero (README item 30): must-run and CfD plant offering below zero set the price
    d = np.array([80.0, 150.0])
    blocks = [Block(1, -50.0, 100.0), Block(2, 40.0, 100.0)]
    p, disp, _ = clear(d, blocks, scarcity_on=False)
    assert list(p) == [-50.0, 40.0]
    assert np.allclose(disp[0], [80.0, 0.0])
    # also with the stepped mark-up, which is zero at a large margin
    adder = scarcity_markup(np.array([30000.0, 30000.0]), SCARCITY_STEPS)
    p2, _, _ = clear(d, blocks, adder=adder)
    assert list(p2) == [-50.0, 40.0]


def test_scarcity_markup_steps():
    margin = np.array([25000.0, 19999.0, 15000.0, 7000.0, 5000.0, 1500.0, 500.0, -2000.0])
    m = scarcity_markup(margin, SCARCITY_STEPS)
    steps = dict(SCARCITY_STEPS)
    assert m[0] == 0.0                                   # above the first step
    assert m[1] == steps[20000.0]
    assert m[2] == steps[20000.0]                        # 15000 is not below the 15000 step
    assert m[3] == steps[8000.0] and m[4] == steps[6000.0] and m[5] == steps[2000.0]
    assert m[6] == m[7] == steps[1000.0]                 # the deepest step, also for a negative margin
    assert (np.diff(m) >= 0).all()                       # the mark-up rises as the margin falls
    # in clearing, the mark-up is added to the merit-order price and capped at VoLL
    d = np.array([100.0, 100.0])
    p, _, _ = clear(d, [Block(1, 50.0, 200.0)], voll=1000.0, adder=np.array([10.0, 5000.0]))
    assert list(p) == [60.0, 1000.0]
