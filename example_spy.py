"""Reproduce the historical SPY example documented in the README."""

from dataclasses import replace
from datetime import date

from pricer import Option, greeks, implied_volatility, price


def main():
    quote_date = date(2019, 9, 10)
    expiration = date(2019, 12, 20)
    maturity = (expiration - quote_date).days / 365
    for kind, bid, ask in (("call", 7.96, 8.06), ("put", 10.45, 10.49)):
        contract = Option(298.09, 300.0, maturity, 0.0195, 0.018, kind)
        midpoint = (bid + ask) / 2
        print(f"SPY {kind}, market midpoint ${midpoint:.2f}")
        for model, exercise in (("black_scholes", "european"), ("binomial", "american")):
            option = replace(contract, exercise=exercise)
            settings = {"model": model, "steps": 400}
            volatility = implied_volatility(option, midpoint, **settings)
            premium = price(option, volatility, **settings)
            risks = greeks(option, volatility, **settings)
            print(f"  {model} ({exercise}): IV {volatility:.4%}, price ${premium:.2f}")
            print(f"    Delta {risks.delta:.4f}, gamma {risks.gamma:.4f}, "
                  f"vega {risks.vega:.4f}, theta {risks.theta:.4f}, rho {risks.rho:.4f}")


if __name__ == "__main__":
    main()
