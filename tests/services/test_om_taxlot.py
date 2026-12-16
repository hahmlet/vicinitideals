"""A site address from the OM's tax lot number (FOLLOWUPS 268, Steph 12-14)."""

from __future__ import annotations

import pytest

from app.services import om_taxlot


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
    assert len(calls) == 4  # every county service asked at once


@pytest.mark.asyncio
async def test_marion_situs_and_unknown_numbers():
    get, _calls = _fake({("marion", "051W08CD00400"): {"features": [
        _feat(SITUS="1570 JAMES ST", SITUSCSZ="WOODBURN, OR, 97071")]}})
    assert await om_taxlot.site_address("051W08CD00400", get=get) == (
        "1570 JAMES ST, WOODBURN, OR, 97071", "Marion")
    assert await om_taxlot.site_address("99X99", get=get) is None
    assert await om_taxlot.site_address("'; drop--", get=get) is None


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
