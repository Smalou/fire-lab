"""Step-by-step setup wizard: plain-language answers -> validated ``Scenario`` (no Streamlit).

The wizard keeps its own draft (``WizardDraft``) with questions a person without financial
background can answer. Only when the draft is saved it is translated into the full model
(``build_scenario``); the existing pages keep working on the same ``Scenario``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Callable, Literal

from pydantic import BaseModel, Field

from core.accounts import estimate_pit_marginal_rate
from core.bonds import BOND_CODES, BOND_TYPES
from core.fire import DeterministicProjection, deterministic_projection
from core.models import (
    BondCode,
    BondHolding,
    FinancialEvent,
    FireMode,
    FireSettings,
    HouseholdSettings,
    IncomeSource,
    OptimizationMethod,
    InvestorProfile,
    PortfolioConfig,
    PreciousMetals,
    RentalIncome,
    RetirementRule,
    Scenario,
    WrapperAccount,
)
from services import catalog

ACCOUNT_KINDS = ("ike", "ikze", "ppk", "ppe", "oki")
PENSION_NAME = "Emerytura publiczna"
PARTNER_PENSION_NAMES = ("Emerytura partnera", "Emerytura małżonka")
OWNED_OPTIONS = (*ACCOUNT_KINDS, "bonds", "metals", "rental")
WITH_EMPLOYER = ("ppk", "ppe")
BOND_LABELS = {c: BOND_TYPES[c]["label"] for c in BOND_CODES}

# 2026 limits (TaxRules defaults), used for friendly warnings only – the engine applies the real caps.
IKE_LIMIT_MONTHLY = 28_260.0 / 12
IKZE_LIMIT_MONTHLY = 11_304.0 / 12


# --------------------------------------------------------------------------- draft


class AccountAnswer(BaseModel):
    uid: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    kind: Literal["ike", "ikze", "ppk", "ppe", "oki"] = "ike"
    owner: Literal["self", "spouse"] = "self"
    balance: float = Field(0.0, ge=0)
    monthly_own: float = Field(0.0, ge=0)
    monthly_employer: float = Field(0.0, ge=0)


class BondAnswer(BaseModel):
    uid: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    code: BondCode = "EDO"
    owner: Literal["self", "spouse"] = "self"
    value: float = Field(0.0, ge=0)
    monthly: float = Field(0.0, ge=0)


class EventAnswer(BaseModel):
    uid: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    template: str = "custom"
    name: str = "Wydarzenie"
    category: Literal["inflow", "outflow"] = "outflow"
    age: int = Field(40, ge=0, le=120)
    amount: float = Field(0.0, ge=0)
    recurring: bool = False
    end_age: int | None = Field(None, ge=0, le=120)


class WizardDraft(BaseModel):
    # welcome
    mode: Literal["quick", "full"] = "quick"
    goal: Literal["when", "how_much", "enough"] = "when"
    start_from: Literal["new", "active"] = "new"
    base_id: str | None = None
    name: str = "Mój plan FIRE"
    # about you
    age: int = Field(30, ge=16, le=90)
    with_partner: bool = False
    partner_age: int = Field(30, ge=16, le=100)
    self_employed: bool = False
    # budget (real, today's PLN, per month)
    income: float = Field(9_000.0, ge=0)
    expenses: float = Field(6_000.0, ge=0)
    invest_total: float = Field(1_500.0, ge=0)
    # what you already have
    savings: float = Field(20_000.0, ge=0)
    owned: list[str] = Field(default_factory=list)
    accounts: list[AccountAnswer] = Field(default_factory=list)
    bonds: list[BondAnswer] = Field(default_factory=list)
    metals_value: float = Field(0.0, ge=0)
    metals_monthly: float = Field(0.0, ge=0)
    rent_gross: float = Field(2_500.0, ge=0)
    rent_costs: float = Field(300.0, ge=0)
    # goal
    fire_mode: FireMode = FireMode.TRADITIONAL
    fire_age: int = Field(55, ge=17, le=100)
    stop_when_ready: bool = False
    retire_spending: float = Field(6_000.0, ge=0)
    pension: float = Field(2_500.0, ge=0)
    pension_age: int = Field(65, ge=40, le=80)
    partner_pension: float = Field(0.0, ge=0)
    partner_pension_age: int = Field(65, ge=40, le=80)
    barista_income: float = Field(3_000.0, ge=0)
    barista_end_age: int = Field(60, ge=18, le=100)
    # risk
    risk_answers: dict[str, int] = Field(default_factory=dict)
    risk_choice: str | None = None  # None = use the questionnaire result; "keep" = keep the current portfolio
    wrappers: bool = True  # hold the starting portfolio in IKZE / IKE / OKI (when no own accounts were entered)
    bridge_account: Literal["oki", "taxable"] = "oki"  # where money needed before 60 (and above the limits) goes
    # life events
    events: list[EventAnswer] = Field(default_factory=list)
    # advanced (hidden behind an expander)
    inflation: float = Field(0.03, ge=-0.05, le=0.30)
    swr: float = Field(0.04, gt=0.0, le=0.15)
    life_horizon: int = Field(95, ge=40, le=120)

    @property
    def surplus(self) -> float:
        return self.income - self.expenses

    @property
    def savings_rate(self) -> float:
        return self.invest_total / self.income if self.income > 0 else 0.0

    def active_accounts(self) -> list[AccountAnswer]:
        if self.mode != "full":
            return []
        return [a for a in self.accounts if a.kind in self.owned and (a.owner == "self" or self.with_partner)]

    def active_bonds(self) -> list[BondAnswer]:
        if self.mode != "full" or "bonds" not in self.owned:
            return []
        return [b for b in self.bonds if b.owner == "self" or self.with_partner]

    def own_on_accounts(self) -> float:
        """Own monthly money going to wrapper accounts and treasury bonds (the rest goes to the main portfolio)."""
        return sum(a.monthly_own for a in self.active_accounts()) + sum(b.monthly for b in self.active_bonds())

    def main_contribution(self) -> float:
        return max(self.invest_total - self.own_on_accounts(), 0.0)


# --------------------------------------------------------------------------- steps


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    short: str
    icon: str
    hint: str
    relevant: Callable[[WizardDraft], bool] = lambda d: True


STEPS: tuple[Step, ...] = (
    Step("o-tobie", "O Tobie", "O Tobie", ":material/person:", "Wiek i z kim planujesz"),
    Step("budzet", "Miesięczny budżet", "Budżet", ":material/payments:", "Ile zarabiasz, wydajesz i odkładasz"),
    Step("majatek", "Co już masz", "Majątek", ":material/savings:", "Oszczędności i konta"),
    Step("konta", "Konta i inne aktywa", "Konta", ":material/account_balance:", "IKE, IKZE, PPK, obligacje, złoto, wynajem",
         lambda d: d.mode == "full" and bool(d.owned)),
    Step("cel", "Twój cel", "Cel", ":material/flag:", "Kiedy i za ile chcesz żyć"),
    Step("ryzyko", "Ryzyko i portfel", "Ryzyko", ":material/donut_large:", "Jak zniesiesz wahania"),
    Step("wydarzenia", "Duże wydarzenia", "Wydarzenia", ":material/celebration:", "Dziecko, mieszkanie, spadek",
         lambda d: d.mode == "full"),
    Step("podsumowanie", "Podsumowanie", "Zapis", ":material/task_alt:", "Sprawdź i zapisz"),
)
STEP_BY_KEY = {s.key: s for s in STEPS}


def steps_for(d: WizardDraft) -> list[Step]:
    return [s for s in STEPS if s.relevant(d)]


def neighbour(d: WizardDraft, key: str, offset: int) -> str | None:
    keys = [s.key for s in steps_for(d)]
    if key not in keys:
        return keys[0]
    i = keys.index(key) + offset
    return keys[i] if 0 <= i < len(keys) else None


# --------------------------------------------------------------------------- texts

KIND_INFO = {
    "ike": ("IKE", ":material/savings:", "Konto emerytalne bez podatku Belki, jeśli wypłacisz po 60. roku życia."),
    "ikze": ("IKZE", ":material/receipt_long:", "Wpłaty obniżają PIT co roku; przy wypłacie po 65. roku życia płacisz 10%."),
    "ppk": ("PPK", ":material/work:", "Program w pracy: dopłaca pracodawca i państwo. Dostęp od 60. roku życia."),
    "ppe": ("PPE", ":material/business_center:", "Program emerytalny opłacany przez pracodawcę. Wypłata bez podatku od 60 lat."),
    "oki": ("OKI", ":material/account_balance_wallet:", "Osobiste konto inwestycyjne (od 2027): bez Belki, mały podatek od wartości."),
    "bonds": ("Obligacje skarbowe", ":material/receipt:",
              "Obligacje detaliczne Skarbu Państwa (np. EDO, COI, ROR). Pewne odsetki, część chroni przed inflacją."),
    "metals": ("Złoto i srebro", ":material/diamond:", "Sztabki i monety inwestycyjne."),
    "rental": ("Mieszkanie na wynajem", ":material/home_work:", "Stały dochód z najmu."),
}

MODE_INFO: dict[FireMode, tuple[str, str, str]] = {
    FireMode.TRADITIONAL: ("Klasyczne", ":material/flag:",
                           "Portfel pokrywa wszystkie Twoje wydatki. Najczęstszy wybór na start."),
    FireMode.LEAN: ("Oszczędne", ":material/eco:",
                    "Portfel pokrywa tylko niezbędne wydatki (ok. 75%). Szybciej, ale skromniej."),
    FireMode.FAT: ("Komfortowe", ":material/diamond:",
                   "Wyższy standard życia (+30%) i zapas gotówki na 2 lata. Dłużej, ale wygodniej."),
    FireMode.COAST: ("Coast", ":material/sailing:",
                     "Odkładasz tylko do pewnej kwoty, potem procent składany robi resztę, a Ty dalej pracujesz na swoje wydatki."),
    FireMode.BARISTA: ("Barista", ":material/local_cafe:",
                       "Pracujesz trochę na pół etatu, więc portfel pokrywa tylko część wydatków."),
}

GOALS = {
    "when": "Kiedy mogę przestać pracować?",
    "how_much": "Ile muszę co miesiąc odkładać?",
    "enough": "Czy wystarczy mi na emeryturę?",
}

RISK_QUESTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("drop", "Twój portfel w miesiąc stracił 20%. Co robisz?",
     ("Sprzedaję wszystko, nie mogę na to patrzeć", "Sprzedaję część, żeby spać spokojnie",
      "Nic nie robię, czekam", "Dokupuję – jest taniej")),
    ("priority", "Co jest dla Ciebie ważniejsze?",
     ("Spokój, nawet jeśli zarobię mniej", "Raczej spokój", "Raczej wyższy zysk", "Jak największy zysk, wahania mi nie przeszkadzają")),
    ("experience", "Jak dużo wiesz o inwestowaniu?",
     ("Prawie nic", "Trochę czytałam/em", "Inwestuję od jakiegoś czasu", "Inwestuję od lat")),
    ("cushion", "Czy masz poduszkę finansową (pieniądze na nagłe wydatki)?",
     ("Nie mam", "Na ok. 3 miesiące", "Na ok. 6 miesięcy", "Na dłużej niż rok")),
)


@dataclass(frozen=True)
class RiskProfile:
    key: str
    label: str
    icon: str
    blurb: str
    classes: dict[str, float]
    real_return: float  # assumption for the quick preview only (real, geometric, before fees)
    worst_year: float  # illustrative bad-year loss shown to the user


RISK_PROFILES: dict[str, RiskProfile] = {
    "ostrozny": RiskProfile("ostrozny", "Ostrożny", ":material/shield:",
                            "Głównie obligacje. Mniejsze wahania, wolniejszy wzrost.",
                            {"global_equity": 0.25, "europe_equity": 0.05, "bonds": 0.50, "gold": 0.10, "cash": 0.10},
                            0.020, -0.12),
    "zrownowazony": RiskProfile("zrownowazony", "Zrównoważony", ":material/balance:",
                                "Mniej więcej pół na pół akcje i bezpieczniejsze aktywa.",
                                {"global_equity": 0.45, "europe_equity": 0.10, "em_equity": 0.05, "bonds": 0.30, "gold": 0.05,
                                 "cash": 0.05},
                                0.032, -0.22),
    "wzrostowy": RiskProfile("wzrostowy", "Wzrostowy", ":material/trending_up:",
                             "Przewaga akcji z całego świata. Większe wahania, szybszy wzrost.",
                             {"global_equity": 0.55, "us_equity": 0.10, "em_equity": 0.10, "bonds": 0.20, "gold": 0.05},
                             0.040, -0.30),
    "dynamiczny": RiskProfile("dynamiczny", "Dynamiczny", ":material/rocket_launch:",
                              "Prawie same akcje. Największe wahania, najwyższy oczekiwany zysk.",
                              {"global_equity": 0.60, "us_equity": 0.15, "em_equity": 0.15, "bonds": 0.05, "gold": 0.05},
                              0.046, -0.38),
}
KEEP_PORTFOLIO_RETURN = 0.032


def risk_score(d: WizardDraft) -> int | None:
    """0..12 from the four questions (+/-1 for the investment horizon); None until all are answered."""
    if any(q not in d.risk_answers for q, _, _ in RISK_QUESTIONS):
        return None
    score = sum(d.risk_answers[q] for q, _, _ in RISK_QUESTIONS)
    years = d.fire_age - d.age
    if years < 10:
        score -= 1
    elif years >= 20:
        score += 1
    return max(0, min(12, score))


def suggested_profile(d: WizardDraft) -> str | None:
    score = risk_score(d)
    if score is None:
        return None
    if d.risk_answers.get("drop") == 0:  # would sell everything in a crash – never above "balanced"
        score = min(score, 5)
    if score <= 3:
        return "ostrozny"
    if score <= 6:
        return "zrownowazony"
    if score <= 9:
        return "wzrostowy"
    return "dynamiczny"


def chosen_profile(d: WizardDraft) -> str | None:
    return d.risk_choice or suggested_profile(d)


def preset_portfolio(profile: str, source: str) -> dict[str, float]:
    """Map the asset-class preset onto instruments available in the data source."""
    defaults = catalog.default_portfolio(source)
    by_class: dict[str, str] = {}
    for a in defaults:
        inst = catalog.get(a)
        if inst:
            by_class.setdefault(inst.asset_class, a)
    for inst in catalog.instruments(source):
        by_class.setdefault(inst.asset_class, inst.id)
    weights: dict[str, float] = {}
    for cls, w in RISK_PROFILES[profile].classes.items():
        target = by_class.get(cls) or by_class.get("global_equity")
        if target:
            weights[target] = weights.get(target, 0.0) + w
    total = sum(weights.values())
    return {a: w / total for a, w in weights.items()}


def profile_reasons(d: WizardDraft) -> list[str]:
    """Plain-language reasons behind the suggested profile (quotes the person's own answers)."""
    out: list[str] = []
    years = d.fire_age - d.age
    if years < 10:
        out.append(f"{years_word(years)} do FIRE – krótki horyzont, mniej czasu na odrobienie spadków")
    elif years >= 20:
        out.append(f"{years_word(years)} do FIRE – długi horyzont, czas na odrobienie spadków")
    else:
        out.append(f"{years_word(years)} do FIRE – średni horyzont")
    for q, label, answers in RISK_QUESTIONS:
        a = d.risk_answers.get(q)
        if a is not None:
            out.append(f"{RISK_SHORT[q]}: „{answers[a]}”")
    if d.risk_answers.get("drop") == 0:
        out.append("przy chęci sprzedaży wszystkiego w kryzysie nie proponujemy nic odważniejszego niż portfel zrównoważony")
    return out


RISK_SHORT = {"drop": "spadek o 20%", "priority": "priorytet", "experience": "doświadczenie", "cushion": "poduszka finansowa"}


def years_word(n: int) -> str:
    if n == 1:
        return "1 rok"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} lata"
    return f"{n} lat"


