"""A site address from the OM's tax lot number (FOLLOWUPS 268, Steph 12-14)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import om_taxlot

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "om_taxlot"


def _fake(answers):
    calls = []

    async def get(url, params):
        calls.append((url, params["where"]))
        for (needle, where), payload in answers.items():
            if needle in url and where in params["where"]:
                return payload
        return {"features": []}

    return get, calls


def _feat(**attrs):
    return {"attributes": attrs}


def test_key_strips_dashes_and_spaces():
    assert om_taxlot.taxlot_key("17-04-34-40-00500") == "1704344000500"
    assert om_taxlot.taxlot_key(" 051W08CD00400 ") == "051W08CD00400"


def test_pick_prefers_the_street_the_om_names_then_the_most_common():
    addrs = ["3656 VILLAGE AVE, Eugene, OR 97402"] * 13 + ["1700 BAILEY HILL RD, Eugene, OR 97402"] * 11 \
        + ["1610 BAILEY HILL RD, Eugene, OR 97402"] * 6
    om = "BAILEY HILL ROAD BETWEEN WEST 18TH AVENUE & VILLAGE AVENUE | EUGENE"
    # Bailey Hill is named first; its most common house number wins.
    assert om_taxlot.pick(addrs, om) == "1700 BAILEY HILL RD, Eugene, OR 97402"
    assert om_taxlot.pick(addrs, "Bailey Hill Rd, Eugene") == "1700 BAILEY HILL RD, Eugene, OR 97402"
    assert om_taxlot.pick(addrs, "") == "3656 VILLAGE AVE, Eugene, OR 97402"
    assert om_taxlot.pick([], "x") is None


@pytest.mark.asyncio
async def test_lane_unit_points_become_one_address():
    get, calls = _fake({
        ("lanecounty", "1704344000500"): {"features": [
            _feat(concat_address="1700 BAILEY HILL RD APT 5", city_name="Eugene", five_digit_zip_code="97402"),
            _feat(concat_address="1700 BAILEY HILL RD APT 6", city_name="Eugene", five_digit_zip_code="97402"),
        ]},
    })
    got = await om_taxlot.site_address("17-04-34-40-00500", "Bailey Hill Road", get=get)
    assert got == ("1700 BAILEY HILL RD, Eugene, OR 97402", "Lane")
    # every county service asked at once
    for host in ("portlandmaps", "lanecounty", "marion", "wrd.state"):
        assert any(host in url for url, _w in calls)


@pytest.mark.asyncio
async def test_marion_situs_and_unknown_numbers():
    get, _calls = _fake({("marion", "051W08CD00400"): {"features": [
        _feat(SITUS="1570 JAMES ST", SITUSCSZ="WOODBURN, OR, 97071")]}})
    assert await om_taxlot.site_address("051W08CD00400", get=get) == (
        "1570 JAMES ST, WOODBURN, OR, 97071", "Marion")
    assert await om_taxlot.site_address("99X99", get=get) is None
    assert await om_taxlot.site_address("'; drop--", get=get) is None


@pytest.mark.asyncio
async def test_marion_is_found_on_the_county_copy_while_its_main_server_is_down():
    """12-23: gis.co.marion.or.us answered "could not access any server
    machines"; the county's published copy of its parcels answered."""
    down = json.loads((FIXTURES / "marion_down.json").read_text(encoding="utf-8"))
    copy = json.loads((FIXTURES / "marion_parcels.json").read_text(encoding="utf-8"))

    async def get(url, params):
        if "gis.co.marion" in url:
            return down  # no features: the lot is not found there
        if "sYGZnQPdJ0azuLyn" in url and "051W08CD00400" in params["where"]:
            return copy
        return {"features": []}

    assert await om_taxlot.site_address("051W08CD00400", get=get) == (
        "1570 JAMES ST, WOODBURN, OR, 97071", "Marion")


