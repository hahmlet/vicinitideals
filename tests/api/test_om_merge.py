"""Merge a newer OM into an earlier row, or into the deal (FOLLOWUPS 275).

Steph 12-16: a number changed by hand is kept by default; the new OM may
change it when ticked.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.exporters.snapshot import revert_to_snapshot
from app.models.deal import IncomeStream, OperatingExpenseLine, OperationalInputs, ScenarioSnapshot, UseLine
from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.models.opportunity import Opportunity
from app.models.project import Project
from app.services.management_fee import percent_line
from tests.api.test_email_om_review import _call
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

T0 = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)
ADDRESS = "110-162 NW 15th Ave. Gresham, OR 97030"


async def _om(session, org, *, at=T0, status="pending_review", units=(), expenses=(), income=(), opp=None, **facts):
    tid = f"t-{uuid.uuid4().hex[:8]}"
    row = InboundEmail(
        id=uuid.uuid4(), org_id=org.id, sender_email="steph@example.test", subject="Fwd: OM",
        status=status, received_at=at, opportunity_id=opp.id if opp else None, proforma_task_ids=[tid],
        attachments_meta=[{"filename": f"{tid}.pdf", "proforma_task_id": tid, "sha256": tid}], reader_notes=[],
    )
    session.add(row)
    await session.flush()
    facts = {"address": ADDRESS, **facts}
    lines = {f"om_unit_{i}": {"name": n, "count": c, "sqft": 800.0, "rent": r} for i, (n, c, r) in enumerate(units, 1)}
    lines |= {f"om_expense_{i}": {"label": n, "amount": a, "category": c} for i, (n, a, c) in enumerate(expenses, 1)}
    lines |= {f"om_income_{i}": {"label": n, "amount": a, "type": "other"} for i, (n, a) in enumerate(income, 1)}
    for path, value in {**facts, **{k: json.dumps(v) for k, v in lines.items()}}.items():
        session.add(EmailDealSuggestion(
            inbound_email_id=row.id, field_path=path, suggested_value=value, printed_value=value,
            source_type="om_reader", source_state="boxed", source_task_id=tid, source_page=1,
        ))
    await session.commit()
    return row


# --- row into row -----------------------------------------------------------

async def test_the_newer_row_takes_the_older_ones_gaps_and_can_be_undone(session):
    org, user = await seed_org(session)
    old = await _om(session, org, acquisition_cost="4200000", year_built="1978",
                    units=[("2BR/1BA", 24, 1450.0)], expenses=[("Insurance", 9000.0, "Insurance")])
    new = await _om(session, org, at=T0 + timedelta(days=3), acquisition_cost="3950000",
                    address="110 NW 15th Avenue, Gresham, OR 97030")

    html = (await _call(session, user, "GET", "/ui/email-inbox/rows", {})).text
    assert "Seen before, Dec 12: $4,200,000, now $3,950,000" in re.sub(r"\s+", " ", html)
    assert html.count("merge-row") == 1  # offered on the newer one only

    await _call(session, user, "POST", f"/ui/deals/email/{new.id}/merge-row", {})
    await session.refresh(old)
    await session.refresh(new)
    assert old.status == "merged" and old.duplicate_of_id == new.id

    async def read(row):
        return {s.field_path: s.suggested_value for s in (await session.execute(
            select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
            .execution_options(populate_existing=True))).scalars()}

    got = await read(new)
    assert got["acquisition_cost"] == "3950000"  # the newer number
    assert got["year_built"] == "1978" and "om_unit_1" in got and "om_expense_1" in got  # its gaps
    assert new.proforma_task_ids != [m["proforma_task_id"] for m in new.attachments_meta]
    html = (await _call(session, user, "GET", "/ui/email-inbox/rows", {})).text
    assert f"/ui/deals/email/{old.id}/review" not in html
    assert "Includes the OM sent Dec 12" in html and "rent roll" in html
    # The old OM's pages open on the new one's review, and its link leads there.
    page = (await _call(session, user, "GET", f"/ui/deals/email/{new.id}/review", {})).text
    assert old.proforma_task_ids[0] in page and 'name="task_id_1"' not in page
    link = await _call(session, user, "GET", f"/ui/deals/email/{old.id}/review", {})
    assert link.headers["location"] == f"/ui/deals/email/{new.id}/review"

    await _call(session, user, "POST", f"/ui/deals/email/{new.id}/unmerge-row", {})
    await session.refresh(old)
    await session.refresh(new)
    assert old.status == "pending_review" and old.duplicate_of_id is None
    assert await read(new) == {"address": "110 NW 15th Avenue, Gresham, OR 97030", "acquisition_cost": "3950000"}
    assert len(new.attachments_meta) == 1 and new.merge_info is None


async def test_a_newer_rent_roll_is_never_mixed_with_the_old_one(session):
    org, user = await seed_org(session)
    await _om(session, org, units=[("2BR/1BA", 24, 1450.0)], income=[("RUBS", 12000.0)])
    new = await _om(session, org, at=T0 + timedelta(days=3), units=[("Two bed", 24, 1600.0)])
    await _call(session, user, "POST", f"/ui/deals/email/{new.id}/merge-row", {})
    paths = (await session.execute(select(EmailDealSuggestion.field_path)
                                   .where(EmailDealSuggestion.inbound_email_id == new.id))).scalars().all()
    assert sorted(paths) == ["address", "om_unit_1"]


# --- OM into a deal ---------------------------------------------------------

async def _deal(session):
    """A deal made from a first OM, then worked on by hand."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    opp.address_raw, opp.asking_price, opp.year_built, opp.units = ADDRESS, Decimal(4200000), 1978, 30
    scen, _inputs, seeded, opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == scen.id))).scalar_one()
    await session.delete(seeded)
    await session.delete(opex)

    def rent(label, count, amount):
        return IncomeStream(project_id=project.id, stream_type="residential_rent", label=f"{label} Rent",
                            unit_count=count, amount_per_unit_monthly=Decimal(amount),
                            stabilized_occupancy_pct=Decimal(93), escalation_rate_pct_annual=Decimal(3),
                            active_in_phases=["lease_up", "stabilized"])

    def cost(label, amount, orig=None):
        return OperatingExpenseLine(project_id=project.id, label=label, annual_amount=Decimal(amount), notes=orig,
                                    escalation_rate_pct_annual=Decimal(3), active_in_phases=["lease_up", "stabilized"])

    project.unit_mix = [{"label": "1BR/1BA", "unit_count": 10, "avg_sqft": 600, "in_place_rent_per_unit": 1200.0},
                        {"label": "2BR/1BA", "unit_count": 20, "avg_sqft": 800, "in_place_rent_per_unit": 1500.0}]
    session.add_all([
        rent("1BR/1BA", 10, 1200), rent("2BR/1BA", 20, 1500),  # the OM said 1,450: by hand
        cost("Insurance", 9000), cost("Property Tax", 41000, "RE Taxes"), cost("Replacement Reserves", 7500),  # last: hers
        UseLine(project_id=project.id, label="Gresham - Acquisition", phase="acquisition", cost_category="acquisition",
                dev_fee_basis_bucket="acquisition", amount=Decimal(4000000), timing_type="first_day"),  # her offer
    ])
    await session.flush()
    first = await _om(
        session, org, status="opportunity_created", opp=opp, acquisition_cost="4200000", year_built="1978",
        unit_count="30", units=[("1BR/1BA", 10, 1200.0), ("2BR/1BA", 20, 1450.0)],
        expenses=[("Insurance", 9000.0, "Insurance"), ("RE Taxes", 41000.0, "Property Tax"),
                  ("Landscaping", 3000.0, "Landscaping")],  # unticked at review
    )
    return org, user, opp, scen, project, first


