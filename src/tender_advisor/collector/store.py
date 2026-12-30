"""Запис зібраних даних у PostgreSQL."""

import json
from collections.abc import Iterable
from datetime import datetime

import psycopg
from psycopg import sql

from .parse import parse_tender


def get_cursor(conn: psycopg.Connection) -> str | None:
    row = conn.execute("SELECT next_offset FROM feed_cursor").fetchone()
    return row[0] if row else None


def save_feed_page(conn: psycopg.Connection, items: Iterable[dict], next_offset: str) -> None:
    """Додає тендери в чергу і пересуває позицію в одній транзакції."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO feed_item (tender_id, date_modified) VALUES (%(id)s, %(dateModified)s)"
                " ON CONFLICT (tender_id) DO UPDATE SET date_modified = excluded.date_modified"
                " WHERE feed_item.date_modified < excluded.date_modified",
                list(items),
            )
        conn.execute(
            "INSERT INTO feed_cursor (next_offset) VALUES (%s) ON CONFLICT (id)"
            " DO UPDATE SET next_offset = excluded.next_offset, updated_at = now()",
            (next_offset,),
        )


def pending(
    conn: psycopg.Connection, limit: int, after: tuple[datetime, str] | None = None
) -> list[tuple[str, datetime]]:
    """Наступна порція черги після позиції after, від старіших змін до новіших."""
    return conn.execute(
        "SELECT tender_id, date_modified FROM feed_item"
        " WHERE (fetched_modified IS NULL OR fetched_modified < date_modified)"
        " AND (%(at)s::timestamptz IS NULL"
        "      OR (date_modified, tender_id) > (%(at)s::timestamptz, %(id)s::text))"
        " ORDER BY date_modified, tender_id LIMIT %(limit)s",
        {"at": after and after[0], "id": after and after[1], "limit": limit},
    ).fetchall()


def save_tender(conn: psycopg.Connection, data: dict) -> None:
    """Замінює попередню версію тендера новою."""
    rows = parse_tender(data)
    raw = json.dumps(data, ensure_ascii=False).replace("\\u0000", "")
    with conn.transaction():
        conn.execute("DELETE FROM tender WHERE id = %s", (data["id"],))
        conn.execute(
            "INSERT INTO tender_raw (tender_id, data) VALUES (%s, %s::jsonb)"
            " ON CONFLICT (tender_id) DO UPDATE SET data = excluded.data",
            (data["id"], raw),
        )
        for table, table_rows in rows.items():
            _insert(conn, table, table_rows)


def mark_done(conn: psycopg.Connection, tender_id: str, date_modified: datetime) -> None:
    conn.execute(
        "UPDATE feed_item SET fetched_modified = %s, last_error = NULL WHERE tender_id = %s",
        (date_modified, tender_id),
    )


def mark_error(conn: psycopg.Connection, tender_id: str, error: str) -> None:
    conn.execute(
        "UPDATE feed_item SET last_error = %s WHERE tender_id = %s",
        (error.replace("\x00", "")[:500], tender_id),
    )


def _insert(conn: psycopg.Connection, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    columns = list(rows[0])
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(map(sql.Placeholder, columns)),
    )
    with conn.cursor() as cur:
        cur.executemany(query, rows)
