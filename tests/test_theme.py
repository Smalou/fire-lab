import numpy as np
import plotly.graph_objects as go

from components.charts import allocation_donut, fan_chart
from components.theme import DARK, ORANGE, SERIES, SERIES_DARK, SURFACE, TEAL, dark_color, finalize, hex_to_rgba, series_color


def test_dark_color_maps_tokens_and_keeps_alpha():
    assert dark_color(TEAL) == SERIES_DARK[0]
    assert dark_color(TEAL.lower()) == SERIES_DARK[0]
    r, g, b = (int(SERIES_DARK[0][i:i + 2], 16) for i in (1, 3, 5))
    assert dark_color(hex_to_rgba(TEAL, 0.25)) == f"rgba({r},{g},{b},0.25)"
    assert dark_color("white") == DARK[SURFACE]
    assert dark_color("#123456") == "#123456"  # unknown colours pass through
    assert dark_color("Viridis") == "Viridis"


def test_finalize_light_is_identity_and_dark_recolours_everything():
    ages = np.arange(30, 40)
    pct = np.vstack([ages * k for k in (1, 2, 3, 4, 5)]).astype(float)
    fig = fan_chart(ages, pct, target=200.0, fire_age=35)
    assert finalize(fig, dark=False) is fig
    dark = finalize(fig, dark=True)
    assert dark.data[4].line.color == SERIES_DARK[0]
    assert all(s.line.color == DARK[ORANGE] for s in dark.layout.shapes if s.line.color)
    assert dark.to_plotly_json()["data"][4]["y"] == fig.to_plotly_json()["data"][4]["y"]  # data untouched


def test_series_color_never_cycles():
    colours = [series_color(i) for i in range(len(SERIES) + 3)]
    assert colours[:len(SERIES)] == SERIES
    assert len(set(colours[:len(SERIES) + 1])) == len(SERIES) + 1


def test_donut_orders_slices_by_asset_class_palette():
    assets = ["B", "G", "X"]
    classes = {"B": "bonds", "G": "global_equity", "X": "gold"}
    fig = allocation_donut(assets, [0.5, 0.3, 0.2], classes)
    assert list(fig.data[0].marker.colors) == [SERIES[0], SERIES[2], SERIES[4]]
    assert np.isclose(sum(fig.data[0].values), 100)
