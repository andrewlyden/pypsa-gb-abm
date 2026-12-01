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


# ------------------------------------------------------------------ per-period markups (bm_markup_period "hour")
def test_need_forecast_is_persistence_with_residual_spread():
    from ukabm.bm_equilibrium import need_scenarios
    rng = np.random.default_rng(1)
    x = np.zeros(2000)
    for h in range(1, 2000):
        x[h] = 0.9 * x[h - 1] + rng.normal(0, 50)
    need = np.clip(300 + x, 0, None)
    sc = need_scenarios(need)
    assert sc.shape == (2000, 5) and (sc >= 0).all()
    mid = sc[1:, 2]                                  # the median scenario follows last hour's need
    assert np.corrcoef(mid, need[:-1])[0, 1] > 0.99
    spread = sc[:, 4] - sc[:, 0]
    assert 0 < np.median(spread) < 2.6 * need.std()


def test_group_marks_up_more_in_hours_it_is_pivotal():
    """Hours in which the zone needs more than the rivals have (and the forecast sees it coming) carry higher
    markups than slack hours."""
    H = 240
    tight = (np.arange(H) // 24) % 2 == 0              # alternate days: tight, slack (persistent within a day)
    need = np.where(tight, 180.0, 40.0)
    groups = [dict(cost=np.full(H, 40.0), vol=np.full(H, 100.0), mode="share", grid=np.linspace(0, 0.6, 31))
              for _ in range(2)]
    dec = lambda k, g, p, acc: pay_as_bid_markup(g["cost"], p, acc, g["grid"], per_hour=True)
    m, _ = equilibrium(groups, np.full((H, 1), 60.0), np.full((H, 1), 1000.0), need, "offer", dec, per_hour=True)
    assert m.shape == (2, H)
    assert m[:, tight].mean() > m[:, ~tight].mean() + 0.1
    # one markup for the year: the old behaviour, a single number per group
    m1, _ = equilibrium(groups, np.full((H, 1), 60.0), np.full((H, 1), 1000.0), need, "offer", _decide)
    assert np.ndim(m1) == 1 and len(m1) == 2


def test_bm_markup_accepts_one_value_per_hour():
    from ukabm.observations import Observation, validate
    obs = Observation(kind="bm_markup", traits=None, market=None)
    assert len(validate("bm_markup", np.array([0.1, 0.2, 0.0]), obs)) == 3
    with pytest.raises(ValueError):
        validate("bm_markup", np.array([0.1, -0.2]), obs)


def test_daily_markup_is_one_price_per_day():
    """Block 24: one markup a day (GB CCGTs reprice a few times a day, not every period; Elexon BOD 2025)."""
    H, grid = 48, np.linspace(0, 1, 11)
    cost = np.full(H, 40.0)
    p = cost[:, None] * (1 + grid[None, :])
    acc = np.ones((H, len(grid)))
    acc[:24, 6:] = 0.0                 # day 1: accepted only up to a markup of 0.5
    m = pay_as_bid_markup(cost, p, acc, grid, per_hour=True, block=24)
    assert m.shape == (H,) and len(set(m[:24])) == 1 and len(set(m[24:])) == 1
    assert m[0] == 0.5 and m[24] == 1.0
