"""FIRE Lab – entrypoint and router.

Run with:  streamlit run app.py
"""

from __future__ import annotations

import sys

import streamlit as st

MIN_STREAMLIT = (1, 67)
_st_version = tuple(int(x) for x in st.__version__.split(".")[:2] if x.isdigit())
if _st_version < MIN_STREAMLIT:
    st.error(
        f"FIRE Lab wymaga Streamlit ≥ {'.'.join(map(str, MIN_STREAMLIT))}, a uruchomiono wersję {st.__version__} "
        f"(Python: `{sys.executable}`). Aktywuj środowisko projektu, zainstaluj zależności "
        "(`pip install -r requirements.txt`) i uruchom aplikację poleceniem `python -m streamlit run app.py`."
    )
    st.stop()

from components.theme import ICONS  # noqa: E402
from services import auth, state  # noqa: E402

auth.configure_database()  # DATABASE_URL from secrets -> PostgreSQL; otherwise local SQLite

st.set_page_config(
    page_title="FIRE Lab – od akumulacji do niezależności finansowej",
    page_icon=":material/local_fire_department:",
    layout="wide",
    initial_sidebar_state="auto",
    menu_items={"About": "FIRE Lab – akademicka aplikacja do analizy strategii FIRE (Zarządzanie portfelem)."},
)

state.init()

# Non-sensitive query parameter: active scenario by name (shareable within a session)
qp_name = st.query_params.get("scenariusz")
if qp_name:
    match = next((s for s in state.scenarios().values() if s.name == qp_name), None)
    if match and match.id != state.active().id:
        state.set_active(match.id)

pages = {
    "Przegląd": [
        st.Page("views/command_center.py", title="Centrum dowodzenia", icon=ICONS["home"], default=True),
        st.Page("views/wizard.py", title="Kreator konfiguracji", icon=ICONS["wizard"], url_path="kreator"),
    ],
    "Planowanie": [
        st.Page("views/planner.py", title="Planer FIRE", icon=ICONS["planner"], url_path="planer"),
        st.Page("views/household.py", title="Majątek i konta", icon=ICONS["household"], url_path="majatek"),
        st.Page("views/portfolio_builder.py", title="Konstruktor portfela", icon=ICONS["portfolio"], url_path="portfel"),
    ],
    "Analizy": [
        st.Page("views/strategy_lab.py", title="Laboratorium strategii", icon=ICONS["strategy"], url_path="strategie"),
        st.Page("views/risk_lab.py", title="Laboratorium ryzyka", icon=ICONS["risk"], url_path="ryzyko"),
        st.Page("views/post_fire.py", title="Życie po FIRE", icon=ICONS["post_fire"], url_path="po-fire"),
        st.Page("views/scenarios.py", title="Porównywarka scenariuszy", icon=ICONS["scenarios"], url_path="scenariusze"),
    ],
    "Wiedza": [
        st.Page("views/methodology.py", title="Metodologia", icon=ICONS["methodology"], url_path="metodologia"),
        st.Page("views/under_the_hood.py", title="Pod maską", icon=ICONS["code"], url_path="pod-maska"),
    ],
    "Konto": [
        st.Page("views/profile.py", title="Profil i dane", icon=ICONS["profile"], url_path="profil"),
    ],
}
nav = st.navigation(pages, position="sidebar")

from components.sidebar import render_sidebar  # noqa: E402  (after set_page_config)

from components.styles import inject_css  # noqa: E402

inject_css()
render_sidebar()
nav.run()
