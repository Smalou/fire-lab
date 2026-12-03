"""Design tokens shared by the Streamlit theme (config.toml) and Plotly charts.

Chart colours follow a fixed role system:

* ``SERIES`` – categorical palette, assigned in this fixed order (never cycled past the end). The order is part of the
  colour-vision-deficiency safety: adjacent slots were validated (OKLab ΔE, protan/deutan/tritan) on the light surface,
  and ``SERIES_DARK`` holds the same hues re-stepped for the dark surface and validated there.
* ``ORANGE`` – the FIRE goal only, ``RED`` – losses, risk and depletion only, ``GREY`` – neutral reference series.
* ``NAVY`` – "ink": the user's own portfolio and reference marks; it becomes a light ink in dark mode.

Charts are written once with the light colours. ``finalize`` (called by ``components.charts.show_chart``) swaps every
light token for its dark counterpart when the viewer uses the dark theme, so dark mode is selected, not inverted.
"""

from __future__ import annotations

import re

import plotly.graph_objects as go

# ----------------------------------------------------------------------------- palette (light)
TEAL = "#0E9F9A"
BLUE = "#2F6FDB"
AMBER = "#D9A21B"
VIOLET = "#7B5CD6"
GREEN = "#3E8E41"
PINK = "#E0739F"
RUST = "#A8632E"
SERIES = [TEAL, BLUE, AMBER, VIOLET, GREEN, PINK, RUST]

NAVY = "#0B2545"  # ink
ORANGE = "#F28C28"  # FIRE goal accents only
RED = "#D64545"  # losses, errors and risk only
GREY = "#8A94A6"
TEAL_LIGHT = "#7FD1CC"

INK = "#0B2545"
INK_SECONDARY = "#5C6B80"
GRID_COLOR = "#E9EDF2"
AXIS_COLOR = "#C9D1DB"
NEUTRAL_MID = "#EEF1F4"  # diverging midpoint ("nothing")
SURFACE = "#FFFFFF"
GRID = GRID_COLOR  # backwards-compatible alias

# ----------------------------------------------------------------------------- palette (dark), same roles
SERIES_DARK = ["#1BAFA3", "#4A86EC", "#C98F12", "#9C86F2", "#45A852", "#E5679C", "#C2733A"]
DARK = {
    **dict(zip(SERIES, SERIES_DARK)),
    NAVY: "#D5DEEA",
    ORANGE: "#FFA94D",
    RED: "#FF6B6B",
    GREY: "#7D8BA1",
    TEAL_LIGHT: "#2E7F7A",
    INK_SECONDARY: "#9AA8BC",
    GRID_COLOR: "#202D42",
    AXIS_COLOR: "#33425A",
    NEUTRAL_MID: "#2A3447",
    SURFACE: "#0F1724",
}

ASSET_CLASS_COLORS = {
    "global_equity": TEAL,
    "us_equity": BLUE,
    "gold": AMBER,
    "europe_equity": VIOLET,
    "bonds": GREEN,
    "em_equity": PINK,
    "pl_equity": RUST,
    "cash": GREY,
}
# Slice order in allocation charts = palette order, so neighbouring slices are always a validated pair.
ASSET_CLASS_ORDER = list(ASSET_CLASS_COLORS)

ICONS = {
    "home": ":material/space_dashboard:",
    "wizard": ":material/auto_fix_high:",
    "planner": ":material/flag:",
    "household": ":material/account_balance:",
    "portfolio": ":material/donut_large:",
    "strategy": ":material/science:",
    "risk": ":material/ssid_chart:",
    "post_fire": ":material/beach_access:",
    "scenarios": ":material/compare_arrows:",
    "methodology": ":material/menu_book:",
    "code": ":material/code:",
    "profile": ":material/account_circle:",
    "save": ":material/save:",
    "run": ":material/play_arrow:",
    "download": ":material/download:",
    "upload": ":material/upload_file:",
    "settings": ":material/tune:",
    "refresh": ":material/refresh:",
    "warning": ":material/warning:",
    "info": ":material/info:",
    "apply": ":material/done_all:",
    "add": ":material/add:",
    "copy": ":material/content_copy:",
    "edit": ":material/edit:",
    "delete": ":material/delete:",
    "data": ":material/database:",
    "celebrate": ":material/celebration:",
}

