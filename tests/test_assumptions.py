from types import SimpleNamespace

from core.models import FireSettings, InvestorProfile, MarketSettings, Scenario
from services.analytics import assumption_warnings


def ctx(real_net: float, **kw) -> SimpleNamespace:
    prof = InvestorProfile(current_age=30, fire_age=kw.pop("fire_age", 50), life_horizon_age=95)
    s = Scenario(profile=prof, fire=FireSettings(swr=kw.pop("swr", 0.04)), market=MarketSettings(**kw))
    return SimpleNamespace(scenario=s, stats={"geometric_real_net": real_net})


def test_warns_about_optimistic_return_long_horizon_and_history_inflation():
    msgs = assumption_warnings(ctx(0.08, data_source="snapshot"))
    assert len(msgs) == 3
    assert "8,0%" in msgs[0] and "inflacją scenariusza" in msgs[1] and "45 lat" in msgs[2]


def test_no_warnings_for_cautious_plan():
    assert assumption_warnings(ctx(0.04, fire_age=60, swr=0.035, data_source="snapshot", history_inflation=0.04)) == []
