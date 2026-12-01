"""Polish retail treasury bonds: interest model, taxes, fees and their place in the household engine."""

import numpy as np
import pytest

from core import bonds as bm
from core.accounts import build_accounts, total_balance
from core.fire import build_plan, deterministic_projection
from core.lifecycle import run_lifecycle
from core.models import BondHolding, FireSettings, HouseholdSettings, InvestorProfile, Scenario, TreasuryBonds, WithdrawalSettings
from core.withdrawal import decumulation_plan
from services import wizard as wz
from services.scenarios import default_scenarios

WS = WithdrawalSettings(strategy="constant_real", constant_basis="spending", spending_floor_share=0.9)
KW = dict(nbp_rate=0.04, cpi=0.03, tax=0.19)


def rate(code):
    t = bm.BOND_TYPES[code]
    return dict(first_rate=t["first_rate"], margin=t["margin"])


def scenario(holdings, infl=0.03, capital=0.0, age=40, fire=60, spend=0.0, joint=False, **bonds) -> Scenario:
    prof = InvestorProfile(current_age=age, fire_age=fire, life_horizon_age=80, initial_capital=capital, monthly_contribution=0.0,
                           retirement_monthly_expenses=spend, inflation=infl)
    hh = HouseholdSettings(enabled=True, joint_planning=joint, bonds=TreasuryBonds(holdings=list(holdings), **bonds))
    return Scenario(profile=prof, fire=FireSettings(incomes=[], max_work_age=67), household=hh,
                    portfolio={"assets": ["A"], "weights": [1.0], "management_fee": 0.0})


def test_edo_capitalises_and_pays_belka_at_redemption():
    v = bm.nominal_value_path("EDO", 120, **rate("EDO"), **KW)
    gross = (1 + 0.0535) * (1 + 0.03 + 0.02) ** 9
    assert v[-1] == pytest.approx(1 + (gross - 1) * 0.81)
    assert v[11] == pytest.approx(1 + 0.0535 * 0.81)  # value after year 1 = net of deferred tax


def test_coupon_bonds_tax_each_coupon():
    v = bm.nominal_value_path("COI", 48, **rate("COI"), **KW)
    exp = (1 + 0.0475 * 0.81) * (1 + 0.045 * 0.81) ** 3  # yearly coupons, each taxed
    assert v[-1] == pytest.approx(exp, rel=1e-9)
    assert v[5] == pytest.approx(1 + (1.0475 ** 0.5 - 1) * 0.81)  # mid-year: net of the tax due at the coupon
    ror = bm.effective_annual("ROR", 5, **rate("ROR"), **KW)
    assert ror == pytest.approx((1 + 0.04 / 12 * 0.81) ** 12 - 1)  # monthly coupon r/12, taxed, reinvested


def test_fixed_rate_and_ots_simple_interest():
    tos = bm.nominal_value_path("TOS", 36, **rate("TOS"), **KW)
    assert tos[-1] == pytest.approx(1 + (1.044 ** 3 - 1) * 0.81)
    ots = bm.nominal_value_path("OTS", 3, **rate("OTS"), **KW)
    assert ots[-1] == pytest.approx(1 + 0.02 / 4 * 0.81)


def test_indexed_bonds_never_go_below_margin_in_deflation():
    assert bm.annual_rate("cpi", 3, 0.05, 0.02, 0.04, -0.02) == pytest.approx(0.02)


def test_rollover_vs_cash_after_maturity():
    roll = bm.nominal_value_path("TOS", 72, **rate("TOS"), **KW, rollover=True)
    cash = bm.nominal_value_path("TOS", 72, **rate("TOS"), **KW, rollover=False)
    assert roll[-1] == pytest.approx(roll[35] ** 2)
    assert cash[-1] == pytest.approx(cash[35])


def test_bonds_in_engine_follow_real_path_and_fee():
    s = scenario([BondHolding(code="EDO", value=100_000)], infl=0.03)
    plan = build_plan(s, 0.0)
    ap = plan.accounts
    assert ap.kinds == ["bonds"] and ap.is_fixed.all() and ap.sale_cost[0] == pytest.approx(0.03)
    res = run_lifecycle(np.full((1, plan.n_months), 0.05), plan, WS, record_buckets=True)  # market return must not matter
    idx = res.bucket_labels.index("Obligacje EDO · Ja")
    nominal = bm.nominal_value_path("EDO", 120, **rate("EDO"), nbp_rate=0.0375, cpi=0.03, tax=0.19)[-1]
    # at maturity (end of year 10) no early-redemption fee is charged
    assert res.bucket_wealth[0, idx, 10] == pytest.approx(100_000 * nominal / 1.03 ** 10, rel=1e-9)
    # in year 5 the full fee (3 zł per 100 zł) applies, since accrued interest is larger
    mid = bm.nominal_value_path("EDO", 60, **rate("EDO"), nbp_rate=0.0375, cpi=0.03, tax=0.19)[-1]
    assert res.bucket_wealth[0, idx, 5] == pytest.approx(100_000 * (mid - 0.03) / 1.03 ** 5, rel=1e-9)


