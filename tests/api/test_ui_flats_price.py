"""Price per home on the Lots page and the lot page (FOLLOWUPS 66 and 561).

Held here: the stored price columns (``flats.lot_prices``) are filled from a
lot's facts and its zone's density limits; the SQL form of the arithmetic
(which the filter and the sort run over the whole county copy, on those stored
columns) answers exactly what the Python form (which labels each row) answers;
the price is over the homes shown to fit, and is the highest figure held (620); what the lot's size might hold is a
second number beside it that no filter or sort reads; the filter keeps lots with no price; the colour
never moves; and a query that runs past its clock gives a "too slow" page, not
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
from app.models.flats import FlatsLot, FlatsLotHomes, FlatsLotMark, FlatsLotPrice, FlatsLotResult, FlatsLotVacant
from app.services import flats_price
from flats.ingest import building_across, lot_prices
from flats.score import price as price_calc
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
    assert "no price" in page.text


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
    assert "no price" in rows[C] and "ppu-source" not in rows[C]


async def test_the_filter_keeps_cheap_lots_and_lots_with_no_price_and_never_changes_a_colour(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    await _priced(session)

    everything = await client.get("/flats/lots")
    filtered = await client.get("/flats/lots?ppu=1&ppu_max=30000")

    assert set(_rows(everything.text)) == {A, B, C}
    # A ($150,000 a home) is out; B ($25,000) and C (no price) stay.
    assert set(_rows(filtered.text)) == {B, C}
    # Raising the ceiling brings A back, at $150,000 and not at the $75,000 its size once gave.
    assert set(_rows((await client.get("/flats/lots?ppu=1&ppu_max=80000")).text)) == {B, C}
    assert set(_rows((await client.get("/flats/lots?ppu=1&ppu_max=150000")).text)) == {A, B, C}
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
    assert set(_rows(kept.text)) == {B, C}

    text = (await client.get("/flats/lots?sort=ppu")).text
    assert text.index(B) < text.index(A) < text.index(C)  # $25,000, $150,000, then no price last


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
    session.add(vacant)
    for county in (None, 0, 100_000, 900_000):
        for sale in (None, 90_000, 500_000):
            for near in (None, 0, 400_000, 700_000):
                for parking in (True, False):
                    lot.facts = {**(lot.facts or {}), "assessor": {
                        "total_value": county, "sale_price": sale, "sale_date": _month(2)}}
                    vacant.near_amount, vacant.parking = near, parking
                    await session.flush()
                    await _refresh(session, {})
                    stored = (await session.execute(
                        select(FlatsLotPrice).where(FlatsLotPrice.lot_id == lot.id)
                        .execution_options(populate_existing=True)
                    )).scalar_one()
                    amount = (await session.execute(
                        select(flats_price.amount_column()).select_from(FlatsLotPrice)
                        .outerjoin(FlatsLotVacant, FlatsLotVacant.lot_id == FlatsLotPrice.lot_id)
                        .where(FlatsLotPrice.lot_id == lot.id)
                    )).scalar_one()
                    label = ui_flats._price_label(lot, 0, cfg, "", vacant, None, stored)
                    held = [v for v in (county, sale, near if parking else None) if v]
                    want = max(held, default=None)
                    assert label["amount"] == want, (county, sale, near, parking)
                    assert (float(amount) if amount is not None else None) == want, (county, sale, near, parking)
    await session.rollback()
