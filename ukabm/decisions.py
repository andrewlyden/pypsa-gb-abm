"""Decision interface: every choice a generation company makes goes through a DecisionMaker.

The model asks the owning GenCo, and the GenCo asks its decision maker with an ``Observation``
(``ukabm.observations``): the firm's traits and own plants, public market information and analysis
tools, and the fields of the decision (forecast, technology, plant ...). A decision maker never sees the
model. Outputs are plain decisions (an offer price, an expected carbon price, a merchant investment, a
CfD strike bid, a CM bid, a reserve offer) or a policy for the year (a commitment strategy: named
parameters the market applies hour by hour), checked against the declared action space
(``observations.ACTIONS``).
After settlement each year ``learn`` receives the firm's realised profit (the reward for learning agents).

``RuleBased`` holds the model's original rules. Other implementations (government and system-operator
rules, Q-learning, LLM agents; README roadmap items 2, 5, 6, 24, 25) subclass ``DecisionMaker``,
override the decisions they make, inherit the rest, and are registered by name:

    register("my_logic", MyLogic)
    scenario["decision_logic"] = "my_logic"                          # every GenCo
    scenario["decision_logic"] = {"MerchantIPP": "my_logic"}         # named GenCos; others "rules"

Implementations must draw random numbers only from ``obs.market.rng`` so runs stay reproducible.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from .config import (DEFAULTS, CFD_FROM_AR4_OFFER, MERCHANT_RENEWABLE_OFFER, MUST_RUN_OFFER, RO_BANDS, STORAGE_TECHS,  # noqa: F401
                     TECHS, VRE_TECHS, capex_kw, fom_kw, SELF_DISPATCH, NIV_TRADING, REGO_PRICE)
from . import config as _config

if TYPE_CHECKING:  # pragma: no cover
    from .observations import Observation, Outcome


def npv_per_mw(tech: str, margin_per_mw_yr: float, rate: float, online: int | None = None) -> float:
    """NPV per MW of *tech* earning a flat annual margin (before FOM) over its life at *rate*, at the
    costs of a plant coming online in *online* (config.COST_PATHS; None: the reference costs)."""
    t = TECHS[tech]
    annuity = (1 - (1 + rate) ** -t.life) / rate
    return (margin_per_mw_yr - fom_kw(tech, online) * 1000) * annuity - capex_kw(tech, online, rate) * 1000


class DecisionMaker:
    """Interface. Each method is one decision; see ``RuleBased`` for the reference behaviour."""

    name = "base"

    def offer_price(self, obs: "Observation") -> float:
        """Day-ahead offer price (GBP/MWh) for ``obs.plant`` in ``obs.year``, given ``obs.srmc``."""
        raise NotImplementedError

    def expected_carbon(self, obs: "Observation") -> float:
        """The carbon price (GBP/t) the firm expects in ``obs.year``."""
        raise NotImplementedError

    def merchant_investment(self, obs: "Observation") -> tuple[str, float, float] | None:
        """One merchant investment (tech, MW, NPV GBP/MW) with tech in ``obs.options``, on the hourly
        ``obs.forecast`` price (t+3), or None."""
        raise NotImplementedError

    def cfd_bid(self, obs: "Observation") -> float | None:
        """Strike-price bid (GBP/MWh) for one block of ``obs.tech`` in this year's CfD round, or None."""
        raise NotImplementedError

    def cm_bid(self, obs: "Observation") -> float:
        """Capacity Market bid (GBP/kW/yr, de-rated): an existing plant (``obs.plant``, gross margin
        ``obs.margin_per_kw``) or one new-build block of ``obs.tech`` (``obs.new``)."""
        raise NotImplementedError

    def closure(self, obs: "Observation") -> dict:
        """Whether to close ``obs.plant`` at the end of ``obs.year``: ``{"close": 0 or 1}``. ``obs.margin_per_kw`` is
        the plant's expected gross margin (GBP/kW/yr, before fixed costs and excluding Capacity Market
        payments) over the coming years, on the model's forecasts with the closures already announced."""
        raise NotImplementedError

    def reserve_offer(self, obs: "Observation") -> float:
        """Offer (GBP/MW/h) to hold reserve or response on ``obs.plant`` in ``obs.year``; the plant's own
        holding cost is ``obs.holding_cost`` (README item 56)."""
        raise NotImplementedError

    def commitment_policy(self, obs: "Observation") -> dict:
        """Commitment strategy for the firm's ``obs.tech`` plant in ``obs.year`` (README item 57):
        ``{"bridge_factor": ..., "min_stable_discount": ...}`` (observations.ACTIONS)."""
        raise NotImplementedError

    def da_position(self, obs: "Observation") -> dict:
        """Day-ahead position of the firm's ``obs.tech`` (wind or solar) for ``obs.year``: ``{"bias": b}``,
        selling forecast x (1 + b) (README item 58)."""
        raise NotImplementedError

    def exchange_policy(self, obs: "Observation") -> dict:
        """Self-dispatch (docs/self_dispatch.md): ``{"sell_margin", "buyback_margin"}``, GBP/MWh the firm's
        ``obs.tech`` plant needs to trade away from its own scheduled position on the day-ahead exchange."""
        raise NotImplementedError

    def intraday_policy(self, obs: "Observation") -> dict:
        """Intraday strategy of the firm's ``obs.tech`` for ``obs.year``: ``{"trade_share", "offer_markup",
        "bid_discount"}`` (README item 58)."""
        raise NotImplementedError

    def bm_policy(self, obs: "Observation") -> dict:
        """Balancing Mechanism strategy of the firm's ``obs.tech`` for ``obs.year``:
        ``{"offer_markup": ..., "bid_discount": ...}`` (README item 58)."""
        raise NotImplementedError

    def ic_nomination(self, obs: "Observation") -> dict:
        """An interconnector trader's strategy on link ``obs.tech`` for ``obs.year``: ``{"threshold": GBP/MWh,
        "share": 0-1}`` (README item 61)."""
        raise NotImplementedError

    def bm_markup(self, obs: "Observation") -> float:
        """The markup on the firm's ``obs.tech`` cost of flexibility in the Balancing Mechanism for ``obs.year``,
        given its residual demand ``obs.bm_market`` (docs/self_dispatch.md, regime best_response)."""
        raise NotImplementedError

    def niv_policy(self, obs: "Observation") -> dict:
        """An imbalance trader's strategy for ``obs.year`` (docs/self_dispatch.md stage 2):
        ``{"response_mw_per_gbp", "cap_mw", "trading_cost"}``."""
        raise NotImplementedError

    def hedge_policy(self, obs: "Observation") -> dict:
        """A supplier's hedging for ``obs.year`` + 1 (README item 59)."""
        raise NotImplementedError

    def forward_policy(self, obs: "Observation") -> dict:
        """A GenCo's share of its expected unsupported output sold forward for ``obs.year`` + 1 (item 59)."""
        raise NotImplementedError

    def supply_policy(self, obs: "Observation") -> dict:
        """A supplier's supply book for ``obs.year`` (docs/self_dispatch.md stage 3): ``{"long_mw", "internal_share"}``,
        MW of day-ahead demand position above its forecast and the share of its integrated groups' forward
        hedge met inside the group."""
        raise NotImplementedError

    def learn(self, outcome: "Outcome") -> None:
        """Called once a year after settlement with the firm's realised profit. Default: nothing."""


