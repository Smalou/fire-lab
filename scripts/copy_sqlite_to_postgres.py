"""Copy the local SQLite database (data/fire_lab.db) to PostgreSQL (e.g. Neon).

Run from the repository root on your own computer:

    python scripts/copy_sqlite_to_postgres.py                      # everything: profiles, scenarios, files, market data
    python scripts/copy_sqlite_to_postgres.py --market-only        # only the Yahoo Finance cache (shared by everyone)
    python scripts/copy_sqlite_to_postgres.py --source other.db --target "postgresql://..."

The target is --target, otherwise DATABASE_URL, otherwise [database] url in .streamlit/secrets.toml.
Tables are created if needed. Profiles are copied only into an empty database (no users yet),
so nothing deployed gets overwritten; market data is upserted and can be copied any time.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services import sql  # noqa: E402
from services.db import Database  # noqa: E402
from services.price_store import PriceStore  # noqa: E402

PROFILE_TABLES = {  # table -> conflict key (copied in this order because of foreign keys)
    "users": "id",
    "user_settings": "user_id, key",
    "scenarios": "user_id, id",
    "datasets": "id",
}
MARKET_TABLES = {"market_series": "ticker", "market_prices": "ticker, day"}
BATCH = 5000


def _columns(src, table: str) -> list[str]:
    return [r[1] for r in src.execute(f"PRAGMA table_info({table})").fetchall()]


def copy_table(src, dst, table: str, key: str) -> int:
    cols = _columns(src, table)
    if not cols:
        return 0
    keys = {k.strip() for k in key.split(",")}
    updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in keys) or None
    conflict = f"ON CONFLICT ({key}) " + (f"DO UPDATE SET {updates}" if updates else "DO NOTHING")
    insert = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) {conflict}"
    cur = src.execute(f"SELECT {', '.join(cols)} FROM {table}")
    n = 0
    while rows := cur.fetchmany(BATCH):
        dst.executemany(insert, [tuple(bytes(v) if isinstance(v, memoryview) else v for v in r) for r in rows])
        n += len(rows)
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=str(sql.DEFAULT_PATH), help="plik SQLite (domyślnie data/fire_lab.db)")
    ap.add_argument("--target", help="adres PostgreSQL (domyślnie DATABASE_URL lub secrets.toml)")
    ap.add_argument("--market-only", action="store_true", help="kopiuj tylko dane rynkowe (Yahoo Finance)")
    args = ap.parse_args()

    source = Path(args.source)
    if not source.exists():
        sys.exit(f"Brak pliku {source}.")
    os.environ.pop("FIRE_LAB_DB", None)  # FIRE_LAB_DB would point the target back at a file
    target = args.target or sql.resolve_target()
    if not sql.is_postgres_url(target):
        sys.exit("Podaj adres bazy PostgreSQL: --target, zmienna DATABASE_URL albo [database] url w .streamlit/secrets.toml.")

    db, _ = Database(target), PriceStore(target)  # creates / migrates the tables
    print(f"Z {source} do {db.describe()}")
    tables = dict(MARKET_TABLES)
    with sql.connect(source) as src, sql.connect(target) as dst:
        if not args.market_only:
            if dst.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
                sys.exit("Docelowa baza ma już profile – nie nadpisuję ich. Użyj --market-only albo pustej bazy.")
            tables = {**PROFILE_TABLES, **MARKET_TABLES}
        for table, key in tables.items():
            print(f"  {table}: {copy_table(src, dst, table, key)} wierszy")
        if not args.market_only:  # identity columns continue after the copied ids
            for table in ("users", "datasets"):
                dst.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)")
    sql.close_pools()
    print("Gotowe.")


if __name__ == "__main__":
    main()
