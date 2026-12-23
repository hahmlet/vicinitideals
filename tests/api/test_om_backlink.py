"""The deal builder's link back to the OM import a deal was made from."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest

from app.models.email_ingest import InboundEmail
from app.models.project import Project
from tests.api.test_email_om_review import _call
from tests.conftest import seed_deal_model, seed_opportunity, seed_org

pytestmark = pytest.mark.integration


def _job(org_id, opportunity_id, *, day=1, **extra) -> InboundEmail:
    values = {
        "id": uuid.uuid4(),
        "org_id": org_id,
        "opportunity_id": opportunity_id,
        "sender_email": "steph@example.com",
        "status": "opportunity_created",
        "received_at": dt.datetime(2026, 12, day, tzinfo=dt.UTC),
    }
    values.update(extra)
    return InboundEmail(**values)


async def _property(session, scenario, opp, name="Main Project") -> Project:
    project = Project(id=uuid.uuid4(), scenario_id=scenario.id, opportunity_id=opp.id, name=name)
    session.add(project)
    await session.flush()
    return project


async def _deal(session):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    scenario = await seed_deal_model(session, opp, user)
    project = await _property(session, scenario, opp)
    return org, user, opp, scenario, project


async def _page(session, user, scenario, project) -> str:
    await session.commit()
    url = f"/models/{scenario.id}/builder?module=timeline&project={project.id}"
    resp = await _call(session, user, "GET", url, {})
    assert resp.status_code == 200, resp.text
    return resp.text


@pytest.mark.asyncio
async def test_a_deal_made_from_an_om_links_back_to_the_creating_email(session):
    org, user, opp, scenario, project = await _deal(session)
    made = _job(org.id, opp.id, day=2)
    # Neither a copy sent earlier nor a later OM on the same property wins.
    later = _job(org.id, opp.id, day=3)
    session.add_all([made, later])
    await session.flush()
    copy = _job(org.id, opp.id, day=1, status="duplicate", duplicate_of_id=made.id)
    session.add(copy)

    html = await _page(session, user, scenario, project)

    assert f'href="/ui/deals/email/{made.id}/review"' in html
    assert "From the OM email" in html
    assert str(later.id) not in html and str(copy.id) not in html


@pytest.mark.asyncio
async def test_an_uploaded_om_says_upload_and_an_alternate_scenario_has_the_link(session):
    org, user, opp, _scenario, _project = await _deal(session)
    job = _job(org.id, opp.id, source="upload")
    session.add(job)
    alternate = await seed_deal_model(session, opp, user, name="Pro forma")
    alt_project = await _property(session, alternate, opp)

    html = await _page(session, user, alternate, alt_project)

    assert f'href="/ui/deals/email/{job.id}/review"' in html
    assert "From the OM upload" in html


@pytest.mark.asyncio
async def test_no_link_without_an_om_or_when_one_was_only_merged_in(session):
    org, user, opp, scenario, project = await _deal(session)
    assert "om-backlink" not in await _page(session, user, scenario, project)

    session.add(_job(org.id, opp.id, merge_info={"deal": {"opportunity_id": str(opp.id)}}))

    assert "om-backlink" not in await _page(session, user, scenario, project)


@pytest.mark.asyncio
async def test_another_orgs_om_is_never_linked(session):
    _org, user, opp, scenario, project = await _deal(session)
    other_org, _ = await seed_org(session)
    job = _job(other_org.id, opp.id)
    session.add(job)

    html = await _page(session, user, scenario, project)

    assert "om-backlink" not in html and str(job.id) not in html
