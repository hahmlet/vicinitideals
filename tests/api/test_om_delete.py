"""Delete an OM from the inbox, and undo it (FOLLOWUPS 283)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.models.opportunity import Opportunity
from app.services import om_merge
from app.services.om_duplicates import find_earlier
from app.tasks import email_ingest as task
from tests.api.test_email_om_review import _call
from tests.api.test_om_merge import T0, _om
from tests.conftest import seed_opportunity, seed_org

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _post(session, user, row, what):
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/{what}", {})
    await session.refresh(row)
    return resp


async def _rows(session, user):
    return (await _call(session, user, "GET", "/ui/email-inbox/rows", {})).text


async def _repeat(session, org, first, *, days=1):
    again = InboundEmail(
        org_id=org.id, sender_email="steph@example.test", subject="Fwd: OM again", status="duplicate",
        received_at=first.received_at + timedelta(days=days), duplicate_of_id=first.id,
        attachments_meta=[{**first.attachments_meta[0], "proforma_task_id": f"again-{days}"}],
        proforma_task_ids=[f"again-{days}"], reader_notes=[],
    )
    session.add(again)
    await session.commit()
    return again


async def _count(session, row):
    return (await session.execute(select(func.count()).select_from(EmailDealSuggestion).where(
        EmailDealSuggestion.inbound_email_id == row.id))).scalar_one()


async def test_a_deleted_om_leaves_the_list_and_undo_brings_it_back(session):
    org, user = await seed_org(session)
    row = await _om(session, org, acquisition_cost="4200000")
    assert f"/ui/deals/email/{row.id}/delete" in await _rows(session, user)

    resp = await _post(session, user, row, "delete")
    assert resp.status_code == 200 and row.status == "deleted"
    assert 'id="om-undo"' in resp.text and f"/ui/deals/email/{row.id}/restore" in resp.text
    assert f"/ui/deals/email/{row.id}/" not in await _rows(session, user)
    # An old link goes to the inbox, and an old tab cannot make a deal of it.
    for method, url in (("GET", "review"), ("POST", "create-deals")):
        gone = await _call(session, user, method, f"/ui/deals/email/{row.id}/{url}", {})
        assert (gone.status_code, gone.headers["location"]) == (303, "/ui/email-inbox")

    await _post(session, user, row, "delete")  # a second click changes nothing
    back = await _post(session, user, row, "restore")
    assert row.status == "pending_review" and row.merge_info is None
    assert f"/ui/deals/email/{row.id}/review" in back.text
    assert re.search(r'<div id="om-undo"[^>]*></div>', back.text)  # the Undo line is cleared


async def test_deleting_the_first_copy_leaves_its_reading_with_the_other(session):
    """The repeat was never read: its numbers are the first one's."""
    org, user = await seed_org(session)
    first = await _om(session, org, acquisition_cost="4200000", units=[("2BR", 24, 1450.0)])
    mid = await _repeat(session, org, first, days=1)
    last = await _repeat(session, org, first, days=2)
    n = await _count(session, first)

    resp = await _post(session, user, first, "delete")
    await session.refresh(mid)
    await session.refresh(last)
    assert "The other copy keeps its numbers." in resp.text
    assert last.status == "pending_review" and last.duplicate_of_id is None
    assert await _count(session, last) == n and await _count(session, first) == 0
    assert mid.status == "duplicate" and mid.duplicate_of_id == last.id
    assert "$4,200,000" in resp.text
    page = await _call(session, user, "GET", f"/ui/deals/email/{last.id}/review", {})
    assert page.status_code == 200 and last.proforma_task_ids[0] in page.text
    old_link = await _call(session, user, "GET", f"/ui/deals/email/{first.id}/review", {})
    assert old_link.headers["location"] == f"/ui/deals/email/{last.id}/review"

    await _post(session, user, first, "restore")  # back as the repeat
    assert first.status == "duplicate" and first.duplicate_of_id == last.id


async def test_deleting_the_repeat_leaves_the_first_alone(session):
    org, user = await seed_org(session)
    first = await _om(session, org, acquisition_cost="4200000")
    again = await _repeat(session, org, first)
    n = await _count(session, first)
    await _post(session, user, again, "delete")
    await session.refresh(first)
    assert again.status == "deleted" and first.status == "pending_review"
    assert await _count(session, first) == n


async def test_the_deal_stays_and_is_still_recognised(session):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    row = await _om(session, org, status="opportunity_created", opp=opp)
    resp = await _post(session, user, row, "delete")
    assert "Its deal is still there." in resp.text
    assert await session.get(Opportunity, opp.id) is not None
    assert row.opportunity_id == opp.id
    await _post(session, user, row, "restore")
    assert row.status == "opportunity_created"


async def test_a_deleted_file_sent_again_is_read_again(session):
    org, user = await seed_org(session)
    old = await _om(session, org)
    keep = await _om(session, org, at=T0 + timedelta(days=1))
    await om_merge.merge_row(session, keep, old)
    await session.commit()
    files = {r.id: list(r.attachments_meta) for r in (old, keep)}
    new = InboundEmail(org_id=org.id, sender_email="s@example.test", status="processing",
                       received_at=T0 + timedelta(days=5), attachments_meta=[], reader_notes=[])
    session.add(new)
    await session.commit()
    assert (await find_earlier(session, new, files[old.id])).id == keep.id
    resp = await _post(session, user, keep, "delete")
    assert "The older OM merged into it went with it." in resp.text
    # Neither the deleted one nor the one folded under it stands in the way.
    for metas in files.values():
        assert await find_earlier(session, new, metas) is None


async def test_not_while_it_is_being_read_unless_it_is_stuck(session):
    org, user = await seed_org(session)
    now = datetime.now(UTC)
    reading = await _om(session, org, status="processing", at=now - timedelta(minutes=2))
    stuck = await _om(session, org, status="pending", at=now - timedelta(days=2))
    html = await _rows(session, user)
    assert f"/ui/deals/email/{reading.id}/delete" not in html
    assert f"/ui/deals/email/{stuck.id}/delete" in html
    await _post(session, user, reading, "delete")
    await _post(session, user, stuck, "delete")
    assert reading.status == "processing" and stuck.status == "deleted"


async def test_a_job_deleted_while_it_waited_is_not_read(session, monkeypatch):
    org, user = await seed_org(session)
    row = await _om(session, org, status="pending", at=T0)
    await _post(session, user, row, "delete")

    async def _never(*_a, **_k):
        raise AssertionError("read a deleted OM")

    monkeypatch.setattr(task, "_read_job", _never)
    await task._read_job_async(str(row.id))
    await session.refresh(row)
    assert row.status == "deleted"


async def test_another_orgs_om_is_not_found(session):
    org, _user = await seed_org(session)
    _org_b, user_b = await seed_org(session)
    row = await _om(session, org)
    for what in ("delete", "restore"):
        assert (await _post(session, user_b, row, what)).status_code == 404
    assert row.status == "pending_review"