def _ticks(html):
    """change key -> ticked, as the page shows them."""
    return {m[1]: " checked" in m[0] for m in re.finditer(r'<input type="checkbox" name="take" value="([^"]+)"[^>]*>', html)}


def _seen(html):
    return re.search(r'name="seen" value="(\w+)"', html)[1]


async def _new_om(session, org, **kw):
    kw = {"acquisition_cost": "3950000", "year_built": "1979", "unit_count": "30",
          "units": [("1 Bed 1 Bath", 10, 1250.0), ("2BR/1BA", 20, 1475.0)],
          "expenses": [("Insurance", 11000.0, "Insurance"), ("RE Taxes", 41000.0, "Property Tax"),
                       ("Landscaping", 3100.0, "Landscaping"), ("Pest control", 900.0, "Other")], **kw}
    return await _om(session, org, at=T0 + timedelta(days=4), **kw)


async def test_hand_changed_numbers_stay_unless_ticked(session):
    org, user, opp, scen, project, _first = await _deal(session)
    new = await _new_om(session, org)
    board = (await _call(session, user, "GET", "/ui/email-inbox/rows", {})).text
    assert f"/ui/deals/email/{new.id}/merge?opp={opp.id}" in board and "merge-row" not in board

    url = f"/ui/deals/email/{new.id}/merge"
    page = await _call(session, user, "GET", url, {})
    assert page.status_code == 200, page.text
    ticks = _ticks(page.text)
    streams = {s.label: s for s in (await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == project.id))).scalars()}
    costs = {e.label: e for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project.id))).scalars()}
    two_bed, one_bed = f"unit:{streams['2BR/1BA Rent'].id}:rent", f"unit:{streams['1BR/1BA Rent'].id}:rent"
    reserves = f"expense:{costs['Replacement Reserves'].id}:gone"
    assert ticks == {
        "price": False,  # her offer, not the asking price
        "fact:acquisition_cost": True, "fact:year_built": True,
        one_bed: True, two_bed: False,
        f"expense:{costs['Insurance'].id}": True,
        reserves: False,  # she added it
        "expense:new:landscaping:2": False,  # she left it out
        "expense:new:pest control:3": True,
    }
    assert "the earlier OM said $1,450" in page.text

    # As it stands, plus the two-bedroom rent, which she lets the OM change.
    take = [k for k, on in ticks.items() if on] + [two_bed]
    store: dict = {}
    pid, sid, oid, nid = project.id, scen.id, opp.id, new.id
    done = await _call(session, user, "POST", url, store, data={
        "opp": str(opp.id), "project": str(project.id), "seen": _seen(page.text), "take": take})
    assert done.status_code == 303, done.text
    assert done.headers["location"] == f"/models/{sid}/builder?project={pid}"

    session.expire_all()
    rents = {s.label: s.amount_per_unit_monthly for s in (await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == pid))).scalars()}
    assert rents == {"1BR/1BA Rent": Decimal(1250), "2BR/1BA Rent": Decimal(1475)}
    after = {e.label: (e.annual_amount, e.notes) for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == pid))).scalars()}
    assert after == {"Insurance": (Decimal(11000), None), "Property Tax": (Decimal(41000), "RE Taxes"),
                     "Replacement Reserves": (Decimal(7500), None), "Other": (Decimal(900), "Pest control")}
    price = (await session.execute(select(UseLine.amount).where(
        UseLine.project_id == pid, UseLine.label == "Gresham - Acquisition"))).scalar_one()
    assert price == Decimal(4000000)
    opp = await session.get(Opportunity, oid)
    assert (opp.asking_price, opp.year_built) == (Decimal(3950000), 1979)
    assert "OM sent Dec 16 merged" in opp.notes and "$4,200,000 -> $3,950,000" in opp.notes
    mix = (await session.get(Project, pid)).unit_mix
    assert [m["in_place_rent_per_unit"] for m in mix] == [1250.0, 1475.0]
    row = await session.get(InboundEmail, nid)
    assert row.status == "opportunity_created" and row.opportunity_id == opp.id
    assert len(row.merge_info["deal"]["taken"]) == len(take)

    # The deal was recalculated, and History can put the old numbers back.
    snaps = (await session.execute(select(ScenarioSnapshot).where(ScenarioSnapshot.scenario_id == sid)
                                   .order_by(ScenarioSnapshot.version))).scalars().all()
    assert snaps[0].label == "Before merging the OM sent Dec 16"
    assert len(snaps) == 2 and snaps[1].triggered_by == "compute"
    await revert_to_snapshot(session, sid, snaps[0].id)
    await session.commit()
    back = (await session.execute(select(IncomeStream.amount_per_unit_monthly).where(
        IncomeStream.project_id == pid).order_by(IncomeStream.label))).scalars().all()
    assert back == [Decimal(1200), Decimal(1500)]


