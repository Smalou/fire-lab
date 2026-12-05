"""Kreator konfiguracji – krok po kroku, dla osób bez wiedzy finansowej."""

from __future__ import annotations

import uuid

import streamlit as st
from pydantic import ValidationError

from components import illustrations as il
from components import preset_ui
from components import wizard_ui as ui
from components.charts import accumulation_chart, show_chart
from components.formatting import fmt_age, fmt_money, fmt_pct, nearest, years_pl
from components.layout import page_header
from components.theme import ICONS
from core.bonds import describe
from core.models import FireMode, PortfolioConfig, Scenario
from services import analytics, catalog, state
from services.scenarios import to_json
from services import wizard as wz

state.init()
page_header("Kreator konfiguracji", "Odpowiedz na kilka prostych pytań, a FIRE Lab ustawi resztę za Ciebie.")

w = ui.current()
if w is None:
    with st.container(border=True):
        st.markdown("### :material/auto_fix_high: Twój plan w kilku krokach")
        st.markdown(
            "- **Bez żargonu** – pytamy o rzeczy, które znasz: wiek, pensję, wydatki.\n"
            "- **Na żywo** – po prawej od razu widzisz, kiedy możesz przestać pracować.\n"
            "- **Bez ryzyka** – nic się nie zapisze, dopóki nie klikniesz „Zapisz mój plan”."
        )
        if st.button("Zaczynamy", type="primary", icon=":material/arrow_forward:", icon_position="right", key="ui_wz_hero"):
            ui.welcome_dialog()
    st.markdown("#### :material/local_fire_department: Czym jest FIRE? Pięć obrazków zamiast wykładu")
    with st.container(border=True):
        il.fire_explainer()
    if not state.wizard_seen():
        ui.welcome_dialog()
    st.stop()

d: wz.WizardDraft = w["draft"]
steps = wz.steps_for(d)
keys = [s.key for s in steps]
qp = st.query_params.get("krok")
if qp in keys and qp in w["visited"] and qp != w["step"]:
    w["step"] = qp
if w["step"] not in keys:  # e.g. switched to quick mode while on a full-mode step
    w["step"] = keys[0]
step = wz.STEP_BY_KEY[w["step"]]
idx = keys.index(step.key)
w["visited"].add(step.key)


def base_scenario() -> Scenario:
    """Everything the wizard does not ask about comes from here."""
    if d.start_from == "active" and d.base_id in state.scenarios():
        return state.scenarios()[d.base_id]
    act = state.active()
    source = act.market.data_source
    if source == "csv":
        portfolio = act.portfolio.model_copy(deep=True)
    else:
        dp = catalog.default_portfolio(source)
        portfolio = PortfolioConfig(assets=list(dp), weights=list(dp.values()))
    return Scenario(name=d.name or "Mój plan FIRE", market=act.market.model_copy(deep=True), portfolio=portfolio,
                    household=act.household.model_copy(update={"accounts": []}, deep=True))


BASE = base_scenario()


# =========================================================================== stepper


def stepper() -> None:
    left = len(keys) - idx - 1
    eta = "ostatni krok" if left == 0 else f"jeszcze ok. {left} min"
    st.progress((idx + 1) / len(keys), text=f"**Krok {idx + 1} z {len(keys)}** · {step.title} · {eta}")
    with st.container(horizontal=True, gap="small"):
        for i, s in enumerate(steps):
            done = s.key in w["visited"] and i != idx
            st.button(s.title if i == idx else s.short, key=f"ui_wz_nav_{s.key}", icon=":material/check_circle:" if done else s.icon,
                      type="primary" if i == idx else "tertiary", disabled=not done and i != idx,
                      on_click=ui.go, args=(s.key,), help=f"{s.title}: {s.hint.lower()}")
    # Same element on every run; its content (and so the script) changes only with the step -> scroll back to the top.
    st.html(f"<script>/* {step.key} */ (window.parent || window).document.querySelector('[data-testid=\"stMain\"]')"
            f"?.scrollTo({{top: 0, behavior: 'smooth'}}); window.scrollTo({{top: 0, behavior: 'smooth'}});</script>",
                unsafe_allow_javascript=True, width="content")


def nav_buttons() -> None:
    prev_key, next_key = wz.neighbour(d, step.key, -1), wz.neighbour(d, step.key, +1)
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        if prev_key:
            st.button("Wstecz", icon=":material/arrow_back:", on_click=ui.go, args=(prev_key,), key="ui_wz_prev")
        else:
            st.empty()
        if next_key:
            errs = [i for i in wz.blocking(d) if i.step == step.key]
            st.button(f"Dalej: {wz.STEP_BY_KEY[next_key].title}", type="primary", icon=":material/arrow_forward:",
                      icon_position="right", on_click=ui.go, args=(next_key,), key="ui_wz_next", disabled=bool(errs),
                      help="Popraw zaznaczone pola, żeby przejść dalej." if errs else "Skrót: Ctrl + Enter",
                      shortcut="Ctrl+Enter")


def step_issues() -> None:
    for i in wz.issues(d):
        if i.step == step.key:
            (st.error if i.level == "error" else st.warning)(i.text, icon=":material/error:" if i.level == "error" else ICONS["warning"])


# =========================================================================== steps


def step_about() -> None:
    st.subheader("Zacznijmy od Ciebie", anchor=False)
    st.caption("Wiek decyduje o tym, ile lat masz na oszczędzanie i od kiedy możesz korzystać z kont emerytalnych.")
    c1, c2 = st.columns(2)
    ui.bind(c1.number_input, "Ile masz lat?", d, "age", min_value=16, max_value=90, step=1, icon=":material/cake:")
    with c2:
        partner = ui.bind(st.segmented_control, "Planujesz…", d, "with_partner", options=[False, True], required=True,
                          format_func=lambda v: "Razem z partnerem" if v else "Sam / sama")
    if partner:
        c1, c2 = st.columns(2)
        ui.bind(c1.number_input, "Ile lat ma partner?", d, "partner_age", min_value=16, max_value=100, step=1,
                icon=":material/favorite:")
        c2.caption(":material/info: Planujecie wspólnie – w kolejnych krokach podawaj **łączne** dochody i wydatki gospodarstwa. "
                   "Zakładamy, że przechodzicie na FIRE w tym samym czasie.")
    ui.bind(st.toggle, "Prowadzę własną firmę (jednoosobowa działalność)", d, "self_employed",
            help="Przedsiębiorcy mogą wpłacać więcej na IKZE (16 956 zł zamiast 11 304 zł rocznie).")


