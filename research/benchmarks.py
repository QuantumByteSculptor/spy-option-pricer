"""Generate the SPY benchmark figures."""

from dataclasses import replace
from pathlib import Path
from statistics import median
import sys
from timeit import repeat

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import NullLocator

OUTPUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUTPUT.parent))
from pricer import Option, implied_volatility, price

BLUE = "#196C88"
ORANGE = "#B65232"
INK = "#172D41"
STEPS = (25, 50, 100, 200, 400, 800)
VOLATILITY = 0.15
QUOTES = (("Call", 7.96, 8.06), ("Put", 10.45, 10.49))


def save(fig, filename):
    fig.savefig(OUTPUT / filename, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def pricing_benchmark(option):
    european = replace(option, exercise="european")
    reference = price(european, VOLATILITY)
    errors = [
        abs(price(european, VOLATILITY, model="binomial", steps=n) - reference)
        for n in STEPS
    ]
    elapsed_ms = [
        median(repeat(lambda: price(option, VOLATILITY, model="binomial", steps=n),
                      number=3, repeat=7)) * 1000 / 3
        for n in STEPS
    ]

    fig, axes = plt.subplots(1, 2, figsize=(9.0, 3.0), layout="constrained")
    axes[0].loglog(STEPS, errors, "o-", color=BLUE)
    axes[0].set(title="European CRR convergence", ylabel="Absolute price error ($/share)")
    axes[1].loglog(STEPS, elapsed_ms, "o-", color=ORANGE)
    axes[1].set(title="American CRR runtime", ylabel="Median milliseconds per price")
    for axis in axes:
        axis.set_xlabel("Tree steps")
        axis.set_xticks(STEPS, [str(n) for n in STEPS])
        axis.xaxis.set_minor_locator(NullLocator())
        axis.grid(True, which="both", alpha=0.16)
    save(fig, "convergence-and-runtime.png")
    return errors, elapsed_ms


def quote_sensitivity(option):
    fig, axis = plt.subplots(figsize=(9.0, 2.3), layout="constrained")
    for index, (kind, bid, ask) in enumerate(QUOTES):
        contract = replace(option, kind=kind.lower())
        for offset, model, style, color, label in (
            (0.13, "black_scholes", "european", BLUE, "European Black–Scholes"),
            (-0.13, "binomial", "american", ORANGE, "American CRR"),
        ):
            fitted = [
                100 * implied_volatility(replace(contract, exercise=style), premium,
                                         model=model, steps=400)
                for premium in (bid, (bid + ask) / 2, ask)
            ]
            low, mid, high = fitted
            axis.errorbar(mid, index + offset, xerr=[[mid - low], [high - mid]],
                          fmt="o", capsize=4, color=color, label=label if index == 0 else None)
    axis.set_yticks([0, 1], ["Call", "Put"])
    axis.set_ylim(-0.45, 1.45)
    axis.set_xlabel("Annualized implied volatility (%)")
    axis.grid(axis="x", alpha=0.18)
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, 1.24), ncol=2, frameon=False)
    save(fig, "quote-implied-volatility.png")


def pnl_scenarios(put):
    bid, ask = QUOTES[1][1:]
    midpoint = (bid + ask) / 2
    fitted = implied_volatility(put, midpoint, model="binomial", steps=400)
    spots = [put.spot * (0.85 + 0.30 * i / 30) for i in range(31)]
    vols = [fitted + (i - 9) * 0.01 for i in range(19)]
    pnl = [[price(replace(put, spot=spot), vol, model="binomial", steps=400)
            - midpoint for spot in spots] for vol in vols]
    vol_pct = [100 * vol for vol in vols]
    limit = max(abs(value) for row in pnl for value in row)
    fig, axis = plt.subplots(figsize=(7, 4), layout="constrained")
    colors = axis.pcolormesh(spots, vol_pct, pnl, cmap="RdBu", vmin=-limit, vmax=limit)
    axis.contour(spots, vol_pct, pnl, levels=[0], colors=INK, linewidths=1)
    axis.scatter(put.spot, 100 * fitted, color=INK, edgecolor="white", label="Quote midpoint")
    axis.set(xlabel="SPY spot ($)", ylabel="Annualized volatility (%)",
             title="Long SPY put: instantaneous P&L")
    axis.legend(loc="upper right")
    fig.colorbar(colors, ax=axis, label="P&L ($/share)")
    save(fig, "pnl-spot-volatility.png")


def early_exercise_profile(option):
    strikes = list(range(240, 361, 5))
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.2), sharey=True, layout="constrained")
    for axis, kind in zip(axes, ("call", "put")):
        for days, color in ((30, BLUE), (101, ORANGE), (365, INK)):
            premiums = []
            for strike in strikes:
                american = replace(option, kind=kind, strike=strike, maturity=days / 365)
                european = replace(american, exercise="european")
                premiums.append(price(american, VOLATILITY, model="binomial", steps=400)
                                - price(european, VOLATILITY, model="binomial", steps=400))
            axis.plot(strikes, premiums, color=color, label=f"{days} days")
        axis.axvline(option.spot, color="gray", linestyle=":", linewidth=1)
        axis.set(title=kind.title(), xlabel="Strike ($)")
        axis.grid(alpha=0.18)
    axes[0].set_ylabel("Early-exercise premium ($/share)")
    axes[1].legend(frameon=False)
    save(fig, "early-exercise-premium.png")


def held_out_quote_errors(option):
    fig, axis = plt.subplots(figsize=(8, 3.1), layout="constrained")
    axis.axvspan(-0.5, 0.5, color=BLUE, alpha=0.14, label="Held-out bid–ask")
    axis.axvline(0, color=INK, linewidth=0.8)
    for index, target in enumerate(QUOTES):
        calibration = QUOTES[1 - index]
        target_kind, bid, ask = target
        calibration_kind, calibration_bid, calibration_ask = calibration
        midpoint = (bid + ask) / 2
        for offset, model, style, color, label in (
            (0.13, "black_scholes", "european", BLUE, "European Black–Scholes"),
            (-0.13, "binomial", "american", ORANGE, "American CRR"),
        ):
            training = replace(option, kind=calibration_kind.lower(), exercise=style)
            held_out = replace(option, kind=target_kind.lower(), exercise=style)
            vol = implied_volatility(training, (calibration_bid + calibration_ask) / 2,
                                     model=model, steps=400)
            prediction = price(held_out, vol, model=model, steps=400)
            error = (prediction - midpoint) / (ask - bid)
            axis.scatter(error, index + offset, color=color, label=label if index == 0 else None)
    axis.set_yticks([0, 1], ["Call held out", "Put held out"])
    axis.set_ylim(-0.45, 1.45)
    axis.set_xlabel("Signed error (multiples of held-out bid–ask width)")
    axis.grid(axis="x", alpha=0.18)
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, 1.22), ncol=3, frameon=False)
    save(fig, "held-out-quote-errors.png")


def main():
    plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK,
                         "axes.spines.top": False, "axes.spines.right": False})
    put = Option(298.09, 300.0, 101 / 365, 0.0195, 0.018, "put", "american")
    pricing_benchmark(put)
    quote_sensitivity(put)
    pnl_scenarios(put)
    early_exercise_profile(put)
    held_out_quote_errors(put)
    print("Generated benchmark figures.")


if __name__ == "__main__":
    main()
