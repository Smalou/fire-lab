import json

import pytest

from core.models import Scenario
from services.scenarios import ImportErrorPL, clone, default_scenarios, from_json, remap_portfolio_to_source, to_json


def test_defaults_are_valid_and_distinct():
    sc = default_scenarios()
    assert [s.name for s in sc] == ["Przykład · Ostrożny", "Przykład · Zrównoważony", "Przykład · Wzrostowy",
                                    "Przykład · Dynamiczny", "Przykład · Rodzina z kontami"]
    for s in sc:
        assert s.market.data_source == "yfinance"
        assert abs(sum(s.portfolio.weights) - 1) < 1e-9
    assert len({s.id for s in sc}) == 5
    assert sc[4].household.enabled and not sc[0].household.enabled


def test_example_portfolios_are_the_wizard_presets():
    """Examples use exactly the wizard's ready-made portfolios, and differ only in the portfolio."""
    from services.wizard import preset_portfolio

    sc = default_scenarios()
    for s, key in zip(sc, ("ostrozny", "zrownowazony", "wzrostowy", "dynamiczny")):
        assert s.portfolio.preset == key
        assert dict(zip(s.portfolio.assets, s.portfolio.weights)) == pytest.approx(preset_portfolio(key, "yfinance"))
    base = sc[0].model_dump(exclude={"id", "name", "description", "portfolio", "created_at", "updated_at"})
    for s in sc[1:4]:
        assert s.model_dump(exclude={"id", "name", "description", "portfolio", "created_at", "updated_at"}) == base


def test_json_roundtrip_preserves_everything():
    sc = default_scenarios()
    back = from_json(to_json(sc))
    assert [b.model_dump() for b in back] == [s.model_dump() for s in sc]


def test_import_single_scenario_and_id_conflict():
    s = default_scenarios()[0]
    raw = json.dumps(s.model_dump(mode="json"))
    out = from_json(raw, existing_ids={s.id})
    assert out[0].id != s.id and out[0].name == s.name


def test_import_errors_are_polish():
    with pytest.raises(ImportErrorPL, match="JSON"):
        from_json("{not json")
    bad = default_scenarios()[0].model_dump(mode="json")
    bad["profile"]["fire_age"] = 10
    with pytest.raises(ImportErrorPL, match="Scenariusz 1"):
        from_json(json.dumps({"scenarios": [bad]}))
    bad = default_scenarios()[0].model_dump(mode="json")
    bad["portfolio"]["weights"] = [0.5] * len(bad["portfolio"]["weights"])
    with pytest.raises(ImportErrorPL):
        from_json(json.dumps(bad))


def test_clone_and_fingerprint():
    s = default_scenarios()[0]
    c = clone(s)
    assert c.id != s.id and c.name.endswith("(kopia)")
    assert c.fingerprint("portfolio", "market") == s.fingerprint("portfolio", "market")
    c.profile.monthly_contribution += 1
    assert c.fingerprint("profile") != s.fingerprint("profile")
    assert c.fingerprint("portfolio") == s.fingerprint("portfolio")  # presentation-independent


def test_weights_must_sum_to_one():
    s = default_scenarios()[0].model_dump()
    s["portfolio"]["weights"][0] += 0.1
    with pytest.raises(ValueError):
        Scenario.model_validate(s)


def test_remap_to_yfinance_keeps_classes():
    s = default_scenarios("demo")[0]
    p = remap_portfolio_to_source(s, "yfinance")
    assert abs(sum(p.weights) - 1) < 1e-9
    assert all(not a.startswith("SYN_") for a in p.assets)

def test_upgrade_only_untouched_demo_examples():
    from services.scenarios import upgrade_demo_examples

    old, edited, *_ = default_scenarios("demo")
    edited.profile.monthly_contribution += 100
    a, b = upgrade_demo_examples([old, edited])
    assert a.id == old.id and a.market.data_source == "yfinance"
    assert a.portfolio == default_scenarios()[0].portfolio
    assert b is edited
