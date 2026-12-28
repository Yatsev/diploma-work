import os

import psycopg
import pytest

from tender_advisor.db import connect, migrate


@pytest.fixture
def conn():
    """Чиста схема в тестовій базі. Без TEST_DSN тести з базою пропускаються."""
    dsn = os.environ.get("TEST_DSN")
    if not dsn:
        pytest.skip("TEST_DSN не задано")
    if not psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "").endswith("_test"):
        pytest.fail("Назва бази в TEST_DSN має закінчуватися на _test: тести її очищають")
    with connect(dsn) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
        migrate(connection)
        yield connection


@pytest.fixture
def tender():
    """Тендер на два лоти зі структурою, як у документації API 2.5."""
    return {
        "id": "a" * 32,
        "tenderID": "UA-2026-01-15-000123-a",
        "procurementMethodType": "aboveThreshold",
        "status": "complete",
        "title": " Папір офісний\x00 ",
        "description": "Папір А4",
        "mainProcurementCategory": "goods",
        "value": {"amount": 150000.5, "currency": "UAH", "valueAddedTaxIncluded": True},
        "procuringEntity": {
            "name": "Ліцей №1",
            "kind": "general",
            "identifier": {"scheme": "UA-EDR", "id": "00000001"},
            "address": {"region": "Київська область"},
        },
        "dateCreated": "2026-01-15T10:00:00+02:00",
        "dateModified": "2026-02-20T10:00:00.123456+02:00",
        "tenderPeriod": {
            "startDate": "2026-01-15T10:00:00+02:00",
            "endDate": "2026-01-25T00:00:00+02:00",
        },
        "lots": [
            {"id": "lot1", "title": "Лот 1", "status": "complete", "value": {"amount": 100000}},
            {"id": "lot2", "title": "Лот 2", "status": "unsuccessful", "value": {"amount": 50000}},
        ],
        "items": [
            {
                "id": f"item{n}",
                "relatedLot": lot,
                "description": "Папір",
                "classification": {"scheme": "ДК021", "id": cpv, "description": "Папір"},
                "quantity": 10.5,
                "unit": {"name": "пачка", "code": "NMP"},
            }
            for n, lot, cpv in [
                (1, "lot1", "30190000-7"),
                (2, "lot1", "30197630-1"),
                (3, "lot2", "30197630-1"),
            ]
        ],
        "documents": [
            {
                "id": "doc1",
                "title": "ТЗ.docx",
                "documentType": "technicalSpecifications",
                "documentOf": "tender",
                "datePublished": "2026-01-15T10:00:00+02:00",
                "dateModified": "2026-01-15T10:00:00+02:00",
            },
            {
                "id": "doc1",
                "title": "ТЗ нове.docx",
                "documentType": "technicalSpecifications",
                "documentOf": "tender",
                "datePublished": "2026-01-18T10:00:00+02:00",
                "dateModified": "2026-01-18T10:00:00+02:00",
            },
            {"id": "doc2", "title": "зразок.JPG", "format": "application/octet-stream"},
            {"id": "doc3", "title": "sign.p7s", "format": "application/pkcs7-signature"},
        ],
        "bids": [
            {"id": "b1", "status": "active", "lotValues": [{"relatedLot": "lot1"}]},
            {
                "id": "b2",
                "status": "active",
                "lotValues": [{"relatedLot": "lot1"}, {"relatedLot": "lot2"}],
            },
            {"id": "b3", "status": "unsuccessful", "lotValues": [{"relatedLot": "lot1"}]},
            {"id": "b4", "status": "deleted"},
            {"id": "b5", "status": "invalid"},
        ],
        "awards": [{"id": "aw1", "lotID": "lot1", "status": "active", "bid_id": "b1"}],
        "contracts": [
            {"id": "c1", "awardID": "aw1", "status": "active"},
            {"id": "c2", "awardID": "aw2", "status": "cancelled"},
        ],
    }