def preset_reason(d: WizardDraft) -> str:
    """One-paragraph explanation stored with the scenario (shown later in the portfolio builder)."""
    suggested = suggested_profile(d)
    if suggested is None:
        return ""
    text = "; ".join(profile_reasons(d))
    chosen = chosen_profile(d)
    if chosen in RISK_PROFILES and chosen != suggested:
        text += f". Propozycja kreatora: {RISK_PROFILES[suggested].label.lower()}, wybrano jednak {RISK_PROFILES[chosen].label.lower()}"
    return text[:1].upper() + text[1:] + "."


def keep_weights(old_assets: list[str], old_weights: list[float], new_assets: list[str]) -> tuple[list[float], bool]:
    """Weights after changing the composition: kept instruments keep their weight, added ones get 1/N each,
    then everything is rescaled to 100%. Returns (weights, whether any old weight was kept)."""
    old = dict(zip(old_assets, old_weights))
    n = len(new_assets)
    raw = [max(old[a], 0.0) if a in old else 1.0 / n for a in new_assets]
    kept = any(a in old and old[a] > 0 for a in new_assets)
    total = sum(raw)
    if not kept or total <= 0:
        return [1.0 / n] * n, False
    return [x / total for x in raw], True


# --------------------------------------------------------------------------- where to hold the portfolio

