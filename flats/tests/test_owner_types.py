"""The type of owner a lot has (FOLLOWUPS 620): what the records say, and nothing
where they do not. Every person's name here is made up."""

from __future__ import annotations

import re

import pytest

from flats.ingest import owner_types

RULES = owner_types.load_rules()


def _type(name: str, *codes: str, legal: str = "") -> str | None:
    return owner_types.type_of(name, legal, codes, RULES)


@pytest.mark.parametrize(
    ("name", "codes", "said"),
    [
        ("HOPE BAPTIST CHURCH", (), "church"),
        ("CORP PRES BSHP CH JESUS CHRIST", (), "church"),
        ("HARMONY MEMORIAL CH OF EVANG CH", (), "church"),
        ("CHURCH OF NAZARENE GLADSTONE", (), "church"),
        ("IGLESIA ROCA DE LUZ ETERNA", (), "church"),
        ("REDEMPTION PDX", ("13",), "church"),  # only the county's code says so
        ("PEACE LUTHERAN CHURCH", ("29", "13"), "church"),
        ("LUTHERAN FAMILY SERVICE OF OREGON A", ("11",), "church"),  # the name goes before the code
        ("PROUD GROUND", ("73",), "nonprofit"),
        ("ROSE COMMUNITY DEVELOPMENT CORPORAT", ("44",), "nonprofit"),
        ("CASCADE AIDS PROJECT", ("28", "11"), "nonprofit"),
        ("KENTON LODGE NO 145 A F & A M", ("12",), "nonprofit"),
        ("ALOHA GRANGE NO. 773", (), "nonprofit"),
        ("CITY OF GRESHAM", (), "public"),
        ("BEAVERTON SCHOOL DIST NO 48", (), "public"),
        ("ROCKWOOD WATER PEOPLE'S UTILITY DISTRICT", (), "public"),
        ("HOME FORWARD", (), "housing_authority"),
        ("LEWIS & CLARK COLLEGE", (), "school"),
        ("LEGACY EMANUEL HOSPITAL", (), "hospital"),
    ],
)
def test_the_record_says_what_the_owner_is(name: str, codes: tuple[str, ...], said: str):
    assert _type(name, *codes) == said


@pytest.mark.parametrize(
    ("name", "codes"),
    [
        # People whose names are a church's words, as each county writes them.
        ("CHRISTIAN,PAT D & CHRISTIAN,ALEX", ()),
        ("BISHOP PAT RAYMOND JR", ()),
        ("CHURCH PAT GALE & CHURCH ALEX", ()),
        ("DOE PAT & CHURCH ALEX", ()),
        ("CHURCH PAT K TRUSTEE", ()),
        ("TEMPLE PAT E SR & TEMPLE ALEX T", ()),
        ("GRANGE PAT T", ()),
        ("GOODWILL PAT H & ALEX G", ()),
        ("SANGHA PAT P & ALEX K", ()),
        ("DE LA IGLESIA PAT & DOE ALEX", ()),
        ("IGLESIAS PAT M C", ()),
        ("DOE BAPTIST R", ()),
        ("DOE PAT & MOSQUE", ()),
        ("DOE PAT & DOE LINA CHU", ()),
        # A veteran, a tenant's exemption, or an old code on a home sold since.
        ("DOE,PAT L", ("17",)),
        ("DOE,PAT L", ("13",)),
        ("GOLDEN HOUSE LLC", ("13",)),
        ("GARFIELD STREET LP", ("44",)),
        ("SAINT JOHN APARTMENTS LLC", ("11",)),
        ("PAT FAMILY REV TR", ("11",)),
        ("SEQUOIA SERVICES INC", ("28",)),
        # Not one of the three Steph named.
        ("OAK HILLS HOMEOWNERS ASSOCIATION", ()),
        ("PORTLAND GENERAL ELECTRIC", ()),
        # Says nothing.
        ("", ()),
        ("UNKNOWN", ("13",)),
        ("HOPE COLLECTIVE", ()),
    ],
)
def test_where_the_record_does_not_say_the_lot_stays(name: str, codes: tuple[str, ...]):
    assert _type(name, *codes) is None


def test_a_retired_parcel_says_nothing():
    assert _type("CITY OF GRESHAM", legal="CANCEL INTO R123") is None


def test_two_records_must_agree_that_the_owner_is_one_of_these():
    def row(county: str, tlid: str, owner: str) -> dict[str, str]:
        return {"COUNTY": county, "TLID": tlid, "OWNER1": owner, "LEGAL_DESC": ""}

    found = owner_types.gather(
        [
            row("M", "1N1E01AA  -00100", "DOE,PAT"), row("M", "1N1E01AA  -00100", "HOPE BAPTIST CHURCH"),
            row("M", "1N1E01AA  -00200 ", "CITY OF PORTLAND"), row("M", "1N1E01AA  -00200", "HOPE BAPTIST CHURCH"),
            row("M", "1N1E01AA  -00300", "REDEMPTION PDX"),
            row("C", "1N1E01AA  -00300", "REDEMPTION PDX"),  # the code is Multnomah's own
            row("X", "1N1E01AA  -00400", "CITY OF PORTLAND"),
        ],
        {"1N1E01AA  -00300": owner_types.codes(" 13, 29")},
        RULES,
    )
    assert found == {("multnomah", "1N1E01AA  -00200"): "church", ("multnomah", "1N1E01AA  -00300"): "church"}


def test_the_list_holds_a_lot_number_and_a_known_type_and_nothing_else():
    lines = RULES.path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(owner_types.FIELDS)
    row = re.compile(r"(multnomah|clackamas|washington),[0-9A-Z \-./]{6,24},(" + "|".join(RULES.words) + ")")
    assert [line for line in lines[1:] if not row.fullmatch(line)] == []
    held = owner_types.read_list(RULES.path)
    assert len(held) == len(lines) - 1 > 15_000
    assert {kind for kind in held.values()} == set(RULES.words)
