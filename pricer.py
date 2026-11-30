"""Vanilla option pricing with a continuous dividend yield."""

from dataclasses import dataclass, replace
from math import erfc, exp, expm1, isfinite, log, log1p, pi, sqrt
from sys import float_info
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


def _spot_log_ratio(option):
    difference = option.spot - option.strike
    if abs(difference) <= option.strike / 2:
        return log1p(difference / option.strike)
    return log(option.spot) - log(option.strike)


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
    spot = option.spot
    log_spot = log(spot)
    log_limit = log(float_info.max)
    if max(2 * width, -option.rate * dt, -option.dividend_yield * dt) >= log_limit:
        raise ValueError("CRR step parameters exceed the floating-point range.")
    probability = expm1(carry + width) / expm1(2 * width)
    probability = min(1.0, max(0.0, probability))
    discount = exp(-option.rate * dt)
    scaled_nodes = steps * width >= min(log_limit, log_limit - log_spot)
    scaled_call = scaled_nodes and option.kind == "call"
    log_moneyness = log_spot - log(option.strike)
    up_weight = discount * probability
    down_weight = discount * (1 - probability)

    if scaled_call:
        # Work in units of node spot. The rollback weights include each
        # child's spot relative to its parent's spot.
        up_weight = exp(-option.dividend_yield * dt) * (
            -expm1(-max(0.0, carry + width)) / -expm1(-2 * width)
        )
        down_weight *= exp(-width)

        def payoff(exponent):
            return -expm1(-max(0.0, log_moneyness + exponent))
    elif scaled_nodes:
        def payoff(exponent):
            return -option.strike * expm1(min(0.0, log_moneyness + exponent))
    elif steps * width < 1e-8 and abs(spot - option.strike) <= option.strike / 2:
        # Keep small node moves when spot * exp(exponent) rounds back to spot.
        log_moneyness = _spot_log_ratio(option)
        sign = option.sign

        def payoff(exponent):
            moneyness = log_moneyness + exponent
            return (sign * option.strike * expm1(moneyness)
                    if sign * moneyness > 0 else 0.0)
    else:
        def payoff(exponent):
            return option.payoff(spot * exp(exponent))

    values = [payoff((2 * index - steps) * width) for index in range(steps + 1)]
    american = option.exercise == "american"
    layers = {2: tuple(values)} if steps == 2 else {}
    for level in range(steps - 1, -1, -1):
        for index in range(level + 1):
            continuation = down_weight * values[index] + up_weight * values[index + 1]
            if american:
                intrinsic = payoff((2 * index - level) * width)
                continuation = max(intrinsic, continuation)
            values[index] = continuation
        if level in (1, 2):
            layers[level] = tuple(values[:level + 1])
    if scaled_call:
        for level, layer in layers.items():
            layers[level] = tuple(value * spot * exp((2 * index - level) * width)
                                  for index, value in enumerate(layer))
        return values[0] * spot, layers[1], layers[2]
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
        if volatility * sqrt(option.maturity / steps) == 0:
            return _deterministic_price(option, steps)
        return _tree(option, volatility, steps)[0]
    width = volatility * sqrt(option.maturity)
    if width == 0:
        return _deterministic_price(option, steps)
    spot, strike = _discounted_inputs(option)
    if width < 1e-8:
        log_forward = (_spot_log_ratio(option)
                       + (option.rate - option.dividend_yield) * option.maturity)
        midpoint = log_forward / width
        if abs(midpoint) < 38:
            # At this width the CDF difference is its midpoint density times
            # the width, to floating-point accuracy at ordinary moneyness.
            density = exp(-midpoint * midpoint / 2) / sqrt(2 * pi)
            intrinsic_difference = strike * expm1(log_forward)
            return max(0.0, (spot * density) * width + option.sign * intrinsic_difference
                       * _normal_cdf(option.sign * (midpoint - width / 2)))
        return max(0.0, option.sign * (spot - strike))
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
    if volatility * sqrt(dt) < float_info.min:
        raise ValueError("Volatility is too small to compute finite Greeks reliably.")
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
    if market_price == upper_price:
        return high

    for _ in range(60):
        midpoint = low + (high - low) / 2
        if high - low <= 1e-12 * high or midpoint in (low, high):
            return midpoint
        value = price(option, midpoint, model=model, steps=steps)
        if value == market_price:
            return midpoint
        if value < market_price:
            low = midpoint
        else:
            high = midpoint
    return low + (high - low) / 2


