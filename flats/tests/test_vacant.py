"""Is a vacant lot really vacant, and what do nearby land sales say (FOLLOWUPS 550)."""

from __future__ import annotations

import csv
import gzip
import re
from pathlib import Path

import pytest

from flats.ingest.vacant import (
    PHOTO_READINGS,
    REASON_WORDS,
    STATUS_SHORT,
    STATUS_WORDS,
    STATUSES,
    Sale,
    agrees,
    judge,
    nearby,
    zone_class,
)

FLATS = Path(__file__).resolve().parents[1]
DATA = FLATS.parent / "data" / "flats" / "vacant"
CLEAR = {"roll_building": "0", "roll_total": "200000", "prop_code": "100"}


def _said(county: str = "multnomah", **over: str) -> tuple[str, str]:
    got = judge(county, {**CLEAR, **over})
    return got.status, got.reason


@pytest.mark.parametrize(
    ("over", "want"),
    [
        ({}, ("vacant", "records_agree")),
        ({"roll_building": "350000", "building_sqft": "1800", "year_built": "2025"}, ("not_vacant", "roll_building")),
        ({"roll_building": "12000"}, ("vacant", "records_agree")),  # paving or a shed
        ({"permit": "202506"}, ("not_vacant", "permit")),
        ({"permit": "201905"}, ("vacant", "records_agree")),  # issued long ago, nothing built
        ({"playground_share": "0.5"}, ("not_vacant", "playground")),
        ({"building_sqft": "900", "year_built": "1922"}, ("vacant_unconfirmed", "old_building_on_roll")),
        ({"building_sqft": "900", "year_built": "1922", "demolished": "202405"}, ("vacant", "records_agree")),
        ({"split": "1"}, ("vacant_unconfirmed", "split_since")),
        ({"overlap_sqft": "900"}, ("vacant_unconfirmed", "building_over_line")),
        ({"sale_price": "650000", "sale_ym": "202503"}, ("vacant_unconfirmed", "sale_like_a_house")),
    ],
)
def test_the_records_say_vacant_not_vacant_or_not_confirmed(over: dict, want: tuple[str, str]) -> None:
    assert _said(**over) == want


def test_a_lot_nobody_checked_is_never_called_vacant() -> None:
    got = judge("multnomah", None)
    assert (got.status, got.reason) == ("vacant_unconfirmed", "not_checked")


def test_a_parking_lot_is_vacant_and_says_who_uses_it() -> None:
    """Ruling 2026-12-27-vacant-means-no-economic-value."""
    beside = judge("multnomah", {**CLEAR, "prop_code": "211"})
    assert beside.status == "vacant" and beside.parking and beside.next_door
    alone = judge("clackamas", {**CLEAR, "parking_share": "0.8", "parking_beyond": "0.0"})
    assert alone.status == "vacant" and alone.parking and not alone.next_door
    assert not judge("multnomah", CLEAR).parking


def test_a_photo_somebody_read_wins_over_the_records() -> None:
    built = judge("multnomah", CLEAR, {"reading": "built", "next_door": "0"})
    assert built.status == "not_vacant" and built.reason == "photo"
    cars = judge("multnomah", {**CLEAR, "split": "1"}, {"reading": "parking", "next_door": "1"})
    assert cars.status == "vacant" and cars.parking and cars.next_door
    assert judge("multnomah", CLEAR, {"reading": "cannot_tell", "next_door": "0"}).status == "vacant_unconfirmed"


def test_every_answer_has_words() -> None:
    assert set(STATUS_SHORT) == set(STATUS_WORDS) == set(STATUSES)
    assert {status for status, _ in PHOTO_READINGS.values()} == set(STATUSES)
    source = (FLATS / "ingest" / "vacant.py").read_text(encoding="utf-8")
    reasons = set(re.findall(r'Judgement\("[a-z_]+", "([a-z_]+)"', source))
    assert len(reasons) >= 9 and reasons <= set(REASON_WORDS)


