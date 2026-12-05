"""Central scenario model.

One ``Scenario`` object parametrises every module of the application
(planner, portfolio builder, backtest, Monte Carlo, decumulation, comparison).

Conventions
-----------
* All money amounts entered by the user are **real** values expressed in
  today's money of the base currency (default PLN).
* Growth rates of income and contributions are **real** (above inflation).
* Inflation, the risk-free rate and market returns are **nominal**.
* Rates are decimals (0.04 == 4%).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 2


class FireMode(str, Enum):
    TRADITIONAL = "traditional"
    LEAN = "lean"
    FAT = "fat"
    COAST = "coast"
    BARISTA = "barista"


class RetirementRule(str, Enum):
    FIXED_AGE = "fixed_age"
    WHEN_TARGET_REACHED = "when_target_reached"


class OptimizationMethod(str, Enum):
    MANUAL = "manual"
    EQUAL_WEIGHT = "equal_weight"
    MIN_VARIANCE = "min_variance"
    MAX_SHARPE = "max_sharpe"
    RISK_PARITY = "risk_parity"
    TARGET_RETURN = "target_return"


class WithdrawalStrategy(str, Enum):
    CONSTANT_REAL = "constant_real"
    CONSTANT_PERCENT = "constant_percent"
    GUARDRAILS = "guardrails"
    INCOME_ONLY = "income_only"


class SimulationModel(str, Enum):
    PARAMETRIC = "parametric"
    BOOTSTRAP = "bootstrap"


class _Base(BaseModel):
    model_config = ConfigDict(validate_assignment=False, extra="forbid")


class FinancialEvent(_Base):
    """Additional cash flow in real money. Positive = inflow, negative = outflow."""

    enabled: bool = True
    name: str = "Zdarzenie"
    category: Literal["inflow", "outflow"] = "outflow"
    age: int = Field(40, ge=0, le=120)
    amount: float = Field(0.0, description="Absolute amount in real base currency")
    recurring: bool = False
    end_age: int | None = Field(None, ge=0, le=120)

    @model_validator(mode="after")
    def _check_end(self) -> "FinancialEvent":
        if self.recurring and self.end_age is not None and self.end_age < self.age:
            raise ValueError("Wiek zakończenia zdarzenia cyklicznego musi być ≥ wieku rozpoczęcia.")
        return self

    @property
    def signed_amount(self) -> float:
        return abs(self.amount) if self.category == "inflow" else -abs(self.amount)


class IncomeSource(_Base):
    """Post-FIRE income stream in real money (e.g. public pension, part-time work)."""

    enabled: bool = True
    name: str = "Emerytura publiczna"
    monthly_amount: float = Field(0.0, ge=0)
    start_age: int = Field(65, ge=0, le=120)
    end_age: int | None = Field(None, ge=0, le=120)


class InvestorProfile(_Base):
    current_age: int = Field(32, ge=16, le=90)
    fire_age: int = Field(50, ge=17, le=100)
    life_horizon_age: int = Field(95, ge=40, le=120)
    initial_capital: float = Field(150_000.0, ge=0)
    monthly_net_income: float = Field(14_000.0, ge=0)
    monthly_expenses: float = Field(8_000.0, ge=0)
    monthly_contribution: float = Field(4_000.0, ge=0)
    retirement_monthly_expenses: float = Field(7_500.0, ge=0)
    inflation: float = Field(0.03, ge=-0.05, le=0.30)
    income_growth_real: float = Field(0.01, ge=-0.10, le=0.20)
    contribution_growth_real: float = Field(0.01, ge=-0.10, le=0.20)
    events: list[FinancialEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_ages(self) -> "InvestorProfile":
        if not self.current_age < self.fire_age:
            raise ValueError("Docelowy wiek FIRE musi być większy niż obecny wiek.")
        if not self.fire_age < self.life_horizon_age:
            raise ValueError("Horyzont życia musi być dłuższy niż docelowy wiek FIRE.")
        return self


class FireSettings(_Base):
    mode: FireMode = FireMode.TRADITIONAL
    swr: float = Field(0.04, gt=0.0, le=0.15)
    retirement_rule: RetirementRule = RetirementRule.FIXED_AGE
    max_work_age: int = Field(67, ge=18, le=100)
    lean_essential_share: float = Field(0.75, gt=0.0, le=1.0)
    fat_extra_share: float = Field(0.30, ge=0.0, le=3.0)
    fat_cash_buffer_years: float = Field(2.0, ge=0.0, le=10.0)
    barista_monthly_income: float = Field(3_000.0, ge=0)
    barista_end_age: int = Field(60, ge=18, le=100)
    incomes: list[IncomeSource] = Field(
        default_factory=lambda: [IncomeSource(name="Emerytura publiczna", monthly_amount=2_500, start_age=65)]
    )


class PortfolioConfig(_Base):
    assets: list[str] = Field(default_factory=list)
    weights: list[float] = Field(default_factory=list)
    method: OptimizationMethod = OptimizationMethod.MANUAL
    target_return: float | None = Field(None, description="Annual arithmetic nominal target return")
    min_weight: float = Field(0.0, ge=-1.0, le=1.0)
    max_weight: float = Field(1.0, ge=0.0, le=2.0)
    allow_short: bool = False
    management_fee: float = Field(0.003, ge=0.0, le=0.05, description="Annual cost (TER + platform)")
    # Ready-made starting portfolio (risk profile key from services.wizard.RISK_PROFILES):
    # ``preset`` – profile whose composition is applied now (None once weights are changed by hand or optimised);
    # ``suggested_preset`` / ``preset_reason`` – what the setup wizard proposed for this person and why.
    preset: str | None = None
    suggested_preset: str | None = None
    preset_reason: str = ""

    @model_validator(mode="after")
    def _check_weights(self) -> "PortfolioConfig":
        if len(self.assets) != len(self.weights):
            raise ValueError("Liczba wag musi odpowiadać liczbie aktywów.")
        if len(set(self.assets)) != len(self.assets):
            raise ValueError("Aktywa w portfelu nie mogą się powtarzać.")
        if self.assets and abs(sum(self.weights) - 1.0) > 1e-6:
            raise ValueError(f"Suma wag musi wynosić 100% (obecnie {sum(self.weights) * 100:.2f}%).".replace(".", ",", 1))
        if not self.allow_short and any(w < -1e-9 for w in self.weights):
            raise ValueError("Ujemne wagi są niedozwolone przy zakazie krótkiej sprzedaży.")
        if self.min_weight > self.max_weight:
            raise ValueError("Minimalna waga nie może przekraczać maksymalnej.")
        return self


class CustomTicker(_Base):
    currency: Literal["PLN", "USD", "EUR"]
    asset_class: Literal["global_equity", "us_equity", "europe_equity", "em_equity", "pl_equity", "bonds", "gold", "cash"]


class MarketSettings(_Base):
    data_source: Literal["demo", "yfinance", "snapshot", "csv"] = "yfinance"
    base_currency: Literal["PLN", "USD", "EUR"] = "PLN"
    start_date: date | None = None  # None == longest common history
    end_date: date | None = None
    estimation_years: int = Field(10, ge=3, le=40)
    risk_free_rate: float = Field(0.04, ge=-0.05, le=0.30)
    covariance_method: Literal["sample", "ledoit_wolf"] = "sample"
    benchmark: str | None = None
    custom_tickers: dict[str, CustomTicker] = Field(default_factory=dict)
    history_inflation: float | None = Field(
        None, ge=-0.05, le=0.30,
        description="Average annual inflation (base currency) in the estimation window, used to turn historical nominal "
                    "returns into real ones; None = the scenario inflation")

    @model_validator(mode="after")
    def _check_dates(self) -> "MarketSettings":
        if self.start_date and self.end_date and self.start_date >= self.end_date:
            raise ValueError("Data początkowa musi poprzedzać datę końcową.")
        return self


class BacktestSettings(_Base):
    rebalance: Literal["none", "monthly", "quarterly", "semiannual", "annual"] = "annual"
    initial_investment: float = Field(100_000.0, ge=0)
    monthly_contribution: float = Field(2_000.0, ge=0)
    commission_rate: float = Field(0.0019, ge=0.0, le=0.05, description="Commission as share of traded value")
    spread_bps: float = Field(5.0, ge=0.0, le=500.0, description="Bid-ask / market impact in basis points")
    estimation_months: int = Field(60, ge=12, le=240)
    glide_start_equity: float = Field(0.90, ge=0.0, le=1.0)
    glide_end_equity: float = Field(0.40, ge=0.0, le=1.0)


class SimulationSettings(_Base):
    model: SimulationModel = SimulationModel.PARAMETRIC
    n_paths: int = Field(2_000, ge=100, le=10_000)
    seed: int = Field(42, ge=0, le=2**31 - 1)
    block_months: int = Field(12, ge=1, le=60)
    fat_tails: bool = False
    t_dof: float = Field(5.0, gt=2.0, le=100.0)
    shrinkage: bool = False
    return_haircut: float = Field(0.0, ge=-0.05, le=0.10, description="Annual reduction of expected log return")
    var_confidence: float = Field(0.95, ge=0.80, le=0.999)
    var_horizon_years: int = Field(1, ge=1, le=30)


class WithdrawalSettings(_Base):
    strategy: WithdrawalStrategy = WithdrawalStrategy.CONSTANT_REAL
    constant_basis: Literal["rate", "spending"] = "rate"
    initial_rate: float = Field(0.04, gt=0.0, le=0.20)
    percent_rate: float = Field(0.04, gt=0.0, le=0.30)
    guardrail_upper: float = Field(0.20, ge=0.0, le=1.0)
    guardrail_lower: float = Field(0.20, ge=0.0, le=1.0)
    guardrail_adjustment: float = Field(0.10, ge=0.0, le=0.5)
    spending_floor_share: float = Field(0.90, ge=0.0, le=1.0)
    withdrawal_tax_rate: float = Field(0.0, ge=0.0, le=0.6)


AccountKind = Literal["taxable", "ike", "ikze", "ppk", "ppe", "oki"]


class WrapperAccount(_Base):
    """Investment account of a household member (Polish tax wrappers).

    Amounts are real (today's PLN). ``basis`` is the part of the balance that
    is paid-in capital (only matters for gains-taxed accounts).
    """

    enabled: bool = True
    kind: AccountKind = "ike"
    owner: Literal["self", "spouse"] = "self"
    balance: float = Field(0.0, ge=0)
    basis: float | None = Field(None, ge=0, description="Paid-in capital; None = equal to balance")
    monthly_own: float = Field(0.0, ge=0, description="Own monthly contribution while working")
    monthly_employer: float = Field(0.0, ge=0, description="Employer monthly contribution (PPK/PPE)")


class PreciousMetals(_Base):
    """Physical investment metals (bullion, coins), valued with the gold price."""

    value: float = Field(0.0, ge=0)
    monthly_purchase: float = Field(0.0, ge=0)
    sale_cost: float = Field(0.04, ge=0.0, le=0.30, description="Bid-ask spread lost when selling")
    manual_real_return: float = Field(0.01, ge=-0.10, le=0.15, description="Fallback when no gold series is available")
    manual_volatility: float = Field(0.15, ge=0.0, le=0.60)


class RentalIncome(_Base):
    """Stable rental income (real, i.e. indexed with inflation)."""

    enabled: bool = False
    monthly_gross: float = Field(0.0, ge=0)
    vacancy_rate: float = Field(0.05, ge=0.0, le=1.0)
    monthly_costs: float = Field(0.0, ge=0, description="Maintenance, fees, insurance")
    tax_rate: float = Field(0.085, ge=0.0, le=0.5, description="Flat-rate tax (ryczałt) on gross received rent")
    start_age: int = Field(32, ge=0, le=120)
    end_age: int | None = Field(None, ge=0, le=120)
    reinvest_share: float = Field(1.0, ge=0.0, le=1.0, description="Share invested while still working")

    @property
    def monthly_net(self) -> float:
        received = self.monthly_gross * (1 - self.vacancy_rate)
        return max(received * (1 - self.tax_rate) - self.monthly_costs, 0.0)


BondCode = Literal["OTS", "ROR", "DOR", "TOS", "COI", "EDO", "ROS", "ROD"]


class BondRate(_Base):
    """Offer parameters of one bond type (editable; defaults = current MF offer, see ``core.bonds``)."""

    first_rate: float = Field(..., ge=0.0, le=0.30, description="Nominal rate in the first period")
    margin: float = Field(0.0, ge=0.0, le=0.20, description="Margin over CPI / NBP rate in later periods")
    early_fee: float = Field(0.0, ge=0.0, le=20.0, description="Early-redemption fee in PLN per 100 PLN bond")


def _default_bond_rates() -> dict[str, BondRate]:
    from core.bonds import BOND_TYPES

    return {c: BondRate(first_rate=t["first_rate"], margin=t["margin"], early_fee=t["fee"]) for c, t in BOND_TYPES.items()}


class BondHolding(_Base):
    """Retail treasury bonds of one type held by a household member (real, today's PLN)."""

    enabled: bool = True
    code: BondCode = "EDO"
    owner: Literal["self", "spouse"] = "self"
    wrapper: Literal["none", "ike"] = Field("none", description="'ike' = IKE-Obligacje (no Belka from the IKE access age)")
    value: float = Field(0.0, ge=0, description="Current value of the bonds")
    monthly_purchase: float = Field(0.0, ge=0, description="New bonds bought every month while working")


class TreasuryBonds(_Base):
    """Polish retail treasury bonds (obligacje skarbowe) and the rate assumptions used to project them."""

    holdings: list[BondHolding] = Field(default_factory=list)
    nbp_rate: float = Field(0.0375, ge=0.0, le=0.30, description="Long-run NBP reference rate (ROR, DOR)")
    cpi: float | None = Field(None, ge=-0.05, le=0.30, description="CPI for indexed bonds; None = scenario inflation")
    rollover: bool = Field(True, description="Roll over into a new series of the same type at maturity")
    rates: dict[BondCode, BondRate] = Field(default_factory=_default_bond_rates)

    @model_validator(mode="after")
    def _fill_rates(self) -> "TreasuryBonds":
        for code, rate in _default_bond_rates().items():
            self.rates.setdefault(code, rate)
        return self

    def active(self, joint: bool) -> list[BondHolding]:
        return [b for b in self.holdings if b.enabled and (b.owner == "self" or joint) and (b.value > 0 or b.monthly_purchase > 0)]


class TaxRules(_Base):
    """Polish tax parameters (editable; defaults valid for 2026)."""

    belka_rate: float = Field(0.19, ge=0.0, le=0.5)
    ikze_withdrawal_tax: float = Field(0.10, ge=0.0, le=0.5)
    pit_marginal_rate: float = Field(0.12, ge=0.0, le=0.5, description="For the IKZE contribution deduction")
    reinvest_ikze_refund: bool = True
    ike_limit: float = Field(28_260.0, ge=0)
    ikze_limit: float = Field(11_304.0, ge=0)
    ikze_limit_self_employed: float = Field(16_956.0, ge=0)
    ike_access_age: int = Field(60, ge=40, le=80)
    ikze_access_age: int = Field(65, ge=40, le=80)
    ppk_access_age: int = Field(60, ge=40, le=80)
    ppe_access_age: int = Field(60, ge=40, le=80)
    ppk_state_annual: float = Field(240.0, ge=0)
    oki_value_tax: float = Field(0.0085, ge=0.0, le=0.05, description="OKI asset-value tax rate in 2027")
    oki_rate_from_nbp: bool = Field(True, description="From 2028 the OKI rate = 19% × NBP reference rate (min. 0.1%)")
    oki_exempt_threshold: float = Field(100_000.0, ge=0)
    oki_qualifying_share: float = Field(0.0, ge=0.0, le=1.0, description="Share of OKI assets eligible for the exemption")
    oki_qualifying_from_portfolio: bool = Field(
        True, description="Derive the qualifying share from the portfolio (PLN / Polish-market instruments in the catalogue)")
    allow_early_ike: bool = True


class HouseholdSettings(_Base):
    """Household balance sheet beyond the main portfolio (accounts, spouse, metals, rent, treasury bonds)."""

    enabled: bool = False
    joint_planning: bool = False
    spouse_age: int = Field(32, ge=16, le=100)
    spouse_self_employed: bool = False
    self_employed: bool = False
    main_account_taxable: bool = True
    main_account_basis_share: float = Field(1.0, ge=0.0, le=1.0, description="Paid-in share of the current main capital")
    accounts: list[WrapperAccount] = Field(default_factory=list)
    metals: PreciousMetals = Field(default_factory=PreciousMetals)
    rental: RentalIncome = Field(default_factory=RentalIncome)
    bonds: TreasuryBonds = Field(default_factory=TreasuryBonds)
    taxes: TaxRules = Field(default_factory=TaxRules)


class Scenario(_Base):
    schema_version: int = SCHEMA_VERSION
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    name: str = Field("Nowy scenariusz", min_length=1, max_length=80)
    description: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now().replace(microsecond=0))
    updated_at: datetime = Field(default_factory=lambda: datetime.now().replace(microsecond=0))
    profile: InvestorProfile = Field(default_factory=InvestorProfile)
    fire: FireSettings = Field(default_factory=FireSettings)
    portfolio: PortfolioConfig = Field(default_factory=PortfolioConfig)
    market: MarketSettings = Field(default_factory=MarketSettings)
    backtest: BacktestSettings = Field(default_factory=BacktestSettings)
    simulation: SimulationSettings = Field(default_factory=SimulationSettings)
    withdrawal: WithdrawalSettings = Field(default_factory=WithdrawalSettings)
    household: HouseholdSettings = Field(default_factory=HouseholdSettings)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Nazwa scenariusza nie może być pusta.")
        return v

    @model_validator(mode="after")
    def _cross_checks(self) -> "Scenario":
        if self.fire.max_work_age < self.profile.fire_age and self.fire.retirement_rule == RetirementRule.WHEN_TARGET_REACHED:
            raise ValueError("Maksymalny wiek pracy nie może być niższy niż docelowy wiek FIRE.")
        if self.fire.max_work_age >= self.profile.life_horizon_age:
            raise ValueError("Maksymalny wiek pracy musi być niższy niż horyzont życia.")
        return self

    def fingerprint(self, *sections: str) -> str:
        """Stable hash of the selected sections; used to detect stale results."""
        payload = {s: getattr(self, s).model_dump(mode="json") for s in sorted(sections)}
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    @property
    def return_deflator(self) -> float:
        """Inflation used to deflate *historical / simulated market* returns (see MarketSettings.history_inflation).

        Future nominal contracts (treasury bonds, the cash rate) keep using the scenario inflation.
        """
        h = self.market.history_inflation
        return self.profile.inflation if h is None else h

    def touch(self) -> "Scenario":
        self.updated_at = datetime.now().replace(microsecond=0)
        return self


# Sections every result type depends on (stale-result detection).
RESULT_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "portfolio": ("market", "portfolio"),
    "backtest": ("market", "portfolio", "backtest"),
    "montecarlo": ("market", "portfolio", "profile", "fire", "simulation", "withdrawal", "household"),
    "decumulation": ("market", "portfolio", "profile", "fire", "simulation", "withdrawal", "household"),
    "portfolio_phases": ("market", "portfolio", "profile", "fire", "simulation", "withdrawal", "household"),
}