@dataclass(frozen=True)
class VolatilitySmile:
    """Piecewise linear implied volatility in log strike for one option chain."""

    points: tuple[tuple[float, float], ...]

    def __post_init__(self):
        points = tuple(self.points)
        if len(points) < 2 or any(
            not isfinite(k) or not isfinite(vol) or k <= 0 or vol <= 0
            for k, vol in points
        ):
            raise ValueError("A smile needs at least two positive finite strikes and volatilities.")
        points = tuple(sorted((k, vol) for k, vol in points))
        if any(left[0] == right[0] for left, right in zip(points, points[1:])):
            raise ValueError("Smile strikes must be distinct.")
        object.__setattr__(self, "points", points)

    def volatility(self, strike: float, *,
                   interpolation: Literal["linear", "cubic"] = "linear") -> float:
        """Interpolate within the calibrated strikes, optionally with a smooth curve."""
        if interpolation not in ("linear", "cubic"):
            raise ValueError("Unknown smile interpolation method.")
        if not isfinite(strike) or not self.points[0][0] <= strike <= self.points[-1][0]:
            raise ValueError("Strike is outside the calibrated volatility smile.")
        for index, ((left, low), (right, high)) in enumerate(zip(self.points, self.points[1:])):
            if strike == left:
                return low
            if strike == right:
                return high
            if strike < right:
                width = log(right / left)
                weight = log(strike / left) / width
                if interpolation == "linear" or len(self.points) == 2:
                    return low + weight * (high - low)
                slope = (high - low) / width
                left_slope = self._slope(index, slope)
                right_slope = self._slope(index + 1, slope)
                return (low + weight * (high - low)
                        + weight * (1 - weight) * (
                            (1 - weight) * (width * left_slope - (high - low))
                            + weight * ((high - low) - width * right_slope)
                        ))
        return self.points[-1][1]

    def reanchor(self, strike: float, volatility: float, *,
                 strike_scale: float = 1.0) -> "VolatilitySmile":
        """Scale the curve to one fresh IV, optionally shifting strikes with spot."""
        if not isfinite(strike_scale) or strike_scale <= 0:
            raise ValueError("Strike scale must be positive and finite.")
        if not isfinite(volatility) or volatility <= 0:
            raise ValueError("Anchor volatility must be positive and finite.")
        reference = self.volatility(strike / strike_scale)
        return VolatilitySmile(tuple(
            (k * strike_scale, vol / reference * volatility) for k, vol in self.points
        ))

    def _slope(self, index: int, endpoint: float) -> float:
        # A weighted harmonic mean preserves monotonicity on each interval.
        if index in (0, len(self.points) - 1):
            return endpoint
        (left, low), (center, mid), (right, high) = self.points[index - 1:index + 2]
        before, after = log(center / left), log(right / center)
        first, second = (mid - low) / before, (high - mid) / after
        if first == 0 or second == 0 or (first > 0) != (second > 0):
            return 0.0
        w1, w2 = 2 * after + before, after + 2 * before
        return (w1 + w2) / (w1 / first + w2 / second)


def calibrate_smile(option: Option, premiums: tuple[tuple[float, float], ...], *,
                    model: Model = "black_scholes", steps: int = 300) -> VolatilitySmile:
    """Fit strike/premium pairs sharing the option's other inputs."""
    return VolatilitySmile(tuple(
        (strike, implied_volatility(replace(option, strike=strike), premium,
                                    model=model, steps=steps))
        for strike, premium in premiums
    ))


