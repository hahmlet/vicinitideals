"""Car trades and fuel tanks on the county's and the state's lists (FOLLOWUPS 621)."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from flats.ingest import car_trade as cars

shapely = pytest.importorskip("shapely")

SQUARE = shapely.to_wkb(shapely.box(0, 0, 100, 100))


def _lot(tlid="A", address="100 SE HILL ST", **over):
    return {"county": "multnomah", "tlid": tlid, "wkb": SQUARE, "site_address": address, "site_city": "PORTLAND", "site_zip": "97202", **over}


def _tank(address="100 SE HILL ST", zip="97202", home=False, where=None, facility="7"):
    return cars.Tank(facility, cars.address_of(address), "PORTLAND", zip, 1, home, where)


def _lists(*tanks, codes=None):
    return cars.Lists(codes or {}, tanks)


def _frame(colour="green", tlid="A"):
    return pd.DataFrame([{
        "TLID": tlid, "design": "d", "colour": colour, "triage": colour, "if_signed": colour, "reasons": "", "if_signed_reasons": "", "flags": "[]",
    }])


@pytest.mark.parametrize(("state", "county"), [
    ("6735 SE 82ND AVE - 82ND & COOPER", "6735 SE 82ND AVE"),
    ("8707 SE 92ND", "8707 SE 92ND AVE"),
    ("605 SE 39TH AVE", "605 SE CESAR E CHAVEZ BLVD"),
    ("6000 NE UNION AVE", "6000 NE M L KING BLVD"),
    ("6719 NE MARTIN LUTHER KING BLVD", "6719 NE M L KING BLVD"),
    ("809 N PORTLAND BLVD", "809 N ROSA PARKS WAY"),
    ("7740 N LOMBARD ST", "7740 WI/ N LOMBARD ST"),
    ("7634 SW 34TH AVE", "7632-7634 SW 34TH AVE"),
    ("5701B NE 105TH", "5701 NE 105TH AVE"),
])
def test_one_address_written_two_ways_is_one_place(state, county):
    assert cars.same_place(cars.address_of(state), cars.address_of(county))


@pytest.mark.parametrize(("state", "county"), [
    ("5120 SE 80TH AVE", "5117-5127 SE 80TH AVE"),  # across the street
    ("100 NE HILL ST", "100 SE HILL ST"),
    ("100 SE HILL ST", "100 SE HILL CT"),
])
def test_the_lot_across_the_street_or_town_is_another_place(state, county):
    assert not cars.same_place(cars.address_of(state), cars.address_of(county))


def test_a_lot_on_either_list_is_named_and_main_street_is_in_every_town():
    coded = cars.read([_lot()], _lists(codes={("multnomah", "A"): "AS"}))["multnomah", "A"]
    assert "may have been a car business or fuel station; look before buying" in coded and "car service center" in coded
    assert "facility 7" in cars.read([_lot()], _lists(_tank()))["multnomah", "A"]
    assert cars.read([_lot(site_city="GRESHAM", site_zip="97030")], _lists(_tank())) == {}
    assert cars.read([_lot(address=None)], _lists(_tank())) == {}


def test_a_point_counts_only_where_the_record_gives_no_address():
    """The state drew 4027 SE Cesar Chavez on a lot in Francis Street."""
    inside = shapely.Point(50, 50)
    assert cars.read([_lot()], _lists(_tank("4027 SE 39TH AVE", where=inside))) == {}
    assert cars.read([_lot()], _lists(_tank("FOOT OF SE HILL ST", where=inside)))


def test_a_house_with_only_a_home_tank_is_not_caught():
    home = _lists(_tank(home=True))
    assert cars.read([_lot(STATECLASS="101")], home) == {}
    assert cars.read([_lot(STATECLASS="201")], home)
    assert cars.read([_lot(STATECLASS="101")], _lists(_tank()))  # a regulated tank at a house: look


@pytest.mark.parametrize(("looked", "colour", "said"), [
    ({}, "yellow", "nobody has looked at it"),
    ({("multnomah", "A"): (True, "100 SE Hill St, a car lot in 1996")}, "yellow", "a car lot in 1996"),
    ({("multnomah", "A"): (False, "100 SE Hill St, a church")}, "green", None),
])
def test_a_green_on_a_list_is_held_until_somebody_looks(looked, colour, said):
    rules = cars.Rules("x", looked)
    frame, lots = cars.held(_frame(), [_lot()], _lists(_tank()), rules)
    assert frame.at[0, "colour"] == colour and lots == (["A"] if said else [])
    if said:
        flag = json.loads(frame.at[0, "flags"])[0]
        assert frame.at[0, "reasons"] == "GROUND_CLEANUP" and said in json.dumps(flag)
    # A lot seen to be a car trade is held with no list to name it; one that is not GREEN is left alone.
    bare, _ = cars.held(_frame(), [_lot()], _lists(), rules)
    assert bare.at[0, "colour"] == ("yellow" if looked.get(("multnomah", "A"), (False,))[0] else "green")
    for other in ("red", "yellow"):
        assert cars.held(_frame(other), [_lot()], _lists(_tank()), rules)[0].at[0, "reasons"] == ""


@pytest.mark.parametrize("row", [
    "{county: c, tlid: T, cars: false}", "{county: c, tlid: T, saw: x}", "{county: c, tlid: T, cars: maybe, saw: x}",
    "{county: c, tlid: T, cars: true, saw: x}\n  - {county: c, tlid: 'T ', cars: false, saw: y}",
])
def test_a_row_that_does_not_say_what_was_seen_is_refused(tmp_path, row):
    path = tmp_path / "c.yaml"
    path.write_text(f"layer: x\nlooked:\n  - {row}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cars: true or false"):
        cars.load_rules(path)


def test_the_pull_drops_every_name_and_keeps_the_address():
    text = (
        "Underground tanks,,,,,,,,,,\nas of October 14 2024,,,,,,,,,,\n,,,,,,,,,,\n"
        "ID,FACILITY NAME,ADDRESS,CITY,ZIP,PHONE,PERMITTEE,# ALL Tank,# ACTIVE TANK,# DECOMM Tank,# PERMIT Tank\n"
        '7,JANE ROE GARAGE,100 SE HILL ST,PORTLAND,97202,503-555-0100,"ROE, JANE",2,,2,\n'
        "8,JOHN DOE RESIDENCE,FOOT OF HILL ST,PORTLAND,97202,,,1,,1,\n"
        "9,FAR AWAY,1 MAIN ST,BEND,97701,,,1,,1,\n"
    )
    rows, as_of, lost = cars.listed_of(text)
    assert [(r["facility"], r["address"], r["tanks"], r["home"]) for r in rows] == [("7", "100 SE HILL ST", 2, False), ("8", "FOOT OF HILL ST", 1, True)]
    assert as_of == "October 14 2024" and lost == 1
    assert not any(w in json.dumps(rows) for w in ("ROE", "DOE", "555", "GARAGE"))


def test_the_committed_lists_hold_no_names_and_catch_the_lots_they_should(tmp_path):
    rules = cars.load_rules()
    path = cars.ROOT / rules.layer
    assert list(pd.read_parquet(path / cars.TANKS).columns) == list(cars.TANK_COLUMNS)
    assert list(pd.read_parquet(path / cars.CODES).columns) == list(cars.CODE_COLUMNS)
    meta = json.loads((path / cars.META).read_text(encoding="utf-8"))
    assert meta["fetched_at"] and all(meta[k]["url"].startswith("https://") for k in ("car_codes", "tanks", "tank_sites"))
    lists = cars.load(rules=rules)
    assert lists.codes["multnomah", "1N2E21AD  -03400"] == "AS" and set(lists.codes.values()) <= set(cars.CAR_CODES)
    # 809 N Rosa Parks Way, a bicycle shop on what was a full car lot in 2012.
    lot = _lot("1N1E15BD  -09100", "809 N ROSA PARKS WAY", site_zip="97217")
    assert "facility 2081" in cars.read([lot], lists)["multnomah", "1N1E15BD  -09100"]
    with pytest.raises(SystemExit, match="no lot was checked for a car trade"):
        cars.load(tmp_path)