def series_color(i: int) -> str:
    """Categorical colour for the i-th series: palette slots in order, then ink, then neutral grey (never cycled)."""
    return SERIES[i] if i < len(SERIES) else (NAVY if i == len(SERIES) else GREY)


FONT_FAMILY = "Inter, -apple-system, 'Segoe UI', sans-serif"


def style(fig: go.Figure, height: int = 380, legend_bottom: bool = True, **layout) -> go.Figure:
    """Consistent chart chrome: Polish number format, recessive hairline grid, legend above the plot, quiet tooltips.

    ``legend_bottom`` is kept for compatibility: True = horizontal legend (placed above the plot), False = Plotly's
    default vertical legend on the right. Colours of traces are set explicitly by callers.
    """
    title = layout.get("title")
    legend = None
    if legend_bottom:
        legend = (dict(orientation="h", yanchor="top", y=-0.18, x=0, title=None) if title else
                  dict(orientation="h", yanchor="bottom", y=1.01, x=0, xanchor="left", title=None))
    fig.update_layout(
        height=height,
        margin=dict(l=4, r=12, t=48 if title else 28, b=12),
        separators=", ",  # decimal comma, space as thousands separator
        hovermode=layout.pop("hovermode", "x unified"),
        font=dict(family=FONT_FAMILY, size=12.5, color=INK_SECONDARY),
        title_font=dict(size=14, color=INK),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=legend,
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=AXIS_COLOR, font=dict(family=FONT_FAMILY, size=12.5, color=INK)),
        **layout,
    )
    fig.update_xaxes(gridcolor=GRID_COLOR, zeroline=False, linecolor=AXIS_COLOR, showline=True, ticks="",
                     title_font=dict(size=12), title_standoff=14, automargin=True)
    fig.update_yaxes(gridcolor=GRID_COLOR, zeroline=False, showline=False, ticks="", title_font=dict(size=12),
                     automargin=True)
    return fig


def hex_to_rgba(color: str, alpha: float) -> str:
    c = color.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


# ----------------------------------------------------------------------------- dark mode
def is_dark() -> bool:
    """True when the viewer's active Streamlit theme is dark (outside a script run: light)."""
    try:
        import streamlit as st

        return getattr(st.context.theme, "type", None) == "dark"
    except Exception:  # noqa: BLE001 – bare mode, tests
        return False


def _rgb(hex_color: str) -> tuple[int, int, int]:
    c = hex_color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


_HEX_DARK = {k.upper(): v for k, v in DARK.items()}
_RGB_DARK = {_rgb(k): _rgb(v) for k, v in DARK.items()}
_RGBA = re.compile(r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)$")
_NAMED = {"white": SURFACE}


def dark_color(value: str) -> str:
    """Dark-theme counterpart of a light token (hex, rgb/rgba or 'white'); other values pass through."""
    v = _NAMED.get(value.strip().lower(), value) if isinstance(value, str) else value
    if not isinstance(v, str):
        return value
    if v.startswith("#") and len(v) == 7:
        return _HEX_DARK.get(v.upper(), v)
    m = _RGBA.match(v)
    if m:
        rgb = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if rgb == (255, 255, 255):
            rgb = _rgb(DARK[SURFACE])
        new = _RGB_DARK.get(rgb)
        if new is None and rgb != _rgb(DARK[SURFACE]):
            return v
        new = new or rgb
        a = m.group(4)
        return f"rgba({new[0]},{new[1]},{new[2]},{a})" if a is not None else f"rgb({new[0]},{new[1]},{new[2]})"
    return v


_COLOR_KEYS = {"color", "fillcolor", "bgcolor", "bordercolor", "gridcolor", "linecolor", "colors", "colorscale",
               "zerolinecolor", "activecolor", "outlinecolor", "tickcolor", "plot_bgcolor", "paper_bgcolor"}


def _remap(node, key: str | None = None):
    if isinstance(node, dict):
        return {k: _remap(v, k) for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        if key in _COLOR_KEYS or (node and isinstance(node[0], (dict, list, tuple))):
            return [_remap(v, key) for v in node]
        return node
    if isinstance(node, str) and key in _COLOR_KEYS:
        return dark_color(node)
    return node


def finalize(fig: go.Figure, dark: bool | None = None) -> go.Figure:
    """Return the figure in the viewer's theme (dark: every light colour token replaced by its dark step)."""
    if not (is_dark() if dark is None else dark):
        return fig
    return go.Figure(_remap(fig.to_plotly_json()))
