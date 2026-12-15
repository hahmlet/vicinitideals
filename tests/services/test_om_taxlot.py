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
    assert len(calls) == 3  # every county service asked at once


@pytest.mark.asyncio
async def test_marion_situs_and_unknown_numbers():
    get, _calls = _fake({("marion", "051W08CD00400"): {"features": [
        _feat(SITUS="1570 JAMES ST", SITUSCSZ="WOODBURN, OR, 97071")]}})
    assert await om_taxlot.site_address("051W08CD00400", get=get) == (
        "1570 JAMES ST, WOODBURN, OR, 97071", "Marion")
    assert await om_taxlot.site_address("99X99", get=get) is None
    assert await om_taxlot.site_address("'; drop--", get=get) is None
