"""Plotly figures backed by fully repriced SPY scenarios."""

from dataclasses import replace

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from portfolio import GREEK_NAMES
from scenarios import Scenario, ScenarioEngine

SPOT_SHOCKS = tuple(range(-20, 21))
VOL_SHOCKS = tuple(range(-10, 11))
GREEK_UNITS = ("shares", "shares / $", "$ / 100 vol pts", "$ / year", "$ / 100 rate pts")
DOLLAR_UNITS = ("$ for +1% spot", "$ curvature for 1% spot", "$ for +1 vol pt",
                "$ for 1 day", "$ for +1 rate pt")

PALETTE = ("#047b79", "#a14a15", "#5554ab", "#845180", "#286aa3")
CONFIG = {"displaylogo": False, "scrollZoom": False,
          "modeBarButtonsToRemove": ["lasso2d", "select2d"]}


def _layout(figure: go.Figure, height: int) -> go.Figure:
    return figure.update_layout(
        height=height, margin=dict(l=12, r=18, t=34, b=14),
        font=dict(family="Arial, sans-serif", size=13),
        legend=dict(orientation="h", y=1.04, x=0, yanchor="bottom"),
    )


def _spot_axis(engine: ScenarioEngine) -> list[float]:
    market = engine.base_market
    spots = {Scenario(shock / 100).market(market).spot for shock in SPOT_SHOCKS}
    lower, upper = min(spots), max(spots)
    spots.update(
        leg.strike for leg in engine.portfolio.positions
        if leg.strike is not None and lower <= leg.strike <= upper
    )
    return sorted(spots)


def profile_values(engine: ScenarioEngine, selected: Scenario, fixing_spot: float | None = None):
    spots = _spot_axis(engine)
    profiles = [("Today", Scenario(), PALETTE[0], None)]
    if selected.vol_points or selected.days_forward or fixing_spot is not None:
        profiles.append(("Selected horizon", selected, PALETTE[2], fixing_spot))
    curves = []
    for label, horizon, color, fixing in profiles:
        market = horizon.market(engine.base_market)
        pnl = tuple(engine.portfolio.value(replace(market, spot=spot), elapsed=horizon.elapsed,
                                           vol_shift=horizon.vol_points / 100, fixing_spot=fixing)
                    - engine.base_value for spot in spots)
        curves.append((label, color, pnl))
    has_options = any(leg.kind != "stock" for leg in engine.portfolio.positions)
    expiry = tuple(engine.expiry_pnl(spot) for spot in spots) if has_options else None
    return spots, curves, expiry


def pnl_curve(values, scenario_spot: float, selected_pnl: float) -> go.Figure:
    spots, curves, expiry = values
    figure = go.Figure()
    for label, color, pnl in curves:
        figure.add_scatter(x=spots, y=pnl, name=label, mode="lines", line=dict(color=color, width=3))
    if expiry is not None:
        figure.add_scatter(
            x=spots, y=expiry, name="At expiry",
            mode="lines", line=dict(color=PALETTE[1], dash="dash", width=2),
        )
    figure.add_scatter(
        x=[scenario_spot], y=[selected_pnl], name="Selected scenario", mode="markers",
        marker=dict(color=PALETTE[2], size=10, line=dict(color="white", width=1)),
    )
    figure.add_hline(y=0, line_width=1, line_color="#82908f")
    figure.update_traces(hovertemplate="SPY $%{x:,.2f}<br>P&L $%{y:,.2f}")
    figure.update_xaxes(title_text="SPY spot ($)")
    figure.update_yaxes(title_text="P&L ($)", tickprefix="$", separatethousands=True)
    return _layout(figure, 376)


def heatmap_values(engine: ScenarioEngine, days_forward: float, fixing_spot: float | None = None):
    """Build the part of the heatmap that is invariant to the selected spot and IV sliders."""
    spot_step, vol_step = 1, 1
    if engine.portfolio.model == "binomial":
        elapsed = Scenario(days_forward=days_forward).elapsed
        live_options = sum(
            position.kind != "stock" and position.maturity > elapsed
            for position in engine.portfolio.positions
        )
        if live_options > 100:
            spot_step, vol_step = 10, 10
        elif live_options > 35:
            spot_step, vol_step = 5, 5
        elif live_options > 12:
            spot_step, vol_step = 4, 5
        else:
            spot_step, vol_step = 2, 2
    spots, vols = SPOT_SHOCKS[::spot_step], VOL_SHOCKS[::vol_step]
    values = tuple(
        tuple(engine.evaluate(Scenario(spot / 100, vol, days_forward), fixing_spot=fixing_spot).pnl
              for spot in spots)
        for vol in vols
    )
    return spots, vols, values


def pnl_heatmap(grid, selected: Scenario, selected_pnl: float) -> go.Figure:
    spots, vols, values = grid
    extent = max(abs(value) for row in values for value in row) or 1
    figure = go.Figure(go.Heatmap(
        x=spots, y=vols, z=values, zmin=-extent, zmax=extent,
        colorscale=[[0, "#a32b3c"], [0.5, "#f5f3ed"], [1, "#087a78"]],
        colorbar=dict(title="P&L ($)", tickprefix="$", thickness=13),
        hovertemplate="Spot %{x:+.0f}%<br>Vol %{y:+.0f} pts<br>P&L $%{z:,.2f}<extra></extra>",
    ))
    figure.add_scatter(
        x=[selected.spot_shock * 100], y=[selected.vol_points], mode="markers", showlegend=False,
        text=[f"Selected scenario · P&L ${selected_pnl:,.2f}"],
        hovertemplate="%{text}<extra></extra>",
        marker=dict(symbol="circle", color="#f8fafc", size=11,
                    line=dict(color="#152b38", width=2)),
    )
    figure.update_xaxes(title_text="Spot shock (%)", ticksuffix="%")
    figure.update_yaxes(title_text="Volatility shock (points)")
    return _layout(figure, 376)


def greek_curve_values(engine: ScenarioEngine, selected: Scenario,
                       fixing_spot: float | None = None):
    spots = _spot_axis(engine)
    stressed = selected.market(engine.base_market)
    risks = [
        engine.portfolio.risk(replace(stressed, spot=spot), elapsed=selected.elapsed,
                              vol_shift=selected.vol_points / 100, fixing_spot=fixing_spot)
        for spot in spots
    ]
    return spots, tuple(risk.greeks for risk in risks), tuple(risk.dollar_greeks for risk in risks)


def greek_curves(values, scenario_spot: float, *, dollars: bool) -> go.Figure:
    spots, raw, dollar = values
    sensitivities = dollar if dollars else raw
    units = DOLLAR_UNITS if dollars else GREEK_UNITS
    figure = make_subplots(rows=2, cols=3, subplot_titles=[
        f"{name.title()} · {unit}" for name, unit in zip(GREEK_NAMES, units)
    ], horizontal_spacing=0.085, vertical_spacing=0.23)
    for index, (name, color) in enumerate(zip(GREEK_NAMES, PALETTE)):
        row, column = divmod(index, 3)
        figure.add_trace(go.Scatter(
            x=spots, y=[getattr(greeks, name) for greeks in sensitivities],
            name=name.title(), mode="lines", line=dict(color=color, width=2.5),
            hovertemplate="SPY $%{x:,.2f}<br>%{y:,.3f}", showlegend=False,
        ), row=row + 1, col=column + 1)
        figure.add_vline(x=scenario_spot, line_dash="dot", line_color="#82908f",
                         row=row + 1, col=column + 1)
        figure.update_xaxes(title_text="SPY spot ($)", row=row + 1, col=column + 1)
    return _layout(figure, 470)