def test_early_fee_is_capped_by_accrued_interest():
    kw = dict(**rate("EDO"), nbp_rate=0.0375, cpi=0.03, tax=0.19)
    fee = bm.early_fee_path("EDO", 121, 3.0, **kw)
    v = bm.nominal_value_path("EDO", 121, **kw)
    assert fee[0] == 0.0  # nothing accrued right after purchase
    assert fee[1] == pytest.approx((v[0] - 1) / v[0])  # first month: fee = accrued interest
    assert fee[60] == pytest.approx(0.03 / v[59])  # later: the full 3 zł per 100 zł
    assert fee[120] == 0.0  # maturity / rollover


def test_custom_rates_and_cpi_are_used():
    rates = TreasuryBonds().rates
    rates["EDO"] = rates["EDO"].model_copy(update={"first_rate": 0.10, "margin": 0.0})
    s = scenario([BondHolding(code="EDO", value=1.0)], infl=0.0, cpi=0.0, rates=rates)
    g = build_accounts(s, 12).fixed_real[0]
    assert (1 + g).prod() == pytest.approx(1 + 0.10 * 0.81)


def test_ike_bonds_are_tax_free_locked_and_count_to_limit():
    s = scenario([BondHolding(code="EDO", wrapper="ike", value=10_000, monthly_purchase=3_000)], age=40)
    ap = build_accounts(s, 600)
    assert ap.kinds == ["bonds_ike"] and ap.access_month[0] == 20 * 12
    assert ap.contributions[0, 0] == pytest.approx(28_260 / 12) and ap.capped
    assert ap.early_gains_tax[0] == pytest.approx(0.19)
    taxed = build_accounts(scenario([BondHolding(code="EDO", value=10_000)]), 120).fixed_real[0]
    assert (1 + ap.fixed_real[0, :120]).prod() > (1 + taxed).prod()


def test_spouse_bonds_need_joint_planning_and_show_in_balance():
    h = [BondHolding(code="COI", owner="spouse", value=20_000)]
    assert build_accounts(scenario(h), 12).n == 0
    s = scenario(h, joint=True)
    assert build_accounts(s, 12).n == 1
    assert total_balance(s)["Obligacje skarbowe · Małżonek"] == 20_000


def test_bonds_fund_spending_after_fire():
    s = scenario([BondHolding(code="ROR", value=400_000)], capital=0, age=50, fire=51, spend=1_000, infl=0.0)
    proj = deterministic_projection(s, 0.0, ws=WS)
    assert proj.result.consumption_year[0, 1] == pytest.approx(12_000)
    assert not proj.result.shortfall[0]


def test_decumulation_slices_bond_path():
    s = scenario([BondHolding(code="EDO", value=50_000, monthly_purchase=500)], capital=100_000, age=40, fire=50)
    plan = decumulation_plan(s, 500_000, 0.03)
    assert plan.accounts.fixed_real.shape == (1, plan.n_months)
    res = run_lifecycle(np.zeros((1, plan.n_months)), plan, WS, record_buckets=True)
    assert res.bucket_wealth[0, :, 0].sum() == pytest.approx(500_000, rel=1e-9)


def test_old_documents_without_bonds_still_load():
    data = default_scenarios()[0].model_dump(mode="json")
    data["household"].pop("bonds")
    s = Scenario.model_validate(data)
    assert s.household.bonds.holdings == [] and set(s.household.bonds.rates) == set(bm.BOND_CODES)


def test_wizard_bonds_round_trip():
    base = default_scenarios()[0]
    d = wz.WizardDraft(mode="full", invest_total=2_000, owned=["bonds"], wrappers=False)
    wz.sync_accounts(d)
    assert len(d.bonds) == 1 and d.bonds[0].code == "EDO"
    d.bonds[0].value, d.bonds[0].monthly = 40_000, 500
    s = wz.build_scenario(d, base)
    assert s.household.enabled
    assert [(b.code, b.value, b.monthly_purchase) for b in s.household.bonds.holdings] == [("EDO", 40_000, 500)]
    assert s.profile.monthly_contribution == pytest.approx(1_500)  # bond purchases come out of the monthly total
    back = wz.draft_from_scenario(s)
    assert "bonds" in back.owned and back.invest_total == pytest.approx(2_000) and back.bonds[0].value == 40_000


def test_every_bond_type_has_a_description():
    for code in bm.BOND_CODES:
        assert code in bm.BOND_TYPES and bm.describe(code)
