"""Setup wizard: answer -> scenario translation and an end-to-end AppTest walk-through."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.models import FireMode, RetirementRule
from services import wizard as wz
from services.scenarios import default_scenarios

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture
def base():
    return default_scenarios()[0]


def test_quick_mode_skips_detail_steps():
    keys = [s.key for s in wz.steps_for(wz.WizardDraft(mode="quick"))]
    assert "konta" not in keys and "wydarzenia" not in keys
    full = wz.WizardDraft(mode="full")
    assert "konta" not in [s.key for s in wz.steps_for(full)], "accounts step only when something is owned"
    full.owned = ["ike"]
    assert [s.key for s in wz.steps_for(full)] == [s.key for s in wz.STEPS]


def test_build_scenario_maps_plain_answers(base):
    d = wz.WizardDraft(age=35, fire_age=52, income=12_000, expenses=7_000, invest_total=3_000, savings=80_000,
                       retire_spending=6_500, pension=2_000, fire_mode=FireMode.LEAN, stop_when_ready=True, wrappers=False)
    s = wz.build_scenario(d, base)
    p = s.profile
    assert (p.current_age, p.fire_age, p.initial_capital, p.monthly_contribution) == (35, 52, 80_000, 3_000)
    assert p.retirement_monthly_expenses == 6_500 and s.fire.mode == FireMode.LEAN
    assert s.fire.retirement_rule == RetirementRule.WHEN_TARGET_REACHED
    assert s.fire.incomes[0].monthly_amount == 2_000
    assert s.household.enabled and s.household.main_account_taxable, "wizard plans always model Belka on the main account"


def test_account_contributions_come_out_of_the_monthly_total(base):
    d = wz.WizardDraft(mode="full", invest_total=2_000, owned=["ike", "ppk"], wrappers=False)
    wz.sync_accounts(d)
    ike = next(a for a in d.accounts if a.kind == "ike")
    ike.monthly_own = 1_200
    ppk = next(a for a in d.accounts if a.kind == "ppk")
    s = wz.build_scenario(d, base)
    assert s.household.enabled and {a.kind for a in s.household.accounts} == {"ike", "ppk"}
    assert s.profile.monthly_contribution == pytest.approx(2_000 - 1_200 - ppk.monthly_own)
    d.owned = ["ppk"]  # unticking a type removes its accounts from the plan
    assert {a.kind for a in wz.build_scenario(d, base).household.accounts} == {"ppk"}


def test_risk_questionnaire_and_presets(base):
    d = wz.WizardDraft(age=30, fire_age=55)
    assert wz.suggested_profile(d) is None
    d.risk_answers = {"drop": 0, "priority": 3, "experience": 3, "cushion": 3}
    assert wz.suggested_profile(d) == "zrownowazony", "panic sellers are capped at balanced"
    d.risk_answers = {"drop": 3, "priority": 3, "experience": 3, "cushion": 3}
    assert wz.suggested_profile(d) == "dynamiczny"
    for key in wz.RISK_PROFILES:
        for source in ("demo", "yfinance"):
            w = wz.preset_portfolio(key, source)
            assert sum(w.values()) == pytest.approx(1.0) and len(w) >= 4
    s = wz.build_scenario(d, base)
    assert s.portfolio.assets == list(wz.preset_portfolio("dynamiczny", "yfinance"))


def test_events_from_templates(base):
    d = wz.WizardDraft(mode="full", age=30)
    wz.sync_events(d, ["child", "inheritance"])
    child = next(e for e in d.events if e.template == "child")
    assert child.recurring and child.end_age == child.age + 19
    s = wz.build_scenario(d, base)
    assert {e.category for e in s.profile.events} == {"inflow", "outflow"}
    wz.sync_events(d, ["inheritance"])
    assert [e.template for e in d.events] == ["inheritance"]


def test_validation_blocks_impossible_ages():
    d = wz.WizardDraft(age=50, fire_age=45)
    assert [i.step for i in wz.blocking(d)] == ["cel"]
    d = wz.WizardDraft(income=5_000, expenses=4_500, invest_total=1_000)
    assert any(i.step == "budzet" and i.level == "warning" for i in wz.issues(d))


def test_round_trip_from_existing_scenario():
    family = default_scenarios()[4]
    d = wz.draft_from_scenario(family)
    assert d.mode == "full" and d.with_partner and {"ike", "ikze", "ppk", "metals", "rental"} <= set(d.owned)
    s = wz.build_scenario(d, family)
    assert s.id == family.id and len(s.household.accounts) == len(family.household.accounts)
    assert s.profile.monthly_contribution == pytest.approx(family.profile.monthly_contribution)
    assert s.portfolio.assets == family.portfolio.assets, "keep the current portfolio unless a profile is chosen"


def test_quick_projection_runs_offline(base):
    p = wz.quick_projection(wz.WizardDraft(invest_total=4_000, income=12_000), base)
    assert p.target.capital > 0 and p.fire_age is not None


def _click(at: AppTest, label: str) -> AppTest:
    btn = next(b for b in at.button if b.label == label or b.label.startswith(label))
    btn.click()
    return at.run()


def test_wizard_walkthrough_saves_a_new_scenario():
    at = AppTest.from_file(APP, default_timeout=300)
    at.session_state["wizard_seen"] = True
    at.run()
    at.switch_page("views/wizard.py").run()
    assert not at.exception
    n_before = len(at.session_state["scenarios"])
    at.session_state["wizard"] = {"draft": wz.WizardDraft(mode="full", owned=["ike"], goal="how_much"), "step": "o-tobie",
                                  "visited": {"o-tobie"}, "result": None}
    at.run()
    for _ in range(len(wz.STEPS)):
        if not any(b.label.startswith("Dalej") for b in at.button):
            break
        _click(at, "Dalej")
        assert not at.exception, [e.message for e in at.exception]
    assert at.session_state["wizard"]["step"] == "podsumowanie"
    labels = [m.label for m in at.metric]
    assert "Potrzebujesz zgromadzić" in labels and any(lbl.startswith("Aby zdążyć") for lbl in labels)
    at.toggle(key="ui_wz_mc").set_value(False)
    _click(at, "Zapisz mój plan")
    assert not at.exception, [e.message for e in at.exception]
    assert len(at.session_state["scenarios"]) == n_before + 1
    result = at.session_state["wizard"]["result"]
    assert result["scenario_id"] == at.session_state["active_scenario_id"]
    assert "Potrzebny kapitał" in [m.label for m in at.metric]


def test_wizard_bonds_step_renders_and_saves():
    at = AppTest.from_file(APP, default_timeout=300)
    at.session_state["wizard_seen"] = True
    at.run()
    at.switch_page("views/wizard.py").run()
    d = wz.WizardDraft(mode="full", owned=["bonds"], invest_total=2_000,
                       bonds=[wz.BondAnswer(code="EDO", value=30_000, monthly=500)])
    at.session_state["wizard"] = {"draft": d, "step": "konta", "visited": {"o-tobie", "budzet", "majatek", "konta"}, "result": None}
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert any(sb.label == "Rodzaj" and sb.value == "EDO" for sb in at.selectbox)
    _click(at, "Dodaj inny rodzaj obligacji")
    assert [b.code for b in at.session_state["wizard"]["draft"].bonds] == ["EDO", "COI"]
    s = wz.build_scenario(at.session_state["wizard"]["draft"], default_scenarios()[0])
    assert {b.code for b in s.household.bonds.holdings} == {"EDO", "COI"}


def test_round_trip_keeps_income_streams_by_name():
    """Regression: incomes were matched by position, so other streams were duplicated or replaced the pension."""
    from core.models import IncomeSource

    s = default_scenarios()[0].model_copy(deep=True)
    s.fire.incomes = [IncomeSource(name="Praca dorywcza", monthly_amount=1_500, start_age=50, end_age=60),
                      IncomeSource(name="Emerytura publiczna", monthly_amount=2_500, start_age=65)]
    d = wz.draft_from_scenario(s)
    assert d.pension == 2_500 and d.partner_pension == 0
    out = wz.build_scenario(d, s)
    by_name = {i.name: i.monthly_amount for i in out.fire.incomes}
    assert by_name == {"Emerytura publiczna": 2_500, "Praca dorywcza": 1_500}


def test_pit_bracket_estimated_from_income(base):
    assert wz.build_scenario(wz.WizardDraft(income=6_000), base).household.taxes.pit_marginal_rate == 0.12
    assert wz.build_scenario(wz.WizardDraft(income=14_000), base).household.taxes.pit_marginal_rate == 0.32


def test_wizard_remembers_the_suggested_portfolio_and_why(base):
    d = wz.WizardDraft(age=30, fire_age=55, risk_answers={"drop": 2, "priority": 2, "experience": 1, "cushion": 2})
    assert wz.suggested_profile(d) == "wzrostowy"
    s = wz.build_scenario(d, base)
    pf = s.portfolio
    assert pf.preset == pf.suggested_preset == "wzrostowy"
    assert "25 lat do FIRE" in pf.preset_reason and "„Nic nie robię, czekam”" in pf.preset_reason
    d.risk_choice = "ostrozny"  # person overrides the suggestion
    pf = wz.build_scenario(d, base).portfolio
    assert pf.preset == "ostrozny" and pf.suggested_preset == "wzrostowy"
    assert "wybrano jednak ostrożny" in pf.preset_reason


def test_apply_preset_and_keep_weights(base):
    s = wz.apply_preset(base, "dynamiczny")
    assert s.portfolio.preset == "dynamiczny"
    assert dict(zip(s.portfolio.assets, s.portfolio.weights)) == pytest.approx(wz.preset_portfolio("dynamiczny", "yfinance"))
    w, kept = wz.keep_weights(["A", "B"], [0.75, 0.25], ["A", "C"])
    assert kept and w == pytest.approx([0.75 / 1.25, 0.5 / 1.25])
    w, kept = wz.keep_weights(["A"], [1.0], ["B", "C"])
    assert not kept and w == pytest.approx([0.5, 0.5])


def test_result_leads_to_portfolio_builder_with_the_wizard_portfolio():
    at = AppTest.from_file(APP, default_timeout=300)
    at.session_state["wizard_seen"] = True
    at.run()
    at.switch_page("views/wizard.py").run()
    draft = wz.WizardDraft(name="Plan z portfelem startowym", risk_answers={"drop": 2, "priority": 2, "experience": 1, "cushion": 2})
    at.session_state["wizard"] = {"draft": draft, "step": "podsumowanie", "visited": {s.key for s in wz.STEPS}, "result": None}
    at.run()
    at.toggle(key="ui_wz_mc").set_value(False)
    _click(at, "Zapisz mój plan")
    assert not at.exception, [e.message for e in at.exception]
    assert any("Twój portfel startowy" in m.value for m in at.markdown)
    assert any("Dlaczego ten portfel?" in m.value for m in at.markdown)
    assert any(b.label == "Dopracuj portfel" for b in at.button)
    at.switch_page("views/portfolio_builder.py").run()
    assert not at.exception, [e.message for e in at.exception]
    assert any("Portfel z kreatora: wzrostowy" in m.value for m in at.markdown)
    assert any("tego, który zaproponował kreator" in m.value for m in at.markdown)
    at.segmented_control(key=f"ui_pf_preset_{at.session_state['active_scenario_id']}").set_value("ostrozny").run()
    _click(at, "Zastosuj portfel ostrożny")
    assert not at.exception, [e.message for e in at.exception]
    s = at.session_state["scenarios"][at.session_state["active_scenario_id"]]
    assert s.portfolio.preset == "ostrozny" and s.portfolio.suggested_preset == "wzrostowy"
    assert any(b.label == "Wróć do propozycji z kreatora" for b in at.button)


def test_wrapper_plan_fills_limits_and_keeps_the_bridge_accessible(base):
    late = wz.WizardDraft(age=30, fire_age=65, income=20_000, expenses=8_000, invest_total=5_000, savings=0)
    plan = wz.wrapper_plan(late, base)
    k = plan.by_kind()
    assert plan.bridge_years == 0 and plan.accessible_share == 0
    assert k["ikze"] == pytest.approx(round(11_304 / 12, -1)) and k["ike"] == pytest.approx(round(28_260 / 12, -1))
    assert k["oki"] == pytest.approx(5_000 - k["ikze"] - k["ike"], abs=20)
    early = late.model_copy(update={"fire_age": 45})
    plan = wz.wrapper_plan(early, base)
    assert plan.bridge_years == 15 and 0 < plan.accessible_share < 1
    assert plan.by_kind()["oki"] >= 5_000 * plan.accessible_share - 20
    s = wz.build_scenario(early, base)
    flows = {a.kind: a.monthly_own for a in s.household.accounts}
    assert set(flows) == {"ikze", "ike", "oki"} and s.household.enabled
    assert s.profile.monthly_contribution + sum(flows.values()) == pytest.approx(5_000, abs=20)
    couple = late.model_copy(update={"with_partner": True, "invest_total": 8_000})
    owners = {(r.kind, r.owner) for r in wz.wrapper_plan(couple, base).rows}
    assert {("ikze", "self"), ("ikze", "spouse"), ("ike", "self")} <= owners


def test_wrappers_respect_own_accounts_and_can_be_switched_off(base):
    d = wz.WizardDraft(mode="full", owned=["ike"], accounts=[wz.AccountAnswer(kind="ike", monthly_own=1_000)], invest_total=2_000)
    assert not wz.wrapper_plan(d, base).applies
    assert [a.kind for a in wz.build_scenario(d, base).household.accounts] == ["ike"]
    off = wz.WizardDraft(wrappers=False)
    s = wz.build_scenario(off, base)
    assert s.household.accounts == [] and s.household.main_account_taxable


def test_tax_wrappers_do_not_delay_fire_against_a_taxed_regular_account(base):
    nominal = 1.04 * 1.03 - 1
    for fire_age in (40, 45, 55, 65):
        d = wz.WizardDraft(age=30, fire_age=fire_age, income=12_000, expenses=7_000, invest_total=3_000)
        ch = wz.choose_bridge_account(d, base, nominal)
        assert ch.fire_age[ch.bridge_account] <= ch.fire_age["none"] + 1e-9
        assert ch.fire_age[ch.bridge_account] == min(ch.fire_age["oki"], ch.fire_age["taxable"])
    d = wz.WizardDraft(age=30, fire_age=40, income=12_000, expenses=7_000, invest_total=3_000, bridge_account="taxable")
    rows = wz.wrapper_plan(d, base).rows
    assert any(r.kind == "taxable" for r in rows)
    s = wz.build_scenario(d, base)
    assert "taxable" not in {a.kind for a in s.household.accounts} and s.profile.monthly_contribution > 0