class RuleBased(DecisionMaker):
    """The model's original decision rules (heterogeneous through the GenCo's traits)."""

    name = "rules"

    def offer_price(self, obs):
        p, plant, srmc, year = obs.market.policy, obs.plant, obs.srmc, obs.year
        roc = p.ro_value * RO_BANDS.get(plant.tech, 1.0)       # GBP/MWh of certificates
        scheme = plant.scheme(year)
        if plant.tech in VRE_TECHS or plant.tech == "hydro":   # by the terms of the support (config.RO_BANDS)
            # plus the REGO earned per MWh generated (config.REGO_PRICE)
            ys = sorted(REGO_PRICE)
            rego = float(REGO_PRICE[min(max(int(year), ys[0]), ys[-1])]) if year is not None else 0.0
            if scheme == "ro":
                return -roc - rego
            if scheme == "cfd":
                return -plant.strike - rego if plant.cfd_paid_negative else CFD_FROM_AR4_OFFER - rego
            if plant.ppa_end >= year and plant.ppa_price > 0:   # paid the PPA price per MWh generated
                return min(MERCHANT_RENEWABLE_OFFER, -plant.ppa_price) - rego
            return MERCHANT_RENEWABLE_OFFER - rego
        if plant.tech in ("other", "nuclear") or getattr(plant, "must_run", False):
            return MUST_RUN_OFFER           # waste, CHP and nuclear plant runs whatever the price
        if scheme == "ro":
            return srmc - roc               # fuelled RO plant (biomass): runs down to cost less the ROC value
        # a fuelled plant on a CfD offers at cost: its contract limits its output (config.CFD_MAX_LOAD_FACTOR),
        # which the market stage applies
        return srmc * (1.0 + obs.traits.markup)

    def reserve_offer(self, obs):
        return obs.holding_cost                # competitive: offer at the cost of holding

    def ic_nomination(self, obs):
        # nominate the flow a coupled market would give on the trader's forecasts, requiring the spread
        # to cover the cost of trading across the link (losses and fees, config IC_SPREAD)
        return {"threshold": obs.srmc if obs.srmc is not None else 12.0, "share": 1.0}

    def bm_markup(self, obs):
        # pay-as-bid: an accepted offer is paid as offered, so choose the markup with the most profit, (price -
        # cost) x the MW NESO would accept at that price: hour by hour against the acceptance expected at gate
        # closure (bm_market["period"] "hour", bid-offer prices are set per settlement period), or one markup
        # summed over the year ("year")
        from .bm_equilibrium import pay_as_bid_markup
        b = obs.bm_market
        period = b.get("period")
        return pay_as_bid_markup(b["cost"], b["prices"], b["accepted"], b["grid"], per_hour=period in ("hour", "day"),
                                 block=24 if period == "day" else 1, extra=b.get("extra_profit"))

    def niv_policy(self, obs):
        # the measured response of balancing positions to the expected imbalance price (config.NIV_TRADING)
        return {k: float(NIV_TRADING[k]) for k in ("response_mw_per_gbp", "cap_mw", "trading_cost")}

    def hedge_policy(self, obs):
        # GB suppliers hedge most of next year's demand 12-18 months ahead; a modest PPA book
        return {"forward_share": 0.7, "ppa_share": 0.15, "ppa_discount": 0.10}

    def forward_policy(self, obs):
        return {"sell_share": 0.5}

    def supply_policy(self, obs):
        # contract the supplier's share of the measured long bias above forecast demand (config.SUPPLY_LONG_BIAS_MW);
        # an integrated group hedges its own supply book from its own generation first (config.INTEGRATED_SUPPLY;
        # ASSUMPTION: all of it, an upper bound, since CMA 2016 found integrated firms trade several times their
        # own volumes)
        return {"long_mw": float(obs.share or 0.0) * float(_config.SUPPLY_LONG_BIAS_MW), "internal_share": 1.0}

    def da_position(self, obs):
        return {"bias": 0.0}                   # sell the forecast

    def intraday_policy(self, obs):
        # trade out the whole expected deviation; offer flexibility as in balancing
        m = 5.0 if obs.tech in STORAGE_TECHS else 0.0
        return {"trade_share": 1.0, "offer_markup": m, "bid_discount": m}

    def bm_policy(self, obs):
        # under the published regime (Policy.bm_offer_regime): "observed", the levels observed in GB
        # (config.BM_OFFERS: gas plant offers at SRMC x 1.29, storage around the hour's price at the 2024
        # Elexon medians); "fundamentals", sourced technical and financial costs only (config.BM_FUNDAMENTALS);
        # "cost", cost-reflective. Shares scale the offer (storage: the hour's price)
        regime = getattr(obs.market.policy, "bm_offer_regime", "observed") if obs.market is not None else "observed"
        zero = {"offer_markup": 0.0, "bid_discount": 0.0, "offer_share": 0.0, "bid_share": 0.0}
        if regime == "cost":
            return zero
        if regime in ("fundamentals", "best_response"):
            f = _config.BM_FUNDAMENTALS
            if obs.tech in STORAGE_TECHS:
                eta = TECHS[obs.tech].efficiency
                pol = dict(zero, offer_share=1.0 / eta - 1.0, bid_share=1.0 - eta)
            else:
                pol = dict(zero, offer_markup=float(f["offer_markup"].get(obs.tech, 0.0)),
                           bid_share=float(f["bid_share"].get(obs.tech, 0.0)))
            # (under "best_response" these are the costs; the markup is the decision bm_markup)
            return pol
        o = _config.BM_OFFERS
        if obs.tech in o["storage"]:
            up, down = o["storage"][obs.tech]
            return dict(zero, offer_markup=up, bid_discount=down)
        # gas bids were not measured (FTI measured accepted offers): part-load efficiency, as in "fundamentals"
        return dict(zero, offer_share=float(o["offer_share"].get(obs.tech, 0.0)),
                    bid_share=float(_config.BM_FUNDAMENTALS["bid_share"].get(obs.tech, 0.0)))

    def exchange_policy(self, obs):
        # trade away from the position only when the price covers the cost of crossing the spread and the
        # exchange fee (config.SELF_DISPATCH)
        m = float(SELF_DISPATCH["half_spread"]) + float(SELF_DISPATCH["exchange_fee"])
        return {"sell_margin": m, "buyback_margin": m}

    def commitment_policy(self, obs):
        # bridge a gap when that costs less than a new start; bid minimum stable output down to the
        # price at which shutting down and restarting would cost the same
        return {"bridge_factor": 1.0, "min_stable_discount": 1.0}

    def expected_carbon(self, obs):
        p = obs.market.policy
        c = p.carbon_price(obs.year)
        if obs.traits.expectation == "carbon_optimist":
            return c * 1.3
        if obs.traits.expectation == "myopic":
            return p.carbon_price(obs.market.year)   # assumes today's price persists
        return c

    def merchant_investment(self, obs):
        """Evaluate the candidate techs (``obs.options``: investable, allowed, affordable) on the forecast
        price series; build one block of the best."""
        tr = obs.traits
        best = None
        for tech in obs.options:
            if tech in VRE_TECHS and obs.market.policy.cfd_enabled:
                continue  # VRE goes via CfD auction when CfD is available
            margin = obs.market.expected_margin(tech, obs.forecast)
            # cannibalisation haircut for VRE capture price and for own price impact
            npv = npv_per_mw(tech, margin * (1 - tr.risk_aversion), tr.rate(tech),
                             obs.market.year + TECHS[tech].lead_time)
            if npv > 0 and (best is None or npv > best[1]):
                best = (tech, npv)
        if best is None:
            return None
        return best[0], TECHS[best[0]].chunk_mw, best[1]

    def cfd_bid(self, obs):
        """Strike-price bid = levelised cost at the firm's required return on contracted revenue."""
        t = TECHS[obs.tech]
        online = obs.market.year + t.lead_time
        r = obs.traits.rate(obs.tech, contracted=True)
        crf = r / (1 - (1 + r) ** -t.life)
        cf = obs.market.capacity_factor(obs.tech)
        lcoe = (capex_kw(obs.tech, online, r) * 1000 * crf + fom_kw(obs.tech, online) * 1000) / (8760 * cf) + t.vom
        return lcoe * (1 + 0.05 * obs.market.rng.standard_normal())

    def closure(self, obs):
        # close when the plant is not expected to cover its avoidable fixed cost (FOM) going forward: the
        # economic exit test (sunk capital is ignored); the losses of past years only bring the question up
        return {"close": 1.0 if obs.margin_per_kw < fom_kw(obs.plant.tech, obs.plant.online) else 0.0}

    def cm_bid(self, obs):
        """Net missing money."""
        if obs.new:
            t = TECHS[obs.tech]
            w = obs.traits.rate(obs.tech, contracted=True)
            crf = w / (1 - (1 + w) ** -15)  # 15-year CM agreement
            online = obs.market.year + 4    # T-4 delivery year
            missing = capex_kw(obs.tech, online, w) * crf + fom_kw(obs.tech, online) - obs.margin_per_kw
            return max(missing, 0.0) / t.derating
        t = TECHS[obs.plant.tech]
        return max(fom_kw(obs.plant.tech, obs.plant.online) - obs.margin_per_kw, 0.0) / t.derating


