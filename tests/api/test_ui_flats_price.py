"""Price per home on the Lots page and the lot page (FOLLOWUPS 66 and 561).

Held here: the stored price columns (``flats.lot_prices``) are filled from a
lot's facts and its zone's density limits; the SQL form of the arithmetic
(which the filter and the sort run over the whole county copy, on those stored
columns) answers exactly what the Python form (which labels each row) answers;
the price is over the homes shown to fit, and is the highest figure held (620); what the lot's size might hold is a
second number beside it that no filter or sort reads; the county's newest figure counts every
account on the lot, and where the figures held are only part of the price the lot says "price
unknown" and the filter leaves it out (636); the colour never moves; and a query that runs past its clock gives a "too slow" page, not
a hang.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import literal, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import ui_flats
from app.models.flats import (
    FlatsCountyAccount,
    FlatsLot,
    FlatsLotBest,
    FlatsLotHomes,
    FlatsLotMark,
    FlatsLotNewHomes,
    FlatsLotOccupancy,
    FlatsLotPrice,
    FlatsLotResult,
    FlatsLotVacant,
)
from app.services import flats_price
from flats.ingest import building_across, lot_prices
from flats.score import price as price_calc
from tests.api.test_ui_flats_lot_best_table import _fill
from tests.api.test_ui_flats_lots import _login, _seed, _today
from tests.conftest import seed_org

pytestmark = pytest.mark.asyncio

A = "1S2E08BA  -09500"  # Portland R5, 13,973 sf, green (min colour across designs)
B = "1N1E29DD  -05600"  # Portland R2.5, 5,000 sf, yellow
C = "11E25AB  -00300"  # Milwaukie R-7, 7,200 sf, unknown


async def _price(
    session: AsyncSession, tlid: str, assessor: dict | None, *, net_area_sqft: int | None = None
) -> None:
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == tlid))).scalar_one()
    facts = dict(lot.facts or {})
    if assessor is None:
        facts.pop("assessor", None)
    else:
        facts["assessor"] = assessor
    if net_area_sqft is None:
        facts.pop("net_area_sqft", None)
    else:
        facts["net_area_sqft"] = net_area_sqft
    lot.facts = facts
    await session.commit()


async def _refresh(session: AsyncSession, caps: dict | None = None) -> int:
    """Fill ``flats.lot_prices`` the way the loader does, on the test's own transaction."""
    snapshots = (await session.execute(select(FlatsLot.snapshot_id).distinct())).scalars().all()
    connection = await session.connection()
    raw = (await connection.get_raw_connection()).driver_connection
    written = 0
    for snapshot_id in snapshots:
        written += await lot_prices.refresh(
            raw, snapshot_id, lot_prices.current_caps() if caps is None else caps
        )
    return written


async def _priced(session: AsyncSession) -> None:
    await _price(session, A, {"total_value": 600_000, "sale_price": 250_000, "sale_date": "20190305"})
    await _price(session, B, {"total_value": 100_000})
    await _price(session, C, None)
    await _refresh(session)
    await session.commit()


def _rows(page_text: str) -> list[str]:
    return [t for t in (A, B, C) if t in page_text]


async def test_the_lots_page_shows_a_price_per_home_for_every_lot(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    await _priced(session)

    page = await client.get("/flats/lots")

    assert "Price per home" in page.text
    cells = page.text.split("ppu-cell")
    assert len(cells) == 4
    cell = {t: page.text.split(t, 1)[1].split("ppu-cell", 1)[1].split("</td>", 1)[0] for t in (A, B)}
    # A, green: one building of four, though its size could hold more: $600,000 / 4.
    assert "$150,000" in cell[A] and "best estimate, over the 4 homes shown to fit" in cell[A]
    # B, yellow: $100,000 / 4, and only if the building works there.
    assert "$25,000" in cell[B] and "if 4 homes work here" in cell[B]
    # C: no county value -> says so, never a zero.
    assert "price unknown" in page.text and "likely higher" not in page.text and "nothing on file" in page.text


async def test_the_lots_page_names_the_price_source_and_shows_the_last_sale(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    await _price(session, A, {"total_value": 600_000, "sale_price": 250_000, "sale_date": "20190305"})
    await _price(session, B, {"total_value": 100_000, "sale_price": 1, "sale_date": "199212"})
    await _price(session, C, {"sale_price": 90_000, "sale_date": "202311"})
    await _refresh(session)
    await session.commit()

    page = await client.get("/flats/lots")
    rows = {t: page.text.split(t, 1)[1].split("</tr>", 1)[0] for t in (A, B, C)}

    assert 'value="100000"' in page.text.split('id="ppu-max"', 1)[1][:60]
    assert "County real market value" in rows[A].split("ppu-source", 1)[1].split("</div>", 1)[0]
    sale = {t: r.split("sale-cell", 1)[1].split("</td>", 1)[0] for t, r in rows.items()}
    assert "$250,000" in sale[A] and "2019-03" in sale[A]
    # A $1 transfer is not a price.
    assert "$" not in sale[B] and "1992" not in sale[B]
    # A sale more than two years before the county copy never fills in the price per home.
    assert "$90,000" in sale[C] and "2023-11" in sale[C]
    assert "price unknown" in rows[C] and "ppu-source" not in rows[C]
    # It is a dated note beside the price instead (FOLLOWUPS 636).
    assert "sold for more in 2023: $22,500 a home" in rows[C] and "ppu-older-sale" not in rows[A] + rows[B]


async def test_the_filter_keeps_only_lots_known_to_be_cheap_and_never_changes_a_colour(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    await _priced(session)

    everything = await client.get("/flats/lots")
    filtered = await client.get("/flats/lots?ppu=1&ppu_max=30000")

    assert set(_rows(everything.text)) == {A, B, C}
    # A ($150,000 a home) is out, and so is C, whose price nobody knows; B ($25,000) stays.
    assert set(_rows(filtered.text)) == {B}
    # Raising the ceiling brings A back, at $150,000 and not at the $75,000 its size once gave.
    assert set(_rows((await client.get("/flats/lots?ppu=1&ppu_max=80000")).text)) == {B}
    assert set(_rows((await client.get("/flats/lots?ppu=1&ppu_max=150000")).text)) == {A, B}
    # The colour of a lot that stays is what it was without the filter.
    assert 'id="ppu-on"' in filtered.text
    assert "checked" in filtered.text.split('id="ppu-on"', 1)[1][:80]


async def test_the_price_is_over_the_homes_shown_to_fit_however_big_the_lot_is(
    client: AsyncClient, session: AsyncSession
):
    """FOLLOWUPS 561: the main price, its filter and its sort never use the lot's
    size, and an old link that sets the old pod size changes nothing."""
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == A))).scalar_one()
    lot.area_sqft = 90_000
    await _refresh(session)
    await session.commit()

    for url in ("/flats/lots", "/flats/lots?pod=2500&road=0"):
        row = (await client.get(url)).text.split(A, 1)[1].split("</tr>", 1)[0]
        assert "$150,000" in row and "best estimate, over the 4 homes shown to fit" in row
    kept = await client.get("/flats/lots?ppu=1&ppu_max=149999")
    assert set(_rows(kept.text)) == {B}

    text = (await client.get("/flats/lots?sort=ppu")).text
    assert text.index(B) < text.index(A) < text.index(C)  # $25,000, $150,000, then the unknown price last


