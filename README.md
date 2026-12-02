# SPY option pricer and portfolio risk dashboard

Price vanilla calls and puts with dividend-adjusted Black–Scholes for European exercise or a Cox–Ross–Rubinstein (CRR) tree for European and American exercise. Both models compute delta, gamma, vega, theta, rho, and implied volatility. The API takes market inputs directly and works with any ticker.

**Research v1.** With nine same-session calibration quotes, 95.58% of
eligible held-out SPY 2024 marks and 97.42% of eligible held-out QQQ 2025
marks fall within the quoted bid–ask. The project also reports how
accuracy changes when an entire expiry is missing.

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
python3 -m unittest -v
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
strikes. The command uses the European smile validated in the research
benchmarks. Use the Python pricing API for American CRR exercise.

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

The [two-page research note](research/spy-option-pricing.pdf) describes the pricing models, benchmark setup, and limitations of the historical SPY example.

### CRR convergence and runtime

![Two panels showing European CRR pricing error versus Black–Scholes and American CRR runtime as the number of tree steps increases](research/convergence-and-runtime.png)

For the historical SPY put, increasing the tree from 25 to 800 steps reduced the absolute European pricing error against Black–Scholes from $0.0633 to $0.000041 per share. The runtime panel shows the median time per American CRR valuation on the benchmark machine.

### Implied volatility across the bid–ask spread

![Bid, midpoint, and ask implied volatilities for the SPY call and put under European Black–Scholes and American CRR](research/quote-implied-volatility.png)

For both contracts, the gap between the models’ midpoint implied volatilities was smaller than the implied-volatility range obtained from the quoted bid and ask.

### Spot and volatility P&L

![Heatmap of long put P&L across SPY spot and implied volatility, with a zero-P&L contour](research/pnl-spot-volatility.png)

The American CRR model reprices the historical long put immediately after each spot and volatility shock. P&L is measured against the $10.47 entry midpoint per share, with time to expiry, rates, and dividend yield held fixed.

### Early-exercise premium

![Call and put early-exercise premiums by strike for 30, 101, and 365 days to expiry](research/early-exercise-premium.png)

The curves show the American CRR price minus the European CRR price at 15% volatility. Using the same tree and market inputs isolates the effect of early exercise across strikes and maturities.

### Held-out quote errors

![Signed pricing errors for the held-out call and put, with the quoted bid–ask interval shaded](research/held-out-quote-errors.png)

For each model, fit volatility to one contract's midpoint and use that volatility to price the other contract without refitting. Divide the signed error from the held-out midpoint by that contract's full bid–ask width. Values between −0.5 and +0.5 fall within the held-out spread. Both folds use the same SPY snapshot, strike, and expiry. This tests transfer between the call and put at that snapshot only. Both models predict outside the spread in both directions. The call is overpredicted by 6.7–6.8 spread widths, and the put is underpredicted by 16.7–17.1 spread widths.

To regenerate the figures and PDF in a virtual environment, install
`research/requirements.txt` with pip and run `python3 research/build.py`.

## Historical validation on held-out SPY strikes

