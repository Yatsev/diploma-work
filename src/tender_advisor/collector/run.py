"""Два етапи збору: прохід стрічкою змін і завантаження тендерів із черги."""

import asyncio
import logging
import time
from collections import Counter

import psycopg

from . import store
from .client import ApiUnavailable, ProzorroClient, TenderNotFound
from .parse import is_relevant

log = logging.getLogger(__name__)


async def discover(
    client: ProzorroClient, conn: psycopg.Connection, since: str, max_pages: int | None = None
) -> int:
    """Іде стрічкою змін від збереженої позиції (або від дати since) до кінця."""
    offset = store.get_cursor(conn) or since
    found = pages = 0
    while max_pages is None or pages < max_pages:
        entries, next_offset = await client.feed_page(offset)
        if not entries:
            break
        relevant = [
            e for e in entries if is_relevant(e.get("procurementMethodType"), e.get("status"))
        ]
        if next_offset is None:
            raise ApiUnavailable("у сторінці стрічки немає next_page.offset")
        store.save_feed_page(conn, relevant, next_offset)
        found += len(relevant)
        pages += 1
        if pages % 20 == 0:
            log.info(
                "Стрічка: %d сторінок, дійшли до %s, підходить %d тендерів",
                pages,
                entries[-1]["dateModified"][:10],
                found,
            )
        if next_offset == offset:
            break
        offset = next_offset
    log.info("Стрічку пройдено: %d сторінок, підходить %d тендерів", pages, found)
    return found


async def fetch(
    client: ProzorroClient,
    conn: psycopg.Connection,
    concurrency: int,
    limit: int | None = None,
    batch_size: int = 200,
) -> Counter:
    """Завантажує тендери з черги. Помилка одного тендера не зупиняє решту."""
    stats: Counter = Counter()
    semaphore = asyncio.Semaphore(concurrency)
    started = time.monotonic()
    after = None

    async def load(tender_id: str) -> dict | Exception:
        async with semaphore:
            try:
                return await client.tender(tender_id)
            except (TenderNotFound, ApiUnavailable) as exc:
                return exc

    while limit is None or stats.total() < limit:
        size = batch_size if limit is None else min(batch_size, limit - stats.total())
        batch = store.pending(conn, size, after)
        if not batch:
            break
        last_id, last_modified = batch[-1]
        after = (last_modified, last_id)
        results = await asyncio.gather(*(load(tender_id) for tender_id, _ in batch))
        for (tender_id, date_modified), result in zip(batch, results, strict=True):
            stats[_save(conn, tender_id, date_modified, result)] += 1
        if all(isinstance(r, ApiUnavailable) for r in results):
            raise ApiUnavailable(f"уся порція не завантажилась, остання помилка: {results[-1]}")
        rate = stats.total() / (time.monotonic() - started)
        log.info("Оброблено %d (%.1f за секунду): %s", stats.total(), rate, dict(stats))
    return stats


def _save(conn: psycopg.Connection, tender_id: str, date_modified, result) -> str:
    if isinstance(result, TenderNotFound):
        store.mark_done(conn, tender_id, date_modified)
        return "немає в API"
    if isinstance(result, Exception):
        store.mark_error(conn, tender_id, str(result))
        return "помилка"
    try:
        if not is_relevant(result.get("procurementMethodType"), result.get("status")):
            store.mark_done(conn, tender_id, date_modified)
            return "не підходить"
        store.save_tender(conn, result)
        store.mark_done(conn, tender_id, date_modified)
        return "збережено"
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        psycopg.DataError,
        psycopg.IntegrityError,
    ) as exc:
        log.warning("Тендер %s не розібрано: %r", tender_id, exc)
        store.mark_error(conn, tender_id, repr(exc))
        return "помилка"
