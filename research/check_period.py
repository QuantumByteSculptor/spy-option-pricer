"""Repeat the fixed SPY or QQQ comparisons and check adjacent expiry grids."""

import argparse
from collections import Counter
from dataclasses import replace
import json
from math import exp
from pathlib import Path

from expiry_holdout import evaluate as expiry_holdout, fit_chain
from quote_budget import evaluate as quote_budget, linear_mid
from stress_smile import archive_sessions, csv_sessions, daily_rate
from pricer import Option, convex_strike_marks, price


def normalize(option, marks):
    """Use K/F and price divided by the prepaid forward for this expiry."""
    prepaid = option.spot * exp(-option.dividend_yield * option.maturity)
    forward = prepaid * exp(option.rate * option.maturity)
    return tuple((strike / forward, mark / prepaid) for strike, mark in marks)


def largest_drop(short, long):
    """Maximum decrease between two piecewise linear curves on their overlap."""
    x1, y1 = zip(*short)
    x2, y2 = zip(*long)
    low, high = max(x1[0], x2[0]), min(x1[-1], x2[-1])
    if low >= high:
        return None
    # The difference is linear between consecutive knots from either curve.
    return max(linear_mid(x, x1, y1) - linear_mid(x, x2, y2)
               for x in set(x1).union(x2) if low <= x <= high)


def calendar_checks(sessions, dividend_yield, tolerance=1e-8):
    counts = Counter(grids=0, pairs=0, no_overlap=0, raw_drops=0, repaired_drops=0,
                     repaired_drops_over_1bp=0, sessions_with_repaired_drops=0)
    for _, groups, curve in sessions:
        previous = {}
        affected = False
        for (days, kind), chain in sorted(groups.items()):
            quotes = sorted({q[0]: q for q in chain}.values())
            spot = quotes[0][1]
            option = Option(spot, spot, days / 365, daily_rate(curve, days / 365),
                            dividend_yield, kind)
            fitted = fit_chain(option, quotes)
            if fitted is None:
                continue
            smile, _ = fitted
            lo, hi = smile.points[0][0], smile.points[-1][0]
            strikes = [q[0] for q in quotes if lo <= q[0] <= hi]
            if len(strikes) == len(smile.points):
                continue
            raw = tuple((k, price(replace(option, strike=k),
                                  smile.volatility(k, interpolation="cubic"))) for k in strikes)
            repaired = convex_strike_marks(option, raw)
            grids = normalize(option, raw), normalize(option, repaired)
            counts["grids"] += 1
            prior = previous.get(kind)
            previous[kind] = grids
            if prior is None:
                continue
            drop = largest_drop(prior[1], grids[1])
            if drop is None:
                counts["no_overlap"] += 1
                continue
            counts["pairs"] += 1
            counts["raw_drops"] += largest_drop(prior[0], grids[0]) > tolerance
            counts["repaired_drops"] += drop > tolerance
            counts["repaired_drops_over_1bp"] += drop > 0.0001
            affected |= drop > tolerance
        counts["sessions_with_repaired_drops"] += affected
    return dict(counts, tolerance=tolerance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Prepared CSV or 2022 sample directory")
    parser.add_argument("--ticker", choices=("SPY", "QQQ"), required=True)
    args = parser.parse_args()
    dividend_yield = 0.018 if args.ticker == "SPY" else 0.006
    if args.source.is_dir():
        directory = args.source / "day_by_date"
        manifest = json.loads((directory / "manifest.json").read_bytes())
        sessions = list(archive_sessions(directory, manifest, args.ticker))
    else:
        sessions = list(csv_sessions(args.source, args.ticker))
    strikes = quote_budget(sessions, dividend_yield, baselines=True)
    del strikes["daily"]
    calendars = calendar_checks(sessions, dividend_yield)
    if calendars["grids"] != strikes["groups"]["evaluated_groups"]:
        raise ValueError("Calendar and strike experiments selected different grid counts.")
    print(json.dumps({
        "ticker": args.ticker, "dividend_yield": dividend_yield,
        "strikes": strikes, "calendar": calendars,
        "expiry_holdout": expiry_holdout(sessions, dividend_yield=dividend_yield),
    }, indent=2))


if __name__ == "__main__":
    main()
