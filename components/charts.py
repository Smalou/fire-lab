"""Plotly figure factories (presentation only – data comes from core)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components.theme import (AMBER, ASSET_CLASS_COLORS, ASSET_CLASS_ORDER, BLUE, GREEN, GREY, NAVY, NEUTRAL_MID, ORANGE, PINK,
                              RED, RUST, SERIES, SURFACE, TEAL, VIOLET, finalize, hex_to_rgba, style)
from services import catalog

PLN_AXIS = dict(tickformat=",.0f", ticksuffix=" zł")
CHART_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "autoScale2d", "toggleSpikelines"]}


def show_chart(fig: go.Figure, **kwargs):
    """Render a Plotly figure in the viewer's theme (light/dark colour steps) with the shared toolbar config."""
    config = {**CHART_CONFIG, **(kwargs.pop("config", None) or {})}
    if kwargs.get("selection_mode") and "lasso" in kwargs["selection_mode"]:
        config["modeBarButtonsToRemove"] = [b for b in config["modeBarButtonsToRemove"] if b != "lasso2d"]
    return st.plotly_chart(finalize(fig), config=config, **kwargs)


def allocation_donut(assets: list[str], weights, classes: dict[str, str], height: int = 300) -> go.Figure:
    # Slices follow the palette order of asset classes, so neighbouring colours are always a validated pair.
    rank = {c: i for i, c in enumerate(ASSET_CLASS_ORDER)}
    order = sorted(range(len(assets)), key=lambda i: (rank.get(classes.get(assets[i], ""), len(rank)), -float(weights[i])))
    assets = [assets[i] for i in order]
    weights = np.asarray(weights, dtype=float)[order]
    labels = [catalog.short_name(a) for a in assets]
    colors = [ASSET_CLASS_COLORS.get(classes.get(a, ""), GREY) for a in assets]
    fig = go.Figure(go.Pie(labels=labels, values=weights * 100, hole=0.64, sort=False, direction="clockwise",
                           marker=dict(colors=colors, line=dict(width=2, color=SURFACE)),
                           texttemplate="%{percent:.0%}", textposition="inside", insidetextorientation="horizontal",
                           textfont=dict(color="#FEFEFE", size=12),  # off-white: stays white in dark mode (not the surface token)
                           hovertemplate="%{label}<br>%{value:.1f}%<extra></extra>"))
    fig.update_traces(texttemplate=[("%{percent:.0%}" if w >= 0.06 else "") for w in weights])
    style(fig, height, legend_bottom=False, showlegend=True, hovermode="closest")
    fig.update_layout(margin=dict(l=4, r=4, t=8, b=8), legend=dict(yanchor="middle", y=0.5, font=dict(size=12)))
    return fig


def class_allocation(assets: list[str], weights, classes: dict[str, str]) -> pd.Series:
    labels = catalog.asset_class_labels()
    s = pd.Series(np.asarray(weights, dtype=float), index=[labels.get(classes.get(a, ""), "Inne") for a in assets])
    return s.groupby(level=0).sum().sort_values(ascending=False)


def accumulation_chart(table: pd.DataFrame, target: float, fire_age: float | None, nominal: bool = False,
                       fire_target_age: int | None = None, height: int = 380) -> go.Figure:
    col = "wealth_nominal" if nominal else "wealth_real"
    fig = go.Figure()
    if fire_target_age is not None:
        fig.add_vrect(x0=table["age"].min(), x1=fire_target_age, fillcolor=hex_to_rgba(NAVY, 0.04), line_width=0,
                      layer="below", annotation_text="Akumulacja", annotation_position="bottom left",
                      annotation_font=dict(size=11, color=GREY))
    fig.add_trace(go.Scatter(x=table["age"], y=table[col], name="Wartość portfela" + (" (nominalnie)" if nominal else " (realnie)"),
                             line=dict(color=TEAL, width=2.5), fill="tozeroy", fillcolor=hex_to_rgba(TEAL, 0.10),
                             hovertemplate="%{y:,.0f} zł"))
    if not nominal:
        fig.add_hline(y=target, line=dict(color=ORANGE, dash="dash", width=1.5), annotation_text="Cel FIRE",
                      annotation_position="top right", annotation_font=dict(color=ORANGE, size=12))
    if fire_age is not None:
        fig.add_vline(x=fire_age, line=dict(color=ORANGE, width=1, dash="dot"))
    fig.update_xaxes(title="Wiek")
    fig.update_yaxes(title="PLN (ceny stałe)" if not nominal else "PLN (nominalnie)", **PLN_AXIS)
    return style(fig, height)


