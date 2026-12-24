"""The "Works as" filter reads ``flats.lot_works_as`` and answers exactly as the
old JSON grouping did (FOLLOWUPS 121), and a run with no table rows still
answers from the JSON."""

from __future__ import annotations

import re

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import ui_flats
from app.api.routers.ui_flats import _FORM_CHOICES, _works_as
from app.models.flats import FlatsLot, FlatsLotResult, FlatsLotWorksAs
from flats.ingest.lot_works_as import DELETE_SQL, FILL_SQL
from tests.api.test_ui_flats_lots import DESIGNS, _box, _checks, _login, _seed

pytestmark = pytest.mark.asyncio


def _forms(apartment: str | None, townhomes: str | None) -> dict:
    out = _checks("yellow")
    out["forms"] = {"apartment": {"colour": apartment}, "townhomes": {"colour": townhomes}}
    return out


async def _fill(session: AsyncSession, run_id: int) -> None:
    await session.execute(text(DELETE_SQL.replace("$1", ":r")), {"r": run_id})
    await session.execute(text(FILL_SQL.replace("$1", ":r")), {"r": run_id})
    await session.commit()


async def _lots(session: AsyncSession, run_id: int, design, form, *, stored: bool) -> set[int]:
    query = select(FlatsLot.id).where(FlatsLot.id.in_(_works_as(run_id, design, form, stored=stored)))
    return {r[0] for r in await session.execute(query)}


async def test_stored_works_as_matches_the_json_for_every_choice(session: AsyncSession):
    run = await _seed(session)
    plan = {  # lot -> {design: (apartment, townhomes)}; None = no forms recorded
        "A": {DESIGNS[0]: ("green", "yellow"), DESIGNS[1]: ("red", "green")},  # both, across designs
        "B": {DESIGNS[0]: ("green", "red"), DESIGNS[1]: ("yellow", "red")},  # apartment only
        "C": {DESIGNS[0]: ("red", "green"), DESIGNS[1]: ("red", "red")},  # townhomes only
        "D": {DESIGNS[0]: ("red", "yellow"), DESIGNS[1]: ("unknown", None)},  # neither
        "E": {DESIGNS[0]: ("green", "green")},  # only one design recorded
        "F": {DESIGNS[0]: None, DESIGNS[1]: None},  # no forms: matches nothing
    }
    for i, (name, per_design) in enumerate(plan.items()):
        lot = FlatsLot(
            tlid=f"WA-{name}", county="multnomah", jurisdiction="or/multnomah/portland", zone_raw="R5", zone="R5",
            site_address=f"{name} WORKS AS ST", area_sqft=5000, geom=_box(7_800_000 + i * 100, 680_000, 50, 100),
            centroid="SRID=4326;POINT(-122.5 45.5)", condo_verdict="land", facts={"source": "quadfit"},
            first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
        )
        session.add(lot)
        await session.flush()
        for key, pair in per_design.items():
            checks = _checks("yellow") if pair is None else _forms(*pair)
            session.add(
                FlatsLotResult(lot_id=lot.id, design_key=key, run_id=run.id, tier="unknown",
                               slack_ft=1, binding=[], checks=checks)
            )
    await session.commit()

    assert (await session.execute(select(FlatsLotWorksAs))).first() is None
    await _fill(session, run.id)
    written = (await session.execute(select(FlatsLotWorksAs))).scalars().all()
    assert len(written) == sum(1 for d in plan.values() for p in d.values() if p is not None)

    for design in (None, *DESIGNS):
        for form in _FORM_CHOICES:
            old = await _lots(session, run.id, design, form, stored=False)
            new = await _lots(session, run.id, design, form, stored=True)
            assert new == old, (design, form)

    names = {r[0]: r[1] for r in (await session.execute(select(FlatsLot.id, FlatsLot.tlid))).all()}

    async def tlids(form: str) -> set[str]:
        return {names[i] for i in await _lots(session, run.id, None, form, stored=True)}

    assert await tlids("both") == {"WA-A", "WA-E"}
    assert await tlids("apartment") == {"WA-B"}
    assert await tlids("townhomes") == {"WA-C"}
    assert await tlids("neither") == {"WA-D"}


async def test_a_run_with_no_table_rows_still_answers_from_the_json(session: AsyncSession):
    run = await _seed(session)
    result = (await session.execute(select(FlatsLotResult).limit(1))).scalars().first()
    result.checks = _forms("green", "green")
    lot_id = result.lot_id
    await session.commit()
    assert (await session.execute(select(FlatsLotWorksAs))).first() is None
    assert await _lots(session, run.id, None, "both", stored=False) == {lot_id}


def _counts_shown(html: str) -> str:
    block = "<" + html.split('id="lot-counts"', 1)[1].split('<table', 1)[0]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", block))


@pytest.mark.parametrize("where", ["_lot_counts", "_lot_rows"])
@pytest.mark.parametrize("why", ["timeout", "error"])
async def test_a_list_that_could_not_be_read_never_says_no_lots_match(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch, where: str, why: str
):
    """FOLLOWUPS 511: for 15 minutes after run 154 went live the "Works as"
    filter timed out and the page said "No lots match", which was untrue."""
    await _login(client, session)
    await _seed(session)

    async def fails(session: AsyncSession, *args, **kwargs):
        if why == "timeout":  # a real one: Postgres stops the statement
            await session.execute(text("SET LOCAL statement_timeout = 50"))
            await session.execute(text("SELECT pg_sleep(5)"))
        await session.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(ui_flats, where, fails)
    page = await client.get("/flats/lots?form=townhomes&jurisdiction=or/multnomah/portland")

    assert page.status_code == 200
    assert "no lots match" not in page.text.lower()  # the live tests skip on these words, any case
    assert "The list could not be loaded." in page.text and "try again" in page.text
    assert ("took too long" in page.text) is (why == "timeout")
    assert ('id="lots-failed"' in page.text) is (why == "error")
    counts = _counts_shown(page.text)
    assert "could not be counted" in counts and not re.search(r"\d", counts)
    assert "Showing" not in page.text


async def test_a_list_that_was_read_and_is_empty_still_says_no_lots_match(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    page = await client.get("/flats/lots?q=NOWHERE-AT-ALL")
    assert "No lots match." in page.text and "could not be" not in page.text
    assert "Lots 0" in _counts_shown(page.text)


async def test_the_no_such_lot_page_does_not_claim_the_list_is_empty(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    page = await client.get("/flats/lots/multnomah/NOPE")
    assert page.status_code == 404 and "No lot called" in page.text
    assert "No lots match" not in page.text and 'id="lots-not-asked"' in page.text
    assert not re.search(r"\d", _counts_shown(page.text))


async def test_failed_zone_choices_leave_the_list_standing(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    await _login(client, session)
    await _seed(session)

    async def fails(*args, **kwargs):
        raise DBAPIError("select 1", {}, Exception("canceling statement due to statement timeout"))

    monkeypatch.setattr(ui_flats, "_zones_in", fails)
    page = await client.get("/flats/lots?jurisdiction=or/multnomah/portland")
    assert page.status_code == 200
    assert "could not be" not in page.text and "Showing 1" in page.text
