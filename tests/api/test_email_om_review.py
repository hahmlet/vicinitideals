"""OM check review page and one-click deal (FOLLOWUPS 258).

Covers:
- the review page lists the OM reader's numbers with their page and box,
  pre-fills only found numbers, pre-selects the preset and pre-fills the
  deal name and rent-roll pages
- the page image route draws a staged PDF page, and refuses another org
- create-deals uses the picked deal type and the checked numbers, copies them
  onto the Opportunity, and records the ticks
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.deps import get_db
from app.api.main import app
from app.models.deal import ProjectType, Scenario
from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.models.opportunity import Opportunity
from tests.api.test_email_create_deals import (
    _auth_client_kwargs,
    _FakeRedis,
    _seed_org_and_user,
)
from tests.services.om_fixtures import SAMPLE_OM, make_pdf

pytestmark = pytest.mark.integration

pytest.importorskip("pypdfium2")

TASK = "task-om-1"


async def _seed(session, *, preset: str | None = "value_add"):
    org, user = await _seed_org_and_user(session)
    row = InboundEmail(
        id=uuid.uuid4(),
        org_id=org.id,
        sender_email="steph@example.com",
        subject="Fwd: Brittany Place OM",
        status="pending_review",
        to_address="valueadd@viciniti.deals" if preset else "deals@viciniti.deals",
        preset=preset,
        reader_notes=["Pro forma NOI on p.5 differs from in-place."],
        proforma_task_ids=[TASK],
        attachments_meta=[{"proforma_task_id": TASK, "filename": "OM.pdf", "size_bytes": 2048}],
    )
    session.add(row)
    await session.flush()

    def sug(path, value, state, page=None, printed=None, boxes=None, quote=None):
        session.add(EmailDealSuggestion(
            inbound_email_id=row.id, field_path=path, suggested_value=value,
            source_type="om_reader", printed_value=printed or value, source_state=state,
            source_task_id=TASK if page else None, source_page=page, source_quote=quote,
            source_boxes=boxes,
        ))

    box = [{"x0": 0.23, "y0": 0.11, "x1": 0.34, "y1": 0.136}]
    sug("property_name", "Brittany Place Apartments", "boxed", 1, boxes=box)
    sug("acquisition_cost", "2450000", "boxed", 2, printed="$2,450,000", boxes=box,
        quote="Asking Price: $2,450,000")
    sug("unit_count", "24", "boxed", 2, boxes=box, quote="Units: 24")
    sug("noi", None, "unsourced", printed="$153,125")
    sug("broker_email", "jo@brokers.example", "email", quote="Jo jo@brokers.example")
    sug("rent_roll_pages", "3", "boxed", 3, printed="Rent Roll", boxes=box)
    await session.commit()
    return org, user, row


def _redis(store):
    def _from_url(url, **kwargs):
        return _FakeRedis(store, decode_responses=kwargs.get("decode_responses", False))
    return _from_url


async def _call(session, user, method, url, store, **kw):
    async def _db() -> AsyncGenerator:
        yield session

    app.dependency_overrides[get_db] = _db
    try:
        with patch("redis.from_url", _redis(store)):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                                   **_auth_client_kwargs(user.id)) as client:
                return await client.request(method, url, follow_redirects=False, **kw)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_review_page_shows_sources_and_prefills(session):
    _org, user, row = await _seed(session)
    store = {f"proforma:{TASK}:file": make_pdf(SAMPLE_OM)}
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", store)
    assert resp.status_code == 200, resp.text
    html = resp.text
    # Found numbers are pre-filled; the unsourced NOI is not.
    assert 'name="field_acquisition_cost" value="2450000"' in html
    assert 'name="field_noi" value=""' in html
    assert "Claude read “$153,125”" in html
    # Source buttons carry the page; the page count comes from the PDF.
    assert "p. 2 ✓" in html
    assert 'id="om-page-of">3<' in html
    # Preset pre-selected, deal name and rent-roll pages pre-filled.
    assert '<option value="value_add" selected>' in html
    assert 'value="Brittany Place Apartments"' in html
    assert 'name="rev_pages_0" value="3"' in html
    assert "Pro forma NOI on p.5 differs" in html


@pytest.mark.asyncio
async def test_review_page_without_preset_asks_for_one(session):
    _org, user, row = await _seed(session, preset=None)
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review",
                       {f"proforma:{TASK}:file": make_pdf(SAMPLE_OM)})
    assert resp.status_code == 200
    assert "— pick a deal type —" in resp.text
    assert " selected>" not in resp.text.split('name="deal_type"')[1].split("</select>")[0]


@pytest.mark.asyncio
async def test_page_image_route(session):
    _org, user, row = await _seed(session)
    store = {f"proforma:{TASK}:file": make_pdf(SAMPLE_OM)}
    url = f"/ui/deals/email/{row.id}/om/{TASK}/page/2.png"
    resp = await _call(session, user, "GET", url, store)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content[:4] == b"\x89PNG"
    assert f"proforma:{TASK}:page:2.png" in store  # drawn once, then cached

    assert (await _call(session, user, "GET", f"/ui/deals/email/{row.id}/om/{TASK}/page/9.png",
                        store)).status_code == 404
    assert (await _call(session, user, "GET", f"/ui/deals/email/{row.id}/om/other/page/1.png",
                        store)).status_code == 404
    _org2, stranger = await _seed_org_and_user(session)
    await session.commit()
    assert (await _call(session, stranger, "GET", url, store)).status_code == 404


@pytest.mark.asyncio
async def test_create_deal_uses_preset_and_checked_numbers(session):
    org, user, row = await _seed(session, preset="value_add")
    store: dict = {}
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store, data={
        "deal_type": "new_construction",  # the review-page pick beats the address
        "field_property_name": "Brittany Place Apartments",
        "field_address": "1234 SE Main St, Portland, OR 97214",
        "field_acquisition_cost": "$2,400,000",  # Steph fixed the price
        "field_unit_count": "24",
        "field_noi": "",
        "field_cap_rate": "6.25%",
        "field_broker_email": "jo@brokers.example",
        "field_broker_name": "Jo Broker",
        "checked_acquisition_cost": "1",
        "checked_unit_count": "1",
        "task_id_0": TASK,
        "file_kind_0": "doc",
        "deal_name_0": "Brittany Place Apartments",
        "rev_pages_0": "3",
        "opex_pages_0": "",
    })
    assert resp.status_code == 303, resp.text

    opp = (await session.execute(select(Opportunity).where(Opportunity.org_id == org.id))).scalar_one()
    assert opp.listing_name == "Brittany Place Apartments"
    assert opp.address_raw == "1234 SE Main St, Portland, OR 97214"
    assert Decimal(opp.asking_price) == Decimal("2400000")
    assert opp.units == 24
    assert opp.noi is None  # blank stays blank
    assert Decimal(opp.cap_rate) == Decimal("6.25")
    assert opp.broker_id is not None

    scenario_id = resp.headers["location"].split("/models/")[1].split("/")[0]
    scenario = await session.get(Scenario, uuid.UUID(scenario_id))
    assert ProjectType(scenario.project_type) == ProjectType.new_construction

    session.expunge_all()
    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    assert rows["acquisition_cost"].accepted is True
    assert rows["acquisition_cost"].suggested_value == "$2,400,000"
    assert rows["unit_count"].accepted is True
    assert rows["noi"].accepted is None


@pytest.mark.asyncio
async def test_create_deal_falls_back_to_the_address_preset(session):
    org, user, row = await _seed(session, preset="conversion")
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {}, data={
        "task_id_0": TASK, "file_kind_0": "doc", "deal_name_0": "Brittany Place",
    })
    assert resp.status_code == 303
    scenario_id = resp.headers["location"].split("/models/")[1].split("/")[0]
    scenario = await session.get(Scenario, uuid.UUID(scenario_id))
    assert ProjectType(scenario.project_type) == ProjectType.conversion


@pytest.mark.parametrize("typed", ["1e999999", "NaN", "Infinity", "9" * 40, "abc"])
def test_form_decimal_refuses_silly_numbers(typed):
    from app.api.routers.email_ingest import _form_decimal

    assert _form_decimal(typed) is None


def test_out_of_range_whole_numbers_are_left_unset():
    from types import SimpleNamespace

    from app.api.routers.email_ingest import _apply_om_values

    opp = SimpleNamespace(units=None, year_built=None)
    _apply_om_values(opp, {"unit_count": "5000000", "year_built": "1066"})
    assert opp.units is None and opp.year_built is None
    _apply_om_values(opp, {"unit_count": "24", "year_built": "1978"})
    assert opp.units == 24 and opp.year_built == 1978
