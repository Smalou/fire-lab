"""Database store (SQLite or PostgreSQL) of daily Yahoo Finance data with incremental refresh (no Streamlit).

Why
---
Yahoo Finance is an unofficial, rate-limited source that is sometimes down or blocked.
Every series downloaded once is therefore kept in the app database and later only the
missing days are fetched. When Yahoo cannot be reached, the app keeps working on the
stored data and says how old it is.

Tables (shared by all profiles – market data is not personal)
------
market_prices  – one row per (ticker, day): adjusted close, close, dividend (local currency)
market_series  – one row per ticker: covered range, last successful download, last error

The tables are created idempotently here and do not use the schema version of ``services/db.py``,
so they do not interfere with its migrations. The database is chosen like in ``services/db.py``
(``services/sql.py``): local SQLite file by default, PostgreSQL when ``DATABASE_URL`` is set – then
every instance of the app (and ``scripts/sync_market_db.py`` run on your own computer) shares one cache.

Incremental refresh and corporate actions
-----------------------------------------
Yahoo's adjusted close is *back-adjusted*: after every new dividend all earlier values are
multiplied by a constant factor; a split rescales the whole close history as well. Each
refresh therefore re-downloads an overlap of ``OVERLAP_DAYS`` and compares it with the store:

* close differs on the overlap (split or data revision) → the whole ticker is downloaded again;
* only the adjusted close differs by a constant ratio (new dividend) → stored history is rescaled
  by that ratio, which is exactly what Yahoo does to the full series;
* otherwise new rows are appended (overlap rows are replaced by the fresh values).
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pandas as pd

from services import sql

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = sql.DEFAULT_PATH
SCHEMA_LOCK_KEY = 7_031_002  # pg_advisory_xact_lock key for creating the tables
DEFAULT_START = "1993-01-01"
OVERLAP_DAYS = 10
MAX_AGE = timedelta(hours=6)  # do not ask Yahoo again within this time unless forced
CLOSE_TOL = 1e-4  # relative difference of close on the overlap that triggers a full re-download
ADJ_TOL = 1e-6  # relative difference of the adjusted-close ratio that triggers a rescale

FIELDS = ("Adj Close", "Close", "Dividends")
# Downloader contract (same as services.market_data.download_yfinance):
#   (tickers, start, end) -> {"Adj Close": df, "Close": df, "Dividends": df}, daily index, one column per ticker
Downloader = Callable[[list[str], "str | None", "str | None"], dict[str, pd.DataFrame]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS market_prices (
    ticker    TEXT NOT NULL,
    day       TEXT NOT NULL,              -- ISO date YYYY-MM-DD
    adj_close REAL,
    close     REAL,
    dividend  REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (ticker, day)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS market_series (
    ticker      TEXT PRIMARY KEY,
    first_day   TEXT,
    last_day    TEXT,
    n_rows      INTEGER NOT NULL DEFAULT 0,
    fetched_at  TEXT,                     -- last successful contact with Yahoo for this ticker
    source      TEXT NOT NULL DEFAULT 'yfinance',
    last_error  TEXT
);
"""

_LOCK = threading.Lock()  # one refresh at a time per process (Streamlit runs sessions in threads)


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


@dataclass
class SeriesInfo:
    ticker: str
    first_day: pd.Timestamp | None
    last_day: pd.Timestamp | None
    n_rows: int
    fetched_at: datetime | None
    source: str
    last_error: str | None


@dataclass
class SyncReport:
    appended: dict[str, int] = field(default_factory=dict)  # ticker -> new rows
    full: list[str] = field(default_factory=list)  # downloaded from scratch (new, split or revision)
    rescaled: list[str] = field(default_factory=list)  # adjusted history rescaled after a new dividend
    skipped: list[str] = field(default_factory=list)  # fresh enough, no request sent
    failed: dict[str, str] = field(default_factory=dict)  # ticker -> error message

    @property
    def ok(self) -> bool:
        return not self.failed


