"""Vanilla option pricing with a continuous dividend yield."""

from dataclasses import dataclass, replace
from math import erfc, exp, expm1, isfinite, log, pi, sqrt
from typing import Literal

Model = Literal["black_scholes", "binomial"]


@dataclass(frozen=True)
class Option:
    spot: float
    strike: float
    maturity: float
    rate: float
    dividend_yield: float
    kind: Literal["call", "put"]
    exercise: Literal["european", "american"] = "european"

    def __post_init__(self) -> None:
        inputs = (self.spot, self.strike, self.maturity, self.rate, self.dividend_yield)
        if not all(map(isfinite, inputs)):
            raise ValueError("Option inputs must be finite.")
        if self.spot <= 0 or self.strike <= 0 or self.maturity < 0:
            raise ValueError("Spot and strike must be positive and maturity nonnegative.")
        if self.kind not in ("call", "put") or self.exercise not in ("european", "american"):
            raise ValueError("Invalid option kind or exercise style.")

    @property
    def sign(self) -> int:
        return 1 if self.kind == "call" else -1

    def payoff(self, spot: float) -> float:
        return max(0.0, self.sign * (spot - self.strike))


@dataclass(frozen=True)
class Greeks:
    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float


def _validate(option, model, steps):
    if model == "black_scholes":
        if option.exercise == "american":
            raise ValueError("Black–Scholes supports European exercise.")
    elif model == "binomial":
        if type(steps) is not int or steps < 2:
            raise ValueError("The binomial tree requires at least two integer steps.")
    else:
        raise ValueError("Unknown pricing model.")


def _normal_cdf(x):
    return 0.5 * erfc(-x / sqrt(2))


def _discounted_inputs(option):
    return (option.spot * exp(-option.dividend_yield * option.maturity),
            option.strike * exp(-option.rate * option.maturity))


def _d_terms(option, volatility):
    width = volatility * sqrt(option.maturity)
    log_forward_moneyness = (log(option.spot) - log(option.strike)
                             + (option.rate - option.dividend_yield) * option.maturity)
    d2 = log_forward_moneyness / width - width / 2
    return d2 + width, d2


def _deterministic_price(option, steps):
    # Evaluate the discounted payoff at every permitted exercise time.
    if option.exercise == "european":
        spot, strike = _discounted_inputs(option)
        return max(0.0, option.sign * (spot - strike))
    dt = option.maturity / steps
    return max(
        max(0.0, option.sign * (
            option.spot * exp(-option.dividend_yield * index * dt)
            - option.strike * exp(-option.rate * index * dt)
        ))
        for index in range(steps + 1)
    )


def _tree_floor(option, steps):
    return abs(option.rate - option.dividend_yield) * sqrt(option.maturity / steps)


def _tree(option, volatility, steps):
    dt = option.maturity / steps
    width = volatility * sqrt(dt)
    carry = (option.rate - option.dividend_yield) * dt
    probability = expm1(carry + width) / expm1(2 * width)
    probability = min(1.0, max(0.0, probability))
    discount = exp(-option.rate * dt)
    spot = option.spot
    values = [option.payoff(spot * exp((2 * index - steps) * width))
              for index in range(steps + 1)]
    american = option.exercise == "american"
    layers = {2: tuple(values)} if steps == 2 else {}
    for level in range(steps - 1, -1, -1):
        for index in range(level + 1):
            continuation = discount * (
                (1 - probability) * values[index] + probability * values[index + 1]
            )
            if american:
                intrinsic = option.payoff(spot * exp((2 * index - level) * width))
                continuation = max(intrinsic, continuation)
            values[index] = continuation
        if level in (1, 2):
            layers[level] = tuple(values[:level + 1])
    return values[0], layers[1], layers[2]


def price(option: Option, volatility: float, *, model: Model = "black_scholes",
          steps: int = 300) -> float:
    """Return the premium per share for annualized decimal volatility."""
    _validate(option, model, steps)
    if not isfinite(volatility) or volatility < 0:
        raise ValueError("Volatility must be finite and nonnegative.")
    if option.maturity == 0:
        return option.payoff(option.spot)
    if volatility == 0:
        return _deterministic_price(option, steps)
    if model == "binomial":
        if volatility < _tree_floor(option, steps):
            raise ValueError("CRR requires more steps at this volatility and carry.")
        return _tree(option, volatility, steps)[0]
    spot, strike = _discounted_inputs(option)
    d1, d2 = _d_terms(option, volatility)
    sign = option.sign
    return max(0.0, sign * (spot * _normal_cdf(sign * d1)
                            - strike * _normal_cdf(sign * d2)))


