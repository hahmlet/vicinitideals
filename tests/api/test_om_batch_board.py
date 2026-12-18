"""The OM inbox board and batch upload (FOLLOWUPS 272).

Routes covered:
    GET  /ui/email-inbox, /ui/email-inbox/rows
    POST /ui/om-batch, /ui/om-batch/{id}/file, /ui/om-batch/{id}/start
    GET  /ui/deals/email/{id}/review for a split email
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from tests.conftest import seed_org, set_client_auth

pytestmark = pytest.mark.asyncio

_OK = {"version": 1, "second_look": False, "missing": [],
       "checks": [{"key": "noi", "label": "NOI", "outcome": "ties", "severity": "ask", "detail": ""}]}


def _row(org, subject, status, **kw):
    return InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="steph@example.test",
                        subject=subject, status=status, proforma_task_ids=[],
                        attachments_meta=kw.pop("meta", []), reader_notes=[], **kw)


async def test_board_shows_one_row_per_property_not_the_split_email(
    client: AsyncClient, session: AsyncSession
):
    org, user = await seed_org(session)
    parent = _row(org, "Fwd: two OMs", "split")
    session.add(parent)
    await session.flush()
    done = _row(org, "1 A St", "pending_review", parent_id=parent.id, om_checks=_OK,
                meta=[{"filename": "A_OM.pdf"}])
    reading = _row(org, "2 B Ave", "processing", parent_id=parent.id)
    session.add_all([done, reading])
    await session.flush()
    session.add(EmailDealSuggestion(inbound_email_id=done.id, field_path="acquisition_cost",
                                    suggested_value="3250000", source_type="om_reader"))
    session.add(EmailDealSuggestion(inbound_email_id=done.id, field_path="address",
                                    suggested_value="110 NW 15th Ave, Gresham", source_type="om_reader"))
    await session.commit()
    set_client_auth(client, user.id)

    resp = await client.get("/ui/email-inbox")
    assert resp.status_code == 200
    html = resp.text
    assert f"/ui/deals/email/{parent.id}/review" not in html
    assert f"/ui/deals/email/{done.id}/review" in html
    assert f"/ui/deals/email/{reading.id}/review" in html
    assert "110 NW 15th Ave, Gresham" in html and "$3,250,000" in html
    assert "Complete" in html and "Reading" in html
    assert "in “Fwd: two OMs”" in html
    assert "A_OM.pdf" in html
    assert 'id="om-drop"' in html
    assert 'hx-trigger="every 5s"' in html  # one job still reading

    reading.status = "pending_review"
    await session.commit()
    rows = await client.get("/ui/email-inbox/rows")
    assert rows.status_code == 200
    assert 'id="om-board"' in rows.text
    assert "every 5s" not in rows.text  # nothing left reading: refresh stops


async def test_split_email_review_link_goes_to_the_board(client: AsyncClient, session: AsyncSession):
    org, user = await seed_org(session)
    parent = _row(org, "Fwd: two OMs", "split")
    session.add(parent)
    await session.commit()
    set_client_auth(client, user.id)
    resp = await client.get(f"/ui/deals/email/{parent.id}/review", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/ui/email-inbox"


class _R:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value


async def test_upload_stages_each_file_then_queues_the_batch(
    client: AsyncClient, session: AsyncSession, monkeypatch
):
    import redis

    from app.tasks import email_ingest as task

    org, user = await seed_org(session)
    set_client_auth(client, user.id)
    r = _R()
    monkeypatch.setattr(redis, "from_url", lambda *a, **k: r)
    queued: list[str] = []
    monkeypatch.setattr(task.process_om_upload, "delay", lambda pid: queued.append(pid))

    batch = (await client.post("/ui/om-batch")).json()
    bid = batch["id"]
    for name in ("A_OM.pdf", "B_OM.pdf"):
        resp = await client.post(f"/ui/om-batch/{bid}/file",
                                 files={"file": (name, b"%PDF-1.4 " + name.encode(), "application/pdf")})
        assert resp.status_code == 200, resp.text
    bad = await client.post(f"/ui/om-batch/{bid}/file",
                            files={"file": ("notes.docx", b"x", "application/octet-stream")})
    assert bad.status_code == 400

    started = await client.post(f"/ui/om-batch/{bid}/start")
    assert started.status_code == 200 and started.json()["files"] == 2
    assert queued == [bid]

    row = await session.get(InboundEmail, uuid.UUID(bid))
    await session.refresh(row)
    assert row.source == "upload" and row.org_id == org.id
    assert row.subject == "Upload of 2 files"
    assert [m["filename"] for m in row.attachments_meta] == ["A_OM.pdf", "B_OM.pdf"]
    tid = row.attachments_meta[0]["proforma_task_id"]
    assert r.store[f"proforma:{tid}:file"] == b"%PDF-1.4 A_OM.pdf"

    again = await client.post(f"/ui/om-batch/{bid}/start")
    assert again.status_code == 409  # started once only


async def test_another_orgs_upload_is_not_found(client: AsyncClient, session: AsyncSession):
    org_a, _user_a = await seed_org(session)
    _org_b, user_b = await seed_org(session)
    theirs = _row(org_a, "Upload", "pending", source="upload")
    session.add(theirs)
    await session.commit()
    set_client_auth(client, user_b.id)
    resp = await client.post(f"/ui/om-batch/{theirs.id}/file",
                             files={"file": ("a.pdf", b"%PDF", "application/pdf")})
    assert resp.status_code == 404
    assert (await client.post(f"/ui/om-batch/{theirs.id}/start")).status_code == 404


async def test_a_repeat_links_to_the_first_and_can_be_read_anyway(
    client: AsyncClient, session: AsyncSession, monkeypatch
):
    import redis

    from app.tasks import email_ingest as task

    org, user = await seed_org(session)
    set_client_auth(client, user.id)
    first = _row(org, "Fwd: OM", "pending_review", om_checks=_OK)
    session.add(first)
    await session.flush()
    session.add(EmailDealSuggestion(inbound_email_id=first.id, field_path="address",
                                    suggested_value="110 NW 15th Ave, Gresham", source_type="om_reader"))
    again = _row(org, "Fwd: OM again", "duplicate", duplicate_of_id=first.id,
                 meta=[{"filename": "OM.pdf", "proforma_task_id": "t1", "sha256": "aa"}])
    again.proforma_task_ids = ["t1"]
    session.add(again)
    await session.commit()

    html = (await client.get("/ui/email-inbox/rows")).text
    assert "Already sent" in html and "open that one" in html
    assert html.count(">110 NW 15th Ave, Gresham</a>") == 2  # the repeat shows what the first one read
    assert "every 5s" not in html

    resp = await client.get(f"/ui/deals/email/{again.id}/review", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/ui/deals/email/{first.id}/review"

    r = _R()
    monkeypatch.setattr(redis, "from_url", lambda *a, **k: r)
    queued: list[str] = []
    monkeypatch.setattr(task.read_om_job, "delay", queued.append)
    gone = await client.post(f"/ui/deals/email/{again.id}/read-anyway")
    assert "no longer held" in gone.text and queued == []

    r.set("proforma:t1:filename", b"OM.pdf")
    read = await client.post(f"/ui/deals/email/{again.id}/read-anyway")
    assert read.status_code == 200 and "Waiting" in read.text
    await client.post(f"/ui/deals/email/{again.id}/read-anyway")  # a second click
    assert queued == [str(again.id)]

    _org_b, user_b = await seed_org(session)
    await session.commit()
    set_client_auth(client, user_b.id)
    assert (await client.post(f"/ui/deals/email/{again.id}/read-anyway")).status_code == 404


async def test_the_same_file_dropped_twice_is_kept_once(
    client: AsyncClient, session: AsyncSession, monkeypatch
):
    import redis

    org, user = await seed_org(session)
    set_client_auth(client, user.id)
    monkeypatch.setattr(redis, "from_url", lambda *a, **k: _R())
    bid = (await client.post("/ui/om-batch")).json()["id"]
    for name in ("OM.pdf", "OM (1).pdf"):
        resp = await client.post(f"/ui/om-batch/{bid}/file",
                                 files={"file": (name, b"%PDF same", "application/pdf")})
        assert resp.status_code == 200
    row = await session.get(InboundEmail, uuid.UUID(bid))
    await session.refresh(row)
    assert [m["filename"] for m in row.attachments_meta] == ["OM.pdf"]
