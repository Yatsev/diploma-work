"""Підключення до PostgreSQL і міграції схеми."""

import re
from importlib.resources import files

import psycopg

# Довільне число: не дає двом процесам виконувати міграції одночасно.
_MIGRATION_LOCK = 748_201


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, autocommit=True)


def migrate(conn: psycopg.Connection) -> list[str]:
    """Виконує ще не застосовані файли migrations/NNN_*.sql і повертає їхні назви."""
    applied_now = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migration ("
            " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        applied = {row[0] for row in conn.execute("SELECT name FROM schema_migration")}
        for file in sorted(files("tender_advisor.migrations").iterdir(), key=lambda f: f.name):
            if not re.fullmatch(r"\d{3}_\w+\.sql", file.name) or file.name in applied:
                continue
            conn.execute(file.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migration (name) VALUES (%s)", (file.name,))
            applied_now.append(file.name)
    return applied_now
