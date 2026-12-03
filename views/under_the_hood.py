"""Strona – Pod maską: architektura, liczby i mechanizmy Streamlita (na żywo z kodu repozytorium)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.kpi import kpi_row
from components.layout import page_header
from components.theme import ICONS
from services import auth, codebase

page_header("Pod maską", "Jak zbudowany jest FIRE Lab: architektura, mechanizmy Streamlita i kod, który za nimi stoi. "
            "Wszystkie liczby są liczone na bieżąco z plików aplikacji.")


@st.cache_data(show_spinner=False)
def _facts() -> dict:
    return {
        "pages": codebase.count_pages(),
        "lines": codebase.total_lines(),
        "tests": codebase.count_tests(),
        "layers": codebase.layer_stats(),
        "core_st": codebase.streamlit_imports("core"),
        "usage": codebase.mechanism_usage(),
        "deps": codebase.dependencies(),
        "snippets": {k: codebase.function_source(f, fn) for k, (f, fn, _) in codebase.SNIPPETS.items()},
    }


def _num(n: int) -> str:
    """Polish thousands separator (non-breaking space, so table cells don't wrap)."""
    return f"{n:,}".replace(",", "\u00a0")


f = _facts()
core = next((x for x in f["layers"] if x.name == "core"), None)
kpi_row([
    {"label": "Strony aplikacji", "value": str(f["pages"]), "icon": ":material/web:"},
    {"label": "Linie kodu Pythona", "value": _num(f["lines"]), "icon": ":material/code:"},
    {"label": "Testy automatyczne", "value": str(f["tests"]), "icon": ":material/fact_check:",
     "help": "Funkcje testowe w katalogu tests (przypadki sparametryzowane liczone raz)."},
    {"label": "Linie silnika obliczeń (core)", "value": _num(core.lines) if core else "—",
     "icon": ":material/calculate:"},
])

# ------------------------------------------------------------------ architecture
st.subheader("Architektura: model oddzielony od interfejsu", anchor=False)
dark = st.context.theme.type == "dark"
ink, muted, fill, accent = ("#E6EDF3", "#8B98A9", "#1A2433", "#0E9F9A") if dark else ("#1B2430", "#5B6676", "#F3F5F8", "#0E9F9A")
st.graphviz_chart(f"""
digraph G {{
  rankdir=LR; bgcolor="transparent"; nodesep=0.35; ranksep=0.55;
  node [shape=box, style="rounded,filled", fillcolor="{fill}", color="{muted}", fontcolor="{ink}", fontname="Inter", fontsize=11, margin="0.18,0.1"];
  edge [color="{muted}", fontcolor="{muted}", fontname="Inter", fontsize=9, arrowsize=0.7];
  user [label="Przeglądarka\\nużytkownika", shape=oval];
  app [label="app.py\\nst.navigation"];
  views [label="views/\\nstrony Streamlit"];
  comps [label="components/\\nwykresy, motyw"];
  services [label="services/\\nstan, kreator, dane"];
  core [label="core/\\nMarkowitz, backtest,\\nMonte Carlo, podatki", color="{accent}", penwidth=2];
  db [label="PostgreSQL / SQLite\\nscenariusze, notowania", shape=cylinder];
  google [label="Google\\n(st.login)", shape=oval];
  yahoo [label="Yahoo Finance\\nnotowania", shape=oval];
  tests [label="tests/\\npytest + AppTest", style="rounded,dashed", fillcolor="transparent"];
  user -> app -> views;
  views -> comps; views -> services; services -> core; views -> core [style=dashed, label="wyniki"];
  services -> db; services -> yahoo; app -> google [style=dashed];
  tests -> core [style=dotted]; tests -> views [style=dotted];
}}
""", width="stretch")

if not f["core_st"]:
    st.success("Sprawdzone teraz, w kodzie: **żaden plik w `core/` nie importuje Streamlita.** Cały model finansowy działa "
               "bez interfejsu i da się go przetestować albo podpiąć pod inny frontend.", icon=":material/verified:")
else:
    st.warning("Streamlit importują pliki w core/: " + ", ".join(f["core_st"]), icon=ICONS["warning"])

st.markdown("| Warstwa | Rola | Pliki | Linie |\n|---|---|--:|--:|\n" + "\n".join(
    f"| `{x.name}/` | {x.description} | {x.files} | {_num(x.lines)} |" for x in f["layers"]))

# ------------------------------------------------------------------ Streamlit mechanisms
st.subheader("Streamlit jako aplikacja, nie dashboard", anchor=False)
st.caption("Streamlit uruchamia skrypt od nowa przy każdym kliknięciu. W aplikacji tej wielkości trzeba świadomie "
           "decydować, co się przelicza i kiedy. Te mechanizmy to robią.")
st.markdown("| Mechanizm | Użycia | Po co | Gdzie najczęściej |\n|---|--:|---|---|\n" + "\n".join(
    f"| `{r['Mechanizm']}` | {r['Użycia']} | {r['Po co']} | {r['Gdzie']} |" for r in f["usage"]))

# ------------------------------------------------------------------ code
st.subheader("Kod, o którym mówię", anchor=False)
tabs = st.tabs(list(codebase.SNIPPETS))
for tab, (name, (path, fn, caption)) in zip(tabs, codebase.SNIPPETS.items()):
    with tab:
        st.caption(f"`{path}` · {caption}")
        src = f["snippets"].get(name)
        if src:
            st.code(src, language="python", line_numbers=True)
        else:
            st.info("Nie znaleziono tej funkcji w kodzie.", icon=ICONS["info"])

# ------------------------------------------------------------------ infrastructure
st.subheader("Infrastruktura", anchor=False)
db_kind = "PostgreSQL (Neon)" if auth.database().path is None else "SQLite (plik lokalny)"
login = "Google (OpenID Connect przez st.login)" if auth.mode() == "google" else "profile lokalne (bez logowania Google)"
c1, c2 = st.columns([3, 2])
with c1:
    st.dataframe(pd.DataFrame([
        {"Element": "Hosting", "W tej instancji": "Streamlit Community Cloud (darmowy) lub lokalnie: streamlit run app.py"},
        {"Element": "Baza danych", "W tej instancji": db_kind},
        {"Element": "Logowanie", "W tej instancji": login},
        {"Element": "Dane rynkowe", "W tej instancji": "Yahoo Finance, zapisywane w bazie i dociągane przyrostowo"},
        {"Element": "Testy", "W tej instancji": f"{f['tests']} testów pytest, w tym testy interfejsu przez AppTest"},
    ]), hide_index=True, width="stretch")
with c2:
    deps = dict(f["deps"])
    st.markdown("**Kluczowe biblioteki**")
    st.markdown("\n".join(f"- `{k}` {deps[k]}" for k in ("streamlit[auth]", "pandas", "numpy", "scipy", "plotly", "pydantic",
                                                         "psycopg[binary]") if k in deps))
