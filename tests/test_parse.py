from tender_advisor.collector.parse import is_relevant, parse_tender


def test_counts_only_submitted_bids(tender):
    rows = parse_tender(tender)
    assert rows["tender"][0]["bids_count"] == 3
    assert [lot["bids_count"] for lot in rows["lot"]] == [3, 1]


def test_contract_belongs_to_its_lot(tender):
    rows = parse_tender(tender)
    assert rows["tender"][0]["has_contract"] is True
    assert [lot["has_contract"] for lot in rows["lot"]] == [True, False]


def test_main_fields(tender):
    row = parse_tender(tender)["tender"][0]
    assert row["title"] == "Папір офісний"
    assert row["cpv"] == "30197630-1"
    assert row["buyer_region"] == "Київська область"


def test_document_versions_are_merged(tender):
    docs = parse_tender(tender)["document"]
    assert len(docs) == 3
    assert docs[0]["title"] == "ТЗ нове.docx"
    assert docs[0]["date_published"].startswith("2026-01-15")
    assert (docs[1]["is_image"], docs[1]["is_signature"]) == (True, False)
    assert (docs[2]["is_image"], docs[2]["is_signature"]) == (False, True)


def test_minimal_tender_without_optional_fields():
    rows = parse_tender(
        {
            "id": "x",
            "procurementMethodType": "belowThreshold",
            "status": "unsuccessful",
            "dateModified": "2026-01-01T00:00:00+02:00",
        }
    )
    assert rows["tender"][0]["bids_count"] == 0
    assert rows["tender"][0]["cpv"] is None


def test_relevance():
    assert is_relevant("aboveThreshold", "complete")
    assert is_relevant("belowThreshold", "unsuccessful")
    assert is_relevant(None, None)
    assert not is_relevant("reporting", "complete")
    assert not is_relevant("aboveThreshold", "active.tendering")
    assert not is_relevant("aboveThreshold", "cancelled")
