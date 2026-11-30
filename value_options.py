"""Value European options at requested strikes using one snapshot of quotes."""

import argparse
import csv
from dataclasses import asdict
from datetime import date
import json
from math import isfinite
from pathlib import Path

from pricer import Option, calibrate_smile, price_smile_grid


def read_quotes(path):
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not {"strike", "bid", "ask"}.issubset(reader.fieldnames or ()):
            raise ValueError("CSV must have strike, bid, and ask columns.")
        quotes = []
        for row in reader:
            try:
                strike, bid, ask = (float(row[key]) for key in ("strike", "bid", "ask"))
            except (TypeError, ValueError):
                raise ValueError(f"CSV line {reader.line_num} has a missing or invalid number.") from None
            if (not all(map(isfinite, (strike, bid, ask)))
                    or strike <= 0 or bid < 0 or ask <= 0 or bid > ask):
                raise ValueError(f"CSV line {reader.line_num} needs a positive strike and 0 <= bid <= ask.")
            quotes.append((strike, bid, ask))
    if len(quotes) < 2:
        raise ValueError("At least two calibration quotes are required.")
    quotes.sort()
    if any(left[0] == right[0] for left, right in zip(quotes, quotes[1:])):
        raise ValueError("Calibration quotes must have distinct strikes.")
    return quotes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("quotes", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--expiry", type=date.fromisoformat, required=True)
    parser.add_argument("--spot", type=float, required=True)
    parser.add_argument("--rate", type=float, required=True, help="Annualized continuous rate, decimal")
    parser.add_argument("--dividend-yield", type=float, required=True, help="Annualized yield, decimal")
    parser.add_argument("--kind", choices=("call", "put"), required=True)
    parser.add_argument("--strike", type=float, action="append", required=True, help="Repeat for each strike")
    args = parser.parse_args()
    maturity = (args.expiry - args.as_of).days / 365
    if maturity <= 0:
        parser.error("Expiry must fall after the quote date.")
    try:
        quotes = read_quotes(args.quotes)
        low, high = quotes[0][0], quotes[-1][0]
        if any(not isfinite(k) or not low <= k <= high for k in args.strike):
            raise ValueError(f"Every target strike must be within [{low:g}, {high:g}].")
        option = Option(args.spot, low, maturity, args.rate, args.dividend_yield, args.kind)
        smile = calibrate_smile(
            option, tuple((strike, bid + (ask - bid) / 2) for strike, bid, ask in quotes)
        )
        marks = dict(price_smile_grid(option, smile, tuple(args.strike)))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))

    inputs = asdict(option)
    del inputs["strike"]
    print(json.dumps({
        "quote_date": args.as_of.isoformat(),
        "expiry": args.expiry.isoformat(),
        "quote_file": str(args.quotes),
        "method": "European Black–Scholes, cubic strike smile, convexity-adjusted grid",
        "inputs": inputs,
        "supported_strike_range": [low, high],
        "calibration": [
            {"strike": strike, "bid": bid, "ask": ask, "fitted_volatility": vol}
            for (strike, bid, ask), (_, vol) in zip(quotes, smile.points)
        ],
        "valuation": [{"strike": strike, "mark_per_share": marks[strike]} for strike in args.strike],
    }, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