def fan_chart(ages, pct: np.ndarray, target: float | None = None, fire_age: int | None = None,
              title: str | None = None, height: int = 420, color: str = TEAL) -> go.Figure:
    """pct: array (5, len(ages)) of P5, P25, P50, P75, P95."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ages, y=pct[4], line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=ages, y=pct[0], fill="tonexty", fillcolor=hex_to_rgba(color, 0.12), line=dict(width=0),
                             name="P5–P95", hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=ages, y=pct[3], line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=ages, y=pct[1], fill="tonexty", fillcolor=hex_to_rgba(color, 0.25), line=dict(width=0),
                             name="P25–P75", hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=ages, y=pct[2], line=dict(color=color, width=2.5), name="Mediana (P50)",
                             hovertemplate="Mediana: %{y:,.0f} zł"))
    fig.add_trace(go.Scatter(x=ages, y=pct[0], line=dict(color=RED, width=1, dash="dot"), name="P5",
                             hovertemplate="P5: %{y:,.0f} zł"))
    fig.add_trace(go.Scatter(x=ages, y=pct[4], line=dict(color=GREY, width=1, dash="dot"), name="P95",
                             hovertemplate="P95: %{y:,.0f} zł"))
    if target:
        fig.add_hline(y=target, line=dict(color=ORANGE, dash="dash", width=1.5), annotation_text="Cel FIRE",
                      annotation_position="top right", annotation_font=dict(color=ORANGE, size=12))
    if fire_age:
        fig.add_vline(x=fire_age, line=dict(color=ORANGE, dash="dot", width=1))
    fig.update_xaxes(title="Wiek")
    fig.update_yaxes(title="Majątek realny (PLN, ceny stałe)", **PLN_AXIS)
    return style(fig, height, title=title)


def histogram(values: np.ndarray, title_x: str, color: str = TEAL, nbins: int = 50, money: bool = True,
              vlines: dict[str, float] | None = None, height: int = 320) -> go.Figure:
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    fig = go.Figure(go.Histogram(x=v, nbinsx=nbins, marker=dict(color=color, line=dict(width=1, color=SURFACE)), opacity=0.9,
                                 hovertemplate="%{x}<br>Liczba ścieżek: %{y}<extra></extra>", histnorm=""))
    for name, x in (vlines or {}).items():
        accent = ORANGE if "cel" in name.lower() or "fire" in name.lower() else NAVY
        fig.add_vline(x=x, line=dict(color=accent, dash="dash", width=1.5), annotation_text=name,
                      annotation_font=dict(color=accent, size=12))
    fig.update_xaxes(title=title_x, **(PLN_AXIS if money else {}))
    fig.update_yaxes(title="Liczba ścieżek")
    return style(fig, height, hovermode="closest", bargap=0.04)


def cdf_chart(values: np.ndarray, title_x: str, money: bool = True, color: str = TEAL, height: int = 320,
              marker: float | None = None) -> go.Figure:
    v = np.sort(np.asarray(values, dtype=float)[np.isfinite(values)])
    p = np.arange(1, v.size + 1) / v.size
    fig = go.Figure(go.Scatter(x=v, y=p, line=dict(color=color, width=2.5), name="Dystrybuanta empiryczna",
                               hovertemplate="%{x:,.0f}<br>P(X ≤ x) = %{y:.1%}<extra></extra>"))
    if marker is not None:
        fig.add_vline(x=marker, line=dict(color=ORANGE, dash="dash", width=1.5), annotation_text="Cel FIRE",
                      annotation_font=dict(color=ORANGE, size=12))
    fig.update_xaxes(title=title_x, **(PLN_AXIS if money else {}))
    fig.update_yaxes(title="Prawdopodobieństwo skumulowane", tickformat=".0%")
    return style(fig, height, hovermode="closest")


def heatmap(z: np.ndarray, x_labels, y_labels, title_x: str, title_y: str, fmt: str = ".0%", height: int = 380,
            colorscale=None, zmid=None) -> go.Figure:
    colorscale = colorscale or [[0, RED], [0.5, NEUTRAL_MID], [1, TEAL]]
    text = np.vectorize(lambda v: "—" if not np.isfinite(v) else f"{v:{fmt}}".replace(".", ","))(z)
    fig = go.Figure(go.Heatmap(z=z, x=x_labels, y=y_labels, colorscale=colorscale, zmin=0 if fmt.endswith("%") else None,
                               zmax=1 if fmt.endswith("%") else None, zmid=zmid, text=text, texttemplate="%{text}",
                               hovertemplate=f"{title_x}: %{{x}}<br>{title_y}: %{{y}}<br>Wartość: %{{text}}<extra></extra>",
                               xgap=2, ygap=2, colorbar=dict(tickformat=fmt, thickness=10, outlinewidth=0)))
    fig.update_xaxes(title=title_x, type="category")
    fig.update_yaxes(title=title_y, type="category")
    return style(fig, height, hovermode="closest")


def matrix_heatmap(m: np.ndarray, labels: list[str], fmt: str = ".2f", diverging: bool = True, height: int = 380) -> go.Figure:
    scale = [[0, RED], [0.5, NEUTRAL_MID], [1, TEAL]] if diverging else [[0, NEUTRAL_MID], [1, BLUE]]
    text = np.vectorize(lambda v: f"{v:{fmt}}".replace(".", ","))(m)
    fig = go.Figure(go.Heatmap(z=m, x=labels, y=labels, colorscale=scale, zmid=0 if diverging else None,
                               zmin=-1 if diverging else None, zmax=1 if diverging else None,
                               text=text, texttemplate="%{text}", hovertemplate="%{y} / %{x}: %{text}<extra></extra>",
                               xgap=2, ygap=2, colorbar=dict(thickness=10, outlinewidth=0)))
    fig.update_yaxes(autorange="reversed")
    return style(fig, height, hovermode="closest")


def lines(df: pd.DataFrame, y_title: str, money: bool = False, pct: bool = False, height: int = 360,
          colors: list[str] | None = None) -> go.Figure:
    fig = go.Figure()
    colors = colors or SERIES
    for i, c in enumerate(df.columns):
        fig.add_trace(go.Scatter(x=df.index, y=df[c], name=str(c), line=dict(color=colors[i % len(colors)], width=2),
                                 hovertemplate="%{y:,.2f}" if not pct else "%{y:.2%}"))
    fig.update_yaxes(title=y_title, **(PLN_AXIS if money else {}), **({"tickformat": ".0%"} if pct else {}))
    fig.update_xaxes(tickformat="%m.%Y")
    return style(fig, height)


# Accounts reuse the categorical slots in palette order; the cash buffer is the neutral grey.
ACCOUNT_COLORS = {"Portfel główny": TEAL, "Rachunek maklerski": BLUE, "Metale szlachetne": AMBER, "IKE": VIOLET,
                  "PPK": GREEN, "IKZE": PINK, "OKI": RUST, "PPE": NAVY, "Bufor gotówkowy": GREY}


def wealth_by_account_chart(ages, table: pd.DataFrame, fire_age: int | None = None, access: dict[str, float] | None = None,
                            height: int = 400) -> go.Figure:
    """Stacked after-tax real wealth per account; vertical markers for FIRE and wrapper access ages."""
    fig = go.Figure()
    for i, col in enumerate(table.columns):
        base = col.split(" · ")[0]
        color = ACCOUNT_COLORS.get(base, SERIES[i % len(SERIES)])
        dash_owner = " · Małżonek" in col
        fig.add_trace(go.Scatter(x=ages, y=table[col], name=col, stackgroup="w", mode="lines",
                                 line=dict(width=1, color=SURFACE, dash="dot" if dash_owner else "solid"),
                                 fillcolor=hex_to_rgba(color, 0.45 if dash_owner else 0.85), hovertemplate="%{y:,.0f} zł"))
    if fire_age is not None:
        fig.add_vline(x=fire_age, line=dict(color=ORANGE, width=1.5, dash="dash"), annotation_text="FIRE",
                      annotation_font=dict(color=ORANGE, size=12), annotation_position="top")
    for age in sorted(set((access or {}).values())):
        fig.add_vline(x=age, line=dict(color=GREY, width=1, dash="dot"))
    fig.update_xaxes(title="Wiek")
    fig.update_yaxes(title="PLN po podatkach (ceny stałe)", **PLN_AXIS)
    return style(fig, height)
