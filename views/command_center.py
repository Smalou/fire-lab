"""Strona 1 – Centrum dowodzenia."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import illustrations as il
from components.charts import accumulation_chart, allocation_donut, class_allocation, show_chart
from components.formatting import fmt_age, fmt_money, fmt_num, fmt_pct, years_pl
from components.kpi import kpi
from components.layout import context_guard, data_badge, page_header
from components.wizard_ui import first_run_banner
from components.theme import ICONS, ORANGE, TEAL, hex_to_rgba
from core import portfolio as pf
from core.fire import MODE_LABELS
from core.metrics import max_drawdown
from services import analytics, catalog, state
from services.reports import build_markdown, markdown_to_html

state.init()
s = state.active()
page_header(f"Centrum dowodzenia · {s.name}", s.description or "Podsumowanie aktualnego scenariusza inwestora.")
first_run_banner()
ctx = analytics.get_context(s)
data_badge(ctx)
if not context_guard(ctx):
    st.stop()

proj = analytics.deterministic(ctx)
target = proj.target
mc, mc_fresh, mc_at = state.get_result(s, "montecarlo")
current = float(proj.table["wealth_real"].iloc[0])  # after-tax, incl. household accounts when enabled
progress = current / target.capital if target.capital else 1.0
years_to = proj.fire_age - s.profile.current_age if proj.fire_age is not None else None
acc_part = proj.table[proj.table["age"] <= s.profile.fire_age]

# ------------------------------------------------------------------ KPIs
r1 = st.columns(4)
with r1[0]:
    kpi("Obecny kapitał" + (" (netto, z kontami)" if s.household.enabled else ""), fmt_money(current, compact=True),
        icon=":material/account_balance_wallet:",
        delta=None if s.household.enabled else f"+{fmt_money(s.profile.monthly_contribution)}/mies.", delta_color="off",
        help="Po odliczeniu podatków należnych przy wypłacie; obejmuje IKE, IKZE, PPK, PPE, OKI i kruszce." if s.household.enabled else None)
with r1[1]:
    kpi("Wymagany kapitał FIRE", fmt_money(target.capital, compact=True), icon=":material/flag:",
        help=f"{MODE_LABELS[s.fire.mode]} · {target.explanation}", delta=f"stopa wypłat {fmt_pct(s.fire.swr, 2)}", delta_color="off")
with r1[2]:
    kpi("Stopień realizacji celu", fmt_pct(min(progress, 9.99), 1), chart=acc_part["wealth_real"].tolist(),
        help="Obecny kapitał / wymagany kapitał. Miniwykres: deterministyczna ścieżka do wieku FIRE.")
with r1[3]:
    kpi("Prognozowany wiek FIRE", fmt_age(proj.fire_age) if proj.fire_age else "poza horyzontem",
        delta=f"cel: {s.profile.fire_age} lat", delta_color="off",
        help="Ścieżka deterministyczna ze stopą geometryczną (mediana), po inflacji i kosztach.")
st.subheader("Czy plan się powiedzie?", anchor=False)
if mc is None or not mc_fresh:
    with st.container(border=True, horizontal=True, vertical_alignment="center"):
        st.write("Plan lub dane zmieniły się od ostatniego obliczenia." if mc is not None else
                 "Sprawdź, w ilu symulacjach osiągasz cel i wystarcza Ci pieniędzy na wypłaty.")
        if st.button("Przelicz szanse planu" if mc is not None else "Oblicz szanse planu", type="primary", icon=ICONS["run"],
                     help=f"Monte Carlo wg ustawień scenariusza: {fmt_num(s.simulation.n_paths)} ścieżek, ziarno {s.simulation.seed}."):
            bar = st.progress(0.0, text="Start")
            res = analytics.run_monte_carlo(ctx, lambda f, t: bar.progress(min(f, 1.0), text=t))
            state.store_result(s, "montecarlo", res)
            st.toast("Obliczono prawdopodobieństwa.", icon=":material/check_circle:")
            st.rerun()
        st.page_link("views/risk_lab.py", label="Ustawienia symulacji", icon=ICONS["risk"])
else:
    successful = round(mc["n_paths"] * mc["summary"]["p_success"])
    st.write(f"W {fmt_num(successful)} z {fmt_num(mc['n_paths'])} symulacji udało się zgromadzić wymagany kapitał, "
             f"pokryć minimalne wydatki w każdym miesiącu wypłat i zachować środki do wieku {s.profile.life_horizon_age} lat.")
    st.page_link("views/planner.py", label="Zmień budżet lub wiek przejścia na FIRE", icon=ICONS["planner"])

probabilities = (
    ("Powodzenie planu", "p_success",
     "Osiągnięcie wymaganego kapitału do rozpoczęcia wypłat, pokrycie minimalnych wydatków i zachowanie kapitału do końca planu."),
    ("Cel w docelowym wieku", "p_fire_by_target_age",
     f"Osiągnięcie wymaganego kapitału do wieku {s.profile.fire_age} lat przy kontynuacji oszczędzania."),
    ("Pokrycie wydatków", "p_spending_covered",
     "Pokrycie minimalnego poziomu wydatków w każdym miesiącu po rozpoczęciu wypłat."),
    ("Utrzymanie kapitału", "p_not_depleted",
     f"Kapitał nie wyczerpuje się do wieku {s.profile.life_horizon_age} lat."),
)
summary = mc["summary"] if mc is not None and mc_fresh else None
for col, (label, metric, description) in zip(st.columns(4), probabilities):
    with col:
        kpi(label, fmt_pct(summary[metric], 1) if summary is not None else "—",
            delta=None if summary is not None else ("nieaktualne" if mc is not None else "nie obliczono"),
            delta_color="off", help=description)

with st.expander("Założenia i wskaźniki portfela"):
    r3 = st.columns(4)
    with r3[0]:
        kpi("Oczekiwana stopa zwrotu", fmt_pct(ctx.stats["expected_arithmetic"], 2),
            delta=f"geometryczna {fmt_pct(ctx.stats['geometric_nominal'], 2)}", delta_color="off",
            help="Nominalnie, w walucie bazowej; średnia arytmetyczna z okresu estymacji.")
    with r3[1]:
        kpi("Zmienność portfela", fmt_pct(ctx.stats["volatility"], 2), chart_type="bar",
            chart=list(np.round(ctx.stats["hist_monthly"][-24:] * 100, 2)), help="Roczne odchylenie standardowe. Miniwykres: ostatnie 24 stopy miesięczne (%).")
    with r3[2]:
        kpi("Realna stopa netto", fmt_pct(ctx.stats["geometric_real_net"], 2), help="Geometryczna, po inflacji i kosztach portfela.")
    with r3[3]:
        kpi("Lata do FIRE", years_pl(round(years_to, 1)) if years_to is not None else "—",
            delta=(f"{fmt_num(proj.fire_age - s.profile.fire_age, 1)} r. względem celu" if proj.fire_age else None),
            delta_color="inverse")

# ------------------------------------------------------------------ FIRE idea, drawn for this plan
with st.container(border=True):
    fire_shown = proj.fire_age if proj.fire_age is not None else s.profile.fire_age
    st.markdown("**:material/route: Twoja droga do FIRE**",
                help="Oś wieku w skali Twojego planu. Punkt FIRE to prognozowany wiek osiągnięcia celu "
                     "(albo wiek docelowy, jeśli cel jest poza horyzontem).")
    il.show(il.life_journey(s.profile.current_age, fire_shown, s.profile.life_horizon_age, progress,
                            fire_label="FIRE" if proj.fire_age is not None else "cel"))
    with st.expander("Jak działa FIRE – w obrazkach", icon=":material/lightbulb:"):
        income = s.profile.monthly_net_income
        il.fire_explainer(monthly_spend=s.profile.retirement_monthly_expenses, swr=s.fire.swr,
                          savings_rate=(s.profile.monthly_contribution / income) if income > 0 else None,
                          real_return=min(max(float(ctx.stats["geometric_real_net"]), 0.0), 0.10), selected=s.fire.mode,
                          with_journey=False, barista_income=s.fire.barista_monthly_income)

# ------------------------------------------------------------------ charts
left, right = st.columns([3, 2])
with left:
    with st.container(border=True):
        st.markdown("**Ścieżka akumulacji kapitału**")
        fig = accumulation_chart(proj.table, target.capital, proj.fire_age, False, s.profile.fire_age, height=380)
        if mc is not None and mc_fresh and st.toggle("Przedział Monte Carlo (P25–P75)", key="ui_cc_band", value=True):
            pct = mc["wealth_percentiles"]
            fig.add_trace(go.Scatter(x=mc["ages"], y=pct[3], line=dict(width=0), showlegend=False, hoverinfo="skip"))
            fig.add_trace(go.Scatter(x=mc["ages"], y=pct[1], fill="tonexty", fillcolor=hex_to_rgba(ORANGE, 0.12), line=dict(width=0),
                                     name="MC: P25–P75", hoverinfo="skip"))
        show_chart(fig, key="cc_path", config={"displaylogo": False})
with right:
    with st.container(border=True):
        st.markdown("**Struktura aktywów**")
        show_chart(allocation_donut(ctx.assets, ctx.weights, ctx.classes, height=260), key="cc_donut",
                        config={"displaylogo": False})
        ca = class_allocation(ctx.assets, ctx.weights, ctx.classes)
        st.caption(" · ".join(f"{k}: {fmt_pct(v, 0)}" for k, v in ca.items()))

# ------------------------------------------------------------------ risk factors (all computed)
mom = ctx.moments
w = ctx.weights
rc = pf.risk_contributions(w, mom.cov)
vol = pf.portfolio_volatility(w, mom.cov)
top = int(np.argmax(rc))
foreign = sum(wi for a, wi in zip(ctx.assets, w) if ctx.currencies.get(a, s.market.base_currency) != s.market.base_currency)
equity = sum(wi for a, wi in zip(ctx.assets, w) if ctx.classes[a].endswith("equity"))
mdd = max_drawdown(ctx.stats["hist_monthly"])
hhi = float(np.sum(w**2))
factors = [
    ("Największe źródło ryzyka", f"{catalog.short_name(ctx.assets[top])} – {fmt_pct(rc[top] / vol, 0)} zmienności portfela",
     rc[top] / vol > 0.5),
    ("Udział akcji", fmt_pct(equity, 0), equity > 0.8),
    ("Ekspozycja walutowa", fmt_pct(foreign, 0) + f" aktywów poza {s.market.base_currency}", foreign > 0.7),
    ("Historyczne maks. obsunięcie portfela", fmt_pct(mdd, 1) + " w okresie estymacji", mdd < -0.3),
    ("Stopa wypłat (SWR)", fmt_pct(s.fire.swr, 2) + f" przy horyzoncie {s.profile.life_horizon_age - s.profile.fire_age} lat",
     s.fire.swr > 0.04 and s.profile.life_horizon_age - s.profile.fire_age > 35),
    ("Koncentracja portfela (HHI)", fmt_num(hhi, 2) + f" · efektywna liczba aktywów {fmt_num(1 / hhi, 1)}", hhi > 0.4),
]
with st.container(border=True):
    st.markdown("**Najważniejsze czynniki ryzyka**", help="Wszystkie wartości wyliczone dla bieżącego portfela i scenariusza.")
    cols = st.columns(3)
    for i, (name, value, alert) in enumerate(factors):
        with cols[i % 3]:
            st.markdown(f"{':material/warning:' if alert else ':material/check_circle:'} **{name}**")
            st.caption(value)

# ------------------------------------------------------------------ navigation
st.markdown("**Szczegółowe analizy**")
nav = [
    ("views/planner.py", "Planer FIRE", ICONS["planner"], "Cel, tryb FIRE, zdarzenia finansowe"),
    ("views/portfolio_builder.py", "Konstruktor portfela", ICONS["portfolio"], "Granica efektywna, Risk Parity, CAPM"),
    ("views/strategy_lab.py", "Laboratorium strategii", ICONS["strategy"], "Jak zmieniała się wartość wpłat?"),
    ("views/risk_lab.py", "Laboratorium ryzyka", ICONS["risk"], "W ilu symulacjach plan się powiódł?"),
    ("views/post_fire.py", "Życie po FIRE", ICONS["post_fire"], "Czy po zakończeniu pracy wystarczy na życie?"),
    ("views/scenarios.py", "Porównywarka scenariuszy", ICONS["scenarios"], "Warianty planu i kompromisy"),
]
cols = st.columns(3)
for i, (page, label, icon, desc) in enumerate(nav):
    with cols[i % 3].container(border=True):
        st.page_link(page, label=label, icon=icon)
        st.caption(desc)

# ------------------------------------------------------------------ report export
bt, bt_fresh, _ = state.get_result(s, "backtest")
dec, dec_fresh, _ = state.get_result(s, "decumulation")
md = build_markdown(s, ctx, proj, mc, mc_fresh, bt, bt_fresh, dec, dec_fresh)
with st.container(horizontal=True):
    st.download_button("Raport (Markdown)", md.encode("utf-8"), f"fire_lab_raport_{s.name}.md", "text/markdown", icon=ICONS["download"])
    st.download_button("Raport (HTML)", markdown_to_html(md, f"FIRE Lab – {s.name}").encode("utf-8"), f"fire_lab_raport_{s.name}.html",
                       "text/html", icon=ICONS["download"])
