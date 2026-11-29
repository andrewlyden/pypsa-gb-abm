"""Balancing Mechanism offers from behaviour: water values and the pay-as-bid equilibrium (ukabm.bm_equilibrium)."""
import numpy as np
import pytest

from ukabm.bm_equilibrium import equilibrium, pay_as_bid_markup, residual_acceptance, stack, storage_water_values


def _decide(k, g, prices, accepted):
    return pay_as_bid_markup(g["cost"], prices, accepted, g["grid"])


def test_water_value_lies_between_the_days_cheap_and_dear_prices():
    day = np.r_[np.full(6, 20.0), np.full(12, 60.0), np.full(6, 100.0)]
    lam = storage_water_values(np.tile(day, 3), p_mw=100.0, hours=2.0, eff=0.81)
    assert lam.shape == (72,) and np.isfinite(lam).all()
    assert 20.0 <= np.median(lam) <= 100.0


def test_residual_acceptance_counts_only_competitors_ahead():
    P = np.array([[30.0, 50.0]])
    Q = np.array([[100.0, 100.0]])
    Ps, cum = stack(P, Q)
    # group at 40 with 100 MW, need 150: the 30 offer goes first, the group gets the remaining 50
    acc = residual_acceptance(Ps, cum, np.array([999.0]), np.array([100.0]), np.array([150.0]),
                              np.array([[40.0, 60.0]]), "offer")
    assert acc[0, 0] == pytest.approx(50.0) and acc[0, 1] == pytest.approx(0.0)


def test_competition_lowers_markups_against_a_monopoly():
    H = 200
    need = np.random.default_rng(0).uniform(50, 250, H)
    fringe_P, fringe_Q = np.full((H, 1), 60.0), np.full((H, 1), 1000.0)
    grid = np.linspace(0, 0.6, 31)
    mono, _ = equilibrium([dict(cost=np.full(H, 40.0), vol=np.full(H, 200.0), mode="share", grid=grid)],
                          fringe_P, fringe_Q, need, "offer", _decide)
    duo, _ = equilibrium([dict(cost=np.full(H, 40.0), vol=np.full(H, 100.0), mode="share", grid=grid)
                          for _ in range(2)], fringe_P, fringe_Q, need, "offer", _decide)
    assert mono[0] == pytest.approx(0.5, abs=0.02)          # up to the fringe's price
    assert duo.max() < mono[0]


def test_bid_side_markups_are_discounts():
    H = 100
    need = np.full(H, 150.0)
    m, _ = equilibrium([dict(cost=np.full(H, 50.0), vol=np.full(H, 200.0), mode="abs", grid=np.linspace(0, 40, 41))],
                       np.full((H, 1), 20.0), np.full((H, 1), 1000.0), need, "bid", _decide)
    # a monopoly bidder pays as little as it can while still being taken ahead of the 20 bids: discount up to 30
    assert 25.0 <= m[0] <= 30.0
