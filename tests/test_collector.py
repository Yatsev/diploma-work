"""Збір від стрічки до бази з підробленим API."""

import asyncio
import copy

import httpx
import pytest

from tender_advisor.collector.client import ApiUnavailable, ProzorroClient
from tender_advisor.collector.run import discover, fetch
from tender_advisor.db import migrate


class FakeApi:
    """Стрічка по одному тендеру на сторінку. offset тут є порядковим номером."""

    def __init__(self, tenders):
        self.tenders = tenders
        self.failures = {}  # шлях -> список статусів, які повернути перед успіхом
        self.requests = []

    def __call__(self, request):
        path = request.url.path.removeprefix("/api")
        self.requests.append(path)
        if self.failures.get(path):
            return httpx.Response(self.failures[path].pop(0))
        if path == "/tenders":
            offset = request.url.params["offset"]
            start = 0 if offset.startswith("20") else int(offset.removeprefix("p"))
            page = self.tenders[start : start + 1]
            fields = ("id", "dateModified", "procurementMethodType", "status")
            return httpx.Response(
                200,
                json={
                    "data": [{k: t[k] for k in fields} for t in page],
                    "next_page": {"offset": f"p{start + len(page)}"},
                },
            )
        for tender in self.tenders:
            if path == f"/tenders/{tender['id']}":
                return httpx.Response(200, json={"data": tender})
        return httpx.Response(404)


def client_for(api):
    return ProzorroClient(
        "http://test/api", max_rps=10_000, attempts=3, backoff=0, transport=httpx.MockTransport(api)
    )


def collect(api, conn, **kwargs):
    async def go():
        async with client_for(api) as client:
            await discover(client, conn, "2024-12-28")
            return await fetch(client, conn, concurrency=4, **kwargs)

    return asyncio.run(go())


def make(tender, **changes):
    return {**copy.deepcopy(tender), **changes}


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_collects_only_relevant_tenders(conn, tender):
    api = FakeApi([make(tender), make(tender, id="r", procurementMethodType="reporting")])
    assert collect(api, conn) == {"збережено": 1}
    assert "/tenders/r" not in api.requests
    assert [count(conn, t) for t in ("tender", "lot", "item", "document")] == [1, 2, 3, 3]
    assert count(conn, "tender_raw") == 1


def test_second_run_downloads_only_changes(conn, tender):
    api = FakeApi([make(tender), make(tender, id="b")])
    collect(api, conn)
    api.requests.clear()
    assert collect(api, conn) == {}
    assert api.requests == ["/tenders"]

    api.tenders.append(
        make(tender, dateModified="2026-03-01T00:00:00+02:00", title="Нова назва", documents=[])
    )
    del api.tenders[0]
    api.tenders.insert(0, make(tender, id="old"))
    assert collect(api, conn) == {"збережено": 1}
    title = conn.execute("SELECT title FROM tender WHERE id = %s", (tender["id"],)).fetchone()[0]
    assert title == "Нова назва"
    assert count(conn, "tender") == 2
    assert count(conn, "document") == 3  # лише документи тендера b


def test_retries_temporary_errors(conn, tender):
    api = FakeApi([tender])
    api.failures = {"/tenders": [412], f"/tenders/{tender['id']}": [429, 503]}
    assert collect(api, conn) == {"збережено": 1}


def test_bad_tender_does_not_stop_others(conn, tender):
    api = FakeApi([make(tender, id="bad", value={"amount": "не число"}), make(tender)])
    assert collect(api, conn) == {"помилка": 1, "збережено": 1}
    assert conn.execute(
        "SELECT last_error IS NOT NULL, fetched_modified FROM feed_item WHERE tender_id = 'bad'"
    ).fetchone() == (True, None)
    assert count(conn, "tender_raw") == 1


def test_stops_when_api_is_down_and_resumes(conn, tender):
    api = FakeApi([tender])
    api.failures = {f"/tenders/{tender['id']}": [503] * 3}
    with pytest.raises(ApiUnavailable):
        collect(api, conn)
    assert collect(api, conn) == {"збережено": 1}


def test_limit_and_batches(conn, tender):
    api = FakeApi([make(tender, id=str(n)) for n in range(5)])
    assert collect(api, conn, limit=3, batch_size=2) == {"збережено": 3}
    assert collect(api, conn, batch_size=1) == {"збережено": 2}


def test_migrate_is_idempotent(conn):
    assert migrate(conn) == []
