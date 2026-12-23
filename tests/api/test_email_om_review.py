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
from app.models.broker import Broker, OpportunityBroker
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
        reader_notes=[
            "Pro forma NOI on p.5 differs from in-place.",
            {"text": "The name is spelled two ways.", "pins": [
                {"task_id": TASK, "page": 1, "quote": "Brittany Place",
                 "boxes": [{"x0": 0.1, "y0": 0.08, "x1": 0.4, "y1": 0.1}]},
                {"task_id": TASK, "page": 3, "quote": "Rent Roll", "boxes": []},
            ]},
        ],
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
    sug("broker2_name", "Zack Ostrom", "boxed", 1, boxes=box)
    sug("broker2_email", "zack@brokers.example", "boxed", 1, boxes=box)
    # Line items (FOLLOWUPS 264): one found unit line, one found and one
    # not-found expense line.
    unit = '{"name": "2BR/1BA", "count": 24, "sqft": 890.0, "rent": 1450.0}'
    taxes = '{"label": "Real Estate Taxes", "amount": 30398.0, "category": "Real Estate Taxes"}'
    reserves = '{"label": "Reserves", "amount": 5400.0, "category": "CapEx Reserve"}'
    sug("om_unit_1", unit, "boxed", 3, printed=unit, boxes=box)
    sug("om_expense_1", taxes, "boxed", 3, printed=taxes, boxes=box)
    sug("om_expense_2", None, "quoted", 3, printed=reserves)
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
    # Found numbers are pre-filled ($ and commas, Steph 12-14). This NOI was
    # stored before every value read was filled in, so it stays blank.
    assert 'name="field_acquisition_cost" value="$2,450,000"' in html
    assert 'name="field_noi" value=""' in html
    # Source buttons carry the page; the page count comes from the PDF.
    assert "p. 2 ✓" in html
    # The whole OM is on the page, every page labelled with its number.
    for n in (1, 2, 3):
        assert f"Page {n} of 3" in html
        assert f"/om/{TASK}/page/{n}.png" in html
    # Counted once in the PDF sandbox, then kept beside the file.
    assert store[f"proforma:{TASK}:page_count"] == b"3"
    # Brokers: the second broker the OM names is offered, ticked to go on.
    assert 'name="field_broker2_name" value="Zack Ostrom"' in html
    assert 'name="broker_on_2" value="1"\n                 checked' in html
    assert "Add a broker by hand" in html  # broker 3 was not found
    # Notes: each one must be kept or dismissed; cited pages are buttons.
    assert 'name="note_0" value="keep" required' in html
    assert 'name="note_1" value="dismiss" required' in html
    assert "The name is spelled two ways." in html
    assert 'onclick="omFromButton(this)">p. 3</button>' in html
    # Preset pre-selected, deal name pre-filled; no pages boxes, since the
    # OM's own lines are the import (Steph 12-14).
    assert '<option value="value_add" selected>' in html
    assert 'value="Brittany Place Apartments"' in html
    assert 'name="deal_name_0"' in html
    assert 'name="rev_pages_0"' not in html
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
async def test_a_page_that_cannot_be_drawn_safely_is_refused_politely(session):
    """A damaged PDF is drawn in the PDF sandbox; it fails there, not here."""
    _org, user, row = await _seed(session)
    store = {f"proforma:{TASK}:file": b"%PDF-1.4 damaged"}
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/om/{TASK}/page/1.png", store)
    assert resp.status_code == 422
    assert f"proforma:{TASK}:page:1.png" not in store
    review = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", store)
    assert review.status_code == 200  # the review page still opens, without a page count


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
        "field_broker_phone": "503-555-0199",
        "broker_on_1": "1", "broker_role_1": "listing",
        "field_broker2_name": "Zack Ostrom",
        "field_broker2_email": "zack@brokers.example",
        "broker_on_2": "1", "broker_role_2": "co_listing",
        "field_broker3_name": "No Email Person",
        "field_broker3_email": "",
        "broker_on_3": "1",
        "note_0": "dismiss",
        "note_1": "keep",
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
    # Kept note is on the deal with the pages it cites; the dismissed one is not.
    assert "The name is spelled two ways. (OM p. 1, 3)" in opp.notes
    assert "Pro forma NOI" not in opp.notes
    links = (await session.execute(
        select(OpportunityBroker).where(OpportunityBroker.opportunity_id == opp.id)
    )).scalars().all()
    brokers = {b.id: b for b in (await session.execute(select(Broker))).scalars()}
    on_deal = {(brokers[link.broker_id].email, link.role) for link in links}
    assert on_deal == {("jo@brokers.example", "listing"), ("zack@brokers.example", "co_listing")}
    assert brokers[opp.broker_id].email == "jo@brokers.example"
    assert brokers[opp.broker_id].phone == "503-555-0199"

    scenario_id = resp.headers["location"].split("/models/")[1].split("/")[0]
    scenario = await session.get(Scenario, uuid.UUID(scenario_id))
    assert ProjectType(scenario.project_type) == ProjectType.new_construction

    session.expunge_all()
    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    assert rows["acquisition_cost"].accepted is True
    assert rows["acquisition_cost"].suggested_value == "2400000"
    assert rows["unit_count"].accepted is True
    assert rows["noi"].accepted is None
    email_after = await session.get(InboundEmail, row.id)
    assert [n["decision"] for n in email_after.reader_notes] == ["dismiss", "keep"]


