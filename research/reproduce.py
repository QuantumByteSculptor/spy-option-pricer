"""Reproduce the release figures and save aggregate JSON reports."""

import argparse
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_2022", type=Path)
    parser.add_argument("csv_2024", type=Path)
    parser.add_argument("--qqq-2025", type=Path)
    parser.add_argument("--output", type=Path, default=Path("research-output"))
    parser.add_argument("--full", action="store_true", help="Also run the older benchmarks")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().parent
    sample = args.archive_2022.resolve()
    independent = args.csv_2024.resolve()

    def run(script, inputs, report):
        command = [sys.executable, str(source / script), *map(str, inputs)]
        print(f"Running {script}", flush=True)
        with (output / report).open("w") as file:
            subprocess.run(command, check=True, stdout=file)

    transfer = ["--qqq-2025", args.qqq_2025.resolve()] if args.qqq_2025 else []
    run("quote_budget.py", [sample, independent, *transfer,
                            "--figure", output / "quote-budget.png"],
        "quote-budget.json")
    run("expiry_holdout.py", [sample, independent, "--figure", output / "expiry-holdout.png",
                              "--spread-figure", output / "expiry-spread-coverage.png"],
        "expiry-holdout.json")
    run("expiry_uncertainty.py", [sample, independent, *transfer,
                                "--figure", output / "expiry-uncertainty.png"],
        "expiry-uncertainty.json")
    for inputs, year in (([sample], 2022), ([independent, "--external-csv"], 2024)):
        run("refresh_smile.py", [*inputs, "--figure", output / f"smile-refresh-{year}.png"],
            f"smile-refresh-{year}.json")
    if args.full:
        for inputs, year in (([sample], 2022), ([independent, "--external-csv"], 2024)):
            run("stress_smile.py", [*inputs, "--figures", output / str(year)],
                f"smile-stress-{year}.json")
        run("backtest.py", [sample, "--figure", output / "historical-validation.png"],
            "historical-validation.json")
        run("backtest.py", [sample, "--compare-smile",
                            "--figure", output / "volatility-smile-validation.png"],
            "volatility-smile-validation.json")


if __name__ == "__main__":
    main()
