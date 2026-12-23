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


def _stalling_run(bad: bytes):
    """The sandbox, except the ``bad`` PDF's child sleeps past a tiny time
    limit: a real child process, really stopped."""
    from app.services import pdf_sandbox

    real = pdf_sandbox.run

    def run(op, data, args=None, **kw):
        if data == bad:
            return real("_sleep", b"", {"seconds": 30}, timeout=1.0)
        return real(op, data, args, **kw)

    return run


@pytest.mark.asyncio
async def test_a_pdf_that_cannot_be_read_safely_is_left_out_and_the_email_goes_on(monkeypatch):
    from app.services import pdf_sandbox
    from tests.services.om_fixtures import SAMPLE_OM, make_pdf

    good = make_pdf(SAMPLE_OM)
    bad = good + b"\n% a crafted file"
    monkeypatch.setattr(pdf_sandbox, "run", _stalling_run(bad))
    row = SimpleNamespace(subject="Fwd: OM", sender_email="s@x.com", reader_notes=[])
    meta = [{"proforma_task_id": "g", "filename": "OM.pdf"},
            {"proforma_task_id": "b", "filename": "Crafted.pdf"}]
    r = _R({"proforma:g:file": good, "proforma:b:file": bad})
    reading = OmReading(fields=[], notes=[OmNote("check p.2")], usage={"input_tokens": 1, "output_tokens": 2},
                        model="m", raw_text="")
    log: list[str] = []
    with patch("app.services.om_reader.read_om", return_value=reading) as read:
        out = await task._read_om_for_email(row, "body", meta, r, log)
    assert out is reading
    docs = read.call_args.args[0]
    assert [d.title for d in docs] == ["OM.pdf", "Forwarded email"]
    # the reader looks pages up in the copy already read, not again
    page_reader = read.call_args.kwargs["page_reader"]
    assert page_reader(good, 2) is not None
    assert row.reader_notes[0]["text"] == (
        "Crafted.pdf: the PDF could not be read safely: it is too large or damaged. "
        "It was not read; check it by hand.")
    assert row.reader_notes[1]["text"] == "check p.2"
    assert any("FAIL: PDF 'Crafted.pdf' not read" in line and "took longer than 1 s" in line for line in log)


@pytest.mark.asyncio
async def test_only_pdf_unreadable_still_parks_a_note(monkeypatch):
    from app.services import pdf_sandbox

    bad = b"%PDF-1.4 crafted"
    monkeypatch.setattr(pdf_sandbox, "run", _stalling_run(bad))
    row = SimpleNamespace(subject="Fwd: OM", sender_email="s@x.com", reader_notes=[])
    meta = [{"proforma_task_id": "b", "filename": "Crafted.pdf"}]
    with patch("app.services.om_reader.read_om") as read:
        out = await task._read_om_for_email(row, None, meta, _R({"proforma:b:file": bad}), [])
    assert out is None
    read.assert_not_called()
    assert "could not be read safely" in row.reader_notes[0]["text"]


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
async def test_persist_om_fields_fills_in_every_value_read(session):
    """Steph 12-14: a value not boxed on its page is filled in all the same."""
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
    assert rows["noi"].suggested_value == "80000"  # cited, not found on the page: still filled in
    assert rows["noi"].source_state == "quoted"
    assert rows["noi"].printed_value == "$80,000"


@pytest.mark.asyncio
async def test_persist_om_lines_numbers_each_kind_and_fills_them_in(session):
    """FOLLOWUPS 264: each unit-mix and expense line is stored with its page;
    every readable line carries suggested_value (Steph 12-14), found or not."""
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
    assert json.loads(rows["om_expense_2"].suggested_value)["amount"] == 5400.0
    assert rows["om_expense_2"].source_state == "quoted"
    assert json.loads(rows["om_expense_2"].printed_value)["label"] == "Reserves"


@pytest.mark.asyncio
async def test_the_rent_difference_line_is_stored_ticked_with_its_basis(session):
    """Steph 12-23: the made line is stored like any other-income line, ticked,
    with where it came from; a negative one keeps its sign. Other income is
    still worked out from the printed lines only."""
    import json

    from app.services.om_derived import derive
    from app.services.om_reader import OmLine
    from app.services.om_rent import GAP_BELOW, RENT_GAP

    org, _user = await seed_org(session)
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="s@x.com",
                       status="processing", proforma_task_ids=[], attachments_meta=[])
    session.add(row)
    await session.flush()
    lines = [
        OmLine(kind="income", parts=["RUBS", "$26,428"], state="boxed", page=18, task_id="t1"),
        OmLine(kind="income", parts=[GAP_BELOW, "-10000.00"], made=RENT_GAP, state="boxed", page=18,
               task_id="t1", basis="made from the OM: the statement's rent is $170,000 a year"),
    ]
    assert task._persist_om_lines(session, row, SimpleNamespace(lines=lines)) == 2
    await session.commit()
    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    made = json.loads(rows["om_income_2"].suggested_value)
    assert made == {"label": GAP_BELOW, "amount": -10000.0, "type": "other",
                    "basis": "made from the OM: the statement's rent is $170,000 a year", "made": RENT_GAP}
    assert rows["om_income_2"].source_page == 18
    other = {d["field_path"]: d for d in derive(list(rows.values()))}["other_income"]
    assert other["suggested_value"] == "26428"


# --- the "OM read" email (FOLLOWUPS 267) -------------------------------------

