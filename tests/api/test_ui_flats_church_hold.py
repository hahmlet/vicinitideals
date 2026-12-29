"""Church land and the on-hold marker (FOLLOWUPS 293, Steph 2026-12-18).

Church land is a tag read off OpenStreetMap; "on hold: wants a multi-building
plan" marks an acre or more whose current use is ``larger`` and that is not
church land. Both are filters and markers on the Lots page, the lot page and
the JSON report, and neither moves a colour or a count. With no church reading
for the copy, no lot is tagged and none is on hold."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flats import FlatsLot, FlatsLotChurch, FlatsLotOccupancy, FlatsLotPrice, FlatsLotResult
from flats.ingest.church import CHURCH, COLUMNS
from flats.ingest.sleep import HOLD_WORDS
from scripts.flats_lot_church import load
from tests.api.test_ui_flats_lots import _login, _seed

pytestmark = pytest.mark.asyncio

A = "1S2E08BA  -09500"  # 2833 SE 71ST AVE
B = "1N1E29DD  -05600"  # 4110 NE 12TH AVE


async def _lot(session: AsyncSession, tlid: str) -> FlatsLot:
    return (await session.execute(select(FlatsLot).where(FlatsLot.tlid == tlid))).scalar_one()


async def _big(session: AsyncSession, tlid: str, area: float) -> None:
    await session.execute(update(FlatsLot).where(FlatsLot.tlid == tlid).values(area_sqft=area))
    # The loader stores the size beside the price too, and the filter reads it there.
    lot = await _lot(session, tlid)
    session.add(FlatsLotPrice(lot_id=lot.id, snapshot_id=lot.snapshot_id, area_sqft=area))
    await session.commit()


async def _label(session: AsyncSession, run, tlid: str, label: str) -> None:
    lot = await _lot(session, tlid)
    session.add(FlatsLotOccupancy(lot_id=lot.id, snapshot_id=run.snapshot_id, label=label, building_count=3,
                                  main_count=3, source="test footprints"))
    await session.commit()


async def _church(session: AsyncSession, run, tlid: str, how: str = "point", share: float | None = None) -> None:
    lot = await _lot(session, tlid)
    session.add(FlatsLotChurch(lot_id=lot.id, snapshot_id=run.snapshot_id, how=how, share=share,
                               source="osm:node/42", name="St Test Parish", religion="christian"))
    await session.commit()


def _table(html: str) -> str:
    return html.split('id="lot-table"', 1)[1]


def _row(html: str, address: str) -> str:
    return _table(html).split(address, 1)[1].split("</tr>", 1)[0]


async def _colours(session: AsyncSession) -> list[tuple]:
    return sorted((r.lot_id, r.design_key, r.tier, json.dumps(r.checks, sort_keys=True))
                  for r in (await session.execute(select(FlatsLotResult))).scalars())


async def test_a_big_larger_lot_is_on_hold_and_keeps_its_colour(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    before = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    colours = await _colours(session)
    await _big(session, A, 43_560)
    await _label(session, run, A, "larger")
    await _church(session, run, B)  # the copy's church land was read

    report = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    page = await client.get(f"/flats/lots/multnomah/{A.replace(' ', '%20')}")

    assert report["on_hold"]["words"] == HOLD_WORDS
    assert report["on_hold"]["never_a_colour"] is True
    assert report["church"] is None
    for key in ("colour", "verdict", "designs", "colour_words", "verdict_words"):
        assert report[key] == before[key], key
    assert colours == await _colours(session)
    assert page.status_code == 200
    marker = page.text.split('id="lot-on-hold"', 1)[1].split("</div>", 1)[0]
    assert HOLD_WORDS in marker
    assert "quarterly sweep" in marker


async def test_hold_edges_one_square_foot_short_and_other_labels(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _big(session, A, 43_559)
    await _label(session, run, A, "larger")
    await _big(session, B, 90_000)
    await _label(session, run, B, "house")
    await _church(session, run, await _seed_third(session))

    for tlid in (A, B):
        report = (await client.get(f"/api/flats/lot/multnomah/{tlid}")).json()
        assert report["on_hold"] is None, tlid
    page = await client.get(f"/flats/lots/multnomah/{A.replace(' ', '%20')}")
    assert 'id="lot-on-hold"' not in page.text


async def _seed_third(session: AsyncSession) -> str:
    """The seed's third lot (the Clackamas one), the copy's church."""
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.site_address == "10722 SE 32ND AVE"))).scalar_one()
    return lot.tlid


async def test_church_land_never_goes_on_hold_and_is_tagged(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _big(session, A, 120_000)
    await _label(session, run, A, "larger")
    await _church(session, run, A, how="share", share=0.62)

    report = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    page = await client.get(f"/flats/lots/multnomah/{A.replace(' ', '%20')}")

    assert report["on_hold"] is None
    assert report["church"]["how"] == "share"
    assert report["church"]["share_pct"] == 62.0
    assert report["church"]["never_a_colour"] is True
    tag = page.text.split('id="lot-church"', 1)[1].split("</div>", 1)[0]
    assert "CHURCH LAND" in tag and "St Test Parish" in tag and "62.0% of the lot" in tag
    assert 'id="lot-on-hold"' not in page.text


async def test_no_church_reading_puts_nothing_on_hold(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _big(session, A, 43_560)
    await _label(session, run, A, "larger")

    report = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    held = await client.get("/flats/lots", params={"hold": "1"})

    assert report["on_hold"] is None and report["church"] is None
    assert 'id="church-not-read"' in held.text
    assert "2833 SE 71ST AVE" not in held.text.split('id="lot-counts"', 1)[1]


async def test_the_lots_page_filters_and_marks_both(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _big(session, A, 50_000)
    await _label(session, run, A, "larger")
    await _church(session, run, B)

    everything = await client.get("/flats/lots")
    held = await client.get("/flats/lots", params={"hold": "1"})
    church = await client.get("/flats/lots", params={"church": "1"})

    assert 'id="hold-filter"' in everything.text and 'id="church-filter"' in everything.text
    assert "lot-on-hold" in _row(everything.text, "2833 SE 71ST AVE")
    assert "lot-church" not in _row(everything.text, "2833 SE 71ST AVE")
    assert "lot-church" in _row(everything.text, "4110 NE 12TH AVE")
    assert "lot-on-hold" not in _row(everything.text, "4110 NE 12TH AVE")
    assert "2833 SE 71ST AVE" in _table(held.text)
    assert "4110 NE 12TH AVE" not in _table(held.text)
    assert "10722 SE 32ND AVE" not in _table(held.text)
    assert "4110 NE 12TH AVE" in _table(church.text)
    assert "2833 SE 71ST AVE" not in _table(church.text)
    assert 'name="hold" id="hold-filter" value="1" checked' in held.text
    # Paging keeps the filter.
    assert "&amp;hold=1" in held.text or "&hold=1" in held.text


async def test_the_church_reading_loads_onto_its_copy_s_lots(
    tmp_path: Path, client: AsyncClient, session: AsyncSession, _test_db_url: str
):
    run = await _seed(session)
    frame = pd.DataFrame(
        [
            # The reading strips the padded TLID; the loader matches it anyway.
            {"county": "multnomah", "TLID": A.rstrip(), "how": "share", "share": 0.71, "source": "osm:way/7",
             "name": "Grace Chapel", "religion": "christian"},
            {"county": "multnomah", "TLID": B, "how": "point", "share": None, "source": "osm:node/9",
             "name": None, "religion": None},
            {"county": "multnomah", "TLID": "NOT IN THE COPY", "how": "outline", "share": None,
             "source": "osm:way/8", "name": "Elsewhere", "religion": None},
        ],
        columns=list(COLUMNS),
    )
    frame.to_parquet(tmp_path / CHURCH, index=False)

    report = await load(tmp_path, _test_db_url, snapshot_id=run.snapshot_id)
    rows = {(r.how, r.name) for r in (await session.execute(select(FlatsLotChurch))).scalars()}
    again = await load(tmp_path, _test_db_url, snapshot_id=run.snapshot_id)
    dry = await load(tmp_path, _test_db_url, snapshot_id=run.snapshot_id, dry_run=True)

    assert report["written"] == 2 and report["file_rows_without_a_lot"] == 1
    assert report["by_how"] == {"point": 1, "share": 1}
    assert rows == {("share", "Grace Chapel"), ("point", None)}
    assert again["removed"] == 2 and again["written"] == 2
    assert dry["dry_run"] is True
    session.expire_all()
    assert len(list((await session.execute(select(FlatsLotChurch))).scalars())) == 2
