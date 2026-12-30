"""Команди: tender-advisor migrate | collect | status."""

import argparse
import asyncio
import logging
import sys
from datetime import UTC, datetime, timedelta

import psycopg
from pydantic import ValidationError

from .collector.client import ApiUnavailable, ProzorroClient
from .collector.run import discover, fetch
from .config import Settings
from .db import connect, migrate

STATUS_QUERIES = {
    "У черзі на завантаження": "SELECT count(*) FROM feed_item"
    " WHERE fetched_modified IS NULL OR fetched_modified < date_modified",
    "З них з помилкою": "SELECT count(*) FROM feed_item WHERE last_error IS NOT NULL",
    "Тендерів у базі": "SELECT count(*) FROM tender",
    "Із договором": "SELECT count(*) FROM tender WHERE has_contract",
    "Медіана пропозицій": "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY bids_count)"
    " FROM tender",
    "Документів": "SELECT count(*) FROM document",
    "Розмір бази": "SELECT pg_size_pretty(pg_database_size(current_database()))",
}


def main() -> None:
    parser = argparse.ArgumentParser(prog="tender-advisor", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="створити або оновити схему бази")
    collect = commands.add_parser("collect", help="зібрати тендери (можна зупиняти і продовжувати)")
    collect.add_argument(
        "--since",
        type=lambda s: datetime.strptime(s, "%Y-%m-%d").date().isoformat(),
        default=(datetime.now(UTC) - timedelta(days=730)).date().isoformat(),
        help="з якої дати почати перший збір, РРРР-ММ-ДД (типово два роки тому)",
    )
    collect.add_argument("--limit", type=int, help="завантажити не більше стількох тендерів")
    collect.add_argument("--max-pages", type=int, help="пройти не більше сторінок стрічки по 1000")
    commands.add_parser("status", help="показати, скільки зібрано")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        settings = Settings()
        with connect(settings.dsn) as conn:
            if args.command == "status":
                for label, query in STATUS_QUERIES.items():
                    print(f"{label}: {conn.execute(query).fetchone()[0]}")
                return
            applied = migrate(conn)
            print("Міграції:", ", ".join(applied) or "схема вже актуальна")
            if args.command == "collect":
                asyncio.run(_collect(settings, conn, args))
    except ValidationError as exc:
        sys.exit(f"Перевірте файл .env (зразок у .env.example):\n{exc}")
    except psycopg.OperationalError as exc:
        sys.exit(f"Немає зв'язку з базою. Чи запущено docker compose up -d?\n{exc}")
    except psycopg.errors.UndefinedTable:
        sys.exit("Схеми ще немає. Виконайте: tender-advisor migrate")
    except ApiUnavailable as exc:
        sys.exit(f"API Прозорро недоступний: {exc}\nЗапустіть команду ще раз, збір продовжиться.")
    except KeyboardInterrupt:
        sys.exit("Зупинено. Наступний запуск продовжить з цього місця.")


async def _collect(settings: Settings, conn: psycopg.Connection, args: argparse.Namespace) -> None:
    async with ProzorroClient(settings.prozorro_api_url, settings.prozorro_max_rps) as client:
        await discover(client, conn, args.since, args.max_pages)
        await fetch(client, conn, settings.prozorro_concurrency, args.limit)


if __name__ == "__main__":
    main()
