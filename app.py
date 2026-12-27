"""Interactive SPY options portfolio risk dashboard."""

from dataclasses import asdict
from datetime import date, timedelta
from math import fsum

import pandas as pd
import streamlit as st

from dashboard_charts import (CONFIG, DOLLAR_UNITS, GREEK_UNITS, SPOT_SHOCKS, VOL_SHOCKS,
                              greek_curve_values, greek_curves, heatmap_values, pnl_curve,
                              pnl_heatmap, profile_values)
from portfolio import GREEK_NAMES
from portfolio_store import (AMERICAN_STEPS, BookSettings, Trade, load_book, read_csv, save_book,
                             storage_path, write_csv)
from scenarios import Scenario, ScenarioEngine, ScenarioResult, expiry_profile

MODELS = {"black_scholes": "European Black–Scholes", "binomial": "American binomial"}
PRESETS = {
    "Covered call": (("stock", None, 100, "long"), ("call", 1.05, 1, "short")),
    "Straddle": (("call", 1, 1, "long"), ("put", 1, 1, "long")),
    "Put spread": (("put", 1, 1, "long"), ("put", 0.95, 1, "short")),
    "Iron condor": (("put", 0.9, 1, "long"), ("put", 0.95, 1, "short"),
                    ("call", 1.05, 1, "short"), ("call", 1.1, 1, "long")),
}
EDITOR_TYPES = {"Type": "string", "Side": "string", "Quantity": "Int64",
                "Strike ($)": "float64", "Expiry": "datetime64[ns]",
                "Entry / share ($)": "float64", "Leg IV (%)": "float64"}

cached_heatmap = st.cache_data(max_entries=20, show_spinner="Repricing the scenario grid…")(heatmap_values)
cached_profile = st.cache_data(max_entries=20, show_spinner=False)(profile_values)
cached_greeks = st.cache_data(max_entries=20, show_spinner="Repricing the Greek curves…")(greek_curve_values)


def preset_trades(name: str, settings: BookSettings) -> tuple[Trade, ...]:
    expiry = settings.as_of + timedelta(days=45)
    return tuple(
        Trade(kind, side, quantity, max(0.01, round(settings.spot * ratio, 2)), expiry)
        if ratio is not None else Trade(kind, side, quantity)
        for kind, ratio, quantity, side in PRESETS[name]
    )


def editor_rows(trades: tuple[Trade, ...]) -> pd.DataFrame:
    rows = [(trade.kind.title(), trade.side.title(), trade.quantity, trade.strike, trade.expiry,
             trade.entry_price, trade.iv_pct) for trade in trades]
    return pd.DataFrame(rows, columns=list(EDITOR_TYPES)).astype(EDITOR_TYPES)


def read_editor(rows: pd.DataFrame) -> tuple[Trade, ...]:
    trades = []
    for number, (kind, side, qty, strike, expiry, entry, iv) in enumerate(
        rows.itertuples(index=False, name=None), start=1
    ):
        try:
            if any(pd.isna(value) for value in (kind, side, qty)) or int(qty) != qty:
                raise ValueError("Type, side, and whole-number quantity are required.")
            trades.append(Trade(
                kind.lower(), side.lower(), int(qty),
                None if pd.isna(strike) else float(strike),
                None if pd.isna(expiry) else pd.Timestamp(expiry).date(),
                None if pd.isna(entry) else float(entry),
                None if pd.isna(iv) else float(iv),
            ))
        except (OverflowError, TypeError, ValueError) as error:
            raise ValueError(f"Position {number}. {error}") from error
    return tuple(trades)


def set_editor(trades: tuple[Trade, ...]) -> None:
    st.session_state.editor_seed = editor_rows(trades)
    st.session_state.editor_revision = st.session_state.get("editor_revision", 0) + 1


def initialize_book() -> None:
    if "editor_seed" in st.session_state:
        return
    settings = BookSettings(date.today())
    trades = preset_trades("Iron condor", settings)
    try:
        settings, trades = load_book(storage_path())
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        st.session_state.load_error = str(error)
    st.session_state.update(asdict(settings))
    set_editor(trades)


def market_settings() -> BookSettings:
    with st.sidebar:
        st.header("Base market")
        as_of = st.date_input("Valuation date", min_value=date(1900, 1, 1),
                              max_value=date(2090, 12, 31), key="as_of")
        spot = st.number_input("SPY spot ($)", 0.01, 100_000.0, step=1.0, format="%.2f", key="spot")
        iv = st.number_input("Base implied volatility (%)", 0.0, 300.0, step=0.5, key="iv_pct")
        rate = st.number_input("Risk-free rate (%)", -25.0, 50.0, step=0.25, key="rate_pct")
        dividend = st.number_input("Dividend yield (%)", 0.0, 25.0, step=0.1, key="dividend_pct")
        model = st.selectbox("Pricing model", list(MODELS), format_func=MODELS.get, key="model")
    return BookSettings(as_of, spot, iv, rate, dividend, model)


