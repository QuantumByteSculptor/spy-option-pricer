"""Consistency checks for option prices, sensitivities, and calibration."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace
from math import exp, pi, sqrt

from pricer import (Option, VolatilitySmile, calibrate_smile, convex_strike_marks,
                    greeks, implied_volatility, interpolate_expiry_volatility, price,
                    price_smile_grid)


class ValuationCommandTests(unittest.TestCase):
    def run_valuation(self, strikes, quotes="strike,bid,ask\n95,6.25,6.35\n100,2.45,2.55\n105,0.65,0.75\n"):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "quotes.csv"
            path.write_text(quotes)
            script = Path(__file__).with_name("value_options.py")
            return subprocess.run(
                [sys.executable, str(script), str(path),
                 "--as-of", "2025-01-02", "--expiry", "2025-02-01",
                 "--kind", "call", "--spot", "100", "--rate", "0.04",
                 "--dividend-yield", "0.02", *strikes],
                capture_output=True, text=True,
            )

    def test_command_reports_supported_range_and_values(self):
        result = self.run_valuation(["--strike", "97.5", "--strike", "102.5"])
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["supported_strike_range"], [95, 105])
        self.assertEqual(output["quote_date"], "2025-01-02")
        self.assertEqual([row["strike"] for row in output["calibration"]], [95, 100, 105])
        self.assertAlmostEqual(output["valuation"][0]["mark_per_share"], 4.20819645)
        self.assertAlmostEqual(output["valuation"][1]["mark_per_share"], 1.39888780)

    def test_command_rejects_bad_quotes_and_extrapolation(self):
        result = self.run_valuation(["--strike", "110"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("within [95, 105]", result.stderr)
        result = self.run_valuation(["--strike", "100"], "strike,bid,ask\n100,3,2\n105,1,2\n")
        self.assertEqual(result.returncode, 2)
        self.assertIn("0 <= bid <= ask", result.stderr)


class ErrorBandTests(unittest.TestCase):
    def test_error_bands_reject_invalid_radii_and_overflow(self):
        from uncertainty import ExpiryErrorBands, ExpiryPricingContext

        for global_radius, segment_radii in (
            (-0.1, ()), (float("nan"), ()), (0.1, (((True, True, True), float("inf")),))
        ):
            with self.subTest(global_radius=global_radius, segment_radii=segment_radii):
                with self.assertRaisesRegex(ValueError, "radii"):
                    ExpiryErrorBands(global_radius, segment_radii)
        with self.assertRaisesRegex(ValueError, "floating-point range"):
            ExpiryErrorBands(1e308, ()).interval(1, ExpiryPricingContext(100, 100, 7, 0))


    def test_error_band_context_rejects_nonfinite_expiry_gaps(self):
        from uncertainty import ExpiryPricingContext

        for gap in (float("nan"), float("inf")):
            with self.subTest(gap=gap):
                with self.assertRaises(ValueError):
                    ExpiryPricingContext(100, 100, gap, 0.01)

    def test_error_bands_scale_with_spot_and_fall_back_on_sparse_segments(self):
        from uncertainty import ExpiryErrorBands, ExpiryPricingContext

        near = ExpiryPricingContext(100, 100, 7, 0.01)
        far = ExpiryPricingContext(100, 105, 30, 0.10)
        bands = ExpiryErrorBands.fit([(near, 1), (near, 2), (far, 5)],
                                     coverage=0.75, min_segment=2)
        scaled = ExpiryPricingContext(200, 200, 7, 0.02)
        self.assertEqual(bands.interval(10, scaled, segmented=True), (6, 14))
        self.assertEqual(bands.interval(10, scaled), (0, 20))
        self.assertEqual(bands.interval(10, far), (5, 15))
        self.assertEqual(bands.interval(1, far), (0, 6))


class PricerTests(unittest.TestCase):
    call = Option(100, 100, 0.75, 0.04, 0.015, "call")
    volatility = 0.23

    def test_tiny_volatility_prices_and_greeks_have_defined_behavior(self):
        option = Option(100, 100, 0.75, 0, 0, "call")
        tiny = 1e-16
        expected = 100 * tiny * sqrt(0.75 / (2 * pi))
        self.assertAlmostEqual(price(option, tiny) / expected, 1, places=12)
        self.assertAlmostEqual(price(option, tiny, model="binomial") / expected,
                               1, delta=0.005)
        smallest = float.fromhex("0x0.0000000000001p-1022")
        for model in ("black_scholes", "binomial"):
            with self.subTest(model=model):
                self.assertGreaterEqual(price(option, smallest, model=model), 0)
                with self.assertRaisesRegex(ValueError, "too small"):
                    greeks(option, smallest, model=model)

    def test_european_parity_and_bounds(self):
        call = self.call
        put = replace(call, kind="put")
        spot = call.spot * exp(-call.dividend_yield * call.maturity)
        strike = call.strike * exp(-call.rate * call.maturity)
        for model in ("black_scholes", "binomial"):
            with self.subTest(model=model):
                call_price = price(call, self.volatility, model=model)
                put_price = price(put, self.volatility, model=model)
                self.assertAlmostEqual(call_price - put_price, spot - strike, places=10)
                self.assertLessEqual(max(0, spot - strike), call_price)
                self.assertLessEqual(call_price, spot)
                self.assertLessEqual(max(0, strike - spot), put_price)
                self.assertLessEqual(put_price, strike)

    def test_tree_converges_to_black_scholes(self):
        for kind in ("call", "put"):
            option = replace(self.call, kind=kind)
            expected = price(option, self.volatility)
            coarse = price(option, self.volatility, model="binomial", steps=20)
            fine = price(option, self.volatility, model="binomial", steps=500)
            self.assertLess(abs(fine - expected), abs(coarse - expected))
            self.assertAlmostEqual(fine, expected, delta=0.01)

    def test_early_exercise_and_american_bounds(self):
        put = replace(self.call, spot=60, kind="put", exercise="american")
        call = replace(self.call, spot=140, dividend_yield=0.10, exercise="american")
        for option, upper in ((put, put.strike), (call, call.spot)):
            with self.subTest(kind=option.kind):
                american = price(option, self.volatility, model="binomial")
                european = price(replace(option, exercise="european"),
                                 self.volatility, model="binomial")
                self.assertGreater(american, european)
                self.assertGreaterEqual(american, option.payoff(option.spot))
                self.assertLessEqual(american, upper)

    def test_non_dividend_call_has_no_early_exercise_premium(self):
        call = replace(self.call, dividend_yield=0)
        american = replace(call, exercise="american")
        self.assertAlmostEqual(price(call, self.volatility, model="binomial"),
                               price(american, self.volatility, model="binomial"), places=12)

    def test_analytic_greeks_against_finite_differences(self):
        for kind in ("call", "put"):
            option = replace(self.call, kind=kind)
            risks = greeks(option, self.volatility)
            for field, expected, bump in (
                ("spot", risks.delta, 0.001),
                ("maturity", -risks.theta, 0.00001),
                ("rate", risks.rho, 0.00001),
            ):
                value = getattr(option, field)
                up = price(replace(option, **{field: value + bump}), self.volatility)
                down = price(replace(option, **{field: value - bump}), self.volatility)
                self.assertAlmostEqual((up - down) / (2 * bump), expected, places=6)
                if field == "spot":
                    base = price(option, self.volatility)
                    self.assertAlmostEqual((up - 2 * base + down) / bump ** 2,
                                           risks.gamma, places=6)
            bump = 0.00001
            vega = (price(option, self.volatility + bump)
                    - price(option, self.volatility - bump)) / (2 * bump)
            self.assertAlmostEqual(vega, risks.vega, places=6)

    def test_tree_greeks_approach_european_sensitivities(self):
        for kind in ("call", "put"):
            option = replace(self.call, kind=kind)
            expected = greeks(option, self.volatility)
            actual = greeks(option, self.volatility, model="binomial", steps=400)
            for name, tolerance in (("delta", 0.002), ("gamma", 0.0002),
                                    ("vega", 0.05), ("theta", 0.04), ("rho", 0.05)):
                with self.subTest(kind=kind, greek=name):
                    self.assertAlmostEqual(getattr(actual, name), getattr(expected, name),
                                           delta=tolerance)

    def test_implied_volatility_round_trip(self):
        for model, exercise in (("black_scholes", "european"),
                                ("binomial", "european"), ("binomial", "american")):
            for kind in ("call", "put"):
                with self.subTest(model=model, exercise=exercise, kind=kind):
                    option = replace(self.call, exercise=exercise, kind=kind)
                    premium = price(option, self.volatility, model=model, steps=80)
                    fitted = implied_volatility(option, premium, model=model, steps=80)
                    self.assertAlmostEqual(fitted, self.volatility, places=9)

    def test_implied_volatility_for_tiny_premium(self):
        call = Option(100, 200, 1, 0.02, 0.02, "call")
        for model in ("black_scholes", "binomial"):
            with self.subTest(model=model):
                premium = price(call, 0.10, model=model)
                self.assertTrue(0 < premium < 1e-10)
                self.assertAlmostEqual(implied_volatility(call, premium, model=model),
                                       0.10, places=10)

    def test_implied_volatility_for_tiny_atm_volatility(self):
        call = Option(100, 100, 1, 0, 0, "call")
        for model in ("black_scholes", "binomial"):
            with self.subTest(model=model):
                premium = price(call, 1e-20, model=model, steps=20)
                fitted = implied_volatility(call, premium, model=model, steps=20)
                self.assertAlmostEqual(fitted / 1e-20, 1, places=10)

    def test_crr_prices_when_terminal_spots_overflow(self):
        call = Option(100, 100, 30, 0.02, 0.02, "call")
        european = price(call, 5, model="binomial", steps=1000)
        self.assertAlmostEqual(european, price(call, 5), places=8)
        for kind in ("call", "put"):
            option = replace(call, kind=kind, exercise="american")
            premium = price(option, 5, model="binomial", steps=1000)
            self.assertGreaterEqual(premium, european)
            self.assertLessEqual(premium, 100)

    def test_historical_spy_quotes_reprice(self):
        for kind, midpoint in (("call", 8.01), ("put", 10.47)):
            for model, exercise in (("black_scholes", "european"), ("binomial", "american")):
                with self.subTest(model=model, kind=kind):
                    option = Option(298.09, 300, 101 / 365, 0.0195, 0.018, kind, exercise)
                    fitted = implied_volatility(option, midpoint, model=model, steps=100)
                    self.assertTrue(0.10 < fitted < 0.20)
                    self.assertAlmostEqual(price(option, fitted, model=model, steps=100),
                                           midpoint, places=8)

    def test_calibrated_smile_interpolates_held_out_strikes(self):
        for model, exercise in (("black_scholes", "european"), ("binomial", "american")):
            with self.subTest(model=model):
                option = replace(self.call, exercise=exercise)
                premiums = tuple(
                    (strike, price(replace(option, strike=strike), vol, model=model, steps=80))
                    for strike, vol in ((80, 0.30), (125, 0.20))
                )
                smile = calibrate_smile(option, premiums, model=model, steps=80)
                self.assertAlmostEqual(smile.volatility(80), 0.30)
                self.assertAlmostEqual(smile.volatility(125), 0.20)
                self.assertAlmostEqual(smile.volatility(100), 0.25)
                with self.assertRaisesRegex(ValueError, "outside"):
                    smile.volatility(130)

    def test_cubic_smile_preserves_local_volatility_bounds(self):
        smile = VolatilitySmile(((90, 0.30), (100, 0.19), (110, 0.21), (120, 0.21)))
        for (left, lo), (right, hi) in zip(smile.points, smile.points[1:]):
            self.assertEqual(smile.volatility(left, interpolation="cubic"), lo)
            values = [smile.volatility(k, interpolation="cubic")
                      for k in range(left, right + 1)]
            self.assertTrue(all(min(lo, hi) <= vol <= max(lo, hi) for vol in values))
            self.assertEqual(values, sorted(values, reverse=lo > hi))
        with self.assertRaisesRegex(ValueError, "outside"):
            smile.volatility(121, interpolation="cubic")

    def test_convex_strike_repair_uses_uneven_strike_widths(self):
        option = Option(100, 100, 1, 0, 0, "call")
        marks = ((90, 20), (100, 19), (120, 10), (130, 9.5))
        repaired = convex_strike_marks(option, marks)
        self.assertAlmostEqual(repaired[1][1], 20 - 10 / 3)
        self.assertAlmostEqual(repaired[2][1], 10)
        self.assertAlmostEqual(repaired[3][1], 9.5)
        for actual, expected in zip(convex_strike_marks(option, repaired), repaired):
            self.assertAlmostEqual(actual[1], expected[1])

    def test_convex_strike_repair_enforces_european_bounds(self):
        put = Option(100, 100, 1, 0, 0, "put")
        marks = ((90, 0), (100, 4), (120, 40))
        repaired = convex_strike_marks(put, marks)
        self.assertEqual(repaired, ((90, 0), (100, 4), (120, 24)))
        with self.assertRaisesRegex(ValueError, "European"):
            convex_strike_marks(replace(put, exercise="american"), marks)
        with self.assertRaisesRegex(ValueError, "distinct"):
            convex_strike_marks(put, ((90, 1), (90, 2)))

    def test_prior_smile_refresh_preserves_relative_shape_and_hits_anchor(self):
        prior = VolatilitySmile(((90, 0.30), (100, 0.20), (110, 0.22)))
        fixed_strikes = prior.reanchor(100, 0.25)
        moved_strikes = prior.reanchor(105, 0.25, strike_scale=1.05)
        for old_strike, _ in prior.points:
            self.assertAlmostEqual(fixed_strikes.volatility(old_strike),
                                   moved_strikes.volatility(old_strike * 1.05))
        self.assertAlmostEqual(moved_strikes.volatility(105), 0.25)
        with self.assertRaisesRegex(ValueError, "outside"):
            prior.reanchor(150, 0.25)

    def test_smile_grid_repairs_vertical_spread_and_butterfly_violations(self):
        smile = VolatilitySmile(((90, 0.18), (100, 0.65), (110, 0.18)))
        strikes = (108, 92, 100, 92)
        expected = (90, 92, 100, 108, 110)
        tolerance = 1e-12

        def slopes(marks):
            return [(p1 - p0) / (k1 - k0)
                    for (k0, p0), (k1, p1) in zip(marks, marks[1:])]

        for kind in ("call", "put"):
            with self.subTest(kind=kind):
                option = Option(100, 100, 0.5, 0.02, 0.01, kind)
                discount = exp(-option.rate * option.maturity)
                lower, upper = (-discount, 0) if kind == "call" else (0, discount)
                raw = tuple((k, price(replace(option, strike=k),
                                      smile.volatility(k, interpolation="cubic")))
                            for k in expected)
                raw_slopes = slopes(raw)
                self.assertTrue(any(not lower <= slope <= upper for slope in raw_slopes))
                self.assertTrue(any(left > right for left, right in zip(raw_slopes, raw_slopes[1:])))

                marks = price_smile_grid(option, smile, strikes)
                self.assertEqual(tuple(k for k, _ in marks), expected)
                repaired_slopes = slopes(marks)
                # Vertical spreads have bounded slopes. Non-decreasing slopes
                # also enforce butterfly convexity on uneven strike grids.
                for slope in repaired_slopes:
                    self.assertGreaterEqual(slope, lower - tolerance)
                    self.assertLessEqual(slope, upper + tolerance)
                for left, right in zip(repaired_slopes, repaired_slopes[1:]):
                    self.assertLessEqual(left, right + tolerance)
                with self.assertRaisesRegex(ValueError, "outside"):
                    price_smile_grid(option, smile, (111,))

    def test_expiry_interpolation_uses_total_variance(self):
        target = replace(self.call, maturity=0.5)
        short = replace(target, maturity=0.25)
        long = replace(target, maturity=0.75)
        left = VolatilitySmile(((90, 0.2), (110, 0.2)))
        right = VolatilitySmile(((90, 0.3), (110, 0.3)))
        fitted = interpolate_expiry_volatility(target, (short, left), (long, right))
        self.assertAlmostEqual(fitted ** 2, 0.0775)
        with self.assertRaisesRegex(ValueError, "bracketed"):
            interpolate_expiry_volatility(long, (short, left), (long, right))
        with self.assertRaisesRegex(ValueError, "same spot"):
            interpolate_expiry_volatility(target, (replace(short, spot=99), left), (long, right))

    def test_expiry_interpolation_can_pool_decreasing_endpoint_variance(self):
        target = replace(self.call, maturity=0.30)
        short = replace(target, maturity=0.25)
        long = replace(target, maturity=0.75)
        high = VolatilitySmile(((90, 0.4), (110, 0.4)))
        low = VolatilitySmile(((90, 0.1), (110, 0.1)))
        pooled = interpolate_expiry_volatility(
            target, (short, high), (long, low), pool_decreasing_variance=True
        )
        self.assertAlmostEqual(pooled ** 2 * target.maturity, (0.25 * 0.4 ** 2 + 0.75 * 0.1 ** 2) / 2)
        consistent = ((short, low), (long, high))
        self.assertEqual(interpolate_expiry_volatility(target, *consistent),
                         interpolate_expiry_volatility(
                             target, *consistent, pool_decreasing_variance=True
                         ))

    def test_boundary_inputs(self):
        put = replace(self.call, kind="put", spot=80)
        self.assertEqual(price(replace(put, maturity=0), self.volatility), 20)
        self.assertEqual(price(replace(put, exercise="american"), 0, model="binomial"), 20)
        for model in ("black_scholes", "binomial"):
            for quote in (0, 101):
                with self.assertRaises(ValueError):
                    implied_volatility(self.call, quote, model=model, steps=20)
        with self.assertRaisesRegex(ValueError, "more steps"):
            price(self.call, 0.001, model="binomial", steps=2)
        with self.assertRaisesRegex(ValueError, "European"):
            price(replace(put, exercise="american"), self.volatility)
