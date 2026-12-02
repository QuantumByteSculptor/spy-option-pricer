"""Dated portfolio inputs and local, versioned storage."""

import csv
from dataclasses import asdict, dataclass
from datetime import date
from io import StringIO
import json
from math import isfinite
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from portfolio import DAYS_PER_YEAR, Market, Portfolio, Position

MAX_DAYS = 3650
MAX_POSITIONS = 500
AMERICAN_STEPS = 80
CSV_FIELDS = ("type", "side", "quantity", "strike", "expiry", "entry_price", "iv_pct")


@dataclass(frozen=True)
class Trade:
    kind: str
    side: str
    quantity: int
    strike: float | None = None
    expiry: date | None = None
    entry_price: float | None = None
    iv_pct: float | None = None

    def position(self, as_of: date, model: str) -> Position:
        if type(self.quantity) is not int or not 1 <= self.quantity <= 1_000_000:
            raise ValueError("Quantity must be an integer from 1 to 1,000,000.")
        if self.entry_price is not None and not 0 <= self.entry_price <= 1_000_000:
            raise ValueError("Entry price must be between $0 and $1,000,000 per share.")
        if self.kind == "stock":
            if any(value is not None for value in (self.strike, self.expiry, self.iv_pct)):
                raise ValueError("Leave strike, expiry, and IV blank for stock.")
            return Position("stock", quantity=self.quantity, side=self.side,
                            entry_price=self.entry_price)
        if self.expiry is None or self.strike is None:
            raise ValueError("Options need a strike and an expiry date.")
        if not 0.01 <= self.strike <= 1_000_000:
            raise ValueError("Strike must be between $0.01 and $1,000,000.")
        days = (self.expiry - as_of).days
        if not 0 <= days <= MAX_DAYS:
            raise ValueError(f"Expiry must be on or within {MAX_DAYS:,} calendar days after the valuation date.")
        if self.iv_pct is not None and not 0 <= self.iv_pct <= 300:
            raise ValueError("Leg IV must be between 0% and 300%.")
        return Position(self.kind, self.strike, days / DAYS_PER_YEAR, self.quantity, self.side,
                        "american" if model == "binomial" else "european", self.entry_price,
                        None if self.iv_pct is None else self.iv_pct / 100)


@dataclass(frozen=True)
class BookSettings:
    as_of: date
    spot: float = 550.0
    iv_pct: float = 20.0
    rate_pct: float = 4.0
    dividend_pct: float = 1.2
    model: str = "black_scholes"

    def __post_init__(self) -> None:
        bounds = ((self.spot, 0.01, 100_000), (self.iv_pct, 0, 300),
                  (self.rate_pct, -25, 50), (self.dividend_pct, 0, 25))
        if not date(1900, 1, 1) <= self.as_of <= date(2090, 12, 31):
            raise ValueError("Valuation date must be between 1900 and 2090.")
        if not all(isfinite(value) and lower <= value <= upper for value, lower, upper in bounds):
            raise ValueError("Saved market inputs are out of range.")
        if self.model not in ("black_scholes", "binomial"):
            raise ValueError("Unknown pricing model.")

    @property
    def market(self) -> Market:
        return Market(self.spot, self.iv_pct / 100, self.rate_pct / 100, self.dividend_pct / 100)

    def portfolio(self, trades: tuple[Trade, ...]) -> Portfolio:
        if len(trades) > MAX_POSITIONS:
            raise ValueError(f"A portfolio can contain up to {MAX_POSITIONS} positions.")
        positions = []
        for number, trade in enumerate(trades, start=1):
            try:
                positions.append(trade.position(self.as_of, self.model))
            except ValueError as error:
                raise ValueError(f"Position {number}. {error}") from error
        return Portfolio(positions, model=self.model, steps=AMERICAN_STEPS, settlement="physical")


def _number(text: str) -> float | None:
    return float(text) if text else None


def read_csv(contents: str, settings: BookSettings) -> tuple[Trade, ...]:
    reader = csv.DictReader(StringIO(contents.lstrip("\ufeff"), newline=""), strict=True)
    try:
        if reader.fieldnames is None or sorted(reader.fieldnames) != sorted(CSV_FIELDS):
            raise ValueError("CSV headers must be " + ", ".join(CSV_FIELDS) + ".")
        trades = []
        for row_number, raw in enumerate(reader, start=2):
            try:
                if None in raw or any(value is None for value in raw.values()):
                    raise ValueError("Wrong number of fields.")
                row = {key: value.strip() for key, value in raw.items()}
                trade = Trade(row["type"].lower(), row["side"].lower(), int(row["quantity"]),
                              _number(row["strike"]),
                              date.fromisoformat(row["expiry"]) if row["expiry"] else None,
                              _number(row["entry_price"]), _number(row["iv_pct"]))
                trade.position(settings.as_of, settings.model)
                trades.append(trade)
                if len(trades) > MAX_POSITIONS:
                    raise ValueError(f"A portfolio can contain up to {MAX_POSITIONS} positions.")
            except ValueError as error:
                raise ValueError(f"CSV row {row_number}. {error}") from error
        return tuple(trades)
    except csv.Error as error:
        raise ValueError(f"Invalid CSV near line {reader.line_num}. {error}") from error


def write_csv(trades: tuple[Trade, ...]) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(CSV_FIELDS)
    for trade in trades:
        writer.writerow((trade.kind, trade.side, trade.quantity, trade.strike, trade.expiry,
                         trade.entry_price, trade.iv_pct))
    return output.getvalue()


def storage_path() -> Path:
    override = os.environ.get("SPY_PORTFOLIO_PATH")
    return Path(override).expanduser() if override else Path.home() / ".spy-portfolio-risk/portfolio.json"


def save_book(path: Path, settings: BookSettings, trades: tuple[Trade, ...]) -> None:
    settings.portfolio(trades)
    document = {"version": 1, "settings": {**asdict(settings), "as_of": settings.as_of.isoformat()},
                "positions_csv": write_csv(trades)}
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(document, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_book(path: Path) -> tuple[BookSettings, tuple[Trade, ...]]:
    text = path.read_text(encoding="utf-8")
    try:
        document = json.loads(text)
        if document["version"] != 1:
            raise ValueError("Unknown save format.")
        fields = document["settings"]
        settings = BookSettings(**{**fields, "as_of": date.fromisoformat(fields["as_of"])})
        return settings, read_csv(document["positions_csv"], settings)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Could not read the saved portfolio. {error}") from error
