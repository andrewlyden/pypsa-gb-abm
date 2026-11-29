"""Agents: generation companies (operate, bid, invest) and their plants.

Generation companies are Mesa agents (https://mesa.readthedocs.io): they are registered with the
model, and a Mesa ``DataCollector`` records a panel of every firm in every year
(``GBMarketModel.firm_panel``). The model, not a Mesa scheduler, orders the phases of the year.
Households are held as arrays in ``ukabm.multienergy.HeatModule`` for speed, not as Mesa agents;
the government and the system operator are in ``ukabm.institutions``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import mesa

from . import decisions
from .config import MERCHANT_UPLIFT, TECHS, hurdle_rate
from .observations import PlantView, validate

AgentBase = mesa.Agent


def support_scheme(support, strike, cfd_end, ro_end, year, cfd_start=0):
    """See Plant.scheme."""
    if support == "ro" and year <= ro_end:
        return "ro"
    if cfd_start <= year <= cfd_end and (support == "cfd" or (support == "ro" and strike > 0)):
        return "cfd"
    return None


@dataclass
class Plant:
    pid: int
    owner: "GenCo"
    tech: str
    zone: str
    mw: float
    online: int                  # first year of operation
    retire: int                  # last year of operation
    support: str = "merchant"    # merchant | cfd | ro
    strike: float = 0.0          # CfD strike GBP/MWh
    cfd_end: int = 0
    cm_price: float = 0.0        # GBP/kW/yr
    cm_start: int = 0            # first delivery year of the CM agreement (paid cm_start..cm_end)
    cm_end: int = 0
    ro_end: int = 0              # last year of Renewables Obligation support
    cm_legacy: dict = field(default_factory=dict)        # {delivery year: GBP/kW} agreements pre-dating the model
    # one-year agreements won in the model's auctions: {delivery year: (GBP/kW, share of the plant)}.
    # Kept by delivery year because a plant holds up to four at once (T-4 auctions for the next four
    # years); cm_price/cm_start/cm_end hold the single multi-year agreement of a new-build plant.
    cm_years: dict = field(default_factory=dict)
    loss_years: int = 0
    history: list = field(default_factory=list)          # (year, profit incl. support and CM)
    energy_history: list = field(default_factory=list)   # (year, profit excl. CM payments)
    availability: float | None = None   # overrides Tech.availability (e.g. legacy AGR fleet)
    efficiency: float | None = None     # overrides Tech.efficiency (e.g. older CCGT fleet)
    route: str = "initial"              # how it came about: initial | pipeline | cfd | cm | merchant
    must_run: bool = False              # heat-led CHP: runs whatever the power price (fleet support "chp")
    cfd_paid_negative: bool = False     # CfD of the investment contracts or rounds 1-3: paid at negative prices
    ppa_price: float = 0.0              # README item 59: PPA price (GBP/MWh of output), buyer and last year
    ppa_buyer: str = ""
    ppa_end: int = 0
    # first year the CfD pays (0: from the start). A plant built before its contract starts is merchant
    # until then (scripts/build_fleet.py: Seagreen, Moray West, Dogger Bank A in 2025)
    cfd_start: int = 0

    def active(self, year):
        return self.online <= year <= self.retire

    def scheme(self, year):
        """The support that pays the plant in *year*: "ro", "cfd" or None. A plant on the Renewables
        Obligation that also has a strike and a CfD end year moves to that CfD when its certificates
        end (the biomass conversions; config.BIOMASS_CFD). A CfD plant before its contract's first
        year (cfd_start) is merchant: None."""
        return support_scheme(self.support, self.strike, self.cfd_end, self.ro_end, year, self.cfd_start)

    def supported(self, year):
        """True while a CfD or the Renewables Obligation still pays the plant in *year*."""
        return self.scheme(year) is not None

    def cm_share(self, year):
        """Share of the plant under a Capacity Market agreement for delivery *year* (0 to 1)."""
        if year in self.cm_legacy or (self.cm_start <= year <= self.cm_end and self.cm_end > 0):
            return 1.0
        return self.cm_years.get(year, (0.0, 0.0))[1]

    def cm_held(self, year):
        """True if a Capacity Market agreement covers delivery *year*, for all or part of the plant."""
        return self.cm_share(year) > 0

    def cm_payment_price(self, year):
        """GBP per de-rated kW of the whole plant paid for delivery *year*: the agreement price times
        the share of the plant that holds it (0 without an agreement)."""
        if year in self.cm_legacy:
            return self.cm_legacy[year]
        if self.cm_start <= year <= self.cm_end and self.cm_end > 0:
            return self.cm_price
        price, share = self.cm_years.get(year, (0.0, 0.0))
        return price * share

    def cm_award(self, year, price, share):
        """Record a one-year agreement for *share* of the plant at *price* for delivery *year*, added
        to any share it already holds for that year (a T-4 agreement topped up in the T-1)."""
        p0, s0 = self.cm_years.get(year, (0.0, 0.0))
        s = min(s0 + share, 1.0)
        if s > 0:
            self.cm_years[year] = ((p0 * s0 + price * (s - s0)) / s, s)


class InterconnectorTrader(AgentBase):
    """Holds capacity on one explicitly allocated interconnector (README item 61) and nominates flows
    before the day-ahead auction on its forecast of the spread. Decisions go through a DecisionMaker
    (``ic_nomination``); its profit is the realised spread on its flows less the cost of trading."""

    def __init__(self, model, market: str, decider=None):
        super().__init__(model)
        self.name = f"trader_{market}"
        self.market = market
        # traits the shared Observation carries (a trader holds no plant and builds nothing)
        self.wacc, self.expectation, self.markup, self.risk_aversion = 0.08, "adaptive", 0.0, 0.0
        self.budget, self.tech_preference, self.hurdle, self.merchant_uplift = 0.0, [], {}, 0.0
        self.decider = decisions.make(decider or "rules")
        self.profit_history = []
        self.panel = {}        # not a firm: no row in the firm panel

    def ic_nomination(self, year: int, trading_cost: float) -> dict:
        obs = self.model.observation(self, "ic_nomination", tech=self.market, year=year, srmc=trading_cost)
        return validate("ic_nomination", self.decider.ic_nomination(obs), obs)

    def step(self):
        pass


class ImbalanceTrader(AgentBase):
    """Traders without plant who take intraday positions against the imbalance they expect ("NIV chasing",
    docs/self_dispatch.md stage 2), one agent standing for the group. Decision ``niv_policy``; its profit
    is its position times the imbalance price less what it paid intraday, less the cost of trading."""

    def __init__(self, model, decider=None):
        super().__init__(model)
        self.name = "imbalance_traders"
        self.wacc, self.expectation, self.markup, self.risk_aversion = 0.08, "adaptive", 0.0, 0.0
        self.budget, self.tech_preference, self.hurdle, self.merchant_uplift = 0.0, [], {}, 0.0
        self.decider = decisions.make(decider or "rules")
        self.profit_history = []
        self.panel = {}

    def niv_policy(self, year: int) -> dict:
        obs = self.model.observation(self, "niv_policy", year=year)
        return validate("niv_policy", self.decider.niv_policy(obs), obs)

    def step(self):
        pass


class Supplier(AgentBase):
    """An electricity supplier with a share of GB demand (README item 59). It hedges next year's demand
    forward and contracts PPAs with new wind and solar (decision ``hedge_policy``), and chooses its day-ahead
    demand position and how much of an integrated group's hedge it meets internally (``supply_policy``,
    docs/self_dispatch.md stage 3); its reward is the profit and loss of those hedges (the retail margin is
    not modelled)."""

    def __init__(self, model, name, share, risk_aversion=0.1, decider=None):
        super().__init__(model)
        self.name, self.share = name, share
        self.wacc, self.expectation, self.markup, self.risk_aversion = 0.08, "adaptive", 0.0, risk_aversion
        self.budget, self.tech_preference, self.hurdle, self.merchant_uplift = 0.0, [], {}, 0.0
        self.decider = decisions.make(decider or "rules")
        self.panel = {}
        self.pnl = {}             # year -> GBP from forwards and PPAs

    def hedge_policy(self, year: int) -> dict:
        obs = self.model.observation(self, "hedge_policy", year=year, share=self.share)
        return validate("hedge_policy", self.decider.hedge_policy(obs), obs)

    def supply_policy(self, year: int) -> dict:
        """Self-dispatch stage 3 (docs/self_dispatch.md): its day-ahead long position and internal hedging."""
        obs = self.model.observation(self, "supply_policy", year=year, share=self.share)
        return validate("supply_policy", self.decider.supply_policy(obs), obs)

    def step(self):
        pass


class GenCo(AgentBase):
    """A generation company.

    Heterogeneity: hurdle rate (WACC), expectation strategy (myopic / adaptive / carbon-optimist),
    strategic bid mark-up on thermal plant, risk aversion (NPV haircut), annual capex budget.
    Decisions are delegated to a ``decisions.DecisionMaker`` (default: the original rules).
    """

    def __init__(self, model, name, wacc=0.08, expectation="myopic", markup=0.0,
                 risk_aversion=0.1, budget_gbp=3e9, tech_preference=None, decider=None, tech_hurdle=True):
        super().__init__(model)
        self.name = name
        self.wacc = wacc
        # required return by technology (config.HURDLE_RATE shifted by the firm's cost of capital) and
        # the uplift for merchant revenue; tech_hurdle False: one rate, the firm's WACC (idealised capital)
        self.hurdle = {t: hurdle_rate(t, wacc) for t in TECHS} if tech_hurdle else {}
        self.merchant_uplift = MERCHANT_UPLIFT if tech_hurdle else 0.0
        self.expectation = expectation
        self.markup = markup
        self.risk_aversion = risk_aversion
        self.budget = budget_gbp
        self.tech_preference = tech_preference or list(TECHS)
        self.profit_history = []
        self.decider = decisions.make(decider or "rules")
        self.panel = {}        # this year's row of the firm panel (GBMarketModel._firm_rows)

    # ------------------------------------------- decisions (see ukabm.decisions)
    # The GenCo builds an Observation (ukabm.observations) of what it may know, asks its decision maker,
    # and checks the answer against the decision's action space. The decision maker never sees the model.
    def _decide(self, kind, **fields):
        obs = self.model.observation(self, kind, **fields)
        return validate(kind, getattr(self.decider, kind)(obs), obs)

    def offer_price(self, plant: Plant, srmc: float, year: int) -> float:
        return self._decide("offer_price", plant=PlantView.of(plant, with_history=False), srmc=srmc, year=year)

    def expected_carbon(self, year):
        return self._decide("expected_carbon", year=year)

    def decide_investment(self, forecast, ppa=None):
        """Merchant investment: (tech, MW, NPV per MW) or None; with a fourth element "ppa" when built on
        a PPA. *ppa*: the PPA market's terms (discount, MWh a year still wanted), README item 59."""
        return self._decide("merchant_investment", forecast=forecast, ppa=ppa)

    def forward_policy(self, year: int) -> dict:
        return self._decide("forward_policy", year=year)

    def cfd_bid(self, tech: str, forecast) -> float | None:
        return self._decide("cfd_bid", tech=tech, forecast=forecast)

    def reserve_offer(self, plant: Plant, holding_cost: float, year: int) -> float:
        return self._decide("reserve_offer", plant=PlantView.of(plant, with_history=False), tech=plant.tech,
                            holding_cost=holding_cost, year=year)

    def commitment_policy(self, tech: str, year: int) -> dict:
        return self._decide("commitment_policy", tech=tech, year=year)

    def da_position(self, tech: str, year: int) -> dict:
        return self._decide("da_position", tech=tech, year=year)

    def exchange_policy(self, tech: str, year: int) -> dict:
        return self._decide("exchange_policy", tech=tech, year=year)

    def bm_policy(self, tech: str, year: int) -> dict:
        return self._decide("bm_policy", tech=tech, year=year)

    def bm_markup(self, tech: str, year: int, market: dict) -> float:
        return self._decide("bm_markup", tech=tech, year=year, bm_market=market)

    def intraday_policy(self, tech: str, year: int) -> dict:
        return self._decide("intraday_policy", tech=tech, year=year)

    def closure(self, plant, expected_margin_per_kw: float, year: int) -> bool:
        """Close *plant* at the end of *year*? (decision ``closure``)"""
        d = self._decide("closure", plant=PlantView.of(plant), tech=plant.tech, margin_per_kw=expected_margin_per_kw,
                         year=year)
        return float(d["close"]) >= 0.5

    def cm_bid(self, plant_or_tech, expected_margin_per_kw: float, new: bool) -> float:
        if new:
            return self._decide("cm_bid", tech=plant_or_tech, margin_per_kw=expected_margin_per_kw, new=True)
        return self._decide("cm_bid", plant=PlantView.of(plant_or_tech), tech=plant_or_tech.tech,
                            margin_per_kw=expected_margin_per_kw, new=False)

    # ------------------------------------------------------------- helpers
    def npv_per_mw(self, tech: str, margin_per_mw_yr: float, rate: float | None = None) -> float:
        r = self.hurdle.get(tech, self.wacc) + self.merchant_uplift if rate is None else rate
        return decisions.npv_per_mw(tech, margin_per_mw_yr, r, self.model.year + TECHS[tech].lead_time)

    def step(self):  # Mesa hook; model orchestrates phases explicitly
        pass