async def test_a_price_flyer_never_offers_to_remove_lines(session):
    org, user, _opp, _scen, _project, _first = await _deal(session)
    flyer = await _om(session, org, at=T0 + timedelta(days=4), acquisition_cost="3950000")
    page = await _call(session, user, "GET", f"/ui/deals/email/{flyer.id}/merge", {})
    assert set(_ticks(page.text)) == {"price", "fact:acquisition_cost"}


async def test_a_deal_edited_meanwhile_is_shown_again_not_overwritten(session):
    org, user, opp, _scen, project, _first = await _deal(session)
    new = await _new_om(session, org)
    url = f"/ui/deals/email/{new.id}/merge"
    page = (await _call(session, user, "GET", url, {})).text
    stream = (await session.execute(select(IncomeStream).where(IncomeStream.project_id == project.id)
                                    .order_by(IncomeStream.label).limit(1))).scalar_one()
    stream.amount_per_unit_monthly = Decimal(1300)
    await session.commit()
    again = await _call(session, user, "POST", url, {}, data={
        "opp": str(opp.id), "project": str(project.id), "seen": _seen(page), "take": list(_ticks(page))})
    assert again.status_code == 200 and 'id="mg-moved"' in again.text
    await session.refresh(stream)
    await session.refresh(new)
    assert stream.amount_per_unit_monthly == Decimal(1300) and new.status == "pending_review"


