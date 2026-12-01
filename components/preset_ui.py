"""Ready-made starting portfolios (risk profiles) – one look shared by the wizard, its result and the portfolio builder."""

from __future__ import annotations

import streamlit as st

from components.formatting import fmt_money, fmt_pct
from services import catalog
from services import wizard as wz


def stocks_share(profile: str) -> float:
    return sum(v for k, v in wz.RISK_PROFILES[profile].classes.items() if k.endswith("equity"))


def composition(weights: dict[str, float]) -> None:
    """Concrete instruments with their weights (largest first)."""
    for asset, wgt in sorted(weights.items(), key=lambda kv: -kv[1]):
        st.progress(min(max(wgt, 0.0), 1.0), text=f"{catalog.display_name(asset)} · **{fmt_pct(wgt, 0)}**")


def profile_summary(profile: str) -> None:
    p = wz.RISK_PROFILES[profile]
    st.markdown(p.blurb)
    st.markdown(f"- Akcje: **{fmt_pct(stocks_share(profile), 0)}**, reszta to bezpieczniejsze aktywa\n"
                f"- W bardzo złym roku portfel może stracić ok. **{fmt_pct(-p.worst_year, 0)}** "
                f"(przy {fmt_money(100_000)} to {fmt_money(-p.worst_year * 100_000)})")


def profile_card(profile: str, source: str, reasons: list[str] | None = None, title: str | None = None) -> None:
    """Bordered card: name, why, what it means, and the concrete instruments."""
    p = wz.RISK_PROFILES[profile]
    with st.container(border=True):
        c1, c2 = st.columns([3, 2], gap="medium")
        with c1:
            st.markdown(f"#### {p.icon} {title or p.label}")
            if reasons:
                st.markdown("**Dlaczego ten portfel?**\n" + "\n".join(f"- {r}" for r in reasons))
            profile_summary(profile)
        with c2:
            if source == "csv":
                st.caption("Masz wczytany własny plik CSV – skład portfela zostaje bez zmian.")
                labels = catalog.asset_class_labels()
                for cls_key, wgt in sorted(p.classes.items(), key=lambda kv: -kv[1]):
                    st.progress(wgt, text=f"{labels.get(cls_key, cls_key)} · **{fmt_pct(wgt, 0)}**")
            else:
                st.caption("Skład portfela startowego")
                composition(wz.preset_portfolio(profile, source))


# --------------------------------------------------------------------------- where the portfolio is held

WRAPPER_LABELS = {"ikze": "IKZE", "ike": "IKE", "oki": "OKI", "taxable": "Zwykły rachunek maklerski"}
WRAPPER_ICONS = {"ikze": ":material/receipt_long:", "ike": ":material/savings:", "oki": ":material/account_balance_wallet:",
                 "taxable": ":material/account_balance:"}
OWNER = {"self": "Ty", "spouse": "partner"}


def wrapper_rows(rows: list[tuple[str, str, float]], with_partner: bool, why: bool = True) -> None:
    """One line per account: icon, name (owner), monthly amount, short reason."""
    total = sum(m for _, _, m in rows) or 1.0
    for kind, owner, monthly in rows:
        who = f" · {OWNER[owner]}" if with_partner else ""
        line = f"{WRAPPER_ICONS[kind]} **{WRAPPER_LABELS[kind]}{who}** – {fmt_money(monthly)}/mies. ({fmt_pct(monthly / total, 0)})"
        if why:
            line += f"  \n:gray[{wz.WRAPPER_WHY[kind]}]"
        st.markdown(line)


def scenario_wrappers(s) -> list[tuple[str, str, float]]:
    """Monthly flows of the scenario that follow the market portfolio: IKZE/IKE/OKI/regular accounts + main portfolio."""
    rows: list[tuple[str, str, float]] = []
    hh = s.household
    if hh.enabled:
        for a in hh.accounts:
            if a.enabled and a.kind in WRAPPER_LABELS and (a.owner == "self" or hh.joint_planning) and a.monthly_own > 0:
                rows.append((a.kind, a.owner, a.monthly_own))
    if s.profile.monthly_contribution > 0:
        rows.append(("taxable", "self", s.profile.monthly_contribution))
    return rows
