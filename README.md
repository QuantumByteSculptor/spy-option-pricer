# SPY Option Pricer

A Python pricer for vanilla options and a local Streamlit dashboard for portfolio risk. The pricing library accepts market inputs for any ticker. The empirical benchmarks use SPY and QQQ quotes.

[Dashboard](#spy-portfolio-risk-dashboard) · [Pricing examples](USAGE.md#quick-start) · [Research](RESEARCH.md) · [MIT license](LICENSE)

## SPY portfolio risk dashboard

Build a portfolio of option and stock legs, then inspect payoff, Greeks, and scenario P&L across spot, volatility, and time shocks. Positions can be saved locally or transferred as CSV.

![Portfolio dashboard showing scenario P&L and the spot–volatility heatmap](docs/screenshots/01-overview-preview.png)

*Offline Streamlit render of an iron condor under a spot, volatility, and time shock.*

## Quick start

From the repository root, start the dashboard locally.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

For a standard-library pricing example, run `python3 example_spy.py`. The library implements dividend-adjusted Black–Scholes for European options and a Cox–Ross–Rubinstein tree for European and American options. Both provide prices, implied volatility, and the five standard Greeks. [Pricing and dashboard guide](USAGE.md)

## Research note and benchmarks

| Held-out sample | Prices within the quoted bid–ask |
| --- | ---: |
| SPY 2024 | 95.58% |
| QQQ 2025 | 97.42% |

Each result uses nine same-session calibration quotes and the research protocol’s eligible held-out marks. The report documents the sample, assumptions, and separate experiments in which the target expiry is withheld.

[Research results and reproduction commands](RESEARCH.md) · [Research note](research/spy-option-pricing.pdf)

## Tests

With the dashboard dependencies installed, run `python -m pip install pytest` and `python -m pytest -q`. See the [usage guide](USAGE.md) for standard-library tests and pricing conventions.

## License

[MIT](LICENSE)
