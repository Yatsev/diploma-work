"""Перетворення JSON тендера на рядки таблиць."""

from collections import Counter
from pathlib import PurePath
from typing import Any

# Відкриті торги. openTendering: відкриті торги за новим Законом 4888-IX.
OPEN_TENDERS = {"aboveThreshold", "aboveThresholdUA", "aboveThresholdEU", "openTendering"}
SIMPLIFIED = {"belowThreshold"}
PROCEDURES = OPEN_TENDERS | SIMPLIFIED

# Беремо тендери з відомим результатом. Скасовані пропускаємо: на рішення
# скасувати впливає замовник, і кількість пропозицій у них нічого не каже.
FINAL_STATUSES = {"complete", "unsuccessful"}

# Пропозиції, які учасник не подав остаточно або відкликав. Решта статусів
# (зокрема unsuccessful після прекваліфікації) означає, що учасник прийшов.
NOT_SUBMITTED_BIDS = {"draft", "deleted", "invalid"}

SIGNED_CONTRACTS = {"active", "terminated"}

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp", "heic"}


def is_relevant(procedure_type: str | None, status: str | None) -> bool:
    """Чи потрібен тендер. Якщо поля немає, вирішуємо після повного завантаження."""
    return (procedure_type is None or procedure_type in PROCEDURES) and (
        status is None or status in FINAL_STATUSES
    )


def parse_tender(data: dict[str, Any]) -> dict[str, list[dict]]:
    """Повертає рядки за назвами таблиць: tender, lot, item, document."""
    tender_id = data["id"]
    bids = [b for b in _list(data, "bids") if b.get("status") not in NOT_SUBMITTED_BIDS]
    contracts = [c for c in _list(data, "contracts") if c.get("status") in SIGNED_CONTRACTS]
    signed_awards = {c.get("awardID") for c in contracts}
    contract_lots = {a.get("lotID") for a in _list(data, "awards") if a["id"] in signed_awards}
    items = _unique(_list(data, "items"))
    cpvs = Counter(cpv for i in items if (cpv := _get(i, "classification", "id")))

    tender = {
        "id": tender_id,
        "public_id": data.get("tenderID"),
        "procedure_type": data["procurementMethodType"],
        "status": data["status"],
        "title": _text(data.get("title")),
        "description": _text(data.get("description")),
        "category": data.get("mainProcurementCategory"),
        "cpv": cpvs.most_common(1)[0][0] if cpvs else None,
        "value_amount": _get(data, "value", "amount"),
        "value_currency": _get(data, "value", "currency"),
        "value_vat_included": _get(data, "value", "valueAddedTaxIncluded"),
        "guarantee_amount": _get(data, "guarantee", "amount"),
        "buyer_id": _get(data, "procuringEntity", "identifier", "id"),
        "buyer_name": _text(_get(data, "procuringEntity", "name")),
        "buyer_kind": _get(data, "procuringEntity", "kind"),
        "buyer_region": _get(data, "procuringEntity", "address", "region"),
        "date_created": data.get("dateCreated"),
        "date_published": data.get("noticePublicationDate"),
        "enquiry_end": _get(data, "enquiryPeriod", "endDate"),
        "tender_start": _get(data, "tenderPeriod", "startDate"),
        "tender_end": _get(data, "tenderPeriod", "endDate"),
        "date_modified": data["dateModified"],
        "features_count": len(_list(data, "features")),
        "criteria_count": len(_list(data, "criteria")),
        "milestones_count": len(_list(data, "milestones")),
        "questions_count": len(_list(data, "questions")),
        "bids_count": len(bids),
        "has_contract": bool(contracts),
    }
    lots = [
        {
            "tender_id": tender_id,
            "id": lot["id"],
            "title": _text(lot.get("title")),
            "description": _text(lot.get("description")),
            "status": lot.get("status"),
            "value_amount": _get(lot, "value", "amount"),
            "value_currency": _get(lot, "value", "currency"),
            "guarantee_amount": _get(lot, "guarantee", "amount"),
            "bids_count": sum(_bids_on_lot(bid, lot["id"]) for bid in bids),
            "has_contract": lot["id"] in contract_lots,
        }
        for lot in _unique(_list(data, "lots"))
    ]
    item_rows = [
        {
            "tender_id": tender_id,
            "id": item["id"],
            "lot_id": item.get("relatedLot"),
            "description": _text(item.get("description")),
            "cpv": _get(item, "classification", "id"),
            "cpv_name": _text(_get(item, "classification", "description")),
            "quantity": item.get("quantity"),
            "unit": _text(_get(item, "unit", "name")),
            "delivery_region": _get(item, "deliveryAddress", "region"),
            "delivery_end": _get(item, "deliveryDate", "endDate"),
        }
        for item in items
    ]
    return {
        "tender": [tender],
        "lot": lots,
        "item": item_rows,
        "document": _documents(tender_id, _list(data, "documents")),
    }


def _documents(tender_id: str, documents: list[dict]) -> list[dict]:
    # Нова версія файлу має той самий id. Поля беремо з останньої версії, а дату
    # публікації з першої: саме тоді документ з'явився в тендері.
    versions: dict[str, list[dict]] = {}
    for doc in documents:
        versions.setdefault(doc["id"], []).append(doc)
    rows = []
    for doc_id, docs in versions.items():
        doc = max(docs, key=lambda d: d.get("dateModified") or "")
        published = [d["datePublished"] for d in docs if d.get("datePublished")]
        mime = (doc.get("format") or "").lower()
        title = _text(doc.get("title")) or ""
        extension = PurePath(title).suffix.lstrip(".").lower() or None
        rows.append(
            {
                "tender_id": tender_id,
                "id": doc_id,
                "title": title or None,
                "document_type": doc.get("documentType"),
                "document_of": doc.get("documentOf"),
                "related_id": doc.get("relatedItem"),
                "format": mime or None,
                "extension": extension,
                "is_image": mime.startswith("image/") or extension in IMAGE_EXTENSIONS,
                "is_signature": extension == "p7s" or "pkcs7-signature" in mime,
                "date_published": min(published) if published else None,
            }
        )
    return rows


def _bids_on_lot(bid: dict, lot_id: str) -> bool:
    return any(
        value.get("relatedLot") == lot_id and value.get("status") not in NOT_SUBMITTED_BIDS
        for value in _list(bid, "lotValues")
    )


def _list(data: dict, key: str) -> list[dict]:
    return data.get(key) or []


def _unique(rows: list[dict]) -> list[dict]:
    return list({row["id"]: row for row in rows}.values())


def _get(data: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _text(value: Any) -> str | None:
    """Прибирає зайві пробіли і символ NUL, який PostgreSQL не приймає."""
    if not isinstance(value, str):
        return None
    return value.replace("\x00", "").strip() or None