@pytest.mark.asyncio
async def test_create_deal_refuses_until_every_note_is_settled(session):
    org, user, row = await _seed(session)
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {}, data={
        "field_property_name": "Brittany Place Apartments",
        "note_0": "keep",  # note_1 left open
        "task_id_0": TASK, "file_kind_0": "doc", "deal_name_0": "Brittany Place",
    })
    assert resp.status_code == 400
    assert "Keep or dismiss every note" in resp.text
    assert (await session.execute(select(Opportunity).where(Opportunity.org_id == org.id))).first() is None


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


async def test_a_typed_non_number_never_replaces_what_the_om_said(session):
    from app.api.routers.email_ingest import _record_checks

    _org, _user, row = await _seed(session)
    where = (EmailDealSuggestion.inbound_email_id == row.id, EmailDealSuggestion.field_path == "acquisition_cost")
    said = (await session.execute(select(EmailDealSuggestion).where(*where))).scalar_one()
    before = said.suggested_value
    for typed in ("1e999999", "call broker"):
        await _record_checks(session, row.id, {
            "checked_acquisition_cost": "1", "field_acquisition_cost": typed,
        })
        assert said.accepted is True
        assert said.suggested_value == before


def test_out_of_range_whole_numbers_are_left_unset():
    from types import SimpleNamespace

    from app.api.routers.email_ingest import _apply_om_values

    opp = SimpleNamespace(units=None, year_built=None)
    _apply_om_values(opp, {"unit_count": "5000000", "year_built": "1066"})
    assert opp.units is None and opp.year_built is None
    _apply_om_values(opp, {"unit_count": "24", "year_built": "1978"})
    assert opp.units == 24 and opp.year_built == 1978


async def _create_from_review(session, store):
    """Press Create on the seeded review and return (user, scenario id)."""
    org, user, row = await _seed(session)
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store, data={
        "field_property_name": "Brittany Place Apartments",
        "note_0": "keep", "note_1": "keep",
        "task_id_0": TASK, "file_kind_0": "doc", "deal_name_0": "Brittany Place",
        "rev_pages_0": "3", "opex_pages_0": "4",
    })
    assert resp.status_code == 303, resp.text
    scenario_id = resp.headers["location"].split("/models/")[1].split("/")[0]
    store[f"proforma:{TASK}:file"] = b"%PDF-1.4 staged"
    store[f"proforma:{TASK}:filename"] = b"OM.pdf"
    store[f"proforma:{TASK}:file_hash"] = b"c" * 64
    store[f"proforma:{TASK}:org_id"] = str(org.id).encode()
    return user, scenario_id


@pytest.mark.asyncio
async def test_import_after_create_reuses_a_finished_reading(session):
    """The same OM already read by the local model opens its result at once
    instead of a second multi-minute run (Fran-Mar 2026-12-12)."""
    store: dict = {}
    user, scenario_id = await _create_from_review(session, store)
    store["proforma:filehash:" + "c" * 64 + ":result"] = (
        b'{"unit_types": [{"name": "2BR", "count": 20, "avg_sqft": 890, '
        b'"avg_monthly_rent": 1550, "confidence": 1.0}], "expense_lines": [], "warnings": []}'
    )
    with patch("app.tasks.celery_app.celery_app.send_task") as send:
        resp = await _call(session, user, "GET",
                           f"/ui/models/{scenario_id}/proforma-from-staged?task_id={TASK}", store)
    assert resp.status_code == 200
    assert "proforma-confirm" in resp.text
    assert not send.called
    assert store[f"proforma:{TASK}:result"]
    assert store[f"scenario:{scenario_id}:last_proforma_hash"] == b"c" * 64


@pytest.mark.asyncio
async def test_import_after_create_runs_and_remembers_the_file(session):
    store: dict = {}
    user, scenario_id = await _create_from_review(session, store)
    with patch("app.tasks.celery_app.celery_app.send_task") as send:
        resp = await _call(session, user, "GET",
                           f"/ui/models/{scenario_id}/proforma-from-staged?task_id={TASK}", store)
    assert resp.status_code == 200
    assert "proforma-status" in resp.text
    assert send.call_args.kwargs["kwargs"]["revenue_pages"] == [2]
    # A later Back reopens this file's result once the reading finishes.
    assert store[f"scenario:{scenario_id}:last_proforma_hash"] == b"c" * 64



