"""Decision interface (ukabm.decisions): default rules, custom decision makers, registry."""
import logging
import warnings

import pandas as pd
import pytest

from ukabm import GBMarketModel, get_scenario
from ukabm.decisions import REGISTRY, DecisionMaker, ExpectationBids, RuleBased, for_genco, make, register

warnings.filterwarnings("ignore")
logging.disable(logging.INFO)


class CountingRules(RuleBased):
    """The original rules, counting each decision."""
    name = "counting"

    def __init__(self):
        self.calls = {}

    def _count(self, k):
        self.calls[k] = self.calls.get(k, 0) + 1

    def merchant_investment(self, obs):
        self._count("merchant")
        return super().merchant_investment(obs)

    def cfd_bid(self, obs):
        self._count("cfd")
        return super().cfd_bid(obs)

    def cm_bid(self, obs):
        self._count("cm")
        return super().cm_bid(obs)


class NeverInvest(RuleBased):
    name = "never_invest"

    def merchant_investment(self, obs):
        return None


class Withholding(RuleBased):
    """Offers thermal plant at twice its cost: a strategic decision maker for the price test."""
    name = "withholding"

    def offer_price(self, obs):
        p = super().offer_price(obs)
        return 2 * obs.srmc if obs.plant.tech in ("ccgt", "ocgt", "biomass") else p


register("counting", CountingRules)
register("never_invest", NeverInvest)
register("withholding", Withholding)


def run(decision_logic=None, end=2026, seed=3, base="baseline"):
    sc = get_scenario(base)
    if decision_logic is not None:
        sc["decision_logic"] = decision_logic
    m = GBMarketModel(sc, seed=seed, end=end, network_every=0)
    return m, m.run()


@pytest.mark.slow
def test_default_is_expectations_and_explicit_logic_is_identical():
    # since November 2026 the default decision maker is "expectations" (config.DEFAULTS); the original
    # rules are the benchmark scenario legacy_rules
    m0, r0 = run(end=2025)
    assert all(type(g.decider) is ExpectationBids for g in m0.gencos)
    _, r1 = run("expectations", end=2025)
    pd.testing.assert_frame_equal(r0, r1)
    m2, r2 = run(base="legacy_rules", end=2025)
    assert all(type(g.decider) is RuleBased for g in m2.gencos)
    _, r3 = run("rules", base="legacy_rules", end=2025)
    pd.testing.assert_frame_equal(r2, r3)


@pytest.mark.slow
def test_counting_subclass_reproduces_rules_and_sees_every_decision():
    # a property of the original rules: pinned to the earlier configuration (legacy_rules)
    _, r0 = run(base="legacy_rules")
    m, r = run("counting", base="legacy_rules")
    pd.testing.assert_frame_equal(r0, r)          # same rules, same random draws
    calls = {}
    for g in m.gencos:
        assert isinstance(g.decider, CountingRules)
        for k, v in g.decider.calls.items():
            calls[k] = calls.get(k, 0) + v
    assert calls.get("merchant", 0) > 0 and calls.get("cfd", 0) > 0 and calls.get("cm", 0) > 0


def test_per_genco_assignment_and_separate_instances():
    m, _ = run({"Uniper": "never_invest", "OilMajors": "counting"}, end=2025)
    kinds = {g.name: type(g.decider) for g in m.gencos}
    assert kinds["Uniper"] is NeverInvest and kinds["OilMajors"] is CountingRules
    assert kinds["InfrastructureFunds"] is ExpectationBids                  # unnamed firms: the default
    deciders = [g.decider for g in m.gencos]
    assert len({id(d) for d in deciders}) == len(deciders)   # stateful learners need one each


@pytest.mark.slow
def test_offer_decisions_reach_the_market():
    _, r0 = run("rules", end=2025)
    _, r = run("withholding", end=2025)
    assert r.loc[2025, "price_mean"] > r0.loc[2025, "price_mean"] + 20


def test_registry_and_make():
    assert REGISTRY["rules"] is RuleBased
    d = Withholding()
    assert make(d) is d and isinstance(make(NeverInvest), NeverInvest)
    assert type(for_genco({}, "AnyCo")) is ExpectationBids                  # config.DEFAULTS
    assert type(for_genco({"decision_logic": {"AnyCo": "rules"}}, "AnyCo")) is RuleBased
    with pytest.raises(KeyError):
        make("no_such_logic")
    with pytest.raises(TypeError):
        register("bad", dict)
    with pytest.raises(NotImplementedError):
        DecisionMaker().cfd_bid(None)


def test_closure_is_forward_looking_and_sequential():
    """Plant that come up for closure (two loss-making years) close only if their expected margin going forward
    does not cover their fixed costs, and owners see the closures announced before them (GBMarketModel.closures)."""
    from ukabm import GBMarketModel
    from ukabm.config import fom_kw
    m = GBMarketModel({}, end=2026, network_every=0)
    m.year = 2025
    plants = m.active(2025)
    ccgt = [p for p in plants if p.tech == "ccgt"]
    for p in ccgt:
        p.loss_years = 2
        p.cm_agreements = getattr(p, "cm_agreements", {})
    held = [p for p in ccgt if any(p.cm_held(z) for z in range(2026, 2030))]
    free = [p for p in ccgt if p not in held]
    closed = m.closures(2025, plants)
    gone = [p for p in free if p.retire == 2025]
    assert all(p.retire > 2025 for p in held)                  # a Capacity Market agreement keeps the plant open
    assert closed == sum(p.mw for p in gone)
    if gone:                                                  # each closure was an owner's decision on its margin
        for row in m.closure_log:
            assert row["margin_kw"] < row["fom_kw"]
    # the earlier rule closes every plant that came up
    m2 = GBMarketModel({"closure_logic": "losses"}, end=2026, network_every=0)
    m2.year = 2025
    pl2 = m2.active(2025)
    c2 = [p for p in pl2 if p.tech == "ccgt"]
    for p in c2:
        p.loss_years = 2
    free2 = [p for p in c2 if not any(p.cm_held(z) for z in range(2026, 2030))]
    assert m2.closures(2025, pl2) == sum(p.mw for p in free2)