@pytest.mark.asyncio
async def test_marion_main_server_answer_comes_first():
    get, calls = _fake({
        ("gis.co.marion", "051W08CD00400"): {"features": [_feat(SITUS="1570 JAMES ST", SITUSCSZ="WOODBURN, OR, 97071")]},
        ("sYGZnQPdJ0azuLyn", "051W08CD00400"): {"features": [_feat(SITUS="1 OTHER ST", SITUSCSZ="SALEM, OR, 97301")]},
    })
    assert await om_taxlot._marion(get, "051W08CD00400", "") == ["1570 JAMES ST, WOODBURN, OR, 97071"]
    assert {u for u, _w in calls} == {om_taxlot.MARION[1], om_taxlot.MARION_PARCELS}


def test_metro_keys_spell_the_number_every_way_the_counties_store_it():
    assert om_taxlot.metro_keys("R508369") == (["R508369"], [])
    _r, lots = om_taxlot.metro_keys(om_taxlot.taxlot_key("1N1E08AC-04401"))
    assert {"1N1E08AC  -04401", "1N1E08AC  4401"} <= set(lots)  # Multnomah TLID / STATE_ID
    assert om_taxlot.metro_keys("1N1070000100") == ([], ["1N1070000100"])  # Washington


@pytest.mark.asyncio
async def test_multnomah_r_number_gives_the_site_address():
    get, calls = _fake({("portlandmaps", "PROPERTYID='R508369'"): {"features": [
        _feat(SITEADDR="8838 N DANA AVE ", SITECITY="PORTLAND", SITEZIP="97203")]}})
    got = await om_taxlot.site_address("R508369", "Dana Ave", get=get)
    assert got[0] == "8838 N DANA AVE, PORTLAND, OR 97203"
    assert "Multnomah" in got[1]


def test_an_r_number_in_two_counties_takes_the_city_the_om_names():
    addrs = ["100 MAIN ST, GRESHAM, OR 97030", "200 ELM ST, HILLSBORO, OR 97123"]
    assert om_taxlot.pick(addrs, "Offering: 24 units, Hillsboro, Oregon") == addrs[1]



# --- Counties' own records (FOLLOWUPS 268, 12-22) ---------------------------


def test_the_printed_number_is_read_into_its_parts():
    P = om_taxlot.MapLot
    cases = {
        "17-12-29DC-04501": P(17, "", 12, "", 29, "DC", 4501),       # Deschutes
        "11S04W12DA09700": P(11, "S", 4, "W", 12, "DA", 9700),       # Linn
        "27-06W-25AB-00800": P(27, "", 6, "W", 25, "AB", 800),       # Douglas
        "7N2W16BB 3109": P(7, "N", 2, "W", 16, "BB", 3109),          # Columbia
        "7528CC 2001": P(7, "", 5, "", 28, "CC", 2001),              # Polk
        "752900  500": P(7, "", 5, "", 29, "", 500),                 # no quarter
        "8-9-8CA-1200": P(8, "", 9, "", 8, "CA", 1200),              # Clatsop
        "2N3202DC02001": P(2, "N", 32, "", 2, "DC", 2001),           # Umatilla
        "1N1E08AC  -04401": P(1, "N", 1, "E", 8, "AC", 4401),        # Multnomah
        "T7S R5W 28CC TL 2001": P(7, "S", 5, "W", 28, "CC", 2001),
        "Map 17-12-29DC Tax Lot 04501": P(17, "", 12, "", 29, "DC", 4501),
    }
    for printed, want in cases.items():
        assert om_taxlot.parse_maplot(printed) == want, printed
    # Not map-taxlots: Lane's numeric quarters, accounts, R numbers, nonsense widths.
    for printed in ("17-04-34-40-00500", "102871", "R508369", "1704344000500", "12345678901", ""):
        assert om_taxlot.parse_maplot(printed) is None, printed


def _fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


# county, the lot as printed, the spelling its records must be asked, the address.
RECORDED = [
    ("deschutes", "171229DC04501", "1555 NW WALL ST, BEND, OR 97703"),
    ("linn", "11S04W12DA09700", "505 PACIFIC BLVD SW, ALBANY, OR 97321"),
    ("douglas", "270625AB00700", "1938 SE STEPHENS ST, Roseburg, OR 97470"),
    ("yamhill", "R4421AC 02111", "1440 NE 3RD ST, MCMINNVILLE, OR 97128"),
    ("polk", "2707.00S05.00W28CC--000002001", "259 MAIN ST, DALLAS, OR 97338"),
    ("josephine", "360508BA000403", "1995 NE 6TH ST, GRANTS PASS, OR 97526"),
    ("umatilla", "2N3202DC02001", "22 SE 10TH ST, PENDLETON, OR 97801"),
    ("columbia", "7216-BB-03109", "909 KING DR RAINIER, OR 97048"),
    ("clatsop", "0408.00N09.00W08CA--000001200", "1442 Commercial St, Astoria, OR"),
    ("malheur", "21S46E14CD00800", "307 OREGON ST, ADRIAN, OR"),
    ("hood_river", "03N10E26DD07100", "1315 OAK ST, HOOD RIVER, OR"),
    ("crook", "151605BA04300", "897 NE 3RD ST, PRINEVILLE, OR 97754"),
]