class PriceStore:
    def __init__(self, path: str | os.PathLike | None = None) -> None:
        self.target = sql.resolve_target(path)
        if isinstance(self.target, Path):
            self.target.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            sql.lock_schema(con, SCHEMA_LOCK_KEY)
            con.executescript(SCHEMA)

    @property
    def path(self) -> Path | None:
        """SQLite file (``None`` for Postgres)."""
        return self.target if isinstance(self.target, Path) else None

    def describe(self) -> str:
        return sql.describe(self.target)

    @contextmanager
    def connect(self) -> Iterator[Any]:
        with sql.connect(self.target, timeout=30, foreign_keys=False) as con:
            yield con

    # ------------------------------------------------------------------ status
    def info(self, tickers: Iterable[str] | None = None) -> dict[str, SeriesInfo]:
        sql, args = "SELECT ticker, first_day, last_day, n_rows, fetched_at, source, last_error FROM market_series", []
        tickers = list(tickers) if tickers is not None else None
        if tickers is not None:
            if not tickers:
                return {}
            sql += f" WHERE ticker IN ({','.join('?' * len(tickers))})"
            args = tickers
        with self.connect() as con:
            rows = con.execute(sql, args).fetchall()
        ts = lambda v: pd.Timestamp(v) if v else None  # noqa: E731
        return {
            r[0]: SeriesInfo(r[0], ts(r[1]), ts(r[2]), r[3], datetime.fromisoformat(r[4]) if r[4] else None, r[5], r[6])
            for r in rows
        }

    def revision(self) -> str:
        """Latest successful import or refresh, used to invalidate app caches."""
        with self.connect() as con:
            return con.execute("SELECT MAX(fetched_at) FROM market_series").fetchone()[0] or ""

    def expire(self, tickers: Iterable[str] | None = None) -> None:
        """Make the next ``sync`` contact Yahoo even if the data was refreshed recently."""
        with self.connect() as con:
            if tickers is None:
                con.execute("UPDATE market_series SET fetched_at = NULL")
            else:
                con.executemany("UPDATE market_series SET fetched_at = NULL WHERE ticker = ?", [(t,) for t in tickers])

    # ------------------------------------------------------------------ read
    def read(self, tickers: list[str]) -> dict[str, pd.DataFrame]:
        """Stored daily data in the same layout as ``download_yfinance`` returns."""
        if not tickers:
            return {f: pd.DataFrame() for f in FIELDS}
        cols = ["ticker", "day", "adj_close", "close", "dividend"]
        with self.connect() as con:
            rows = con.execute(
                f"SELECT {', '.join(cols)} FROM market_prices "
                f"WHERE ticker IN ({','.join('?' * len(tickers))}) ORDER BY day",
                tickers,
            ).fetchall()
        df = pd.DataFrame([tuple(r) for r in rows], columns=cols)
        for c in ("adj_close", "close", "dividend"):
            df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
        df["day"] = pd.to_datetime(df["day"])
        out = {}
        for f, col in zip(FIELDS, ("adj_close", "close", "dividend")):
            wide = df.pivot(index="day", columns="ticker", values=col) if not df.empty else pd.DataFrame()
            wide = wide.reindex(columns=tickers)
            wide.index.name = None
            wide.columns.name = None
            out[f] = wide.astype(float)
        return out

    # ------------------------------------------------------------------ write
    def _replace_all(self, con: Any, ticker: str, frame: pd.DataFrame, source: str) -> int:
        con.execute("DELETE FROM market_prices WHERE ticker = ?", (ticker,))
        return self._upsert(con, ticker, frame, source)

    def _upsert(self, con: Any, ticker: str, frame: pd.DataFrame, source: str) -> int:
        rows = [
            (ticker, d.strftime("%Y-%m-%d"), _num(a), _num(c), float(v) if pd.notna(v) else 0.0)
            for d, a, c, v in zip(frame.index, frame["adj"], frame["close"], frame["div"])
        ]
        con.executemany(
            """INSERT INTO market_prices (ticker, day, adj_close, close, dividend) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT (ticker, day) DO UPDATE SET adj_close = excluded.adj_close, close = excluded.close,
                   dividend = excluded.dividend""",
            rows,
        )
        self._touch(con, ticker, source, fetched=True, error=None)
        return len(rows)

    def _touch(self, con: Any, ticker: str, source: str, fetched: bool, error: str | None) -> None:
        first, last, n = con.execute(
            "SELECT MIN(day), MAX(day), COUNT(*) FROM market_prices WHERE ticker = ?", (ticker,)
        ).fetchone()
        con.execute(
            """INSERT INTO market_series (ticker, first_day, last_day, n_rows, fetched_at, source, last_error)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (ticker) DO UPDATE SET first_day = excluded.first_day, last_day = excluded.last_day,
                   n_rows = excluded.n_rows, source = excluded.source, last_error = excluded.last_error,
                   fetched_at = CASE WHEN ? THEN excluded.fetched_at ELSE market_series.fetched_at END""",
            (ticker, first, last, n, _now().isoformat() if fetched else None, source, error, fetched),
        )

    def _record_error(self, tickers: Iterable[str], message: str) -> None:
        with self.connect() as con:
            for t in tickers:
                self._touch(con, t, "yfinance", fetched=False, error=message)

    def import_frames(self, raw: dict[str, pd.DataFrame], tickers: list[str], source: str = "snapshot") -> int:
        """Replace stored history of ``tickers`` with given daily data (e.g. an older CSV snapshot)."""
        n = 0
        with self.connect() as con:
            for t in tickers:
                frame = _ticker_frame(raw, t)
                if not frame.empty:
                    n += self._replace_all(con, t, frame, source)
        return n

    # ------------------------------------------------------------------ sync
    def sync(self, tickers: list[str], downloader: Downloader, *, force: bool = False,
             start: str = DEFAULT_START, max_age: timedelta = MAX_AGE, now: datetime | None = None) -> SyncReport:
        """Bring the stored series of ``tickers`` up to date. Never raises on network errors."""
        report = SyncReport()
        now = now or _now()
        with _LOCK:
            info = self.info(tickers)
            new, stale = [], []
            for t in dict.fromkeys(tickers):
                i = info.get(t)
                if i is None or i.last_day is None:
                    new.append(t)
                elif force or i.fetched_at is None or now - i.fetched_at >= max_age:
                    stale.append(t)
                else:
                    report.skipped.append(t)
            if stale:
                since = min(info[t].last_day for t in stale) - pd.Timedelta(days=OVERLAP_DAYS)
                raw = self._download(stale, since.strftime("%Y-%m-%d"), downloader, report)
                if raw is not None:
                    new += self._merge_incremental(raw, stale, info, report)
            if new:
                raw = self._download(new, start, downloader, report)
                if raw is not None:
                    with self.connect() as con:
                        for t in new:
                            frame = _ticker_frame(raw, t)
                            if frame.empty:
                                report.failed[t] = "Yahoo Finance nie zwróciło notowań."
                                self._touch(con, t, "yfinance", fetched=False, error=report.failed[t])
                                continue
                            self._replace_all(con, t, frame, "yfinance")
                            report.full.append(t)
        return report

    def _download(self, tickers: list[str], start: str, downloader: Downloader, report: SyncReport):
        try:
            return downloader(tickers, start, None)
        except Exception as exc:  # noqa: BLE001 - any failure means "keep what we have"
            msg = str(exc) or exc.__class__.__name__
            for t in tickers:
                report.failed[t] = msg
            self._record_error(tickers, msg)
            return None

    def _merge_incremental(self, raw, stale: list[str], info: dict[str, SeriesInfo], report: SyncReport) -> list[str]:
        """Append fresh rows; returns tickers whose history must be downloaded again from scratch."""
        refetch: list[str] = []
        stored = self.read(stale)
        with self.connect() as con:
            for t in stale:
                fresh = _ticker_frame(raw, t)
                if fresh.empty:  # nothing new (holiday, delisted) – keep the store, mark as checked
                    self._touch(con, t, "yfinance", fetched=True, error=None)
                    report.appended[t] = 0
                    continue
                old_adj = stored["Adj Close"][t].dropna()
                old_close = stored["Close"][t].dropna()
                common = fresh.index.intersection(old_close.index).intersection(old_adj.index)
                common = common[fresh.loc[common, "close"].notna() & fresh.loc[common, "adj"].notna()]
                if len(common) == 0:
                    refetch.append(t)
                    continue
                close_diff = np.abs(fresh.loc[common, "close"] / old_close.loc[common] - 1).max()
                if close_diff > CLOSE_TOL:  # split or revised history
                    refetch.append(t)
                    continue
                ratio = float(np.median(fresh.loc[common, "adj"] / old_adj.loc[common]))
                if abs(ratio - 1) > ADJ_TOL:  # new dividend: Yahoo rescaled the whole adjusted history
                    con.execute("UPDATE market_prices SET adj_close = adj_close * ? WHERE ticker = ? AND day < ?",
                                (ratio, t, fresh.index.min().strftime("%Y-%m-%d")))
                    report.rescaled.append(t)
                last = info[t].last_day
                report.appended[t] = int((fresh.index > last).sum())
                self._upsert(con, t, fresh, "yfinance")
        return refetch


def _num(v) -> float | None:
    return float(v) if pd.notna(v) else None


def _ticker_frame(raw: dict[str, pd.DataFrame], ticker: str) -> pd.DataFrame:
    """Daily rows of one ticker that have at least a price."""
    get = lambda f: raw[f][ticker] if f in raw and ticker in raw[f] else pd.Series(dtype=float)  # noqa: E731
    frame = pd.DataFrame({"adj": get("Adj Close"), "close": get("Close"), "div": get("Dividends")})
    frame = frame[frame["adj"].notna() | frame["close"].notna()]
    idx = pd.DatetimeIndex(frame.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    frame.index = idx.normalize()
    return frame[~frame.index.duplicated(keep="last")].sort_index()