def step_budget() -> None:
    who = "Wasz" if d.with_partner else "Twój"
    st.subheader(f"{who} miesięczny budżet", anchor=False)
    st.caption("Wszystkie kwoty podawaj w dzisiejszych złotych, miesięcznie. Inflację policzymy za Ciebie.")
    c1, c2 = st.columns(2)
    ui.bind(c1.number_input, "Ile co miesiąc wpływa na konto (na rękę)?", d, "income", min_value=0.0, max_value=1e7, step=500.0,
            format="%.0f", icon=":material/payments:",
            help="Pensja netto, premie w przeliczeniu na miesiąc, inne stałe wpływy." + (" Łącznie dla Was dwojga." if d.with_partner else ""))
    ui.bind(c2.number_input, "Ile średnio wydajesz miesięcznie?", d, "expenses", min_value=0.0, max_value=1e7, step=250.0,
            format="%.0f", icon=":material/shopping_cart:",
            help="Mieszkanie, jedzenie, transport, rozrywka, wakacje (w przeliczeniu na miesiąc). Bez tego, co odkładasz.")
    with c2.popover("Nie wiem – pomóż mi policzyć", icon=":material/calculate:", type="tertiary"):
        st.caption("Wpisz przybliżone kwoty miesięczne, a ja je zsumuję.")
        parts = {
            "Mieszkanie (czynsz, rata, media)": 2_500.0, "Jedzenie i chemia": 1_500.0, "Transport": 600.0,
            "Rachunki i abonamenty": 300.0, "Przyjemności i wyjścia": 600.0, "Wakacje (rocznie / 12)": 500.0, "Inne": 300.0,
        }
        total = sum(st.number_input(k, 0.0, 1e6, v, 100.0, format="%.0f", key=f"ui_wz_calc_{i}") for i, (k, v) in enumerate(parts.items()))
        st.markdown(f"Razem: **{fmt_money(total)}** / mies.")
        st.button("Użyj tej kwoty", on_click=ui.set_value, args=("expenses", float(total)), icon=":material/check:", key="ui_wz_calc_use")

    surplus = d.surplus
    if surplus > 0:
        st.success(f"Po wydatkach zostaje Ci **{fmt_money(surplus)}** miesięcznie.", icon=":material/savings:")
    else:
        st.error("Wydajesz tyle, ile zarabiasz (albo więcej). Bez nadwyżki plan opiera się tylko na tym, co już masz.",
                 icon=":material/error:")

    st.markdown("**Ile z tego chcesz co miesiąc inwestować?**")
    quick = {"10% dochodu": 0.10 * d.income, "20% dochodu": 0.20 * d.income, "Połowę nadwyżki": 0.5 * max(surplus, 0),
             "Całą nadwyżkę": max(surplus, 0)}
    with st.container(horizontal=True, gap="small"):
        for label, val in quick.items():
            st.button(label, key=f"ui_wz_q_{label}", on_click=ui.set_value, args=("invest_total", float(round(val, -1))), type="secondary")
    ui.bind(st.number_input, "Kwota inwestowana miesięcznie", d, "invest_total", min_value=0.0, max_value=1e7, step=100.0,
            format="%.0f", icon=":material/trending_up:", label_visibility="collapsed")
    rate = d.savings_rate
    label, color = wz.savings_rate_label(rate)
    st.progress(min(rate, 1.0), text=f"Odkładasz **{fmt_pct(rate, 0)}** dochodu · :{color}-badge[{label}]")
    with st.expander("Dlaczego to takie ważne?", icon=":material/help:"):
        st.markdown("**Stopa oszczędności** to część dochodu, którą odkładasz. To najważniejsza liczba w planie FIRE: "
                    "przy 10% droga do niezależności trwa zwykle ponad 40 lat, przy 50% – ok. 17 lat.")
        il.show(il.savings_rate_curve(rate if 0 < rate < 1 else None, swr=d.swr))
        st.caption(f"Uproszczenie: start od zera, 5% realnego zwrotu rocznie, wypłaty {fmt_pct(d.swr, 1)} i takie same wydatki "
                   "przed i po FIRE. Dokładny wynik dla Ciebie widać w podglądzie po prawej.")


def step_assets() -> None:
    st.subheader("Co już masz?", anchor=False)
    help_txt = ("Zwykły rachunek maklerski, fundusze, lokaty odkładane na przyszłość."
                + (" Bez IKE/IKZE/PPK i obligacji skarbowych – te dodasz za chwilę." if d.mode == "full" else " Także obligacje skarbowe."))
    ui.bind(st.number_input, "Ile masz już odłożone lub zainwestowane?", d, "savings", min_value=0.0, max_value=1e10, step=5_000.0,
            format="%.0f", icon=":material/account_balance_wallet:", help=help_txt)
    st.caption("Nie wliczaj mieszkania, w którym mieszkasz, ani poduszki finansowej na nagłe wydatki.")
    if d.mode != "full":
        st.info("W szybkim trybie traktujemy wszystko jako jeden portfel. W trybie dokładnym rozbijesz to na IKE, IKZE, PPK, "
                "złoto i wynajem – wtedy uwzględnimy też podatki i wiek dostępu do pieniędzy.", icon=":material/info:")
        st.button("Przełącz na tryb dokładny", icon=":material/tune:", on_click=ui.set_value, args=("mode", "full"),
                  key="ui_wz_to_full")
        return
    owned = ui.bind(st.pills, "Które z tych rzeczy masz albo chcesz mieć?", d, "owned", options=list(wz.OWNED_OPTIONS),
                    selection_mode="multi", format_func=lambda k: wz.KIND_INFO[k][0],
                    help="Zaznacz wszystkie, które dotyczą Ciebie" + (" lub partnera." if d.with_partner else "."))
    wz.sync_accounts(d)
    with st.expander("Nie wiem, co to jest", icon=":material/help:"):
        for k in wz.OWNED_OPTIONS:
            name, icon, text = wz.KIND_INFO[k]
            st.markdown(f"{icon} **{name}** – {text}")
    if not owned:
        st.caption("Nic nie zaznaczono – w porządku, ten krok możesz pominąć.")


def _account_card(a: wz.AccountAnswer) -> None:
    name, icon, text = wz.KIND_INFO[a.kind]
    who = " · partner" if a.owner == "spouse" else ""
    with st.container(border=True):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.markdown(f"{icon} **{name}**{who}", help=text)
            if st.button("", icon=ICONS["delete"], key=f"ui_wz_del_{a.uid}", type="tertiary", help="Usuń to konto"):
                d.accounts = [x for x in d.accounts if x.uid != a.uid]
                if not any(x.kind == a.kind for x in d.accounts):
                    d.owned = [k for k in d.owned if k != a.kind]
                    st.session_state.pop(ui.PREFIX + "owned", None)
                st.rerun()
        cols = st.columns(3 if a.kind in wz.WITH_EMPLOYER else 2)
        ui.bind(cols[0].number_input, "Ile jest teraz (zł)", a, "balance", key=f"acc_{a.uid}_bal", min_value=0.0, max_value=1e9,
                step=1_000.0, format="%.0f")
        ui.bind(cols[1].number_input, "Twoja wpłata / mies. (zł)", a, "monthly_own", key=f"acc_{a.uid}_own", min_value=0.0,
                max_value=1e6, step=100.0, format="%.0f")
        if a.kind in wz.WITH_EMPLOYER:
            ui.bind(cols[2].number_input, "Pracodawca / mies. (zł)", a, "monthly_employer", key=f"acc_{a.uid}_emp", min_value=0.0,
                    max_value=1e6, step=50.0, format="%.0f",
                    help="PPK: zwykle 1,5% pensji brutto. PPE: do 7% pensji brutto. Sprawdzisz na pasku wypłaty.")


