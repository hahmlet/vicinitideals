"""What a lot's page says of a strip of land before the street, and of a lane
measured on an aerial photo (FOLLOWUPS 599): neither is in the stored row."""

from __future__ import annotations

import html
import re
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flats import FlatsLot, FlatsLotResult
from app.services import flats_lot_words
from tests.api.test_ui_flats_lots import _box, _login, _seed, _snapshot

pytestmark = pytest.mark.integration


async def _page(
    client: AsyncClient, session: AsyncSession, tlid: str, x: float, y: float, flags: list[dict[str, Any]], **checks: Any
) -> str:
    """The flags and the plan caption of one lot's page, as a reader sees them:
    the words and the hover notes, no markup."""
    await _login(client, session)
    snap = await _snapshot(session)
    run = await _seed(session, snapshot=snap)
    design = run.design_keys[0]
    lot = FlatsLot(
        tlid=tlid, county="multnomah", jurisdiction="or/multnomah/portland", zone_raw="R7", zone="R7",
        site_address="1 TEST ST", area_sqft=10_000, geom=_box(x, y, 80, 120),
        centroid="SRID=4326;POINT(-122.53 45.47)", condo_verdict="land", facts={"source": "quadfit"},
        first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=snap.id,
    )
    session.add(lot)
    await session.flush()
    session.add(
        FlatsLotResult(
            run_id=run.id, lot_id=lot.id, design_key=design, tier="unknown",
            checks={"verdict": "unknown", "if_signed": "yellow", "colour": "yellow", "fits": True, "binds": [], "flags": flags, **checks},
        )
    )
    await session.commit()
    got = await client.get(f"/flats/lots/multnomah/{tlid.replace(' ', '%20')}")
    assert got.status_code == 200
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", got.text.split('id="lot-verdict"', 1)[-1], flags=re.S)
    hover = " ".join(re.findall(r'title="([^"]*)"', body))
    return html.unescape(" ".join((re.sub(r"<[^>]+>", " ", body) + " " + hover).split()))


async def test_a_narrow_lane_gives_its_own_width_and_that_a_photo_measured_it(client: AsyncClient, session: AsyncSession):
    """1S2E15DD  -01700, 30 ft off SE Carlton St's mapped line (18 ft of paving)."""
    said = await _page(
        client, session, "1S2E15DD  -01700", 7_679_300, 666_600, [{"code": "FIRE-NARROW-STREET", "source": "unmeasured"}]
    )

    assert "the lane beside this lot (SE Carlton St) is about 18 ft wide, measured on an aerial photo, and a fire truck needs 20 ft" in said
    assert "our ruling of 28 Dec 2026" in said
    assert "recorded" not in said.split("Open questions", 1)[1].split("Rests on", 1)[0]
    assert "private" not in said.lower()


async def test_a_dead_end_is_said_where_it_is_the_cause(client: AsyncClient, session: AsyncSession):
    said = await _page(client, session, "1S2E15DD  -02000", 7_679_300, 666_600, [{"code": "FIRE-DEAD-END"}])

    assert "the lane beside this lot (SE Carlton St) ends with nowhere seen on an aerial photo for a fire truck to turn around" in said
    assert "private" not in said.lower()


async def test_a_narrow_street_nobody_measured_on_a_photo_says_no_width(client: AsyncClient, session: AsyncSession):
    said = await _page(client, session, "1S2E15DD  -09999", 7_670_000, 660_000, [{"code": "FIRE-NARROW-STREET"}])

    assert "Narrow street: the fire truck reaches the lot only along a street too narrow" in said
    assert "the lane beside this lot" not in said


async def test_a_lot_read_both_ways_for_a_strip_says_so_and_how_cars_get_in(client: AsyncClient, session: AsyncSession):
    """1S2E15BD  -00400: YELLOW with no word of the strip, and a plan that
    showed parking with no driveway to it."""
    ring = [[7_650_010, 680_010], [7_650_035, 680_010], [7_650_035, 680_090], [7_650_010, 680_090]]
    court = [[7_650_040, 680_020], [7_650_076, 680_020], [7_650_076, 680_060], [7_650_040, 680_060]]
    said = await _page(
        client, session, "1S2E15BD  -00400", 7_650_000, 680_000, [{"code": "EDGE-SAG"}],
        fit={"side_street": True, "best_depth_ft": None, "across_ft": None, "angle_deg": None}, drawing={"fits": True, "building": ring, "court": court, "lane": None},
    )

    assert "A narrow strip of land someone else owns lies between this lot and a street" in said
    assert "not settled" in said and "may be what holds it at yellow" in said
    assert "Cars come in to the parking from the side street; that way in is not drawn." in said


async def test_a_lot_whose_row_says_it_already_is_not_told_twice(client: AsyncClient, session: AsyncSession):
    said = await _page(client, session, "1S2E15AC  -10200", 7_650_000, 680_000, [{"code": "LOT-READING-UNSETTLED"}])

    assert "A narrow strip of land someone else owns" not in said


def test_only_lots_read_both_ways_are_named() -> None:
    assert flats_lot_words.behind_strip("1S2E15BD  -00400")
    assert not flats_lot_words.behind_strip("1S2E15DD  -01700")
    # Marked, with no second reading made: another flag says that.
    assert not flats_lot_words.behind_strip("12E26DA07500")


def test_a_green_or_red_lot_says_nothing_of_the_strip() -> None:
    for colour in ("green", "red"):
        card: dict[str, Any] = {"colour": colour, "flags": [], "binds": []}
        flats_lot_words.say_strip(card)
        assert card["flags"] == []
