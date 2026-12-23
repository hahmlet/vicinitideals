"""Email ingest: what the OM leaves out comes from the county's records
(Steph 12-23, ``om_county_facts``). Recorded pages; no network."""

from __future__ import annotations

import datetime as dt
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.models.flats import FlatsLot, FlatsSnapshot
from app.services.om_reader import OmField, OmLine, OmNote, OmReading
from app.tasks import email_ingest as task
from tests.conftest import seed_org
from tests.services.test_om_county_facts import _topanga_web

pytestmark = pytest.mark.asyncio


def _topanga_reading() -> OmReading:
    """The Topanga as read: R number and year built printed, no lot size, no tax."""
    return OmReading(
        fields=[OmField(key="address", printed="2157 W Burnside Street, Portland, OR 97210",
                        normalized="2157 West Burnside Street, Portland, OR, 97210", state="boxed"),
                OmField(key="apn", printed="R143136", normalized="R143136", state="boxed"),
                OmField(key="year_built", printed="1909", normalized="1909", state="boxed")],
        notes=[OmNote(text="Read note.")], usage={}, model="m", raw_text="",
        lines=[OmLine(kind="expense", parts=["Real Estate Taxes", "$33,443", "Real Estate Taxes"], state="boxed")])


async def _flats_copy(session):
    snap = FlatsSnapshot(snapshot_date=dt.date(2026, 10, 1), host="137", status="current", manifest={}, counts={})
    session.add(snap)
    await session.flush()
    session.add(FlatsLot(snapshot_id=snap.id, tlid="1N1E33CA  -05800", county="multnomah",
                         jurisdiction="or/multnomah/portland", area_sqft=5724.76,
                         facts={"assessor": {"year_built": 1909, "building_sqft": 20716.0}}))
    await session.flush()


async def test_the_topanga_gets_its_lot_size_and_keeps_its_own_tax(session):
    """Steph 12-23: the OM's statement prints a tax, so the deal keeps it;
    the county's bill is stored for information only."""
    await _flats_copy(session)
    org, _user = await seed_org(session)
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="s@x.com", subject="Fwd: Topanga",
                       status="processing", reader_notes=[])
    session.add(row)
    await session.flush()
    reading = _topanga_reading()
    log: list[str] = []
    await task._county_facts(session, row, reading, log, web=_topanga_web())

    by = {f.key: f for f in reading.fields}
    assert by["lot_size"].normalized == "5820" and by["lot_size"].state == "county"
    assert by["building_sf"].normalized == "20716"
    assert by["year_built"].state == "boxed"
    assert "assessor_tax" not in by
    assert [n["text"] for n in row.reader_notes] == ["Read note."]
    assert any("FLATS copy 2026-10-01" in line for line in log)
    assert any("for information only" in line for line in log)

    # Stored as the review page reads it: the county's, with its source.
    task._persist_om_fields(session, row, reading)
    task._persist_om_lines(session, row, reading)
    await session.flush()
    stored = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id))).scalars()}
    lot = stored["lot_size"]
    assert (lot.suggested_value, lot.printed_value, lot.source_state) == ("5820", "5,820 SF", "county")
    assert lot.source_quote.startswith("Multnomah County's assessor records")
    assert stored["building_sf"].source_quote.startswith("Multnomah County's assessor roll (FLATS'")
    assert "assessor_tax" not in stored
    info = stored["county_info.assessor_tax"]
    assert (info.suggested_value, info.printed_value) == (None, "$35,314.36")
    assert info.source_quote.endswith("searchtext=R143136")
    assert '"amount": 33443.0' in stored["om_expense_1"].suggested_value


async def test_an_om_that_offers_every_figure_is_not_looked_up(session):
    class Never:
        async def json(self, url, params):  # pragma: no cover - must not be called
            raise AssertionError("asked")

    reading = _topanga_reading()
    reading.fields += [OmField(key="lot_size", printed="5,800 SF", normalized="5800", state="boxed"),
                       OmField(key="building_sf", printed="20,000 SF", normalized="20000", state="boxed")]
    log: list[str] = []
    await task._county_facts(session, SimpleNamespace(reader_notes=[]), reading, log, web=Never())
    assert log == []


async def test_a_county_lookup_that_breaks_never_fails_the_reading(session):
    class Broken:
        async def json(self, url, params):
            raise RuntimeError("county site down")

    row = SimpleNamespace(reader_notes=["kept"], om_models=None)
    reading = _topanga_reading()
    log: list[str] = []
    await task._county_facts(session, row, reading, log, web=Broken())
    assert row.reader_notes == ["kept"]
    assert len(reading.fields) == 3
    assert any("County records lookup failed" in line for line in log)


async def test_no_tax_lot_and_no_address_asks_nothing(session):
    class Never:
        async def json(self, url, params):  # pragma: no cover - must not be called
            raise AssertionError("asked")

    reading = OmReading(fields=[], notes=[], usage={}, model="m", raw_text="")
    log: list[str] = []
    await task._county_facts(session, SimpleNamespace(reader_notes=[]), reading, log, web=Never())
    assert log == []
