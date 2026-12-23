"""County records for deals already made from OMs (Steph 12-23).

The Topanga: made before ``om_county_facts``, so its deal has no lot size
or building size and its tax line holds the statement's $33,443. Recorded
pages; no network. Dry run first, then applied.
"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.deal import OperatingExpenseLine
from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.models.project import Project
from app.services.om_county_backfill import emails_to_check, plan_email
from tests.conftest import seed_deal_model, seed_opportunity, seed_org
from tests.services.test_om_county_facts import _flats, _topanga_web

pytestmark = pytest.mark.asyncio

TAX = {"label": "Real Estate Taxes", "amount": 33443.0, "category": "Real Estate Taxes"}


async def _topanga(session, *, tax_line_amount: str = "33443"):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="The Topanga")
    opp.listing_name, opp.year_built, opp.apn = "THE TOPANGA APARTMENTS", 1909, "R143136"
    scenario = await seed_deal_model(session, opp, user)
    project = Project(id=uuid.uuid4(), scenario_id=scenario.id, opportunity_id=opp.id, name="Topanga")
    session.add(project)
    await session.flush()
    line = OperatingExpenseLine(project_id=project.id, label="Real Estate Taxes",
                                annual_amount=Decimal(tax_line_amount), active_in_phases=["stabilized"])
    session.add(line)
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="s@x.com", subject="Fwd: Topanga",
                       status="opportunity_created", opportunity_id=opp.id, reader_notes=[])
    session.add(row)
    await session.flush()

    def sug(path, value, printed=None, state="boxed"):
        session.add(EmailDealSuggestion(inbound_email_id=row.id, field_path=path, suggested_value=value,
                                        source_type="om_reader", printed_value=printed or value,
                                        source_state=state, source_page=4))

    sug("address", "2157 West Burnside Street, Portland, OR, 97210", "2157 W Burnside Street, Portland, OR 97210")
    sug("apn", "R143136")
    sug("year_built", "1909")
    sug("om_expense_1", json.dumps(TAX))
    await session.flush()
    return opp, line, row


async def test_dry_run_plans_and_writes_nothing(session):
    opp, line, row = await _topanga(session)
    assert [e.id for e in await emails_to_check(session)] == [row.id]
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    assert plan.changes == [
        "deal lot size: empty -> 5,725 SF (Multnomah County's tax-lot map and assessor roll "
        "(FLATS' stored copy of 2026-10-01))",
        "deal building size: empty -> 20,716 SF (Multnomah County's tax-lot map and assessor roll "
        "(FLATS' stored copy of 2026-10-01))",
        "review page lot size: 5,725 SF (Multnomah County's tax-lot map and assessor roll "
        "(FLATS' stored copy of 2026-10-01))",
        "review page building size: 20,716 SF (Multnomah County's tax-lot map and assessor roll "
        "(FLATS' stored copy of 2026-10-01))",
        "review page property tax: $35,314.36 (Multnomah County's tax records: the 2026-27 tax billed, "
        "account R143136)",
        "deal Real Estate Taxes: $33,443 -> $35,314 (Multnomah County's 2026-27 tax bill)",
    ]
    assert opp.lot_sqft is None and opp.gba_sqft is None
    assert Decimal(str(line.annual_amount)) == Decimal("33443")


async def test_applied_fills_the_deal_the_page_and_the_tax_line(session):
    opp, line, row = await _topanga(session)
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    plan.apply()
    await session.flush()
    assert Decimal(str(opp.lot_sqft)) == Decimal(5725)
    assert Decimal(str(opp.gba_sqft)) == Decimal(20716)
    assert opp.year_built == 1909  # already set: untouched
    assert Decimal(str(line.annual_amount)) == Decimal(35314)
    assert "Multnomah County's 2026-27 tax bill ($35,314.36)" in line.notes
    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id))).scalars()}
    assert (rows["lot_size"].source_state, rows["lot_size"].suggested_value) == ("county", "5725")
    assert rows["assessor_tax"].printed_value == "$35,314.36"
    shown = json.loads(rows["om_expense_1"].printed_value)
    assert (shown["amount"], shown["printed_amount"]) == (35314.0, 33443.0)
    assert row.reader_notes[-1]["text"].startswith("Property tax: Multnomah County's 2026-27 tax bill is $35,314")

    # Run again: nothing left to do but compare.
    again = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    assert again.changes == [] and again.skipped == ["nothing empty"]


async def test_a_tax_line_changed_by_hand_is_left_alone(session):
    _opp, line, row = await _topanga(session, tax_line_amount="36000")
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    assert not any(c.startswith("deal Real Estate Taxes") for c in plan.changes)
    assert any("$36,000 was changed by hand" in s for s in plan.skipped)
    plan.apply()
    assert Decimal(str(line.annual_amount)) == Decimal("36000")


async def test_without_the_tax_line_option_only_the_facts_are_filled(session):
    _opp, line, row = await _topanga(session)
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats, tax_line=False)
    assert not any("Real Estate Taxes" in c for c in plan.changes)
    plan.apply()
    assert Decimal(str(line.annual_amount)) == Decimal("33443")