def _sales(prices: list[float], **over) -> list[Sale]:
    base = {"area_sqft": 5000.0, "ym": 202506, "zone_class": 0}
    return [Sale(x=100.0 * i, y=0.0, price=p, **{**base, **over}) for i, p in enumerate(prices)]


def test_the_figure_is_the_middle_of_the_sales_nearby() -> None:
    got = nearby(0, 0, 5000, "R5", _sales([200_000, 210_000, 220_000, 230_000, 5_000_000]), as_of_ym=202608)
    assert got is not None and got.count == 5 and got.as_of == "2025-06"
    assert 200_000 <= got.amount <= 230_000
    assert got.low < got.amount < got.high


def test_a_bigger_lot_costs_more_but_not_in_step() -> None:
    small = nearby(0, 0, 5000, "R5", _sales([200_000] * 5), as_of_ym=202608)
    big = nearby(0, 0, 20_000, "R5", _sales([200_000] * 5), as_of_ym=202608)
    assert small and big and big.amount == pytest.approx(2 * small.amount)


def test_too_few_too_far_too_old_or_its_own_sale_gives_no_figure() -> None:
    assert nearby(0, 0, 5000, "R5", _sales([200_000] * 4), as_of_ym=202608) is None
    assert nearby(50_000, 0, 5000, "R5", _sales([200_000] * 8), as_of_ym=202608) is None
    assert nearby(0, 0, 5000, "R5", _sales([200_000] * 8, ym=201801), as_of_ym=202608) is None
    assert nearby(0, 0, 5000, "R5", _sales([200_000] * 8, ym=202609), as_of_ym=202608) is None
    assert nearby(0, 0, 5000, "R5", _sales([200_000] * 8, lot="a|1"), as_of_ym=202608, lot="a|1") is None
    assert nearby(0, 0, 0, "R5", _sales([200_000] * 8), as_of_ym=202608) is None


def test_agrees_is_within_about_a_third_and_unknown_without_both() -> None:
    assert agrees(200_000, 260_000) is True
    assert agrees(200_000, 300_000) is False
    assert agrees(300_000, 200_000) is False
    assert agrees(None, 200_000) is None and agrees(200_000, None) is None and agrees(0, 1) is None


def test_zone_likeness() -> None:
    assert [zone_class(z) for z in ("R5", "RM1", "CM2", None)] == [0, 1, 2, 0]


def test_the_committed_records_name_no_owner_and_read_cleanly() -> None:
    with gzip.open(DATA / "evidence_2026-12.csv.gz", "rt", encoding="utf-8", newline="") as fh:
        evidence = csv.DictReader(fh)
        first = next(evidence)
    with (DATA / "land_sales_2026-12.csv").open(encoding="utf-8", newline="") as fh:
        sales = list(csv.DictReader(fh))
    with (DATA / "photo_reads.csv").open(encoding="utf-8", newline="") as fh:
        photos = list(csv.DictReader(fh))
    for columns in (first, sales[0], photos[0]):
        assert not [c for c in columns if "owner" in c.lower() or "name" in c.lower()]
    assert len(sales) > 1000 and all(float(s["price"]) > 0 and float(s["area_sqft"]) > 0 for s in sales)
    assert {p["reading"] for p in photos} <= set(PHOTO_READINGS)
    assert len({(p["county"], p["tlid"]) for p in photos}) == len(photos)


def test_nothing_that_screens_reads_the_label() -> None:
    importing = re.compile(r"^\s*(from|import)\s.*\bvacant\b", re.MULTILINE)
    offenders = [
        str(path.relative_to(FLATS))
        for package in ("score", "fit", "rules", "geom", "encode", "normalize", "designs")
        for path in (FLATS / package).rglob("*.py")
        if importing.search(path.read_text(encoding="utf-8", errors="replace"))
    ]
    assert offenders == []
