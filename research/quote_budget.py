"""Measure the value of more fresh quotes on identical evaluation strikes."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from stress_smile import archive_sessions, csv_sessions, daily_rate, metric, strike_violations
from pricer import Option, VolatilitySmile, calibrate_smile, price_smile_grid

BUDGETS = (3, 5, 9)


def evaluate(sessions, dividend_yield):
    pooled = defaultdict(list)
    by_day = defaultdict(dict)
    counts = Counter()
    checks = defaultdict(Counter)
    for day, groups, curve in sessions:
        daily = defaultdict(list)
        for (days, kind), quotes in groups.items():
            quotes = sorted({q[0]: q for q in quotes}.values())
            counts["prefiltered_groups"] += 1
            counts["prefiltered_distinct_quotes"] += len(quotes)
            spot = quotes[0][1]
            anchors = tuple(min(quotes, key=lambda q: abs(q[0] / spot - ratio))
                            for ratio in (0.94 + i * 0.015 for i in range(9)))
            strikes = tuple(q[0] for q in anchors)
            if len(set(strikes)) != 9:
                counts["groups_without_nine_distinct_anchors"] += 1
                continue
            anchor_strikes = set(strikes)
            targets = [(k, bid, ask) for k, _, bid, ask in quotes
                       if strikes[0] < k < strikes[-1] and k not in anchor_strikes]
            if not targets:
                counts["groups_without_held_out_strikes"] += 1
                continue
            counts["eligible_groups"] += 1
            base = Option(spot, strikes[4], days / 365,
                          daily_rate(curve, days / 365), dividend_yield, kind)
            try:
                fitted = calibrate_smile(base, tuple((k, (bid + ask) / 2)
                                                     for k, _, bid, ask in anchors))
            except ValueError:
                counts["failed_calibration_groups"] += 1
                continue
            counts["evaluated_groups"] += 1
            counts["evaluated_held_out_quotes"] += len(targets)
            grid = tuple(k for k, _, _ in targets)
            for size in BUDGETS:
                smile = VolatilitySmile(fitted.points[::8 // (size - 1)])
                marks = price_smile_grid(base, smile, grid)
                checks[size].update(strike_violations(base, marks))
                priced = dict(marks)
                for strike, bid, ask in targets:
                    mark = priced[strike]
                    error = abs(mark - (bid + ask) / 2)
                    row = (bid <= mark <= ask, error, error / (ask - bid))
                    daily[size].append(row)
                    pooled[size].append(row)
        if daily:
            by_day[day.isoformat()] = {n: metric(rows) for n, rows in daily.items()}
    if not by_day:
        raise ValueError("No groups with nine valid anchors and held-out quotes.")
    return {
        "sessions": len(by_day),
        "first_session": next(iter(by_day)),
        "last_session": next(reversed(by_day)),
        "groups": dict(counts),
        "summary": {n: metric(rows) for n, rows in pooled.items()},
        "strike_arbitrage_checks": dict(checks),
        "daily": dict(by_day),
    }


def plot(results, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.2), layout="constrained")
    fig.suptitle("How much do extra calibration quotes help?")
    for (label, result), color in zip(results.items(), ("#196c88", "#b65232", "#337a51")):
        summary = result["summary"]
        for axis, key, title, unit in (
            (axes[0], "inside_pct", "Prices inside bid–ask", "%"),
            (axes[1], "median_abs_usd", "Median absolute error", "$ per share"),
            (axes[2], "p90_abs_usd", "90th-percentile absolute error", "$ per share"),
        ):
            axis.plot(BUDGETS, [summary[n][key] for n in BUDGETS],
                      "o-", color=color, label=label)
            axis.set(title=title, xlabel="Fresh quotes per expiry and option type", ylabel=unit,
                     xticks=BUDGETS)
            axis.grid(alpha=0.2)
    axes[0].set_ylim(0, 100)
    for axis in axes[1:]:
        axis.set_ylim(bottom=0)
    axes[0].legend(frameon=False)
    fig.savefig(path, dpi=180, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_2022", type=Path)
    parser.add_argument("csv_2024", type=Path)
    parser.add_argument("--qqq-2025", type=Path)
    parser.add_argument("--figure", type=Path)
    args = parser.parse_args()
    directory = args.archive_2022 / "day_by_date"
    manifest = json.loads((directory / "manifest.json").read_bytes())
    results = {
        "SPY 2022": evaluate(archive_sessions(directory, manifest, "SPY"), 0.018),
        "SPY 2024": evaluate(csv_sessions(args.csv_2024, "SPY"), 0.018),
    }
    if args.qqq_2025:
        results["QQQ 2025"] = evaluate(csv_sessions(args.qqq_2025, "QQQ"), 0.006)
    if args.figure:
        plot(results, args.figure)
    print(json.dumps(results, indent=2))



if __name__ == "__main__":
    main()