def positions_editor(settings: BookSettings) -> pd.DataFrame:
    with st.container(border=True):
        st.subheader("Positions")
        preset_column, button_column = st.columns([3, 2], vertical_alignment="bottom")
        preset = preset_column.selectbox("Strategy preset", list(PRESETS), index=3)
        if button_column.button("Replace positions with preset", width="stretch"):
            set_editor(preset_trades(preset, settings))

        with st.expander("Import positions"):
            upload = st.file_uploader("Portfolio CSV", type="csv", max_upload_size=1)
            if st.button("Replace positions from CSV", disabled=upload is None):
                try:
                    trades = read_csv(upload.getvalue().decode("utf-8-sig"), settings)
                except ValueError as error:
                    st.error(str(error))
                else:
                    set_editor(trades)
                    count = len(trades)
                    st.success(f"Imported {count} {'position' if count == 1 else 'positions'}.")

        config = {
            "Type": st.column_config.SelectboxColumn(options=["Call", "Put", "Stock"],
                                                     default="Call", required=True),
            "Side": st.column_config.SelectboxColumn(options=["Long", "Short"],
                                                     default="Long", required=True),
            "Quantity": st.column_config.NumberColumn(min_value=1, max_value=1_000_000, step=1,
                                                     default=1, required=True, help="Contracts or stock shares."),
            "Strike ($)": st.column_config.NumberColumn(min_value=0.01, max_value=1_000_000,
                                                        format="%.2f"),
            "Expiry": st.column_config.DateColumn(format="YYYY-MM-DD"),
            "Entry / share ($)": st.column_config.NumberColumn(
                min_value=0.0, max_value=1_000_000.0, format="%.2f",
                help="Premium paid or received per underlying share, or the stock entry price.",
            ),
            "Leg IV (%)": st.column_config.NumberColumn(
                min_value=0.0, max_value=300.0, format="%.2f",
                help="Leave blank to use base implied volatility. The same point shock applies to each option.",
            ),
        }
        edited = st.data_editor(st.session_state.editor_seed, num_rows="dynamic", hide_index=True,
                                column_config=config, key=f"positions_{st.session_state.editor_revision}")
        st.caption("Use contracts for options and shares for stock. Leave strike, expiry, and IV blank for stock.")
    return edited


def file_controls(settings: BookSettings, trades: tuple[Trade, ...]) -> None:
    save, export = st.columns([1, 1])
    if save.button("Save portfolio locally", width="stretch"):
        try:
            save_book(storage_path(), settings, trades)
        except (OSError, ValueError) as error:
            st.error(f"Could not save the portfolio. {error}")
        else:
            st.success("Portfolio saved. It will open automatically in a new session.")
            st.session_state.pop("load_error", None)
    export.download_button("Export positions CSV", write_csv(trades), "spy-portfolio.csv",
                           mime="text/csv", width="stretch", on_click="ignore")


def remember_scenario_days() -> None:
    st.session_state.projected_days = st.session_state.scenario_days


def remember_expiry_fixing() -> None:
    st.session_state.custom_fixing = st.session_state.expiry_fixing


def scenario_controls(trades: tuple[Trade, ...] | None,
                      settings: BookSettings) -> tuple[Scenario, float | None]:
    with st.sidebar:
        st.divider()
        st.header("Scenario")
        spot_shock = st.slider("Spot shock (%)", SPOT_SHOCKS[0], SPOT_SHOCKS[-1], 0,
                               key="spot_shock", format="%d%%")
        vol_shock = st.slider("Volatility shock (points)", VOL_SHOCKS[0], VOL_SHOCKS[-1], 0,
                              key="vol_shock")
        if trades is not None:
            latest = max((trade.expiry for trade in trades if trade.expiry), default=settings.as_of)
            st.session_state.max_days = max(365, (latest - settings.as_of).days)
        limit = st.session_state.get("max_days", 365)
        st.session_state.projected_days = min(st.session_state.get("projected_days", 0), limit)
        st.session_state.scenario_days = st.session_state.projected_days
        days = st.slider("Days forward", 0, limit, key="scenario_days", on_change=remember_scenario_days)
        fixed = st.checkbox("Use a separate expiry fixing", key="fixed_expiry",
                            help="One hypothetical fixing applies to every option reaching expiry.")
        fixing = None
        if fixed:
            st.session_state.expiry_fixing = st.session_state.get("custom_fixing", float(settings.spot))
            fixing = st.number_input("Expiry fixing ($)", min_value=0.01, max_value=1_000_000.0,
                                     step=1.0, key="expiry_fixing", on_change=remember_expiry_fixing)
    return Scenario(spot_shock / 100, vol_shock, days), fixing


