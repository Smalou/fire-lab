"""SQLite store of Yahoo Finance data – tested with a fake downloader (no network)."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from services.market_data import DataUnavailableError, load_yfinance
from services.price_store import PriceStore


class FakeYahoo:
    """Simulates yf.download: back-adjusted Adj Close, split-adjusted Close, dividends on ex-days."""

    def __init__(self, tickers, until="2024-06-28"):
        self.days = pd.bdate_range("2015-01-01", until)
        rng = np.random.default_rng(7)
        self.close = pd.DataFrame(
            {t: 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, len(self.days)))) for t in tickers}, index=self.days
        )
        self.div = pd.DataFrame(0.0, index=self.days, columns=tickers)
        self.calls: list[tuple[tuple[str, ...], str]] = []
        self.fail = False

    def advance(self, until):
        new = pd.bdate_range(self.days[-1] + pd.Timedelta(days=1), until)
        rng = np.random.default_rng(len(self.days))
        last = self.close.iloc[-1]
        ext = pd.DataFrame({t: last[t] * np.exp(np.cumsum(rng.normal(0, 0.01, len(new)))) for t in self.close}, index=new)
        self.close = pd.concat([self.close, ext])
        self.div = pd.concat([self.div, pd.DataFrame(0.0, index=new, columns=self.close.columns)])
        self.days = self.close.index

    def adj(self):
        prev = self.close.shift(1)
        factor = (1 - self.div / prev).fillna(1.0)
        # Yahoo: each dividend multiplies all *earlier* prices by (1 - D / close_before_ex_day)
        cum = factor[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
        return self.close * cum

    def __call__(self, tickers, start, end):
        self.calls.append((tuple(tickers), start))
        if self.fail:
            raise ConnectionError("Yahoo zablokowane")
        sl = slice(pd.Timestamp(start), None)
        cols = [t for t in tickers if t in self.close]
        return {"Adj Close": self.adj().loc[sl, cols].reindex(columns=tickers),
                "Close": self.close.loc[sl, cols].reindex(columns=tickers),
                "Dividends": self.div.loc[sl, cols].reindex(columns=tickers)}


@pytest.fixture
def store(db_target):
    return PriceStore(db_target)


def _stored_equals_fresh(store, yahoo, tickers):
    got = store.read(tickers)
    exp = yahoo(tickers, "1990-01-01", None)
    for f in ("Adj Close", "Close", "Dividends"):
        pd.testing.assert_frame_equal(got[f], exp[f].astype(float), check_freq=False, rtol=1e-9)


def test_first_sync_downloads_full_history(store):
    y = FakeYahoo(["A", "B"])
    rep = store.sync(["A", "B"], y)
    assert sorted(rep.full) == ["A", "B"] and rep.ok
    info = store.info()
    assert info["A"].n_rows == len(y.days) and info["A"].last_day == y.days[-1]
    _stored_equals_fresh(store, y, ["A", "B"])


def test_recent_data_is_not_downloaded_again(store):
    y = FakeYahoo(["A"])
    store.sync(["A"], y)
    rep = store.sync(["A"], y)
    assert rep.skipped == ["A"] and len(y.calls) == 1
    store.expire()
    store.sync(["A"], y)
    assert len(y.calls) == 2


def test_incremental_sync_fetches_only_new_days(store):
    y = FakeYahoo(["A", "B"])
    store.sync(["A", "B"], y)
    y.advance("2024-07-31")
    rep = store.sync(["A", "B"], y, now=datetime.now() + timedelta(days=1))
    assert rep.appended == {"A": 23, "B": 23} and not rep.full
    assert pd.Timestamp(y.calls[-1][1]) == pd.Timestamp("2024-06-18")  # last day − overlap
    _stored_equals_fresh(store, y, ["A", "B"])


def test_new_dividend_rescales_stored_adjusted_history(store):
    y = FakeYahoo(["A"])
    store.sync(["A"], y)
    y.advance("2024-07-31")
    y.div.loc["2024-07-15", "A"] = 2.0
    rep = store.sync(["A"], y, force=True)
    assert rep.rescaled == ["A"] and not rep.full
    _stored_equals_fresh(store, y, ["A"])


def test_split_triggers_full_redownload(store):
    y = FakeYahoo(["A"])
    store.sync(["A"], y)
    y.advance("2024-07-31")
    y.close["A"] /= 4  # Yahoo restates the whole history after a 4:1 split
    rep = store.sync(["A"], y, force=True)
    assert rep.full == ["A"]
    _stored_equals_fresh(store, y, ["A"])


def test_new_ticker_alongside_known_ones(store):
    y = FakeYahoo(["A", "B"])
    store.sync(["A"], y)
    rep = store.sync(["A", "B"], y, force=True)
    assert rep.full == ["B"] and rep.appended == {"A": 0}


def test_offline_keeps_stored_data_and_records_error(store):
    y = FakeYahoo(["A"])
    store.sync(["A"], y)
    y.fail = True
    rep = store.sync(["A"], y, force=True)
    assert "A" in rep.failed
    assert store.info()["A"].last_error == "Yahoo zablokowane"
    assert store.info()["A"].n_rows == len(y.days)


def test_load_yfinance_reads_from_store_and_works_offline(db_target):
    store = PriceStore(db_target)
    y = FakeYahoo(["EUNL.DE", "EURPLN=X"])
    y.close["EURPLN=X"] = 4.3
    store.sync(["EUNL.DE", "EURPLN=X"], y)
    md = load_yfinance(["EUNL.DE"], "PLN", store=store, downloader=y)
    assert md.source == "yfinance" and not md.warnings
    assert md.prices["EUNL.DE"].notna().sum() > 100
    assert len(y.calls[0][0]) == 2  # instrument + its FX rate
    eur_month_end = y.adj()["EUNL.DE"].resample("ME").last()
    assert md.prices["EUNL.DE"].iloc[-1] == pytest.approx(eur_month_end.iloc[-1] * 4.3)
    y.fail = True
    store.sync(["EUNL.DE", "EURPLN=X"], y, force=True)
    n_calls = len(y.calls)
    md2 = load_yfinance(["EUNL.DE"], "PLN", store=PriceStore(db_target), downloader=y)
    assert len(y.calls) == n_calls
    pd.testing.assert_frame_equal(md.prices, md2.prices)
    assert "zapisanych notowań" in md2.warnings[0]


def test_load_yfinance_without_data_and_network_explains(tmp_path):
    y = FakeYahoo(["X"])
    y.fail = True
    with pytest.raises(DataUnavailableError, match="Brak notowań we wspólnej bazie"):
        load_yfinance(["X"], "USD", store=PriceStore(tmp_path / "p.db"), downloader=y)
    assert not y.calls


def test_load_yfinance_converts_custom_ticker_currency(tmp_path):
    y = FakeYahoo(["CUSTOM", "USDPLN=X"])
    y.close["USDPLN=X"] = 4.0
    data = load_yfinance(["CUSTOM"], "PLN", store=PriceStore(tmp_path / "p.db"), downloader=y,
                         refresh=True, custom_currencies={"CUSTOM": "USD"})
    local_prices = y.adj()["CUSTOM"].resample("ME").last()
    assert data.prices["CUSTOM"].iloc[-1] == pytest.approx(local_prices.iloc[-1] * 4.0)
