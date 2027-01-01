"""scripts/flats_city_cases.py: the city's own words about cars on a lot, for a reader (FOLLOWUPS 621, 638)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("flats_city_cases", Path(__file__).resolve().parents[2] / "scripts" / "flats_city_cases.py")
assert SPEC and SPEC.loader
cases = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cases)


def record(kind: str, text: str, **more: str) -> dict[str, str]:
    return {"STATEIDKEY": "1S2E01CA  7700", "APPLICATION": f"2014-1-000-00-{kind}", "YEAR": "2014", "STATUS": "Closed", "HOUSE": "1805",
            "DIRECTION": "SE", "PROPSTREET": "148TH", "TYPE": "", "DESCRIPTION": text, "WORK_DESCRIPTION": "", **more}


@pytest.mark.parametrize(("kind", "text"), [
    # release 46's corner lots, each found by a reader where no list named it
    ("CC", 'VEHICLES IN DISREPAIR, "MAY BE OPERATING AN AUTOMOTIVE REPAIR BUSINESS"'),
    ("NC", "Complaint received - metal grinding, other loud auto repair / power tools"),
    ("NU", "RV and vehicles in yard, some are being torn down"),
    ("CC", "AUTO REPAIR AND SALES"),
    ("NU", "TIRES, AND CAR PARTS IN BACKYARD"),
    ("CC", "BUYING AND SELLING CARS AT THE SITE"),
    ("CC", "cars, campers and boats for sale"),
    ("CC", "numerous vehicles store in the back yard"),
])
def test_car_work_and_car_yards_are_strong(kind, text):
    assert cases.said(record(kind, text)) == (text, True)


@pytest.mark.parametrize("text", ["Complaint received. SUV vehicle parked on lawn.", "TRAVEL TRAILER IN SIDE YARD"])
def test_one_car_on_a_lawn_is_not(text):
    assert cases.said(record("CC", text)) == (text, False)


def test_what_says_nothing_of_cars_is_left_out():
    assert cases.said(record("NU", "Old hot tub, scrap lumber & wood")) in (None, ("Old hot tub, scrap lumber & wood", False))
    assert cases.said(record("LU", "Preliminary Plan for a Middle Housing Land Division, as illustrated with Exhibit C1; motor")) is None
    assert cases.said(record("RS", "New garage for one car")) is None


def test_a_case_is_found_by_the_lot_and_by_the_address():
    lots = {"1S2E01CA  -07700": "1805 SE 148TH AVE UNIT #A", "1S2E01CA  -07800": "1815 SE 148TH AVE", "1S2E01CA  -07900": "no number"}
    here = record("CC", "AUTO REPAIR BUSINESS")
    old_number = record("CC", "AUTO REPAIR BUSINESS", STATEIDKEY="1S2E01CA  1", APPLICATION="2003-2-000-00-CC", HOUSE="1815")
    got = cases.hits(lots, [here, old_number], {"1S2E01CA  -07800": "old_cars"})
    assert [(r["tlid"], r["strong"], r["known"]) for r in got] == [("1S2E01CA  -07700", "yes", ""), ("1S2E01CA  -07800", "yes", "old_cars")]


def test_three_disabled_cars_are_a_yard():
    lots = {"1S2E01CA  -07700": ""}
    ford = [record("DV", "FORD", APPLICATION=f"2007-{n}-000-00-DV") for n in range(3)]
    assert cases.hits(lots, ford[:2], {})[0]["strong"] == "" and cases.hits(lots, ford, {})[0]["strong"] == "yes"


def test_every_lot_a_reader_settled_is_known():
    known = cases.read_known()
    assert known["1S3E07BA  -12900"] == "old_cars" and known["1S2E18DC  -01400"] == "note"
