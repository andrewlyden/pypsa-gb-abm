"""Technology costs and hurdle rates (README roadmap items 19, 44): config.TECHS against the cost table,
cost paths by online year, financing during construction, and the hurdle rates firms invest at."""
import csv
from pathlib import Path

import pytest

from ukabm.config import (BUILD_LAG, COST_PATHS, HURDLE_DEFAULT, HURDLE_RATE, MERCHANT_UPLIFT, REFERENCE_WACC,
                          TECHS, capex_kw, fom_kw, hurdle_rate)
from ukabm.observations import Traits

TABLE = Path(__file__).resolve().parents[1] / "data" / "parameters" / "cost_paths.csv"


def _rows():
    with open(TABLE, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_techs_equal_the_cost_table_at_2030():
    """config.TECHS holds DESNZ Electricity Generation Costs 2025 for projects online in 2030."""
    rows = [r for r in _rows() if int(r["online"]) == 2030]
    assert {r["tech"] for r in rows} >= {"wind_offshore", "wind_onshore", "solar", "ccgt", "ocgt", "gas_ccs",
                                         "h2_turbine"}
    for r in rows:
        t = TECHS[r["tech"]]
        assert t.capex == pytest.approx(float(r["capex"])), r["tech"]
        assert t.fom == pytest.approx(float(r["fom"])), r["tech"]
        assert t.vom == pytest.approx(float(r["vom"])), r["tech"]
        assert t.life == int(r["life"]), r["tech"]
        if r["efficiency"]:
            assert t.efficiency == pytest.approx(float(r["efficiency"])), r["tech"]


def test_cost_paths_by_online_year():
    for r in _rows():
        tech, online = r["tech"], int(r["online"])
        assert capex_kw(tech, online) == pytest.approx(float(r["capex"]))
        assert fom_kw(tech, online) == pytest.approx(float(r["fom"]))
    # linear between published years, flat before the first and after the last
    off = COST_PATHS["wind_offshore"]["capex"]
    assert capex_kw("wind_offshore", 2032.5) == pytest.approx(0.5 * (off[2030] + off[2035]))
    assert capex_kw("wind_offshore", 2026) == pytest.approx(off[2030])
    assert capex_kw("wind_offshore", 2060) == pytest.approx(off[max(off)])
    assert capex_kw("wind_offshore", 2040) < capex_kw("wind_offshore", 2030)      # costs fall
    # no online year: the reference value; a technology without a path keeps its TECHS value
    assert capex_kw("ccgt") == TECHS["ccgt"].capex and fom_kw("ccgt") == TECHS["ccgt"].fom
    assert "battery" not in COST_PATHS and capex_kw("battery", 2040) == TECHS["battery"].capex


def test_financing_during_construction_raises_capital_cost():
    for tech, lag in BUILD_LAG.items():
        assert lag > 0
        assert capex_kw(tech, 2030, 0.08) > capex_kw(tech, 2030)
        assert capex_kw(tech, 2030, 0.08) == pytest.approx(capex_kw(tech, 2030) * 1.08 ** lag)
        assert capex_kw(tech, 2030, 0.10) > capex_kw(tech, 2030, 0.08)               # dearer money, dearer plant
    assert capex_kw("hydro", None, 0.08) == TECHS["hydro"].capex                      # no build lag listed


def test_hurdle_rates():
    for tech in TECHS:
        contracted, merchant = hurdle_rate(tech, contracted=True), hurdle_rate(tech, contracted=False)
        assert contracted < merchant
        assert merchant - contracted == pytest.approx(MERCHANT_UPLIFT)
        assert contracted == pytest.approx(HURDLE_RATE.get(tech, HURDLE_DEFAULT))    # the reference firm
    # a firm's own cost of capital shifts every rate one for one; the rate never falls below 1 %
    assert hurdle_rate("solar", REFERENCE_WACC + 0.02) == pytest.approx(HURDLE_RATE["solar"] + 0.02)
    assert hurdle_rate("solar", -1.0) == 0.01
    assert HURDLE_RATE["solar"] < HURDLE_RATE["wind_offshore"]                        # CEPA (2025)


def test_traits_rate_adds_the_merchant_uplift():
    hurdle = {t: hurdle_rate(t, 0.10) for t in TECHS}
    tr = Traits("F", 0.10, "adaptive", 0.0, 0.0, 1e9, 1e9, ("ccgt",), hurdle, MERCHANT_UPLIFT)
    assert tr.rate("ccgt", contracted=True) == pytest.approx(hurdle["ccgt"])
    assert tr.rate("ccgt") == pytest.approx(hurdle["ccgt"] + MERCHANT_UPLIFT)
    ideal = Traits("F", 0.035, "adaptive", 0.0, 0.0, 1e9, 1e9, ("ccgt",))            # idealised capital
    assert ideal.rate("ccgt") == ideal.rate("ccgt", contracted=True) == 0.035
