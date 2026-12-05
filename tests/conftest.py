import os
import sys
import uuid
from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True, scope="session")
def _isolated_database(tmp_path_factory):
    """Never touch data/fire_lab.db from tests."""
    from services import catalog
    from services.price_store import PriceStore

    os.environ["FIRE_LAB_DB"] = str(tmp_path_factory.mktemp("db") / "fire_lab_test.db")
    demo = pd.read_csv(ROOT / "data/demo/synthetic_monthly_prices.csv", index_col=0, parse_dates=True)
    by_class = {i.asset_class: i.id for i in catalog.instruments("demo")}
    prices = pd.DataFrame({
        i.id: demo[by_class.get(i.asset_class, "SYN_GLOBAL")]
        for i in catalog.instruments("yfinance")
    })
    for currency in ("USD", "EUR", "PLN"):
        for base in ("USD", "EUR", "PLN"):
            if currency != base:
                prices[catalog.fx_ticker(currency, base)] = 1.0
    PriceStore().import_frames({"Adj Close": prices, "Close": prices, "Dividends": prices * 0}, list(prices))
    yield


PG_TEST_URL = os.environ.get("FIRE_LAB_TEST_POSTGRES_URL")


def _with_search_path(url: str, schema: str) -> str:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query["options"] = f"-csearch_path={schema}"
    return urlunsplit(parts._replace(query=urlencode(query)))


@pytest.fixture(params=["sqlite", "postgres"])
def db_target(request, tmp_path):
    """Database location for repository tests: a temp SQLite file, and – when
    FIRE_LAB_TEST_POSTGRES_URL is set – a fresh schema in that PostgreSQL database."""
    if request.param == "sqlite":
        yield str(tmp_path / "t.db")
        return
    if not PG_TEST_URL:
        pytest.skip("FIRE_LAB_TEST_POSTGRES_URL not set")
    import psycopg

    from services import sql

    schema = f"t_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(PG_TEST_URL, autocommit=True) as con:
        con.execute(f"CREATE SCHEMA {schema}")
    try:
        yield _with_search_path(PG_TEST_URL, schema)
    finally:
        sql.close_pools()
        with psycopg.connect(PG_TEST_URL, autocommit=True) as con:
            con.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def toy_returns() -> pd.DataFrame:
    """Deterministic synthetic monthly returns of 4 assets (test-only data)."""
    rng = np.random.default_rng(123)
    idx = pd.date_range("2005-01-31", periods=180, freq="ME")
    mu = np.array([0.007, 0.006, 0.003, 0.004])
    vol = np.array([0.045, 0.05, 0.012, 0.04])
    corr = np.array([[1, 0.8, 0.1, 0.0], [0.8, 1, 0.15, 0.05], [0.1, 0.15, 1, 0.2], [0.0, 0.05, 0.2, 1]])
    cov = np.outer(vol, vol) * corr
    x = rng.multivariate_normal(mu, cov, size=len(idx))
    return pd.DataFrame(x, index=idx, columns=["EQ1", "EQ2", "BOND", "GOLD"])


@pytest.fixture
def toy_classes() -> dict:
    return {"EQ1": "global_equity", "EQ2": "us_equity", "BOND": "bonds", "GOLD": "gold"}
