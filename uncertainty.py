"""Empirical error intervals for same-session expiry marks."""

from collections import defaultdict
from dataclasses import dataclass
from math import ceil, isfinite


@dataclass(frozen=True)
class ExpiryPricingContext:
    spot: float
    strike: float
    expiry_gap_days: int
    anchor_spread: float

    def __post_init__(self):
        if (not all(map(isfinite, (self.spot, self.strike, self.anchor_spread)))
                or self.spot <= 0 or self.strike <= 0 or self.anchor_spread < 0
                or not isfinite(self.expiry_gap_days) or self.expiry_gap_days <= 0):
            raise ValueError("Expected finite nonnegative spreads and positive inputs.")

    @property
    def segment(self) -> tuple[bool, bool, bool]:
        return (self.expiry_gap_days <= 14,
                abs(self.strike / self.spot - 1) <= 0.03,
                self.anchor_spread / self.spot <= 0.00025)


@dataclass(frozen=True)
class ExpiryErrorBands:
    """Frozen symmetric bands calibrated on historical absolute errors."""

    global_radius: float
    segment_radii: tuple[tuple[tuple[bool, bool, bool], float], ...]

    def __post_init__(self):
        radii = [self.global_radius, *(radius for _, radius in self.segment_radii)]
        if any(not isfinite(radius) or radius < 0 for radius in radii):
            raise ValueError("Error-band radii must be finite and nonnegative.")

    def interval(self, mark: float, context: ExpiryPricingContext, *,
                 segmented: bool = False) -> tuple[float, float]:
        if not isfinite(mark) or mark < 0:
            raise ValueError("The model mark must be finite and nonnegative.")
        radius = self.global_radius
        if segmented:
            radius = dict(self.segment_radii).get(context.segment, radius)
        width = radius * context.spot
        upper = mark + width
        if not isfinite(upper):
            raise ValueError("The error band exceeds the floating-point range.")
        return max(0.0, mark - width), upper

    @classmethod
    def fit(cls, observations, *, coverage: float = 0.90,
            min_segment: int = 200) -> "ExpiryErrorBands":
        """Fit (pricing context, absolute error) pairs from completed sessions."""
        if not 0 < coverage < 1 or min_segment < 1:
            raise ValueError("Coverage must be between zero and one and the sample minimum positive.")

        def quantile(values):
            rank = min(len(values), ceil((len(values) + 1) * coverage))
            return sorted(values)[rank - 1]

        groups = defaultdict(list)
        all_errors = []
        for context, error in observations:
            if not isfinite(error) or error < 0:
                raise ValueError("Expected finite nonnegative absolute errors.")
            normalized = error / context.spot
            groups[context.segment].append(normalized)
            all_errors.append(normalized)
        if not all_errors:
            raise ValueError("No observations supplied to fit error bands.")
        return cls(quantile(all_errors), tuple(
            (key, quantile(values)) for key, values in sorted(groups.items())
            if len(values) >= min_segment
        ))
