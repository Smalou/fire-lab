"""Polish retail treasury bonds (obligacje skarbowe): offer defaults and interest model.

The model turns one holding into a deterministic path of **nominal, after-tax
liquidation values** per month, which the life-cycle engine deflates with the
scenario inflation. Conventions (documented on the methodology page):

* Rate kinds: ``fixed`` (OTS, TOS – rate known for the whole term),
  ``nbp`` (ROR, DOR – NBP reference rate + margin, reset monthly; the first
  month at the offer rate) and ``cpi`` (COI, EDO, ROS, ROD – first year at the
  offer rate, later CPI + margin; with deflation only the margin).
  No live data is used: the long-run NBP rate and the CPI path are assumptions
  (CPI defaults to the scenario inflation).
* Payout: ``coupon`` bonds (ROR, DOR monthly, COI yearly, OTS at maturity) pay
  interest during the term; Belka tax is withheld from every coupon and the
  rest is assumed reinvested.
  ``capitalised`` bonds (TOS, EDO, ROS, ROD) compound gross and Belka is paid
  at redemption on the accumulated interest, so the value shown at any month is
  the after-tax amount one would receive (1 + (F − 1)(1 − t)).
* At maturity the money is rolled over into a new series of the same type on
  the same terms (``rollover``) – the swap discount ("zamiana") is ignored.
* Every existing holding and every monthly purchase is treated as if it started
  a new term today (one cohort) – the first-year bonus of older bonds is ignored.
* Early-redemption fee (zł per 100 zł bond) is charged when bonds are sold to
  fund spending and in the after-tax valuation; it is capped by the interest
  accrued since the last payment and is zero at maturity (``early_fee_path``).
"""

from __future__ import annotations

import numpy as np

# Offer valid for purchases in November 2026 (MF, obligacjeskarbowe.pl). Editable in the app.
# code: (label, term_months, rate_kind, payout, first_rate, margin, early_fee_per_100, family_only)
BOND_TYPES: dict[str, dict] = {
    "OTS": dict(label="OTS – 3-miesięczne", term=3, kind="fixed", payout="coupon", first_rate=0.0200, margin=0.0, fee=0.0),
    "ROR": dict(label="ROR – roczne", term=12, kind="nbp", payout="coupon", first_rate=0.0400, margin=0.0, fee=0.50),
    "DOR": dict(label="DOR – 2-letnie", term=24, kind="nbp", payout="coupon", first_rate=0.0415, margin=0.0015, fee=0.70),
    "TOS": dict(label="TOS – 3-letnie", term=36, kind="fixed", payout="capitalised", first_rate=0.0440, margin=0.0, fee=1.00),
    "COI": dict(label="COI – 4-letnie", term=48, kind="cpi", payout="coupon", first_rate=0.0475, margin=0.0150, fee=2.00),
    "EDO": dict(label="EDO – 10-letnie", term=120, kind="cpi", payout="capitalised", first_rate=0.0535, margin=0.0200, fee=3.00),
    "ROS": dict(label="ROS – 6-letnie rodzinne", term=72, kind="cpi", payout="capitalised", first_rate=0.0500, margin=0.0200,
                fee=2.00, family=True),
    "ROD": dict(label="ROD – 12-letnie rodzinne", term=144, kind="cpi", payout="capitalised", first_rate=0.0560, margin=0.0250,
                fee=3.00, family=True),
}
BOND_CODES = tuple(BOND_TYPES)
OFFER_DATE = "listopad 2026"
NBP_REFERENCE_RATE = 0.0375  # in force since 5.03.2026

RATE_KIND_LABELS = {"fixed": "stałe", "nbp": "zmienne (stopa ref. NBP + marża)", "cpi": "indeksowane inflacją (CPI + marża)"}
PAYOUT_LABELS = {"coupon": "odsetki wypłacane (kupon)", "capitalised": "kapitalizacja, wypłata na koniec"}


def _pct(x: float) -> str:
    return f"{x * 100:.2f}%".replace(".", ",")


def describe(code: str) -> str:
    """One-line plain-language description of a bond type (Polish)."""
    t = BOND_TYPES[code]
    months = t["term"]
    if months < 12:
        term = f"{months} mies."
    else:
        y = months // 12
        term = f"{y} " + ("rok" if y == 1 else "lata" if y < 5 else "lat")
    rate = {"fixed": f"oprocentowanie stałe {_pct(t['first_rate'])}",
            "nbp": f"stopa referencyjna NBP + {_pct(t['margin'])} (1. miesiąc {_pct(t['first_rate'])})",
            "cpi": f"1. rok {_pct(t['first_rate'])}, potem inflacja + {_pct(t['margin'])}"}[t["kind"]]
    fee = f"opłata za wcześniejszy wykup {t['fee']:.2f} zł od 100 zł".replace(".", ",") if t["fee"] else "bez opłaty za wykup"
    extra = " Tylko dla rodzin pobierających 800+." if t.get("family") else ""
    return f"{term}; {rate}; {PAYOUT_LABELS[t['payout']]}; {fee}.{extra}"