def _bonds_card() -> None:
    name, icon, text = wz.KIND_INFO["bonds"]
    with st.container(border=True):
        st.markdown(f"{icon} **{name}**", help=text)
        for b in list(d.bonds):
            if b.owner == "spouse" and not d.with_partner:
                continue
            cols = st.columns([3, 2, 2, 1] if not d.with_partner else [3, 2, 2, 2, 1], vertical_alignment="bottom")
            ui.bind(cols[0].selectbox, "Rodzaj", b, "code", key=f"bond_{b.uid}_code", options=list(wz.BOND_LABELS),
                    format_func=wz.BOND_LABELS.get, help=describe(b.code))
            ui.bind(cols[1].number_input, "Ile są warte teraz (zł)", b, "value", key=f"bond_{b.uid}_val", min_value=0.0, max_value=1e9,
                    step=1_000.0, format="%.0f", help="Wartość z odsetkami – znajdziesz ją na rachunku obligacji w PKO BP lub Pekao.")
            ui.bind(cols[2].number_input, "Dokupujesz / mies. (zł)", b, "monthly", key=f"bond_{b.uid}_mon", min_value=0.0,
                    max_value=1e6, step=100.0, format="%.0f")
            if d.with_partner:
                ui.bind(cols[3].selectbox, "Czyje", b, "owner", key=f"bond_{b.uid}_own", options=["self", "spouse"],
                        format_func={"self": "Moje", "spouse": "Partnera"}.get)
            if cols[-1].button("", icon=ICONS["delete"], key=f"ui_wz_del_bond_{b.uid}", type="tertiary", help="Usuń te obligacje"):
                d.bonds = [x for x in d.bonds if x.uid != b.uid]
                if not d.bonds:
                    d.owned = [k for k in d.owned if k != "bonds"]
                    st.session_state.pop(ui.PREFIX + "owned", None)
                st.rerun()
        if st.button("Dodaj inny rodzaj obligacji", icon=":material/add:", key="ui_wz_add_bond", type="tertiary"):
            d.bonds.append(wz.BondAnswer(code="COI" if any(x.code == "EDO" for x in d.bonds) else "EDO"))
            st.rerun()
        st.caption("Odsetki liczymy według obecnej oferty Ministerstwa Finansów, z podatkiem Belki (19%). "
                   "Obligacje indeksowane (COI, EDO, ROS, ROD) rosną z inflacją. Oprocentowanie zmienisz na stronie „Majątek i konta”.")


def step_accounts() -> None:
    st.subheader("Twoje konta i inne aktywa", anchor=False)
    st.caption("Podaj, ile jest na kontach i ile co miesiąc na nie wpłacasz. Jeśli nie znasz dokładnych kwot, wpisz przybliżone.")
    for a in d.active_accounts():
        _account_card(a)
    if st.button("Dodaj kolejne konto" + (" (np. partnera)" if d.with_partner else ""), icon=":material/add_card:",
                 key="ui_wz_add_acc"):
        ui.add_account_dialog()

    own = d.own_on_accounts()
    if own > 0:
        share = min(own / d.invest_total, 1.0) if d.invest_total > 0 else 1.0
        st.progress(share, text=f"Z {fmt_money(d.invest_total)} miesięcznie **{fmt_money(own)}** idzie na konta i obligacje, "
                                f"**{fmt_money(d.main_contribution())}** na zwykły rachunek inwestycyjny.")

    if "bonds" in d.owned:
        _bonds_card()
    if "metals" in d.owned:
        with st.container(border=True):
            st.markdown(f"{wz.KIND_INFO['metals'][1]} **Złoto i srebro**")
            c1, c2 = st.columns(2)
            ui.bind(c1.number_input, "Wartość teraz (zł)", d, "metals_value", min_value=0.0, max_value=1e9, step=5_000.0, format="%.0f",
                    help="Ile dostał(a)byś dziś w skupie.")
            ui.bind(c2.number_input, "Dokupujesz co miesiąc (zł)", d, "metals_monthly", min_value=0.0, max_value=1e7, step=100.0,
                    format="%.0f")
    if "rental" in d.owned:
        with st.container(border=True):
            st.markdown(f"{wz.KIND_INFO['rental'][1]} **Mieszkanie na wynajem**")
            c1, c2 = st.columns(2)
            ui.bind(c1.number_input, "Czynsz od najemcy / mies. (zł)", d, "rent_gross", min_value=0.0, max_value=1e7, step=100.0,
                    format="%.0f")
            ui.bind(c2.number_input, "Koszty utrzymania / mies. (zł)", d, "rent_costs", min_value=0.0, max_value=1e7, step=50.0,
                    format="%.0f", help="Czynsz do wspólnoty, ubezpieczenie, drobne naprawy.")
            st.caption("Podatek (ryczałt 8,5%) i miesiąc bez najemcy co jakiś czas uwzględnimy automatycznie.")


