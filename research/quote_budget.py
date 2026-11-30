"""Measure the value of more fresh quotes on identical evaluation strikes."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
import json
from pathlib import Path
from random import Random

from stress_smile import archive_sessions, csv_sessions, daily_rate, metric, strike_violations
from pricer import Option, VolatilitySmile, calibrate_smile, price, price_smile_grid

BUDGETS = (3, 5, 9)
BASELINES = ("linear_mid", "linear_iv", "cubic_iv", "cubic_repaired")


def linear_mid(strike, strikes, mids):
    left = min(bisect_right(strikes, strike) - 1, len(strikes) - 2)
    weight = (strike - strikes[left]) / (strikes[left + 1] - strikes[left])
    return mids[left] + weight * (mids[left + 1] - mids[left])


def block_coverage(sessions, *, draws=2000, block=5):
    """Resample paired coverage counts in circular blocks of daily sessions."""
    rng = Random(20261130)
    width = len(sessions)
    columns = len(BASELINES)
    distributions = {name: [] for name in BASELINES}
    deltas = {name: [] for name in BASELINES[:-1]}
    for _ in range(draws):
        numerators = [0] * columns
        denominator = 0
        for offset in range(0, width, block):
            start = rng.randrange(width)
            for k in range(min(block, width - offset)):
                n, hits = sessions[(start + k) % width]
                denominator += n
                for c, hit in enumerate(hits):
                    numerators[c] += hit
        coverage = [100 * value / denominator for value in numerators]
        for name, value in zip(BASELINES, coverage):
            distributions[name].append(value)
        for name, value in zip(BASELINES[:-1], coverage):
            deltas[name].append(coverage[-1] - value)

    def interval(values):
        values.sort()
        return [values[int(0.025 * draws)], values[int(0.975 * draws) - 1]]

    return {
        "sessions": width, "block_length": block, "draws": draws,
        "coverage_interval_pct": {name: interval(values) for name, values in distributions.items()},
        "repaired_minus_baseline_interval_pp": {name: interval(values) for name, values in deltas.items()},
    }


def evaluate(sessions, dividend_yield, *, baselines=False):
    pooled = defaultdict(list)
    by_day = defaultdict(dict)
    counts = Counter()
    checks = defaultdict(Counter)
    paired_days = []
    raw_cubic_checks = Counter()
    comparisons = defaultdict(list)
    by_spread = defaultdict(lambda: defaultdict(list))
    by_moneyness = defaultdict(lambda: defaultdict(list))
    for day, groups, curve in sessions:
        daily = defaultdict(list)
        comparison_day = Counter()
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
                counts["quotes_in_groups_without_nine_distinct_anchors"] += len(quotes)
                continue
            anchor_strikes = set(strikes)
            targets = [(k, bid, ask) for k, _, bid, ask in quotes
                       if strikes[0] < k < strikes[-1] and k not in anchor_strikes]
            if not targets:
                counts["groups_without_held_out_strikes"] += 1
                counts["quotes_in_groups_without_held_out_strikes"] += len(quotes)
                continue
            counts["eligible_groups"] += 1
            base = Option(spot, strikes[4], days / 365,
                          daily_rate(curve, days / 365), dividend_yield, kind)
            try:
                fitted = calibrate_smile(base, tuple((k, (bid + ask) / 2)
                                                     for k, _, bid, ask in anchors))
            except ValueError:
                counts["failed_calibration_groups"] += 1
                counts["quotes_in_failed_calibration_groups"] += len(quotes)
                continue
            counts["evaluated_groups"] += 1
            counts["evaluated_held_out_quotes"] += len(targets)
            counts["calibration_quotes_in_scored_groups"] += len(anchors)
            counts["out_of_range_quotes_in_scored_groups"] += len(quotes) - len(anchors) - len(targets)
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
                if baselines and size == 9:
                    mids = tuple((bid + ask) / 2 for _, _, bid, ask in anchors)
                    comparison_day["total"] += len(targets)
                    raw_marks = list(zip(strikes, mids))
                    for strike, bid, ask in targets:
                        target = replace(base, strike=strike)
                        spread = ask - bid
                        mid = (bid + ask) / 2
                        prices = (
                            linear_mid(strike, strikes, mids),
                            price(target, smile.volatility(strike)),
                            price(target, smile.volatility(strike, interpolation="cubic")),
                            priced[strike],
                        )
                        raw_marks.append((strike, prices[2]))
                        ratio = strike / spot
                        bucket = ("below_97_pct" if ratio < 0.97 else
                                  "97_to_103_pct" if ratio <= 1.03 else "above_103_pct")
                        spread_group = ("up_to_5_cents" if round(100 * spread) <= 5 else
                                        "6_to_15_cents" if round(100 * spread) <= 15 else "over_15_cents")
                        for name, mark in zip(BASELINES, prices):
                            error = abs(mark - mid)
                            row = (bid <= mark <= ask, error, error / spread)
                            comparisons[name].append(row)
                            by_spread[spread_group][name].append(row)
                            by_moneyness[bucket][name].append(row)
                            comparison_day[name] += row[0]
                    raw_cubic_checks.update(strike_violations(base, sorted(raw_marks)))
        if daily:
            by_day[day.isoformat()] = {n: metric(rows) for n, rows in daily.items()}
            if baselines:
                paired_days.append((comparison_day["total"], [comparison_day[m] for m in BASELINES]))
    if not by_day:
        raise ValueError("No groups with nine valid anchors and held-out quotes.")
    result = {
        "sessions": len(by_day),
        "first_session": next(iter(by_day)),
        "last_session": next(reversed(by_day)),
        "groups": dict(counts),
        "summary": {n: metric(rows) for n, rows in pooled.items()},
        "strike_arbitrage_checks": dict(checks),
        "daily": dict(by_day),
    }
    if baselines:
        result["baseline_comparison"] = {
            "summary": {name: metric(rows) for name, rows in comparisons.items()},
            "by_spread": {bucket: {name: metric(rows) for name, rows in methods.items()}
                          for bucket, methods in by_spread.items()},
            "by_moneyness": {bucket: {name: metric(rows) for name, rows in methods.items()}
                             for bucket, methods in by_moneyness.items()},
            "session_block_bootstrap": block_coverage(paired_days),
            "raw_cubic_strike_checks": dict(raw_cubic_checks),
        }
    return result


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
    parser.add_argument("--baselines", action="store_true")
    args = parser.parse_args()
    directory = args.archive_2022 / "day_by_date"
    manifest = json.loads((directory / "manifest.json").read_bytes())
    results = {
        "SPY 2022": evaluate(archive_sessions(directory, manifest, "SPY"), 0.018, baselines=args.baselines),
        "SPY 2024": evaluate(csv_sessions(args.csv_2024, "SPY"), 0.018, baselines=args.baselines),
    }
    if args.qqq_2025:
        results["QQQ 2025"] = evaluate(csv_sessions(args.qqq_2025, "QQQ"), 0.006, baselines=args.baselines)
    if args.figure:
        plot(results, args.figure)
    print(json.dumps(results, indent=2))



if __name__ == "__main__":
    main()