async def test_the_theoretical_maximum_is_shown_beside_the_price_and_never_filters(
    client: AsyncClient, session: AsyncSession
):
    """Steph 2026-12-27, FOLLOWUPS 561: 3701 SE Van Water St's numbers."""
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == A))).scalar_one()

    async def shown(zone: str, area: float) -> tuple[str, str, dict]:
        lot.zone, lot.area_sqft = zone, area
        lot.facts = {**lot.facts, "assessor": {"total_value": 514_189}}
        await session.commit()
        await _refresh(session)
        await session.commit()
        row = (await client.get("/flats/lots")).text.split(A, 1)[1].split("</tr>", 1)[0]
        page = (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text
        report = (await client.get("/api/flats/lot/multnomah/1S2E08BA%20%20-09500")).json()
        return row, page.split('id="lot-price"', 1)[1].split("lot-price-how", 1)[0], report["price"]

    row, page, price = await shown("R7", 15_195)
    assert "$128,547" in row and "$64,274" in row and row.index("$128,547") < row.index("$64,274")
    assert "$128,547" in page and "$64,274" in page
    for text_ in (row, page):
        assert "best estimate, over the 4 homes shown to fit" in text_
        assert "heoretical maximum" in text_ and "could hold 8 homes if the land is divided, not checked" in text_
    assert round(price["per_home"]) == 128_547 and price["homes"] == 4
    assert round(price["maximum"]["per_home"]) == 64_274 and price["maximum"]["homes"] == 8
    # The filter reads the best estimate: a ceiling between the two leaves the lot out.
    assert A not in (await client.get("/flats/lots?ppu=1&ppu_max=100000")).text
    assert A in (await client.get("/flats/lots?ppu=1&ppu_max=130000")).text

    row, page, price = await shown("R7", 13_000)  # too small for two lots of 7,000
    assert "heoretical maximum" not in row + page and price["maximum"] is None
    row, page, _ = await shown("RM2", 15_195)
    assert "floor area limit only, not checked" in row and "buildings may cover was left out" in page
    row, page, _ = await shown("EX", 15_195)  # allowed homes, but no one-lot limit read
    assert "Zoning limit not read" in row and "Zoning limit not read" in page


async def test_a_tree_mark_turns_the_words_yellow_with_the_lot(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == A))).scalar_one()
    user = (await seed_org(session))[1]
    session.add(FlatsLotMark(lot_id=lot.id, kind="trees", note="Big oak", created_by=user.id))
    await session.commit()

    row = (await client.get("/flats/lots")).text.split(A, 1)[1].split("</tr>", 1)[0]
    page = (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text
    for shown in (row, page.split('id="lot-price"', 1)[1]):
        assert "if 4 homes work here" in shown and "shown to fit" not in shown


async def test_a_red_lot_is_priced_for_comparison_only(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == A))).scalar_one()
    for result in (await session.execute(select(FlatsLotResult).where(FlatsLotResult.lot_id == lot.id))).scalars():
        result.tier = "red"
        result.checks = {**result.checks, "verdict": "red", "if_signed": "red"}
    await session.commit()

    async def block() -> str:
        page = (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text
        return page.split('id="lot-price"', 1)[1].split("lot-price-how", 1)[0]

    assert "$150,000" in await block() and "heoretical maximum" not in await block()
    assert "for comparison only: 4 homes do not work here today" in await block()
    lot.area_sqft = 3_000
    await session.commit()
    assert "fewer than 4 homes" in await block() and "$" not in await block()


async def test_the_lot_page_shows_the_label_its_source_and_as_of_and_the_last_sale(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    await _priced(session)

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    body = page.text.split('id="lot-price"', 1)[1].split("lot-verdict", 1)[0]

    assert "$150,000" in body
    assert "best estimate, over the 4 homes shown to fit" in body
    assert "Only one building has been tried here" in body
    assert "County real market value" in body
    assert "RLIS 2026_08 release" in body
    assert "$250,000" in body and "2019-03-05" in body and "not used" in body

    none = await client.get("/flats/lots/clackamas/11E25AB%20%20-00300")
    assert "No county value on file" in none.text


async def test_the_stored_row_carries_the_price_its_source_as_of_area_and_the_zone_caps(session: AsyncSession):
    await _seed(session)
    await _price(session, A, {"total_value": 600_000}, net_area_sqft=8_000)
    await _price(session, B, {"total_value": "not a number"})
    await _price(session, C, None)
    caps = {
        ("or/multnomah/portland", "R5"): price_calc.ZoneCap(
            du_per_acre=Decimal(10),
            unit_lot_sqft=Decimal(3000),
            max_units=Decimal(8),
            density_on_net_area=True,
        )
    }

    written = await _refresh(session, caps)

    rows = {
        lot.tlid: row
        for row, lot in (
            await session.execute(select(FlatsLotPrice, FlatsLot).join(FlatsLot, FlatsLot.id == FlatsLotPrice.lot_id))
        ).all()
    }
    assert written == len(rows) == len((await session.execute(select(FlatsLot.id))).all())
    a = rows[A]
    assert a.amount == Decimal("600000.00") and a.source == "County real market value"
    assert "county copy of" in a.as_of and a.area_sqft == Decimal("13973.00")
    assert (a.cap_du_per_acre, a.cap_unit_lot_sqft, a.cap_max_units) == (
        Decimal("10.00"),
        Decimal("3000.00"),
        Decimal("8.00"),
    )
    assert a.cap_du_per_acre_net is True and a.net_area_sqft == Decimal("8000.00")
    # A value that is not a number, and a lot with no roll at all, are "no price" -- never a zero.
    assert rows[B].amount is None and rows[B].source is None and rows[B].as_of is None
    assert rows[C].amount is None
    # A zone that states no limit has no cap.
    assert rows[B].cap_du_per_acre is None and rows[B].cap_unit_lot_sqft is None
    assert rows[B].cap_max_units is None and rows[B].cap_du_per_acre_net is False
    # Running it again is an update, not a second row.
    assert await _refresh(session, caps) == written
    assert len((await session.execute(select(FlatsLotPrice))).all()) == written
    await session.rollback()


async def test_a_lot_with_no_stored_price_row_reads_as_no_price_and_is_kept_by_the_filter(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    await session.execute(text("DELETE FROM flats.lot_prices"))
    await session.commit()

    page = await client.get("/flats/lots?ppu=1&ppu_max=1&sort=ppu")

    # Nothing is priced, so a ceiling of $1 hides no green or yellow lot.
    assert page.status_code == 200
    assert A in page.text and B in page.text


async def test_the_page_limits_are_set_for_the_request_and_a_timeout_gives_a_too_slow_page(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    await _login(client, session)
    await _seed(session)
    await ui_flats._lots_limits(session)
    assert (await session.execute(text("SHOW statement_timeout"))).scalar_one() == "25s"
    assert (await session.execute(text("SHOW work_mem"))).scalar_one() == "128MB"
    # Run 101 (2026-10-31): a spilling hash aggregate timed the green list out.
    assert (await session.execute(text("SHOW enable_hashagg"))).scalar_one() == "off"
    assert (await session.execute(text("SHOW jit"))).scalar_one() == "off"
    await session.rollback()

    class Cancelled(Exception):
        sqlstate = "57014"

    async def too_slow(*args, **kwargs):
        raise DBAPIError("select 1", {}, Cancelled("canceling statement due to statement timeout"))

    monkeypatch.setattr(ui_flats, "_lot_counts", too_slow)
    page = await client.get("/flats/lots?ppu=1")

    assert page.status_code == 200
    assert "took too long" in page.text

    other = DBAPIError("select 1", {}, Exception("deadlock detected"))
    assert not ui_flats._timed_out(other)


async def test_sql_and_python_agree_on_homes_and_price_on_edge_lots(session: AsyncSession):
    """The filter runs the SQL form over stored columns; labels use Python.
    Edge areas include the smallest priced lot, a sliver, a missing area, every
    kind of zone limit either side of four homes, and every colour class."""
    await _seed(session)
    portland = "or/multnomah/portland"
    cap_sets = [
        {},
        {(portland, "R5"): price_calc.ZoneCap(du_per_acre=Decimal(10)),
         (portland, "R2.5"): price_calc.ZoneCap(unit_lot_sqft=Decimal(2500))},
        {(portland, "R5"): price_calc.ZoneCap(max_units=Decimal(3)),
         (portland, "R2.5"): price_calc.ZoneCap(du_per_acre=Decimal(10), density_on_net_area=True)},
        {(portland, "R5"): price_calc.ZoneCap(max_units=Decimal(4), unit_lot_sqft=Decimal(1000)),
         (portland, "R2.5"): price_calc.ZoneCap(du_per_acre=Decimal(20), max_units=Decimal(8))},
    ]
    cfg = price_calc.settings()
    lots = (await session.execute(select(FlatsLot).order_by(FlatsLot.id))).scalars().all()
    # One lot was shown eight homes at the size it had then (FOLLOWUPS 561).
    eight = FlatsLotHomes(lot_id=lots[0].id, snapshot_id=lots[0].snapshot_id, homes=8, area_sqft=10_000)
    session.add(eight)
    seen = set()
    for caps in cap_sets:
        for area in (None, 0, 100, 4499, 4500, 10_000, 17_424, 90_000, 1_000_000):
            for net in (None, 0, 17_000, 17_424, 2_000_000):
                for lot in lots:
                    lot.area_sqft = area
                    lot.facts = {
                        **{k: v for k, v in (lot.facts or {}).items() if k != "net_area_sqft"},
                        "assessor": {"total_value": 360_000},
                        **({"net_area_sqft": net} if net is not None else {}),
                    }
                await session.flush()
                await _refresh(session, caps)
                columns = []
                for rank in (0, 1, 2, 3):
                    homes = flats_price.homes_column(cfg, literal(rank))
                    columns += [homes, flats_price.per_home_column(homes)]
                stored = {
                    row[0]: row[1:]
                    for row in (await session.execute(
                        select(FlatsLotPrice.lot_id, *columns)
                        .outerjoin(FlatsLotHomes, FlatsLotHomes.lot_id == FlatsLotPrice.lot_id)
                        .outerjoin(FlatsLotVacant, FlatsLotVacant.lot_id == FlatsLotPrice.lot_id)
                    )).all()
                }
                for lot in lots:
                    cap = caps.get((ui_flats._pocket_of(lot.facts) or lot.jurisdiction, lot.zone or ""))
                    for rank in (0, 1, 2, 3):
                        got_homes, got_per = stored[lot.id][2 * rank : 2 * rank + 2]
                        proven = flats_price.proven_homes(eight if lot is lots[0] else None, area, green=rank == 0)
                        want = price_calc.price_per_home(area, lot.facts, cfg, cap=cap, placed=rank <= 1, proven=proven)
                        case = (lot.tlid, area, net, rank, cap)
                        seen.add((rank, want.homes))
                        assert got_homes == want.homes, case
                        if want.per_home is None:
                            assert got_per is None, case
                        else:
                            assert abs(Decimal(got_per) - want.per_home) < Decimal("0.01"), case
    assert seen == {(0, 4), (0, 8), (1, 4), (2, 0), (2, 4), (3, 0), (3, 4)}
    await session.rollback()


async def test_sql_with_no_caps_at_all_is_still_valid(session: AsyncSession):
    await _seed(session)
    await _refresh(session, {})
    homes = flats_price.homes_column(price_calc.settings(), literal(0))
    got = (await session.execute(
        select(homes).select_from(FlatsLotPrice)
        .outerjoin(FlatsLotHomes, FlatsLotHomes.lot_id == FlatsLotPrice.lot_id).limit(1)
    )).scalar_one()
    assert got == 4
    await session.rollback()


def _month(back: int) -> str:
    """The month ``back`` months before the test run's county copy, as the roll writes it."""
    last = _copy_day().year * 12 + _copy_day().month - 1 - back
    return f"{last // 12}{last % 12 + 1:02d}"


def _copy_day() -> date:
    return _today() - timedelta(days=1)  # what _seed dates its copy


async def test_a_sale_of_the_lot_in_the_last_two_years_is_the_lowest_price_shown(
    client: AsyncClient, session: AsyncSession
):
    """FOLLOWUPS 620: 8707 SE 92nd sold for $400,000 and was listed at $43,984 a home."""
    await _login(client, session)
    await _seed(session)
    sale = _month(24)
    await _price(session, A, {"total_value": 600_000, "sale_price": 500_000, "sale_date": _month(1)})
    await _price(session, B, {"total_value": 175_936, "sale_price": 480_000, "sale_date": sale})
    await _refresh(session)
    await session.commit()
    said = f"{sale[:4]}-{sale[4:]}"

    async def row() -> str:
        return (await client.get("/flats/lots")).text.split(B, 1)[1].split("</tr>", 1)[0]

    before = (await client.get(f"/api/flats/lot/multnomah/{B}")).json()
    shown = await row()
    assert "$120,000" in shown and "Recent sale of this lot" in shown and "$43,984" not in shown
    page = (await client.get(f"/flats/lots/multnomah/{B}")).text.split('id="lot-price"', 1)[1]
    assert "It sold for that lately, more than the county's $175,936." in page
    assert f'id="lot-price-asof">{said}<' in page and "shown, not used" not in page.split("lot-verdict", 1)[0]
    assert before["price"]["per_home"] == 120_000 and before["price"]["sale_used"] is True
    # The filter and the sort read the same figure.
    assert B not in _rows((await client.get("/flats/lots?ppu=1&ppu_max=119999")).text)
    assert B in _rows((await client.get("/flats/lots?ppu=1&ppu_max=120000")).text)
    # A sale under the county's value changes nothing.
    page = (await client.get(f"/flats/lots/multnomah/{A}")).text.split('id="lot-price"', 1)[1]
    assert "$150,000" in page and "(not more than the price used)" in page

    # A month older and it is only shown; the colour never moved.
    await _price(session, B, {"total_value": 175_936, "sale_price": 480_000, "sale_date": _month(25)})
    await _refresh(session)
    await session.commit()
    shown = await row()
    assert "$43,984" in shown and "County real market value" in shown and "$480,000" in shown
    after = (await client.get(f"/api/flats/lot/multnomah/{B}")).json()
    for key in ("colour", "verdict", "designs"):
        assert after[key] == before[key]


async def test_one_sale_of_several_lots_is_shared_by_their_county_values(
    client: AsyncClient, session: AsyncSession
):
    """The roll writes the whole price on every lot of a deal: 10412 SE Division and the
    empty lot beside it both say $675,000."""
    await _login(client, session)
    await _seed(session)
    lots = {t: (await session.execute(select(FlatsLot).where(FlatsLot.tlid == t))).scalar_one() for t in (A, B, C)}
    lots[B].tlid, lots[C].tlid, lots[C].county = "1S2E08BA  -09600", "1S2E08BA  -09700", lots[A].county
    sold = {"sale_price": 900_000, "sale_date": _month(3)}
    for lot, value in ((lots[A], 200_000), (lots[B], 100_000)):
        lot.facts = {**(lot.facts or {}), "assessor": {"total_value": value, **sold}}
    # The same map and month at another price is another deal, and $500 is no price at all.
    lots[C].facts = {**(lots[C].facts or {}), "assessor": {"total_value": 1, "sale_price": 500, "sale_date": _month(3)}}
    await session.commit()

    async def stored() -> dict[int, tuple]:
        await _refresh(session)
        await session.commit()
        rows = (await session.execute(select(FlatsLotPrice).execution_options(populate_existing=True))).scalars()
        return {r.lot_id: (r.recent_sale, r.recent_sale_lots) for r in rows}

    got = await stored()
    assert got[lots[A].id] == (Decimal("600000.00"), 2) and got[lots[B].id] == (Decimal("300000.00"), 2)
    assert got[lots[C].id] == (None, None)
    page = (await client.get(f"/flats/lots/multnomah/{A}")).text.split('id="lot-price"', 1)[1]
    assert "$150,000" in page and "(its share of one sale of 2 lots)" in page

    # The county values neither: the deal cannot be shared, so each keeps the whole price.
    for tlid in (A, B):
        lots[tlid].facts = {**lots[tlid].facts, "assessor": {"total_value": 0, **sold}}
    await session.commit()
    got = await stored()
    assert got[lots[A].id] == got[lots[B].id] == (Decimal("900000.00"), 2)


async def test_one_home_on_two_lots_is_priced_over_both_of_them(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """FOLLOWUPS 632: the side lot of 4775 SE Stark St read $68,250 a home, without the house's own lot."""
    await _login(client, session)
    await _seed(session)
    pair = building_across.Pair(A, B, 8, building_across.ONE_HOME)
    monkeypatch.setattr(building_across, "load", lambda: (pair,))
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == B))).scalar_one()
    lot.county = "multnomah"
    await _price(session, A, {"total_value": 273_000})
    await _price(session, B, {"total_value": 1_917_550})
    for _again in range(2):  # a second fill adds nothing more
        await _refresh(session)
        await session.commit()

    page = (await client.get("/flats/lots")).text
    rows = {t: page.split(t, 1)[1].split("</tr>", 1)[0] for t in (A, B)}
    assert "$547,638" in rows[A] and "County value of both lots" in rows[A] and "$68,250" not in rows[A]
    # The pair is asked one way only: the other lot is a row of its own, or none.
    assert "$479,388" in rows[B] and "County real market value" in rows[B]
    shown = (await client.get(f"/flats/lots/multnomah/{A}")).text.split('id="lot-price"', 1)[1]
    assert "both are bought together" in shown.split("lot-verdict", 1)[0]
    # The filter reads the same figure.
    assert A not in _rows((await client.get("/flats/lots?ppu=1&ppu_max=100000")).text)
    assert A in _rows((await client.get("/flats/lots?ppu=1&ppu_max=547638")).text)

    # The county gives the lot next door no value: half a sum is no price for both, so the lot keeps its own.
    await _price(session, B, {"total_value": 0})
    await _refresh(session)
    await session.commit()
    page = (await client.get("/flats/lots")).text
    assert "$68,250" in page.split(A, 1)[1].split("</tr>", 1)[0]


async def test_the_filter_s_price_is_the_label_s_whichever_figure_is_highest(session: AsyncSession):
    await _seed(session)
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == A))).scalar_one()
    cfg = price_calc.settings()
    vacant = FlatsLotVacant(lot_id=lot.id, snapshot_id=lot.snapshot_id, status="vacant", reason="records_agree",
                            checked_on=date(2026, 12, 27))
    now = FlatsCountyAccount(county=lot.county, tlid=lot.tlid, land_value=0, building_value=0, accounts=1,
                             exempt=False, as_of=_today())
    session.add_all([vacant, now])
    for county, newest in ((None, 0), (0, 0), (100_000, 0), (900_000, 0), (None, 300_000), (100_000, 300_000),
                           (900_000, 300_000)):
        for sale in (None, 90_000, 500_000):
            for near in (None, 0, 400_000, 700_000):
                for parking in (True, False):
                    lot.facts = {**(lot.facts or {}), "assessor": {
                        "total_value": county, "sale_price": sale, "sale_date": _month(2)}}
                    vacant.near_amount, vacant.parking, now.land_value = near, parking, newest
                    await session.flush()
                    await _refresh(session, {})
                    stored = (await session.execute(
                        select(FlatsLotPrice).where(FlatsLotPrice.lot_id == lot.id)
                        .execution_options(populate_existing=True)
                    )).scalar_one()
                    priced = flats_price.amount_column()
                    amount, per_home = (await session.execute(
                        select(priced, flats_price.per_home_column(literal(4), priced)).select_from(FlatsLotPrice)
                        .outerjoin(FlatsLotVacant, FlatsLotVacant.lot_id == FlatsLotPrice.lot_id)
                        .where(FlatsLotPrice.lot_id == lot.id)
                    )).one()
                    label = ui_flats._price_label(lot, 0, cfg, "", vacant, None, stored)
                    held = [v for v in (county, newest, sale, near if parking else None) if v]
                    want, case = max(held, default=None), (county, newest, sale, near, parking)
                    assert label["amount"] == want and (float(amount) if amount else None) == want, case
                    assert (label["unknown"] is None) == (want is not None), case
                    assert (float(per_home) if per_home is not None else None) == label["per_home"], case
    await session.rollback()