@pytest.mark.parametrize(("name", "spelling", "address"), RECORDED)
@pytest.mark.asyncio
async def test_each_countys_recorded_answer_gives_its_site_address(name, spelling, address):
    fx = _fixture(name)
    county = next(c for c in om_taxlot.COUNTIES if c.url == fx["url"])
    asked = []

    async def get(url, params):
        asked.append((url, params))
        return fx["response"]

    got = await county(get, om_taxlot.taxlot_key(fx["printed"]), fx["printed"])
    assert got[0] == address
    url, params = asked[0]
    assert url == fx["url"] and params["returnGeometry"] == "false"
    assert f"'{spelling}'" in params["where"]
    # The whole lookup: only this county knows the lot, so it answers.

    async def only_this(url, params):
        return fx["response"] if url == fx["url"] else {"features": []}

    assert await om_taxlot.site_address(fx["printed"], get=only_this) == (address, county.name)


def test_a_lot_is_spelled_each_countys_way():
    ml = om_taxlot.parse_maplot
    assert om_taxlot._deschutes(ml("14-10-31B-00800")) == ["141031B000800"]
    assert om_taxlot._linn(ml("11S03W04D 00100")) == ["11S03W04D 00100"]
    assert om_taxlot._linn(ml("11-03-16-00707")) == ["11S03E16  00707", "11S03W16  00707"]
    assert om_taxlot._douglas(ml("31-02E-00-00100")) == ["3102E0000100"]
    assert om_taxlot._josephine(ml("33-06-22A-100")) == ["330622A0000100"]
    assert om_taxlot._yamhill(ml("6-4-01-200")) == ["R6401   00200"]
    assert om_taxlot._yamhill_raw("R6701DD02300") == ["R6701DD 02300"]
    assert om_taxlot._umatilla(ml("1S32-21-2000")) == ["1S32210002000"]
    assert om_taxlot._crook(ml("14-17-34A-200")) == ["141734A000200"]
    assert om_taxlot._columbia(ml("7N4W10 1001")) == ["7410-00-01001"]
    assert om_taxlot._malheur(ml("18S47E06A04800")) == ["18S47E06A04800"]
    # A direction the OM prints rules a county out (Deschutes is all east).
    assert om_taxlot._deschutes(ml("17S12W29DC04501")) == []


def test_account_numbers_are_asked_the_way_each_county_stores_them():
    lin = om_taxlot.LINN.where("140992", "140992")
    assert lin == "ACT_NUM=140992"  # a number field: no lot spellings, no quotes
    assert om_taxlot.DESCHUTES.where("151029", "151029") == "dbo_GIS_MAILING.ACCOUNT_ID='151029'"
    assert om_taxlot.JOSEPHINE.where("R307611", "R307611") == "ACCOUNT='R307611'"
    assert om_taxlot.LINN.where("R307611", "R307611") is None  # Linn has no R accounts
    assert om_taxlot.MALHEUR.where("102871", "102871") is None  # no account field
    assert om_taxlot.POLK.where("17-04-34-40-00500", "17-04-34-40-00500") is None


def test_county_addresses_skip_lots_with_no_house_number():
    assert om_taxlot._fmt("0 COW CREEK RD", "Glendale", "97442") is None
    assert om_taxlot._fmt("* MULE CREEK", "WOLF CREEK") is None
    assert om_taxlot._hood_river_address({"SITUS": "Data Not Available", "CITY": ""}) is None
    assert om_taxlot._hood_river_address({"SITUS": "310 OAK ST  P-9, HOOD RIVER", "CITY": "HOOD RIVER"}) \
        == "310 OAK ST, HOOD RIVER, OR"
    assert om_taxlot._fmt("2786 THREE LAKES RD SE  103", "ALBANY", 97322) == "2786 THREE LAKES RD SE, ALBANY, OR 97322"


