"""The county's accounts on one lot, added together (FOLLOWUPS 636).

Held here: a second account on the same ground adds to the first and a lot drawn in
several pieces does not; the four layers' four ways of writing a date; the newest real
sale wins; and no owner's name is asked for. No network, no database.
"""

from __future__ import annotations

import pytest

from flats.ingest import county_accounts as ca
from flats.score import price


def _m(lot: str, land: float | None, building: float | None, **more) -> dict:
    return {"MAPTAXLOT": lot, "ROLLLAND": land, "ROLLIMP": building, **more}


def test_a_second_account_on_the_lot_is_added_and_a_repeated_piece_is_not():
    lots = ca.combine({
        "multnomah": [
            _m("1S1E11AB  -01401", 107_755, 0),
            _m("1S1E11AB  -01401", 107_755, 0),  # the same lot, drawn in two pieces
            _m("1S1E11AB  -01401-A1", 0, 677_177),  # its second account, held by the other layer too
        ],
        "washington": [{"TLID": "1S118BA00901", "LANDVAL": 300_000, "BLDGVAL": 62_140}],
        "extra": [
            {"COUNTY": "M", "TLID": "1S1E11AB  -01401", "PRIMACCNUM": "R2", "LANDVAL": 0, "BLDGVAL": 677_177},
            {"COUNTY": "M", "TLID": "1S1E11AB  -01401", "PRIMACCNUM": "R2", "LANDVAL": 0, "BLDGVAL": 677_177},
            {"COUNTY": "W", "TLID": "1S118BA00901", "PRIMACCNUM": "R9", "LANDVAL": 0, "BLDGVAL": 0},
            {"COUNTY": "M", "TLID": "1S1E11AB  -09999", "PRIMACCNUM": "R3", "LANDVAL": 5, "BLDGVAL": 5},
        ],
    })
    assert set(lots) == {("multnomah", "1S1E11AB  -01401"), ("washington", "1S118BA00901")}
    a = lots["multnomah", "1S1E11AB  -01401"]
    assert (a.land, a.building, a.accounts) == (107_755, 677_177, 2)
    # An account worth nothing is not a second price.
    assert lots["washington", "1S118BA00901"].accounts == 1


def test_the_newest_real_sale_is_kept_with_its_recording_number():
    lots = ca.combine({
        "clackamas": [
            {"TLNO": "21E11AB01401", "LANDVAL": 1, "BLDGVAL": 1, "SALE_PRICE": 400_000, "DOC_DATE": 1_727_740_800_000,
             "DOC_NUMBER": "2024-1"},
            {"TLNO": "21E11AB01401", "LANDVAL": 1, "BLDGVAL": 1, "SALE_PRICE": 90_000, "DOC_DATE": -86_400_000,
             "DOC_NUMBER": "old"},
        ],
        "extra": [
            {"COUNTY": "C", "TLID": "21E11AB01401", "PRIMACCNUM": "1", "SALEPRICE": 1, "SALEDATE": "202611"},
            {"COUNTY": "C", "TLID": "21E11AB01401", "PRIMACCNUM": "2", "SALEPRICE": 500_000, "SALEDATE": None},
        ],
    })
    a = lots["clackamas", "21E11AB01401"]
    # A $1 transfer is no sale, and one with no date cannot be placed.
    assert (a.sale_price, a.sale_month, a.sale_deal) == (400_000, "2024-10", "2024-1")
    assert set(a.row("2026-12-30")) == set(ca.COLUMNS)


@pytest.mark.parametrize(("said", "month"), [
    (1_727_740_800_000, "2024-10"), (-86_400_000, "1969-12"), ("2025-09-03 00:00", "2025-09"), ("202311", "2023-11"),
    ("20231130", "2023-11"), ("202399", None), (None, None), ("", None), (0, None),
])
def test_a_sale_date_is_read_as_each_layer_writes_it(said, month):
    assert ca._month(said) == month


def test_only_a_numbered_code_is_an_exemption():
    assert ca.is_exempt("11") and ca.is_exempt("SA, 53")
    assert not ca.is_exempt("SA") and not ca.is_exempt(None) and not ca.is_exempt("")


def test_no_layer_is_asked_for_a_name_or_a_mailing_address():
    for layer in ca.LAYERS:
        assert layer.url.startswith("https://") and layer.publisher
        for field in layer.fields:
            assert not any(word in field.upper() for word in ("OWN", "NAME", "MAIL", "ADDR")), field


def test_every_reason_has_plain_words_that_fit_the_column():
    assert price.NO_VALUE in price.UNKNOWN_WORDS
    for code, words in {**price.UNKNOWN_WORDS, **price.NOTE_WORDS}.items():
        assert len(code) <= 20 and words.endswith(".") and "_" not in words, code
