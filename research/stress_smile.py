"""Compare strike interpolation and prior-session volatility on matched SPY quotes."""

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
from statistics import median

from backtest import daily_rate, quote_groups
from pricer import Option, VolatilitySmile, calibrate_smile, price

METHODS = {
    "flat": ("Flat ATM", "#6a7076"),
    "three": ("3-point linear", "#196c88"),
    "five": ("5-point linear", "#337a51"),
    "cubic": ("5-point cubic", "#82469b"),
    "prior": ("Prior-session smile", "#b65232"),
}


def calibrate(groups, day, curve, dividend_yield):
    fits = {}
    for (days, kind), quotes in groups.items():
        chain = sorted({q[0]: q for q in quotes}.values())
        anchors = [min(chain, key=lambda q: abs(q[0] / q[1] - ratio))
                   for ratio in (0.94, 0.97, 1.0, 1.03, 1.06)]
        if len({q[0] for q in anchors}) != 5:
            continue
        strike, spot, _, _ = anchors[2]
        option = Option(spot, strike, days / 365, daily_rate(curve, days / 365),
                        dividend_yield, kind)
        try:
            smile = calibrate_smile(option, tuple((k, (b + a) / 2) for k, _, b, a in anchors))
        except ValueError:
            continue
        fits[(day + timedelta(days=days), kind)] = (option, smile, chain)
    return fits


