# SPY Option Pricer

A Python pricer for vanilla options and a local Streamlit dashboard for portfolio risk. The pricing library accepts market inputs for any ticker. The empirical benchmarks use SPY and QQQ quotes.

[SPY and QQQ research note (PDF)](research/presentation-pricer.pdf) · [Dashboard](#spy-portfolio-risk-dashboard) · [Pricing examples](USAGE.md#quick-start) · [Research](RESEARCH.md) · [MIT license](LICENSE)

## SPY portfolio risk dashboard

Build a portfolio of option and stock legs, then inspect payoff, Greeks, and scenario P&L across spot, volatility, and time shocks. Positions can be saved locally or transferred as CSV.

![Portfolio dashboard showing scenario P&L and the spot–volatility heatmap](docs/screenshots/01-overview-preview.png)

*Offline Streamlit render of an iron condor under a spot, volatility, and time shock.*

## Quick start

From the repository root, start the dashboard locally with Python 3.11 or newer.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

For a standard-library pricing example, run `python3 example_spy.py`. The library implements dividend-adjusted Black–Scholes for European options and a Cox–Ross–Rubinstein tree for European and American options. Both provide prices, implied volatility, and the five standard Greeks. [Pricing and dashboard guide](USAGE.md)

## Research note and benchmarks

How often does an estimated price fall inside the quoted bid–ask spread? This exploratory comparison uses nine same-session quotes per expiry and option type. The methods interpolate either quote midpoints or implied volatility (IV). All use the same anchors and eligible held-out strikes between the outer anchors.

| Sample | Held-out quotes | Linear midpoint | Linear IV | Cubic IV with strike repair |
| --- | ---: | ---: | ---: | ---: |
| SPY 2024 | 190,241 | 38.00% | 85.03% | 95.58% |
| QQQ 2025 (Jan 2–Dec 15) | 142,018 | 62.21% | 96.76% | 97.42% |

The repair left no vertical-spread or butterfly violations on the tested strike grids. [Some adjacent expiries still show inconsistencies](RESEARCH.md#calendar-checks-on-adjacent-grids).

In a separate experiment, withholding the entire expiry and interpolating total variance from neighboring expiries gave 37.44% coverage on SPY and 49.54% on QQQ. Both experiments use historical quotes and European pricing on ETF options that allow early exercise.

[Research results and reproduction commands](RESEARCH.md) · [SPY 2019 pricing note](research/spy-option-pricing.pdf)

## Tests

With the dashboard dependencies installed, run `python -m pip install pytest` and `python -m pytest -q`. See the [usage guide](USAGE.md) for standard-library tests and pricing conventions.

## License

[MIT](LICENSE)