def money(value: float | None) -> str:
    if value is None:
        return "—"
    if abs(value) < 0.005:
        return "$0.00"
    return f"${value:,.2f}" if value >= 0 else f"−${-value:,.2f}"


def position_label(number: int, trade: Trade) -> str:
    unit = "sh" if trade.kind == "stock" else "ct"
    label = f"{number}. {trade.side.title()} {trade.quantity} {unit} {trade.kind}"
    return label if trade.strike is None else f"{label} · {money(trade.strike)} · {trade.expiry}"


def contribution_table(engine: ScenarioEngine, result: ScenarioResult, trades: tuple[Trade, ...]) -> None:
    rows = [
        [position_label(number, trade), row.base_mark, row.scenario_mark, row.scenario_pnl,
         row.base_entry_pnl, row.scenario_entry_pnl]
        for number, (trade, row) in enumerate(zip(trades, engine.contributions(result), strict=True), 1)
    ]
    basis = engine.portfolio.entry_value
    rows.insert(0, ["Portfolio total", engine.base_value, result.value, result.pnl,
                    None if basis is None else engine.base_value - basis, result.entry_pnl])
    cols = ("Position", "Base mark ($)", "Scenario mark ($)", "Scenario P&L vs. base ($)",
            "Base P&L since entry ($)", "Scenario P&L since entry ($)")
    st.dataframe(pd.DataFrame(rows, columns=cols), hide_index=True, column_config={
        "Position": st.column_config.TextColumn(pinned=True),
        **{heading: st.column_config.NumberColumn(format="dollar") for heading in cols[1:]},
    })


def show_expiry_profile(engine: ScenarioEngine) -> None:
    st.subheader("Expiry risk")
    basis = engine.portfolio.entry_value
    profile = expiry_profile(engine.portfolio, engine.base_value if basis is None else basis)
    if profile is None:
        st.caption("Exact expiry risk requires option legs with a common expiry.")
        return
    source = "all entry prices" if basis is not None else "the base model mark because at least one entry price is blank"
    st.caption(f"Relative to {source}. Evaluated for SPY prices from $0 upward.")
    breakevens = [money(root) for root in profile.breakevens]
    breakevens.extend(f"{money(start)}+" if end is None else f"{money(start)} to {money(end)}"
                      for start, end in profile.flat_breakevens)
    gain, loss, breakeven = st.columns(3)
    gain.metric("Maximum P&L", "Unbounded" if profile.max_pnl is None else money(profile.max_pnl))
    loss.metric("Minimum P&L", "Unbounded loss" if profile.min_pnl is None else money(profile.min_pnl))
    breakeven.markdown("**Breakeven SPY spot**")
    breakeven.write(", ".join(breakevens) if breakevens else "None")


def remember_greek_display() -> None:
    st.session_state.greek_preference = st.session_state.greek_display


def show_greeks(engine: ScenarioEngine, selected: Scenario, fixing: float | None,
                trades: tuple[Trade, ...], scenario_date: date) -> None:
    risk = engine.risk(selected, fixing_spot=fixing)
    if "greek_display" not in st.session_state:
        st.session_state.greek_display = st.session_state.get("greek_preference", "Dollar impacts")
    dollars = st.segmented_control("Greek display", ["Sensitivities", "Dollar impacts"],
                                   key="greek_display", on_change=remember_greek_display) == "Dollar impacts"
    units = DOLLAR_UNITS if dollars else GREEK_UNITS
    headings = [f"{name.title()} ({unit})" for name, unit in zip(GREEK_NAMES, units)]
    rows = []
    for number, (trade, row) in enumerate(zip(trades, risk.positions, strict=True), 1):
        values = row.dollar_greeks if dollars else row.greeks
        days = None if trade.expiry is None else (trade.expiry - scenario_date).days
        status = "Stock" if days is None else f"{days} d" if days > 0 else "Settled"
        rows.append([position_label(number, trade), status,
                     None if row.volatility is None else row.volatility * 100,
                     row.delivered_shares, row.settlement_cash,
                     *(getattr(values, name) for name in GREEK_NAMES)])
    total = risk.dollar_greeks if dollars else risk.greeks
    rows.insert(0, ["Portfolio total", "", None, sum(row.delivered_shares for row in risk.positions),
                    fsum(row.settlement_cash for row in risk.positions),
                    *(getattr(total, name) for name in GREEK_NAMES)])
    columns = ["Position", "Remaining term", "Scenario IV (%)", "Delivered shares",
               "Cash settlement flow ($)", *headings]
    st.dataframe(pd.DataFrame(rows, columns=columns), hide_index=True, column_config={
        "Position": st.column_config.TextColumn(pinned=True),
        "Cash settlement flow ($)": st.column_config.NumberColumn(format="dollar"),
        **{name: st.column_config.NumberColumn(format="%.3f") for name in headings},
    })
    if engine.portfolio.model == "binomial":
        st.caption("Binomial gamma uses one lattice interval on each side of spot. It can vary "
                   "with the step count, especially near expiry or the early-exercise boundary.")
    unavailable = any(pd.isna(getattr(total, name)) for name in GREEK_NAMES)
    if unavailable:
        st.caption("Blank Greeks are unavailable at payoff kinks, at negligible positive volatility, "
                   "or for zero-volatility American options.")
    if any(row.volatility == 0 for row in risk.positions):
        st.caption("At least one live option is priced at the 0% volatility floor.")
    st.subheader("Greeks vs. spot")
    horizon = Scenario(vol_points=selected.vol_points, days_forward=selected.days_forward)
    curves = cached_greeks(engine, horizon, fixing)
    st.plotly_chart(greek_curves(curves, selected.market(engine.base_market).spot, dollars=dollars),
                    config=CONFIG, key="greeks")


