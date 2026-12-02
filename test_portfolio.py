from dataclasses import replace
from math import exp, isnan

import pytest

from portfolio import GREEK_NAMES, Market, Portfolio, Position
from pricer import Option, price


@pytest.mark.parametrize("model", ["black_scholes", "binomial"])
def test_portfolio_call_put_parity(model):
    market = Market(515, 0.24, 0.045, 0.012)
    strike, maturity = 500, 0.43
    book = Portfolio([Position("call", strike, maturity),
                      Position("put", strike, maturity, side="short")], model=model)
    expected = 100 * (market.spot * exp(-market.dividend_yield * maturity)
                      - strike * exp(-market.rate * maturity))
    assert book.value(market) == pytest.approx(expected)


def test_portfolio_greeks_match_finite_differences():
    market = Market(515, 0.24, 0.045, 0.012)
    book = Portfolio([Position("call", 500, 0.43, 2),
                      Position("put", 520, 0.65, 3, "short"), Position("stock", quantity=40)])
    risk = book.risk(market)
    derivatives = {}
    for field, greek, bump in (("spot", "delta", 0.02), ("volatility", "vega", 1e-5),
                               ("rate", "rho", 1e-5)):
        value = getattr(market, field)
        up = book.value(replace(market, **{field: value + bump}))
        down = book.value(replace(market, **{field: value - bump}))
        derivatives[greek] = (up - down) / (2 * bump)
        if field == "spot":
            derivatives["gamma"] = (up - 2 * book.value(market) + down) / bump ** 2
    horizon, bump = 0.01, 1e-5
    derivatives["theta"] = (book.value(market, elapsed=horizon + bump)
                            - book.value(market, elapsed=horizon - bump)) / (2 * bump)
    for name in GREEK_NAMES:
        measured = book.risk(market, elapsed=horizon) if name == "theta" else risk
        assert getattr(measured.greeks, name) == pytest.approx(derivatives[name], rel=2e-6)


def test_signed_aggregation_and_dollar_greeks():
    market = Market(400, 0.2)
    book = Portfolio([Position("stock", quantity=100), Position("call", 420, 0.25, 2, "short"),
                      Position("put", 390, 0.5, 3)])
    risk = book.risk(market)
    call = Option(400, 420, 0.25, 0, 0, "call")
    put = Option(400, 390, 0.5, 0, 0, "put")
    assert [row.value for row in risk.positions] == pytest.approx(
        [40000, -200 * price(call, 0.2), 300 * price(put, 0.2)]
    )
    assert risk.value == pytest.approx(sum(row.value for row in risk.positions))
    for name, scale in zip(GREEK_NAMES, (4, 8, 0.01, 1 / 365, 0.01)):
        raw = getattr(risk.greeks, name)
        dollar = getattr(risk.dollar_greeks, name)
        assert raw == pytest.approx(sum(getattr(row.greeks, name) for row in risk.positions))
        assert dollar == pytest.approx(sum(getattr(row.dollar_greeks, name) for row in risk.positions))
        assert dollar == pytest.approx(raw * scale)


def test_expiry_zero_volatility_and_empty_book():
    book = Portfolio([Position("call", 400, 0.25)])
    assert book.risk(Market(420, 0.2), elapsed=0.25).greeks.delta == 100
    assert isnan(book.risk(Market(400, 0.2), elapsed=0.25).greeks.gamma)
    assert book.risk(Market(420, 0.2), elapsed=0.3).greeks.delta == 0
    assert book.risk(Market(420, 0), elapsed=0.3).value == 2000
    assert isnan(book.risk(Market(400, 0)).greeks.vega)
    assert Portfolio().risk(Market(400, 0.2)).value == 0
