"""SVG illustrations: numbers in the pictures follow the model, markup is well-formed."""

import math
import xml.etree.ElementTree as ET

import pytest

from components import illustrations as il
from core.models import FireMode


def _parse(svg: str) -> ET.Element:
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and root.get("role") == "img" and root.get("aria-label")
    return root


def test_years_to_fire_matches_closed_form():
    # 50% savings rate, 5% real, 4% SWR -> the well-known ~17 years
    assert il.years_to_fire(0.5) == pytest.approx(16.6, abs=0.1)
    assert il.years_to_fire(0.1) > 40
    assert il.years_to_fire(0.0) == math.inf and il.years_to_fire(1.0) == 0.0
    # zero return: simply the number of years of savings needed
    assert il.years_to_fire(0.5, real_return=0.0) == pytest.approx(25.0)
    rates = [i / 100 for i in range(5, 95, 5)]
    years = [il.years_to_fire(r) for r in rates]
    assert all(a > b for a, b in zip(years, years[1:]))


def test_snowball_points_are_annuity_values():
    pts = il.snowball_points(1_000.0, 0.0, (10,))
    assert pts == [(10, 120_000.0, 120_000.0)]
    n, paid, value = il.snowball_points(1_000.0, 0.05, (30,))[0]
    rm = 1.05 ** (1 / 12) - 1
    assert value == pytest.approx(1_000 * ((1 + rm) ** 360 - 1) / rm) and value > paid


def test_relative_capital_uses_methodology_formulas():
    assert il.relative_capital(FireMode.TRADITIONAL) == 1.0
    assert il.relative_capital(FireMode.COAST) == 1.0
    assert il.relative_capital(FireMode.LEAN) == 0.75
    assert il.relative_capital(FireMode.FAT, swr=0.04) == pytest.approx(1.3 * 1.08)
    assert il.relative_capital(FireMode.BARISTA, monthly_spend=6_000, barista_income=3_000) == pytest.approx(0.5)
    assert il.relative_capital(FireMode.BARISTA, monthly_spend=2_000, barista_income=3_000) == 0.0


@pytest.mark.parametrize("svg", [
    il.life_journey(),
    il.life_journey(32, 47.3, 95, 0.18),
    il.life_journey(60, 61, 62, 2.5, fire_label="cel"),
    il.snowball(),
    il.snowball(250.0, 0.0),
    il.rule_of_thumb(),
    il.rule_of_thumb(8_000, 0.025),
    il.savings_rate_curve(),
    il.savings_rate_curve(0.27),
    il.savings_rate_curve(0.99),
    il.fire_types(),
    il.fire_types("barista", monthly_spend=1_000),
])
def test_illustrations_are_valid_svg_and_theme_neutral(svg):
    root = _parse(svg)
    # neutral ink follows the theme; no hard-coded page background
    assert "currentColor" in svg
    assert "#0B2545" not in svg and "#0E1726" not in svg
    assert len(list(root.iter())) > 10


def test_rule_of_thumb_shows_target_capital():
    svg = il.rule_of_thumb(6_000, 0.04)
    assert "1,80 mln zł" in svg and "× 25" in svg
    assert svg.count('rx="5"') == 25  # one square per year of spending


def test_unique_clip_ids_when_drawn_twice():
    a, b = il.life_journey(), il.life_journey()
    ids_a = {e.get("id") for e in _parse(a).iter() if e.get("id")}
    ids_b = {e.get("id") for e in _parse(b).iter() if e.get("id")}
    assert ids_a and not ids_a & ids_b
