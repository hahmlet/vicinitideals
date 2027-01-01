"""A licensed care home works on the lot: YELLOW, matched by its own address (FOLLOWUPS 651)."""

from __future__ import annotations

import csv

import pytest

from flats.ingest import reader_holds
from scripts import flats_care_homes as care

LICENCES = (
    "ID,Name,Type,Address,City,Zip,County,Licensed beds,Status\n"
    "1,Somebody,AFH,10990 Southwest Butner Road,Portland,97225,Washington,5,Open\n"
    "2,Somebody,AFH,1 SE Oak St.,Portland,97214,Multnomah,5,Closed\n"
    "3,Somebody,AFH,1 Oak St,Salem,97301,Marion,5,Open\n"
)


def lot(address: str, city: str = "PORTLAND", zip_: str = "97233", tlid: str = "A") -> dict[str, str]:
    return {"tlid": tlid, "county": "multnomah", "site_address": address, "site_city": city, "site_zip": zip_}


def home(address: str, city: str = "Portland", zip_: str = "97233", beds: str = "5") -> dict[str, str]:
    return {"licence": "1", "kind": "AFH", "address": address, "city": city, "zip": zip_, "beds": beds}


def verdict(licence: dict[str, str], *lots: dict[str, str]) -> tuple[str, list[str]]:
    said, _, found = care.Roll(lots).place(licence)
    return said, [r["tlid"] for r in found]


@pytest.mark.parametrize(
    "state,county",
    [
        ("10990 Southwest Butner Road", "10990 SW BUTNER RD"),  # the first match missed it: direction spelled out
        ("2912 SE101st Ave.", "2912 SE 101ST AVE"),
        ("13033 SOUTH EAST HOLGATE BLVD", "13033 SE HOLGATE BLVD"),
        ("1437 Southeast 174th Avenue", "1437 SE 174TH AVE UNIT #A"),
        ("10551 NE San Rafael St, Portland, OR 97220", "10551 NE SAN RAFAEL ST"),
        ("3655-3665 Northeast Division Street", "3665 NE DIVISION ST"),
        ("6323 SE DIVISION", "6323 SE DIVISION ST"),
        ("21392 SE HWY 212", "21392 SE HIGHWAY 212"),
    ],
)
def test_one_address_written_two_ways(state: str, county: str) -> None:
    assert verdict(home(state), lot(county)) == ("same", ["A"])


@pytest.mark.parametrize(
    "state,county",
    [
        ("3206 SE 160th Ave", "3206 SE 161ST AVE"),
        ("3206 SE 160th Ave", "3208 SE 160TH AVE"),
        ("PO Box 3206", "3206 SE 160TH AVE"),  # a mailing address is not a place
        ("20 SE Ash St", "20 SE OAK ST"),
    ],
)
def test_another_address_is_no_match(state: str, county: str) -> None:
    assert verdict(home(state), lot(county)) == ("", [])


def test_the_same_street_name_in_another_city_is_no_match() -> None:
    assert verdict(home("1921 19th St", "West Linn", "97068"), lot("1921 19TH ST", "FOREST GROVE", "97116")) == ("", [])
    # a city line and a post office do not always agree: the ZIP code is enough, and so is the city for a whole address
    assert verdict(home("17565 SW Pheasant Ln", "Aloha", "97003"), lot("17565 SW PHEASANT LN", "BEAVERTON", "97003"))[0] == "same"
    assert verdict(home("477 SE 70th Ave", "Hillsboro", "97124"), lot("477 SE 70TH AVE", "HILLSBORO", "97123"))[0] == "same"


def test_what_does_not_agree_is_looked_at_unless_the_roll_has_the_address_itself() -> None:
    place, avenue = lot("3632 SE 151ST PL", tlid="PL"), lot("3632 SE 151ST AVE", tlid="AVE")
    assert verdict(home("3632 SE 151st Ave"), place) == ("look", ["PL"])
    assert verdict(home("3632 SE 151st Ave"), place, avenue) == ("same", ["AVE"])
    assert verdict(home("3632 SE 151st"), place, avenue) == ("look", ["PL", "AVE"])
    assert verdict(home("20 SE Woodword St"), lot("20 SE WOODWARD ST")) == ("look", ["A"])


def test_only_open_licences_of_the_three_counties_and_no_name_kept() -> None:
    (kept,) = care.homes_of(LICENCES)
    assert kept["address"] == "10990 Southwest Butner Road"
    assert "Somebody" not in str(kept)


def test_no_beds_and_shared_addresses_are_held_and_say_so() -> None:
    roll = care.Roll([lot("20 SE OAK ST", tlid="A"), lot("20 SE OAK ST", tlid="B"), lot("30 SE OAK ST", tlid="C")])
    found, unplaced = care.find([home("20 SE Oak St"), home("30 SE Oak St", beds="0"), home("40 SE Oak St")], roll, {"A", "C"})
    assert [(r["tlid"], r["verdict"], r["lots"]) for r in found] == [("A", "same", 2), ("C", "look", 1)]
    assert [r["address"] for r in unplaced] == ["40 SE Oak St"]
    assert "2 lots share the address" in care.why(home("20 SE Oak St"), "2027-01-01", 2)
    assert "no beds" in care.why(home("30 SE Oak St", beds="0"), "2027-01-01", 1, "0 beds")
    assert care.find([home("20 SE Oak St")], roll, {"A"}, clear=["1"])[0] == []


def test_the_open_homes_found_are_held() -> None:
    held = reader_holds.load()
    with care.HOLDS.open(encoding="utf-8", newline="") as src:
        rows = [r for r in csv.DictReader(line for line in src if not line.startswith("#")) if r["why"].startswith("The state's list of 1 January 2027")]
    assert len(rows) == 75
    assert all(r["group"] == "care_sites" and r["tlid"].rstrip() in held for r in rows)
    assert {"1N2E26CB  -01400", "1S2E10AA  -00700", "1S203AA09200", "31E03AA00100"} <= {r["tlid"] for r in rows}
