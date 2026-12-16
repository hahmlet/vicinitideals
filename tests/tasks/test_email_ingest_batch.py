"""OM batches in the email task (FOLLOWUPS 272).

- two or more PDFs are sorted by property; several properties become child
  jobs and the email itself is marked split
- one PDF, or one property, is read as before on the row itself
- a failed sorting call falls back to one job per PDF
- the one reply to a split email goes out once, after every job is done,
  and never for an upload
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.email_ingest import InboundEmail
from app.tasks import email_ingest as task
from tests.conftest import seed_org
from tests.services.om_fixtures import SAMPLE_OM, make_pdf

pytestmark = pytest.mark.asyncio

STEPH = "steph@example.test"


class _R:
    def __init__(self, store=None):
        self.store = dict(store or {})

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value


def _client(reply_text=None, error=None):
    sent: list[dict] = []

    class _Stream:
        def __enter__(self):
            if error:
                raise error
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return SimpleNamespace(stop_reason="end_turn",
                                   content=[SimpleNamespace(type="text", text=reply_text)])

    def _stream(**kwargs):
        sent.append(kwargs)
        return _Stream()

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=_stream))), sent


async def _parent(session, names, *, source="email"):
    org, _user = await seed_org(session)
    pdf = make_pdf(SAMPLE_OM)
    r = _R()
    meta = []
    for i, name in enumerate(names):
        tid = f"t{i}-{uuid.uuid4().hex[:6]}"
        r.set(f"proforma:{tid}:file", pdf)
        meta.append({"filename": name, "proforma_task_id": tid})
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email=STEPH, subject="Fwd: OMs",
                       status="processing", proforma_task_ids=[], attachments_meta=meta,
                       reader_notes=[], source=source, preset="acquisition_stabilized")
    session.add(row)
    await session.commit()
    return row, r, meta


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setattr(task.settings, "anthropic_api_key", "test-key")


async def test_several_properties_become_child_jobs(session, keyed):
    row, r, meta = await _parent(session, ["A_OM.pdf", "B_OM.pdf", "A_T12.pdf", "A_model.xlsx"])
    client, sent = _client("property | 1 A St | 1, 3, 4\nproperty | 2 B Ave | 2\n")
    log: list[str] = []
    children = await task._split(session, row, meta, r, log, client=client)
    assert children is not None and len(children) == 2
    assert row.status == "split"
    a, b = children
    assert a.subject == "1 A St" and b.subject == "2 B Ave"
    assert [m["filename"] for m in a.attachments_meta] == ["A_OM.pdf", "A_T12.pdf", "A_model.xlsx"]
    assert a.proforma_task_ids == [meta[0]["proforma_task_id"], meta[2]["proforma_task_id"],
                                   meta[3]["proforma_task_id"]]
    assert all(c.parent_id == row.id and c.status == "pending" and c.preset == row.preset
               for c in children)
    assert all(c.body_text is None for c in children)
    stored = (await session.execute(
        select(InboundEmail).where(InboundEmail.parent_id == row.id)
    )).scalars().all()
    assert len(stored) == 2
    assert any("Batch grouping reply" in line for line in log)


async def test_one_pdf_is_read_as_before_without_asking(session, keyed):
    row, r, meta = await _parent(session, ["OM.pdf", "model.xlsx"])
    client, sent = _client("never used")
    assert await task._split(session, row, meta, r, [], client=client) is None
    assert sent == [] and row.status == "processing"


async def test_one_property_in_several_pdfs_is_read_together(session, keyed):
    row, r, meta = await _parent(session, ["OM.pdf", "T12.pdf"])
    client, _sent = _client("property | Fran-Mar | 1, 2\n")
    assert await task._split(session, row, meta, r, [], client=client) is None
    assert row.status == "processing"


async def test_a_failed_sorting_call_gives_one_job_per_pdf(session, keyed):
    row, r, meta = await _parent(session, ["a.pdf", "b.pdf", "c.pdf"])
    client, _sent = _client(error=RuntimeError("overloaded"))
    log: list[str] = []
    children = await task._split(session, row, meta, r, log, client=client)
    assert [c.subject for c in children] == ["a.pdf", "b.pdf", "c.pdf"]
    assert any("one job per PDF" in line for line in log)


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


@pytest.fixture
def mail(monkeypatch):
    import httpx

    post = _Post()
    monkeypatch.setattr(task.settings, "resend_api_key", "k")
    monkeypatch.setattr(task.settings, "om_notify_to", STEPH)
    monkeypatch.setattr(httpx, "AsyncClient", post)
    return post


async def _split_parent(session, *, source="email"):
    org, _user = await seed_org(session)
    parent = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email=STEPH,
                          subject="Fwd: two OMs", status="split", proforma_task_ids=[],
                          attachments_meta=[], reader_notes=[], source=source,
                          message_id="<fwd-9@mail.example>")
    session.add(parent)
    await session.flush()
    kids = [
        InboundEmail(id=uuid.uuid4(), org_id=org.id, parent_id=parent.id, sender_email=STEPH,
                     subject=s, status=st, proforma_task_ids=[], attachments_meta=[],
                     reader_notes=[], source=source)
        for s, st in (("1 A St", "pending_review"), ("2 B Ave", "processing"))
    ]
    session.add_all(kids)
    await session.commit()
    return parent, kids


async def test_the_reply_waits_for_every_job_then_goes_once(session, mail):
    parent, kids = await _split_parent(session)
    await task._finish_batch(parent.id)
    assert mail.calls == []  # one job still reading

    kids[1].status = "failed"
    kids[1].error_message = "boom"
    await session.commit()
    await task._finish_batch(parent.id)
    assert len(mail.calls) == 1
    sent = mail.calls[0]
    assert sent["to"] == [STEPH]
    assert sent["subject"] == "Re: Fwd: two OMs"
    assert sent["headers"] == {"In-Reply-To": "<fwd-9@mail.example>",
                               "References": "<fwd-9@mail.example>"}
    assert "Read 2 properties from this email:" in sent["text"]
    assert "could not be read (boom)" in sent["text"]

    await task._finish_batch(parent.id)
    assert len(mail.calls) == 1  # never twice


async def test_an_upload_sends_no_email(session, mail):
    parent, kids = await _split_parent(session, source="upload")
    kids[1].status = "pending_review"
    await session.commit()
    await task._finish_batch(parent.id)
    assert mail.calls == []
    await session.refresh(parent)
    assert parent.notified_at is not None


async def test_a_child_job_reads_then_closes_its_batch(session, monkeypatch, mail):
    import redis

    parent, kids = await _split_parent(session)
    monkeypatch.setattr(redis, "from_url", lambda *a, **k: _R())
    monkeypatch.setattr(task.settings, "anthropic_api_key", "")

    async def _no_llm(subject, body, log=None):
        return task.ExtractedDealInfo()

    monkeypatch.setattr(task, "_extract_deal_info", _no_llm)
    await task._read_job_async(str(kids[1].id))
    await session.refresh(kids[1])
    assert kids[1].status == "pending_review"
    assert len(mail.calls) == 1 and "Read 2 properties" in mail.calls[0]["text"]
