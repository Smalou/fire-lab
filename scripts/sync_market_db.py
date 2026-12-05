"""Download (or update) real Yahoo Finance data into the app's database (SQLite or PostgreSQL).

Run on a computer with Internet access, from the repository root:

    python scripts/sync_market_db.py                 # first run: full history; later: only new days
    python scripts/sync_market_db.py --force         # ask Yahoo even if refreshed in the last hours
    python scripts/sync_market_db.py --from-snapshot # load an existing data/snapshot/ into the database (offline)

Covers every instrument in data/instruments.json plus the FX rates the app needs.
The database is data/fire_lab.db (or the path in FIRE_LAB_DB), or the PostgreSQL database from
DATABASE_URL / [database] url in .streamlit/secrets.toml. Pointing it at the deployed app's database
fills the shared cache from your own computer – useful when Yahoo blocks the hosting provider.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from services import catalog, sql  # noqa: E402
from services.market_data import SNAPSHOT_DIR, download_yfinance, snapshot_available  # noqa: E402
from services.price_store import PriceStore  # noqa: E402

FX = sorted({catalog.fx_ticker(c, b) for c in ("USD", "EUR", "PLN") for b in ("PLN", "USD", "EUR") if c != b})


def from_snapshot(store: PriceStore) -> None:
    if not snapshot_available():
        sys.exit("Brak migawki w data/snapshot/ – najpierw uruchom scripts/fetch_snapshot.py albo pomiń --from-snapshot.")
    read = lambda n: pd.read_csv(SNAPSHOT_DIR / n, index_col=0, parse_dates=True)  # noqa: E731
    adj, close, div, fx = read("adj_close.csv"), read("close.csv"), read("dividends.csv"), read("fx.csv")
    raw = {"Adj Close": pd.concat([adj, fx], axis=1), "Close": pd.concat([close, fx], axis=1),
           "Dividends": pd.concat([div, fx * 0.0], axis=1)}
    n = store.import_frames(raw, list(adj.columns) + list(fx.columns), source="snapshot")
    print(f"Zaimportowano {n} wierszy z migawki do {store.describe()}. Przy połączeniu z Internetem aplikacja dociągnie nowsze dni.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="odśwież nawet dane pobrane przed chwilą")
    ap.add_argument("--from-snapshot", action="store_true", help="wczytaj data/snapshot/ zamiast pobierać z Internetu")
    ap.add_argument("--require-postgres", action="store_true", help="przerwij, jeśli nie skonfigurowano PostgreSQL")
    args = ap.parse_args()
    if args.require_postgres and not sql.is_postgres_url(sql.resolve_target()):
        ap.error("Skonfiguruj adres PostgreSQL w DATABASE_URL lub w .streamlit/secrets.toml.")
    store = PriceStore()
    if args.from_snapshot:
        from_snapshot(store)
        return
    custom = [t for t, info in store.info().items() if info.n_rows and info.source == "yfinance"]
    tickers = list(dict.fromkeys([i.id for i in catalog.instruments("yfinance")] + FX + custom))
    print(f"Synchronizacja {len(tickers)} serii z Yahoo Finance do {store.describe()}…")
    rep = store.sync(tickers, download_yfinance, force=args.force)
    if rep.full:
        print(f"  pełna historia: {', '.join(rep.full)}")
    added = {t: n for t, n in rep.appended.items() if n}
    if added:
        print("  nowe notowania: " + ", ".join(f"{t} +{n}" for t, n in added.items()))
    if rep.rescaled:
        print(f"  przeskalowane po nowej dywidendzie: {', '.join(rep.rescaled)}")
    if rep.skipped:
        print(f"  aktualne (pominięte): {len(rep.skipped)}")
    for t, msg in rep.failed.items():
        print(f"  BŁĄD {t}: {msg}")
    info = store.info(tickers)
    print("\nTicker        od          do          wierszy")
    for t in tickers:
        i = info.get(t)
        if i and i.n_rows:
            print(f"{t:<13} {i.first_day:%Y-%m-%d}  {i.last_day:%Y-%m-%d}  {i.n_rows}")
        else:
            print(f"{t:<13} brak danych")
    sys.exit(1 if rep.failed else 0)


if __name__ == "__main__":
    main()