def greeks(option: Option, volatility: float, *, model: Model = "black_scholes",
           steps: int = 300) -> Greeks:
    """Return theta per year and vega and rho per unit change."""
    _validate(option, model, steps)
    if not isfinite(volatility) or volatility <= 0 or option.maturity == 0:
        raise ValueError("Greeks require positive finite volatility and maturity.")
    dt = option.maturity / steps if model == "binomial" else option.maturity
    if model == "binomial":
        floor = _tree_floor(option, steps)
        vol_bump = min(0.0001, (volatility - floor) / 2)
        rate_bump = min(0.0001, (volatility - floor) / (2 * sqrt(dt)))
        if vol_bump <= 0 or volatility + vol_bump == volatility:
            raise ValueError("CRR Greeks require volatility above the tree minimum.")
        value, (down, up), (low, middle, high) = _tree(option, volatility, steps)
        width = volatility * sqrt(dt)
        spot = option.spot
        delta = (up - down) / (spot * (expm1(width) - expm1(-width)))
        down_span = -spot * expm1(-2 * width)
        up_span = spot * expm1(2 * width)
        gamma = 2 * ((high - middle) / up_span - (middle - low) / down_span)
        gamma /= up_span + down_span
        vega = (price(option, volatility + vol_bump, model=model, steps=steps)
                - price(option, volatility - vol_bump, model=model, steps=steps))
        higher_rate = replace(option, rate=option.rate + rate_bump)
        lower_rate = replace(option, rate=option.rate - rate_bump)
        rho = (price(higher_rate, volatility, model=model, steps=steps)
               - price(lower_rate, volatility, model=model, steps=steps))
        return Greeks(delta, gamma, vega / (2 * vol_bump),
                      (middle - value) / (2 * dt), rho / (2 * rate_bump))

    spot, strike = _discounted_inputs(option)
    sign = option.sign
    d1, d2 = _d_terms(option, volatility)
    density = exp(-d1 * d1 / 2) / sqrt(2 * pi)
    root_time = sqrt(option.maturity)
    delta = sign * (spot / option.spot) * _normal_cdf(sign * d1)
    gamma = spot * density / (option.spot ** 2 * volatility * root_time)
    vega = spot * density * root_time
    theta = (-spot * density * volatility / (2 * root_time)
             - sign * option.rate * strike * _normal_cdf(sign * d2)
             + sign * option.dividend_yield * spot * _normal_cdf(sign * d1))
    rho = sign * option.maturity * strike * _normal_cdf(sign * d2)
    return Greeks(delta, gamma, vega, theta, rho)


def implied_volatility(option: Option, market_price: float, *,
                       model: Model = "black_scholes", steps: int = 300,
                       max_volatility: float = 5.0) -> float:
    """Fit a premium by bisection over the supported volatility range."""
    _validate(option, model, steps)
    if option.maturity == 0 or not isfinite(market_price) or market_price < 0:
        raise ValueError("Implied volatility requires positive maturity and a finite nonnegative price.")
    low = _tree_floor(option, steps) if model == "binomial" else 0.0
    if not isfinite(max_volatility) or max_volatility <= low:
        raise ValueError("Maximum volatility must be finite and above the model minimum.")
    lower_price = price(option, low, model=model, steps=steps)
    if market_price <= lower_price:
        raise ValueError("Price is at or below the model floor, where positive IV is not identifiable.")
    spot, strike = _discounted_inputs(option)
    if option.exercise == "american":
        spot, strike = max(spot, option.spot), max(strike, option.strike)
    if market_price >= (spot if option.kind == "call" else strike):
        raise ValueError("Price reaches or exceeds the model's upper bound.")

    high = min(max_volatility, low + 0.25)
    upper_price = price(option, high, model=model, steps=steps)
    while upper_price < market_price and high < max_volatility:
        low, high = high, min(max_volatility, 2 * high)
        upper_price = price(option, high, model=model, steps=steps)
    if market_price > upper_price:
        raise ValueError("Price exceeds the model premium at maximum volatility.")

    for _ in range(60):
        midpoint = (low + high) / 2
        value = price(option, midpoint, model=model, steps=steps)
        if abs(value - market_price) <= 1e-10:
            return midpoint
        if value < market_price:
            low = midpoint
        else:
            high = midpoint
    return (low + high) / 2