def step_goal() -> None:
    st.subheader("Twój cel", anchor=False)
    st.caption("FIRE to moment, w którym Twoje inwestycje pokrywają wydatki i praca staje się wyborem, a nie koniecznością.")
    mode = ui.bind(st.segmented_control, "Jakie FIRE Cię interesuje?", d, "fire_mode", options=list(wz.MODE_INFO), required=True,
                   format_func=lambda m: f"{wz.MODE_INFO[m][0]}")
    name, icon, blurb = wz.MODE_INFO[mode]
    il.show(il.fire_types(mode, d.swr, d.retire_spending or d.expenses or 6_000.0, d.barista_income))
    st.info(f"**{name}.** {blurb}", icon=icon)

    c1, c2 = st.columns(2)
    with c1:
        ui.bind(st.slider, "W jakim wieku chcesz móc przestać pracować?", d, "fire_age", min_value=min(d.age + 1, 99),
                max_value=min(80, d.life_horizon - 1), format="%d lat")
        ui.bind(st.toggle, "Przejdę wcześniej, jeśli uzbieram", d, "stop_when_ready",
                help="Włączone: FIRE następuje w chwili osiągnięcia celu (najpóźniej w wieku 67 lat). "
                     "Wyłączone: zawsze w wybranym wieku.")
    with c2:
        ui.bind(st.number_input, "Ile chcesz wydawać miesięcznie po przejściu na FIRE?", d, "retire_spending", min_value=0.0,
                max_value=1e7, step=250.0, format="%.0f", icon=":material/beach_access:",
                help="W dzisiejszych złotych. Często trochę mniej niż teraz (np. bez raty kredytu, bez dojazdów).")
        st.button("Tyle, ile wydaję teraz", on_click=ui.set_value, args=("retire_spending", d.expenses), type="tertiary",
                  icon=":material/sync_alt:", key="ui_wz_same_spend")
    if mode == FireMode.BARISTA:
        c1, c2 = st.columns(2)
        ui.bind(c1.number_input, "Ile zarobisz z pracy na pół etatu / mies.?", d, "barista_income", min_value=0.0, max_value=1e6,
                step=250.0, format="%.0f")
        ui.bind(c2.number_input, "Do jakiego wieku chcesz tak pracować?", d, "barista_end_age", min_value=d.fire_age,
                max_value=100, step=1)

    st.markdown("**Emerytura z ZUS**")
    c1, c2 = st.columns(2)
    ui.bind(c1.number_input, "Szacowana emerytura na rękę / mies. (dzisiejsze zł)", d, "pension", min_value=0.0, max_value=1e6,
            step=100.0, format="%.0f", icon=":material/elderly:",
            help="Prognozę znajdziesz na PUE ZUS (eZUS) w informacji o stanie konta. Nie wiesz? Zostaw 2 500 zł – "
                 "to ostrożna wartość dla osób zarabiających średnio.")
    ui.bind(c2.number_input, "Od jakiego wieku?", d, "pension_age", min_value=55, max_value=75, step=1)
    if d.with_partner:
        c1, c2 = st.columns(2)
        ui.bind(c1.number_input, "Emerytura partnera / mies.", d, "partner_pension", min_value=0.0, max_value=1e6, step=100.0,
                format="%.0f")
        ui.bind(c2.number_input, "Od Twojego wieku…", d, "partner_pension_age", min_value=40, max_value=80, step=1,
                help="Wiek liczony według Twojego wieku, nie partnera.")
    with st.expander("Skąd wiadomo, ile trzeba zebrać?", icon=":material/help:"):
        il.show(il.rule_of_thumb(d.retire_spending or 6_000.0, d.swr))
        spend = d.retire_spending or 6_000.0
        st.markdown(f"**Ile trzeba zebrać?** Prosta reguła: roczne wydatki ÷ {fmt_pct(d.swr, 1)}. U Ciebie {fmt_money(spend)} "
                    f"miesięcznie = {fmt_money(12 * spend)} rocznie, więc cel to {fmt_money(12 * spend / d.swr)}. Z takiego portfela "
                    f"możesz co roku wypłacać ok. {fmt_pct(d.swr, 1)} (z korektą o inflację) i z dużym prawdopodobieństwem "
                    "pieniądze wystarczą na ok. 30 lat. Emerytura z ZUS zmniejsza to, co musi wypłacać portfel.")


def step_risk() -> None:
    st.subheader("Ryzyko i portfel", anchor=False)
    st.caption("Cztery pytania pomogą dobrać portfel, z którym będziesz spać spokojnie. Nie ma złych odpowiedzi.")
    with st.expander("Po co w ogóle inwestować, zamiast trzymać na koncie?", icon=":material/help:"):
        monthly = d.invest_total if d.invest_total >= 100 else 1_000.0
        il.show(il.snowball(monthly))
        st.caption(f"Procent składany: zyski zarabiają kolejne zyski. Przykład dla {fmt_money(monthly)} miesięcznie i 5% rocznie "
                   "ponad inflację (założenie ilustracyjne, nie prognoza). Wahania po drodze są ceną za ten wzrost, "
                   "dlatego poniżej dobieramy portfel do Twojej odporności na spadki.")
    for q, text, answers in wz.RISK_QUESTIONS:
        key = f"{ui.PREFIX}risk_{q}"
        if key not in st.session_state:
            st.session_state[key] = d.risk_answers.get(q)
        val = st.radio(text, range(len(answers)), format_func=lambda i, a=answers: a[i], key=key, index=None)
        if val is not None:
            d.risk_answers[q] = int(val)

    suggested = wz.suggested_profile(d)
    options = list(wz.RISK_PROFILES) + (["keep"] if d.start_from == "active" else [])
    labels = {k: p.label for k, p in wz.RISK_PROFILES.items()} | {"keep": "Obecny portfel"}
    pick_key = ui.PREFIX + "risk_choice"
    st.session_state[pick_key] = wz.chosen_profile(d)

    def _picked() -> None:
        d.risk_choice = st.session_state[pick_key]

    st.divider()
    if suggested:
        st.markdown(f"Na podstawie odpowiedzi proponuję portfel **{wz.RISK_PROFILES[suggested].label.lower()}**. "
                    "Możesz wybrać inny:")
    else:
        st.markdown("Odpowiedz na pytania powyżej albo od razu wybierz portfel:")
    choice = st.segmented_control("Portfel", options, format_func=lambda k: labels[k], key=pick_key, on_change=_picked,
                                  label_visibility="collapsed")
    if d.risk_choice and suggested and d.risk_choice != suggested:
        st.button("Wróć do propozycji", icon=":material/undo:", type="tertiary", key="ui_wz_risk_reset",
                  on_click=lambda: setattr(d, "risk_choice", None))
    if choice in wz.RISK_PROFILES:
        reasons = wz.profile_reasons(d) if choice == suggested else None
        preset_ui.profile_card(choice, BASE.market.data_source, reasons,
                               title=f"Twój portfel startowy: {wz.RISK_PROFILES[choice].label.lower()}")
        st.caption("To gotowy, prosty punkt wyjścia. Po zapisaniu planu możesz go dopracować w Konstruktorze portfela.")
    elif choice == "keep":
        st.caption("Zostawiamy skład portfela z obecnego scenariusza – zmienisz go w Konstruktorze portfela.")
    where_to_hold()


