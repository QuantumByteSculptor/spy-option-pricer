from dataclasses import replace
from math import isclose, isfinite, isnan, sqrt

import pytest

from portfolio import Market, Portfolio, Position
from pricer import greeks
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


def test_american_call_gamma_is_stable_across_adjacent_tree_sizes():
    market = Market(100, 0.20, 0.04, 0)
    for strike in (100, 105):
        call = Position("call", strike, 45 / 365, exercise="american")
        european = replace(call, exercise="european").option(market, 0)
        expected = 100 * greeks(european, market.volatility).gamma
        for steps in (79, 80, 81, 160):
            book = Portfolio([call], model="binomial", steps=steps)
            assert book.risk(market).greeks.gamma == pytest.approx(expected, rel=0.015)


def test_american_put_gamma_with_early_exercise():
    market = Market(100, 0.20, 0.04, 0.012)
    put = Position("put", 105, 45 / 365, exercise="american")
    book = Portfolio([put], model="binomial", steps=80)
    reference = greeks(put.option(market, 0), market.volatility, model="binomial", steps=400)
    assert book.risk(market).greeks.gamma == pytest.approx(100 * reference.gamma, rel=0.02)


def test_binomial_gamma_is_zero_in_the_immediate_exercise_region():
    market = Market(100, 0.15, 0.04, 0.012)
    book = Portfolio([Position("put", 110, 45 / 365, exercise="american")],
                     model="binomial", steps=80)
    for spot in (99.9, 100, 100.1):
        risk = book.risk(replace(market, spot=spot))
        assert risk.value == pytest.approx((110 - spot) * 100)
        assert risk.greeks.gamma == 0


def test_binomial_gamma_is_blank_when_nodes_are_too_close():
    market = Market(100, 1e-10, 0.04, 0)
    book = Portfolio([Position("call", 100, 45 / 365, exercise="american")],
                     model="binomial", steps=80)
    risk = book.risk(market)
    assert risk.value == book.value(market) > 0
    assert isfinite(risk.greeks.delta) and isnan(risk.greeks.gamma)


def test_american_call_value_is_continuous_across_former_tree_switch():
    book = Portfolio([Position("call", 565.62, 1, exercise="american")],
                     model="binomial", steps=80)
    market = Market(550, 0.00313, 0.04, 0.012)
    engine = ScenarioEngine(book, market)
    before = engine.evaluate()
    after = engine.evaluate(Scenario(vol_points=0.001))
    assert 0 < after.value - before.value < 1

    old_boundary = (market.rate - market.dividend_yield) * sqrt(1 / book.steps)
    differences = [
        book.value(replace(market, volatility=old_boundary + step))
        - book.value(replace(market, volatility=old_boundary - step))
        for step in (1e-5, 1e-6, 1e-7)
    ]
    assert 0 < differences[2] < differences[1] < differences[0] < 1
    assert differences[2] < differences[0] / 50
    assert book.risk(market).value == before.value


@pytest.mark.parametrize("model, exercise", [("black_scholes", "european"), ("binomial", "american")])
def test_negligible_positive_volatility_has_a_mark_and_unavailable_greeks(model, exercise):
    book = Portfolio([Position("call", 550, 30 / 365, exercise=exercise, volatility=1e-308)],
                     model=model, steps=80)
    market = Market(550, 0.2, 0.04, 0.012)
    risk = book.risk(market)
    assert risk.value == book.value(market) > 0
    assert isnan(risk.greeks.delta) and isnan(risk.greeks.vega)