def annual_rate(kind: str, year_in_term: int, first_rate: float, margin: float, nbp_rate: float, cpi: float) -> float:
    """Nominal gross annual rate in the given year of a term (0 = first year)."""
    if kind == "fixed":
        return first_rate
    if kind == "nbp":
        later = max(nbp_rate + margin, 0.0)
        return (first_rate + 11 * later) / 12 if year_in_term == 0 else later
    return first_rate if year_in_term == 0 else max(cpi, 0.0) + margin


def coupon_months(code: str) -> int:
    """Months between interest payments (taxable events); capitalised bonds pay only at maturity."""
    t = BOND_TYPES[code]
    if t["payout"] == "capitalised" or t["term"] < 12:
        return t["term"]
    return 1 if t["kind"] == "nbp" else 12


def nominal_value_path(code: str, n_months: int, *, first_rate: float, margin: float, nbp_rate: float, cpi: float,
                       tax: float, rollover: bool = True) -> np.ndarray:
    """After-tax nominal value of 1 zł invested at month 0, at the *end* of months 0..n-1 (shape (n,)).

    Interest accrues gross within a coupon period; the value shown is net of the Belka tax that is
    due at the next interest payment (coupon or redemption). After each payment the net amount is
    reinvested. Without rollover the money stays as cash (0% nominal) after the first maturity.
    """
    t = BOND_TYPES[code]
    term = t["term"]
    period = coupon_months(code)
    out = np.empty(n_months)
    principal = 1.0  # after-tax amount at the start of the current coupon period
    gross = 1.0  # gross growth factor within the current coupon period
    matured = False
    for m in range(n_months):
        if matured:
            out[m] = principal
            continue
        k = m % term  # month within the term
        r = annual_rate(t["kind"], k // 12, first_rate, margin, nbp_rate, cpi)
        if period <= 12:  # simple interest for the coupon period (ROR/DOR monthly, OTS 3 months, COI yearly)
            r_m = (1 + r * period / 12) ** (1 / period) - 1
        else:  # capitalised: yearly compounding within the term
            r_m = (1 + r) ** (1 / 12) - 1
        gross *= 1 + r_m
        out[m] = principal * (1 + (gross - 1) * (1 - tax))
        if (k + 1) % period == 0:  # interest paid (taxed) and reinvested
            principal, gross = out[m], 1.0
            if k == term - 1 and not rollover:
                matured = True
    return out


def early_fee_path(code: str, n_months: int, fee_per_100: float, *, first_rate: float, margin: float, nbp_rate: float,
                   cpi: float, tax: float, rollover: bool = True) -> np.ndarray:
    """Early-redemption cost as a share of the current value at the *start* of months 0..n-1 (shape (n,)).

    The fee is ``fee_per_100`` zł per 100 zł of the amount invested in the current term, but it never exceeds
    the interest accrued (and not yet paid out) at that moment, and nothing is charged at maturity – so it is
    zero right after a purchase, a coupon payment or a rollover.
    """
    t = BOND_TYPES[code]
    term = t["term"]
    period = coupon_months(code)
    v = nominal_value_path(code, n_months, first_rate=first_rate, margin=margin, nbp_rate=nbp_rate, cpi=cpi, tax=tax,
                           rollover=rollover)
    out = np.zeros(n_months)
    face = 1.0  # amount invested at the start of the current term (after-tax value then)
    since_payment = 1.0  # value right after the last interest payment
    for m in range(n_months):
        prev = 1.0 if m == 0 else v[m - 1]
        k_prev = (m - 1) % term if m > 0 else None
        if m > 0 and (k_prev + 1) % period == 0:  # interest was paid at the end of month m-1
            since_payment = prev
        if m > 0 and k_prev == term - 1:  # term ended (redeemed / rolled over)
            face = prev
            if not rollover:
                break
        accrued = max(prev - since_payment, 0.0)
        out[m] = min(fee_per_100 / 100.0 * face, accrued) / prev if prev > 0 else 0.0
    return out


def monthly_growth(code: str, n_months: int, **kw) -> np.ndarray:
    """Month-on-month nominal after-tax growth rates (shape (n,)) – what the engine applies each month."""
    v = nominal_value_path(code, n_months, **kw)
    prev = np.concatenate([[1.0], v[:-1]])
    return v / prev - 1.0


def effective_annual(code: str, years: int = 10, **kw) -> float:
    """Average after-tax nominal annual return over ``years`` (for display)."""
    v = nominal_value_path(code, years * 12, **kw)
    return float(v[-1] ** (1 / years) - 1)