async def _account(session: AsyncSession, lot: FlatsLot, land: int, building: int = 0, **more) -> None:
    """The county's newest accounts on the lot (``scripts/flats_county_accounts.py`` writes them)."""
    held = {"accounts": 1, "exempt": False, "as_of": _today(), **more}
    await session.merge(FlatsCountyAccount(
        county=lot.county, tlid=lot.tlid, land_value=land, building_value=building, **held))
    await session.flush()


async def _lots(session: AsyncSession) -> dict[str, FlatsLot]:
    return {lot.tlid: lot for lot in (await session.execute(select(FlatsLot))).scalars()}


def _roof(lot: FlatsLot, sqft: int) -> FlatsLotOccupancy:
    return FlatsLotOccupancy(
        lot_id=lot.id, snapshot_id=lot.snapshot_id, label="larger", building_count=1, main_count=1,
        footprint_sqft=sqft, largest_sqft=sqft)


async def test_the_price_counts_every_county_account_on_the_lot(client: AsyncClient, session: AsyncSession):
    """FOLLOWUPS 636: 2465 SW Scenic Dr read $7,755, its bare-land account; the house is on another."""
    await _login(client, session)
    await _seed(session)
    await _price(session, A, {"total_value": 600_000})
    await _price(session, B, {"total_value": 7_755, "land_value": 7_755, "building_value": 0})
    lots = await _lots(session)
    await _account(session, lots[A], 500_000, 0)
    await _account(session, lots[B], 107_755, 677_177, accounts=2)
    await _refresh(session)
    await session.commit()

    row = (await client.get("/flats/lots")).text.split(B, 1)[1].split("</tr>", 1)[0]
    page = (await client.get(f"/flats/lots/multnomah/{B}")).text.split('id="lot-price"', 1)[1]
    assert "$196,233" in row and "County real market value, newest" in row and "$1,939" not in row
    assert "all 2 county accounts on this lot added together" in page and f"as of <span id=\"lot-price-asof\">{_today()}" in page
    assert B not in _rows((await client.get("/flats/lots?ppu=1&ppu_max=100000")).text)
    # The county's newest figure is lower on A: the highest figure held stays the price.
    price = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()["price"]
    assert (price["amount"], price["source"], price["accounts"]) == (600_000, "County real market value", 1)


