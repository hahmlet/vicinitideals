"""The tax map reader confirms an outline only by lengths printed beside its own
sides (scripts/flats_printed_area.py, FOLLOWUPS 542)."""

from __future__ import annotations

from shapely.affinity import scale
from shapely.geometry import Polygon, box

from scripts import flats_printed_area as pa

LOT = box(0, 0, 100, 140)
#: Each length by its side, 5 ft in; then the lot's number and the neighbour's width.
PAGE = [
    ("100.00", (50, 5), 0.0), ("100.00", (50, 135), 0.0), ("140'", (5, 70), 90.0), ("80'", (95, 100), 90.0),
    ("60'", (95, 30), 90.0), ("18", (50, 60), 0.0), ("75'", (140, 5), 0.0),
]


def test_a_lot_drawn_as_printed_is_confirmed_and_a_stretched_one_is_not() -> None:
    how, area = pa.judge(LOT, PAGE, 1.0)
    assert how == "every side" and round(area) == 14000
    for wide, deep in ((1.1, 1.0), (1.0, 1.1), (1.05, 1.0)):
        assert pa.judge(scale(LOT, wide, deep, origin=(0, 0)), PAGE, 1.0) is None


def test_the_area_is_the_printed_one_not_the_drawn_one() -> None:
    how, area = pa.judge(scale(LOT, 1.009, 1.0, origin=(0, 0)), PAGE, 1.0)
    assert how == "every side" and round(area) == 14000


def test_one_side_may_have_no_length_and_two_may_not() -> None:
    # Its street end is cut at a slant, so no other line of the row says its length.
    slanted = Polygon([(0, 0), (100, 0), (100, 120), (0, 140)])
    page = [("100.00", (50, 5), 0.0), ("140'", (5, 70), 90.0), ("120'", (95, 60), 90.0)]
    assert pa.judge(slanted, page, 1.0)[0] == "every side but one"
    assert pa.judge(slanted, page[:2], 1.0) is None


def test_a_bare_number_is_a_lot_number() -> None:
    said = {"125.40": 125.4, "80'": 80.0, "(163')": 163.0, "60\u2019": 60.0, "18": None, "R=25'": None, "2'": None, "0.36Ac.": None}
    assert {word: pa.length(word) for word in said} == said


def test_each_county_names_its_maps_its_own_way() -> None:
    assert pa.map_url(pa.page_of("22E18CD04700")) == "https://maps.clackamas.us/taxmap/03_2s2e18cd.pdf"
    assert pa.map_url(pa.page_of("41E04D 00809")) == "https://maps.clackamas.us/taxmap/03_4s1e04d.pdf"
    assert pa.map_url(pa.page_of("1S110AA00200")).endswith("/3401.00S01.00W10AA--0000/map")
    assert pa.map_url(pa.page_of("1N1E24CB  -18100")).endswith("/2601.00N01.00E24CB--0000/map")