def where_to_hold() -> None:
    """IKZE / IKE / OKI as the 'wrapper' of the starting portfolio, with the effect on the FIRE age."""
    st.markdown("##### :material/account_balance_wallet: Gdzie trzymać ten portfel?")
    st.caption("Te same fundusze możesz kupować na zwykłym rachunku maklerskim albo w ramach kont z ulgą podatkową. "
               "IKZE, IKE i OKI nie są osobną inwestycją – to „opakowanie”, w którym trzymasz akcje, ETF-y czy obligacje, "
               "żeby nie płacić 19% podatku Belki od zysków.")
    own = wz.own_wrappers(d)
    if own:
        st.info("Uwzględniamy konta, które podano w kroku „Konta i inne aktywa”. Twoje wpłaty na nie są inwestowane "
                "w ten sam portfel startowy.", icon=ICONS["info"])
        rows = [(a.kind, a.owner, a.monthly_own) for a in own if a.monthly_own > 0]
        if d.main_contribution() > 0:
            rows.append(("taxable", "self", d.main_contribution()))
        preset_ui.wrapper_rows(rows, d.with_partner)
        return
    ui.bind(st.toggle, "Inwestuj przez IKZE, IKE i OKI (zalecane)", d, "wrappers",
            help="Rozkładamy kwotę, którą odkładasz co miesiąc, na konta z ulgą podatkową z uwzględnieniem limitów wpłat "
                 "i tego, od kiedy można z nich wypłacać.")
    if not d.wrappers:
        st.caption(f"Całość ({fmt_money(d.main_contribution())}/mies.) trafia na zwykły rachunek maklerski – "
                   "od zysków zapłacisz 19% podatku Belki.")
        return
    choice = None
    if not wz.blocking(d):
        try:
            nominal, _ = _market_return(d)
            choice = _bridge_choice(d.model_dump_json(exclude={"bridge_account"}), BASE.model_dump_json(), nominal)
            d.bridge_account = choice.bridge_account
        except (ValidationError, ValueError):
            choice = None
    plan = wz.wrapper_plan(d, BASE)
    if not plan.rows:
        return
    preset_ui.wrapper_rows([(r.kind, r.owner, r.monthly) for r in plan.rows], d.with_partner)
    where = "na OKI" if d.bridge_account == "oki" else "na zwykłym rachunku maklerskim"
    if plan.bridge_years:
        st.caption(f"Planujesz FIRE w wieku {d.fire_age} lat, a z IKE bez podatku wypłacisz od 60. roku życia. "
                   f"Na {wz.years_word(plan.bridge_years)} przerwy potrzebujesz pieniędzy dostępnych od ręki, dlatego ok. "
                   f"{fmt_pct(plan.accessible_share, 0)} wpłat trzymamy {where}, a resztę na kontach emerytalnych.")
    else:
        st.caption(f"Planujesz FIRE po 60. roku życia, więc najpierw wykorzystujemy limity IKZE i IKE, a nadwyżkę trzymamy {where}.")
    if choice is None:
        return
    ages = choice.fire_age
    other = "taxable" if d.bridge_account == "oki" else "oki"
    if ages[d.bridge_account] is not None and ages[other] is not None and d.bridge_account in plan.by_kind():
        st.caption(f"Dlaczego {where.removeprefix('na ')}? Policzyliśmy oba warianty: FIRE w wieku {fmt_age(ages[d.bridge_account])} "
                   f"zamiast {fmt_age(ages[other])}. OKI nie płaci Belki, ale co roku płaci podatek od wartości konta – "
                   "przy dużych kwotach trzymanych latami zwykły rachunek bywa korzystniejszy.")
    with_acc, without = ages[d.bridge_account], ages["none"]
    if with_acc is not None and without is not None and without - with_acc >= 0.05:
        st.success(f"Dzięki kontom z ulgą podatkową FIRE możliwe w wieku **{fmt_age(with_acc)}** zamiast {fmt_age(without)} "
                   f"przy wszystkim na zwykłym rachunku (o {years_pl(round(without - with_acc, 1))} wcześniej).",
                   icon=":material/savings:")
    elif with_acc is not None and without is not None:
        st.caption(f"Wiek FIRE z kontami: {fmt_age(with_acc)}, wszystko na zwykłym rachunku: {fmt_age(without)}. Zysk z ulg "
                   "widać głównie po FIRE – wypłaty z IKE, IKZE i OKI są nieopodatkowane lub opodatkowane niżej.")


@st.cache_data(show_spinner=False, max_entries=32)
def _bridge_choice(draft_json: str, base_json: str, nominal: float | None) -> wz.WrapperChoice:
    return wz.choose_bridge_account(wz.WizardDraft.model_validate_json(draft_json), Scenario.model_validate_json(base_json), nominal)


def step_events() -> None:
    st.subheader("Duże wydarzenia w przyszłości", anchor=False)
    st.caption("Duże wydatki i wpływy zmieniają plan. Zaznacz te, których się spodziewasz – kwoty możesz poprawić.")
    tmpl_key = ui.PREFIX + "event_templates"
    if tmpl_key not in st.session_state:
        st.session_state[tmpl_key] = [e.template for e in d.events if e.template != "custom"]
    selected = st.pills("Co Cię czeka?", list(wz.EVENT_TEMPLATES), selection_mode="multi", key=tmpl_key,
                        format_func=lambda k: wz.EVENT_TEMPLATES[k]["name"].split(" (")[0])
    wz.sync_events(d, selected)
    for e in d.events:
        icon = wz.EVENT_TEMPLATES.get(e.template, {}).get("icon", ":material/event:")
        sign = "Wpływ" if e.category == "inflow" else "Wydatek"
        with st.container(border=True):
            with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
                st.markdown(f"{icon} **{e.name}** · :{'green' if e.category == 'inflow' else 'orange'}-badge[{sign}]")
                if e.template == "custom" and st.button("", icon=ICONS["delete"], key=f"ui_wz_evdel_{e.uid}", type="tertiary",
                                                        help="Usuń"):
                    d.events = [x for x in d.events if x.uid != e.uid]
                    st.rerun()
            cols = st.columns(3 if e.recurring else 2)
            ui.bind(cols[0].number_input, "W jakim wieku?" if not e.recurring else "Od wieku", e, "age", key=f"ev_{e.uid}_age",
                    min_value=d.age, max_value=d.life_horizon - 1, step=1)
            ui.bind(cols[1].number_input, "Kwota rocznie (zł)" if e.recurring else "Kwota (zł)", e, "amount", key=f"ev_{e.uid}_amt",
                    min_value=0.0, max_value=1e9, step=1_000.0, format="%.0f")
            if e.recurring:
                ui.bind(cols[2].number_input, "Do wieku", e, "end_age", key=f"ev_{e.uid}_end", min_value=e.age,
                        max_value=d.life_horizon - 1, step=1)
    if st.button("Dodaj własne wydarzenie", icon=":material/add:", key="ui_wz_add_ev"):
        ui.add_event_dialog()


