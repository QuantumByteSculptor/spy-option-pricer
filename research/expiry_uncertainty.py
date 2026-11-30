"""Freeze expiry pricing-error bands on SPY 2022 and score later datasets."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from expiry_holdout import evaluate
from stress_smile import archive_sessions, csv_sessions
from uncertainty import ExpiryErrorBands, ExpiryPricingContext


def observations(sessions, dividend_yield):
    rows = []

    def collect(day, strike, spot, gap, anchor_spread, mark, midpoint):
        context = ExpiryPricingContext(spot, strike, gap, anchor_spread)
        rows.append((day, mark, midpoint, context))

    experiment = evaluate(sessions, dividend_yield=dividend_yield, collect_errors=collect)
    return rows, experiment


def score(rows, bands):
    results = {}
    for name in ("global", "segmented"):
        grouped = defaultdict(list)
        for day, mark, midpoint, context in rows:
            low, high = bands.interval(mark, context, segmented=name == "segmented")
            row = (low <= midpoint <= high, high - low)
            grouped["all"].append(row)
            short_gap, near_spot, narrow = context.segment
            grouped["near_spot" if near_spot else "away_from_spot"].append(row)
            grouped["gap_up_to_14_days" if short_gap else "gap_over_14_days"].append(row)
            grouped["narrow_source_spread" if narrow else "wide_source_spread"].append(row)
        results[name] = {
            label: {
                "quotes": len(values),
                "coverage_pct": 100 * sum(covered for covered, _ in values) / len(values),
                "median_width_usd": median(width for _, width in values),
            }
            for label, values in grouped.items()
        }
    return results


def plot(result, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.2), layout="constrained")
    fig.suptitle("Frozen SPY 2022 expiry error bands")
    datasets = list(result["validation"])
    for index, method in enumerate(("global", "segmented")):
        for axis, key, title, fmt in (
            (axes[0], "coverage_pct", "Held-out midpoint coverage", "%.1f%%"),
            (axes[1], "median_width_usd", "Median full width per share", "$%.2f"),
        ):
            values = [result["validation"][d]["bands"][method]["all"][key] for d in datasets]
            bars = axis.bar([i + (index - 0.5) * 0.34 for i in range(len(datasets))], values,
                            width=0.32, color=("#196c88", "#b65232")[index], label=method.title())
            axis.bar_label(bars, fmt=fmt, padding=3)
            axis.set_xticks(range(len(datasets)), datasets)
            axis.set_title(title)
            axis.margins(y=0.17)
    axes[0].axhline(90, color="#555555", linestyle=":", linewidth=1)
    axes[0].set_ylim(0, 105)
    axes[0].legend(frameon=False, loc="lower right")
    fig.savefig(output, dpi=180, facecolor="white")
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
    training, _ = observations(archive_sessions(directory, manifest, "SPY"), 0.018)
    bands = ExpiryErrorBands.fit((context, abs(mark - midpoint))
                                 for _, mark, midpoint, context in training)
    datasets = [("SPY 2024", args.csv_2024, "SPY", 0.018)]
    if args.qqq_2025:
        datasets.append(("QQQ 2025", args.qqq_2025, "QQQ", 0.006))
    result = {
        "calibration_quotes": len(training),
        "global_radius_fraction_of_spot": bands.global_radius,
        "segments": [
            {"gap_up_to_14_days": key[0], "near_spot": key[1],
             "narrow_source_spread": key[2], "radius_fraction_of_spot": radius}
            for key, radius in bands.segment_radii
        ],
        "validation": {},
    }
    for label, path, ticker, dividend_yield in datasets:
        test, experiment = observations(csv_sessions(path, ticker), dividend_yield)
        if min(row[0] for row in test) <= max(row[0] for row in training):
            raise ValueError("Validation dates must start after calibration dates.")
        result["validation"][label] = {
            "expiry_holdout": experiment,
            "bands": score(test, bands),
        }
    if args.figure:
        plot(result, args.figure)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