The [HistoricalData.net options sample](https://historicaldata.net/samples.html) contains 127 sessions from July to December 2022. The validation uses positive, two-sided SPY quotes with a nonzero spread, 15–90 calendar days to expiration, and strikes within 10% of the reported underlying close.

For each session, expiry, and option type, both models calibrate separately to the midpoint of the strike closest to spot. They then use that volatility to price every other eligible strike in the group. Only groups where both models can calibrate enter the comparison. Rates use the sample's daily Treasury curve, interpolated in maturity and used as a continuous-rate proxy. The base run assumes a constant 1.80% dividend yield and uses 80 CRR steps.

The test measures same-session transfer across strikes under a flat-volatility assumption. Coverage depends on the quote filters, the observed spread widths, and the chosen rate and dividend inputs. The underlying close and option quotes may be recorded at different times. The aggregate results below include no raw quotes.

The run scored **181,772 held-out quotes** across **127 sessions** and **2,932** of **2,932** eligible groups.

| Model | Inside bid–ask | Median absolute error per share | Median error / spread |
| --- | ---: | ---: | ---: |
| European Black–Scholes | 3.72% | $0.71 | 6.59× |
| American CRR | 3.71% | $0.72 | 6.77× |

![Historical SPY validation comparing bid–ask coverage and median spread-normalized error](research/spy-historical-validation.png)

Both models rarely land inside the quoted spread when one near-spot volatility is transferred across strikes. The results describe this flat-volatility procedure on the selected quotes. They do not isolate the contribution of the volatility smile, dividend assumptions, or quote timing.

### Reproduce

Download and extract the options sample from HistoricalData.net. Run from the project directory.

```sh
python3 research/backtest.py /path/to/options_sample_2022H2
```

The script checks each daily CSV against the supplied SHA-256 manifest and prints aggregate metrics. To regenerate the chart, install `research/requirements.txt` and add `--figure research/spy-historical-validation.png`.

## Strike-dependent implied volatility

`calibrate_smile` fits an implied volatility to each supplied strike and premium, then interpolates linearly in log strike. Use one smile per expiry and option type, with a common spot, rate, dividend yield, and exercise style. The smile accepts strikes within the calibration range. Its prices are intended for interpolation and the fit does not enforce static arbitrage constraints across strikes or expiries.

```python
from dataclasses import replace

from pricer import Option, calibrate_smile, price

base = Option(100, 100, 30 / 365, 0.04, 0.02, "put", "american")
steps = 300
smile = calibrate_smile(
    base, ((95, 1.15), (100, 2.55), (105, 5.60)),
    model="binomial", steps=steps,
)
target = replace(base, strike=102)
mark = price(target, smile.volatility(target.strike), model="binomial", steps=steps)
```

### Comparison on identical held-out strikes

For each eligible session, expiry, and option type, the comparison uses the quoted strikes closest to 94%, 100%, and 106% of spot as calibration anchors. The baseline uses the central anchor alone. Both methods are scored on the same set of up to eight strikes sampled at regular ranks within the outer anchors, excluding all three calibration strikes. The run includes groups where both models can fit all anchors. Rates, yield, and CRR steps use the settings above. This narrower test measures same-session interpolation, so its baseline is recalculated on the selected strikes.

The paired run scored **22,736 held-out quotes** over **127 sessions** and 2,847 of 2,932 eligible groups.

| Model | Volatility | Inside bid–ask | Median absolute error per share | Median error / spread |
| --- | --- | ---: | ---: | ---: |
| European Black–Scholes | Flat | 2.95% | $0.633 | 6.32× |
| European Black–Scholes | Smile | 59.50% | $0.027 | 0.34× |
| American CRR | Flat | 3.08% | $0.646 | 6.47× |
| American CRR | Smile | 47.50% | $0.041 | 0.55× |

![Flat and strike-dependent volatility compared on identical held-out SPY quotes](research/spy-volatility-smile-validation.png)

```sh
python3 research/backtest.py /path/to/options_sample_2022H2 --compare-smile \
  --figure research/spy-volatility-smile-validation.png
```

## Stress test: interpolation versus prior-session volatility

The Black–Scholes stress test matches **84,290 held-out SPY quotes across 126 sessions** from July 5 to December 30, 2022. Each evaluation group shares the same expiration and option type with the previous trading session. The five-anchor calibration uses strikes closest to 94%, 97%, 100%, 103%, and 106% of spot. The flat and three-point runs use subsets of those anchors. The comparison scores the same quotes for every method, inside both sessions' calibrated strike ranges and excluding the calibration strikes from either session.

The five-point cubic method uses a shape-preserving Hermite interpolant in log strike. Between two anchors, the fitted volatility stays within their range. Use `smile.volatility(target.strike, interpolation="cubic")` with the existing pricing API. The interpolation does not enforce arbitrage constraints on prices or across expiries.

| Volatility input | Inside bid–ask | Median absolute error / share | 90th-percentile absolute error / share |
| --- | ---: | ---: | ---: |
| Same-day flat ATM | 2.95% | $0.560 | $1.195 |
| Same-day three-point linear | 53.53% | $0.032 | $0.139 |
| Same-day five-point linear | 84.58% | $0.010 | $0.037 |
| Same-day five-point cubic | **91.91%** | **$0.006** | **$0.027** |
| Same-day five-point cubic with convex repair | **91.91%** | **$0.006** | **$0.027** |
| Prior-session five-point linear | 11.96% | $0.276 | $0.703 |

![Matched SPY results for same-day and prior-session volatility, with bid–ask coverage and median and 90th-percentile errors](research/spy-smile-stress-summary.png)

The prior-session test carries forward the previous smile at fixed strikes and updates spot, time to expiry, and the interest rate on the evaluation day. It measures the error from stale volatility inputs conditional on the observed spot. The same-day results measure interpolation from contemporaneous anchors.

![Daily median absolute error over 126 sessions on a logarithmic scale](research/spy-smile-stress-daily.png)

The five-point cubic fit reduced the daily median absolute error versus five-point linear interpolation on all 126 sessions. Its coverage was 95.85% below 97% of spot, 95.03% from 97% through 103%, and 79.57% above 103%.

![Coverage of the quoted bid–ask range by strike-to-spot ratio and volatility method](research/spy-smile-stress-moneyness.png)

These findings apply to the selected SPY quotes and Black–Scholes. The 2022 results use the historical dataset that motivated the improvement. The independent 2024 comparison is reported below. Data source: [HistoricalData.net](https://historicaldata.net/samples.html).

```sh
python3 research/stress_smile.py /path/to/options_sample_2022H2 --figures research
```

### Strike arbitrage checks

The same run checks European price slopes across adjacent held-out strikes and convexity across each consecutive strike triplet. All five methods passed all 81,580 vertical-spread checks. Of 78,870 butterfly checks per method, flat volatility failed 0, three-point linear failed 43, five-point linear failed 18, five-point cubic failed 12, and the prior-session smile failed 28. These are checks on the evaluated grid. They do not establish arbitrage freedom between grid points or across expiries.


### Convex repair across underlyings

`convex_strike_marks(option, marks)` takes an ordered European price grid for one
expiry and option type. It pools decreasing strike slopes with strike-width
weights, clips them to the vertical-spread bounds, and enforces European
premium bounds. The output can shift prices at calibration strikes. Linear
interpolation of the repaired marks preserves convexity within the grid.

The comparison applies the repair to model marks, including marks at the
calibration strikes. The held-out quotes enter only when scoring the output.
The source and period are unchanged. KO uses a 3% yield assumption, TSLA uses
zero, and SPY uses 1.80%.

| Underlying | Sessions | Held-out quotes | Butterfly violations before → after | Bid–ask coverage before → after | Repaired median error / share |
| --- | ---: | ---: | ---: | ---: | ---: |
| SPY | 126 | 84,290 | 12 / 78,870 → 0 | 91.91% → 91.91% | $0.0063 |
| TSLA | 122 | 6,250 | 86 / 4,508 → 0 | 98.93% → 98.93% | $0.0488 |
| KO | 108 | 1,721 | 0 / 511 → 0 | 97.39% → 97.33% | $0.0109 |

Bid–ask coverage depends on spread width. Compare the raw and repaired methods
within each underlying. A comparison across tickers also reflects different
spreads and quote populations.

```sh
python3 research/stress_smile.py /path/to/options_sample_2022H2 --ticker TSLA --dividend-yield 0
python3 research/stress_smile.py /path/to/options_sample_2022H2 --ticker KO --dividend-yield 0.03
```

For validation on another source or time period, supply a CSV of regular
contracts with columns `date,ticker,expiration,type,strike,spot,bid,ask,rate`.
Use ISO dates, `call` or `put`, and an annualized decimal rate. The CSV accepts
one common spot and rate per ticker and session. Include consecutive trading
sessions for the prior-session comparison.

```sh
python3 research/stress_smile.py /path/to/independent_quotes.csv --external-csv --ticker SPY
```

A [separate SPY, QQQ, and IWM historical archive](https://github.com/anahatsingh-ui/options-dataset-hist)
covers 2024 and other periods. The independent 2024 validation below uses this archive.


## Independent validation on SPY in 2024

The unchanged strike-selection, calibration and scoring protocol was rerun on
**182,307 held-out quotes over 251 sessions**, from January 3 through
December 31, 2024. The option and underlying data come from the
[Philipp D. Dubach archive](https://github.com/anahatsingh-ui/options-dataset-hist).
The join uses unadjusted SPY closes. The rate proxy is the daily
[three-month Treasury yield from FRED](https://fred.stlouisfed.org/series/DGS3MO),
carried forward when unavailable that day. This replaces the 2022 sample's
interpolated Treasury curve. The continuous dividend yield assumption remains 1.80%.

| Volatility input | Prices inside bid–ask | Median absolute error / share | 90th-percentile absolute error / share |
| --- | ---: | ---: | ---: |
| Same-day flat ATM | 6.83% | $0.781 | $1.936 |
| Same-day three-point linear | 25.66% | $0.140 | $0.932 |
| Same-day five-point linear | 53.89% | $0.037 | $0.196 |
| Same-day five-point cubic | 72.46% | $0.016 | $0.139 |
| Same-day five-point cubic with convex repair | 72.27% | $0.017 | $0.143 |
| Prior-session five-point linear | 19.05% | $0.225 | $0.811 |

![Independent SPY 2024 validation: bid–ask coverage and median and 90th-percentile error by method](research/independent-2024/spy-smile-stress-summary.png)

The unrepaired cubic fit failed 1,652 of 178,506 vertical-spread checks and
834 of 174,705 butterfly checks. The repaired fit passed all checks at a
cost of 0.18 percentage points of bid–ask coverage. The repaired method's
coverage was 91.91% on the 2022 sample and 72.27% here. The direction of the
improvement over flat volatility replicated, with a different absolute
level of performance. The source, dates, rate inputs, and quote populations
differ, so the gap cannot be attributed to one factor.

[Daily error in 2024](research/independent-2024/spy-smile-stress-daily.png) ·
[Bid–ask coverage by strike-to-spot ratio in 2024](research/independent-2024/spy-smile-stress-moneyness.png)

To reproduce, install DuckDB for the data preparation step. Use the archive's
SPY `options_2024.parquet` and `underlying_prices.parquet`, together with a
FRED DGS3MO CSV covering 2024. Install `research/requirements.txt` to generate
the figures.

```sh
python3 research/prepare_dubach.py options_2024.parquet underlying_prices.parquet DGS3MO.csv /tmp/spy-2024.csv
python3 research/stress_smile.py /tmp/spy-2024.csv --external-csv --ticker SPY --figures research/independent-2024
```

## Refresh yesterday's smile with one market quote

`VolatilitySmile.reanchor(strike, volatility)` rescales the prior smile so
its linear interpolant matches a fresh implied volatility. It preserves
the ratios between the prior anchor volatilities. To keep strike/spot
ratios fixed as spot moves, pass `strike_scale=today_spot / prior_spot`.
The refreshed curve still requires a strike within its calibrated range.

```python
refreshed = yesterday_smile.reanchor(atm_strike, fresh_atm_iv)
mark = price(target, refreshed.volatility(target.strike))
```

The Black–Scholes comparison uses the same held-out strikes for all five
methods within each period. It matches the prior session's expiry and
option type, excludes calibration strikes from both sessions, and scores
only within the range common to all methods. It compares yesterday's
five quotes with either zero, one, or five current calibration quotes.
Every method uses the current spot and rate, and the same convex repair
is applied to each set of marks.

| Volatility input | 2022 inside bid–ask | 2022 median error / share | 2024 inside bid–ask | 2024 median error / share |
| --- | ---: | ---: | ---: | ---: |
| Prior-session smile | 11.95% | $0.276 | 19.05% | $0.225 |
| One fresh quote, flat volatility | 2.95% | $0.560 | 6.83% | $0.780 |
| Prior smile + one fresh quote, fixed strikes | **45.07%** | **$0.048** | 35.79% | $0.092 |
| Prior smile + one fresh quote, fixed strike/spot ratios | 43.56% | $0.050 | **36.70%** | **$0.087** |
| Five fresh quotes, cubic smile | 91.90% | $0.006 | 72.26% | $0.017 |

The comparison covers 84,242 quotes across 126 sessions in 2022 and
182,138 quotes across 251 sessions in 2024. Refreshing the prior smile
improved coverage on both samples. The better choice of strike coordinates
varied by period. This measures same-session marking with fewer fresh
quotes and assumes the current spot and the fresh quote are observable.

[2022 comparison](research/spy-smile-refresh-2022.png) ·
[Independent 2024 comparison](research/independent-2024/spy-smile-refresh.png)

```sh
python3 research/refresh_smile.py /path/to/options_sample_2022H2 --figure research/spy-smile-refresh-2022.png
python3 research/refresh_smile.py /tmp/spy-2024.csv --external-csv --figure research/independent-2024/spy-smile-refresh.png
```

## How many fresh quotes does the smile need?

`price_smile_grid(option, smile, strikes)` prices a grid of European strikes
with the cubic smile and applies the convexity repair. The output includes
the smile's calibration strikes. Linear interpolation between the returned
price knots preserves the fitted grid's strike constraints.

The quote-budget experiment selects nine strikes near evenly spaced
strike/spot ratios from 94% to 106%. Three and five quotes are nested
subsets of the nine. Every variant uses cubic interpolation and the same
repair. All nine potential calibration quotes are excluded from evaluation
for every variant. The run uses groups where all nine implied volatilities
are identifiable and at least one held-out strike lies between the outer
anchors. A prior-session chain is unnecessary for this same-session test.

| Fresh quotes per expiry and option type | SPY 2022 inside bid–ask | Median error / share | SPY 2024 inside bid–ask | Median error / share | QQQ 2025 inside bid–ask | Median error / share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 55.51% | $0.0302 | 28.36% | $0.1367 | 58.26% | $0.1114 |
| 5 | 92.22% | $0.0062 | 73.26% | $0.0158 | 91.57% | $0.0187 |
| 9 | 98.88% | $0.0030 | 95.58% | $0.0044 | 97.42% | $0.0071 |

![Bid–ask coverage and median and 90th-percentile pricing errors for three, five, and nine fresh quotes](research/spy-quote-budget.png)

The evaluation covers 93,710 held-out quotes across 127 sessions in 2022
and 190,241 across 252 sessions in 2024. The independent QQQ check covers
142,018 held-out quotes across 239 sessions from January 2 through
December 15, 2025.

| Sample | Groups after quote filters | Groups scored | Distinct quotes after quote filters | Held-out quotes scored |
| --- | ---: | ---: | ---: | ---: |
| SPY 2022 | 2,932 | 2,888 | 184,704 | 93,710 |
| SPY 2024 | 4,030 | 3,967 | 311,850 | 190,241 |
| QQQ 2025 | 3,788 | 3,687 | 247,981 | 142,018 |

Prefiltered quote counts include calibration quotes and quotes outside
the eventual calibration range. The JSON report counts groups excluded
for insufficient distinct calibration strikes, lack of test strikes,
or failed implied-volatility calibration.

 The nine-quote variant reduced the
daily median error versus five quotes on every scored session in both
periods. On 2024, it also reduced the 90th-percentile absolute error
from $0.137 to $0.042 per share. All repaired grids passed the reported
vertical-spread and butterfly checks. These figures apply to eligible
expiry groups with enough contemporaneous quotes and to strikes within
their calibration range. The experiment conditions the comparison on being
able to calibrate nine anchors.

```sh
python3 research/quote_budget.py /path/to/options_sample_2022H2 /tmp/spy-2024.csv --figure research/spy-quote-budget.png
```

## Pricing an entirely held-out expiry

`interpolate_expiry_volatility(target, earlier, later)` evaluates the two
neighboring smiles at the target's log-forward moneyness, interpolates
total variance linearly in time, and converts it back to volatility.
It requires a bracketed maturity and strikes within both smiles. It
does not impose a calendar-arbitrage constraint on the source smiles.

For each session and option type, reserve alternating expiries before
calibrating any smiles. Fit nine strikes from each neighboring expiry.
Use no premiums from the reserved expiry when pricing it. Compare
total-variance interpolation with reusing the nearest expiry's volatility
at the same log-forward moneyness. Both methods use Black–Scholes and
receive the same strike convexity repair. The target strike grid is known
to both methods, and target bid and ask enter only the scoring.

| Period | Held-out quotes | Inside bid–ask, nearest → interpolated | Median absolute error / share | 90th-percentile absolute error / share |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 48,673 | 20.67% → 24.36% | $0.137 → $0.143 | $0.448 → $0.318 |
| 2024 | 88,338 | 27.38% → 37.44% | $0.151 → $0.081 | $0.470 → $0.287 |

![Bid–ask coverage and pricing errors for the nearest expiry and total-variance interpolation](research/spy-expiry-holdout.png)

Coverage improved and the 90th-percentile error fell in both periods.
The 2022 median error increased slightly, while the 2024 median fell
and interpolation won on 245 of 252 sessions by daily median error.
The methods passed the vertical-spread and butterfly checks on the
target strike grids. These results concern same-session interpolation
from neighboring expiries. Most reconstructed prices still fall
outside the quoted spread.

```sh
python3 research/expiry_holdout.py /path/to/options_sample_2022H2 /tmp/spy-2024.csv --figure research/spy-expiry-holdout.png
```

### Calendar consistency and spread sensitivity

The endpoint audit compares the neighboring smiles' total variances at
the same log-forward moneyness, before strike repair. There were no
decreasing endpoint pairs for the 48,673 scored quotes in 2022 and 124
among 88,338 in 2024. The optional `pool_decreasing_variance=True`
replaces an inverted pair by its mean before interpolation. It is a
local adjustment and does not produce a jointly arbitrage-free surface.

Pooling left aggregate bid–ask coverage unchanged to two decimals. In
2024, on the 124 affected quotes, median absolute error moved from
$0.079 to $0.082 per share. The default therefore stays unchanged.

| Target bid–ask width | 2022 coverage | 2024 coverage |
| --- | ---: | ---: |
| Up to $0.05 | 8.18% | 12.86% |
| $0.06–$0.15 | 14.32% | 22.84% |
| Over $0.15 | 56.77% | 81.94% |

![Bid–ask coverage by quoted spread width for the held-out expiry experiment](research/spy-expiry-spread-coverage.png)

The aggregate coverage mixes tight and wide spreads. In the 2024 tightest
bucket the median absolute error was $0.057 per share, even though dollar
error was lower than in the other two buckets.

### Matched nine-quote baselines

All methods below use the same nine source quotes and the same
held-out strikes. The mid-price baseline interpolates linearly in strike.
The IV baseline interpolates linearly in log strike and converts the
result to a Black–Scholes price. The cubic columns isolate the effect of
the subsequent strike-grid repair.

| Method | SPY 2024 inside bid–ask | SPY median error / spread | QQQ 2025 inside bid–ask | QQQ median error / spread |
| --- | ---: | ---: | ---: | ---: |
| Linear midpoint | 38.0% | 90.7% | 62.2% | 31.5% |
| Linear IV | 85.0% | 12.4% | 96.8% | 4.5% |
| Cubic IV | 95.7% | 5.3% | 97.5% | 3.3% |
| Cubic IV with strike repair | 95.6% | 5.4% | 97.4% | 3.3% |

Using 2,000 paired circular bootstrap draws in blocks of five consecutive
sessions, the 95% intervals for the repaired cubic coverage advantage
over linear IV are **+8.9 to +12.3 percentage points** for SPY (252
sessions) and **+0.3 to +1.0** for QQQ (239 sessions). These intervals
account for grouping within sessions and short-run serial dependence
under the block-resampling assumption.

For spreads up to five cents, the repaired cubic coverage is 92.0% versus
68.9% for linear IV on SPY (78,966 quotes), and 96.6% versus 88.7% on QQQ
(14,572 quotes). The repair imposes grid constraints, with a small decrease
in aggregate coverage relative to the unrepaired cubic. On the evaluated nine-anchor grids, it reduces
vertical-spread and butterfly violations from 3,739 and 2,726 to zero on
SPY 2024, and from 264 and 5,107 to zero on QQQ 2025.

| Quote flow | SPY 2024 | QQQ 2025 |
| --- | ---: | ---: |
| After initial quote filters | 311,850 | 247,981 |
| Calibration quotes in scored groups | 35,703 | 33,183 |
| Outside the anchor range in scored groups | 81,223 | 68,580 |
| In groups without nine distinct anchors or with failed IV calibration | 4,683 | 4,200 |
| Held out and scored | 190,241 | 142,018 |

The estimates apply to the retained quotes. The evaluation does not
measure accuracy on chains excluded because the required anchors were
unavailable or could not be calibrated. The JSON report includes
additional breakdowns by strike-to-spot ratio and spread width.

```sh
python3 research/quote_budget.py /path/to/options_sample_2022H2 /tmp/spy-2024.csv --qqq-2025 /tmp/qqq-2025.csv --baselines
```

### Research roadmap

1. **Keep the validated strike pricer as the baseline.** Keep calendar
   pooling experimental until it shows a measurable benefit.
2. **Measure uncertainty when quotes are sparse.** Fit a pricing-error
   band on earlier sessions, freeze its parameters, and check its actual
   coverage and width on later sessions, broken down by strike, tenor gap,
   and quote quality. Compare against a simple global error band.
3. **Test portability before broadening the claims.** Carry the frozen
   protocol to another underlying and a fresh period. Report the selection
   rate and show strike and expiry holdouts separately.
4. **Package the research release.** Provide a single reproducible entry
   point for the public figures and a pricing example carrying the
   calibration source and supported range alongside the output.


### Frozen uncertainty bands for missing expiries

An uncertainty band answers whether a plausible range around the mark
contains the held-out quote midpoint. It measures a different outcome
from whether the model mark lands inside the market bid–ask spread.

The experiment estimates a 90th-percentile absolute-error radius in
units of spot using 48,673 SPY quotes from 2022 and freezes the fit.
The segmented variant conditions on the source expiry gap, target
strike relative to spot, and spreads at the two neighboring expiries'
calibration anchors. The quote on the missing expiry is used only
to evaluate the band.

| Frozen 2022 band | SPY 2024 midpoint coverage | Median full width per share | QQQ 2025 midpoint coverage | Median full width per share |
| --- | ---: | ---: | ---: | ---: |
| Global | 96.20% | $0.892 | 93.33% | $0.914 |
| Segmented | 97.37% | $0.948 | 94.31% | $0.932 |

The evaluation comprises 88,338 SPY quotes in 2024 and 65,400 QQQ
quotes in 2025. The global band is narrower and exceeds the nominal
target in both samples. With the entire expiry hidden, the QQQ point
estimate lands inside the market bid–ask on 49.54% of quotes, with a
median absolute error of $0.127 per share.
The segmented band is narrower away from the spot ($0.84 vs $0.89)
and wider for longer gaps ($1.03 vs $0.89). These are empirical bands,
with no guarantee of future coverage. `ExpiryErrorBands.interval`
defaults to the global band. Pass `segmented=True` to use the segment
radii. The reproduction report records the fitted radii.

![Midpoint coverage and width of frozen SPY expiry error bands](research/spy-expiry-uncertainty.png)

### Reproduce the release figures

Prepare the 2024 CSV as described above, then run one command for the
quote-budget, expiry holdout, error-band, and one-quote refresh figures.
The output directory receives the PNGs and aggregate JSON used to
compare methods. Add `--full` for the older smile stress tests and
historical quote validations. Run `python3 research/build.py` separately
to regenerate the CRR convergence and runtime benchmark and the research-note PDF.

```sh
python3 research/reproduce.py /path/to/options_sample_2022H2 /tmp/spy-2024.csv --output /tmp/spy-pricer-results
```


To include QQQ 2025, download the QQQ Parquets from the
[historical archive](https://github.com/anahatsingh-ui/options-dataset-hist/tree/main/qqq)
and a [DGS3MO CSV](https://fred.stlouisfed.org/series/DGS3MO) covering the
sample dates. The QQQ run uses a constant 0.60% dividend-yield assumption.
The point-estimation protocol and the SPY 2022 error-band fit are unchanged.

```sh
python3 research/prepare_dubach.py options_2025.parquet underlying_prices.parquet DGS3MO_2025.csv /tmp/qqq-2025.csv
python3 research/reproduce.py /path/to/options_sample_2022H2 /tmp/spy-2024.csv --qqq-2025 /tmp/qqq-2025.csv --output /tmp/spy-pricer-results
```
