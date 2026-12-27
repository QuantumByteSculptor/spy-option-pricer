"""Synthetic checks of the cross-expiry comparison."""

import csv
from datetime import date, timedelta
import json
from math import exp
from pathlib import Path
import subprocess
import sys

import pytest

from check_period import calendar_checks, largest_drop, normalize
from pricer import Option, price


def test_normalized_strike_and_premium_use_their_own_expiry():
    option = Option(100, 100, 0.5, 0.08, 0.02, "call")
    marks = [(100 * exp(0.03), 5 * exp(-0.01))]
    assert normalize(option, marks)[0] == pytest.approx((1, 0.05))


def test_calendar_drop_checks_both_sets_of_knots_without_extrapolation():
    short = ((0.9, 0.12), (1.1, 0.02))
    long = ((0.95, 0.10), (1.0, 0.05), (1.05, 0.05))
    assert largest_drop(short, long) == pytest.approx(0.02)
    assert largest_drop(long, short) == pytest.approx(0.005)
    assert largest_drop(short, ((1.2, 0.01), (1.3, 0))) is None


def chain(days, kind, vol):
    quotes = []
    for strike in (94, 95.5, 97, 98.5, 100, 101, 101.5, 103, 104.5, 106):
        option = Option(100, strike, days / 365, 0, 0, kind)
        mid = price(option, vol)
        quotes.append((strike, 100, mid - 0.0001, mid + 0.0001))
    return quotes


def test_calendar_checks_separate_dates_and_option_types():
    groups = {(days, kind): chain(days, kind, 0.20)
              for days in (30, 60) for kind in ("call", "put")}
    second = dict(groups)
    second[60, "put"] = chain(60, "put", 0.12)
    sessions = [(date(2024, 1, 2), groups, [0] * 7), (date(2024, 1, 3), second, [0] * 7)]
    checks = calendar_checks(sessions, 0)
    assert checks["grids"] == 8
    assert checks["pairs"] == 4
    assert checks["raw_drops"] == checks["repaired_drops"] == 1
    assert checks["sessions_with_repaired_drops"] == 1
    assert checks["repaired_drops_over_1bp"] == 1


def test_period_command_uses_fixed_filters_and_separate_holdouts(tmp_path):
    path = tmp_path / "synthetic.csv"
    day = date(2024, 1, 2)
    with path.open("w", newline="") as file:
        rows = csv.writer(file)
        rows.writerow("date ticker expiration type strike spot bid ask rate".split())
        for days in (10, 30, 45, 60):
            for strike, spot, bid, ask in chain(days, "call", 0.20):
                rows.writerow([day, "SPY", day + timedelta(days=days), "call",
                               strike, spot, bid, ask, 0])
    script = Path(__file__).with_name("check_period.py")
    output = subprocess.check_output([sys.executable, script, path, "--ticker", "SPY"])
    result = json.loads(output)
    assert result["dividend_yield"] == 0.018
    assert result["strikes"]["groups"]["evaluated_held_out_quotes"] == 3
    assert result["calendar"]["grids"] == 3
    assert result["calendar"]["pairs"] == 2
    assert result["expiry_holdout"]["counts"]["evaluated_expiry_groups"] == 1
