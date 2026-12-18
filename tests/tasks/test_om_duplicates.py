"""The same OM sent twice, and two versions of one OM in a batch (FOLLOWUPS 275).

- a file an earlier job already read is not read again; the row points to it
- a failed, unread, deleted or other-org job never blocks a new try
- an OM sent again with a file it did not have before is read, both together
- the older version in a batch is set aside: never read, never matched
- the one reply names repeats with the first one's link
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.models.opportunity import Opportunity
from app.services import om_duplicates
from app.tasks import email_ingest as task
from tests.conftest import seed_org
from tests.services.om_fixtures import SAMPLE_OM, make_pdf
from tests.tasks.test_email_ingest_batch import _R, _client, mail  # noqa: F401

pytestmark = pytest.mark.asyncio

STEPH = "steph@example.test"
T0 = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)


def _meta(name, sha, **kw):
    return {"filename": name, "proforma_task_id": f"t-{uuid.uuid4().hex[:8]}", "sha256": sha, **kw}


def _job(org, metas, *, status="pending_review", at=T0, **kw):
    return InboundEmail(
        id=uuid.uuid4(), org_id=org.id, sender_email=STEPH, subject=kw.pop("subject", "Fwd: OM"),
        status=status, received_at=at, attachments_meta=metas, reader_notes=[],
        proforma_task_ids=[m["proforma_task_id"] for m in metas], **kw,
    )


async def _read(session, job, address="1 A St"):
    """Add the job with a reading on it."""
    session.add(job)
    await session.flush()
    session.add(EmailDealSuggestion(inbound_email_id=job.id, field_path="address",
                                    suggested_value=address, source_type="om_reader"))
    await session.commit()
    return job


async def test_the_same_file_is_found_and_the_row_parked(session):
    org, _ = await seed_org(session)
    first = await _read(session, _job(org, [_meta("OM.pdf", "aa")]))
    again = _job(org, [_meta("renamed.pdf", "aa")], status="processing", at=T0 + timedelta(days=3))
    session.add(again)
    await session.commit()
    r = _R({f"proforma:{again.proforma_task_ids[0]}:file": b"%PDF"})

    log: list[str] = []
    found = await task._already_sent(session, again, again.attachments_meta, r, log)
    assert found.id == first.id
    assert again.status == "duplicate" and again.duplicate_of_id == first.id
    # The first one's PDF is put back, for a review page older than 7 days.
    assert r.store[f"proforma:{first.proforma_task_ids[0]}:file"] == b"%PDF"
    # And never the other way round: the first is not a repeat of the second.
    assert await om_duplicates.find_earlier(session, first, first.attachments_meta) is None


@pytest.mark.parametrize("why", ["changed", "failed", "unread", "deal_deleted", "never_started", "other_org"])
async def test_what_never_blocks_a_new_reading(session, why):
    org, _ = await seed_org(session)
    other, _ = await seed_org(session)
    first = _job(other if why == "other_org" else org, [_meta("OM.pdf", "aa")],
                 status={"failed": "failed", "deal_deleted": "opportunity_created",
                         "never_started": "pending"}.get(why, "pending_review"))
    if why == "unread":  # the reader failed: parked for review with nothing read
        session.add(first)
    else:
        await _read(session, first)
    again = _job(org, [_meta("OM.pdf", "bb" if why == "changed" else "aa")],
                 status="processing", at=T0 + timedelta(hours=1))
    session.add(again)
    await session.commit()
    assert await om_duplicates.find_earlier(session, again, again.attachments_meta) is None


async def test_one_with_a_deal_counts(session):
    org, _ = await seed_org(session)
    opp = Opportunity(org_id=org.id, name="Fran-Mar", source="manual", source_id=uuid.uuid4().hex, source_url="")
    session.add(opp)
    await session.flush()
    first = await _read(session, _job(org, [_meta("OM.pdf", "aa")], status="opportunity_created",
                                      opportunity_id=opp.id))
    again = _job(org, [_meta("OM.pdf", "aa")], status="processing", at=T0 + timedelta(hours=1))
    session.add(again)
    await session.commit()
    found = await om_duplicates.find_earlier(session, again, again.attachments_meta)
    assert found is not None and found.id == first.id


async def test_a_new_file_beside_an_old_one_is_read(session):
    org, _ = await seed_org(session)
    await _read(session, _job(org, [_meta("OM.pdf", "aa")]))
    again = _job(org, [_meta("OM.pdf", "aa"), _meta("T12.pdf", "cc")], status="processing",
                 at=T0 + timedelta(hours=1))
    session.add(again)
    await session.commit()
    assert await om_duplicates.find_earlier(session, again, again.attachments_meta) is None


async def test_an_older_version_set_aside_was_never_read(session):
    org, _ = await seed_org(session)
    await _read(session, _job(org, [_meta("new.pdf", "bb"), _meta("old.pdf", "aa", superseded=True)]))
    again = _job(org, [_meta("old.pdf", "aa")], status="processing", at=T0 + timedelta(hours=1))
    session.add(again)
    await session.commit()
    assert await om_duplicates.find_earlier(session, again, again.attachments_meta) is None


async def _batch(session, org, shas, *, source="email"):
    pdf = make_pdf(SAMPLE_OM)
    metas = [_meta(f"{s}.pdf", s) for s in shas]
    r = _R({f"proforma:{m['proforma_task_id']}:file": pdf for m in metas})
    row = _job(org, metas, status="processing", at=T0 + timedelta(days=1), subject="Fwd: OMs", source=source)
    session.add(row)
    await session.commit()
    return row, r


async def test_a_batch_reads_only_what_is_new(session, monkeypatch):
    monkeypatch.setattr(task.settings, "anthropic_api_key", "k")
    org, _ = await seed_org(session)
    first = await _read(session, _job(org, [_meta("OM.pdf", "aa")]))
    row, r = await _batch(session, org, ["aa", "bb"])
    client, _sent = _client("property | 1 A St | 1\nproperty | 2 B Ave | 2\n")
    a, b = await task._split(session, row, row.attachments_meta, r, [], client=client)
    assert (a.status, a.duplicate_of_id) == ("duplicate", first.id)
    assert (b.status, b.duplicate_of_id) == ("pending", None)

    queued: list[str] = []
    monkeypatch.setattr(task.read_om_job, "delay", queued.append)
    await task._start_jobs(row, [a, b])
    assert queued == [str(b.id)]


async def test_a_batch_of_repeats_alone_still_gets_its_reply(session, monkeypatch, mail):  # noqa: F811
    monkeypatch.setattr(task.settings, "anthropic_api_key", "k")
    org, _ = await seed_org(session)
    one = await _read(session, _job(org, [_meta("OM.pdf", "aa")]), "1 A St")
    two = await _read(session, _job(org, [_meta("OM2.pdf", "bb")]), "2 B Ave")
    row, r = await _batch(session, org, ["aa", "bb"])
    client, _sent = _client("property | x | 1\nproperty | y | 2\n")
    children = await task._split(session, row, row.attachments_meta, r, [], client=client)
    await task._start_jobs(row, children)
    assert len(mail.calls) == 1
    text = mail.calls[0]["text"]
    assert text.startswith("Read 0 properties from this email; 2 already sent before:")
    for first, where in ((one, "1 A St"), (two, "2 B Ave")):
        assert f"{where}: already sent Dec 12, not read again." in text
        assert f"/ui/deals/email/{first.id}/review" in text


async def test_the_older_version_in_one_property_is_not_read(session, monkeypatch):
    monkeypatch.setattr(task.settings, "anthropic_api_key", "k")
    org, _ = await seed_org(session)
    row, r = await _batch(session, org, ["march", "june", "t12"])
    client, sent = _client("property | 1 A St | 1, 2, 3 | older: 1\n")
    assert await task._split(session, row, row.attachments_meta, r, [], client=client) is None
    await session.refresh(row)  # the mark reached the database
    assert [m.get("superseded", False) for m in row.attachments_meta] == [True, False, False]
    assert sorted(n for _t, n, _d in task._staged_pdfs(row.attachments_meta, r)) == ["june.pdf", "t12.pdf"]
    assert " pages" in sent[0]["messages"][0]["content"][-1]["text"]
    subject, body = task.ready_email(row, task.ExtractedDealInfo())
    assert "An older version came with it and was not read: march.pdf." in body


async def test_an_older_version_in_a_batch_stays_on_its_own_property(session, monkeypatch):
    monkeypatch.setattr(task.settings, "anthropic_api_key", "k")
    org, _ = await seed_org(session)
    row, r = await _batch(session, org, ["march", "other", "june"])
    client, _sent = _client("property | 1 A St | 1, 3 | older: 1\nproperty | 2 B Ave | 2\n")
    a, b = await task._split(session, row, row.attachments_meta, r, [], client=client)
    assert a.proforma_task_ids == [row.attachments_meta[2]["proforma_task_id"]]
    assert om_duplicates.older_files(a.attachments_meta) == ["march.pdf"]
    assert om_duplicates.older_files(b.attachments_meta) == []


async def test_a_single_repeat_emails_the_first_ones_link(session, mail):  # noqa: F811
    org, _ = await seed_org(session)
    first = await _read(session, _job(org, [_meta("OM.pdf", "aa")]))
    again = _job(org, [_meta("OM.pdf", "aa")], status="duplicate", at=T0 + timedelta(days=1),
                 duplicate_of_id=first.id)
    session.add(again)
    await session.commit()
    await task._notify_duplicate(session, again, first)
    assert "Already sent Dec 12: 1 A St." in mail.calls[0]["text"]
    assert f"/ui/deals/email/{first.id}/review" in mail.calls[0]["text"]
