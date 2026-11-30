"""Measure how much a fresh near-spot quote restores a prior-session smile."""

import argparse
from collections import defaultdict
from dataclasses import replace
import json
from pathlib import Path

from stress_smile import archive_sessions, calibrate, csv_sessions, metric
from pricer import convex_strike_marks, price

METHODS = {
    "prior": ("Prior smile", "#b65232"),
    "flat": ("Fresh quote only", "#6a7076"),
    "refresh_strike": ("Refresh at fixed strikes", "#196c88"),
    "refresh_moneyness": ("Refresh at fixed moneyness", "#337a51"),
    "oracle": ("Five fresh quotes", "#82469b"),
}


def evaluate(sessions, dividend_yield):
    previous = {}
    pooled = defaultdict(list)
    evaluated = {}
    for day, groups, curve in sessions:
        current = calibrate(groups, day, curve, dividend_yield)
        daily = defaultdict(list)
        for key, (option, today, chain) in current.items():
            if key not in previous:
                continue
            prior_option, prior, _ = previous[key]
            strike_scale = option.spot / prior_option.spot
            previous_strikes = (option.strike, option.strike / strike_scale)
            if not all(prior.points[0][0] <= k <= prior.points[-1][0] for k in previous_strikes):
                continue
            atm = today.volatility(option.strike)
            fixed = prior.reanchor(option.strike, atm)
            shifted = prior.reanchor(option.strike, atm, strike_scale=strike_scale)
            anchors = {strike for strike, _ in today.points + prior.points}
            lower = max(smile.points[0][0] for smile in (prior, shifted, today))
            upper = min(smile.points[-1][0] for smile in (prior, shifted, today))
            targets = [(strike, bid, ask) for strike, _, bid, ask in chain
                       if lower < strike < upper and strike not in anchors]
            if len(targets) < 2:
                continue
            modeled = {name: [] for name in METHODS}
            for strike, _, _ in targets:
                target = replace(option, strike=strike)
                vols = {
                    "prior": prior.volatility(strike),
                    "flat": atm,
                    "refresh_strike": fixed.volatility(strike),
                    "refresh_moneyness": shifted.volatility(strike),
                    "oracle": today.volatility(strike, interpolation="cubic"),
                }
                for name, vol in vols.items():
                    modeled[name].append((strike, price(target, vol)))
            for name in METHODS:
                modeled[name] = convex_strike_marks(option, tuple(modeled[name]))
            for name, marks in modeled.items():
                for (_, mark), (_, bid, ask) in zip(marks, targets):
                    error = abs(mark - (bid + ask) / 2)
                    row = (bid <= mark <= ask, error, error / (ask - bid))
                    daily[name].append(row)
                    pooled[name].append(row)
        if daily:
            evaluated[day.isoformat()] = {name: metric(rows) for name, rows in daily.items()}
        previous = current
    if not evaluated:
        raise ValueError("No matching held-out quotes for the refresh comparison.")
    return {
        "sessions": len(evaluated),
        "first_session": next(iter(evaluated)),
        "last_session": next(reversed(evaluated)),
        "summary": {name: metric(rows) for name, rows in pooled.items()},
    }


def plot(result, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels, colors = zip(*METHODS.values())
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.2), layout="constrained")
    fig.suptitle(title)
    for axis, key, heading, fmt in (
        (axes[0], "inside_pct", "Prices inside bid–ask", "{:.1f}%"),
        (axes[1], "median_abs_usd", "Median absolute error per share", "${:.3f}"),
    ):
        values = [result["summary"][name][key] for name in METHODS]
        bars = axis.barh(labels, values, color=colors)
        axis.bar_label(bars, labels=[fmt.format(value) for value in values], padding=4)
        axis.set(xlim=(0, max(values) * 1.22), title=heading)
        axis.invert_yaxis()
    fig.savefig(path, dpi=180, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("--external-csv", action="store_true")
    parser.add_argument("--figure", type=Path)
    parser.add_argument("--dividend-yield", type=float, default=0.018)
    args = parser.parse_args()
    if args.external_csv:
        sessions = csv_sessions(args.sample, "SPY")
    else:
        directory = args.sample / "day_by_date"
        manifest = json.loads((directory / "manifest.json").read_bytes())
        sessions = archive_sessions(directory, manifest, "SPY")
    result = evaluate(sessions, args.dividend_yield)
    if args.figure:
        years = result["first_session"][:4]
        plot(result, args.figure, f"SPY {years} — renewing the prior-session volatility smile")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