WRAPPER_KINDS = ("ikze", "ike", "oki")
WRAPPER_WHY = {
    "ikze": "wpłaty obniżają PIT (zwrot reinwestujemy), przy wypłacie po 65 r.ż. 10% podatku – dostęp od 65 lat",
    "ike": "bez podatku Belki przy wypłacie po 60 r.ż. – dostęp od 60 lat",
    "oki": "bez Belki, wypłata w każdej chwili; co roku podatek od wartości (0,85% w 2027 r.) – zagraniczne ETF-y "
           "od pierwszej złotówki, polskie akcje i ETF-y dopiero ponad 100 tys. zł",
    "taxable": "zwykły rachunek maklerski: pełna swoboda, 19% podatku Belki od zysku",
}


@dataclass(frozen=True)
class WrapperRow:
    kind: str  # ikze / ike / oki / taxable
    owner: str  # self / spouse
    monthly: float


@dataclass(frozen=True)
class WrapperPlan:
    rows: tuple[WrapperRow, ...]
    bridge_years: int  # years between FIRE and IKE access, financed from accessible money
    accessible_share: float  # share of new contributions kept accessible (OKI / taxable)
    applies: bool  # False when the person entered own IKE/IKZE/OKI accounts (then their numbers are used)

    def by_kind(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for r in self.rows:
            out[r.kind] = out.get(r.kind, 0.0) + r.monthly
        return out


def own_wrappers(d: WizardDraft) -> list[AccountAnswer]:
    return [a for a in d.active_accounts() if a.kind in WRAPPER_KINDS]


def wrapper_plan(d: WizardDraft, base: Scenario) -> WrapperPlan:
    """Rule-of-thumb split of the monthly investment between IKZE, IKE, OKI and a regular account.

    1. The years between FIRE and IKE access (60) must be lived on money available at once (savings + OKI);
       that part of the goal is kept accessible: share = (spending × bridge years − savings) / (goal − savings).
    2. The rest goes to IKZE first (PIT deduction), then IKE, up to the annual limits of each person.
    3. What is left goes to OKI (no Belka, withdrawals any time).
    The engine then simulates the real effect (locks, limits, taxes) – this only proposes the amounts.
    """
    tx = base.household.taxes
    monthly = d.main_contribution()
    f = base.fire
    spend = d.retire_spending * {FireMode.LEAN: f.lean_essential_share, FireMode.FAT: 1 + f.fat_extra_share}.get(d.fire_mode, 1.0)
    if d.fire_mode == FireMode.BARISTA:
        spend = max(spend - d.barista_income, 0.0)
    bridge = max(tx.ike_access_age - d.fire_age, 0)
    goal = 12 * spend / d.swr if d.swr > 0 else 0.0
    need = 12 * spend * bridge
    if goal <= d.savings + 1e-6:
        share = 1.0 if bridge else 0.0
    else:
        share = min(max((need - d.savings) / (goal - d.savings), 0.0), 1.0)
    accessible = monthly * share
    locked = monthly - accessible
    owners = ["self", "spouse"] if d.with_partner else ["self"]
    rows: list[WrapperRow] = []
    for kind in ("ikze", "ike"):
        for owner in owners:
            if locked <= 1e-6:
                break
            if kind == "ikze":
                se = d.self_employed and owner == "self"
                cap = (tx.ikze_limit_self_employed if se else tx.ikze_limit) / 12
            else:
                cap = tx.ike_limit / 12
            amount = min(cap, locked)
            rows.append(WrapperRow(kind, owner, round(amount, -1)))
            locked -= amount
    rest = accessible + max(locked, 0.0)
    if rest > 1e-6 and d.bridge_account == "oki":
        each = rest / len(owners)  # each person has own OKI tax-free amount
        rows += [WrapperRow("oki", o, round(each, -1)) for o in owners]
    elif rest > 1e-6:
        rows.append(WrapperRow("taxable", "self", round(rest, -1)))
    rows = [r for r in rows if r.monthly > 0]
    return WrapperPlan(tuple(rows), bridge, share, applies=d.wrappers and not own_wrappers(d) and monthly > 0)


@dataclass(frozen=True)
class WrapperChoice:
    bridge_account: str  # oki / taxable – the better place for money that must stay accessible
    fire_age: dict[str, float | None]  # "oki", "taxable" (bridge variants) and "none" (everything on a regular account)


def choose_bridge_account(d: WizardDraft, base: Scenario, nominal_geometric: float | None = None) -> WrapperChoice:
    """Let the engine decide between OKI and a regular account for the accessible part.

    OKI has no Belka tax but pays a yearly tax on its value, so for large balances held for decades a regular account
    can come out ahead – the deterministic projection (same model as the rest of the app) picks the earlier FIRE age.
    """
    ages: dict[str, float | None] = {}
    for key in ("oki", "taxable"):
        ages[key] = quick_projection(d.model_copy(update={"wrappers": True, "bridge_account": key}), base, nominal_geometric).fire_age
    ages["none"] = quick_projection(d.model_copy(update={"wrappers": False}), base, nominal_geometric).fire_age
    inf = float("inf")
    best = "oki" if (ages["oki"] if ages["oki"] is not None else inf) <= (ages["taxable"] if ages["taxable"] is not None else inf) + 1e-9 \
        else "taxable"
    return WrapperChoice(best, ages)


def apply_preset(s: Scenario, profile: str) -> Scenario:
    """Return a copy of ``s`` whose portfolio is the ready-made composition of ``profile``."""
    w = preset_portfolio(profile, s.market.data_source)
    new = s.model_copy(deep=True)
    new.portfolio = PortfolioConfig.model_validate({
        **s.portfolio.model_dump(), "assets": list(w), "weights": list(w.values()), "method": OptimizationMethod.MANUAL,
        "preset": profile})
    new.market.benchmark = new.portfolio.assets[0]
    return new


# --------------------------------------------------------------------------- life events

EVENT_TEMPLATES: dict[str, dict] = {
    "child": dict(name="Dziecko (koszty przez 20 lat)", icon=":material/child_care:", category="outflow", offset=2, amount=15_000,
                  recurring=True, years=20, unit="rocznie"),
    "flat": dict(name="Wkład własny na mieszkanie", icon=":material/house:", category="outflow", offset=3, amount=150_000),
    "car": dict(name="Nowy samochód", icon=":material/directions_car:", category="outflow", offset=4, amount=80_000),
    "renovation": dict(name="Remont", icon=":material/construction:", category="outflow", offset=6, amount=60_000),
    "wedding": dict(name="Ślub i wesele", icon=":material/favorite:", category="outflow", offset=1, amount=60_000),
    "inheritance": dict(name="Spadek lub darowizna", icon=":material/redeem:", category="inflow", offset=20, amount=200_000),
}


def event_from_template(key: str, d: WizardDraft) -> EventAnswer:
    t = EVENT_TEMPLATES[key]
    age = min(d.age + t["offset"], d.life_horizon - 1)
    end = min(age + t["years"] - 1, d.life_horizon - 1) if t.get("recurring") else None
    return EventAnswer(template=key, name=t["name"], category=t["category"], age=age, amount=t["amount"],
                       recurring=bool(t.get("recurring")), end_age=end)


def sync_events(d: WizardDraft, selected: list[str]) -> None:
    """Keep one event per selected template; custom events are left alone."""
    keep = [e for e in d.events if e.template == "custom" or e.template in selected]
    have = {e.template for e in keep}
    keep += [event_from_template(k, d) for k in selected if k not in have]
    d.events = keep


def sync_accounts(d: WizardDraft) -> None:
    """Make sure every account type ticked in ``owned`` has at least one entry for the user."""
    for kind in ACCOUNT_KINDS:
        if kind in d.owned and not any(a.kind == kind for a in d.accounts):
            d.accounts.append(default_account(kind, "self", d))
    if "bonds" in d.owned and not d.bonds:
        d.bonds.append(BondAnswer())


def default_account(kind: str, owner: str, d: WizardDraft) -> AccountAnswer:
    gross = d.income * 1.4  # rough net -> gross for the PPK hint
    if kind == "ppk":
        return AccountAnswer(kind=kind, owner=owner, monthly_own=round(0.02 * gross, -1), monthly_employer=round(0.015 * gross, -1))
    if kind == "ppe":
        return AccountAnswer(kind=kind, owner=owner, monthly_employer=round(0.035 * gross, -1))
    return AccountAnswer(kind=kind, owner=owner)


# --------------------------------------------------------------------------- validation


@dataclass(frozen=True)
class Issue:
    step: str
    level: Literal["error", "warning"]
    text: str


def issues(d: WizardDraft) -> list[Issue]:
    out: list[Issue] = []
    if d.fire_age <= d.age:
        out.append(Issue("cel", "error", "Wiek FIRE musi być wyższy niż Twój obecny wiek."))
    if d.fire_age >= d.life_horizon:
        out.append(Issue("cel", "error", "Wiek FIRE musi być niższy niż horyzont planu (ustawienia zaawansowane)."))
    if d.income <= 0:
        out.append(Issue("budzet", "warning", "Bez dochodu nie odłożysz nic nowego – liczymy tylko to, co już masz."))
    if d.invest_total > max(d.surplus, 0) + 1e-6:
        out.append(Issue("budzet", "warning",
                         "Chcesz odkładać więcej, niż zostaje Ci po wydatkach. Obliczenia przyjmą najwyżej tyle, ile zostaje."))
    if d.mode == "full" and d.own_on_accounts() > d.invest_total + 1e-6:
        out.append(Issue("konta", "warning",
                         "Wpłaty na konta i obligacje są wyższe niż kwota, którą chcesz odkładać. Zwiększ ją w kroku „Miesięczny budżet”."))
    for a in d.active_accounts():
        if a.kind == "ike" and a.monthly_own > IKE_LIMIT_MONTHLY + 1:
            out.append(Issue("konta", "warning", "Na IKE możesz wpłacić najwyżej 28 260 zł rocznie (ok. 2 355 zł miesięcznie)."))
        if a.kind == "ikze" and a.monthly_own > IKZE_LIMIT_MONTHLY * (1.5 if (d.self_employed and a.owner == "self") else 1) + 1:
            out.append(Issue("konta", "warning", "Wpłaty na IKZE przekraczają roczny limit – nadwyżka nie zostanie uwzględniona."))
    if d.retire_spending <= 0:
        out.append(Issue("cel", "warning", "Wydatki po przejściu na FIRE wynoszą 0 zł – cel będzie zerowy."))
    for e in d.events:
        if e.age < d.age:
            out.append(Issue("wydarzenia", "warning", f"„{e.name}” jest w przeszłości (wiek {e.age}) i zostanie pominięte."))
    return out


def blocking(d: WizardDraft) -> list[Issue]:
    return [i for i in issues(d) if i.level == "error"]


# --------------------------------------------------------------------------- draft <-> scenario


def draft_from_scenario(s: Scenario, **overrides) -> WizardDraft:
    """Pre-fill the wizard from an existing scenario (editing the active plan)."""
    p, f, hh = s.profile, s.fire, s.household
    incomes = [i for i in f.incomes if i.enabled]
    # match by name: other streams (part-time work, annuities…) are kept as they are by build_scenario
    pension = next((i for i in incomes if i.name == PENSION_NAME), None)
    partner = next((i for i in incomes if i.name in PARTNER_PENSION_NAMES), None)
    owned = sorted({a.kind for a in hh.accounts if a.enabled and a.kind in ACCOUNT_KINDS}) if hh.enabled else []
    bond_answers = [BondAnswer(code=b.code, owner=b.owner, value=b.value, monthly=b.monthly_purchase)
                    for b in hh.bonds.active(hh.joint_planning) if b.wrapper == "none"] if hh.enabled else []
    if bond_answers:
        owned.append("bonds")
    if hh.enabled and hh.metals.value + hh.metals.monthly_purchase > 0:
        owned.append("metals")
    if hh.enabled and hh.rental.enabled:
        owned.append("rental")
    accounts = [AccountAnswer(kind=a.kind, owner=a.owner, balance=a.balance, monthly_own=a.monthly_own,
                              monthly_employer=a.monthly_employer)
                for a in hh.accounts if a.enabled and a.kind in ACCOUNT_KINDS] if hh.enabled else []
    events = [EventAnswer(template="custom", name=e.name, category=e.category, age=e.age, amount=abs(e.amount),
                          recurring=e.recurring, end_age=e.end_age) for e in p.events if e.enabled]
    data = dict(
        start_from="active", base_id=s.id, name=s.name,
        age=p.current_age, with_partner=hh.enabled and hh.joint_planning, partner_age=hh.spouse_age,
        self_employed=hh.self_employed,
        income=p.monthly_net_income, expenses=p.monthly_expenses,
        invest_total=p.monthly_contribution + sum(a.monthly_own for a in accounts) + sum(b.monthly for b in bond_answers),
        savings=p.initial_capital, owned=owned, accounts=accounts, bonds=bond_answers,
        metals_value=hh.metals.value, metals_monthly=hh.metals.monthly_purchase,
        rent_gross=hh.rental.monthly_gross or 2_500.0, rent_costs=hh.rental.monthly_costs,
        fire_mode=f.mode, fire_age=p.fire_age, stop_when_ready=f.retirement_rule == RetirementRule.WHEN_TARGET_REACHED,
        retire_spending=p.retirement_monthly_expenses,
        pension=pension.monthly_amount if pension else 0.0, pension_age=pension.start_age if pension else 65,
        partner_pension=partner.monthly_amount if partner else 0.0, partner_pension_age=partner.start_age if partner else 65,
        barista_income=f.barista_monthly_income, barista_end_age=f.barista_end_age,
        risk_choice="keep", events=events, wrappers=False,
        inflation=p.inflation, swr=f.swr, life_horizon=p.life_horizon_age,
        mode="full" if (owned or events) else "quick",
    )
    data.update(overrides)
    return WizardDraft.model_validate(data)


def build_scenario(d: WizardDraft, base: Scenario) -> Scenario:
    """Translate the draft into a full, validated Scenario (``base`` supplies everything the wizard does not ask)."""
    s = base.model_copy(deep=True)
    source = s.market.data_source

    profile = s.profile.model_dump()
    profile.update(
        current_age=d.age, fire_age=d.fire_age, life_horizon_age=d.life_horizon,
        initial_capital=d.savings, monthly_net_income=d.income, monthly_expenses=d.expenses,
        monthly_contribution=d.main_contribution(), retirement_monthly_expenses=d.retire_spending,
        inflation=d.inflation,
        events=[FinancialEvent(name=e.name, category=e.category, age=e.age, amount=e.amount, recurring=e.recurring,
                               end_age=e.end_age if e.recurring else None) for e in d.events if d.mode == "full"],
    )

    incomes = [IncomeSource(name=PENSION_NAME, monthly_amount=d.pension, start_age=d.pension_age)] if d.pension > 0 else []
    if d.with_partner and d.partner_pension > 0:
        incomes.append(IncomeSource(name=PARTNER_PENSION_NAMES[0], monthly_amount=d.partner_pension, start_age=d.partner_pension_age))
    if d.start_from == "active":  # keep extra income streams the wizard does not ask about (and disabled ones)
        incomes += [i for i in s.fire.incomes if (i.name != PENSION_NAME and i.name not in PARTNER_PENSION_NAMES) or not i.enabled]
    max_work = max(s.fire.max_work_age, d.fire_age)
    max_work = min(max_work, d.life_horizon - 1)
    fire = s.fire.model_dump()
    fire.update(
        mode=d.fire_mode, swr=d.swr, incomes=incomes, max_work_age=max_work,
        retirement_rule=RetirementRule.WHEN_TARGET_REACHED if d.stop_when_ready else RetirementRule.FIXED_AGE,
        barista_monthly_income=d.barista_income, barista_end_age=max(d.barista_end_age, d.fire_age),
    )

    profile_key = chosen_profile(d)
    if profile_key and profile_key != "keep" and source != "csv":
        w = preset_portfolio(profile_key, source)
        portfolio = s.portfolio.model_copy(update={"assets": list(w), "weights": list(w.values()), "method": OptimizationMethod.MANUAL,
                                                   "preset": profile_key})
        s.market.benchmark = portfolio.assets[0]
    else:
        portfolio = s.portfolio
    if suggested_profile(d):  # remember what the wizard proposed and why (the portfolio builder shows it)
        portfolio = portfolio.model_copy(update={"suggested_preset": suggested_profile(d), "preset_reason": preset_reason(d)})

    hh = s.household.model_dump()
    accounts = [WrapperAccount(kind=a.kind, owner=a.owner, balance=a.balance, monthly_own=a.monthly_own,
                               monthly_employer=a.monthly_employer if a.kind in WITH_EMPLOYER else 0.0)
                for a in d.active_accounts()]
    plan = wrapper_plan(d, s)
    if plan.applies:  # starting portfolio held in tax wrappers – their contributions come out of the main portfolio
        wrapped = [r for r in plan.rows if r.kind != "taxable"]  # "taxable" = stays in the main portfolio
        accounts += [WrapperAccount(kind=r.kind, owner=r.owner, monthly_own=r.monthly) for r in wrapped]
        profile["monthly_contribution"] = max(profile["monthly_contribution"] - sum(r.monthly for r in wrapped), 0.0)
    # bonds held in IKE are edited on the "Majątek i konta" page – keep them as they are
    kept_bonds = [b for b in s.household.bonds.holdings if b.wrapper == "ike"] if d.start_from == "active" else []
    bonds = kept_bonds + [BondHolding(code=b.code, owner=b.owner, value=b.value, monthly_purchase=b.monthly)
                          for b in d.active_bonds()]
    has_metals = d.mode == "full" and "metals" in d.owned
    has_rent = d.mode == "full" and "rental" in d.owned
    taxes = dict(hh["taxes"])
    if not d.self_employed and taxes["pit_marginal_rate"] in (0.12, 0.32):  # employee on the tax scale: bracket from income
        taxes["pit_marginal_rate"] = estimate_pit_marginal_rate(d.income)
    hh.update(
        taxes=taxes,
        # always on: models the 19% Belka tax on the main (regular) account, so plans with and without
        # IKE/IKZE/OKI are compared fairly
        enabled=True,
        joint_planning=d.with_partner, spouse_age=d.partner_age, self_employed=d.self_employed,
        accounts=accounts,
        metals=PreciousMetals.model_validate({**s.household.metals.model_dump(),
                                               "value": d.metals_value if has_metals else 0.0,
                                               "monthly_purchase": d.metals_monthly if has_metals else 0.0}),
        bonds={**s.household.bonds.model_dump(), "holdings": [b.model_dump() for b in bonds]},
        rental=RentalIncome.model_validate({**s.household.rental.model_dump(), "enabled": has_rent,
                                            "monthly_gross": d.rent_gross, "monthly_costs": d.rent_costs,
                                            "start_age": d.age}),
    )
    s.withdrawal.initial_rate = d.swr
    out = s.model_copy(update={
        "name": d.name.strip() or "Mój plan FIRE",
        "description": describe(d),
        "profile": InvestorProfile.model_validate(profile),
        "fire": FireSettings.model_validate(fire),
        "portfolio": PortfolioConfig.model_validate(portfolio.model_dump()),
        "household": HouseholdSettings.model_validate(hh),
    })
    return Scenario.model_validate(out.model_dump())


def describe(d: WizardDraft) -> str:
    who = "Para" if d.with_partner else "Osoba"
    prof = chosen_profile(d)
    port = RISK_PROFILES[prof].label.lower() if prof in RISK_PROFILES else "dotychczasowy"
    return (f"{who} w wieku {d.age} lat, cel: {MODE_INFO[d.fire_mode][0].lower()} FIRE w wieku {d.fire_age} lat, "
            f"portfel {port}. Utworzono w kreatorze.")


def preview_return(d: WizardDraft) -> float:
    prof = chosen_profile(d)
    return RISK_PROFILES[prof].real_return if prof in RISK_PROFILES else KEEP_PORTFOLIO_RETURN


def quick_projection(d: WizardDraft, base: Scenario, nominal_geometric: float | None = None) -> DeterministicProjection:
    """Instant deterministic preview.

    ``nominal_geometric`` – expected geometric nominal return of the portfolio estimated from market data;
    when unavailable (e.g. no offline data) a constant real return assumed for the chosen risk profile is used.
    """
    s = build_scenario(d, base)
    if nominal_geometric is None:
        nominal_geometric = (1 + preview_return(d)) * (1 + s.return_deflator) - 1
    return deterministic_projection(s, nominal_geometric)


def savings_rate_label(rate: float) -> tuple[str, str]:
    if rate <= 0:
        return "Jeszcze nic nie odkładasz", "gray"
    if rate < 0.10:
        return "Dobry początek", "blue"
    if rate < 0.25:
        return "Solidnie", "green"
    if rate < 0.50:
        return "Tempo FIRE", "orange"
    return "Turbo", "violet"
