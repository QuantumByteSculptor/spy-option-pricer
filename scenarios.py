"""Full portfolio repricing under SPY spot, volatility, and time shocks."""

from dataclasses import dataclass, replace
from functools import cached_property
from math import fsum, isfinite

from portfolio import DAYS_PER_YEAR, Market, Portfolio, PortfolioRisk, Position


@dataclass(frozen=True)
class Scenario:
    """Relative spot shock in decimal units, absolute vol shock in points, and calendar days."""

    spot_shock: float = 0.0
    vol_points: float = 0.0
    days_forward: float = 0.0

    def __post_init__(self) -> None:
        if not isfinite(self.spot_shock) or self.spot_shock <= -1:
            raise ValueError("The spot shock must leave a positive spot.")
        if not isfinite(self.vol_points):
            raise ValueError("The volatility shock must be finite.")
        if not isfinite(self.days_forward) or self.days_forward < 0:
            raise ValueError("Days forward must be finite and nonnegative.")

    @property
    def elapsed(self) -> float:
        return self.days_forward / DAYS_PER_YEAR

    def market(self, base: Market) -> Market:
        return replace(base, spot=base.spot * (1 + self.spot_shock),
                       volatility=max(0.0, base.volatility + self.vol_points / 100))


@dataclass(frozen=True)
class ScenarioResult:
    market: Market
    value: float
    pnl: float
    entry_pnl: float | None = None
    marks: tuple[float, ...] = ()


@dataclass(frozen=True)
class LegContribution:
    position: Position
    base_mark: float
    scenario_mark: float

    @property
    def scenario_pnl(self) -> float:
        return self.scenario_mark - self.base_mark

    @property
    def base_entry_pnl(self) -> float | None:
        basis = self.position.entry_value
        return None if basis is None else self.base_mark - basis

    @property
    def scenario_entry_pnl(self) -> float | None:
        basis = self.position.entry_value
        return None if basis is None else self.scenario_mark - basis


@dataclass(frozen=True)
class ScenarioEngine:
    portfolio: Portfolio
    base_market: Market

    @cached_property
    def base_marks(self) -> tuple[float, ...]:
        return self.portfolio.marks(self.base_market)

    @cached_property
    def base_value(self) -> float:
        return fsum(self.base_marks)

    def evaluate(self, scenario: Scenario = Scenario(), *,
                 fixing_spot: float | None = None) -> ScenarioResult:
        market = scenario.market(self.base_market)
        marks = self.portfolio.marks(market, elapsed=scenario.elapsed,
                                     vol_shift=scenario.vol_points / 100, fixing_spot=fixing_spot)
        value = fsum(marks)
        basis = self.portfolio.entry_value
        return ScenarioResult(market, value, value - self.base_value,
                              None if basis is None else value - basis, marks)

    def risk(self, scenario: Scenario = Scenario(), *,
             fixing_spot: float | None = None) -> PortfolioRisk:
        return self.portfolio.risk(scenario.market(self.base_market), elapsed=scenario.elapsed,
                                   vol_shift=scenario.vol_points / 100, fixing_spot=fixing_spot)

    def contributions(self, result: ScenarioResult) -> tuple[LegContribution, ...]:
        return tuple(LegContribution(position, base, mark)
                     for position, base, mark in zip(self.portfolio.positions, self.base_marks,
                                                     result.marks, strict=True))

    def expiry_pnl(self, spot: float) -> float:
        """Return P&L with each option settled at the given common expiry spot."""
        return terminal_value(self.portfolio, spot) - self.base_value


def terminal_value(portfolio: Portfolio, spot: float) -> float:
    return fsum(
        position.signed_shares * (
            spot if position.kind == "stock"
            else max(0.0, spot - position.strike) if position.kind == "call"
            else max(0.0, position.strike - spot)
        )
        for position in portfolio.positions
    )


@dataclass(frozen=True)
class ExpiryProfile:
    breakevens: tuple[float, ...]
    flat_breakevens: tuple[tuple[float, float | None], ...]
    max_pnl: float | None
    min_pnl: float | None


def expiry_profile(portfolio: Portfolio, basis: float) -> ExpiryProfile | None:
    """Find exact piecewise-linear extrema for stock and a common option expiry."""
    options = [position for position in portfolio.positions if position.kind != "stock"]
    if not options or len({position.maturity for position in options}) != 1:
        return None
    knots = [0.0, *sorted({position.strike for position in options})]
    pnl = [terminal_value(portfolio, spot) - basis for spot in knots]
    pnl = [0.0 if abs(value) <= 1e-8 else value for value in pnl]
    slope = sum(position.signed_shares for position in portfolio.positions
                if position.kind in ("stock", "call"))
    flat = []
    roots = set()
    for start, end, lower, upper in zip(knots[:-1], knots[1:], pnl[:-1], pnl[1:]):
        if lower == upper == 0:
            flat.append((start, end))
        elif lower * upper < 0:
            roots.add(start - lower * (end - start) / (upper - lower))
    roots.update(spot for spot, value in zip(knots, pnl) if value == 0)
    if slope and pnl[-1] * slope < 0:
        roots.add(knots[-1] - pnl[-1] / slope)
    if slope == 0 and pnl[-1] == 0:
        flat.append((knots[-1], None))
    merged = []
    for start, end in flat:
        if merged and merged[-1][1] == start:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    roots = {root for root in roots if not any(start <= root and (end is None or root <= end)
                                               for start, end in merged)}
    return ExpiryProfile(tuple(sorted(roots)), tuple(merged),
                         max(pnl) if slope <= 0 else None, min(pnl) if slope >= 0 else None)