REGISTRY: dict[str, type[DecisionMaker]] = {"rules": RuleBased}


def register(name: str, cls: type[DecisionMaker]) -> None:
    """Make *cls* selectable as ``scenario["decision_logic"] = name``."""
    if not (isinstance(cls, type) and issubclass(cls, DecisionMaker)):
        raise TypeError(f"{cls!r} is not a DecisionMaker subclass")
    REGISTRY[name] = cls


def make(spec) -> DecisionMaker:
    """A decision maker from a registered name, a DecisionMaker subclass or an instance."""
    if isinstance(spec, DecisionMaker):
        return spec
    if isinstance(spec, type) and issubclass(spec, DecisionMaker):
        return spec()
    if spec not in REGISTRY:
        raise KeyError(f"unknown decision logic {spec!r}; registered: {sorted(REGISTRY)}")
    return REGISTRY[spec]()


def for_genco(scenario: dict, genco_name: str) -> DecisionMaker:
    """The decision maker *scenario* assigns to the GenCo called *genco_name* (default: config.DEFAULTS)."""
    spec = scenario.get("decision_logic", DEFAULTS["decision_logic"])
    if isinstance(spec, dict):
        spec = spec.get(genco_name, DEFAULTS["decision_logic"])
    return make(spec)


class ExpectationBids(RuleBased):
    """Forward-looking firms: CfD bids from their own expectations (README roadmap item 3), and merchant
    or PPA investment, wind and solar included, on forecasts over the asset's life (item 4).

    The bid is the lowest strike at which the project meets the firm's hurdle rate:

        capex = PV_contract(strike x gen x (1 - basis) - FOM)  +  PV_tail(capture x gen - FOM)

    over a 20-year two-way CfD at the firm's required return on contracted revenue (the technology's
    hurdle rate shifted by the firm's cost of capital), then a merchant tail to the end of the asset's
    life at that rate plus the merchant uplift. The tail capture price is the firm's view:
    *myopic* firms take this year's capture price, *adaptive* firms the t+3 forecast less a 15 %
    cannibalisation haircut, *carbon optimists* the t+3 forecast without the haircut. Risk aversion adds
    a premium on the required revenue, and ±2 % noise (from ``model.rng``) stands for project-specific
    costs. A firm whose required strike is above the cap is excluded by the auction (it abstains).
    Withdrawal after winning needs cost uncertainty, which arrives with cost trajectories (item 19).
    """

    name = "expectations"
    CONTRACT_YEARS = 20
    BASIS = 0.02          # share of contracted output not paid the strike (curtailment, negative hours)
    HAIRCUT = 0.15        # adaptive firms' cannibalisation haircut on the forecast capture price

    def tail_capture(self, obs, tech=None, forecast=None):
        tech = tech or obs.tech
        forecast = obs.forecast if forecast is None else forecast
        cf = obs.market.cf_profile(tech)
        if obs.traits.expectation == "myopic" and obs.market.last_price is not None:
            price, haircut = obs.market.last_price, 0.0
        else:
            price = forecast
            haircut = 0.0 if obs.traits.expectation == "carbon_optimist" else self.HAIRCUT
        return float((price * cf).sum() / max(cf.sum(), 1e-9)) * (1 - haircut)

    def cfd_bid(self, obs):
        tech = obs.tech
        t = TECHS[tech]
        tr = obs.traits
        gen = 8760 * obs.market.capacity_factor(tech)             # MWh per MW per year
        n = min(self.CONTRACT_YEARS, t.life)
        rc = tr.rate(tech, contracted=True)                       # contracted years
        rm = tr.rate(tech)                                        # merchant tail
        a_contract = (1 - (1 + rc) ** -n) / rc
        a_tail = ((1 - (1 + rm) ** -t.life) / rm - (1 - (1 + rm) ** -n) / rm) if t.life > n else 0.0
        online = obs.market.year + t.lead_time
        capex = capex_kw(tech, online, rc) * 1000
        fom = fom_kw(tech, online) * 1000
        tail = max(self.tail_capture(obs) - t.vom, 0.0) * gen - fom
        need = capex + fom * a_contract - tail * a_tail          # PV the contract must cover
        strike = need / (a_contract * gen * (1 - self.BASIS)) + t.vom
        strike /= max(1 - 0.5 * tr.risk_aversion, 0.5)           # risk premium
        return strike * (1 + 0.02 * obs.market.rng.standard_normal())

    # ------------------------------------------------ merchant and PPA investment (roadmap item 4)
    PPA_YEARS = 15
    PPA_DISCOUNT = 0.10    # PPA price below the expected capture price (the offtaker's margin and risk)
    PPA_RATE_CUT = 0.015   # contracted revenue lowers the cost of capital by this much (= config.MERCHANT_UPLIFT)

    def margin_path(self, obs, tech, forecast=None):
        """Expected annual margin per MW at each forecast year: t+3 (the model's forecast) and the long
        horizons of ``market.forecast_horizons``. Battery services use the fleet in the pipeline."""
        mk = obs.market
        forecast = obs.forecast if forecast is None else forecast
        prices = {mk.year + 3: forecast, **mk.forecast_horizons()}
        online = mk.year + TECHS[tech].lead_time
        fleet = max(mk.year + 3, online)        # battery services: the fleet in the pipeline, not a horizon
        return {y: mk.expected_margin(tech, p, fleet_year=fleet, price_year=y, vre_haircut=0.0)
                for y, p in sorted(prices.items())}

    @staticmethod
    def path_npv(tech, path, online, rate, haircut=0.0, first=None):
        """NPV per MW of building *tech* coming online in *online*: margins interpolated linearly
        between the forecast years of *path* (flat outside), less FOM, over the asset life. *first*:
        optional (years, revenue per MW per year, rate) for a contracted first period."""
        t = TECHS[tech]
        ys = sorted(path)
        fom = fom_kw(tech, online) * 1000
        npv, df = -capex_kw(tech, online, rate) * 1000, 1.0
        for k in range(1, t.life + 1):
            year = online + k - 1
            if first is not None and k <= first[0]:
                df /= 1 + first[2]
                npv += (first[1] - fom) * df
            else:
                df /= 1 + rate
                margin = float(np.interp(year, ys, [path[y] for y in ys]))
                npv += (margin * (1 - haircut) - fom) * df
        return npv

    def merchant_investment(self, obs):
        """The best positive-NPV block on forecasts over the asset's life. Wind and solar may be built
        merchant or on a PPA alongside CfDs; other technologies as in RuleBased."""
        tr, year = obs.traits, obs.market.year
        best = None
        for tech in obs.options:
            t = TECHS[tech]
            path = self.margin_path(obs, tech)
            online = year + t.lead_time
            rate = tr.rate(tech)
            npv = self.path_npv(tech, path, online, rate, tr.risk_aversion)
            route = None
            if tech in VRE_TECHS:          # PPA: a fixed price on the t+3 capture value, then merchant
                # the PPA market's terms (README item 59): the suppliers' discount, while they want volume
                disc, room = obs.ppa if obs.ppa is not None else (self.PPA_DISCOUNT, float("inf"))
                need = TECHS[tech].chunk_mw * obs.market.capacity_factor(tech) * 8760
                if room >= need:
                    ppa = path[year + 3] * (1 - disc)
                    npv_ppa = self.path_npv(tech, path, online, rate, tr.risk_aversion,
                                            first=(self.PPA_YEARS, ppa, max(rate - self.PPA_RATE_CUT, 0.03)))
                    if npv_ppa > npv:
                        npv, route = npv_ppa, "ppa"
            if npv > 0 and (best is None or npv > best[1]):
                best = (tech, npv, route)
        if best is None:
            return None
        if best[2] == "ppa":
            return best[0], TECHS[best[0]].chunk_mw, best[1], "ppa"
        return best[0], TECHS[best[0]].chunk_mw, best[1]


REGISTRY["expectations"] = ExpectationBids
