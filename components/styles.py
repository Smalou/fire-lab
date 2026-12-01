"""Small global CSS layer for what the Streamlit theme (config.toml) cannot express.

Kept deliberately minimal and keyed on stable ``data-testid`` hooks; colours come from the theme's CSS variables
wherever possible, so light and dark mode stay in sync with config.toml.
"""

from __future__ import annotations

import streamlit as st

_CSS = """
<style>
/* Typography: tighter display headings, tabular figures where numbers align */
h1, h2, h3 { letter-spacing: -0.015em; }
h1 { line-height: 1.15 !important; }
[data-testid="stCaptionContainer"] { line-height: 1.5; }
[data-testid="stDataFrame"], [data-testid="stTable"] { font-variant-numeric: tabular-nums; }

/* Cards: bordered containers and KPI tiles get a soft lift instead of a heavier border */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
[data-testid="stMetric"] {
  box-shadow: 0 1px 2px rgba(11, 37, 69, 0.04), 0 1px 1px rgba(11, 37, 69, 0.03);
}
[data-testid="stMetricLabel"] p { font-size: 0.85rem; opacity: 0.8; }
[data-testid="stMetricValue"] { letter-spacing: -0.01em; }

/* Main column: comfortable reading width on very wide screens */
[data-testid="stMainBlockContainer"] { max-width: 1320px; }

/* Tabs: a little more air between the tab bar and its content */
[data-baseweb="tab-panel"] { padding-top: 0.75rem; }
</style>
"""


def inject_css() -> None:
    st.html(_CSS)