@pytest.mark.asyncio
async def test_review_page_lists_unit_and_expense_lines(session):
    _org, user, row = await _seed(session)
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    body = resp.text
    assert "Rent roll and expenses" in body
    assert 'name="om_unit_1__name" value="2BR/1BA"' in body
    assert 'name="om_unit_1__on" value="1" checked' in body
    assert 'name="om_expense_1__amount" value="$30,398"' in body
    # Amount not found on its page: shown, but unticked.
    assert 'name="om_expense_2__on" value="1" >' in body
    assert 'id="om-exp-total"' in body
    assert 'data-testid="om-reserve-note"' in body  # a reserve line is not an expense (FOLLOWUPS 290)
    # The OM's reserve beside the deal's: none read here, 24 units at the standard $250.
    assert 'data-testid="om-reserve-basis"' in body
    assert "The OM shows no replacement reserve" in body
    assert "The deal sets aside $250 a unit ($6,000 a year): your standard." in body
    assert 'name="field_replacement_reserve"' in body and 'name="field_reserve_balance"' in body


@pytest.mark.asyncio
async def test_ticked_lines_open_in_the_import_step_without_the_local_model(session):
    store: dict = {}
    org, user, row = await _seed(session)
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store, data={
        "field_property_name": "Brittany Place Apartments",
        "note_0": "keep", "note_1": "keep",
        "om_unit_1__on": "1", "om_unit_1__name": "2BR/1BA", "om_unit_1__count": "24",
        "om_unit_1__sqft": "890", "om_unit_1__rent": "1,475",  # Steph fixed the rent
        "om_expense_1__on": "1", "om_expense_1__label": "Real Estate Taxes",
        "om_expense_1__amount": "30398", "om_expense_1__category": "Real Estate Taxes",
        "om_expense_2__label": "Reserves", "om_expense_2__amount": "5400",  # left unticked
        "om_expense_2__category": "CapEx Reserve",
        "task_id_0": TASK, "file_kind_0": "doc", "deal_name_0": "Brittany Place",
        "rev_pages_0": "3", "opex_pages_0": "3",
    })
    assert resp.status_code == 303, resp.text
    import json
    result = json.loads(store[f"proforma:{TASK}:om_result"])
    assert result["unit_types"] == [{"name": "2BR/1BA", "count": 24, "avg_sqft": 890.0,
                                     "avg_monthly_rent": 1475.0, "confidence": 1.0}]
    assert [e["original_label"] for e in result["expense_lines"]] == ["Real Estate Taxes"]
    assert result["expense_lines"][0]["mapped_category"] == "Real Estate Taxes"

    session.expunge_all()
    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    assert rows["om_unit_1"].accepted is True
    assert rows["om_expense_2"].accepted is None

    scenario_id = resp.headers["location"].split("/models/")[1].split("/")[0]
    store[f"proforma:{TASK}:file"] = b"%PDF-1.4 staged"
    store[f"proforma:{TASK}:org_id"] = str(org.id).encode()
    with patch("app.tasks.celery_app.celery_app.send_task") as send:
        resp = await _call(session, user, "GET",
                           f"/ui/models/{scenario_id}/proforma-from-staged?task_id={TASK}", store)
    assert resp.status_code == 200
    assert "From the OM review" in resp.text
    assert "proforma-confirm" in resp.text
    assert "Real Estate Taxes" in resp.text
    assert not send.called
    assert store[f"proforma:{TASK}:result"]


async def test_review_page_shows_the_checks(session):
    """FOLLOWUPS 267: the ties head the page; a table that does not add up asks Steph."""
    _org, user, row = await _seed(session)
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert 'id="om-checks"' not in resp.text  # read before the checks existed
    row.om_checks = {
        "version": 1, "second_look": True, "missing": ["Property taxes"],
        "checks": [
            {"key": "expenses", "label": "Expense lines add up to total expenses", "outcome": "off",
             "severity": "ask", "detail": "5 lines add to $80,000; the total is $85,400 ($5,400 apart).",
             "fixed": False},
            {"key": "noi", "label": "Income less expenses equals NOI", "outcome": "ties",
             "severity": "ask", "detail": "Income $1 less expenses $1 is $0; NOI is $0.", "fixed": True},
        ],
    }
    await session.commit()
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    assert 'id="om-checks"' in resp.text
    assert "Needs a look — 1 of 2 checks tie" in resp.text
    assert "($5,400 apart)" in resp.text and "which figure is right?" in resp.text
    assert "fixed on the second look" in resp.text
    assert "Not in the OM: Property taxes" in resp.text
    # FOLLOWUPS 268 slice 5: a note to copy to the broker, nothing sent.
    assert 'data-testid="om-broker-note"' in resp.text
    assert "The annual property tax amount" in resp.text
    assert 'href="mailto:' in resp.text
