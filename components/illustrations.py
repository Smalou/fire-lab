"""Hand-made SVG illustrations that explain the idea of FIRE.

Every drawing is plain inline SVG built in code (no external or licensed assets). Neutral parts use
``currentColor`` so they follow the Streamlit theme's text colour; accents use the app's teal / blue / orange,
which read well on both the light and the dark background. Numbers shown in the drawings are computed from the
stated assumptions, never hard-coded, so the pictures stay consistent with the model.
"""

from __future__ import annotations

import itertools
import math
from html import escape

import streamlit as st

from components.formatting import fmt_money, fmt_num, fmt_pct, years_pl
from core.models import FireMode

TEAL = "#14A89E"
BLUE = "#5B8DD6"
ORANGE = "#F28C28"
INK = "currentColor"

_ids = itertools.count()


# --------------------------------------------------------------------------- primitives


def _uid(prefix: str) -> str:
    return f"fl-{prefix}-{next(_ids)}"


def _svg(width: int, height: int, body: str, label: str, max_width: int = 720) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="{escape(label)}" style="display:block;max-width:{max_width}px;margin:0 auto;'
        f'font-family:inherit;color:inherit;overflow:visible">'
        f"<title>{escape(label)}</title>{body}</svg>"
    )


def _t(x: float, y: float, text: str, size: float = 14, anchor: str = "middle", weight: int = 400,
       fill: str = INK, opacity: float = 1.0) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" '
            f'fill="{fill}" fill-opacity="{opacity}">{escape(text)}</text>')


def _arrow(x1: float, y1: float, x2: float, y2: float, color: str, width: float = 2.0, head: float = 6.0,
           dash: str | None = None) -> str:
    ang = math.atan2(y2 - y1, x2 - x1)
    a1, a2 = ang + math.radians(150), ang - math.radians(150)
    hx1, hy1 = x2 + head * math.cos(a1), y2 + head * math.sin(a1)
    hx2, hy2 = x2 + head * math.cos(a2), y2 + head * math.sin(a2)
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}" '
            f'stroke-linecap="round"{d}/>'
            f'<path d="M{hx1:.1f},{hy1:.1f} L{x2:.1f},{y2:.1f} L{hx2:.1f},{hy2:.1f}" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>')