def _summary_card(col, step_key: str, lines: list[str]) -> None:
    s = wz.STEP_BY_KEY[step_key]
    with col.container(border=True, height="stretch"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.markdown(f"{s.icon} **{s.short}**")
            st.button("", key=f"ui_wz_edit_{step_key}", type="tertiary", icon=ICONS["edit"], on_click=ui.go, args=(step_key,),
                      help=f"Zmień: {s.title}")
        st.markdown("  \n".join(lines))


def _held_summary() -> str:
    plan = wz.wrapper_plan(d, BASE)
    if plan.applies:
        return "Przez " + ", ".join(f"{preset_ui.WRAPPER_LABELS[k]} {fmt_money(v)}" for k, v in plan.by_kind().items())
    if wz.own_wrappers(d):
        return "Przez Twoje konta IKE/IKZE/OKI"
    return "Na zwykłym rachunku maklerskim"


def step_summary() -> None:
    st.subheader("Sprawdź i zapisz", anchor=False)
    st.caption("Ołówkiem wrócisz do dowolnego kroku. Nic jeszcze nie zostało zapisane.")
    prof = wz.chosen_profile(d)
    cards = [
        ("o-tobie", [f"{years_pl(d.age)}" + (f", partner {years_pl(d.partner_age)}" if d.with_partner else ", planujesz sam(a)"),
                     "Własna firma" if d.self_employed else "Bez własnej firmy"]),
        ("budzet", [f"Dochód {fmt_money(d.income)}, wydatki {fmt_money(d.expenses)}",
                    f"Inwestujesz {fmt_money(d.invest_total)} ({fmt_pct(d.savings_rate, 0)} dochodu)"]),
        ("majatek", [f"Odłożone: {fmt_money(d.savings)}"]
         + ([", ".join(wz.KIND_INFO[k][0] for k in d.owned)] if d.mode == "full" and d.owned else [])),
        ("cel", [f"{wz.MODE_INFO[d.fire_mode][0]} FIRE w wieku {d.fire_age} lat",
                 f"Wydatki po FIRE {fmt_money(d.retire_spending)}/mies., ZUS {fmt_money(d.pension)} od {d.pension_age} lat"]),
        ("ryzyko", [f"Portfel: {wz.RISK_PROFILES[prof].label.lower()}" if prof in wz.RISK_PROFILES else
                    ("Portfel: bez zmian" if prof == "keep" else "Portfel domyślny – nie wybrano profilu"),
                    _held_summary()]),
    ]
    if d.mode == "full":
        n_bonds = len(d.active_bonds())
        cards.insert(3, ("konta", [f"{len(d.active_accounts())} kont" + (f" i {n_bonds} × obligacje" if n_bonds else "")
                                   + f", wpłaty {fmt_money(d.own_on_accounts())}/mies."]
                         if d.owned else ["Brak dodatkowych kont"]))
        cards.append(("wydarzenia", [e.name for e in d.events][:3] or ["Bez dużych wydarzeń"]))
    cards = [c for c in cards if c[0] in keys]
    for i in range(0, len(cards), 2):
        cols = st.columns(2)
        for col, (k, lines) in zip(cols, cards[i:i + 2]):
            _summary_card(col, k, lines)

    with st.expander("Ustawienia zaawansowane (możesz pominąć)", icon=ICONS["settings"]):
        c1, c2, c3 = st.columns(3)
        infl_opts = [x / 1000 for x in range(15, 65, 5)]
        swr_opts = [0.030, 0.035, 0.040, 0.045, 0.050]
        d.inflation, d.swr = nearest(infl_opts, d.inflation), nearest(swr_opts, d.swr)
        ui.bind(c1.select_slider, "Inflacja rocznie", d, "inflation", options=infl_opts, format_func=lambda x: fmt_pct(x, 1),
                help="Średni wzrost cen. Cel NBP to 2,5%; przyjmujemy ostrożnie 3%.")
        ui.bind(c2.select_slider, "Bezpieczna stopa wypłat", d, "swr", options=swr_opts,
                format_func=lambda x: fmt_pct(x, 1), help="Jaki procent portfela wypłacasz w pierwszym roku po FIRE. "
                                                         "Mniej = bezpieczniej, ale potrzebujesz większego kapitału.")
        ui.bind(c3.number_input, "Planuj do wieku", d, "life_horizon", min_value=max(d.fire_age + 1, 60), max_value=110, step=1)

    blockers = wz.blocking(d)
    for i in wz.issues(d):
        (st.error if i.level == "error" else st.warning)(f"{wz.STEP_BY_KEY[i.step].title}: {i.text}", icon=ICONS["warning"])

    with st.container(border=True):
        ui.bind(st.text_input, "Nazwa planu", d, "name", max_chars=80)
        if not state.user().persisted:
            st.caption("Jako gość zapiszesz plan w bieżącej sesji. Po obliczeniach możesz pobrać go jako plik JSON.")
        target_opts = ["replace", "new"] if d.start_from == "active" and d.base_id in state.scenarios() else ["new"]
        base_name = state.scenarios()[d.base_id].name if "replace" in target_opts else ""
        target = st.radio("Gdzie zapisać?", target_opts, horizontal=True, key="ui_wz_target",
                          format_func={"new": "Jako nowy scenariusz", "replace": f"Zastąp scenariusz „{base_name}”"}.get)
        run_mc = st.toggle("Policz też szanse powodzenia (symulacja 2 000 scenariuszy rynkowych, kilkanaście sekund)", value=True,
                           key="ui_wz_mc")
        if st.button("Zapisz mój plan", type="primary", icon=ICONS["save"], disabled=bool(blockers), key="ui_wz_save",
                     width="stretch"):
            save_plan(target, run_mc)


def save_plan(target: str, run_mc: bool) -> None:
    with st.status("Zapisuję Twój plan…", expanded=True) as status:
        st.write(":material/fact_check: Sprawdzam odpowiedzi")
        try:
            if d.wrappers and not wz.own_wrappers(d):  # answers may have changed since the risk step
                d.bridge_account = _bridge_choice(d.model_dump_json(exclude={"bridge_account"}), BASE.model_dump_json(),
                                                  _market_return(d)[0]).bridge_account
            s = wz.build_scenario(d, BASE)
        except (ValidationError, ValueError) as exc:
            status.update(label="Nie udało się utworzyć planu", state="error")
            st.error(f"Coś się nie zgadza: {exc}")
            return
        if target == "new":
            s = s.model_copy(update={"id": uuid.uuid4().hex[:10]})
            state.add(s)
        else:
            state.save(s, None)
            state.set_active(s.id)
        st.query_params["scenariusz"] = s.name
        st.write(":material/database: Wczytuję dane rynkowe")
        ctx = analytics.get_context(s)
        result: dict = {"scenario_id": s.id}
        if not ctx.ok:
            status.update(label="Plan zapisany, ale brakuje danych rynkowych", state="error", expanded=True)
            st.warning(f"{ctx.error} Plan jest zapisany – dane możesz zmienić przyciskiem „Dane” w panelu bocznym.")
            w["result"] = result
            return
        st.write(":material/route: Liczę ścieżkę do celu")
        proj = analytics.deterministic(ctx)
        result.update(fire_age=proj.fire_age, capital=proj.target.capital)
        if run_mc:
            st.write(":material/casino: Symuluję 2 000 możliwych przyszłości rynku")
            bar = st.progress(0.0)
            mc = analytics.run_monte_carlo(ctx, lambda f, t: bar.progress(min(f, 1.0), text=t))
            state.store_result(s, "montecarlo", mc)
            result["p_success"] = mc["summary"]["p_success"]
            result["p_fire"] = mc["summary"]["p_fire_by_target_age"]
        status.update(label="Plan gotowy", state="complete", expanded=False)
    w["result"] = result
    d.start_from, d.base_id = "active", s.id  # further edits can overwrite the saved plan
    st.session_state.pop("ui_wz_target", None)
    state.mark_wizard_seen()
    st.balloons()
    toast = f"Zapisano plan „{s.name}”." if state.user().persisted else f"Zapisano plan „{s.name}” w tej sesji."
    st.toast(toast, icon=":material/celebration:")
    st.rerun()


def result_view() -> None:
    r = w["result"]
    s = state.scenarios().get(r["scenario_id"])
    if s is None:
        st.info("Ten plan został już usunięty.")
        if st.button("Zacznij nowy plan", icon=":material/restart_alt:", key="ui_wz_restart_gone"):
            del st.session_state[ui.WIZARD]
            ui.welcome_dialog()
        return
    st.subheader(f":material/celebration: Plan „{s.name}” jest gotowy", anchor=False)
    if not state.user().persisted:
        st.info("Plan jest zapisany w tej sesji. Pobierz go przed odświeżeniem strony, zamknięciem karty lub zalogowaniem się.")
        st.download_button("Pobierz plan (JSON)", to_json([s]).encode("utf-8"), "fire_lab_moj_plan.json",
                           "application/json", icon=ICONS["download"])
    st.caption("Liczby poniżej policzono na danych rynkowych wybranego źródła (w trybie demo – syntetycznych).")
    if "capital" in r:
        c1, c2, c3 = st.columns(3)
        c1.metric("Potrzebny kapitał", fmt_money(r["capital"], compact=True), border=True,
                  help="Ile trzeba zgromadzić (w dzisiejszych złotych), żeby portfel pokrywał wydatki.")
        c2.metric("Możliwy wiek FIRE", fmt_age(r["fire_age"]) if r["fire_age"] else "poza horyzontem", border=True,
                  delta=f"cel: {s.profile.fire_age} lat", delta_color="off", delta_arrow="off")
        if "p_success" in r:
            c3.metric("Szansa powodzenia planu", fmt_pct(r["p_success"], 0), border=True,
                      help="Odsetek ścieżek, na których osiągasz wymagany kapitał do rozpoczęcia wypłat, "
                           "kapitał się nie wyczerpuje i w każdym miesiącu pokrywasz co najmniej minimalne wydatki.")
        else:
            c3.metric("Szansa powodzenia planu", "—", border=True, delta="nie liczono", delta_color="off", delta_arrow="off")
    p_ok = r.get("p_success")
    if p_ok is not None:
        if p_ok >= 0.85:
            st.success("Plan wygląda solidnie – w zdecydowanej większości symulowanych przyszłości pieniądze wystarczają.",
                       icon=":material/verified:")
        elif p_ok >= 0.6:
            st.warning("Plan jest możliwy, ale wrażliwy na złe lata na giełdzie. Rozważ wyższe wpłaty, późniejszy wiek FIRE "
                       "albo niższe wydatki po FIRE.", icon=ICONS["warning"])
        else:
            st.error("Przy tych założeniach plan raczej się nie uda. Popraw go – zmiany zapiszesz w tym samym scenariuszu.",
                     icon=":material/report:")
        if p_ok < 0.85:
            with st.container(horizontal=True, gap="small"):
                st.button("Zmień cel", icon=":material/flag:", on_click=ui.go, args=("cel",), key="ui_wz_fix_goal")
                st.button("Zmień budżet", icon=":material/payments:", on_click=ui.go, args=("budzet",), key="ui_wz_fix_budget")
    portfolio_next_step(s)
    st.markdown("**Co dalej?**")
    with st.container(horizontal=True, gap="small"):
        st.page_link("views/portfolio_builder.py", label="Konstruktor portfela", icon=ICONS["portfolio"])
        st.page_link("views/command_center.py", label="Zobacz podsumowanie", icon=ICONS["home"])
        st.page_link("views/risk_lab.py", label="Szanse i ryzyko", icon=ICONS["risk"])
        st.page_link("views/post_fire.py", label="Życie po FIRE", icon=ICONS["post_fire"])
        st.page_link("views/methodology.py", label="Jak to liczymy", icon=ICONS["methodology"])
    if st.button("Zacznij nowy plan", icon=":material/restart_alt:", key="ui_wz_restart"):
        del st.session_state[ui.WIZARD]
        ui.welcome_dialog()


def portfolio_next_step(s: Scenario) -> None:
    """Bridge to the portfolio builder: what was chosen, why, and one clear next step."""
    pf = s.portfolio
    st.markdown("**Twój portfel startowy**")
    if pf.preset in wz.RISK_PROFILES:
        reasons = wz.profile_reasons(d) if pf.preset == pf.suggested_preset else None
        preset_ui.profile_card(pf.preset, s.market.data_source, reasons,
                               title=f"Portfel {wz.RISK_PROFILES[pf.preset].label.lower()}")
        text = ("Obliczenia powyżej zakładają właśnie ten portfel. W Konstruktorze zobaczysz jego ryzyko, porównasz go "
                "z pozostałymi gotowymi portfelami albo zoptymalizujesz wagi.")
    else:
        st.caption("Zostawiliśmy skład portfela z poprzedniego scenariusza.")
        text = "W Konstruktorze sprawdzisz jego ryzyko albo zamienisz go na gotowy portfel dobrany do Twoich odpowiedzi."
    rows = preset_ui.scenario_wrappers(s)
    if rows:
        with st.expander("Gdzie trzymasz ten portfel – miesięczne wpłaty", icon=":material/account_balance_wallet:",
                         expanded=any(k != "taxable" for k, _, _ in rows)):
            preset_ui.wrapper_rows(rows, s.household.joint_planning)
    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
        st.markdown(text, width="stretch")
        if st.button("Dopracuj portfel", type="primary", icon=":material/arrow_forward:", icon_position="right",
                     key="ui_wz_to_portfolio", width="content"):
            st.switch_page("views/portfolio_builder.py")


# =========================================================================== live preview


STORED_SOURCES = ("yfinance", "demo", "snapshot", "csv")


def _market_return(dd: wz.WizardDraft) -> tuple[float | None, str]:
    """Geometric nominal return of the chosen portfolio from offline market data (same estimate the app uses later)."""
    if BASE.market.data_source not in STORED_SOURCES:
        return None, "assumed"
    try:
        ctx = analytics.get_context(wz.build_scenario(dd, BASE))
    except (ValidationError, ValueError):
        return None, "assumed"
    if not ctx.ok:
        return None, "assumed"
    return float(ctx.stats["geometric_nominal"]), "data"


@st.cache_data(show_spinner=False, max_entries=64)
def _projection(draft_json: str, base_json: str, nominal: float | None):
    dd = wz.WizardDraft.model_validate_json(draft_json)
    base = Scenario.model_validate_json(base_json)
    p = wz.quick_projection(dd, base, nominal)
    t = p.table
    dec = t[(t["phase"] == "Dekumulacja") & (t["wealth_real"] <= 1.0)]
    lasts_to = None if dec.empty else float(dec["age"].iloc[0])
    return t[["age", "wealth_real", "target_real", "phase"]].copy(), p.fire_age, p.target.capital, p.target.explanation, lasts_to


@st.cache_data(show_spinner=False, max_entries=32)
def _needed_monthly(draft_json: str, base_json: str, nominal: float | None) -> float | None:
    """Smallest monthly investment that reaches the goal by the target age (bisection on the same model)."""
    dd = wz.WizardDraft.model_validate_json(draft_json)
    base = Scenario.model_validate_json(base_json)
    accounts = dd.own_on_accounts()

    def reaches(total: float) -> bool:
        trial = dd.model_copy(update={"invest_total": total, "income": max(dd.income, dd.expenses + total + 1)})
        fa = wz.quick_projection(trial, base, nominal).fire_age
        return fa is not None and fa <= dd.fire_age + 1e-6

    hi = 100_000.0 + accounts
    if not reaches(hi):
        return None
    lo = accounts
    if reaches(lo):
        return lo
    for _ in range(12):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if reaches(mid) else (mid, hi)
    return round(hi, -1)


def preview() -> None:
    with st.container(border=True):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.markdown("**:material/insights: Twój plan na żywo**")
            st.badge("aktualizuje się na bieżąco", color="gray", icon=":material/bolt:")
        if wz.blocking(d):
            st.info("Podgląd pojawi się, gdy poprawisz zaznaczone pola.", icon=ICONS["info"])
            return
        dj, bj = d.model_dump_json(), BASE.model_dump_json()
        try:
            nominal, basis = _market_return(d)
            table, fire_age, capital, explanation, lasts_to = _projection(dj, bj, nominal)
        except (ValidationError, ValueError) as exc:
            st.info(f"Podgląd chwilowo niedostępny: {exc}", icon=ICONS["info"])
            return
        st.metric("Potrzebujesz zgromadzić", fmt_money(capital, compact=True), help=explanation, border=False)
        if fire_age is not None:
            diff = fire_age - d.fire_age
            delta = ("dokładnie w celu" if abs(diff) < 0.05 else
                     f"{years_pl(round(abs(diff), 1))} {'przed celem' if diff < 0 else 'po celu'}")
            st.metric("Możesz przejść na FIRE w wieku", fmt_age(fire_age), delta=delta,
                      delta_color="off" if abs(diff) < 0.05 else ("normal" if diff < 0 else "inverse"),
                      delta_arrow="off" if abs(diff) < 0.05 else ("up" if diff < 0 else "down"))
        else:
            st.metric("Możesz przejść na FIRE w wieku", "później niż 67 lat", delta="zwiększ wpłaty lub obniż wydatki",
                      delta_color="inverse", delta_arrow="off")
        now = float(table["wealth_real"].iloc[0])
        st.progress(min(now / capital, 1.0) if capital else 1.0, text=f"Masz już {fmt_pct(now / capital if capital else 1, 0)} celu")
        if d.goal == "how_much":
            need = _needed_monthly(dj, bj, nominal)
            if need is None:
                st.warning("Przy tym wieku FIRE cel jest poza zasięgiem nawet przy bardzo wysokich wpłatach.", icon=ICONS["warning"])
            else:
                gap = need - d.invest_total
                st.metric(f"Aby zdążyć na {d.fire_age} lat, odkładaj", f"{fmt_money(need)} / mies.",
                          delta=(f"o {fmt_money(abs(gap))} {'więcej' if gap > 0 else 'mniej'} niż teraz" if abs(gap) >= 10 else "tyle, ile teraz"),
                          delta_color="inverse" if gap > 0 else "normal", delta_arrow="off")
        if d.goal == "enough" or lasts_to is not None:
            st.metric("Pieniądze wystarczą", f"do {years_pl(round(lasts_to))}" if lasts_to else f"do końca planu ({d.life_horizon} lat)",
                      delta="za krótko" if lasts_to else "z zapasem", delta_color="inverse" if lasts_to else "normal",
                      delta_arrow="off")
        fig = accumulation_chart(table, capital, fire_age, height=230)
        fig.update_layout(showlegend=False, margin=dict(l=4, r=4, t=8, b=4))
        fig.update_yaxes(title=None)
        show_chart(fig, config={"displayModeBar": False}, key="ui_wz_preview_chart")
        if basis == "data":
            real = (1 + nominal) / (1 + d.inflation) - 1
            src = "syntetycznych danych demo" if BASE.market.data_source == "demo" else "zapisanych danych rynkowych"
            st.caption(f"Ścieżka mediany: portfel rośnie o {fmt_pct(real, 1)} rocznie ponad inflację (oszacowane na {src}), "
                       f"minus koszty {fmt_pct(BASE.portfolio.management_fee, 1)}. Szanse powodzenia policzymy przy zapisie.")
        else:
            st.caption(f"Zakładamy {fmt_pct(wz.preview_return(d), 1)} realnego zwrotu rocznie dla wybranego portfela "
                       f"(bez danych offline), koszty {fmt_pct(BASE.portfolio.management_fee, 1)} i inflację "
                       f"{fmt_pct(d.inflation, 1)}. Dokładne liczby policzymy przy zapisie na danych rynkowych.")


# =========================================================================== page

STEP_VIEWS = {
    "o-tobie": step_about, "budzet": step_budget, "majatek": step_assets, "konta": step_accounts,
    "cel": step_goal, "ryzyko": step_risk, "wydarzenia": step_events, "podsumowanie": step_summary,
}

stepper()
if step.key == "podsumowanie" and w.get("result"):
    with st.container(border=True):
        result_view()
    st.stop()
main, side = st.columns([3, 2], gap="large")
with main:
    with st.container(border=True):
        STEP_VIEWS[step.key]()
        if step.key != "podsumowanie":
            step_issues()
    nav_buttons()
with side:
    preview()
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Zacznij od nowa", icon=":material/restart_alt:", type="tertiary", key="ui_wz_reset",
                     help="Porzuca odpowiedzi z kreatora (zapisane scenariusze zostają)."):
            del st.session_state[ui.WIZARD]
            st.query_params.pop("krok", None)
            ui.welcome_dialog()
