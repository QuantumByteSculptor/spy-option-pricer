"""Price a European strike grid and report the scope of its calibration."""

from pricer import Option, calibrate_smile, price_smile_grid


def main():
    option = Option(100, 100, 30 / 365, 0.04, 0.02, "call")
    calibration_quotes = ((95, 6.30), (100, 2.50), (105, 0.70))
    targets = (97.5, 102.5)
    smile = calibrate_smile(option, calibration_quotes)
    prices = dict(price_smile_grid(option, smile, targets))

    print("Source: illustrative inputs")
    print(f"Calibration strikes: {', '.join(f'${strike:g}' for strike, _ in calibration_quotes)}")
    print(f"Supported strike range: ${smile.points[0][0]:g}–${smile.points[-1][0]:g}")
    print("Method: European Black–Scholes with cubic IV interpolation and strike convexity repair")
    for strike in targets:
        print(f"Strike ${strike:g}: ${prices[strike]:.4f} per share")


if __name__ == "__main__":
    main()
