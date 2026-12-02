from math import isclose, isfinite

import pytest

from portfolio import Market, Portfolio, Position
from scenarios import Scenario, ScenarioEngine, expiry_profile


def test_expiry_extrema_breakeven_and_unlimited_tail():
    spread = Portfolio([Position("call", 100, 0.1, entry_price=4),
                        Position("call", 110, 0.1, side="short", entry_price=1)])
    result = expiry_profile(spread, spread.entry_value)
    assert result.breakevens == (103,)
    assert result.max_pnl == 700
    assert result.min_pnl == -300

    short_call = Portfolio([Position("call", 100, 0.1, side="short", entry_price=4)])
    profile = expiry_profile(short_call, short_call.entry_value)
    assert profile.breakevens == (104,)
    assert profile.max_pnl == 400
    assert profile.min_pnl is None
    assert expiry_profile(Portfolio([*spread.positions, Position("put", 100, 0.2)]), 0) is None


def test_physical_delivery_freezes_assignment_and_carries_shares_delta():
    portfolio = Portfolio([Position("stock", quantity=100, entry_price=99),
                           Position("call", 105, 10 / 365, side="short", entry_price=2)],
                          settlement="physical")
    market = Market(100, 0.2)
    engine = ScenarioEngine(portfolio, market)
    scenario = Scenario(-0.02, days_forward=11)
    result = engine.evaluate(scenario, fixing_spot=110)
    assert result.value == 10500
    assert result.entry_pnl == 800
    assert sum(row.scenario_pnl for row in engine.contributions(result)) == pytest.approx(result.pnl)
    risk = engine.risk(scenario, fixing_spot=110)
    assert risk.greeks.delta == 0
    assert risk.positions[1].delivered_shares == -100
    assert risk.positions[1].settlement_cash == 10500


def test_leg_iv_points_and_low_vol_american_tree():
    base = Market(550, 0.101, 0.04, 0.012)
    low = Position("put", 560, 1, exercise="american")
    override = Position("put", 560, 1, exercise="american", volatility=0.25)
    engine = ScenarioEngine(Portfolio([low, override], model="binomial", steps=80), base)
    scenario = Scenario(vol_points=-10)
    result = engine.evaluate(scenario)
    risk = engine.risk(scenario)
    assert isclose(result.value, risk.value)
    assert risk.positions[0].volatility == pytest.approx(0.001)
    assert risk.positions[1].volatility == pytest.approx(0.15)
    assert all(isfinite(row.greeks.delta) for row in risk.positions)
    assert result.entry_pnl is None


def test_atm_near_equal_shock_and_offsetting_kinks():
    market = Market(550, 0.2)
    engine = ScenarioEngine(Portfolio([Position("call", 445.5, 45 / 365),
                                       Position("call", 445.5, 45 / 365, side="short")],
                                      settlement="physical"), market)
    risk = engine.risk(Scenario(-0.19, days_forward=45))
    assert risk.value == 0
    assert risk.greeks.delta == risk.greeks.gamma == 0