def _two_counties(a, b):
    async def get(url, params):
        if "deschutes" in url:
            return {"features": [_feat(**{"Taxlot_Assessor_Account.Address": a,
                                          "Taxlot_Assessor_Account.City": "BEND",
                                          "Taxlot_Assessor_Account.Zip": "97703"})]}
        if "tNPgIZWOB0Efvm0g" in url:  # Umatilla
            return {"features": [_feat(SITUS_HOUS=22, SITUS_PRE_="SE", SITUS_STRE=b,
                                       SITUS_ST_1="ST", SITUS_CITY="PENDLETON", SITUS_ZIP=97801)]}
        return {"features": []}
    return get


@pytest.mark.asyncio
async def test_an_account_in_two_counties_takes_the_one_the_om_names_or_none():
    get = _two_counties("1353 NW FRESNO AVE", "10TH")
    assert await om_taxlot.site_address("102871", "Pendleton, OR", get=get) == (
        "22 SE 10TH ST, PENDLETON, OR 97801", "Umatilla")
    assert await om_taxlot.site_address("102871", "1353 Fresno Ave", get=get) == (
        "1353 NW FRESNO AVE, BEND, OR 97703", "Deschutes")
    # Nothing in the OM tells them apart: an account is only a counter, so no answer.
    assert await om_taxlot.site_address("102871", "", get=get) is None


@pytest.mark.asyncio
async def test_a_map_taxlot_two_counties_know_takes_the_first_without_a_hint():
    # Lane leaves out the W and Deschutes the E: 1712290000100 can be both.
    async def get(url, params):
        if "lanecounty" in url:
            return {"features": [_feat(concat_address="88 OCEAN DR", city_name="Florence",
                                       five_digit_zip_code="97439")]}
        if "deschutes" in url:
            return {"features": [_feat(**{"Taxlot_Assessor_Account.Address": "5 BUTTE RD",
                                          "Taxlot_Assessor_Account.City": "BEND"})]}
        return {"features": []}

    assert (await om_taxlot.site_address("1712290000100", "", get=get))[1] == "Lane"
    assert (await om_taxlot.site_address("1712290000100", "Bend, Oregon", get=get))[1] == "Deschutes"


def _metro_and_josephine(rno):
    async def get(url, params):
        if "portlandmaps" in url and f"PROPERTYID='{rno}'" in params["where"]:
            return {"features": [_feat(SITEADDR="8838 N DANA AVE", SITECITY="PORTLAND", SITEZIP="97203")]}
        if "josephine" in url and f"ACCOUNT='{rno}'" in params["where"]:
            return {"features": [_feat(SITUS="1995 NE 6TH ST", SITUS_CITY="GRANTS PASS", SITUS_ZIP="97526")]}
        return {"features": []}
    return get


@pytest.mark.asyncio
async def test_a_multnomah_r_number_josephine_also_knows_still_answers_multnomah():
    # Portland-area OMs are most of the volume: with no hint, the services the
    # lookup always had keep their answer.
    get = _metro_and_josephine("R307611")
    got = await om_taxlot.site_address("R307611", "", get=get)
    assert got[0] == "8838 N DANA AVE, PORTLAND, OR 97203"
    assert "Multnomah" in got[1]


@pytest.mark.asyncio
async def test_a_zip_or_county_the_om_prints_picks_the_new_county():
    get = _metro_and_josephine("R307611")
    assert await om_taxlot.site_address("R307611", "NE 6th Street | OR 97526", get=get) == (
        "1995 NE 6TH ST, GRANTS PASS, OR 97526", "Josephine")
    assert await om_taxlot.site_address("R307611", "24 units, Josephine County", get=get) == (
        "1995 NE 6TH ST, GRANTS PASS, OR 97526", "Josephine")
    # "Washington" alone is a street, not a county.
    got = await om_taxlot.site_address("R307611", "Washington Blvd", get=get)
    assert "Multnomah" in got[1]