def _short(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _pct(x: float) -> str:
    """Percentage without a trailing ',0' (4% rather than 4,0%, but 3,5% stays)."""
    return fmt_pct(x, 1).replace(",0%", "%")


def show(svg: str) -> None:
    """Render an illustration inline in the page's DOM, so ``currentColor`` follows the theme's text colour.

    ``st.html`` sanitises SVG away, while markdown keeps raw HTML; the SVG is a single line, so markdown leaves it intact.
    """
    st.markdown(f'<div class="fire-lab-illustration" style="width:100%">{svg}</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- model helpers (pure, tested)


def years_to_fire(savings_rate: float, real_return: float = 0.05, swr: float = 0.04) -> float:
    """Years of saving (from zero) until the portfolio covers spending: the classic savings-rate relation.

    Spending is the part of income not saved, ``(1 - s)``, and stays the same after FIRE; savings are invested
    at the end of each year at ``real_return``. Target capital = spending / SWR.
    """
    s = savings_rate
    if s <= 0:
        return math.inf
    if s >= 1:
        return 0.0
    multiple = (1 - s) / (s * swr)  # target capital in units of yearly savings
    if real_return == 0:
        return multiple
    return math.log(1 + multiple * real_return) / math.log(1 + real_return)


def snowball_points(monthly: float = 1_000.0, real_return: float = 0.05,
                    years: tuple[int, ...] = (10, 20, 30, 40)) -> list[tuple[int, float, float]]:
    """(years, total contributed, portfolio value) for a fixed monthly contribution, end-of-month."""
    rm = (1 + real_return) ** (1 / 12) - 1
    out = []
    for n in years:
        months = 12 * n
        value = monthly * months if rm == 0 else monthly * ((1 + rm) ** months - 1) / rm
        out.append((n, monthly * months, value))
    return out


def relative_capital(mode: FireMode, swr: float = 0.04, monthly_spend: float = 6_000.0, barista_income: float = 3_000.0,
                     lean_share: float = 0.75, fat_extra: float = 0.30, fat_buffer_years: float = 2.0) -> float:
    """Target capital of a FIRE variant relative to Traditional FIRE (same formulas as core.fire / Metodologia)."""
    if mode == FireMode.LEAN:
        return lean_share
    if mode == FireMode.FAT:
        return (1 + fat_extra) * (1 + fat_buffer_years * swr)
    if mode == FireMode.BARISTA:
        return max(monthly_spend - barista_income, 0.0) / monthly_spend if monthly_spend > 0 else 0.0
    return 1.0  # Traditional, and Coast (same final target, contributions simply stop earlier)


# --------------------------------------------------------------------------- 1. life journey


def life_journey(age: float | None = None, fire_age: float | None = None, horizon: float | None = None,
                 progress: float | None = None, fire_label: str = "FIRE") -> str:
    """Life axis: save and invest -> FIRE point -> live off the portfolio.

    Without arguments it is a generic picture; with ages it is drawn to scale for the user's plan.
    """
    W, H = 640, 230
    x0, x1, axis = 40, 600, 172
    personal = None not in (age, fire_age, horizon) and horizon > age
    if personal:
        frac = (fire_age - age) / (horizon - age)
        fx = x0 + min(max(frac, 0.0), 1.0) * (x1 - x0)
    else:
        fx = x0 + 0.48 * (x1 - x0)
    fx = min(max(fx, 150.0), 520.0)  # keep both phases readable; the age labels carry the exact numbers
    top = 58
    curve = (f"M{x0},{axis - 8} C{x0 + 0.55 * (fx - x0):.1f},{axis - 10} {fx - 0.28 * (fx - x0):.1f},{top + 14} "
             f"{fx:.1f},{top} C{fx + 0.35 * (x1 - fx):.1f},{top - 6} {x1 - 0.30 * (x1 - fx):.1f},{top + 16} {x1},{top + 28}")
    area = curve + f" L{x1},{axis} L{x0},{axis} Z"
    c_acc, c_dec = _uid("acc"), _uid("dec")
    body = [
        f'<defs><clipPath id="{c_acc}"><rect x="0" y="0" width="{fx:.1f}" height="{H}"/></clipPath>'
        f'<clipPath id="{c_dec}"><rect x="{fx:.1f}" y="0" width="{W}" height="{H}"/></clipPath></defs>',
        f'<path d="{area}" fill="{TEAL}" fill-opacity="0.22" clip-path="url(#{c_acc})"/>',
        f'<path d="{area}" fill="{ORANGE}" fill-opacity="0.16" clip-path="url(#{c_dec})"/>',
        f'<path d="{curve}" fill="none" stroke="{TEAL}" stroke-width="3" clip-path="url(#{c_acc})"/>',
        f'<path d="{curve}" fill="none" stroke="{ORANGE}" stroke-width="3" clip-path="url(#{c_dec})"/>',
        f'<line x1="{x0}" y1="{axis}" x2="{x1 + 12}" y2="{axis}" stroke="{INK}" stroke-opacity="0.55" stroke-width="1.5"/>',
    ]
    # contributions flow in, withdrawals flow out
    for i in range(3):
        ax = x0 + (fx - x0) * (0.52 + 0.15 * i)
        body.append(_arrow(ax, axis - 4, ax, axis - 22 - 8 * i, TEAL, 2.2, 5))
    for i in range(3):
        ax = fx + (x1 - fx) * (0.25 + 0.25 * i)
        body.append(_arrow(ax, top + 30, ax, axis - 6, ORANGE, 2.0, 5, dash="4 4"))
    acc_label = "wpłaty + procent składany" if fx - x0 > 200 else "wpłaty i zyski"
    body.append(_t(x0, top + 6, acc_label, 13.5, "start", fill=TEAL, weight=600))
    body.append(_t(fx + (x1 - fx) * 0.5, top - 14, "wypłaty na życie", 13.5, fill=ORANGE, weight=600))
    # FIRE flag
    body.append(f'<line x1="{fx:.1f}" y1="{axis}" x2="{fx:.1f}" y2="18" stroke="{INK}" stroke-width="2" stroke-opacity="0.8"/>')
    body.append(f'<path d="M{fx:.1f},18 L{fx + 50:.1f},27 L{fx:.1f},38 Z" fill="{ORANGE}"/>')
    body.append(_t(fx + 18, 32, fire_label if len(fire_label) <= 5 else "FIRE", 11, weight=700, fill="#FFFFFF"))
    # start marker
    body.append(f'<circle cx="{x0}" cy="{axis - 8}" r="6" fill="{TEAL}" stroke="{INK}" stroke-opacity="0.15" stroke-width="6"/>')
    # ages / ticks
    if personal:
        labels = [(x0, f"dziś · {fmt_num(age)} l.", "start"), (fx, f"{fire_label} · {fmt_num(fire_age, 0)} l.", "middle"),
                  (x1, f"{fmt_num(horizon)} l.", "end")]
    else:
        labels = [(x0, "dziś", "start"), (fx, "niezależność finansowa", "middle"), (x1, "koniec planu", "end")]
    for x, text, anchor in labels:
        body.append(f'<line x1="{x:.1f}" y1="{axis - 4}" x2="{x:.1f}" y2="{axis + 4}" stroke="{INK}" stroke-opacity="0.55"/>')
        body.append(_t(x, axis + 21, text, 14, anchor=anchor, weight=600 if x == fx else 400))
    body.append(_t((x0 + fx) / 2, axis + 44, "Pracujesz, odkładasz i inwestujesz", 14, opacity=0.75))
    body.append(_t((fx + x1) / 2, axis + 44, "Praca staje się wyborem", 14, opacity=0.75))
    if progress is not None:
        body.append(_t(x0, top + 24, f"masz już {fmt_pct(min(progress, 9.99), 0)} celu", 13.5, "start", weight=600))
    label = ("Oś życia w planie FIRE: najpierw oszczędzasz i inwestujesz, w punkcie FIRE kapitał pokrywa wydatki, "
             "potem żyjesz z wypłat z portfela.")
    return _svg(W, H + 24, "".join(body), label)


# --------------------------------------------------------------------------- 2. snowball


def snowball(monthly: float = 1_000.0, real_return: float = 0.05) -> str:
    """Compound interest as a snowball: ball area = portfolio value, inner core = what you paid in."""
    W, H = 640, 260
    pts = snowball_points(monthly, real_return)
    vmax = pts[-1][2]
    rmax = 64.0
    xs = [92, 222, 372, 548]

    def ground(x: float) -> float:
        return 118 + (x - 20) * (100 / 600)

    body = [
        f'<path d="M20,{ground(20):.1f} L620,{ground(620):.1f} L620,{H} L20,{H} Z" fill="{INK}" fill-opacity="0.05"/>',
        f'<line x1="20" y1="{ground(20):.1f}" x2="620" y2="{ground(620):.1f}" stroke="{INK}" stroke-opacity="0.35" stroke-width="1.5"/>',
        f'<rect x="20" y="8" width="14" height="14" rx="7" fill="{BLUE}"/>', _t(40, 20, "Twoje wpłaty", 14, "start"),
        f'<rect x="150" y="8" width="14" height="14" rx="7" fill="{TEAL}"/>', _t(170, 20, "zysk z procentu składanego", 14, "start"),
    ]
    prev = None
    for (n, paid, value), x in zip(pts, xs):
        r = rmax * math.sqrt(value / vmax)
        ri = r * math.sqrt(paid / value)
        cy = ground(x) - r
        if prev:
            px, py, pr = prev
            body.append(f'<path d="M{px + pr + 6:.1f},{py + pr * 0.55:.1f} Q{(px + x) / 2:.1f},{min(py, cy) - 4:.1f} '
                        f'{x - r - 8:.1f},{cy + r * 0.2:.1f}" fill="none" stroke="{INK}" stroke-opacity="0.3" '
                        f'stroke-width="1.5" stroke-dasharray="3 5"/>')
        body.append(f'<circle cx="{x}" cy="{cy:.1f}" r="{r:.1f}" fill="{TEAL}"/>')
        body.append(f'<circle cx="{x}" cy="{cy + (r - ri) * 0.35:.1f}" r="{ri:.1f}" fill="{BLUE}"/>')
        body.append(f'<path d="M{x - r * 0.55:.1f},{cy - r * 0.45:.1f} A{r * 0.7:.1f},{r * 0.7:.1f} 0 0 1 {x + r * 0.1:.1f},'
                    f'{cy - r * 0.72:.1f}" fill="none" stroke="#FFFFFF" stroke-opacity="0.55" stroke-width="2.5" stroke-linecap="round"/>')
        ty = cy - r - 42
        body.append(_t(x, ty, years_pl(n), 14.5, weight=700))
        body.append(_t(x, ty + 17, fmt_money(value, compact=True), 14))
        body.append(_t(x, ty + 33, f"zysk {fmt_pct(1 - paid / value, 0)}", 13.5, fill=TEAL, weight=600))
        prev = (x, cy, r)
    label = (f"Kula śnieżna procentu składanego: przy {fmt_money(monthly)} miesięcznie i {fmt_pct(real_return, 0)} realnie "
             f"rocznie po {pts[-1][0]} latach zyski stanowią {fmt_pct(1 - pts[-1][1] / pts[-1][2], 0)} portfela.")
    return _svg(W, H, "".join(body), label)


# --------------------------------------------------------------------------- 3. the 4% rule


def rule_of_thumb(monthly_spend: float = 6_000.0, swr: float = 0.04) -> str:
    """Capital = yearly spending / SWR, drawn as a grid of 'years of spending' squares."""
    annual = 12 * monthly_spend
    capital = annual / swr
    multiple = 1 / swr
    n = max(1, round(multiple))
    cols = 5 if n <= 30 else 8
    rows = math.ceil(n / cols)
    size, gap = 24, 6
    gx, gy = 196, 30
    grid_h = rows * (size + gap) - gap
    W, H = 640, max(200, gy + grid_h + 44)
    body = [
        f'<rect x="34" y="{gy + grid_h / 2 - 34:.1f}" width="68" height="68" rx="10" fill="{BLUE}" fill-opacity="0.9"/>',
        _t(68, gy + grid_h / 2 + 6, fmt_money(annual, compact=True), 12.5, weight=700, fill="#FFFFFF"),
        _t(68, gy + grid_h / 2 + 54, "wydatki", 14, opacity=0.8),
        _t(68, gy + grid_h / 2 + 71, "przez 1 rok", 14, opacity=0.8),
        _t(148, gy + grid_h / 2 + 8, f"× {fmt_num(multiple, 0 if abs(multiple - n) < 0.05 else 1)}", 22, weight=700),
    ]
    for i in range(n):
        r, c = divmod(i, cols)
        x, y = gx + c * (size + gap), gy + r * (size + gap)
        last = i == n - 1
        body.append(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="5" fill="{ORANGE if last else TEAL}" '
                    f'fill-opacity="{1 if last else 0.85}"/>')
    tx = gx + cols * (size + gap) + 30
    lines = [("Co roku wypłacasz ok. " + _pct(swr) + ",", 1.0, INK), ("czyli jeden pomarańczowy „kwadrat”", 1.0, ORANGE),
             (f"– {fmt_money(annual, compact=True)} (+ inflacja).", 1.0, INK), ("Zyski z reszty portfela", 0.75, INK),
             ("odbudowują to, co wypłacasz.", 0.75, INK)]
    body += [_t(tx, gy + 12, "Kapitał FIRE", 14, "start", opacity=0.8),
             _t(tx, gy + 42, fmt_money(capital, compact=True), 26, "start", weight=700, fill=TEAL)]
    for i, (ln, op, color) in enumerate(lines):
        body.append(_t(tx, gy + 72 + 19 * i + (6 if i >= 3 else 0), ln, 14, "start", opacity=op, fill=color,
                       weight=600 if color == ORANGE else 400))
    body.append(_t(gx + (cols * (size + gap) - gap) / 2, gy + grid_h + 26, "1 kwadrat = 1 rok wydatków", 13, opacity=0.7))
    label = (f"Reguła {_pct(swr)}: kapitał FIRE to roczne wydatki razy {_short(multiple)}, "
             f"np. {fmt_money(annual)} rocznie daje {fmt_money(capital)}.")
    return _svg(W, H, "".join(body), label)


# --------------------------------------------------------------------------- 4. savings rate


def savings_rate_curve(highlight: float | None = None, real_return: float = 0.05, swr: float = 0.04) -> str:
    """Years to FIRE (starting from zero) as a function of the savings rate."""
    W, H = 640, 270
    px0, px1, py0, py1 = 64, 612, 28, 214  # plot box
    s_min, s_max, y_max = 0.07, 0.85, 60.0

    def X(s: float) -> float:
        return px0 + (s - s_min) / (s_max - s_min) * (px1 - px0)

    def Y(y: float) -> float:
        return py1 - min(y, y_max) / y_max * (py1 - py0)

    body = []
    for yv in range(0, 61, 10):
        body.append(f'<line x1="{px0}" y1="{Y(yv):.1f}" x2="{px1}" y2="{Y(yv):.1f}" stroke="{INK}" '
                    f'stroke-opacity="{0.35 if yv == 0 else 0.12}"/>')
        body.append(_t(px0 - 10, Y(yv) + 5, str(yv), 14, "end", opacity=0.7))
    for sv in range(10, 81, 10):
        body.append(_t(X(sv / 100), py1 + 22, f"{sv}%", 14, opacity=0.7))
    body.append(_t(px0 - 10, py0 - 12, "lat do FIRE", 14, "start", opacity=0.8, weight=600))
    body.append(_t((px0 + px1) / 2, py1 + 44, "Jaką część dochodu odkładasz i inwestujesz", 14, opacity=0.8, weight=600))
    pts = []
    s = s_min
    while s <= s_max + 1e-9:
        pts.append((X(s), Y(years_to_fire(s, real_return, swr))))
        s += 0.01
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    body.append(f'<polygon points="{px0},{py1} {line} {px1},{py1}" fill="{TEAL}" fill-opacity="0.12"/>')
    body.append(f'<polyline points="{line}" fill="none" stroke="{TEAL}" stroke-width="3" stroke-linejoin="round"/>')
    for sv in (0.10, 0.25, 0.50):
        if highlight is not None and abs(sv - highlight) < 0.08:
            continue
        yrs = years_to_fire(sv, real_return, swr)
        body.append(f'<circle cx="{X(sv):.1f}" cy="{Y(yrs):.1f}" r="3.5" fill="{TEAL}"/>')
        body.append(_t(X(sv) + 8, Y(yrs) - 8, f"{fmt_pct(sv, 0)} → {fmt_num(yrs, 0)} l.", 14, "start", opacity=0.85))
    if highlight is not None and s_min <= highlight <= s_max:
        yrs = years_to_fire(highlight, real_return, swr)
        hx, hy = X(highlight), Y(yrs)
        body.append(f'<line x1="{hx:.1f}" y1="{hy:.1f}" x2="{hx:.1f}" y2="{py1}" stroke="{ORANGE}" stroke-dasharray="4 4" stroke-width="1.5"/>')
        body.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="7" fill="{ORANGE}" stroke="#FFFFFF" stroke-width="2"/>')
        anchor = "start" if highlight < 0.6 else "end"
        dx = 12 if anchor == "start" else -12
        body.append(_t(hx + dx, hy - 26 if hy > py0 + 40 else hy + 30,
                       f"Ty: {fmt_pct(highlight, 0)} → ok. {years_pl(round(yrs))}", 15.5, anchor, weight=700, fill=ORANGE))
    label = (f"Im większą część dochodu odkładasz, tym szybciej dochodzisz do FIRE: np. {fmt_pct(0.1, 0)} to ok. "
             f"{fmt_num(years_to_fire(0.1, real_return, swr), 0)} lat, {fmt_pct(0.5, 0)} to ok. "
             f"{fmt_num(years_to_fire(0.5, real_return, swr), 0)} lat.")
    return _svg(W, H, "".join(body), label)


# --------------------------------------------------------------------------- 5. FIRE variants


def _icon(mode: FireMode, cx: float, cy: float, color: str) -> str:
    sw = f'fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"'
    if mode == FireMode.LEAN:  # leaf
        return (f'<path d="M{cx - 14},{cy + 14} C{cx - 15},{cy - 8} {cx + 2},{cy - 16} {cx + 16},{cy - 16} '
                f'C{cx + 16},{cy} {cx + 8},{cy + 15} {cx - 14},{cy + 14} Z" {sw}/>'
                f'<path d="M{cx - 14},{cy + 14} L{cx + 6},{cy - 6}" {sw}/>')
    if mode == FireMode.FAT:  # diamond
        return (f'<path d="M{cx - 15},{cy - 5} L{cx - 7},{cy - 14} L{cx + 7},{cy - 14} L{cx + 15},{cy - 5} L{cx},{cy + 15} Z" {sw}/>'
                f'<path d="M{cx - 15},{cy - 5} L{cx + 15},{cy - 5} M{cx - 5},{cy - 5} L{cx},{cy + 15} L{cx + 5},{cy - 5}" {sw}/>')
    if mode == FireMode.COAST:  # sailboat
        return (f'<path d="M{cx},{cy - 17} L{cx},{cy + 5} L{cx + 14},{cy + 5} Z" {sw}/>'
                f'<path d="M{cx - 3},{cy - 12} L{cx - 3},{cy + 5} L{cx - 12},{cy + 5} Z" {sw}/>'
                f'<path d="M{cx - 16},{cy + 9} L{cx + 16},{cy + 9} L{cx + 10},{cy + 15} L{cx - 10},{cy + 15} Z" {sw}/>')
    if mode == FireMode.BARISTA:  # coffee cup
        return (f'<path d="M{cx - 13},{cy - 4} L{cx + 7},{cy - 4} L{cx + 5},{cy + 14} L{cx - 11},{cy + 14} Z" {sw}/>'
                f'<path d="M{cx + 7},{cy} C{cx + 15},{cy} {cx + 15},{cy + 9} {cx + 6},{cy + 9}" {sw}/>'
                f'<path d="M{cx - 7},{cy - 9} C{cx - 10},{cy - 12} {cx - 4},{cy - 14} {cx - 7},{cy - 18} '
                f'M{cx + 1},{cy - 9} C{cx - 2},{cy - 12} {cx + 4},{cy - 14} {cx + 1},{cy - 18}" {sw}/>')
    return (f'<path d="M{cx - 9},{cy + 16} L{cx - 9},{cy - 16}" {sw}/>'  # flag (traditional)
            f'<path d="M{cx - 9},{cy - 16} L{cx + 15},{cy - 9} L{cx - 9},{cy - 1} Z" fill="{color}" stroke="{color}" '
            f'stroke-width="2" stroke-linejoin="round"/>')


FIRE_CARDS: dict[FireMode, tuple[str, str]] = {
    FireMode.LEAN: ("Oszczędne", "tylko niezbędne"),
    FireMode.TRADITIONAL: ("Klasyczne", "wszystkie wydatki"),
    FireMode.FAT: ("Komfortowe", "+30% i zapas"),
    FireMode.COAST: ("Coast", "potem bez wpłat"),
    FireMode.BARISTA: ("Barista", "+ praca na część etatu"),
}


def fire_types(selected: FireMode | str | None = None, swr: float = 0.04, monthly_spend: float = 6_000.0,
               barista_income: float = 3_000.0) -> str:
    """Five FIRE variants side by side, each with a bar of the capital it needs relative to classic FIRE."""
    selected = FireMode(selected) if selected else None
    W, H = 640, 214
    cw, gap = 116, 9
    x = (W - 5 * cw - 4 * gap) / 2
    scale = 1.5  # bar width corresponds to 1.5 x classic capital
    body = []
    for mode, (name, blurb) in FIRE_CARDS.items():
        on = mode == selected
        rel = relative_capital(mode, swr, monthly_spend, barista_income)
        cx = x + cw / 2
        body.append(f'<rect x="{x}" y="4" width="{cw}" height="{H - 8}" rx="12" fill="{TEAL if on else INK}" '
                    f'fill-opacity="{0.10 if on else 0.03}" stroke="{TEAL if on else INK}" stroke-opacity="{1 if on else 0.18}" '
                    f'stroke-width="{2.5 if on else 1}"/>')
        body.append(f'<circle cx="{cx}" cy="46" r="28" fill="{TEAL if mode != FireMode.FAT else ORANGE}" fill-opacity="0.14"/>')
        body.append(_icon(mode, cx, 46, TEAL if mode != FireMode.FAT else ORANGE))
        body.append(_t(cx, 98, name, 16, weight=700))
        bw = cw - 24
        body.append(f'<rect x="{x + 12}" y="114" width="{bw}" height="10" rx="5" fill="{INK}" fill-opacity="0.12"/>')
        body.append(f'<rect x="{x + 12}" y="114" width="{bw * min(rel / scale, 1):.1f}" height="10" rx="5" '
                    f'fill="{ORANGE if rel > 1.01 else TEAL}"/>')
        ref = x + 12 + bw / scale
        body.append(f'<line x1="{ref:.1f}" y1="109" x2="{ref:.1f}" y2="129" stroke="{INK}" stroke-opacity="0.5" stroke-width="1.2"/>')
        body.append(_t(cx, 146, f"kapitał ×{_short(rel)}", 14, weight=600))
        words = blurb.split(" ")
        lines, cur = [], ""
        for wd in words:
            if len(cur) + len(wd) + 1 > 13 and cur:
                lines.append(cur)
                cur = wd
            else:
                cur = f"{cur} {wd}".strip()
        lines.append(cur)
        for i, ln in enumerate(lines[:2]):
            body.append(_t(cx, 170 + 17 * i, ln, 13.5, opacity=0.75))
        if on:
            body.append(f'<circle cx="{x + cw - 14}" cy="18" r="8" fill="{TEAL}"/>'
                        f'<path d="M{x + cw - 18},18 L{x + cw - 15},21 L{x + cw - 10},15" fill="none" stroke="#FFFFFF" '
                        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
        x += cw + gap
    label = ("Rodzaje FIRE i potrzebny kapitał względem klasycznego FIRE: Oszczędne ok. ×0,75, Klasyczne ×1, "
             "Komfortowe ok. ×1,4, Coast ×1 z wcześniejszym końcem wpłat, Barista zależnie od dochodu z pracy.")
    return _svg(W, H, "".join(body), label)


# --------------------------------------------------------------------------- composite explainer


def fire_explainer(monthly_spend: float = 6_000.0, swr: float = 0.04, savings_rate: float | None = None,
                   real_return: float = 0.05, selected: FireMode | str | None = None, with_journey: bool = True,
                   barista_income: float = 3_000.0) -> None:
    """FIRE explained in five pictures (tabs), optionally personalised with the user's numbers."""
    names = ["Oś życia", "Kula śnieżna", f"Reguła {_pct(swr)}", "Stopa oszczędności", "Rodzaje FIRE"]
    tabs = st.tabs(names if with_journey else names[1:])
    if with_journey:
        with tabs[0]:
            show(life_journey())
            st.caption("**FIRE** (Financial Independence, Retire Early) to moment, w którym Twój portfel jest na tyle duży, "
                       "że wypłaty z niego pokrywają wydatki. Do tego punktu kapitał budujesz, potem z niego żyjesz.")
    else:
        tabs = [None, *tabs]
    with tabs[1]:
        show(snowball(1_000.0, real_return))
        st.caption(f"Pieniądze zarabiają na siebie, a zyski zarabiają kolejne zyski. Przykład: {fmt_money(1_000)} co miesiąc, "
                   f"{fmt_pct(real_return, 0)} rocznie ponad inflację (założenie ilustracyjne, nie prognoza). "
                   "Wielkość kuli odpowiada wartości portfela, wewnętrzna część to suma wpłat.")
    with tabs[2]:
        show(rule_of_thumb(monthly_spend, swr))
        st.caption("Reguła bezpiecznej stopy wypłat (SWR) pochodzi z badań historycznych (Bengen 1994, Trinity Study) dla "
                   "ok. 30 lat emerytury. Przy dłuższym horyzoncie bezpieczniejsza bywa niższa stopa, np. 3–3,5%. "
                   "Szanse dla Twojego planu policzysz w Laboratorium ryzyka.")
    with tabs[3]:
        show(savings_rate_curve(savings_rate, real_return, swr))
        st.caption(f"Start od zera, {fmt_pct(real_return, 0)} realnego zwrotu rocznie, wypłaty {_pct(swr)} i takie same "
                   "wydatki przed i po FIRE. Wyższa stopa oszczędności działa podwójnie: szybciej rośnie portfel "
                   "i mniej trzeba zebrać, bo przyzwyczajasz się do niższych wydatków.")
    with tabs[4]:
        show(fire_types(selected, swr, monthly_spend, barista_income))
        st.caption("Pasek pokazuje, ile kapitału potrzeba w porównaniu z klasycznym FIRE (kreska = ×1). Komfortowe: +30% "
                   f"wydatków i 2 lata zapasu w gotówce. Barista: przykład z dorabianiem {fmt_money(barista_income)} przy wydatkach "
                   f"{fmt_money(monthly_spend)} miesięcznie.")
