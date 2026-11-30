"""Price entirely held-out expiries using only two neighboring option chains."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import json
from math import exp, sqrt
from pathlib import Path
from statistics import median

from stress_smile import archive_sessions, csv_sessions, daily_rate, metric, strike_violations
from pricer import (Option, _expiry_variances, _interpolate_total_variance, calibrate_smile,
                    convex_strike_marks, price)


def fit_chain(option, quotes):
    anchors = [min(quotes, key=lambda q: abs(q[0] / option.spot - (0.94 + i * 0.015)))
               for i in range(9)]
    if len({q[0] for q in anchors}) != 9:
        return None
    try:
        smile = calibrate_smile(option, tuple((k, (bid + ask) / 2)
                                             for k, _, bid, ask in anchors))
        return smile, median(ask - bid for _, _, bid, ask in anchors)
    except ValueError:
        return None


def evaluate(sessions, *, dividend_yield=0.018, collect_errors=None):
    summary = defaultdict(list)
    by_gap = defaultdict(lambda: defaultdict(list))
    by_spread = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    checks = defaultdict(Counter)
    daily_wins = Counter()
    inverted = defaultdict(list)
    for day, groups, curve in sessions:
        daily = defaultdict(list)
        for kind in ("call", "put"):
            days = sorted(d for d, k in groups if k == kind)
            if len(days) < 3:
                continue
            # Reserve alternating expiries before any calibration is attempted.
            options = {}
            smiles = {}
            for d in days:
                spot = groups[d, kind][0][1]
                options[d] = Option(spot, spot, d / 365, daily_rate(curve, d / 365),
                                    dividend_yield, kind)
            for d in days[::2]:
                smile = fit_chain(options[d], groups[d, kind])
                if smile is not None:
                    smiles[d] = smile

            for short_day, target_day, long_day in zip(days[::2], days[1::2], days[2::2]):
                counts["eligible_expiry_groups"] += 1
                if short_day not in smiles or long_day not in smiles:
                    continue
                short = options[short_day], smiles[short_day][0]
                long = options[long_day], smiles[long_day][0]
                anchor_spread = max(smiles[short_day][1], smiles[long_day][1])
                nearer = short if target_day - short_day <= long_day - target_day else long
                base = options[target_day]
                if not short[0].spot == base.spot == long[0].spot:
                    continue
                gap = long_day - short_day
                bucket = "1–7 days" if gap <= 7 else "8–14 days" if gap <= 14 else "15+ days"
                raw = defaultdict(list)
                targets = []
                for strike, _, bid, ask in sorted(
                    {q[0]: q for q in groups[target_day, kind]}.values()
                ):
                    target = replace(base, strike=strike)
                    try:
                        left, right = _expiry_variances(target, short, long)
                    except ValueError:
                        continue
                    target_carry = (target.rate - target.dividend_yield) * target.maturity
                    neighbor, neighbor_smile = nearer
                    neighbor_carry = (neighbor.rate - neighbor.dividend_yield) * neighbor.maturity
                    near_vol = neighbor_smile.volatility(
                        strike * exp(neighbor_carry - target_carry), interpolation="cubic"
                    )
                    weight = (target_day - short_day) / gap
                    is_inverted = right < left
                    raw["nearest"].append((strike, price(target, near_vol)))
                    for name, pooling in (("variance", False), ("pooled", True)):
                        variance = _interpolate_total_variance(
                            left, right, weight, pool_decreasing_variance=pooling
                        )
                        vol = sqrt(variance / target.maturity)
                        raw[name].append((strike, price(target, vol)))
                    targets.append((bid, ask, is_inverted))
                if len(targets) < 2:
                    continue
                counts["evaluated_expiry_groups"] += 1
                counts["quotes_with_decreasing_endpoint_variance"] += sum(row[2] for row in targets)
                counts["groups_with_decreasing_endpoint_variance"] += any(row[2] for row in targets)
                for name, marks in raw.items():
                    repaired = convex_strike_marks(base, tuple(marks))
                    checks[name].update(strike_violations(base, repaired))
                    for (strike, mark), (bid, ask, is_inverted) in zip(repaired, targets):
                        error = abs(mark - (bid + ask) / 2)
                        if name == "variance" and collect_errors is not None:
                            collect_errors(day, strike, base.spot, gap, anchor_spread, mark, (bid + ask) / 2)
                        spread = ask - bid
                        row = (bid <= mark <= ask, error, error / spread)
                        cents = round(100 * spread)
                        spread_bucket = ("Up to 5 cents" if cents <= 5 else
                                         "6–15 cents" if cents <= 15 else "Over 15 cents")
                        by_spread[spread_bucket][name].append(row)
                        summary[name].append(row)
                        by_gap[bucket][name].append(row)
                        daily[name].append(row)
                        if is_inverted:
                            inverted[name].append(row)
        if daily:
            counts["sessions"] += 1
            near, variance = (metric(daily[name])["median_abs_usd"]
                              for name in ("nearest", "variance"))
            daily_wins["variance" if variance < near else "nearest" if near < variance else "tie"] += 1
    if not summary:
        raise ValueError("No held-out expiry groups with two usable neighbors.")
    return {
        "counts": dict(counts),
        "summary": {name: metric(rows) for name, rows in summary.items()},
        "gap_buckets": {gap: {name: metric(rows) for name, rows in models.items()}
                        for gap, models in by_gap.items()},
        "spread_buckets": {spread: {name: metric(rows) for name, rows in models.items()}
                           for spread, models in by_spread.items()},
        "strike_arbitrage_checks": dict(checks),
        "decreasing_variance_subset": {name: metric(rows) for name, rows in inverted.items()},
        "daily_median_wins": dict(daily_wins),
    }


def plot(results, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2), layout="constrained")
    fig.suptitle("SPY — pricing an expiry with no quotes from that expiry")
    names = ("nearest", "variance", "pooled")
    for index, (year, result) in enumerate(results.items()):
        for axis, key, title, unit in (
            (axes[0], "inside_pct", "Prices inside bid–ask", "%"),
            (axes[1], "median_abs_usd", "Median absolute error", "$ per share"),
            (axes[2], "p90_abs_usd", "90th-percentile absolute error", "$ per share"),
        ):
            values = [result["summary"][name][key] for name in names]
            bars = axis.bar([i + (index - 0.5) * 0.34 for i in range(len(names))], values,
                            width=0.32, color=("#196c88", "#b65232")[index], label=year)
            axis.bar_label(bars, fmt="%.2f", padding=2, fontsize=8)
            axis.set_xticks(range(len(names)), ("Nearest expiry", "Total variance", "Pooled endpoints"))
            axis.set(title=title, ylabel=unit)
            axis.margins(y=0.18)
    axes[0].legend(frameon=False)
    fig.savefig(path, dpi=180, facecolor="white")
    plt.close(fig)


def plot_spreads(results, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axis = plt.subplots(figsize=(8, 3.2), layout="constrained")
    labels = [label for label in ("Up to 5 cents", "6–15 cents", "Over 15 cents")
              if all(label in result["spread_buckets"] for result in results.values())]
    for index, (year, result) in enumerate(results.items()):
        values = [result["spread_buckets"][label]["variance"]["inside_pct"] for label in labels]
        bars = axis.bar([i + (index - 0.5) * 0.36 for i in range(len(labels))],
                        values, width=0.34, color=("#196c88", "#b65232")[index], label=year)
        axis.bar_label(bars, fmt="%.1f%%", padding=3)
    axis.set_xticks(range(len(labels)), labels)
    axis.set(title="Held-out SPY expiries — coverage by quoted spread",
             ylabel="Prices inside bid–ask (%)", ylim=(0, 100))
    axis.legend(frameon=False)
    fig.savefig(path, dpi=180, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_2022", type=Path)
    parser.add_argument("csv_2024", type=Path)
    parser.add_argument("--figure", type=Path)
    parser.add_argument("--spread-figure", type=Path)
    args = parser.parse_args()
    directory = args.archive_2022 / "day_by_date"
    manifest = json.loads((directory / "manifest.json").read_bytes())
    results = {
        "2022": evaluate(archive_sessions(directory, manifest, "SPY")),
        "2024": evaluate(csv_sessions(args.csv_2024, "SPY")),
    }
    if args.figure:
        plot(results, args.figure)
    if args.spread_figure:
        plot_spreads(results, args.spread_figure)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