def metric(rows):
    ordered = sorted(row[1] for row in rows)
    return {
        "quotes": len(rows),
        "inside_pct": 100 * sum(row[0] for row in rows) / len(rows),
        "median_abs_usd": median(ordered),
        "p90_abs_usd": ordered[(9 * len(ordered) - 1) // 10],
        "median_spreads": median(row[2] for row in rows),
    }


def strike_violations(option, marks, *, tolerance=1e-8):
    """Count European vertical-spread and butterfly violations on a strike grid."""
    from math import exp

    discount = exp(-option.rate * option.maturity)
    lower, upper = (-discount, 0) if option.kind == "call" else (0, discount)
    slopes = [(right_price - left_price) / (right - left)
              for (left, left_price), (right, right_price) in zip(marks, marks[1:])]
    return {
        "vertical_checks": len(slopes),
        "vertical_violations": sum(not lower - tolerance <= slope <= upper + tolerance
                                   for slope in slopes),
        "butterfly_checks": max(0, len(slopes) - 1),
        "butterfly_violations": sum(right < left - tolerance
                                    for left, right in zip(slopes, slopes[1:])),
    }


def evaluate(directory, dividend_yield):
    source = (directory / "manifest.json").read_bytes()
    manifest = json.loads(source)
    previous = {}
    pooled = defaultdict(list)
    daily = {}
    buckets = defaultdict(lambda: defaultdict(list))
    arbitrage = defaultdict(Counter)
    for entry in sorted(manifest["files"], key=lambda row: row["name"]):
        day_text = entry["name"][:10]
        day = date.fromisoformat(day_text)
        data = (directory / entry["name"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"Checksum mismatch for {entry['name']}")
        current = calibrate(quote_groups(data, day), day, manifest["rates"][day_text],
                            dividend_yield)
        day_rows = defaultdict(list)
        for key, (option, smile, chain) in current.items():
            if key not in previous:
                continue
            prior = previous[key][1]
            three = VolatilitySmile(smile.points[::2])
            anchor_strikes = {strike for strike, _ in smile.points + prior.points}
            lower = max(smile.points[0][0], prior.points[0][0])
            upper = min(smile.points[-1][0], prior.points[-1][0])
            today_marks = defaultdict(list)
            for strike, spot, bid, ask in chain:
                if not lower < strike < upper or strike in anchor_strikes:
                    continue
                target = Option(spot, strike, option.maturity, option.rate, dividend_yield,
                                option.kind)
                mid = (bid + ask) / 2
                spread = ask - bid
                ratio = strike / spot
                bucket = ("Below 97%" if ratio < 0.97 else
                          "Above 103%" if ratio > 1.03 else "97–103%")
                vols = {
                    "flat": smile.points[2][1],
                    "three": three.volatility(strike),
                    "five": smile.volatility(strike),
                    "cubic": smile.volatility(strike, interpolation="cubic"),
                    "prior": prior.volatility(strike),
                }
                for name, vol in vols.items():
                    mark = price(target, vol)
                    today_marks[name].append((strike, mark))
                    error = abs(mark - mid)
                    row = (bid <= mark <= ask, error, error / spread)
                    pooled[name].append(row)
                    day_rows[name].append(row)
                    buckets[bucket][name].append(row)
            for name, marks in today_marks.items():
                arbitrage[name].update(strike_violations(option, marks))
        if day_rows:
            daily[day_text] = {name: metric(rows) for name, rows in day_rows.items()}
        previous = current
    if not daily:
        raise ValueError("No matching held-out quotes across consecutive sessions.")
    return {
        "manifest_sha256": hashlib.sha256(source).hexdigest(),
        "dividend_yield": dividend_yield,
        "sessions": len(daily),
        "summary": {name: metric(rows) for name, rows in pooled.items()},
        "daily": daily,
        "strike_arbitrage_checks": dict(arbitrage),
        "buckets": {bucket: {name: metric(rows) for name, rows in group.items()}
                    for bucket, group in buckets.items()},
    }


def charts(result, directory):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.dates import DateFormatter

    directory.mkdir(parents=True, exist_ok=True)
    summary = result["summary"]
    labels, colors = zip(*METHODS.values())
    fig, axes = plt.subplots(1, 3, figsize=(12.2, 3.5), layout="constrained")
    fig.suptitle("SPY — matched quotes excluded from calibration")
    for axis, key, title, fmt in (
        (axes[0], "inside_pct", "Prices inside bid–ask", "{:.1f}%"),
        (axes[1], "median_abs_usd", "Median absolute error / share", "${:.3f}"),
        (axes[2], "p90_abs_usd", "90th-percentile error / share", "${:.2f}"),
    ):
        values = [summary[name][key] for name in METHODS]
        bars = axis.barh(labels, values, color=colors)
        axis.bar_label(bars, labels=[fmt.format(value) for value in values], padding=3)
        axis.set(xlim=(0, max(values) * 1.30), title=title)
        axis.invert_yaxis()
    fig.savefig(directory / "spy-smile-stress-summary.png", dpi=180, facecolor="white")
    plt.close(fig)

    days = list(result["daily"])
    fig, axis = plt.subplots(figsize=(10.5, 3.7), layout="constrained")
    for name in ("three", "five", "cubic", "prior"):
        label, color = METHODS[name]
        axis.plot([date.fromisoformat(day) for day in days],
                  [result["daily"][day][name]["median_abs_usd"] for day in days],
                  color=color, label=label, linewidth=1.15)
    axis.set(title="Daily median absolute pricing error", ylabel="$ per share", yscale="log")
    axis.xaxis.set_major_formatter(DateFormatter("%b %Y"))
    axis.grid(alpha=0.2)
    axis.legend(ncol=2, frameon=False)
    fig.savefig(directory / "spy-smile-stress-daily.png", dpi=180, facecolor="white")
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(9, 3.7), layout="constrained")
    bucket_names = [name for name in ("Below 97%", "97–103%", "Above 103%")
                    if name in result["buckets"]]
    for index, (name, (label, color)) in enumerate(METHODS.items()):
        axis.bar([slot + (index - 2) * 0.16 for slot in range(len(bucket_names))],
                 [result["buckets"][b][name]["inside_pct"] for b in bucket_names],
                 width=0.15, color=color, label=label)
    axis.set_xticks(range(len(bucket_names)), bucket_names)
    axis.set(title="Bid–ask coverage by strike-to-spot ratio", ylabel="Inside bid–ask (%)")
    axis.legend(ncol=3, frameon=False)
    fig.savefig(directory / "spy-smile-stress-moneyness.png", dpi=180, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("--dividend-yield", type=float, default=0.018)
    parser.add_argument("--figures", type=Path)
    args = parser.parse_args()
    result = evaluate(args.sample / "day_by_date", args.dividend_yield)
    if args.figures:
        charts(result, args.figures)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