async def test_lines_gone_from_the_new_rent_roll_come_out(session):
    org, user, opp, scen, project, _first = await _deal(session)
    new = await _new_om(session, org, units=[("2BR/1BA", 20, 1475.0), ("Studio", 10, 1000.0)])
    url = f"/ui/deals/email/{new.id}/merge"
    page = (await _call(session, user, "GET", url, {})).text
    ticks = _ticks(page)
    assert ticks["unit:new:studio:1"] is True
    assert [v for k, v in ticks.items() if k.startswith("unit:") and k.endswith(":gone")] == [True]
    # Calculated once already, so the stream has cash flow lines on it.
    from app.engines.cashflow import compute_cash_flows

    pid, oid = project.id, opp.id
    await compute_cash_flows(deal_model_id=scen.id, session=session)
    await session.commit()
    for row in (user, new):
        await session.refresh(row)
    done = await _call(session, user, "POST", url, {}, data={
        "opp": str(oid), "project": str(pid), "seen": _seen(page), "take": [k for k, on in ticks.items() if on]})
    assert done.status_code == 303, done.text
    labels = (await session.execute(select(IncomeStream.label).where(
        IncomeStream.project_id == pid).order_by(IncomeStream.label))).scalars().all()
    assert labels == ["2BR/1BA Rent", "Studio Rent"]
    assert [m["label"] for m in (await session.get(Project, pid)).unit_mix] == ["2BR/1BA", "Studio"]


async def test_the_review_page_points_at_the_deal_and_never_makes_a_second_by_accident(session):
    org, user, opp, _scen, _project, first = await _deal(session)
    new = await _new_om(session, org)
    page = (await _call(session, user, "GET", f"/ui/deals/email/{new.id}/review", {})).text
    assert 'id="om-seen"' in page and "already has a deal" in page
    again = await _call(session, user, "POST", f"/ui/deals/email/{first.id}/create-deals", {}, data={
        "task_id_0": first.proforma_task_ids[0], "file_kind_0": "doc", "deal_name_0": "Again"})
    assert again.headers["location"] == f"/opportunities/{opp.id}"
    assert (await session.execute(select(Opportunity).where(Opportunity.name == "Again"))).first() is None


