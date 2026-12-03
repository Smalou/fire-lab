"""Setup wizard: session state, widget binding and the small modal dialogs (welcome, add account, own event)."""

from __future__ import annotations

from typing import Any, Callable

import streamlit as st

from components import illustrations as il
from components.formatting import fmt_money
from services import state
from services import wizard as wz

WIZARD = "wizard"  # {"draft": WizardDraft, "step": str, "visited": set[str], "result": dict | None}
PREFIX = "wz_"
PAGE = "views/wizard.py"


# --------------------------------------------------------------------------- state


def current() -> dict | None:
    return st.session_state.get(WIZARD)


def draft() -> wz.WizardDraft:
    return st.session_state[WIZARD]["draft"]


def _clear_widgets() -> None:
    for k in [k for k in st.session_state if str(k).startswith(PREFIX)]:
        del st.session_state[k]


def start(d: wz.WizardDraft) -> None:
    _clear_widgets()
    first = wz.steps_for(d)[0].key
    st.session_state[WIZARD] = {"draft": d, "step": first, "visited": {first}, "result": None}


def go(step: str) -> None:
    w = st.session_state[WIZARD]
    if w.get("result") and step != "podsumowanie":
        w["result"] = None  # editing again after saving
    w["step"] = step
    w["visited"].add(step)
    st.query_params["krok"] = step


def bind(widget: Callable[..., Any], label: str, obj: Any, attr: str, key: str | None = None, **kwargs) -> Any:
    """Render ``widget`` seeded from ``obj.attr`` and write the answer back to the draft."""
    key = PREFIX + (key or attr)
    if key not in st.session_state:
        st.session_state[key] = getattr(obj, attr)
    value = widget(label, key=key, **kwargs)
    setattr(obj, attr, value)
    return value


def set_value(attr: str, value: Any) -> None:
    """Callback helper: change a draft field and the widget showing it."""
    setattr(draft(), attr, value)
    st.session_state[PREFIX + attr] = value


def explain(text: str, label: str = "Co to znaczy?") -> None:
    with st.popover(label, icon=":material/help:", type="tertiary"):
        st.markdown(text)


# --------------------------------------------------------------------------- dialogs


@st.dialog("Witaj w FIRE Lab", width="medium", icon=":material/waving_hand:")
def welcome_dialog() -> None:
    state.mark_wizard_seen()
    s = state.active()
    il.show(il.life_journey())
    st.caption("**FIRE** to moment, w którym Twoje inwestycje pokrywają wydatki, a praca staje się wyborem. "
               "Sprawdzimy, kiedy możesz go osiągnąć.")
    st.markdown(
        "Przeprowadzę Cię przez plan **krok po kroku**, prostymi pytaniami. Nie musisz znać się na finansach – "
        "przy każdym pytaniu jest podpowiedź, a jeśli czegoś nie wiesz, zostaw typową wartość."
    )
    goal = st.pills("Na jakie pytanie chcesz znaleźć odpowiedź?", list(wz.GOALS), format_func=wz.GOALS.get, default="when",
                    required=True, key="wzw_goal")
    mode = st.segmented_control(
        "Ile masz czasu?", ["quick", "full"], default="quick", required=True, key="wzw_mode",
        format_func={"quick": "Szybko · ok. 3 min", "full": "Dokładnie · ok. 10 min"}.get,
    )
    st.caption("Dokładny tryb pyta też o IKE, IKZE, PPK, złoto, wynajem i duże wydatki w przyszłości."
               if mode == "full" else "Szybki tryb wystarczy, żeby zobaczyć, kiedy możesz osiągnąć niezależność finansową.")
    partner = st.segmented_control("Planujesz…", [False, True], default=False, required=True, key="wzw_partner",
                                   format_func=lambda v: "Razem z partnerem" if v else "Sam / sama")
    start_from = st.radio("Od czego zaczynamy?", ["new", "active"], key="wzw_from", horizontal=True,
                          format_func={"new": "Nowy plan od zera", "active": f"Popraw obecny scenariusz „{s.name}”"}.get)
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        if st.button("Nie teraz", type="tertiary", key="wzw_later"):
            st.rerun()
        if st.button("Zaczynamy", type="primary", icon=":material/arrow_forward:", icon_position="right", key="wzw_go"):
            if start_from == "active":
                d = wz.draft_from_scenario(s, goal=goal, with_partner=partner or (s.household.enabled and s.household.joint_planning))
                if mode == "full":
                    d.mode = "full"
            else:
                d = wz.WizardDraft(goal=goal, mode=mode, with_partner=partner, name=_unique_name("Mój plan FIRE"))
            start(d)
            st.switch_page(PAGE)


def _unique_name(name: str) -> str:
    taken = {s.name for s in state.scenarios().values()}
    if name not in taken:
        return name
    i = 2
    while f"{name} {i}" in taken:
        i += 1
    return f"{name} {i}"


