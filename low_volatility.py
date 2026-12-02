"""Equal-probability binomial pricing across volatility scenarios."""

from dataclasses import replace
from math import cosh, exp, log, sqrt

from pricer import Greeks, Option, price


def centered_price(option: Option, volatility: float, steps: int) -> float:
    """Roll back equal-probability nodes whose mean spot matches the forward."""
    if not option.maturity or not volatility:
        return price(option, volatility, model="binomial", steps=steps)
    dt = option.maturity / steps
    width = volatility * sqrt(dt)
    drift = (option.rate - option.dividend_yield) * dt - log(cosh(width))
    down, up = exp(drift - width), exp(drift + width)
    discount = 0.5 * exp(-option.rate * dt)
    ratio = up / down
    bottom = option.spot * down ** steps
    strike = option.strike
    sign = option.sign
    nodes = [max(0.0, sign * (bottom * ratio ** index - strike))
             for index in range(steps + 1)]
    if option.exercise == "european":
        for level in range(steps - 1, -1, -1):
            for index in range(level + 1):
                nodes[index] = discount * (nodes[index] + nodes[index + 1])
    else:
        for level in range(steps - 1, -1, -1):
            bottom /= down
            spot = bottom
            for index in range(level + 1):
                continuation = discount * (nodes[index] + nodes[index + 1])
                nodes[index] = max(continuation, sign * (spot - strike))
                spot *= ratio
    return nodes[0]


def centered_greeks(option: Option, volatility: float, steps: int) -> Greeks:
    """Differentiate the same centered tree used for the mark."""
    def value(**changes: float) -> float:
        return centered_price(replace(option, **changes), volatility, steps)

    spot_step = option.spot * 0.001
    maturity_step = min(1 / 365, option.maturity / 2)
    vol_step = min(0.0001, volatility / 2)
    rate_step = 0.0001
    up = value(spot=option.spot + spot_step)
    down = value(spot=option.spot - spot_step)
    return Greeks(
        (up - down) / (2 * spot_step),
        (up - 2 * value() + down) / spot_step ** 2,
        (centered_price(option, volatility + vol_step, steps)
         - centered_price(option, volatility - vol_step, steps)) / (2 * vol_step),
        (value(maturity=option.maturity - maturity_step)
         - value(maturity=option.maturity + maturity_step)) / (2 * maturity_step),
        (value(rate=option.rate + rate_step) - value(rate=option.rate - rate_step))
        / (2 * rate_step),
    )