async def test_another_org_cannot_merge(session):
    org, _user, opp, _scen, _project, _first = await _deal(session)
    new = await _new_om(session, org)
    _other, stranger = await seed_org(session)
    await session.commit()
    for method, path in (("GET", "merge"), ("POST", "merge"), ("POST", "merge-row"), ("POST", "unmerge-row")):
        resp = await _call(session, stranger, method, f"/ui/deals/email/{new.id}/{path}", {})
        assert resp.status_code == 404, path


# --- property management (FOLLOWUPS 280) ------------------------------------

async def _management(session, project_id):
    return [(e.label, e.per_type, e.annual_amount) for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project_id)
        .order_by(OperatingExpenseLine.label))).scalars() if "Management" in f"{e.label} {e.notes}"]


async def _merge_as_shown(session, user, opp, project, new):
    url = f"/ui/deals/email/{new.id}/merge"
    page = await _call(session, user, "GET", url, {})
    assert page.status_code == 200, page.text
    ticks = _ticks(page.text)
    done = await _call(session, user, "POST", url, {}, data={
        "opp": str(opp.id), "project": str(project.id), "seen": _seen(page.text),
        "take": [k for k, on in ticks.items() if on]})
    assert done.status_code == 303, done.text
    session.expire_all()
    return page.text, ticks


@pytest.mark.parametrize("fee", [None, 15000.0])
async def test_an_empty_deals_first_om_settles_management(session, fee):
    """Fran-Mar: a deal with no rents or expenses, carrying the old hidden percent."""
    org, user, opp, _scen, project, _first = await _deal(session)
    pid = project.id
    for model in (IncomeStream, OperatingExpenseLine):
        for line in (await session.execute(select(model).where(model.project_id == pid))).scalars():
            await session.delete(line)
    expenses = [("Insurance", 11000.0, "Insurance")]
    if fee:
        expenses.append(("Management Fee", fee, "Property Management"))
    new = await _new_om(session, org, units=[("2BR/1BA", 20, 1500.0)], expenses=expenses)
    text, ticks = await _merge_as_shown(session, user, opp, project, new)
    assert ticks.get("expense:management") is (None if fee else True)
    assert ("your standard" in text) is (not fee)
    if fee:
        assert await _management(session, pid) == [("Property Management", None, Decimal(15000))]
    else:  # 20 x $1,500 x 12 x 95% x 5%
        assert await _management(session, pid) == [("Property Management", "pct_egi", Decimal(17100))]
    hidden = (await session.execute(select(OperationalInputs.mgmt_fee_pct).where(
        OperationalInputs.project_id == pid))).scalar_one()
    assert hidden == 0


@pytest.mark.parametrize("pct, replaced", [(5, True), (6, False)])  # 6 = changed by hand
async def test_the_oms_fee_takes_over_from_the_standard_percent(session, pct, replaced):
    org, user, opp, _scen, project, _first = await _deal(session)
    pid = project.id
    session.add(percent_line(pid, pct))
    new = await _new_om(session, org, expenses=[
        ("Insurance", 9000.0, "Insurance"), ("Management Fee", 15000.0, "Property Management")])
    await _merge_as_shown(session, user, opp, project, new)
    lines = await _management(session, pid)
    assert [line[:2] for line in lines] == [("Property Management", None if replaced else "pct_egi")]
    if replaced:
        assert lines[0][2] == Decimal(15000)


async def test_an_om_without_a_fee_leaves_the_standard_line_alone(session):
    org, user, opp, _scen, project, _first = await _deal(session)
    pid = project.id
    session.add(percent_line(pid, 5))
    new = await _new_om(session, org)
    _text, ticks = await _merge_as_shown(session, user, opp, project, new)
    assert "expense:management" not in ticks
    assert [line[1] for line in await _management(session, pid)] == ["pct_egi"]


