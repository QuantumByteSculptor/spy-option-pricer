"""SPY positions, portfolio marks, and risk exposures."""

from dataclasses import dataclass
from functools import cached_property
from math import exp, fsum, isclose, isfinite, nan, sqrt
from typing import Iterable, Literal

from low_volatility import centered_greeks, centered_price
from pricer import Greeks, Model, Option, greeks, price

GREEK_NAMES = ("delta", "gamma", "vega", "theta", "rho")
DAYS_PER_YEAR = 365
OPTION_MULTIPLIER = 100
ZERO_GREEKS = Greeks(0.0, 0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Market:
    spot: float
    volatility: float
    rate: float = 0.0
    dividend_yield: float = 0.0

    def __post_init__(self) -> None:
        if not all(map(isfinite, (self.spot, self.volatility, self.rate, self.dividend_yield))):
            raise ValueError("Market inputs must be finite.")
        if self.spot <= 0 or self.volatility < 0:
            raise ValueError("Spot must be positive and volatility nonnegative.")


@dataclass(frozen=True)
class Position:
    """Option quantity in contracts or stock quantity in shares, with maturity in years."""

    kind: Literal["call", "put", "stock"]
    strike: float | None = None
    maturity: float = 0.0
    quantity: int = 1
    side: Literal["long", "short"] = "long"
    exercise: Literal["european", "american"] = "european"
    entry_price: float | None = None
    volatility: float | None = None

    def __post_init__(self) -> None:
        if self.kind not in ("call", "put", "stock") or self.side not in ("long", "short"):
            raise ValueError("Invalid position type or side.")
        if type(self.quantity) is not int or self.quantity <= 0:
            raise ValueError("Quantity must be a positive integer.")
        if self.exercise not in ("european", "american"):
            raise ValueError("Invalid exercise style.")
        if not isfinite(self.maturity) or self.maturity < 0:
            raise ValueError("Maturity must be finite and nonnegative.")
        for name, value in (("Entry price", self.entry_price), ("Volatility", self.volatility)):
            if value is not None and (not isfinite(value) or value < 0):
                raise ValueError(f"{name} must be finite and nonnegative.")
        if self.kind == "stock":
            if self.volatility is not None:
                raise ValueError("Stock positions do not have implied volatility.")
            if self.strike is not None or self.maturity != 0:
                raise ValueError("Stock positions have no strike or maturity.")
        elif self.strike is None or not isfinite(self.strike) or self.strike <= 0:
            raise ValueError("Option strike must be finite and positive.")

    @property
    def signed_shares(self) -> int:
        multiplier = 1 if self.kind == "stock" else OPTION_MULTIPLIER
        return (1 if self.side == "long" else -1) * self.quantity * multiplier

    @property
    def entry_value(self) -> float | None:
        return None if self.entry_price is None else self.entry_price * self.signed_shares

    def option(self, market: Market, elapsed: float) -> Option:
        if self.kind == "stock" or self.strike is None:
            raise ValueError("Only call and put positions have an option contract.")
        return Option(market.spot, self.strike, max(0.0, self.maturity - elapsed),
                      market.rate, market.dividend_yield, self.kind, self.exercise)


@dataclass(frozen=True)
class PositionRisk:
    position: Position
    price_per_share: float
    value: float
    greeks: Greeks
    dollar_greeks: Greeks
    volatility: float | None = None
    delivered_shares: int = 0
    settlement_cash: float = 0.0


@dataclass(frozen=True)
class PortfolioRisk:
    value: float
    greeks: Greeks
    dollar_greeks: Greeks
    positions: tuple[PositionRisk, ...]


def dollar_exposure(sensitivities: Greeks, spot: float) -> Greeks:
    """Return USD impacts for a 1% spot move, 1 vol point, 1 day, and 1 rate point."""
    spot_move = 0.01 * spot
    return Greeks(
        sensitivities.delta * spot_move,
        0.5 * sensitivities.gamma * spot_move ** 2,
        sensitivities.vega * 0.01,
        sensitivities.theta / DAYS_PER_YEAR,
        sensitivities.rho * 0.01,
    )


@dataclass(frozen=True)
class Portfolio:
    positions: Iterable[Position] = ()
    model: Model = "black_scholes"
    steps: int = 300
    settlement: Literal["cash", "physical"] = "cash"

    def __post_init__(self) -> None:
        object.__setattr__(self, "positions", tuple(self.positions))
        if self.settlement not in ("cash", "physical"):
            raise ValueError("Unknown settlement method.")
        if self.model not in ("black_scholes", "binomial"):
            raise ValueError("Unknown pricing model.")
        if self.model == "binomial" and (type(self.steps) is not int or self.steps < 2):
            raise ValueError("The binomial tree requires at least two integer steps.")
        if self.model == "black_scholes" and any(
            p.kind != "stock" and p.exercise == "american" for p in self.positions
        ):
            raise ValueError("Use the binomial model for American exercise.")

    @cached_property
    def entry_value(self) -> float | None:
        values = [position.entry_value for position in self.positions]
        return fsum(values) if all(value is not None for value in values) else None

    def marks(self, market: Market, *, elapsed: float = 0.0, vol_shift: float = 0.0,
              fixing_spot: float | None = None) -> tuple[float, ...]:
        """Return signed USD marks using a common expiry fixing or shocked spot."""
        self._validate_scenario(elapsed, vol_shift, fixing_spot)
        fixing = market.spot if fixing_spot is None else fixing_spot
        return tuple(self._mark(position, market, elapsed, vol_shift, fixing)[0]
                     * position.signed_shares for position in self.positions)

    def value(self, market: Market, *, elapsed: float = 0.0, vol_shift: float = 0.0,
              fixing_spot: float | None = None) -> float:
        return fsum(self.marks(market, elapsed=elapsed, vol_shift=vol_shift, fixing_spot=fixing_spot))

    def risk(self, market: Market, *, elapsed: float = 0.0, vol_shift: float = 0.0,
             fixing_spot: float | None = None) -> PortfolioRisk:
        """Return mark and sensitivities, with any supplied expiry fixing held constant."""
        self._validate_scenario(elapsed, vol_shift, fixing_spot)
        fixing = market.spot if fixing_spot is None else fixing_spot
        rows = []
        expiry_kinks = {}
        for position in self.positions:
            unit_price, unit_delivery, unit_cash, volatility = self._mark(
                position, market, elapsed, vol_shift, fixing
            )
            scale = position.signed_shares
            unit_greeks = self._unit_greeks(position, market, elapsed, volatility, unit_delivery,
                                            fixing, fixing_spot is not None)
            scaled = Greeks(*(getattr(unit_greeks, name) * scale for name in GREEK_NAMES))
            if (position.kind != "stock" and not isfinite(unit_greeks.gamma)
                    and elapsed >= position.maturity):
                strike = position.strike
                jump, delta = expiry_kinks.get(strike, (0, 0))
                expiry_kinks[strike] = (jump + scale, delta - scale * (position.kind == "put"))
            rows.append(PositionRisk(position, unit_price, unit_price * scale, scaled,
                                     dollar_exposure(scaled, market.spot), volatility,
                                     scale * unit_delivery, scale * unit_cash))
        net_expiry_kink = any(jump for jump, _ in expiry_kinks.values())
        expiry_delta = sum(delta for _, delta in expiry_kinks.values())

        def aggregate(name: str) -> float:
            values = [getattr(row.greeks, name) for row in rows
                      if not (name in ("delta", "gamma") and row.position.kind != "stock"
                              and elapsed >= row.position.maturity and not isfinite(row.greeks.gamma))]
            if name in ("delta", "gamma") and net_expiry_kink:
                return nan
            return fsum(values) + (expiry_delta if name == "delta" else 0)

        total = Greeks(*(aggregate(name) for name in GREEK_NAMES))
        return PortfolioRisk(fsum(row.value for row in rows), total,
                             dollar_exposure(total, market.spot), tuple(rows))

    @staticmethod
    def _validate_scenario(elapsed: float, vol_shift: float, fixing_spot: float | None) -> None:
        if not isfinite(elapsed) or elapsed < 0:
            raise ValueError("Elapsed time must be finite and nonnegative.")
        if not isfinite(vol_shift):
            raise ValueError("Volatility shift must be finite.")
        if fixing_spot is not None and (not isfinite(fixing_spot) or fixing_spot <= 0):
            raise ValueError("Expiry fixing must be finite and positive.")

    def _needs_centered_tree(self, option: Option, volatility: float) -> bool:
        if self.model != "binomial" or volatility <= 0:
            return False
        return volatility <= 1.0000000001 * abs(option.rate - option.dividend_yield) * sqrt(
            option.maturity / self.steps
        )

    def _mark(self, position: Position, market: Market, elapsed: float, vol_shift: float,
              fixing: float) -> tuple[float, int, float, float | None]:
        if position.kind == "stock":
            return market.spot, 0, 0.0, None
        option = position.option(market, elapsed)
        if elapsed >= position.maturity:
            intrinsic = 0.0 if _at_strike(fixing, option.strike) else option.payoff(fixing)
            if self.settlement == "physical" and intrinsic > 0:
                delivered = option.sign
                cash = -delivered * option.strike
                return delivered * market.spot + cash, delivered, cash, None
            return intrinsic, 0, intrinsic, None
        volatility = (market.volatility if position.volatility is None
                      else max(0.0, position.volatility + vol_shift))
        if self._needs_centered_tree(option, volatility):
            mark = centered_price(option, volatility, self.steps)
        else:
            mark = price(option, volatility, model=self.model, steps=self.steps)
        return mark, 0, 0.0, volatility

    def _unit_greeks(self, position: Position, market: Market, elapsed: float,
                     volatility: float | None, delivery: int, fixing: float,
                     frozen_fixing: bool) -> Greeks:
        if position.kind == "stock":
            return Greeks(1.0, 0.0, 0.0, 0.0, 0.0)
        option = position.option(market, elapsed)
        if volatility is None:
            if frozen_fixing or (elapsed > position.maturity and self.settlement == "cash"):
                return Greeks(delivery, 0.0, 0.0, 0.0, 0.0)
            if _at_strike(fixing, option.strike):
                return Greeks(nan, nan, 0.0, 0.0, 0.0)
            delta = option.sign if option.payoff(fixing) > 0 else 0.0
            return Greeks(delta, 0.0, 0.0, 0.0, 0.0)
        if volatility == 0:
            return _zero_volatility_greeks(option)
        if self._needs_centered_tree(option, volatility):
            return centered_greeks(option, volatility, self.steps)
        return greeks(option, volatility, model=self.model, steps=self.steps)


def _at_strike(spot: float, strike: float) -> bool:
    return isclose(spot, strike, rel_tol=1e-12, abs_tol=1e-10)


def _zero_volatility_greeks(option: Option) -> Greeks:
    if option.exercise == "american":
        return Greeks(nan, nan, nan, nan, nan)
    spot_factor = exp(-option.dividend_yield * option.maturity)
    spot = option.spot * spot_factor
    strike = option.strike * exp(-option.rate * option.maturity)
    if _at_strike(spot, strike):
        return Greeks(nan, nan, nan, nan, nan)
    if option.sign * (spot - strike) < 0:
        return ZERO_GREEKS
    return Greeks(option.sign * spot_factor, 0.0, 0.0,
                  option.sign * (option.dividend_yield * spot - option.rate * strike),
                  option.sign * strike * option.maturity)