def main() -> None:
    st.set_page_config(page_title="SPY Portfolio Risk", layout="wide")
    st.title("SPY Portfolio Risk")
    initialize_book()
    if "load_error" in st.session_state:
        st.warning(st.session_state.load_error)
    settings = market_settings()
    edited = positions_editor(settings)
    try:
        trades = read_editor(edited)
        portfolio = settings.portfolio(trades)
    except ValueError as error:
        scenario_controls(None, settings)
        st.error(str(error))
        return
    selected, fixing = scenario_controls(trades, settings)
    file_controls(settings, trades)
    if not trades:
        st.info("Add a position or load a preset to view portfolio risk.")
        return

    scenario_date = settings.as_of + timedelta(days=int(selected.days_forward))
    engine = ScenarioEngine(portfolio, settings.market)
    result = engine.evaluate(selected, fixing_spot=fixing)
    cards = st.columns(4)
    for card, label, value in zip(
        cards, ("Base portfolio mark", "Scenario portfolio mark", "Scenario P&L vs. base",
                "Scenario P&L since entry"),
        (engine.base_value, result.value, result.pnl, result.entry_pnl), strict=True,
    ):
        card.metric(label, money(value), border=True)
    if result.entry_pnl is None:
        st.caption("Enter a price for every leg to show portfolio P&L since entry.")

    st.markdown(
        f"**{scenario_date} · SPY {money(result.market.spot)} ({selected.spot_shock:+.0%}) · "
        f"IV {selected.vol_points:+g} pts · {MODELS[settings.model]}**"
    )
    if any(trade.expiry is not None and trade.expiry <= scenario_date for trade in trades):
        fixing_label = "each scenario SPY spot" if fixing is None else money(fixing)
        st.caption(f"Expiry fixing uses {fixing_label}. In-the-money options create shares and strike cash. "
                   "Cash earns no interest in this scenario.")
    if settings.model == "binomial":
        st.caption(f"{AMERICAN_STEPS}-step trees include early-exercise value. Early assignment events "
                   "are excluded.")

    pnl_tab, greek_tab = st.tabs(["Scenario P&L", "Greeks"], key="risk_view", on_change="rerun")
    if pnl_tab.open:
        with pnl_tab:
            left, right = st.columns(2, gap="large")
            horizon = Scenario(vol_points=selected.vol_points, days_forward=selected.days_forward)
            with left:
                st.subheader("Today vs. expiry")
                profile = cached_profile(engine, horizon, fixing)
                st.plotly_chart(pnl_curve(profile, result.market.spot, result.pnl),
                                config=CONFIG, key="pnl_curve")
            with right:
                st.subheader("Spot / volatility heatmap")
                grid = cached_heatmap(engine, selected.days_forward, fixing)
                st.plotly_chart(pnl_heatmap(grid, selected, result.pnl), config=CONFIG, key="pnl_heatmap")
                if settings.model == "binomial":
                    spots, vols, _ = grid
                    st.caption(f"Grid steps are {spots[1] - spots[0]}% for spot and "
                               f"{vols[1] - vols[0]} points for IV. The marker uses exact shocks.")
            st.caption("Charts use the base mark as the reference. The expiry curve uses a common terminal SPY spot across expiries.")
            st.subheader("P&L contribution by position")
            contribution_table(engine, result, trades)
            show_expiry_profile(engine)
    if greek_tab.open:
        with greek_tab:
            st.subheader("Scenario Greeks")
            show_greeks(engine, selected, fixing, trades, scenario_date)


if __name__ == "__main__":
    main()
