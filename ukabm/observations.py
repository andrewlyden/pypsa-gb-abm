"""What a generation company may know when it decides (README roadmap item 34).

A decision maker (``ukabm.decisions``) receives an ``Observation``, not the model. The observation holds

* ``traits``: the firm's own characteristics and the budget it has left this year;
* ``own``: views of the firm's own plants (no link back to the model or to other firms' plants);
* ``market``: public information and analysis tools. Public information is the year, the published
  policy (carbon price path, caps, scheme switches), last year's hourly prices and the latest auction
  results. The tools turn a price series into a technology's expected margin, give capacity factors,
  and give the model's long-horizon price forecasts; they use only public information (published fuel
  and carbon paths, the CfD and CM registers of committed plant). The seeded random generator is passed
  so that decisions stay reproducible;
* decision-specific fields (``forecast``, ``tech``, ``plant``, ``srmc``, ``margin_per_kw``, ``new``,
  ``year``, ``options``).

Each decision also has a declared action space (``ACTIONS``), and ``validate`` checks what a decision
maker returns against it. ``Observation.to_dict`` gives a JSON-safe summary (arrays summarised) for logs
and LLM prompts. Rewards for learning agents come through ``DecisionMaker.learn`` (realised profit per
firm and plant, once a year after settlement).

The tools are a deliberate boundary rather than a sandbox: they are closures over the model, so code
that introspects them could reach it. Decision makers must use only the observation's public fields
and tools. Today's price forecasts are the model's own (perfect knowledge of the committed pipeline and
the published paths); firms' own, imperfect forecasts are roadmap item 36.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import numpy as np

# ----------------------------------------------------------------------------- views


@dataclass(frozen=True)
class Traits:
    """The firm's own characteristics."""
    name: str
    wacc: float
    expectation: str
    markup: float
    risk_aversion: float
    budget: float
    budget_left: float
    tech_preference: tuple
    hurdle: dict = field(default_factory=dict)   # technology -> required return with contracted revenue
    merchant_uplift: float = 0.0                 # added to the required return of a merchant project

    def rate(self, tech: str, contracted: bool = False) -> float:
        """The firm's required return on a *tech* project: the technology's hurdle rate shifted by the
        firm's own cost of capital, plus the merchant uplift unless the revenue is contracted. Firms
        without technology hurdle rates (idealised capital) use their WACC for everything."""
        return self.hurdle.get(tech, self.wacc) + (0.0 if contracted else self.merchant_uplift)


@dataclass(frozen=True)
class PlantView:
    """One of the firm's own plants, as the firm sees it."""
    pid: int
    tech: str
    zone: str
    mw: float
    online: int
    retire: int
    support: str
    strike: float
    cfd_end: int
    ro_end: int
    cm_price: float
    cm_start: int
    cm_end: int
    efficiency: float | None
    availability: float | None
    history: tuple = ()
    energy_history: tuple = ()
    cfd_paid_negative: bool = False
    ppa_price: float = 0.0             # fixed-price pay-as-produced PPA (README item 59), GBP/MWh
    ppa_end: int = 0
    cfd_start: int = 0                 # first year the CfD pays (0: from the start)
    must_run: bool = False             # heat-led CHP part of a CCGT (runs whatever the power price)

    def scheme(self, year):
        """The support that pays the plant in *year*: "ro", "cfd" or None (as Plant.scheme)."""
        from .agents import support_scheme
        return support_scheme(self.support, self.strike, self.cfd_end, self.ro_end, year, self.cfd_start)

    @classmethod
    def of(cls, p, with_history: bool = True) -> "PlantView":
        return cls(p.pid, p.tech, p.zone, p.mw, p.online, p.retire, p.support, p.strike, p.cfd_end,
                   p.ro_end, p.cm_price, p.cm_start, p.cm_end, p.efficiency, p.availability,
                   tuple(p.history) if with_history else (), tuple(p.energy_history) if with_history else (),
                   getattr(p, "cfd_paid_negative", False),
                   float(p.ppa_price or 0.0) if getattr(p, "ppa_buyer", "") else 0.0,
                   int(p.ppa_end or 0) if getattr(p, "ppa_buyer", "") else 0,
                   int(getattr(p, "cfd_start", 0) or 0), bool(getattr(p, "must_run", False)))


@dataclass(frozen=True)
class MarketInfo:
    """Public information and analysis tools (see the module docstring)."""
    year: int
    policy: Any                      # ukabm.config.Policy (published rules; no link to the model)
    banned_techs: tuple
    last_price: np.ndarray | None    # last year's hourly prices (read-only copy)
    cm_clearing: float               # last T-4 clearing price, GBP/kW/yr
    cfd_clearing: dict               # last CfD round's clearing strike per technology
    rng: Any                         # the model's seeded generator (draw only from this)
    capacity_factor: Callable[[str], float]
    cf_profile: Callable[[str], Any]
    expected_margin: Callable[..., float]    # (tech, price, **kw) -> GBP/MW/yr for this firm
    forecast_horizons: Callable[[], dict]    # {year: hourly price} at t+8 and t+13


