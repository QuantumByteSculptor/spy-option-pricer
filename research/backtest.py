"""Validate flat-volatility SPY marks on held-out historical strikes."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import replace
from datetime import date
import hashlib
import io
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pricer import Option, calibrate_smile, implied_volatility, price

MODELS = (("black_scholes", "european"), ("binomial", "american"))
TENORS = (1 / 12, 0.25, 1, 2, 5, 10, 30)


def daily_rate(curve, maturity):
    points = [(term, value) for term, value in zip(TENORS, curve) if value is not None]
    for (left, low), (right, high) in zip(points, points[1:]):
        if left <= maturity <= right:
            return (low + (high - low) * (maturity - left) / (right - left)) / 100
    return (points[0][1] if maturity < points[0][0] else points[-1][1]) / 100


def quote_groups(data, day, *, ticker="SPY"):
    groups = defaultdict(list)
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        if row["underlying"] != ticker or row["style"] != "A":
            continue
        # Exclude nonstandard option roots and quotes without a positive spread.
        if not row["contract"][len(ticker):len(ticker) + 1].isdigit() or not all(
            row[key] for key in ("bid", "ask", "underlying_close")
        ):
            continue
        days = (date.fromisoformat(row["expiration"]) - day).days
        strike, spot, bid, ask = (
            float(row[key]) for key in ("strike", "underlying_close", "bid", "ask")
        )
        if 15 <= days <= 90 and spot > 0 and 0 < bid < ask and 0.9 <= strike / spot <= 1.1:
            groups[days, row["type"]].append((strike, spot, bid, ask))
    return groups


def smile_partition(quotes):
    # Use strike locations alone to select calibration and evaluation contracts.
    by_strike = {quote[0]: quote for quote in quotes}
    chain = sorted(by_strike.values())
    if len(chain) < 4:
        return (), ()
    anchors = tuple(min(chain, key=lambda q: abs(q[0] / q[1] - ratio))
                    for ratio in (0.94, 1.00, 1.06))
    left, center, right = (q[0] for q in anchors)
    if not left < center < right:
        return (), ()
    candidates = [q for q in chain if left < q[0] < right and q[0] != center]
    if len(candidates) > 8:
        candidates = [candidates[round(i * (len(candidates) - 1) / 7)] for i in range(8)]
    return anchors, candidates


def validate(directory, steps, dividend_yield, *, compare_smile=False):
    manifest_file = directory / "manifest.json"
    manifest_bytes = manifest_file.read_bytes()
    manifest = json.loads(manifest_bytes)
    errors = defaultdict(list)
    counts = Counter()
    evaluated_days = set()
    for entry in manifest["files"]:
        data = (directory / entry["name"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"Checksum mismatch for {entry['name']}")
        date_text = entry["name"][:10]
        day = date.fromisoformat(date_text)
        for (days, kind), quotes in quote_groups(data, day).items():
            if compare_smile:
                anchors, targets = smile_partition(quotes)
                if not targets:
                    continue
                strike, spot, bid, ask = anchors[1]
            else:
                strike, spot, bid, ask = min(
                    quotes, key=lambda quote: (
                        abs(quote[0] / quote[1] - 1), quote[3] - quote[2], quote[0]
                    )
                )
                targets = [quote for quote in quotes if quote[0] != strike]
                if not targets:
                    continue
            counts["eligible_groups"] += 1
            maturity = days / 365
            base = Option(spot, strike, maturity,
                          daily_rate(manifest["rates"][date_text], maturity),
                          dividend_yield, kind)
            fits = {}
            for model, exercise in MODELS:
                option = replace(base, exercise=exercise)
                try:
                    if compare_smile:
                        smile = calibrate_smile(option, tuple(
                            (k, (b + a) / 2) for k, _, b, a in anchors
                        ), model=model, steps=steps)
                        fits[model] = (smile.volatility(strike), smile)
                    else:
                        fits[model] = (implied_volatility(
                            option, (bid + ask) / 2, model=model, steps=steps
                        ), None)
                except ValueError:
                    counts[f"failed_{model}"] += 1
            if len(fits) != len(MODELS):
                continue
            counts["evaluated_groups"] += 1
            evaluated_days.add(day)
            for target, target_spot, target_bid, target_ask in targets:
                counts["held_out_quotes"] += 1
                mid = (target_bid + target_ask) / 2
                spread = target_ask - target_bid
                for model, exercise in MODELS:
                    option = replace(base, strike=target, spot=target_spot, exercise=exercise)
                    flat, smile = fits[model]
                    variants = [(model, flat)]
                    if smile is not None:
                        variants.append((f"{model}_smile", smile.volatility(target)))
                    for label, vol in variants:
                        prediction = price(option, vol, model=model, steps=steps)
                        error = abs(prediction - mid)
                        errors[label].append(
                            (target_bid <= prediction <= target_ask, error, error / spread)
                        )
    if not evaluated_days:
        raise ValueError("No groups with an anchor and held-out quotes for both models.")
    return {
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "sample_sessions": len(manifest["files"]),
        "evaluated_sessions": len(evaluated_days),
        "first_session": min(evaluated_days).isoformat(),
        "last_session": max(evaluated_days).isoformat(),
        "eligible_groups": counts["eligible_groups"],
        "evaluated_groups": counts["evaluated_groups"],
        "held_out_quotes": counts["held_out_quotes"],
        "steps": steps,
        "dividend_yield": dividend_yield,
        "failed_calibration_groups": {model: counts[f"failed_{model}"] for model, _ in MODELS},
        "models": {
            model: {
                "within_spread_pct": 100 * sum(row[0] for row in results) / len(results),
                "median_absolute_error_usd": median(row[1] for row in results),
                "median_absolute_error_spreads": median(row[2] for row in results),
            }
            for model, results in errors.items()
        },
    }


def plot_summary(result, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    models = [result["models"][model] for model, _ in MODELS]
    labels = ["European Black–Scholes", "American CRR"]
    colors = ["#196C88", "#B65232"]
    if "black_scholes_smile" in result["models"]:
        models.extend(result["models"][f"{model}_smile"] for model, _ in MODELS)
        labels = [f"{label} · flat" for label in labels] + [
            f"{label} · smile" for label in labels
        ]
        colors = colors * 2
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.4), layout="constrained")
    fig.suptitle(
        f"SPY held-out strikes — {result['held_out_quotes']:,} quotes, "
        f"{result['evaluated_sessions']} sessions"
    )
    for axis, field, title, unit in (
        (axes[0], "within_spread_pct", "Prices inside bid–ask", "%"),
        (axes[1], "median_absolute_error_spreads", "Median absolute error", "× spread"),
    ):
        values = [model[field] for model in models]
        bars = axis.barh(labels, values, color=colors, height=0.5)
        axis.invert_yaxis()
        axis.bar_label(bars, labels=[f"{value:.2f} {unit}" for value in values], padding=4)
        axis.set(xlim=(0, 1.35 * max(values)), title=title)
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.tick_params(axis="y", length=0)
    fig.savefig(output, dpi=200, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path, help="Extracted HistoricalData.net sample folder")
    parser.add_argument("--steps", type=int, default=80)
    parser.add_argument("--dividend-yield", type=float, default=0.018)
    parser.add_argument("--figure", type=Path, help="Optional PNG output (requires matplotlib)")
    parser.add_argument("--compare-smile", action="store_true")
    args = parser.parse_args()
    result = validate(args.sample / "day_by_date", args.steps, args.dividend_yield,
                      compare_smile=args.compare_smile)
    if args.figure:
        plot_summary(result, args.figure)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
