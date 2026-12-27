# SPY Option Pricer — Usage

[Project overview](README.md) · [Research](RESEARCH.md) · [MIT license](LICENSE)

## SPY portfolio risk dashboard

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt pytest
python -m streamlit run app.py --server.address 127.0.0.1
```

Streamlit binds to `127.0.0.1` for local access to the saved portfolio.

### Positions and local files

- The four presets are covered call, straddle, put spread, and iron condor.
  Edit the ISO expiry date, quantity, strike, entry price, and optional
  implied volatility for each leg. Enter option premiums per share. The
  dashboard applies the 100-share contract multiplier.
- **Save portfolio locally** stores the positions, valuation date, model,
  and base market inputs in `~/.spy-portfolio-risk/portfolio.json`. A new
  session restores that file. Set `SPY_PORTFOLIO_PATH` to choose another
  location. Scenario sliders start at zero in a new session.
- Use **Export positions CSV** to back up or transfer positions. Import
  validates the entire file before replacing the current positions and uses
  the active valuation date. Exported CSV files contain positions only.
  This example uses a valuation date on or before February 19, 2027.

```csv
type,side,quantity,strike,expiry,entry_price,iv_pct
stock,long,100,,,535,
call,short,1,575,2027-02-19,4.25,22.5
```

![Dashboard overview with scenario P&L and a spot/volatility heatmap](docs/screenshots/01-overview-preview.png)

The iron-condor preview uses a +3% spot shock, a +4-point volatility shock,
and 12 days forward. The images are offline renders of the Streamlit output.

[Calendar ratio spread setup](docs/screenshots/02-calendar-ratio-preview.png) ·
[Greeks by leg and portfolio](docs/screenshots/03-greeks-by-leg-preview.png) ·
[Research note on positive gamma and theta](research/gamma-theta-calendar-spread.md)

### Valuation and settlement

- **Scenario P&L vs. base** is the stressed mark minus the unshocked model
  mark. **P&L since entry** subtracts signed entry cost from the mark.
  Entry-based P&L requires a price for every leg at the portfolio level.
  The contribution table shows both measures per leg. Charts use the base
  mark as their reference.
- Stress spot by ±20%, volatility by ±10 percentage points, and advance in
  calendar days. A blank leg IV inherits the base IV. The same point shock
  applies to every option, with a volatility floor of zero.
- European Black–Scholes and an 80-step American binomial model both reprice
  live options in full. The portfolio's binomial model uses equal-probability,
  carry-centered nodes across the volatility range. The standalone pricer
  also provides the CRR model. The American heatmap uses a coarser grid as
  the number of live options grows. The marker uses the exact selected inputs.
  The dashboard uses a 0.1% spot bump for binomial delta. For gamma it
  compares slopes one lattice interval on each side of spot, accounting
  for unequal spot increments. Gamma is set to zero when the American mark
  matches positive intrinsic value within a relative tolerance of `1e-12`.
  The estimate can vary with step count, especially near expiry or the
  early-exercise boundary. Gamma is blank
  when the log spacing is below the square root of machine epsilon.
- American prices include the value of early exercise. The scenario path
  assumes positions remain open until expiry. At expiry, in-the-money
  legs exchange shares and strike cash, and the scenario carries both
  forward. A separate expiry fixing can hold the delivery decision
  constant while the delivered shares are revalued at the shocked spot.
  The optional fixing follows the base spot until you enter a value.
  With the default common-spot assumption, each scenario uses its own SPY
  spot for all expiry fixings. Cash earns no interest in this projection.
- Exact breakevens and P&L bounds cover the full nonnegative spot range
  when option legs share an expiry. Unbounded tails are identified.
  The calculation uses entry prices when all are available and the base
  mark otherwise. Mixed expiries keep the common-spot payoff curve and
  omit exact extrema, which depend on the sequence of expiry fixings.
- The dollar view uses delta × 1% of spot, ½ × gamma × (1% of spot)²,
  vega × 0.01, theta ÷ 365, and rho × 0.01. NaN values in the Greek table
  represent unavailable sensitivities at payoff kinks, at negligible
  positive volatility, or for live zero-volatility American options.

Run pricing, scenario, persistence, and Streamlit interaction tests with
`python -m pytest -q`. Install the dashboard requirements to run the
Streamlit tests.

## Quick start

```sh
python3 example_smile.py
python3 example_spy.py
python3 -m unittest -v test_pricer
```

The first example prices a strike grid from illustrative quotes and prints
its calibration strikes and supported range. The second uses a published
historical SPY snapshot. The library uses the Python standard library;
the dashboard and research scripts have their own dependencies.

## Value a strike from your own quotes

Use a CSV with `strike,bid,ask` columns for one underlying, quote date,
expiry, and option type. The following quotes are illustrative.

```sh
cat > /tmp/option-quotes.csv <<'CSV'
strike,bid,ask
95,6.25,6.35
100,2.45,2.55
105,0.65,0.75
CSV
python3 value_options.py /tmp/option-quotes.csv \
  --as-of 2025-01-02 --expiry 2025-02-01 --kind call \
  --spot 100 --rate 0.04 --dividend-yield 0.02 \
  --strike 97.5 --strike 102.5
```

The JSON output records the calibration quotes, fitted annualized
volatilities, supported strike range, and estimated prices per share.
Provide all requested strikes in one call so the convexity repair sees
the complete grid. Each target must be within the range of calibration
strikes. The command uses the European smile evaluated in the research
benchmarks. Use the Python pricing API for American CRR exercise.

## Historical SPY example

From this directory, run the example and pricing tests with Python 3.10 or newer. These use the standard library.

```sh
python3 example_spy.py
python3 -m unittest -v test_pricer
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