@dataclass(frozen=True)
class Observation:
    kind: str
    traits: Traits
    market: MarketInfo
    own: tuple = ()                  # PlantView of the firm's plants (investment and auction decisions)
    forecast: np.ndarray | None = None
    tech: str | None = None
    plant: PlantView | None = None
    srmc: float | None = None
    margin_per_kw: float | None = None
    new: bool | None = None
    year: int | None = None
    options: tuple = ()              # candidate actions where the action space is a choice
    holding_cost: float | None = None   # GBP/MW/h, the plant's own cost of holding reserve (reserve_offer)
    ppa: tuple | None = None         # (discount, MWh a year still wanted) of the PPA market (merchant_investment)
    # bm_markup (docs/self_dispatch.md): the firm's residual demand in the Balancing Mechanism for one of its
    # technologies: {"side", "mode", "grid", "cost" [H], "prices" [H, M] (its price at each markup in grid),
    # "accepted" [H, M] (MW NESO would accept at that price, given the competitors' current offers)}
    bm_market: dict | None = None
    share: float | None = None       # a supplier's share of GB demand (supply_policy, hedge_policy)

    def to_dict(self) -> dict:
        """JSON-safe summary: arrays as mean / percentiles, tools and the generator left out."""
        def arr(a):
            if a is None:
                return None
            a = np.asarray(a, dtype=float)
            return dict(mean=float(a.mean()), p05=float(np.percentile(a, 5)), p50=float(np.median(a)),
                        p95=float(np.percentile(a, 95)), max=float(a.max()))
        m = self.market
        return dict(kind=self.kind, traits=asdict(self.traits), year=m.year,
                    market=dict(last_price=arr(m.last_price), cm_clearing=m.cm_clearing,
                                cfd_clearing=dict(m.cfd_clearing), banned_techs=list(m.banned_techs),
                                carbon_price=m.policy.carbon_price(m.year)),
                    own=[dict(tech=p.tech, mw=p.mw, online=p.online, retire=p.retire, support=p.support,
                              last_profit=(p.history[-1][1] if p.history else None)) for p in self.own],
                    forecast=arr(self.forecast), tech=self.tech, srmc=self.srmc,
                    plant=None if self.plant is None else dict(tech=self.plant.tech, mw=self.plant.mw,
                                                               support=self.plant.support),
                    margin_per_kw=self.margin_per_kw, new=self.new, decision_year=self.year,
                    holding_cost=self.holding_cost, share=self.share,
                    options=list(self.options))


# ----------------------------------------------------------------------------- action spaces


@dataclass(frozen=True)
class Continuous:
    low: float
    high: float
    allow_none: bool = False         # None = abstain


@dataclass(frozen=True)
class Policy:
    """A strategy for the year, applied hour by hour by the market: named parameters, each within
    (low, high). Further keys are allowed (e.g. a learned table) and are passed to the market unchecked."""
    params: tuple                    # ((name, low, high), ...)


@dataclass(frozen=True)
class Choice:
    """One of the observation's ``options`` (or None for 'do nothing')."""
    allow_none: bool = True


