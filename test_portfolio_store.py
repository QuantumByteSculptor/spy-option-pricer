from datetime import date

import pytest

from portfolio_store import BookSettings, Trade, load_book, read_csv, save_book, write_csv


def test_csv_and_local_round_trip(tmp_path):
    settings = BookSettings(date(2026, 12, 2), 550, 20, 4, 1.2, "binomial")
    trades = (Trade("stock", "long", 100, entry_price=530),
              Trade("call", "short", 2, 570, date(2027, 1, 15), 6.5, 23.5))
    assert read_csv("\ufeff" + write_csv(trades), settings) == trades
    path = tmp_path / "nested" / "book.json"
    save_book(path, settings, trades)
    assert load_book(path) == (settings, trades)
    assert list(path.parent.iterdir()) == [path]
    assert settings.portfolio(trades).positions[1].exercise == "american"


def test_invalid_csv_and_save_leave_previous_book_intact(tmp_path):
    settings = BookSettings(date(2026, 12, 2))
    good = (Trade("stock", "long", 100),)
    path = tmp_path / "book.json"
    save_book(path, settings, good)
    with pytest.raises(ValueError, match="CSV row 2"):
        read_csv("type,side,quantity,strike,expiry,entry_price,iv_pct\ncall,long,1,550,2000-01-01,,",
                 settings)
    with pytest.raises(ValueError, match="Position 1"):
        save_book(path, settings, (Trade("stock", "long", 100, iv_pct=10),))
    assert load_book(path) == (settings, good)
    path.write_text('{"version":99}')
    with pytest.raises(ValueError, match="Unknown save format"):
        load_book(path)
