"""Glue between scenario, data and the computational core, with Streamlit caching.

Everything numerical is delegated to ``core``; this module only decides which
data window to use, caches expensive calls and packages results for views.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd
import streamlit as st

from core import portfolio as pf
from core.backtest import STRATEGY_LABELS, run_backtest
from core.fire import build_plan, deterministic_projection, required_capital
from core.lifecycle import deflate_returns, run_lifecycle, summarize
from core.models import BacktestSettings, OptimizationMethod, RetirementRule, Scenario, WithdrawalStrategy
from core.returns import arithmetic_to_geometric, nominal_to_real
from core.risk import var_es
from core.simulation import ReturnModelSpec, horizon_returns, simulate_portfolio_returns, simulate_weighted_returns
from core.withdrawal import decumulation_plan, run_decumulation, strategy_variants
from services import catalog, sql
from services.price_store import PriceStore
from services.market_data import (
    DataCheck,
    DataUnavailableError,
    MarketData,
    check_coverage,
    load_csv,
    load_demo,
    load_snapshot,
    load_yfinance,
)

SENSITIVITY_PATHS = 1000
GOLD_IDS = {"demo": "SYN_GOLD", "yfinance": "GLD", "snapshot": "GLD"}


@st.cache_data(show_spinner=False, ttl=60, max_entries=4)
def _market_revision(target: str) -> str:
    try:
        return PriceStore(target).revision()
    except sql.DB_ERRORS:
        return "unavailable"


def market_revision() -> str:
    return _market_revision(str(sql.resolve_target()))


@st.cache_data(show_spinner=False, ttl="12h", max_entries=24)
def _load_market(source: str, assets: tuple[str, ...], base: str, csv_prices: pd.DataFrame | None, csv_name: str,
                 custom_currencies: dict[str, str] | None = None, revision: str = "") -> MarketData:
    if source == "demo":
        return load_demo(list(assets))
    if source == "yfinance":
        if custom_currencies:
            return load_yfinance(list(assets), base, custom_currencies=custom_currencies)
        return load_yfinance(list(assets), base)
    if source == "snapshot":
        return load_snapshot(list(assets), base)
    if source == "csv":
        if csv_prices is None:
            raise DataUnavailableError("Najpierw zaimportuj plik CSV (Ustawienia danych → Import CSV).")
        return load_csv(csv_prices, list(assets), base, csv_name)
    raise DataUnavailableError(f"Nieznane źródło danych: {source}")


def clear_market_cache() -> None:
    _load_market.clear()
    _market_revision.clear()


def check_yahoo_ticker(ticker: str, currency: str, base: str) -> None:
    try:
        data = load_yfinance([ticker], base, custom_currencies={ticker: currency})
    except DataUnavailableError:
        data = load_yfinance([ticker], base, refresh=True, custom_currencies={ticker: currency})
        _market_revision.clear()
    if ticker not in data.prices or data.prices[ticker].dropna().empty:
        raise DataUnavailableError("Yahoo Finance nie zwróciło historii cen w wybranej walucie.")


@st.cache_data(show_spinner=False, max_entries=64)
def _moments(est_returns: pd.DataFrame, method: str) -> pf.Moments:
    return pf.estimate_moments(est_returns, method)


@dataclass
class Context:
    scenario: Scenario
    md: MarketData | None = None
    error: str | None = None
    check: DataCheck | None = None
    returns: pd.DataFrame | None = None  # common returns in the analysis period
    est_returns: pd.DataFrame | None = None  # estimation window (last N years of the period)
    moments: pf.Moments | None = None
    weights: np.ndarray = field(default_factory=lambda: np.array([]))
    classes: dict[str, str] = field(default_factory=dict)
    currencies: dict[str, str] = field(default_factory=dict)
    stats: dict[str, float] = field(default_factory=dict)
    gold: pd.Series | None = None  # monthly nominal gold returns on the estimation window (physical metals)
    gold_source: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.moments is not None

    @property
    def assets(self) -> list[str]:
        return list(self.scenario.portfolio.assets)


def custom_classes() -> dict[str, str] | None:
    ds = st.session_state.get("csv_dataset")
    return ds.get("classes") if ds else None


def get_context(s: Scenario) -> Context:
    ctx = Context(scenario=s)
    assets = s.portfolio.assets
    if not assets:
        ctx.error = "Portfel nie zawiera aktywów. Dodaj instrumenty w Konstruktorze portfela."
        return ctx
    m = s.market
    ds = st.session_state.get("csv_dataset")
    custom = m.custom_tickers if m.data_source == "yfinance" else {}
    currencies = {a: custom[a].currency for a in assets if a in custom}
    try:
        ctx.md = _load_market(m.data_source, tuple(assets), m.base_currency,
                              ds["prices"] if (m.data_source == "csv" and ds) else None,
                              ds["name"] if (m.data_source == "csv" and ds) else "", currencies or None,
                              market_revision() if m.data_source == "yfinance" else "")
    except DataUnavailableError as exc:
        ctx.error = str(exc)
        return ctx
    classes = custom_classes() if m.data_source == "csv" else {a: item.asset_class for a, item in custom.items()}
    ctx.classes = catalog.classes_for(assets, classes)
    ctx.currencies = catalog.currencies_for(assets, m.base_currency, currencies)
    ctx.check = check_coverage(ctx.md, assets, m.start_date, m.end_date)
    ctx.returns = ctx.md.common_returns(m.start_date, m.end_date)
    if not ctx.check.ok:
        ctx.error = " ".join(ctx.check.messages)
        return ctx
    ctx.est_returns = ctx.returns.iloc[-m.estimation_years * 12 :]
    method = m.covariance_method
    try:
        ctx.moments = _moments(ctx.est_returns, method)
    except ValueError as exc:
        ctx.error = str(exc)
        return ctx
    ctx.weights = np.asarray(s.portfolio.weights, dtype=float)
    ctx.stats = portfolio_stats(ctx)
    if needs_gold(s):
        ctx.gold, ctx.gold_source = _gold_returns(ctx, ds)
        if ctx.gold is not None:
            g = ctx.gold.to_numpy(dtype=float)
            ctx.stats["gold_geometric_nominal"] = float((1 + arithmetic_to_geometric(g.mean(), g.std(ddof=1))) ** 12 - 1)
    return ctx


def needs_gold(s: Scenario) -> bool:
    m = s.household.metals
    return s.household.enabled and (m.value > 0 or m.monthly_purchase > 0)


def _gold_returns(ctx: Context, ds: dict | None) -> tuple[pd.Series | None, str | None]:
    """Gold price returns aligned with the estimation window (None → manual metals assumptions)."""
    s = ctx.scenario
    gid = next((a for a in ctx.assets if ctx.classes.get(a) == "gold"), None)
    if gid is not None:
        series = ctx.md.returns[gid]
    else:
        src = s.market.data_source
        if src == "csv":
            cls = custom_classes() or {}
            gid = next((c for c, k in cls.items() if k == "gold"), None)
        else:
            gid = GOLD_IDS.get(src)
        if gid is None:
            return None, None
        try:
            md = _load_market(src, (gid,), s.market.base_currency,
                              ds["prices"] if (src == "csv" and ds) else None, ds["name"] if (src == "csv" and ds) else "",
                              revision=market_revision() if src == "yfinance" else "")
        except DataUnavailableError:
            return None, None
        if gid not in md.returns.columns:
            return None, None
        series = md.returns[gid]
    aligned = series.reindex(ctx.est_returns.index)
    if aligned.isna().any():
        return None, None
    return aligned, catalog.short_name(gid) if gid in {i.id for i in catalog.instruments()} else gid


def portfolio_stats(ctx: Context) -> dict[str, float]:
    s, mom, w = ctx.scenario, ctx.moments, ctx.weights
    exp = pf.portfolio_return(w, mom.mu)
    vol = pf.portfolio_volatility(w, mom.cov)
    geo = pf.portfolio_geometric_return(w, mom.mu, mom.cov)
    real = float(nominal_to_real(geo, s.return_deflator))
    real_net = (1 + real) * (1 - s.portfolio.management_fee) - 1
    y = ctx.md.income_yield(ctx.assets, ctx.est_returns.index[0], ctx.est_returns.index[-1])
    income = float(np.dot(w, y.reindex(ctx.assets).fillna(0).to_numpy())) if y is not None else None
    hist = ctx.est_returns.to_numpy() @ w
    return {
        "expected_arithmetic": exp,
        "volatility": vol,
        "geometric_nominal": geo,
        "geometric_real": real,
        "geometric_real_net": real_net,
        "sharpe": pf.sharpe(w, mom.mu, mom.cov, s.market.risk_free_rate),
        "income_yield": income if income is not None else float("nan"),
        "income_available": income is not None,
        "hist_monthly": hist,
    }


def income_yield_or_none(ctx: Context) -> float | None:
    return ctx.stats["income_yield"] if ctx.stats.get("income_available") else None


# ------------------------------------------------------------------ deterministic


def deterministic(ctx: Context):
    return deterministic_projection(ctx.scenario, ctx.stats["geometric_nominal"], income_yield=income_yield_or_none(ctx),
                                    gold_nominal_geometric=ctx.stats.get("gold_geometric_nominal"))


def gold_real_annual(ctx: Context) -> float | None:
    g = ctx.stats.get("gold_geometric_nominal")
    return float(nominal_to_real(g, ctx.scenario.return_deflator)) if g is not None else None


def simulate_paths(ctx: Context, spec: ReturnModelSpec, cb=None) -> tuple[np.ndarray, np.ndarray | None]:
    """Nominal portfolio paths and, when physical metals are held, nominal gold paths from the same scenario."""
    s = ctx.scenario
    if not needs_gold(s):
        return simulate_portfolio_returns(ctx.est_returns, ctx.weights, spec, cb), None
    if ctx.gold is not None:
        data = ctx.est_returns.assign(__gold__=ctx.gold.to_numpy())
        w = np.zeros((2, data.shape[1]))
        w[0, :-1] = ctx.weights
        w[1, -1] = 1.0
        both = simulate_weighted_returns(data, w, spec, cb)
        return both[:, :, 0], both[:, :, 1]
    nominal = simulate_portfolio_returns(ctx.est_returns, ctx.weights, spec, cb)
    m = s.household.metals
    rng = np.random.default_rng(spec.seed + 7919)
    mu_m = np.log1p(m.manual_real_return) / 12.0
    sd_m = m.manual_volatility / np.sqrt(12.0)
    real_gold = np.expm1(rng.normal(mu_m, sd_m, size=nominal.shape))  # median real growth = manual_real_return
    infl_m = (1 + s.return_deflator) ** (1 / 12) - 1
    return nominal, (1 + real_gold) * (1 + infl_m) - 1


def fire_target(ctx: Context):
    return required_capital(ctx.scenario, ctx.stats.get("geometric_real_net"))


# ------------------------------------------------------------------ portfolio builder


@st.cache_data(show_spinner=False, max_entries=32)
def frontier(mu: np.ndarray, cov: np.ndarray, min_w: float, max_w: float, allow_short: bool, n_points: int = 30):
    return pf.efficient_frontier(mu, cov, min_w, max_w, allow_short, n_points)


@st.cache_data(show_spinner=False, max_entries=32)
def random_cloud(mu: np.ndarray, cov: np.ndarray, min_w: float, max_w: float, n: int = 2500):
    return pf.random_portfolios(mu, cov, n=n, min_w=min_w, max_w=max_w)


# ------------------------------------------------------------------ backtest


@st.cache_data(show_spinner=False, max_entries=16)
def backtests(returns: pd.DataFrame, strategies: tuple[str, ...], classes: tuple[tuple[str, str], ...],
              weights: tuple[float, ...], settings_json: str, rf: float, fee: float, min_w: float, max_w: float,
              allow_short: bool, cov_method: str, benchmark: str | None) -> dict:
    settings = BacktestSettings.model_validate_json(settings_json)
    cls = dict(classes)
    bench = returns[benchmark] if benchmark in returns.columns else None
    out, errors = {}, {}
    for strat in strategies:
        try:
            out[strat] = run_backtest(returns, strat, cls, np.array(weights), settings, rf, fee, min_w, max_w,
                                      allow_short, cov_method, bench)
        except ValueError as exc:
            errors[strat] = str(exc)
    return {"results": out, "errors": errors}


def benchmark_series(ctx: Context, bench_id: str | None) -> pd.Series | None:
    if bench_id and ctx.md is not None and bench_id in ctx.md.returns.columns:
        return ctx.md.returns[bench_id]
    return None


# ------------------------------------------------------------------ Monte Carlo


def return_spec(s: Scenario, n_months: int, n_paths: int | None = None) -> ReturnModelSpec:
    sim = s.simulation
    return ReturnModelSpec(sim.model, n_paths or sim.n_paths, n_months, sim.seed, sim.block_months,
                           sim.fat_tails, sim.t_dof, sim.return_haircut,
                           shrinkage=sim.shrinkage or s.market.covariance_method == "ledoit_wolf")


def accumulation_summary(first_hit: np.ndarray, current_age: int, target_month: int) -> dict[str, float]:
    reached = first_hit >= 0
    return {
        "p_fire_by_target_age": float(np.mean(reached & (first_hit <= target_month))),
        "p_fire_ever": float(np.mean(reached)),
        "median_fire_age": float(current_age + np.median(first_hit[reached]) / 12) if reached.any() else float("nan"),
    }


def run_monte_carlo(ctx: Context, progress: Callable[[float, str], None] | None = None) -> dict:
    """Full life-cycle Monte Carlo. Returns a compact, serialisable payload."""
    s = ctx.scenario
    income = income_yield_or_none(ctx)
    plan = build_plan(s, ctx.stats["geometric_real_net"], income_yield=income)
    spec = return_spec(s, plan.n_months)
    cb = (lambda f: progress(0.85 * f, f"Generowanie ścieżek stóp zwrotu: {int(f * spec.n_paths)} / {spec.n_paths}")) if progress else None
    nominal, gold_nom = simulate_paths(ctx, spec, cb)
    if progress:
        progress(0.88, "Symulacja przepływów: akumulacja i dekumulacja")
    real = deflate_returns(nominal, s.return_deflator)
    gold = deflate_returns(gold_nom, s.return_deflator) if gold_nom is not None else None
    ws = s.withdrawal
    note = None
    if ws.strategy == WithdrawalStrategy.INCOME_ONLY and income is None:
        ws = ws.model_copy(update={"strategy": WithdrawalStrategy.CONSTANT_REAL})
        note = "Brak danych o dochodzie portfela – zastosowano stałą realną wypłatę."
    res = run_lifecycle(real, plan, ws, income, gold)
    # accumulation-only run: distribution of the age at which the target is reached
    acc_plan = replace(plan, retirement_rule=RetirementRule.FIXED_AGE, fire_month=plan.max_work_month)
    acc = run_lifecycle(real, acc_plan, ws.model_copy(update={"strategy": WithdrawalStrategy.CONSTANT_REAL}), None, gold)
    if progress:
        progress(0.95, "Miary ryzyka: VaR, ES, percentyle")
    summ = summarize(res)
    fh = acc.first_hit_month
    summ.update(accumulation_summary(fh, s.profile.current_age, plan.fire_month))
    h = s.simulation.var_horizon_years * 12
    var = var_es(horizon_returns(nominal, h), s.simulation.var_confidence, s.profile.initial_capital, s.simulation.var_horizon_years)
    ages = res.ages()
    pct = np.percentile(res.wealth_start_year, [5, 25, 50, 75, 95], axis=0)
    fire_ages = np.where(fh >= 0, s.profile.current_age + fh / 12.0, np.nan)
    depl = np.where(res.depletion_month >= 0, s.profile.current_age + res.depletion_month / 12.0, np.nan)
    if progress:
        progress(1.0, "Zakończono")
    return {
        "summary": summ,
        "ages": ages,
        "wealth_percentiles": pct,
        "wealth_at_fire": res.wealth_start_year[:, min(plan.fire_month // 12, res.wealth_start_year.shape[1] - 1)],
        "terminal_wealth": res.terminal_wealth,
        "fire_ages": fire_ages,
        "depletion_ages": depl,
        "var": var,
        "horizon_returns": horizon_returns(nominal, h),
        "nominal_subset": nominal[:SENSITIVITY_PATHS],
        "gold_nominal_subset": gold_nom[:SENSITIVITY_PATHS] if gold_nom is not None else None,
        "capped": plan.accounts.capped if plan.accounts is not None else [],
        "target": plan.fire_target,
        "fire_month": plan.fire_month,
        "n_paths": spec.n_paths,
        "model": s.simulation.model.value,
        "seed": s.simulation.seed,
        "note": note,
        "sample_paths": res.wealth_start_year[:25],
    }


# ------------------------------------------------------------------ comparison of both phases


def compare_portfolio_phases(ctx: Context) -> dict:
    """Compare allocations with paired market draws and a common starting point for each phase."""
    s = ctx.scenario
    portfolio = s.portfolio
    candidates = {"Portfel aktywnego scenariusza": ctx.weights}
    errors = {}
    for method, name in [(OptimizationMethod.MIN_VARIANCE, "Minimalna zmienność"),
                         (OptimizationMethod.MAX_SHARPE, "Maksymalny Sharpe")]:
        try:
            result = pf.optimize_portfolio(method, ctx.moments, s.market.risk_free_rate, portfolio.min_weight,
                                           portfolio.max_weight, portfolio.allow_short)
        except (ValueError, pf.OptimizationError) as exc:
            errors[name] = str(exc)
            continue
        if result.success:
            candidates[name] = result.weights
        else:
            errors[name] = result.message

    withdrawal = s.withdrawal.model_copy(update={"strategy": WithdrawalStrategy.CONSTANT_REAL,
                                                 "constant_basis": "spending"})
    reference = s.model_copy(update={"withdrawal": withdrawal})
    real_net = ctx.stats["geometric_real_net"]
    income = income_yield_or_none(ctx)
    plan = build_plan(reference, real_net, income_yield=income)
    acc = replace(plan, retirement_rule=RetirementRule.FIXED_AGE, fire_month=plan.max_work_month)
    dec = decumulation_plan(reference, plan.fire_target, real_net, gold_real_annual(ctx), income)
    spec = return_spec(s, plan.n_months)
    offset = plan.fire_month
    rows = []
    for name, weights in candidates.items():
        candidate = replace(ctx, weights=weights)
        candidate.stats = portfolio_stats(candidate)
        taxable_yield = (income_yield_or_none(candidate) or 0.0) if plan.accounts is not None else 0.0
        nominal, gold_nominal = simulate_paths(candidate, spec)
        real = deflate_returns(nominal, s.return_deflator)
        gold = deflate_returns(gold_nominal, s.return_deflator) if gold_nominal is not None else None
        accumulation = run_lifecycle(real, replace(acc, taxable_income_yield=taxable_yield), withdrawal, None, gold)
        dec_gold = gold[:, offset:] if gold is not None else None
        withdrawals = summarize(run_lifecycle(real[:, offset:], replace(dec, taxable_income_yield=taxable_yield),
                                              withdrawal, None, dec_gold))
        rows.append({"portfolio": name, "weights": weights.tolist(),
                     **accumulation_summary(accumulation.first_hit_month, plan.current_age, offset),
                     "p_spending_covered": withdrawals["p_spending_covered"],
                     "p_not_depleted": withdrawals["p_not_depleted"]})
    return {"rows": rows, "errors": errors, "target": plan.fire_target, "n_paths": spec.n_paths,
            "accumulation_end_age": plan.current_age + plan.max_work_month // 12}


# ------------------------------------------------------------------ decumulation


def run_decumulation_lab(ctx: Context, start_capital: float, progress: Callable[[float, str], None] | None = None) -> dict:
    s = ctx.scenario
    n_months = (s.profile.life_horizon_age - s.profile.fire_age) * 12
    spec = return_spec(s, n_months)
    cb = (lambda f: progress(0.7 * f, f"Generowanie ścieżek: {int(f * spec.n_paths)} / {spec.n_paths}")) if progress else None
    nominal, gold_nom = simulate_paths(ctx, spec, cb)
    real = deflate_returns(nominal, s.return_deflator)
    gold = deflate_returns(gold_nom, s.return_deflator) if gold_nom is not None else None
    income = income_yield_or_none(ctx)
    variants = strategy_variants(s.withdrawal, income is not None)
    out = {}
    for i, (label, ws) in enumerate(variants.items()):
        res = run_decumulation(real, s, start_capital, ws, ctx.stats["geometric_real_net"], income, gold, gold_real_annual(ctx))
        summ = summarize(res)
        depl = np.where(res.depletion_month >= 0, s.profile.fire_age + res.depletion_month / 12.0, np.nan)
        out[label] = {
            "summary": summ,
            "wealth_percentiles": np.percentile(res.wealth_start_year, [5, 25, 50, 75, 95], axis=0),
            "consumption_median": np.nanmedian(res.consumption_year, axis=0) if np.isfinite(res.consumption_year).any() else None,
            "consumption_p10": np.nanpercentile(res.consumption_year, 10, axis=0) if np.isfinite(res.consumption_year).any() else None,
            "depletion_ages": depl,
            "ages": res.ages(),
            "strategy": ws.strategy.value,
        }
        if progress:
            progress(0.7 + 0.3 * (i + 1) / len(variants), f"Strategia: {label}")
    return {"variants": out, "start_capital": start_capital, "required_spending": required_capital(s).monthly_spending,
            "income_available": income is not None, "n_paths": spec.n_paths}


def label_strategy(code: str) -> str:
    return STRATEGY_LABELS.get(code, code)


# ------------------------------------------------------------------ assumption checks

OPTIMISTIC_REAL_RETURN = 0.06  # long-run real geometric return of global equities is usually put at ~4–6%
LONG_DECUMULATION_YEARS = 35  # the 4% rule (Bengen, Trinity study) was derived for ~30 years of withdrawals
LONG_HORIZON_SWR = 0.035


def assumption_warnings(ctx: Context) -> list[str]:
    """Plain-language warnings about assumptions that make the plan look better than it probably is."""
    s = ctx.scenario
    out: list[str] = []
    real_net = ctx.stats.get("geometric_real_net") if ctx.stats else None
    if real_net is not None and np.isfinite(real_net) and real_net > OPTIMISTIC_REAL_RETURN:
        out.append(
            f"Oczekiwany realny zwrot portfela po kosztach to {real_net * 100:.1f}% rocznie, liczony ze średniej z ostatnich "
            f"{s.market.estimation_years} lat. To dużo powyżej długoterminowych założeń dla akcji (ok. 4–6% realnie). "
            "Rozważ „Korektę oczekiwanej stopy” w Laboratorium ryzyka albo dłuższy okres estymacji."
            .replace(".", ",", 1))
    if s.market.history_inflation is None and s.market.data_source != "demo":
        out.append(
            "Historyczne zwroty są zamieniane na realne inflacją scenariusza "
            f"({s.profile.inflation * 100:.1f}%), a nie inflacją z okresu danych. Jeśli w latach estymacji inflacja była "
            "wyższa, realny zwrot jest zawyżony. Podaj średnią inflację okresu w ustawieniach danych.".replace(".", ",", 1))
    years = s.profile.life_horizon_age - s.profile.fire_age
    if years > LONG_DECUMULATION_YEARS and s.fire.swr > LONG_HORIZON_SWR:
        out.append(
            f"Wypłaty mają trwać {years} lat, a stopa wypłat (SWR) to {s.fire.swr * 100:.2f}%. Reguła 4% powstała dla ok. 30 lat "
            "wypłat; przy dłuższym horyzoncie ostrożniej przyjąć ok. 3,25–3,5%.".replace(".", ",", 1))
    return out
