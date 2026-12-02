"""Regression tests for the Streamlit interaction paths."""

from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from portfolio_store import BookSettings, Trade, load_book, save_book

APP = Path(__file__).with_name("app.py")


@pytest.fixture
def local_book(monkeypatch, tmp_path):
    path = tmp_path / "book.json"
    monkeypatch.setenv("SPY_PORTFOLIO_PATH", str(path))
    return path


def run_app():
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not app.exception
    return app


def edit(app, changed=None, added=None, deleted=None):
    key = f"positions_{app.session_state['editor_revision']}"
    app.session_state[key] = {"edited_rows": changed or {}, "added_rows": added or [],
                              "deleted_rows": deleted or []}
    return app.run()


def button(app, label):
    return next(widget for widget in app.button if widget.label == label)


def metric(app, label):
    return next(widget.value for widget in app.metric if widget.label == label)


def test_presets_scenario_controls_and_lazy_tabs(local_book):
    app = run_app()
    assert len(app.get("plotly_chart")) == 2
    for name, count in (("Covered call", 2), ("Straddle", 2), ("Put spread", 2), ("Iron condor", 4)):
        next(widget for widget in app.selectbox if widget.label == "Strategy preset").select(name)
        button(app, "Replace positions with preset").click().run()
        assert not app.exception
        assert len(app.dataframe[-1].value) == count + 1
        assert metric(app, "Scenario P&L vs. base") == "$0.00"
    app.slider(key="spot_shock").set_value(-13)
    app.slider(key="vol_shock").set_value(7)
    app.slider(key="scenario_days").set_value(21)
    app.run()
    assert metric(app, "Scenario P&L vs. base") != "$0.00"

    edit(app, {0: {"Strike ($)": None}})
    assert app.error and not app.exception
    edit(app, {0: {"Quantity": 3}},
         [{"Type": "Stock", "Side": "Long", "Quantity": 11}], [3])
    assert not app.exception
    assert [app.slider(key=key).value for key in ("spot_shock", "vol_shock", "scenario_days")] == [-13, 7, 21]
    assert "Long 3 ct" in app.dataframe[-1].value.iloc[1, 0]
    assert "11 sh" in app.dataframe[-1].value.iloc[-1, 0]

    app.session_state["risk_view"] = "Greeks"
    app.run()
    assert not app.exception and len(app.get("plotly_chart")) == 1
    assert "Delta ($ for +1% spot)" in app.dataframe[-1].value
    app.get("button_group")[0].set_value("Sensitivities").run()
    assert "Delta (shares)" in app.dataframe[-1].value


def test_local_restore_save_and_entry_pnl(local_book):
    settings = BookSettings(date(2026, 12, 2), spot=550)
    save_book(local_book, settings, (Trade("stock", "long", 10, entry_price=500),))
    app = run_app()
    assert app.date_input(key="as_of").value == settings.as_of
    assert metric(app, "Scenario P&L since entry") == "$500.00"
    app.slider(key="spot_shock").set_value(10).run()
    assert metric(app, "Scenario P&L vs. base") == "$550.00"
    assert metric(app, "Scenario P&L since entry") == "$1,050.00"
    edit(app, {0: {"Entry / share ($)": 525.0}})
    button(app, "Save portfolio locally").click().run()
    assert app.success and not app.exception
    assert load_book(local_book)[1][0].entry_price == 525
    assert metric(run_app(), "Scenario P&L since entry") == "$250.00"


def test_american_closeout_and_leg_volatility(local_book):
    as_of = date(2026, 12, 2)
    settings = BookSettings(as_of, spot=550, iv_pct=10.1)
    trades = (Trade("call", "short", 1, 545, as_of + timedelta(days=28), 4, 17),)
    save_book(local_book, settings, trades)
    app = run_app()
    app.session_state["risk_view"] = "Greeks"
    app.selectbox(key="model").select("binomial")
    app.slider(key="vol_shock").set_value(-10).run()
    assert not app.exception
    assert app.dataframe[-1].value.loc[1, "Scenario IV (%)"] == pytest.approx(7)
    edit(app, {0: {"Expiry": (as_of + timedelta(days=30)).isoformat()}})
    app.slider(key="scenario_days").set_value(29).run()
    assert not app.exception
    assert app.dataframe[-1].value.loc[1, "Remaining term"] == "1 d"
    app.slider(key="scenario_days").set_value(31).run()
    assert not app.exception
    row = app.dataframe[-1].value.iloc[1]
    assert row["Delivered shares"] == -100
    assert row["Cash settlement flow ($)"] == 54500


def test_scenario_marker_reuses_heatmap_and_hidden_tabs_skip_work(local_book, monkeypatch):
    import dashboard_charts

    original = dashboard_charts.heatmap_values
    horizons = []

    def counted(engine, days_forward, fixing_spot):
        horizons.append(days_forward)
        return original(engine, days_forward, fixing_spot)

    monkeypatch.setattr(dashboard_charts, "heatmap_values", counted)
    app = run_app()
    assert horizons == [0]
    app.slider(key="spot_shock").set_value(4)
    app.slider(key="vol_shock").set_value(3).run()
    assert not app.exception and horizons == [0]
    app.slider(key="scenario_days").set_value(13).run()
    assert not app.exception and horizons == [0, 13]
    app.session_state["risk_view"] = "Greeks"
    app.slider(key="scenario_days").set_value(20).run()
    assert not app.exception and horizons == [0, 13]


def test_import_rejects_bad_csv_and_applies_valid_positions(local_book, monkeypatch):
    from io import BytesIO

    import streamlit

    upload = BytesIO(b"type,side,quantity,strike,expiry,entry_price,iv_pct\nstock,long,bad,,,500,\n")
    monkeypatch.setattr(streamlit, "file_uploader", lambda *args, **kwargs: upload)
    app = run_app()
    button(app, "Replace positions from CSV").click().run()
    assert app.error and not app.exception
    assert len(app.dataframe[-1].value) == 5

    upload = BytesIO(b"type,side,quantity,strike,expiry,entry_price,iv_pct\nstock,long,10,,,500,\n")
    button(app, "Replace positions from CSV").click().run()
    assert not app.exception
    assert app.success[0].value == "Imported 1 position."
    assert metric(app, "Scenario P&L since entry") == "$500.00"
