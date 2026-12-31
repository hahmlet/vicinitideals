"""New homes on a lot (FOLLOWUPS 635): the lot page says what the city's permits
show, the lot is not vacant once they are going up, the Lots page can leave such
lots out, and no colour moves (ruling 2026-10-14-existing-buildings-stay-green)."""

from __future__ import annotations

import csv
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flats import FlatsLotNewHomes
from flats.ingest import new_homes as nh
from scripts import flats_new_home_permits as job
from tests.api.test_ui_flats_lots import _login, _seed
from tests.api.test_ui_flats_price import A, B, C, _rows
from tests.api.test_ui_flats_vacant import _lot, _table, _vacant

pytestmark = pytest.mark.asyncio

COUNTY = {A: "multnomah", B: "multnomah", C: "clackamas"}


def _permit(**over) -> nh.Permit:
    base = nh.Permit(
        city="Portland", permit="2024-000001", kind="homes", stage="built", homes=1, applied="2024-08-01",
        issued="2025-02-01", finished="2026-09-10", map_lot=A, address="", x=None, y=None, on_building=False,
        type="Townhouse (3 or more units)", status="Final",
    )
    return replace(base, **over)


async def _homes(session: AsyncSession, run, tlid: str, *permits: nh.Permit) -> None:
    said = nh.summarise(permits)
    session.add(FlatsLotNewHomes(
        lot_id=(await _lot(session, tlid)).id, snapshot_id=run.snapshot_id, stage=said.stage, kind=said.kind,
        homes=said.homes, stage_on=date.fromisoformat(said.on), parts=said.parts, source=job.SOURCE,
        as_of=date(2026, 12, 30),
    ))
    await session.commit()


async def _kept(client: AsyncClient, **params) -> set[str]:
    return set(_rows(_table((await client.get("/flats/lots", params=params)).text)))


async def test_the_lot_page_says_what_was_built_and_the_colour_stays(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    before = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    assert before["new_homes"] is None
    assert 'id="lot-new-homes"' not in (await client.get(f"/flats/lots/multnomah/{A}")).text
    await _homes(session, run, A, *(_permit(permit=f"2024-{i:06d}") for i in range(31)))

    page = (await client.get(f"/flats/lots/multnomah/{A}")).text
    block = page.split('id="lot-new-homes"', 1)[1].split('id="lot-verdict"', 1)[0]
    assert "NEW HOMES BUILT" in block
    assert "Portland&#39;s records show 31 new homes finished here in September 2026." in block
    assert "The price, the photos and the building map on this page may be older than that." in block
    assert "2024-000000" in block and "and 28 more" in block and "copied 2026-12-30" in block

    after = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    assert (after["new_homes"]["stage"], after["new_homes"]["homes"]) == ("built", 31)
    for key in ("colour", "verdict", "designs", "price"):
        assert after[key] == before[key]


async def test_a_lot_being_built_on_is_not_vacant_and_one_applied_for_still_is(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    run = await _seed(session)
    for tlid in (A, B):
        await _vacant(session, run, tlid)
    await _vacant(session, run, C, None)
    assert await _kept(client, occupancy="vacant") == {A, B}
    await _homes(session, run, A, _permit(stage="going_up", finished=""))
    await _homes(session, run, B, _permit(stage="applied", status="Under Review"))
    await _homes(session, run, C, _permit(kind="other", homes=None))

    assert await _kept(client, occupancy="vacant") == {B}
    assert await _kept(client, occupancy="vacant_unconfirmed") == set()
    assert await _kept(client, occupancy="not_vacant") == {A, C}
    said = {t: (await client.get(f"/api/flats/lot/{COUNTY[t]}/{t}")).json()["occupancy"] for t in (A, B, C)}
    assert [said[t]["label"] for t in (A, B, C)] == ["not_vacant", "vacant", "not_vacant"]
    assert said[A]["vacancy"]["reason_words"] == "a permit for new homes was issued here"
    assert said[C]["vacancy"]["reason_words"] == "a permit for a new building was issued here"
    assert "Not vacant after all" in (await client.get(f"/flats/lots/multnomah/{A}")).text.split('id="lot-occupancy"')[1]
    rows = _table((await client.get("/flats/lots")).text)
    row = rows.split("2833 SE 71ST AVE", 1)[1].split("</tr>", 1)[0]
    assert "new homes going up" in row and "lot-vacancy" not in row


async def test_the_filter_leaves_them_out_and_the_buttons_keep_it(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    assert await _kept(client, newhomes="without") == {A, B, C} and await _kept(client, newhomes="only") == set()
    await _homes(session, run, A, _permit())
    await _homes(session, run, B, _permit(stage="applied", status="Under Review"))

    assert await _kept(client) == {A, B, C}
    assert await _kept(client, newhomes="without") == {C}
    assert await _kept(client, newhomes="not_started") == {B, C}
    assert await _kept(client, newhomes="only") == {A, B}
    assert await _kept(client, newhomes="nonsense") == {A, B, C}
    page = (await client.get("/flats/lots", params={"newhomes": "without"})).text
    assert "&amp;newhomes=without" in page or "&newhomes=without" in page
    assert '<option value="without" selected>' in page
    assert await _kept(client, newhomes="without", design="pod56x36@2") == {C}


async def test_the_load_finds_each_permit_s_lot_and_can_be_run_again(
    tmp_path: Path, session: AsyncSession, _test_db_url: str
):
    run = await _seed(session)
    lot = {t: await _lot(session, t) for t in (A, B, C)}
    job.write_copy(tmp_path / "permits_2026-12-30.csv.gz", [
        _permit(permit="1"),  # by its number
        _permit(permit="2", map_lot="1N1E29DD  -99999", x=7_640_010.0, y=690_010.0, stage="applied"),  # by its place
        _permit(permit="3", map_lot="", address="10722 SE 32nd Avenue"),  # by its address
        _permit(permit="4", map_lot="9N9E99AA  -00001"),  # not on our map
        _permit(permit="5"),  # read as standing on B
    ])
    with (tmp_path / job.READS_FILE).open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([["permit", "verdict", "to_county", "to_tlid", "why"],
                                  ["5", "wrong_lot", "multnomah", B, "next door"]])

    dry = await job.load(_test_db_url, snapshot_id=run.snapshot_id, data_dir=tmp_path, dry_run=True)
    assert dry["lots"] == 3 and "written" not in dry
    assert (await session.execute(select(FlatsLotNewHomes))).first() is None
    await session.commit()
    for removed in (0, 3):
        report = await job.load(_test_db_url, snapshot_id=run.snapshot_id, data_dir=tmp_path)
        assert (report["written"], report["removed"], report["matched_by"]["no lot"]) == (3, removed, 1)
    rows = {r.lot_id: r for r in (await session.execute(select(FlatsLotNewHomes))).scalars()}
    assert {k: [n for p in rows[v.id].parts for n in p["permits"]] for k, v in lot.items()} == {
        A: ["1"], B: ["5", "2"], C: ["3"],
    }
    assert (rows[lot[B].id].stage, rows[lot[B].id].as_of) == ("built", date(2026, 12, 30))