@st.dialog("Dodaj konto", icon=":material/add_card:")
def add_account_dialog() -> None:
    d = draft()
    with st.form("wz_add_account", border=False):
        kind = st.segmented_control("Rodzaj konta", list(wz.ACCOUNT_KINDS), default="ike", required=True,
                                    format_func=lambda k: wz.KIND_INFO[k][0])
        owner = "self"
        if d.with_partner:
            owner = st.segmented_control("Czyje to konto?", ["self", "spouse"], default="spouse", required=True,
                                         format_func={"self": "Moje", "spouse": "Partnera"}.get)
        c1, c2 = st.columns(2)
        balance = c1.number_input("Ile jest na nim teraz? (zł)", 0.0, 1e9, 0.0, 1_000.0, format="%.0f")
        own = c2.number_input("Ile wpłacasz co miesiąc? (zł)", 0.0, 1e6, 0.0, 100.0, format="%.0f")
        employer = st.number_input("Ile dopłaca pracodawca co miesiąc? (tylko PPK i PPE, zł)", 0.0, 1e6, 0.0, 50.0, format="%.0f")
        if st.form_submit_button("Dodaj", type="primary", icon=":material/add:"):
            d.accounts.append(wz.AccountAnswer(kind=kind, owner=owner, balance=balance, monthly_own=own,
                                               monthly_employer=employer if kind in wz.WITH_EMPLOYER else 0.0))
            if kind not in d.owned:
                d.owned.append(kind)
                st.session_state.pop(PREFIX + "owned", None)
            st.toast(f"Dodano konto {wz.KIND_INFO[kind][0]}.", icon=":material/check_circle:")
            st.rerun()


@st.dialog("Własne wydarzenie", icon=":material/event:")
def add_event_dialog() -> None:
    d = draft()
    with st.form("wz_add_event", border=False):
        name = st.text_input("Co się wydarzy?", placeholder="np. Studia dziecka, sprzedaż działki", max_chars=60)
        category = st.segmented_control("To będzie…", ["outflow", "inflow"], default="outflow", required=True,
                                        format_func={"outflow": "Wydatek", "inflow": "Wpływ pieniędzy"}.get)
        c1, c2 = st.columns(2)
        age = c1.number_input("W jakim wieku? (Twoim)", d.age, d.life_horizon - 1, min(d.age + 5, d.life_horizon - 1), 1)
        amount = c2.number_input("Kwota (dzisiejsze zł)", 0.0, 1e9, 20_000.0, 1_000.0, format="%.0f")
        recurring = st.toggle("Powtarza się co roku")
        end_age = st.number_input("Do jakiego wieku? (tylko dla powtarzających się)", d.age, d.life_horizon - 1,
                                  min(d.age + 10, d.life_horizon - 1), 1)
        if st.form_submit_button("Dodaj wydarzenie", type="primary", icon=":material/add:"):
            d.events.append(wz.EventAnswer(name=name.strip() or "Wydarzenie", category=category, age=int(age), amount=amount,
                                           recurring=recurring, end_age=int(max(end_age, age)) if recurring else None))
            st.toast(f"Dodano: {name.strip() or 'Wydarzenie'} ({fmt_money(amount)}).", icon=":material/check_circle:")
            st.rerun()


# --------------------------------------------------------------------------- nudges on other pages


def sidebar_nudge() -> None:
    """Small 'continue the wizard' card in the sidebar while a wizard is in progress."""
    w = current()
    if not w or w.get("result"):
        return
    steps = wz.steps_for(w["draft"])
    keys = [s.key for s in steps]
    i = keys.index(w["step"]) if w["step"] in keys else 0
    with st.container(border=True):
        st.progress((i + 1) / len(steps), text=f"Kreator: krok {i + 1} z {len(steps)}")
        st.page_link(PAGE, label="Wróć do kreatora", icon=":material/auto_fix_high:")


def first_run_banner() -> None:
    """Invite newcomers to the wizard (and open it automatically on the very first visit)."""
    w = current()
    if w and w.get("result"):
        return
    if not state.wizard_seen():
        welcome_dialog()
    with st.container(border=True):
        c1, c2 = st.columns([3, 2], vertical_alignment="center")
        c1.markdown("**Twój plan jest w trakcie przygotowania.** Wróć do ostatniego kroku." if w else
                    "**Ułóż własny plan.** Podaj wiek, oszczędności i miesięczny budżet.")
        with c2:
            if w:
                st.page_link(PAGE, label="Kontynuuj kreator", icon=":material/arrow_forward:")
            elif st.button("Rozpocznij mój plan", type="primary", icon=":material/arrow_forward:", icon_position="right",
                           key="ui_open_wizard", width="stretch"):
                welcome_dialog()