async def test_a_sale_newer_than_the_county_copy_counts_and_one_recording_is_one_deal(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    lots = await _lots(session)
    lots[C].tlid, lots[C].county, lots[B].tlid = "1S2E08BA  -09700", lots[A].county, "1S2E08BA  -09600"
    for lot in lots.values():  # the copy knows an old, cheap sale
        lot.facts = {**lot.facts, "assessor": {
            "total_value": 200_000, "land_value": 200_000, "sale_price": 90_000, "sale_date": "201001"}}
    month = f"{_today():%Y-%m}"
    # Three lots of one map at one price in one month: two on one deed, and one sold by itself.
    for tlid, deed in ((A, "2026-1"), (B, "2026-1"), (C, "2026-2")):
        await _account(session, lots[tlid], 200_000, sale_price=500_000, sale_month=month, sale_deal=deed)
    await _refresh(session)
    await session.commit()

    price = {t: (await client.get(f"/api/flats/lot/multnomah/{lots[t].tlid}")).json()["price"] for t in (A, B, C)}
    assert {t: (p["amount"], p["recent_sale"]["lots"]) for t, p in price.items()} == {
        A: (250_000, 2), B: (250_000, 2), C: (500_000, 1)}
    assert price[C]["last_sale"] == {"amount": 500_000, "month": month, "lots": 1} and price[C]["sale_used"]
    page = (await client.get(f"/flats/lots/multnomah/{lots[C].tlid}")).text.split('id="lot-price-how"', 1)[1]
    assert f"Last sale $500,000 on {month}." in page and "2010" not in page.split("</span>", 6)[5]


async def test_an_older_and_dearer_sale_is_a_dated_note_and_never_the_price(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    sale = _month(30)
    await _price(session, A, {"total_value": 600_000, "sale_price": 300_000, "sale_date": sale})
    await _price(session, B, {"total_value": 200_000, "sale_price": 705_000, "sale_date": sale})
    await _refresh(session)
    await session.commit()

    listing = (await client.get("/flats/lots")).text
    page = (await client.get(f"/flats/lots/multnomah/{B}")).text
    said = page.split('id="lot-price-older-sale"', 1)[1].split("</div>", 1)[0]
    assert f"It sold for $705,000 in {sale[:4]}, about $176,250 a home" in said
    assert f"sold for more in {sale[:4]}: $176,250 a home" in listing.split(B, 1)[1].split("</tr>", 1)[0]
    assert (await client.get(f"/api/flats/lot/multnomah/{B}")).json()["price"]["per_home"] == 50_000
    assert B in _rows((await client.get("/flats/lots?ppu=1&ppu_max=50000")).text)
    # A sale under the price shown says nothing new.
    assert "lot-price-older-sale" not in (await client.get(f"/flats/lots/multnomah/{A}")).text


async def _why(session: AsyncSession, lot: FlatsLot) -> tuple[str | None, str | None]:
    await session.flush()
    await _refresh(session)
    return tuple((await session.execute(
        select(FlatsLotPrice.unknown_why, FlatsLotPrice.price_note).where(FlatsLotPrice.lot_id == lot.id)
    )).one())


async def test_each_reason_a_price_is_not_known(session: AsyncSession):
    """FOLLOWUPS 636. The county's figure stands unless something held says it is only part of the price."""
    await _seed(session)
    lot = (await _lots(session))[A]
    house = {"building_sqft": 1500, "year_built": 1950}

    async def on(land: int, building: int = 0, *, facts: dict | None = None, **more) -> tuple[str | None, str | None]:
        lot.facts = {**lot.facts, "assessor": {"total_value": land + building, **(facts or {})}}
        await _account(session, lot, land, building, **more)
        return await _why(session, lot)

    assert await on(0) == ("no_value", None)
    assert await on(0, 90_000, facts=house) == ("no_land", None)
    assert await on(200_000) == (None, None)  # an empty lot

    roof = _roof(lot, 1_200)
    session.add(roof)
    assert await on(200_000, 150_000, facts=house) == (None, None)
    assert await on(200_000, 150_000) == (None, "no_details")
    # A building the county does not list: most such buildings are gone, so the price stands, with a caution.
    assert await on(200_000) == (None, "roof_unlisted")
    assert await on(200_000, exempt=True) == ("exempt", "roof_unlisted")
    lot.site_address = "4775 WI/ SE STARK ST"
    assert await on(200_000) == ("spread", "roof_unlisted")
    lot.site_address = "4775 SE STARK ST"
    # A big building valued at next to nothing, with no size on file.
    roof.largest_sqft = 3_500
    assert await on(200_000, 60_000) == ("no_details", "no_details")
    assert await on(200_000, 60_000, facts=house) == (None, None)
    assert await on(200_000, 400_000) == (None, "no_details")
    # The lot sold by itself since: that is its price, whatever the county says.
    sold = {"sale_price": 300_000, "sale_month": f"{_today():%Y-%m}"}
    assert await on(200_000, exempt=True, **sold) == (None, None)
    await session.rollback()


async def test_new_homes_the_county_has_not_valued_make_the_price_unknown(session: AsyncSession):
    await _seed(session)
    lot = (await _lots(session))[A]
    lot.facts = {**lot.facts, "assessor": {"total_value": 250_000}}
    built = FlatsLotNewHomes(
        lot_id=lot.id, snapshot_id=lot.snapshot_id, stage="built", kind="homes", homes=4,
        stage_on=_today() - timedelta(days=60), parts=[], as_of=_today())
    session.add(built)
    await _account(session, lot, 250_000)
    assert (await _why(session, lot))[0] == "new_homes"
    # Sold before they were finished: that was the land. Sold after: that is the price.
    was = (_today() - timedelta(days=150)).strftime("%Y-%m")
    await _account(session, lot, 250_000, sale_price=300_000, sale_month=was)
    assert (await _why(session, lot))[0] == "new_homes"
    await _account(session, lot, 250_000, sale_price=900_000, sale_month=f"{_today():%Y-%m}")
    assert (await _why(session, lot))[0] is None
    # Finished years ago and on the county's books, going up, or a backyard home: no reason to doubt it.
    await _account(session, lot, 250_000, 600_000)
    built.stage_on = _today() - timedelta(days=900)
    assert (await _why(session, lot))[0] is None
    for stage, kind in (("going_up", "homes"), ("built", "backyard")):
        built.stage, built.kind, built.stage_on = stage, kind, _today()
        await _account(session, lot, 250_000)
        assert (await _why(session, lot))[0] is None, (stage, kind)
    await session.rollback()


async def test_a_lot_valued_far_under_its_neighbours_land_is_unknown_and_leaves_the_filter(
    client: AsyncClient, session: AsyncSession
):
    """A church car park reads $40,000 where the land under each house beside it is $250,000."""
    await _login(client, session)
    await _seed(session)
    lots = await _lots(session)
    lot = lots[A]
    for n in range(10):
        session.add(FlatsLot(
            tlid=f"1S2E08BA  -{n:05d}", county=lot.county, jurisdiction=lot.jurisdiction, zone_raw="R5", zone="R5",
            area_sqft=5_000, condo_verdict="land", geom=lot.geom, centroid=lot.centroid, snapshot_id=lot.snapshot_id,
            first_seen_run_id=1, updated_run_id=1,
            facts={"assessor": {"state_class": "101", "land_value": 250_000, "building_value": 200_000,
                                "total_value": 450_000}}))
    lot.facts = {**lot.facts, "assessor": {"total_value": 40_000, "land_value": 40_000}}
    await session.flush()
    assert (await _why(session, lot))[0] == "low_land"
    await session.commit()

    row = (await client.get("/flats/lots?colour=green")).text.split(A, 1)[1].split("</tr>", 1)[0]
    assert "price unknown, likely higher" in row and "only $40,000 on file for the lot" in row and "$10,000" not in row
    page = (await client.get(f"/flats/lots/multnomah/{A}")).text
    assert 'data-why="low_land"' in page and "church land" in page and "What is on file: $40,000" in page
    assert A not in _rows((await client.get("/flats/lots?colour=green&ppu=1&ppu_max=100000")).text)
    report = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    assert report["price"]["per_home"] is None and report["price"]["unknown"]["code"] == "low_land"
    assert report["price"]["maximum"] is None or report["price"]["maximum"]["per_home"] is None
    assert report["colour"] == "green"

    # Land sales nearby price a vacant parking lot whatever the county says.
    vacant = FlatsLotVacant(lot_id=lot.id, snapshot_id=lot.snapshot_id, status="vacant", reason="records_agree",
                            checked_on=_today(), parking=True, near_amount=300_000)
    session.add(vacant)
    await session.commit()
    assert A in _rows((await client.get("/flats/lots?colour=green&ppu=1&ppu_max=100000")).text)

    # Not a small strip beside the houses, not over the line, not where the map has too few houses to compare.
    for area, value in ((4_600, 40_000), (3_700, 40_000), (13_973, 175_000), (13_973, 174_000)):
        lot.area_sqft, lot.facts = area, {**lot.facts, "assessor": {"total_value": value, "land_value": value}}
        want = "low_land" if area >= 4_500 and value < 175_000 else None
        assert (await _why(session, lot))[0] == want, (area, value)
    await session.execute(text("DELETE FROM flats.lots WHERE tlid = '1S2E08BA  -00009'"))
    assert (await _why(session, lot))[0] is None
    await session.rollback()


async def test_one_home_on_two_lots_is_priced_even_where_the_side_lot_s_own_account_has_no_land(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """632 and 636 together: the sum over both lots is the whole price, so the lot with
    half an account is not "price unknown"; and it sums the county's newest figures."""
    await _seed(session)
    monkeypatch.setattr(
        building_across, "load", lambda: (building_across.Pair(A, B, 8, building_across.ONE_HOME),)
    )
    lots = await _lots(session)
    lots[B].county = lots[A].county
    await _price(session, A, {"total_value": 50_000})
    await _price(session, B, {"total_value": 100_000})
    await _account(session, lots[A], 0, 60_000)
    await _account(session, lots[B], 300_000, 200_000)
    for _again in range(2):
        await _refresh(session)
        row = (
            await session.execute(
                select(FlatsLotPrice).where(FlatsLotPrice.lot_id == lots[A].id).execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert (row.amount, row.source, row.unknown_why) == (Decimal(560_000), price_calc.BOTH_LOTS.name, None)
    monkeypatch.setattr(building_across, "load", tuple)
    await _refresh(session)
    await session.refresh(row)
    assert row.unknown_why == "no_land"  # alone, its price is not known


async def test_the_one_query_for_a_priced_list_answers_what_the_two_did(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """FOLLOWUPS 626: the counts and the page's lots come off one query. The same
    numbers and the same order as the two it replaces, for every colour, ceiling and page."""
    await _login(client, session)
    run = await _seed(session)
    await _priced(session)
    await _fill(session, run.id)
    monkeypatch.setattr(ui_flats, "_LOTS_PAGE", 2)
    snapshot_id = (await session.execute(select(FlatsLot.snapshot_id).limit(1))).scalar_one()
    conditions = ui_flats._lot_conditions("", "", "", lot=FlatsLotBest)
    pages = []
    for ceiling in ("", "0", "30000", "150000"):
        for snapshot in (None, snapshot_id):
            price = {**ui_flats._price_params("1", ceiling), "as_of": "", "snapshot_id": snapshot}
            counts = await ui_flats._lot_counts(
                session, run.id, None, conditions, price, stored=True, conditions_on_best=True
            )
            for colour in ("", "green", "yellow", "red", "unknown"):
                for page in (1, 2):
                    for cheapest in (True, False):
                        ids = await ui_flats._page_lots(
                            session, run.id, None, conditions, colour, page, price, cheapest,
                            stored=True, conditions_on_best=True,
                        )
                        one = await ui_flats._priced_list(session, run.id, conditions, colour, page, price, cheapest)
                        assert one == (counts, ids), (ceiling, colour, page, cheapest)
                        pages.append(tuple(ids))
    assert {len(ids) for ids in pages} == {0, 1, 2}  # full, part and empty pages were all compared


async def test_the_priced_page_reads_its_list_once(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    await _login(client, session)
    run = await _seed(session)
    await _priced(session)
    await _fill(session, run.id)

    async def not_asked(*args, **kwargs):
        raise AssertionError("the list was priced a second time")

    monkeypatch.setattr(ui_flats, "_lot_counts", not_asked)
    monkeypatch.setattr(ui_flats, "_page_lots", not_asked)

    page = await client.get("/flats/lots?ppu=1&ppu_max=200000&sort=ppu")
    assert page.status_code == 200
    assert page.text.index(B) < page.text.index(A) and C not in page.text  # cheapest first, unpriced left out
    capped = await client.get("/flats/lots?ppu=1&ppu_max=100000")
    assert B in capped.text and A not in capped.text