STEPH = "steph@example.org"
_CHECKS_OFF = {
    "version": 1, "second_look": True, "missing": ["Property taxes"],
    "checks": [
        {"key": "expenses", "label": "Expense lines add up to total expenses", "outcome": "off",
         "severity": "ask", "detail": "5 lines add to $80,000; the total is $85,400 ($5,400 apart).",
         "fixed": False},
        {"key": "noi", "label": "Income less expenses equals NOI", "outcome": "ties",
         "severity": "ask", "detail": "", "fixed": True},
        {"key": "cap_rate", "label": "NOI ÷ price matches the cap rate", "outcome": "cannot",
         "severity": "note", "detail": "", "fixed": False},
    ],
}
_CHECKS_OK = {"version": 1, "second_look": False, "missing": [], "checks": [
    {"key": "expenses", "label": "Expense lines add up to total expenses", "outcome": "ties",
     "severity": "ask", "detail": "", "fixed": False}]}


def _email_row(sender=STEPH, checks=None, status="pending_review"):
    import base64

    mime = (f"From: {sender}\r\nMessage-ID: <fwd-123@mail.example>\r\nSubject: Fwd: Fran-Mar OM\r\n\r\nhi")
    return SimpleNamespace(
        id=uuid.uuid4(), subject="Fwd: Fran-Mar OM", sender_email=sender, preset=None,
        om_checks=checks, status=status, error_message="boom",
        raw_mime_b64=base64.b64encode(mime.encode()).decode(), org_id=uuid.uuid4(),
    )


def _info():
    return task.ExtractedDealInfo(address="110 NW 15th Ave, Gresham", asking_price=3250000.0)


def test_ready_email_says_complete_when_everything_ties():
    subject, body = task.ready_email(_email_row(checks=_CHECKS_OK), _info())
    assert subject == "Re: Fwd: Fran-Mar OM"
    assert "Status: complete. All 1 checks tie." in body
    assert "asking $3,250,000" in body
    assert "/review" in body


def test_ready_email_lists_what_does_not_add_up_and_what_is_missing():
    _subject, body = task.ready_email(_email_row(checks=_CHECKS_OFF), _info())
    assert "Status: needs a look (1 of 2 checks tie)." in body
    assert "$5,400 apart" in body
    assert "Not in the OM: Property taxes." in body
    # FOLLOWUPS 268 slice 5: the note for the broker, ready to copy.
    assert "Note for the broker, ready to copy:" in body
    assert "- The annual property tax amount" in body


def test_ready_email_has_no_broker_note_when_nothing_is_missing():
    _subject, body = task.ready_email(_email_row(checks=_CHECKS_OK), _info())
    assert "Note for the broker" not in body


def test_ready_email_for_a_failed_reading():
    _subject, body = task.ready_email(_email_row(status="failed"), task.ExtractedDealInfo())
    assert "could not be read (boom)" in body


class _Post:
    def __init__(self):
        self.calls = []

    def __call__(self, *a, **k):
        post = self

        class _C:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *e):
                return False

            async def post(self, url, json, headers):
                post.calls.append(json)
                return SimpleNamespace(status_code=200, text="")

        return _C()


async def _send(monkeypatch, row, to=STEPH):
    import httpx

    post = _Post()
    monkeypatch.setattr(task.settings, "resend_api_key", "k")
    monkeypatch.setattr(task.settings, "om_notify_to", to)
    monkeypatch.setattr(httpx, "AsyncClient", post)
    await task._notify_org(SimpleNamespace(id=row.org_id), row, _info())
    return post.calls


async def test_forwarded_by_steph_replies_in_the_same_thread(monkeypatch):
    calls = await _send(monkeypatch, _email_row(checks=_CHECKS_OK))
    assert len(calls) == 1
    assert calls[0]["to"] == [STEPH]
    assert calls[0]["subject"] == "Re: Fwd: Fran-Mar OM"
    assert calls[0]["headers"] == {"In-Reply-To": "<fwd-123@mail.example>",
                                   "References": "<fwd-123@mail.example>"}


async def test_sent_in_by_anyone_else_goes_only_to_steph(monkeypatch):
    calls = await _send(monkeypatch, _email_row(sender="broker@outside.example", checks=_CHECKS_OK))
    assert len(calls) == 1
    assert calls[0]["to"] == [STEPH]
    assert "broker@outside.example" not in calls[0]["to"]
    assert calls[0]["subject"] == "OM read: Fwd: Fran-Mar OM"
    assert "headers" not in calls[0]
    assert calls[0]["text"].startswith("Sent in by broker@outside.example.")


async def test_no_address_set_sends_nothing(monkeypatch):
    assert await _send(monkeypatch, _email_row(checks=_CHECKS_OK), to="") == []


async def test_address_is_cleaned_only_on_a_site_match(monkeypatch):
    """Steph 12-14: OM addresses are loose; Oregon's locator writes them out."""
    from app.services.om_reader import OmField
    from app.utils import geocoder

    hits = {
        "51376 Preble Way , La Pine, OR": {"match_addr": "51376 Preble Way, La Pine, OR, 97739",
                                           "addr_type": "PointAddress", "score": 100},
        "Bailey Hill Rd between W 18th & Village": {"match_addr": "Bailey Hill Road & West 18th Avenue",
                                                    "addr_type": "StreetInt", "score": 100},
    }

    async def _geo(q, **kw):
        assert kw.get("use_proxy") is False
        return hits.get(q)

    monkeypatch.setattr(geocoder, "geocode_oregon_address", _geo)
    for printed, want in (("51376 Preble Way | La Pine, OR", "51376 Preble Way, La Pine, OR, 97739"),
                          ("Bailey Hill Rd between W 18th & Village", "Bailey Hill Rd between W 18th & Village")):
        f = OmField(key="address", printed=printed, normalized=printed, state="boxed")
        reading = SimpleNamespace(fields=[f])
        log: list[str] = []
        await task._clean_address(reading, log)
        assert f.normalized == want
        assert log
