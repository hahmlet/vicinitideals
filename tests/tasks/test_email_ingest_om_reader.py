"""Email ingest task: the OM reader path (FOLLOWUPS 258).

- staged PDFs are sent biggest first and under Claude's request size cap
- a reader failure leaves a note for the review page instead of failing the email
- each field is stored with where it sits; only found values reach suggested_value
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.services.om_pages import Box
from app.services.om_reader import OmField, OmNote, OmReading
from app.tasks import email_ingest as task
from tests.conftest import seed_org


class _R:
    def __init__(self, store):
        self.store = store

    def get(self, key):
        return self.store.get(key)


def test_staged_pdfs_biggest_first_and_capped(monkeypatch):
    monkeypatch.setattr(task, "_OM_MAX_PDF_BYTES", 100)
    meta = [
        {"proforma_task_id": "a", "filename": "small.pdf"},
        {"proforma_task_id": "b", "filename": "OM.PDF"},
        {"proforma_task_id": "c", "filename": "model.xlsx"},
        {"proforma_task_id": "d", "filename": "huge.pdf"},
        {"filename": "photo.jpg"},
    ]
    r = _R({"proforma:a:file": b"x" * 10, "proforma:b:file": b"x" * 80,
            "proforma:c:file": b"x" * 5, "proforma:d:file": b"x" * 500})
    assert [t for t, _n, _b in task._staged_pdfs(meta, r)] == ["b", "a"]


@pytest.mark.asyncio
async def test_reader_failure_leaves_a_note():
    row = SimpleNamespace(subject="Fwd: OM", sender_email="s@x.com", reader_notes=[])
    log: list[str] = []
    with patch("app.services.om_reader.read_om", side_effect=RuntimeError("boom")):
        out = await task._read_om_for_email(row, "body", [], _R({}), log)
    assert out is None
    assert "failed" in row.reader_notes[0]
    assert any("FAIL: OM reader RuntimeError" in line for line in log)


@pytest.mark.asyncio
async def test_reader_success_logs_each_field():
    row = SimpleNamespace(subject="Fwd: OM", sender_email="s@x.com", reader_notes=[])
    f = OmField(key="asking_price", printed="$1,000,000", state="boxed", page=2,
                normalized="1000000")
    reading = OmReading(fields=[f], notes=[OmNote("check p.5", pins=[{"task_id": "t", "page": 5, "boxes": [], "quote": "q"}])], usage={"input_tokens": 1, "output_tokens": 2},
                        model="claude-opus-5-5", raw_text="")
    log: list[str] = []
    with patch("app.services.om_reader.read_om", return_value=reading) as read:
        out = await task._read_om_for_email(row, "body", [], _R({}), log)
    assert out is reading
    docs = read.call_args.args[0]
    assert docs[-1].title == "Forwarded email" and "body" in docs[-1].text
    assert row.reader_notes == [{"text": "check p.5", "pins": [{"task_id": "t", "page": 5, "boxes": [], "quote": "q"}]}]
    assert any("asking_price" in line and "[boxed]" in line for line in log)
    info = task._info_from_reading(reading)
    assert info.asking_price == 1_000_000.0


@pytest.mark.asyncio
async def test_persist_om_fields_only_found_values_prefill(session):
    org, _user = await seed_org(session)
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="s@x.com",
                       status="processing", proforma_task_ids=[], attachments_meta=[])
    session.add(row)
    await session.flush()
    found = OmField(key="asking_price", printed="$1,000,000", state="boxed", page=2,
                    normalized="1000000", task_id="t1", quote="Price $1,000,000",
                    boxes=[Box(0.1, 0.2, 0.3, 0.25)])
    missed = OmField(key="noi", printed="$80,000", state="quoted", page=4, normalized="80000")
    assert task._persist_om_fields(session, row, SimpleNamespace(fields=[found, missed])) == 2
    await session.commit()

    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    price = rows["acquisition_cost"]
    assert price.suggested_value == "1000000"
    assert price.source_state == "boxed" and price.source_page == 2 and price.source_task_id == "t1"
    assert price.source_boxes == [{"x0": 0.1, "y0": 0.2, "x1": 0.3, "y1": 0.25}]
    assert rows["noi"].suggested_value is None  # cited but not found on the page
    assert rows["noi"].printed_value == "$80,000"


@pytest.mark.asyncio
async def test_persist_om_lines_numbers_each_kind_and_prefills_found_ones(session):
    """FOLLOWUPS 264: each unit-mix and expense line is stored with its page;
    only a line whose amount was found carries suggested_value."""
    import json

    from app.services.om_reader import OmLine

    org, _user = await seed_org(session)
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="s@x.com",
                       status="processing", proforma_task_ids=[], attachments_meta=[])
    session.add(row)
    await session.flush()
    lines = [
        OmLine(kind="unit", parts=["2BR/1BA", "20", "890", "$1,550"], state="boxed", page=4,
               task_id="t1", boxes=[Box(0.1, 0.2, 0.3, 0.25)]),
        OmLine(kind="expense", parts=["Real Estate Taxes", "$30,398", "Real Estate Taxes"],
               state="boxed", page=5, task_id="t1"),
        OmLine(kind="expense", parts=["Reserves", "$5,400", "CapEx Reserve"], state="quoted", page=5),
        OmLine(kind="expense", parts=["Nothing", "", "Other"]),  # no amount: skipped
    ]
    assert task._persist_om_lines(session, row, SimpleNamespace(lines=lines)) == 3
    await session.commit()

    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    assert set(rows) == {"om_unit_1", "om_expense_1", "om_expense_2"}
    unit = rows["om_unit_1"]
    assert json.loads(unit.suggested_value) == {"name": "2BR/1BA", "count": 20, "sqft": 890.0, "rent": 1550.0}
    assert unit.source_page == 4 and unit.source_boxes
    assert json.loads(rows["om_expense_1"].suggested_value)["amount"] == 30398.0
    assert rows["om_expense_2"].suggested_value is None
    assert json.loads(rows["om_expense_2"].printed_value)["label"] == "Reserves"
