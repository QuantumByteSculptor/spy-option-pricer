import pytest

from portfolio import Market, Portfolio, Position
from pricer import Option, price
from scenarios import Scenario, ScenarioEngine


def test_scenario_reprices_all_legs_and_uses_unshocked_baseline():
    engine = ScenarioEngine(Portfolio([Position("call", 510, 30 / 365, 2),
                                       Position("put", 485, 60 / 365, 1, "short"),
                                       Position("stock", quantity=25)]),
                            Market(500, 0.21, 0.04, 0.01))
    scenario = Scenario(-0.2, 10, 40)
    stressed = engine.evaluate(scenario)
    assert stressed.market == Market(400, 0.31, 0.04, 0.01)
    remaining_put = Option(400, 485, 20 / 365, 0.04, 0.01, "put")
    assert stressed.value == pytest.approx(25 * 400 - 100 * price(remaining_put, 0.31))
    assert stressed.pnl == pytest.approx(stressed.value - engine.base_value)
    assert engine.evaluate().pnl == 0


def test_expiry_curve_and_volatility_floor():
    engine = ScenarioEngine(Portfolio([Position("call", 100, 30 / 365),
                                       Position("put", 110, 60 / 365, 2, "short")]),
                            Market(100, 0.05))
    stressed = engine.evaluate(Scenario(0, -10))
    assert stressed.market.volatility == 0
    assert stressed.value == pytest.approx(-2000)
    assert engine.expiry_pnl(105) == pytest.approx(500 - 1000 - engine.base_value)
