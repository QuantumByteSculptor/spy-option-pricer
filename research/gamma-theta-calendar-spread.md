# A 7.12 bp rise in implied volatility can erase a day of positive theta

A calendar ratio spread can have **positive gamma**, meaning delta rises with spot, and **positive theta**, meaning its mark initially rises as time passes. For the portfolio below, one day with spot and implied volatility (IV) held constant adds **$24.64** to the mark. A parallel rise of just **0.071151 percentage points of IV**, or **7.1151 basis points of IV**, erases that gain.

## Portfolio and sensitivities at day 0

SPY spot is **$550**, the continuously compounded risk-free rate is **4%**, and the continuous dividend yield is **1.2%**. The examples use European Black–Scholes pricing, **100 shares per contract**, and calendar days divided by 365. Marks and Greeks include each leg’s direction, quantity, and multiplier. Theta is the sensitivity to elapsed time. Vega and rho measure the impact of a one-percentage-point increase in volatility and the rate, respectively.

| Side | Option | Contracts | Strike ($) | Days to expiry | IV (%) | Signed mark ($) | Delta (shares) | Gamma (shares/$) | Vega ($/IV pt) | Theta ($/day) | Rho ($/rate pt) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Long | Call | 1 | 550 | 14 | 15 | 673.8566 | 52.0196 | 2.4647 | 42.8963 | −25.1011 | 10.7155 |
| Long | Put | 1 | 550 | 14 | 15 | 614.8469 | −47.9344 | 2.4647 | 42.8963 | −20.8904 | −10.3480 |
| Short | Call | 2 | 550 | 90 | 30 | −6,873.8230 | −109.2936 | −0.9639 | −215.6861 | 39.8057 | −131.2709 |
| Short | Put | 2 | 550 | 90 | 30 | −6,119.2227 | 90.1155 | −0.9639 | −215.6861 | 31.4750 | 137.2999 |
| **Total** | | | | | | **−11,704.3422** | **−15.0929** | **3.0017** | **−345.5796** | **25.2891** | **6.3965** |

## One-day breakeven

Each column shows dollar P&L relative to the day-0 mark, computed by repricing every leg. Spot, the interest rate, and the dividend yield stay fixed. In the combined scenario, the remaining terms fall to 13 and 89 days, and the same IV shock applies to both expiries.

| Leg | Day 1, unchanged IV ($) | Day 0, +1 IV point ($) | Day 1, +0.071150851046 IV points ($) |
|---|---:|---:|---:|
| Long call, 14 days | −25.5282 | 42.8978 | −22.5867 |
| Long put, 14 days | −21.3171 | 42.8978 | −18.3757 |
| Short calls, 90 days | 39.9093 | −215.6734 | 24.6469 |
| Short puts, 90 days | 31.5780 | −215.6734 | 16.3155 |
| **Total** | **24.6419** | **−345.5512** | **0.0000** |

Initial theta is **+$25.2891 per day**. Full repricing over one day gives **+$24.6419**, a difference of **$0.6472** because the mark’s sensitivity to time changes over the day. Dividing the actual one-day gain by the absolute day-0 vega gives **0.07130611 IV points**, or **7.13061 bp**. This approximation exceeds the full-repricing breakeven by **0.01553 bp of IV**.

## What happens when the IV term structure flattens

The mean of the two IVs stays at **22.5%**. A one-point flattening narrows the gap between the IVs by one percentage point in total. A negative breakeven shock means IV must fall to offset the one-day loss.

| IV gap reduction (pts) | 14-day / 90-day IV (%) | Gamma (shares/$) | Theta ($/day) | Vega ($/IV pt) | Day-1 P&L at unchanged IV ($) | Breakeven IV shock (pts / bp) |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 15 / 30 | 3.0017 | 25.2891 | −345.5796 | 24.6419 | +0.071151 / +7.1151 |
| 1 | 15.5 / 29.5 | 2.8100 | 22.5887 | −345.6003 | 21.9094 | +0.063257 / +6.3257 |
| 2 | 16 / 29 | 2.6272 | 19.8879 | −345.6198 | 19.1766 | +0.055364 / +5.5364 |
| 5 | 17.5 / 27.5 | 2.1223 | 11.7839 | −345.6708 | 10.9764 | +0.031685 / +3.1685 |
| 15 | 22.5 / 22.5 | 0.7157 | −15.2405 | −345.7225 | −16.3683 | −0.047242 / −4.7242 |

Gamma and theta both stay positive after **five points** of flattening. Bisection over an initial interval of **5 to 15 points** locates two distinct thresholds.

- **Day-1 P&L** reaches zero after **9.014534 points** of flattening (**19.507267% / 25.492733%**). At that level, theta is still **+$0.9361 per day**. At 0.05 point below and above the threshold, day-1 P&L is **+$0.1367** and **−$0.1367**, respectively.
- **Initial theta** reaches zero after **9.360927 points** (**19.680463% / 25.319537%**). Gamma is still **+1.4729 shares/$**, and day-1 P&L is already **−$0.9472**. Across 151 tested levels from the original IV gap to a flat curve, the lowest observed gamma was **+0.7157 shares/$**.

## Numerical checks

For each IV pair, the day-1 breakeven shock was bracketed between **−1 and +1 IV points**. For the reference portfolio, day-1 P&L at the bounds was **+$371.0037** and **−$321.6660**. Bisection with interval-width tolerances of **10⁻⁶ / 10⁻⁹ / 10⁻¹² IV points** returned **0.071151256561 / 0.071150850970 / 0.071150851046**. The last P&L residual was **+$1.49 × 10⁻¹⁰**. Independent numerical integration of the discounted payoffs confirmed all five breakevens with a maximum absolute residual of **$1.41 × 10⁻¹⁰**.

Central differences estimate day-0 Greeks from fully repriced marks. The values run from the coarsest step to the finest. Spot steps are **$1 / $0.25 / $0.05**, time steps are **0.25 / 0.0625 / 0.015625 days**, and IV steps are **0.5 / 0.1 / 0.02 percentage points**.

| Case | Delta (shares) | Gamma (shares/$) | Theta ($/day) | Vega ($/IV pt) |
|---|---:|---:|---:|---:|
| Reference, 15% / 30% | −15.09592 → −15.09307 → −15.09289 | 3.00014 → 3.00158 → 3.00167 | 25.28738 → 25.28903 → 25.28914 | −345.57939 → −345.57956 → −345.57956 |
| Flattening where day-1 P&L is zero | −14.94202 → −14.94085 → −14.94078 | 1.52113 → 1.52176 → 1.52180 | 0.93378 → 0.93597 → 0.93610 | −345.71647 → −345.71679 → −345.71680 |
| 0.05 pt less flattening than the zero-theta level | −14.93955 → −14.93843 → −14.93836 | 1.47929 → 1.47990 → 1.47994 | 0.13278 → 0.13498 → 0.13511 | −345.71869 → −345.71901 → −345.71903 |
| 0.05 pt more flattening than the zero-theta level | −14.93879 → −14.93769 → −14.93761 | 1.46523 → 1.46584 → 1.46588 | −0.13748 → −0.13527 → −0.13513 | −345.71939 → −345.71972 → −345.71974 |

The near-dated long positions contribute **+4.9294 shares/$** of gamma and cost **$45.99 per day** in theta. The short 90-day positions subtract **1.9278 shares/$** of gamma and contribute **$71.28 per day** in theta. These longer-dated positions also carry enough negative vega for a rise of a few basis points in IV to erase a day’s gain. As the IV curve flattens, the time-decay benefit shrinks while net vega stays close to **−$346 per IV point**.