ACTIONS = {
    "offer_price": Continuous(-1e4, 1e5),              # GBP/MWh
    "expected_carbon": Continuous(0.0, 1e4),           # GBP/t
    "merchant_investment": Choice(),                   # (tech, MW, NPV) with tech in options, or None
    "cfd_bid": Continuous(0.0, 1e4, allow_none=True),  # strike GBP/MWh, None = abstain
    "cm_bid": Continuous(0.0, 1e4),                    # GBP/kW/yr de-rated (capped by the auction)
    # whether an existing plant closes at the end of the year (1) or stays open (0)
    "closure": Policy((("close", 0.0, 1.0),)),
    # README items 56-57 (agent-based markets): a plant's offer to hold reserve or response, GBP/MW/h,
    # and a thermal technology's commitment strategy for the year (market.commitment_tranches):
    # bridge a gap at minimum stable output if its loss <= bridge_factor x start cost; offer minimum
    # stable output at offer - min_stable_discount x start cost / (min stable x gap hours)
    "reserve_offer": Continuous(0.0, 1e4),
    "commitment_policy": Policy((("bridge_factor", 0.0, 10.0), ("min_stable_discount", 0.0, 1.0))),
    # README item 58: how much of its forecast output a wind or solar owner sells day-ahead (position =
    # forecast x (1 + bias)), and how a firm offers its flexibility to NESO in the Balancing Mechanism
    # (offer = its day-ahead offer + offer_markup; bid = day-ahead offer - bid_discount; storage around
    # the day-ahead price)
    "da_position": Policy((("bias", -0.5, 0.5),)),
    # self-dispatch (docs/self_dispatch.md): the margin (GBP/MWh) a firm's ``obs.tech`` plant needs to
    # trade away from its own scheduled position on the day-ahead exchange: sell more above offer +
    # sell_margin, buy back (turn down) below offer - buyback_margin
    "exchange_policy": Policy((("sell_margin", 0.0, 1e3), ("buyback_margin", 0.0, 1e3))),
    # self-dispatch stage 2: an imbalance trader's position per GBP/MWh of expected spread between the
    # imbalance and day-ahead prices, its largest position, and the spread it needs before trading
    # the markup on a technology's cost of flexibility in the Balancing Mechanism (a share of the cost for
    # thermal plant, GBP/MWh otherwise), chosen against its residual demand (bm_market): one value for the year,
    # or an array with one value per hour (bm_market["period"] == "hour")
    "bm_markup": Continuous(0.0, 1e4),
    "niv_policy": Policy((("response_mw_per_gbp", 0.0, 1e3), ("cap_mw", 0.0, 1e4), ("trading_cost", 0.0, 1e3))),
    # (self-dispatch stage 2: offer_share and bid_share scale the offer; storage's markup and discount are
    # around the hour's day-ahead price)
    "bm_policy": Policy((("offer_markup", 0.0, 1e4), ("bid_discount", 0.0, 1e4), ("offer_share", 0.0, 5.0),
                         ("bid_share", 0.0, 5.0))),
    # intraday: the share of its expected deviation a wind or solar owner trades out intraday, and the
    # mark-ups at which a firm offers its flexibility in the intraday auction
    "intraday_policy": Policy((("trade_share", 0.0, 1.0), ("offer_markup", 0.0, 1e4), ("bid_discount", 0.0, 1e4))),
    # README item 61: an interconnector trader's strategy on an explicitly allocated link: hold and
    # nominate share x capacity towards the dearer market when the forecast spread exceeds threshold
    "ic_nomination": Policy((("threshold", 0.0, 500.0), ("share", 0.0, 1.0))),
    # README item 59: a supplier's hedging for next year (share of its expected demand bought forward,
    # share it holds on PPAs, the discount on expected capture value it asks of a PPA), and a GenCo's
    # share of its expected unsupported output sold forward
    "hedge_policy": Policy((("forward_share", 0.0, 1.5), ("ppa_share", 0.0, 1.0), ("ppa_discount", 0.0, 0.5))),
    "forward_policy": Policy((("sell_share", 0.0, 1.0),)),
    # self-dispatch stage 3: a supplier's day-ahead demand position, MW above its forecast (its long bias), and
    # the share of its integrated groups' forward hedge met inside the group from their own generation
    "supply_policy": Policy((("long_mw", -1e3, 1e3), ("internal_share", 0.0, 1.0))),
}


def validate(kind: str, action, obs: Observation):
    """Check *action* against the action space of *kind*; return it, or raise ValueError."""
    space = ACTIONS[kind]
    if action is None:
        if space.allow_none:
            return None
        raise ValueError(f"{kind}: None is not allowed")
    if isinstance(space, Policy):
        if not isinstance(action, dict):
            raise ValueError(f"{kind}: a policy is a dict of parameters, not {type(action).__name__}")
        for name, lo, hi in space.params:
            if name not in action:
                raise ValueError(f"{kind}: parameter {name!r} missing")
            x = float(action[name])
            if not np.isfinite(x) or not lo <= x <= hi:
                raise ValueError(f"{kind}: {name} = {x} outside [{lo}, {hi}]")
        return action
    if isinstance(space, Choice):
        tech = action[0]
        if tech not in obs.options:
            raise ValueError(f"{kind}: {tech!r} is not one of the options {obs.options}")
        return action
    if np.ndim(action) > 0:          # one value per hour (e.g. bm_markup by period)
        x = np.asarray(action, dtype=float)
        if not np.isfinite(x).all() or (x < space.low).any() or (x > space.high).any():
            raise ValueError(f"{kind}: values outside [{space.low}, {space.high}]")
        return action
    x = float(action)
    if not np.isfinite(x) or not space.low <= x <= space.high:
        raise ValueError(f"{kind}: {x} outside [{space.low}, {space.high}]")
    return action


@dataclass
class Outcome:
    """What a firm learns after settlement each year (the reward for learning agents)."""
    year: int
    profit: float                                     # GBP, all the firm's plants
    by_plant: dict = field(default_factory=dict)      # pid -> GBP
