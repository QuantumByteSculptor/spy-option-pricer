"""Compare strike interpolation and prior-session volatility on matched SPY quotes."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
import hashlib
import json
from math import isfinite
from pathlib import Path
from statistics import median

from backtest import daily_rate, quote_groups
from pricer import Option, VolatilitySmile, calibrate_smile, convex_strike_marks, price

METHODS = {
    "flat": ("Flat ATM", "#6a7076"),
    "three": ("3-point linear", "#196c88"),
    "five": ("5-point linear", "#337a51"),
    "cubic": ("5-point cubic", "#82469b"),
    "convex": ("5-point cubic + convex repair", "#156e73"),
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


def archive_sessions(directory, manifest, ticker):
    for entry in sorted(manifest["files"], key=lambda row: row["name"]):
        day_text = entry["name"][:10]
        data = (directory / entry["name"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"Checksum mismatch for {entry['name']}")
        day = date.fromisoformat(day_text)
        yield day, quote_groups(data, day, ticker=ticker), manifest["rates"][day_text]


def csv_sessions(path, ticker):
    """Read standardized option chains and maturity-independent daily rate proxies."""
    sessions = {}
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        required = {"date", "ticker", "expiration", "type", "strike", "spot", "bid", "ask", "rate"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"CSV must contain: {', '.join(sorted(required))}")
        for row in reader:
            if row["ticker"].strip().upper() != ticker:
                continue
            day = date.fromisoformat(row["date"])
            rate = float(row["rate"])
            spot = float(row["spot"])
            if not isfinite(rate) or not isfinite(spot) or spot <= 0:
                raise ValueError(f"Invalid rate or spot for {ticker} on {day}.")
            groups, day_rate, day_spot = sessions.setdefault(day, (defaultdict(list), rate, spot))
            if rate != day_rate or spot != day_spot:
                raise ValueError(f"Expected a common spot and rate for {ticker} on {day}.")
            if not row["bid"].strip() or not row["ask"].strip():
                continue
            days = (date.fromisoformat(row["expiration"]) - day).days
            strike, bid, ask = (float(row[key]) for key in ("strike", "bid", "ask"))
            kind = row["type"].strip().lower()
            if kind not in ("call", "put"):
                raise ValueError(f"Invalid option type: {kind!r}.")
            if (15 <= days <= 90 and all(map(isfinite, (strike, bid, ask)))
                    and 0 < bid < ask and 0.9 <= strike / spot <= 1.1):
                groups[days, kind].append((strike, spot, bid, ask))
    for day, (groups, rate, _) in sorted(sessions.items()):
        yield day, groups, [rate * 100] * 7


def evaluate(directory, dividend_yield, *, ticker="SPY", external_csv=False):
    if external_csv:
        with directory.open("rb") as file:
            digest = hashlib.sha256()
            for block in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(block)
            fingerprint = digest.hexdigest()
        sessions = csv_sessions(directory, ticker)
    else:
        source = (directory / "manifest.json").read_bytes()
        fingerprint = hashlib.sha256(source).hexdigest()
        sessions = archive_sessions(directory, json.loads(source), ticker)
    previous = {}
    pooled = defaultdict(list)
    daily = {}
    buckets = defaultdict(lambda: defaultdict(list))
    arbitrage = defaultdict(Counter)
    for day, groups, curve in sessions:
        day_text = day.isoformat()
        current = calibrate(groups, day, curve, dividend_yield)
        day_rows = defaultdict(list)
        for key, (option, smile, chain) in current.items():
            if key not in previous:
                continue
            prior = previous[key][1]
            three = VolatilitySmile(smile.points[::2])
            anchor_strikes = {strike for strike, _ in smile.points + prior.points}
            lower = max(smile.points[0][0], prior.points[0][0])
            upper = min(smile.points[-1][0], prior.points[-1][0])
            grid = tuple(
                (strike, price(Option(option.spot, strike, option.maturity, option.rate,
                                      dividend_yield, option.kind),
                               smile.volatility(strike, interpolation="cubic")))
                for strike in sorted({q[0] for q in chain
                                      if smile.points[0][0] <= q[0] <= smile.points[-1][0]}
                                     | {k for k, _ in smile.points})
            )
            repaired = dict(convex_strike_marks(option, grid))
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
                predicted = {name: price(target, vol) for name, vol in vols.items()}
                predicted["convex"] = repaired[strike]
                for name, mark in predicted.items():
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
        "ticker": ticker,
        ("csv_sha256" if external_csv else "manifest_sha256"): fingerprint,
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
    fig.suptitle(f"{result['ticker']} — matched quotes excluded from calibration")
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
    for name in ("three", "five", "cubic", "convex", "prior"):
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
        axis.bar([slot + (index - (len(METHODS) - 1) / 2) * 0.16 for slot in range(len(bucket_names))],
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
    parser.add_argument("--ticker", type=str.upper, default="SPY")
    parser.add_argument("--external-csv", action="store_true")
    parser.add_argument("--dividend-yield", type=float, default=0.018)
    parser.add_argument("--figures", type=Path)
    args = parser.parse_args()
    source = args.sample if args.external_csv else args.sample / "day_by_date"
    result = evaluate(source, args.dividend_yield, ticker=args.ticker,
                      external_csv=args.external_csv)
    if args.figures:
        charts(result, args.figures)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
