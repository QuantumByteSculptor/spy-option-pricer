# SPY option pricer

Price vanilla calls and puts with dividend-adjusted Black–Scholes for European exercise or a Cox–Ross–Rubinstein (CRR) tree for European and American exercise. Both models compute delta, gamma, vega, theta, rho, and implied volatility. The API takes market inputs directly and works with any ticker.

## Historical SPY example

From this directory, run the example and tests with Python 3.10 or newer. The project uses the standard library.

```sh
python3 example_spy.py
python3 -m unittest -v
```

On September 10, 2019 at 16:00, the published SPY spot was $298.09. Both options had a $300 strike and a December 20, 2019 expiration. The example uses the bid–ask midpoint for each contract. The source displays the quote time without a time zone. [Historical Option Data](https://historicaloptiondata.com/data-structure/)

| Contract | Bid | Ask | Midpoint | European Black–Scholes IV | American CRR IV |
| --- | ---: | ---: | ---: | ---: | ---: |
| SPY191220C00300000 | $7.96 | $8.06 | $8.01 | 14.2108% | 14.2086% |
| SPY191220P00300000 | $10.45 | $10.49 | $10.47 | 15.3095% | 15.2803% |

The script uses ACT/365, a 400-step tree, and an assumed continuous dividend yield of 1.80%. It uses the same-day three-month Treasury par yield of 1.95% as a proxy for the continuous risk-free rate. It calibrates each contract, reprices at the fitted volatility, and prints all five Greeks. The American tree approximates early exercise at grid dates using a continuous yield for SPY distributions. [U.S. Treasury daily rates](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?page=24&type=daily_treasury_yield_curve)

## Conventions

- Premiums are in dollars per share. Maturity is in years. Rates, dividend yields, and volatilities are annualized decimals.
- Theta is per year of calendar time. For an approximate per-calendar-day theta, divide by 365. Vega and rho are per unit change in volatility and rate. Multiply by 0.01 for a one-percentage-point change.
- The tree estimates delta, gamma, and theta from lattice nodes and computes vega and rho by bumping the inputs. Greek estimates can vary with step count, especially near the exercise boundary.
- Increase the step count if positive volatility is too low for CRR at the supplied carry. IV calibration requires a quote above the model floor and uses a configurable maximum annualized volatility, 500% by default.

## Research note and benchmarks

The [two-page research note](research/spy-option-pricing.pdf) summarizes the
[convergence and runtime benchmark](research/convergence-and-runtime.png) and
[bid–ask sensitivity of implied volatility](research/quote-implied-volatility.png).

To regenerate the figures and PDF in a virtual environment, install
`research/requirements.txt` with pip and run `python3 research/build.py`.
