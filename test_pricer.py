"""Consistency checks for option prices, sensitivities, and calibration."""

import unittest
from dataclasses import replace
from math import exp

from pricer import Option, greeks, implied_volatility, price


class PricerTests(unittest.TestCase):
    call = Option(100, 100, 0.75, 0.04, 0.015, "call")
    volatility = 0.23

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

    def test_historical_spy_quotes_reprice(self):
        for kind, midpoint in (("call", 8.01), ("put", 10.47)):
            for model, exercise in (("black_scholes", "european"), ("binomial", "american")):
                with self.subTest(model=model, kind=kind):
                    option = Option(298.09, 300, 101 / 365, 0.0195, 0.018, kind, exercise)
                    fitted = implied_volatility(option, midpoint, model=model, steps=100)
                    self.assertTrue(0.10 < fitted < 0.20)
                    self.assertAlmostEqual(price(option, fitted, model=model, steps=100),
                                           midpoint, places=8)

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