def convex_strike_marks(option: Option, marks: tuple[tuple[float, float], ...]
                        ) -> tuple[tuple[float, float], ...]:
    """Repair European marks for one expiry, keeping the strike grid fixed.

    Pool adjacent decreasing slopes with strike-width weights, clip the
    resulting slopes to discounted vertical-spread bounds, then choose a
    level that satisfies the European premium bounds at every knot.
    """
    if option.exercise != "european" or len(marks) < 2:
        raise ValueError("Convex strike repair requires at least two European marks.")
    if any(not isfinite(k) or not isfinite(value) or k <= 0 or value < 0
           for k, value in marks):
        raise ValueError("Strikes and marks must be finite, with positive strikes and nonnegative marks.")
    if any(left[0] >= right[0] for left, right in zip(marks, marks[1:])):
        raise ValueError("Strike marks must be ordered with distinct strikes.")

    discount = exp(-option.rate * option.maturity)
    spot_pv, _ = _discounted_inputs(option)
    lower_slope, upper_slope = (-discount, 0) if option.kind == "call" else (0, discount)
    widths = [right[0] - left[0] for left, right in zip(marks, marks[1:])]
    blocks = []
    for width, (left, right) in zip(widths, zip(marks, marks[1:])):
        blocks.append((width, right[1] - left[1], 1))
        while len(blocks) > 1:
            left_width, left_change, left_count = blocks[-2]
            right_width, right_change, right_count = blocks[-1]
            if left_change / left_width <= right_change / right_width:
                break
            blocks[-2:] = [(left_width + right_width, left_change + right_change,
                            left_count + right_count)]

    offsets = [0.0]
    for width, change, count in blocks:
        slope = min(upper_slope, max(lower_slope, change / width))
        for dx in widths[len(offsets) - 1:len(offsets) - 1 + count]:
            offsets.append(offsets[-1] + dx * slope)

    lower_level, upper_level = float("-inf"), float("inf")
    for (strike, _), offset in zip(marks, offsets):
        strike_pv = strike * discount
        intrinsic = max(0.0, option.sign * (spot_pv - strike_pv))
        cap = spot_pv if option.kind == "call" else strike_pv
        lower_level = max(lower_level, intrinsic - offset)
        upper_level = min(upper_level, cap - offset)
    tolerance = 1e-12 * max(1.0, spot_pv, marks[-1][0] * discount)
    if lower_level > upper_level + tolerance:
        raise ValueError("Projected slopes cannot satisfy the European premium bounds.")
    level = min(upper_level, max(lower_level, marks[0][1]))
    return tuple((strike, level + offset) for (strike, _), offset in zip(marks, offsets))


def price_smile_grid(option: Option, smile: VolatilitySmile, strikes: tuple[float, ...], *,
                     interpolation: Literal["linear", "cubic"] = "cubic"
                     ) -> tuple[tuple[float, float], ...]:
    """Price a European strike grid and enforce the strike arbitrage bounds.

    The output includes all smile anchors. Prices between output knots can
    be interpolated linearly to preserve convexity.
    """
    if option.exercise != "european":
        raise ValueError("Smile grid repair supports European exercise.")
    grid = sorted(set(strikes).union(strike for strike, _ in smile.points))
    raw = tuple((strike, price(replace(option, strike=strike),
                               smile.volatility(strike, interpolation=interpolation)))
                for strike in grid)
    return convex_strike_marks(option, raw)


def _expiry_variances(option, earlier, later):
    short, _ = earlier
    long, _ = later
    if not 0 < short.maturity < option.maturity < long.maturity:
        raise ValueError("Target expiry must be strictly bracketed by positive maturities.")
    if any((o.spot, o.kind, o.exercise) != (option.spot, option.kind, option.exercise)
           for o in (short, long)):
        raise ValueError("Expiry smiles must share the same spot, option type, and exercise.")

    target_carry = (option.rate - option.dividend_yield) * option.maturity
    variances = []
    for expiry, smile in (earlier, later):
        carry = (expiry.rate - expiry.dividend_yield) * expiry.maturity
        strike = option.strike * exp(carry - target_carry)
        vol = smile.volatility(strike, interpolation="cubic")
        variances.append(expiry.maturity * vol * vol)
    return variances[0], variances[1]


def _interpolate_total_variance(left, right, weight, *, pool_decreasing_variance):
    if pool_decreasing_variance and right < left:
        return (left + right) / 2
    return left + weight * (right - left)


def interpolate_expiry_volatility(
    option: Option,
    earlier: tuple[Option, VolatilitySmile],
    later: tuple[Option, VolatilitySmile],
    *,
    pool_decreasing_variance: bool = False,
) -> float:
    """Interpolate total variance at the target's log-forward moneyness.

    With pooling enabled, replace decreasing endpoint variances by their
    equal-weight mean at that moneyness before interpolating. This is a
    local adjustment to the two endpoints, not a joint surface fit.
    """
    left, right = _expiry_variances(option, earlier, later)
    short, long = earlier[0].maturity, later[0].maturity
    weight = (option.maturity - short) / (long - short)
    variance = _interpolate_total_variance(
        left, right, weight, pool_decreasing_variance=pool_decreasing_variance
    )
    return sqrt(variance / option.maturity)
