"""
Applies every schema/migrations/*.sql file, in filename order, that has not
yet been recorded as applied. Idempotent and safe to run on every service
boot: migrations in this repo are additive (CREATE TABLE/INDEX IF NOT
EXISTS), and this script tracks what it has already applied in a
schema_migrations table so a given file's statements still run only once.

Run automatically by docker-entrypoint.sh before the worker/dashboard
process starts (see that file). Connects via PILOT100_DB_DSN like every
other part of this codebase (config/settings.py) — never prints or logs
the DSN itself.
"""
from __future__ import annotations

import sys
from pathlib import Path

import psycopg

from config.settings import load_settings

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "schema" / "migrations"


def main() -> int:
    settings = load_settings()
    conn = psycopg.connect(settings.pilot100_db_dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
        conn.commit()

        applied_any = False
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM schema_migrations WHERE filename = %s", (path.name,))
                if cur.fetchone():
                    continue
            print(f"applying migration: {path.name}", file=sys.stderr)
            sql = path.read_text()
            with conn.cursor() as cur:
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                    (path.name,),
                )
            conn.commit()
            applied_any = True

        if not applied_any:
            print("no pending migrations", file=sys.stderr)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
