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
        "deal lot size: empty -> 5,820 SF (Multnomah County's assessor records (Portland Maps regional tax lots))",
        "deal building size: empty -> 20,716 SF (Multnomah County's assessor roll "
        "(FLATS' stored copy of 2026-10-01))",
        "review page lot size (filled): 5,820 SF (Multnomah County's assessor records "
        "(Portland Maps regional tax lots))",
        "review page building size (filled): 20,716 SF (Multnomah County's assessor roll "
        "(FLATS' stored copy of 2026-10-01))",
        "review page property tax (for information only): $35,314.36 (Multnomah County's tax records: "
        "the 2026-27 tax billed, account R143136)",
    ]
    assert plan.skipped == ["tax line: the OM prints its own tax; kept (Multnomah County's 2026-27 tax bill "
                            "$35,314.36 shown for information only)"]
    assert opp.lot_sqft is None and opp.gba_sqft is None
    assert Decimal(str(line.annual_amount)) == Decimal("33443")


async def test_applied_fills_what_the_om_left_out_and_never_moves_its_tax(session):
    """The Topanga: tax line stays the OM's $33,443."""
    opp, line, row = await _topanga(session)
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    plan.apply()
    await session.flush()
    assert Decimal(str(opp.lot_sqft)) == Decimal(5820)
    assert Decimal(str(opp.gba_sqft)) == Decimal(20716)
    assert opp.year_built == 1909  # the OM printed it: untouched
    assert Decimal(str(line.annual_amount)) == Decimal("33443") and not line.notes
    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id))).scalars()}
    assert (rows["lot_size"].source_state, rows["lot_size"].suggested_value) == ("county", "5820")
    assert "assessor_tax" not in rows
    info = rows["county_info.assessor_tax"]
    assert (info.suggested_value, info.printed_value) == (None, "$35,314.36")
    assert json.loads(rows["om_expense_1"].suggested_value)["amount"] == 33443.0
    assert row.reader_notes == []

    # Run again: nothing left to do.
    again = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    assert again.changes == [] and again.skipped == ["nothing the OM left out is empty"]


async def _no_tax_om(session, amount: str):
    """An OM that printed no tax at all; the deal's tax line seeded at ``amount``."""
    opp, line, row = await _topanga(session, tax_line_amount=amount)
    stmt = (await session.execute(select(EmailDealSuggestion).where(
        EmailDealSuggestion.inbound_email_id == row.id, EmailDealSuggestion.field_path == "om_expense_1"))).scalar_one()
    stmt.suggested_value = stmt.printed_value = json.dumps(
        {"label": "Insurance", "amount": 9000.0, "category": "Insurance"})
    await session.flush()
    return opp, line, row


async def test_an_om_with_no_tax_puts_the_county_bill_on_the_deals_empty_tax_line(session):
    _opp, line, row = await _no_tax_om(session, "0")
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    assert "deal Real Estate Taxes: $0 -> $35,314 (Multnomah County's 2026-27 tax bill; the OM printed no tax)" \
        in plan.changes
    assert any(c.startswith("review page property tax (filled): $35,314.36") for c in plan.changes)
    plan.apply()
    await session.flush()
    assert Decimal(str(line.annual_amount)) == Decimal(35314)
    assert "the OM printed no tax" in line.notes


async def test_a_tax_line_holding_a_figure_is_left_alone(session):
    _opp, line, row = await _no_tax_om(session, "36000")
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats)
    assert not any(c.startswith("deal Real Estate Taxes") for c in plan.changes)
    assert any("holds $36,000 already; left alone" in s for s in plan.skipped)
    plan.apply()
    assert Decimal(str(line.annual_amount)) == Decimal("36000")


async def test_without_the_tax_line_option_only_the_facts_are_filled(session):
    _opp, line, row = await _no_tax_om(session, "0")
    plan = await plan_email(session, row, web=_topanga_web(), flats=_flats, tax_line=False)
    assert not any("Real Estate Taxes" in c for c in plan.changes)
    plan.apply()
    assert Decimal(str(line.annual_amount)) == Decimal("0")