async def test_a_reserve_line_moves_to_the_per_unit_reserve(session):
    """FOLLOWUPS 290: a deal built before the fix carries the OM's reserve as
    an expense. A newer OM takes that line out and raises the per-unit
    reserve instead, over the rent roll's 30 units; the deal's unit count
    (8 here, never matched to the rent roll) is made to follow it."""
    org, user, opp, _scen, project, first = await _deal(session)
    said = json.dumps({"label": "Reserves", "amount": 6000.0, "category": "CapEx Reserve"})
    session.add_all([
        OperatingExpenseLine(project_id=project.id, label="CapEx Reserve", annual_amount=Decimal(6000),
                             notes="Reserves", escalation_rate_pct_annual=Decimal(3),
                             active_in_phases=["lease_up", "stabilized"]),
        EmailDealSuggestion(inbound_email_id=first.id, field_path="om_expense_9", suggested_value=said,
                            printed_value=said, source_type="om_reader", source_state="boxed",
                            source_task_id="t-first", source_page=1),
    ])
    await session.commit()
    pid = project.id
    new = await _new_om(session, org, expenses=[
        ("Insurance", 9000.0, "Insurance"), ("RE Taxes", 41000.0, "Property Tax"),
        ("Reserves", 24000.0, "CapEx Reserve")])
    old_line = (await session.execute(select(OperatingExpenseLine.id).where(
        OperatingExpenseLine.project_id == pid, OperatingExpenseLine.label == "CapEx Reserve"))).scalar_one()
    page, ticks = await _merge_as_shown(session, user, opp, project, new)
    assert ticks[f"expense:{old_line}:gone"] is True and ticks["reserve:per_unit"] is True
    assert "counted in the replacement reserve: take it out" in page
    assert not any(k.startswith("expense:new:reserves") for k in ticks)
    labels = set((await session.execute(select(OperatingExpenseLine.label).where(
        OperatingExpenseLine.project_id == pid))).scalars())
    assert "CapEx Reserve" not in labels
    per_unit = (await session.execute(select(OperationalInputs.capex_reserve_per_unit_annual).where(
        OperationalInputs.project_id == pid))).scalar_one()
    assert per_unit == Decimal(800)   # 24,000 over 30 units, above the deal's 600
    units = (await session.execute(select(OperationalInputs.unit_count_new).where(
        OperationalInputs.project_id == pid))).scalar_one()
    assert units == 30

    # Said again, nothing is left to change about the reserve.
    for row in (org, user):
        await session.refresh(row)
    again = await _om(session, org, at=T0 + timedelta(days=8), acquisition_cost="3950000", year_built="1979",
                      unit_count="30", units=[("1 Bed 1 Bath", 10, 1250.0), ("2BR/1BA", 20, 1475.0)],
                      expenses=[("Insurance", 9000.0, "Insurance"), ("RE Taxes", 41000.0, "Property Tax"),
                                ("Reserves", 24000.0, "CapEx Reserve")])
    await session.refresh(user)
    text = (await _call(session, user, "GET", f"/ui/deals/email/{again.id}/merge", {})).text
    assert not any("reserve" in k for k in _ticks(text))


async def test_a_merged_rent_difference_line_takes_the_rents_vacancy(session):
    """Steph 12-26 "Yes, take vacancy off it": the OM's rent-difference line
    (om_rent.rent_gap) is rent, so it comes in at the rent's occupancy;
    printed other income stays at 100%."""
    from app.services.om_rent import GAP_ABOVE

    org, user, opp, _scen, project, _first = await _deal(session)
    new = await _new_om(session, org, income=[(GAP_ABOVE, 8061.0), ("Laundry", 1200.0)])
    url = f"/ui/deals/email/{new.id}/merge"
    page = (await _call(session, user, "GET", url, {})).text
    take = [k for k in _ticks(page) if k.startswith("income:")]
    assert len(take) == 2, _ticks(page)
    pid = project.id
    done = await _call(session, user, "POST", url, {}, data={
        "opp": str(opp.id), "project": str(pid), "seen": _seen(page), "take": take})
    assert done.status_code == 303, done.text
    session.expire_all()
    occ = {s.label: s.stabilized_occupancy_pct for s in (await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == pid))).scalars()}
    assert occ[GAP_ABOVE] == Decimal(95)  # the organization's occupancy, as new rent gets
    assert occ["Laundry"] == Decimal(100)
