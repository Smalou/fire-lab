"""Streamlit AppTest smoke and interaction tests (within what the framework supports)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PAGES = ["views/command_center.py", "views/planner.py", "views/household.py", "views/portfolio_builder.py", "views/strategy_lab.py",
         "views/risk_lab.py", "views/post_fire.py", "views/scenarios.py", "views/methodology.py", "views/profile.py",
         "views/under_the_hood.py"]
DASHBOARD_PROBABILITIES = ("Powodzenie planu", "Cel w docelowym wieku", "Pokrycie wydatków", "Utrzymanie kapitału")


def _click(at: AppTest, label: str) -> AppTest:
    for b in at.button:
        if b.label == label:
            b.click()
            return at.run()
    raise AssertionError(f"Brak przycisku „{label}”: {[b.label for b in at.button]}")


def _ok(at: AppTest) -> None:
    assert not at.exception, [e.message for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def _dashboard_probabilities(at: AppTest) -> list[str]:
    values = {m.label: m.value for m in at.metric}
    return [values[label] for label in DASHBOARD_PROBABILITIES]


@pytest.fixture(scope="module")
def app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=300).run()


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(app, page):
    app.switch_page(page).run()
    _ok(app)
    assert app.title, "strona bez tytułu"


def test_polish_navigation_titles(app):
    app.switch_page("views/command_center.py").run()
    assert app.title[0].value.startswith("Centrum dowodzenia")
    labels = [m.label for m in app.metric]
    assert "Wymagany kapitał FIRE" in labels and "Zmienność portfela" in labels


def test_probabilities_hidden_until_computed(app):
    app.switch_page("views/command_center.py").run()
    assert _dashboard_probabilities(app) == ["—"] * 4


def test_full_workflow(app):
    app.switch_page("views/planner.py").run()
    _ok(_click(app, "Zatwierdź parametry planu"))
    app.switch_page("views/strategy_lab.py").run()
    _ok(_click(app, "Porównaj strategie na danych z przeszłości"))
    assert app.dataframe, "brak tabeli wyników backtestu"
    app.switch_page("views/risk_lab.py").run()
    _ok(_click(app, "Sprawdź szanse planu"))
    vals = {m.label: m.value for m in app.metric}
    assert vals["Pieniądze wystarczyły do końca"].endswith("%")
    app.switch_page("views/post_fire.py").run()
    _ok(_click(app, "Zapisz i porównaj strategie"))
    app.switch_page("views/command_center.py").run()
    _ok(app)
    assert all(v.endswith("%") for v in _dashboard_probabilities(app))


def test_portfolio_change_marks_results_stale(app):
    app.switch_page("views/portfolio_builder.py").run()
    seg = next(x for x in app.button_group if x.key == "ui_pf_method")
    seg.set_value("min_variance")
    _ok(_click(app, "Wyznacz i zatwierdź portfel"))
    app.switch_page("views/command_center.py").run()
    assert _dashboard_probabilities(app) == ["—"] * 4, "wyniki MC powinny być nieaktualne po zmianie portfela"
    app.switch_page("views/risk_lab.py").run()
    assert any("nieaktualne" in w.value for w in app.warning)


def test_presentation_toggle_does_not_invalidate(app):
    app.switch_page("views/risk_lab.py").run()
    _ok(_click(app, "Sprawdź szanse planu"))
    app.switch_page("views/planner.py").run()
    app.toggle(key="ui_planner_nominal").set_value(True).run()
    _ok(app)
    app.switch_page("views/risk_lab.py").run()
    assert not any("nieaktualne" in w.value for w in app.warning)


def test_scenario_clone_and_export(app):
    app.switch_page("views/scenarios.py").run()
    n = len(app.session_state["scenarios"])
    _ok(_click(app, "Klonuj"))
    assert len(app.session_state["scenarios"]) == n + 1


def test_custom_capital_is_used_on_first_decumulation_run():
    from services import state

    at = AppTest.from_file(APP, default_timeout=300).run().switch_page("views/post_fire.py").run()
    sid = at.session_state[state.ACTIVE]
    key = f"ui_pf_custom_cap_{sid}"
    assert key not in [w.key for w in at.number_input]
    at.radio(key="ui_cap_mode").set_value("custom").run()
    assert not at.number_input(key=key).disabled
    at.number_input(key=key).set_value(432_100.0)
    _ok(_click(at, "Zapisz i porównaj strategie"))

    assert at.session_state[state.RESULTS][(sid, "decumulation")]["data"]["start_capital"] == 432_100.0


def test_compare_portfolios_in_both_phases():
    from services import state

    at = AppTest.from_file(APP, default_timeout=300).run().switch_page("views/scenarios.py").run()
    sid = at.session_state[state.ACTIVE]
    fingerprint = at.session_state[state.SCENARIOS][sid].fingerprint("portfolio", "profile", "withdrawal")
    at.multiselect(key="ui_sc_compare").set_value([]).run()
    _ok(_click(at, "Porównaj portfele przed FIRE i po FIRE"))

    result = at.session_state[state.RESULTS][(sid, "portfolio_phases")]["data"]
    assert len(result["rows"]) == 3 and not result["errors"]
    assert at.session_state[state.SCENARIOS][sid].fingerprint("portfolio", "profile", "withdrawal") == fingerprint
    table = next(df.value for df in at.dataframe if "Pokrycie wydatków po FIRE" in df.value)
    assert len(table) == 3 and table["Pokrycie wydatków po FIRE"].between(0, 1).all()


def test_household_scenario_end_to_end():
    at = AppTest.from_file(APP, default_timeout=300).run()
    box = next(x for x in at.selectbox if x.label == "Aktywny scenariusz")
    assert "Rodzina z kontami" in box.options[4]
    box.select_index(4).run()
    at.switch_page("views/household.py").run()
    _ok(at)
    labels = [m.label for m in at.metric]
    assert "Pomost do odblokowania kont" in labels and "Majątek netto dziś" in labels
    assert any("Obligacje skarbowe – średnia roczna stopa zwrotu" in m.value for m in at.markdown)
    assert any("Obligacje EDO · Małżonek" in str(df.value.values) for df in at.dataframe)
    at.switch_page("views/risk_lab.py").run()
    _ok(_click(at, "Sprawdź szanse planu"))
    vals = {m.label: m.value for m in at.metric}
    assert "P(luki płynnościowej)" in vals
    at.switch_page("views/post_fire.py").run()
    _ok(_click(at, "Zapisz i porównaj strategie"))


def test_backtest_adjusts_window_to_58_common_months(monkeypatch):
    from services import analytics, state

    original = analytics.get_context

    def short_history(scenario):
        ctx = original(scenario)
        ctx.returns = ctx.returns.tail(58)
        return ctx

    at = AppTest.from_file(APP, default_timeout=300).run()
    monkeypatch.setattr(analytics, "get_context", short_history)
    at.switch_page("views/strategy_lab.py").run()
    window = next(w for w in at.number_input if w.label == "Okno estymacji (mies.)")
    assert window.value == window.max == 46
    _ok(_click(at, "Porównaj strategie na danych z przeszłości"))
    sid = at.session_state[state.ACTIVE]
    payload = at.session_state[state.RESULTS][(sid, "backtest")]["data"]
    assert not payload["errors"] and len(payload["results"]) == 8
    assert all(len(r.twr_returns) == 12 for r in payload["results"].values())


def test_portfolio_adds_a_custom_yahoo_ticker(monkeypatch):
    from core.models import CustomTicker, Scenario
    from services import analytics, state

    at = AppTest.from_file(APP, default_timeout=300).run()
    sid = at.session_state[state.ACTIVE]
    scenario = at.session_state[state.SCENARIOS][sid]
    scenario.market.data_source = "yfinance"
    seen = []
    monkeypatch.setattr(analytics, "check_yahoo_ticker", lambda *args: seen.append(args))
    monkeypatch.setattr(analytics, "get_context", lambda s: analytics.Context(s, error="Test bez danych rynkowych"))
    at.switch_page("views/portfolio_builder.py").run()
    next(w for w in at.text_input if w.label == "Ticker Yahoo Finance").set_value(" xtb.wa ")
    next(w for w in at.selectbox if w.label == "Waluta notowania").set_value("PLN")
    _click(at, "Sprawdź dane i dodaj do portfela")
    assert not at.exception
    saved = at.session_state[state.SCENARIOS][sid]
    assert seen == [("XTB.WA", "PLN", saved.market.base_currency)]
    assert saved.portfolio.assets[-1] == "XTB.WA"
    assert sum(saved.portfolio.weights) == pytest.approx(1)
    restored = Scenario.model_validate_json(saved.model_dump_json())
    assert restored.market.custom_tickers["XTB.WA"] == CustomTicker(currency="PLN", asset_class="pl_equity")
