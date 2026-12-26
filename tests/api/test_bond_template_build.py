"""The ready-made agency bond template, taken through the real "Build the deal".

FOLLOWUPS 285: Steph picked "Freddie template" - a financing setup to pick on
an OM's Build button, copying the 4252 Crenshaw shape with placeholder numbers.
The definition is data (``scripts/templates/agency_bond_deal.json``); nothing
in ``app/`` names the lender or the precedent.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.capital import CapitalModule, WaterfallResult
from app.models.cashflow import OperationalOutputs
from app.models.deal import UseLine
from app.models.scenario_template import ScenarioTemplate
from scripts.seed_scenario_template import REPO, load_definition, upsert_template
from tests.api.test_email_om_review import _call, _seed
from tests.api.test_om_build import OFFER, _built, _form

DEFINITION = REPO / "scripts" / "templates" / "agency_bond_deal.json"
PRICE = Decimal("6000000")


async def _build(session, price: str = "6,000,000"):
    org, user, row = await _seed(session)
    template, outcome = await upsert_template(session, org.id, load_definition(DEFINITION))
    assert outcome == "created"
    await session.commit()
    row_id = row.id
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row_id}/create-deals", {},
                       data=_form(build="1", template_id=str(template.id), offer_date=OFFER,
                                  field_acquisition_cost=price))
    assert resp.status_code == 303, resp.text
    _row, project = await _built(session, row_id)
    return org, user, project


@pytest.mark.asyncio
async def test_seeding_twice_keeps_one_template_and_replace_rewrites_it(session):
    org, _user, _row = await _seed(session)
    definition = load_definition(DEFINITION)
    first, _ = await upsert_template(session, org.id, definition)
    again, outcome = await upsert_template(session, org.id, definition)
    assert outcome == "kept" and again.id == first.id
    changed = {**definition, "description": "new words"}
    third, outcome = await upsert_template(session, org.id, changed, replace=True)
    assert outcome == "replaced" and third.id == first.id and third.description == "new words"
    count = len((await session.execute(
        select(ScenarioTemplate).where(ScenarioTemplate.org_id == org.id))).scalars().all())
    assert count == 1


@pytest.mark.asyncio
async def test_build_with_the_bond_template_makes_a_balanced_bond_deal(session):
    _org, _user, project = await _build(session)
    sid = project.scenario_id
    mods = {m.label: m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == sid))).scalars()}

    # The template's loans, and no automatic loan beside the senior bonds.
    assert not [lbl for lbl in mods if "(auto)" in lbl], sorted(mods)
    assert {"Senior bonds (credit enhanced)", "Taxable loan (senior lender)",
            "Mezzanine bonds A", "Mezzanine bonds B",
            "Subordinate bonds (sponsor's affiliate)", "Owner Equity"} == set(mods)
    assert "GP Equity" not in mods

    def amt(label):
        return Decimal(str(mods[label].source.get("amount") or 0))

    # Pieces set as a percent of the OM's purchase price, rounded down to $5,000s.
    assert amt("Taxable loan (senior lender)") == Decimal("180000")      # 3%
    assert amt("Mezzanine bonds A") == Decimal("990000")                 # 16.5%
    assert amt("Mezzanine bonds B") == Decimal("360000")                 # 6%

    # Senior bonds: held by the lender's coverage test (the rent does not carry
    # more), well under the value limit of 90% of price + 4%; par in $5,000s.
    senior_src = mods["Senior bonds (credit enhanced)"].source
    senior = amt("Senior bonds (credit enhanced)")
    summary = senior_src["sizing_summary"]
    assert summary["binding"] == "dscr", summary
    assert summary["value_basis"] == "purchase_price"
    assert Decimal(summary["value"]) == PRICE * Decimal("1.04")
    assert summary["test_payment"] == "amortizing" and summary["test_rate_pct"] == 5.51
    assert Decimal("0") < senior < Decimal(summary["ltv"])
    assert senior % 5000 == 0
    stack = senior_src["stack_test_result"]
    assert stack["taxable_ok"] is True and stack["dscr_ok"] is True
    assert senior_src.get("refi_test_result")

    # The sponsor piece takes what is left; the owner puts in nothing.
    sponsor = amt("Subordinate bonds (sponsor's affiliate)")
    assert sponsor > 100000
    assert amt("Owner Equity") == 0
    uses = sum((Decimal(str(u.amount or 0)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project.id))).scalars()), Decimal("0"))
    sources = sum((amt(lbl) for lbl in mods), Decimal("0"))
    assert abs(sources - uses) < 1, (sources, uses)

    # Every loan still says its numbers are placeholders.
    for label, module in mods.items():
        if module.vehicle_type == "debt":
            assert module.source.get("placeholder_note"), label

    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == sid))).scalars().first()
    assert out is not None and out.noi_stabilized and out.noi_stabilized > 0


@pytest.mark.asyncio
async def test_a_property_that_carries_more_gets_more_senior_and_less_sponsor_piece(session):
    """Cheapest money first: when the rent supports it the senior bonds fill the
    costs the fixed pieces leave, and the sponsor piece is only the rounding."""
    _org, _user, project = await _build(session, price="2,450,000")
    mods = {m.label: m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == project.scenario_id))).scalars()}
    senior = mods["Senior bonds (credit enhanced)"].source
    assert senior["sizing_summary"]["binding"] == "gap_fill"
    sponsor = Decimal(str(mods["Subordinate bonds (sponsor's affiliate)"].source["amount"]))
    assert 0 <= sponsor < 5000
    assert Decimal(str(mods["Owner Equity"].source.get("amount") or 0)) == 0


@pytest.mark.asyncio
async def test_the_juniors_are_paid_from_leftover_cash_after_the_build(session):
    _org, _user, project = await _build(session)
    sid = project.scenario_id
    mods = {m.id: m.label for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == sid))).scalars()}
    paid: dict[str, Decimal] = {}
    for r in (await session.execute(
            select(WaterfallResult).where(WaterfallResult.scenario_id == sid))).scalars():
        label = mods.get(r.capital_module_id)
        if label:
            paid[label] = paid.get(label, Decimal("0")) + Decimal(str(r.cash_distributed or 0))
    assert paid.get("Mezzanine bonds A", 0) > 0, paid
    assert paid.get("Mezzanine bonds B", 0) > 0, paid
    assert paid.get("Subordinate bonds (sponsor's affiliate)", 0) > 0, paid


@pytest.mark.asyncio
async def test_a_template_saved_from_the_built_deal_still_builds_the_same_shape(session):
    """"Save as template" on a bond deal keeps what makes it one: which loan
    stands in for the permanent loan, the percent-of-price pieces, the
    placeholder marks and each loan's own way out."""
    from app.exporters.template_export import extract_template_json

    _org, _user, project = await _build(session)
    saved = await extract_template_json(session, project.scenario_id)
    loans = {m["label"]: m for m in saved["capital_modules"]}
    senior = loans["Senior bonds (credit enhanced)"]
    assert senior["source"]["stands_in_for"] == "permanent_debt"
    assert senior["source"]["auto_size"] is True
    assert senior["source"]["placeholder_note"]
    assert "sizing_summary" not in senior["source"]
    assert senior["exit_terms"]["vehicle"] == "sale"
    assert loans["Mezzanine bonds A"]["source"]["amount_pct_of_price"] == 16.5
    assert loans["Mezzanine bonds A"]["source"]["amount"] is None
    assert loans["Subordinate bonds (sponsor's affiliate)"]["source"]["auto_size"] is True
    assert not [lbl for lbl in loans if "(auto)" in lbl]


@pytest.mark.asyncio
async def test_the_built_deal_shows_what_the_sponsors_side_receives(session):
    """The sponsor earnings table after the build: the administrator fee and
    the sponsor piece (both marked in the template), and the owner's share,
    agreeing with what the waterfall paid."""
    _org, user, project = await _build(session)
    sid = project.scenario_id
    mods = {m.label: m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == sid))).scalars()}
    sponsor_piece = mods["Subordinate bonds (sponsor's affiliate)"]
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == sid))).scalars().first()
    table = out.sponsor_earnings
    assert table and table["years"] >= 5
    rows = {r["label"]: r for r in table["received"]}
    # The asset management fee is the deal's own setting, not the template's.
    assert set(rows) - {"Asset management fee"} == {
        "Administrator fee", "Payments on Subordinate bonds (sponsor's affiliate)",
        "Owner's share of leftover cash and sale proceeds"}

    paid: dict = {}
    for r in (await session.execute(
            select(WaterfallResult).where(WaterfallResult.scenario_id == sid))).scalars():
        paid[r.capital_module_id] = paid.get(r.capital_module_id, Decimal("0")) + Decimal(
            str(r.cash_distributed or 0))
    piece = rows["Payments on Subordinate bonds (sponsor's affiliate)"]
    assert abs(Decimal(piece["total"]) - paid[sponsor_piece.id]) <= 1
    assert abs(Decimal(rows["Owner's share of leftover cash and sale proceeds"]["total"])
               - paid[mods["Owner Equity"].id]) <= 1
    fee = rows["Administrator fee"]
    assert fee["total"] == mods["Mezzanine bonds A"].source["leftover_cash_fee_paid"]["total"]
    assert 0 < Decimal(fee["by_year"][1]) <= 56650            # $55,000 growing 3%

    lent = {r["label"]: r for r in table["paid_in"]}
    assert set(lent) == {"Lent as Subordinate bonds (sponsor's affiliate)"}   # the owner put in nothing
    # The template holds the operating reserve with the senior bonds, so every
    # loan is drawn in full (bonds are issued in full at closing): the sponsor
    # piece is lent at its whole amount and nothing is "never drawn".
    drawn = Decimal(lent["Lent as Subordinate bonds (sponsor's affiliate)"]["total"])
    assert abs(drawn - Decimal(str(sponsor_piece.source["amount"]))) <= 1
    assert not any("treated as never drawn" in n for n in table["notes"])
    assert Decimal(table["net_total"]) == (
        Decimal(table["received_total"]) - Decimal(table["paid_in_total"]))

    await session.refresh(user)   # the real Calculate committed: reload before reuse
    resp = await _call(session, user, "GET",
                       f"/ui/panel/{sid}?module=owners_profit", {})
    assert resp.status_code == 200, resp.text
    assert 'data-testid="sponsor-earnings"' in resp.text
    assert "Administrator fee" in resp.text and "Year 5" in resp.text

    # Where each year's cash goes: every column adds up, nothing is left over,
    # and the juniors appear in the waterfall's order with the fee behind A.
    yearly = out.yearly_cash
    assert yearly["years"] == table["years"]
    for y in range(yearly["years"]):
        top = sum(Decimal(r["by_year"][y]) for r in yearly["available"])
        assert abs(top - Decimal(yearly["hand_out_by_year"][y])) <= 3, y
        paid_y = sum(Decimal(r["by_year"][y]) for r in yearly["paid"])
        assert abs(paid_y - Decimal(yearly["hand_out_by_year"][y])) <= 6, y
    assert abs(Decimal(yearly["left_total"])) <= 6
    order = [r["label"] for r in yearly["paid"]]
    assert order.index("Mezzanine bonds A") < order.index("Administrator fee") < order.index(
        "Mezzanine bonds B") < order.index("Subordinate bonds (sponsor's affiliate)") < order.index(
        "Owner Equity")
    kinds = {r["kind"]: r for r in yearly["available"]}
    assert Decimal(kinds["scheduled_loans"]["by_year"][2]) < 0       # a mid-hold year pays the senior
    assert Decimal(kinds["one_time"]["by_year"][2]) == 0             # and has nothing one-time
    assert 'data-testid="yearly-cash"' in resp.text and "Cash to hand out" in resp.text

    # Coverage each year: the scheduled loans alone, then through each junior
    # in the order they are paid. Every loan further down thins it.
    cov = yearly["coverage"]
    assert [r["label"] for r in cov["rows"]] == [
        "Loans with scheduled payments", "Through Mezzanine bonds A", "Through Mezzanine bonds B",
        "Through Subordinate bonds (sponsor's affiliate)"]
    mid = 2                                                           # a full mid-hold year
    ratios = [Decimal(r["by_year"][mid]) for r in cov["rows"]]
    assert ratios == sorted(ratios, reverse=True) and ratios[0] > ratios[-1]
    assert ratios[0] >= Decimal("1.10")                               # the senior lender's own test holds
    # Mezzanine A is charged 7.5% on its $990,000 in a full year.
    due = [Decimal(r["due_by_year"][mid]) for r in cov["rows"]]
    assert abs((due[1] - due[0]) - Decimal("74250")) <= 2
    assert all(r["lowest_year"] for r in cov["rows"])
    assert resp.text.count('data-testid="yearly-coverage-row"') == 4
    assert 'data-lowest="1"' in resp.text


@pytest.mark.asyncio
async def test_the_operating_reserve_is_borrowed_in_full_and_handed_back_at_the_sale(session):
    """Steph 12-17: "Return it at the end of the Term of the bond. This may be
    sale, may be a refinance, we don't care." The part of the reserve the cash
    flow never spends goes out at closing and comes back in the sale month."""
    from app.models.cashflow import CashFlow, CashFlowLineItem

    _org, _user, project = await _build(session)
    sid = project.scenario_id
    items = {li.label: li for li in (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == sid,
        CashFlowLineItem.label.like("Operating Reserve%")))).scalars()}
    deposit, back = items["Operating Reserve — deposit held"], items["Operating Reserve — handed back"]
    held = Decimal(str(deposit.net_amount))
    assert held > 0 and Decimal(str(back.net_amount)) == held
    rows = list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == sid).order_by(CashFlow.period))).scalars())
    assert deposit.period == rows[0].period and back.period == rows[-1].period
    assert getattr(rows[-1].period_type, "value", rows[-1].period_type) == "exit"

    # Money put in over the life of the deal is now every dollar of the costs.
    uses = sum((Decimal(str(u.amount or 0)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project.id))).scalars()), Decimal("0"))
    reserve = next(Decimal(str(u.amount)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project.id))).scalars()
        if u.label == "Operating Reserve")
    put_in = sum((-Decimal(str(r.net_cash_flow)) for r in rows if r.net_cash_flow < 0), Decimal("0"))
    assert abs(put_in - uses) <= 1
    assert held <= reserve
    # Six months of today's payment (Steph 12-20): the senior bonds pay
    # interest only for their first seven years, so that is the basis, not
    # the larger payment once principal starts. It counts everything paid
    # to lenders each month (FOLLOWUPS 324 ruling 5, Steph 12-22): every
    # scheduled loan's payment and its yearly fees, as month 1 pays them
    # (nothing is paid in the closing month).
    senior = next(m for m in (await session.execute(select(CapitalModule).where(
        CapitalModule.scenario_id == sid))).scalars() if m.label == "Senior bonds (credit enhanced)")
    interest_monthly = Decimal(str(senior.source["amount"])) * Decimal(str(senior.source["interest_rate_pct"])) / 1200
    assert rows[0].debt_service == 0
    month_one = Decimal(str(rows[1].debt_service))
    assert month_one > interest_monthly
    assert abs(reserve - 6 * month_one) <= 6
    # The cost total the deal reports is unchanged by the deposit. What the
    # sale costs is not a project cost (FOLLOWUPS 324 ruling 3).
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == sid))).scalars().first()
    spent = sum((Decimal(str(li.net_amount)) for li in (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == sid, CashFlowLineItem.category == "capital_event"))).scalars()
        if (li.adjustments or {}).get("direction") == "outflow"
        and (li.adjustments or {}).get("phase") != "exit"), Decimal("0"))
    assert abs(Decimal(str(out.total_project_cost)) - (spent - held)) <= 1


@pytest.mark.asyncio
async def test_the_mezzanine_bonds_hold_a_year_of_interest_in_their_own_reserve_funds(session):
    """FOLLOWUPS 290: the precedent's two mezzanine series each hold a debt
    service reserve of exactly a year of interest ($428,625 on $5,715,000 at
    7.5%; $192,150 on $2,135,000 at 9%). The template carries that as a
    placeholder: raised at closing, released in the sale month."""
    from app.models.cashflow import CashFlow, CashFlowLineItem

    _org, _user, project = await _build(session)
    sid = project.scenario_id
    lines = {u.label: Decimal(str(u.amount)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project.id))).scalars()}
    funds = {label: amount for label, amount in lines.items() if label.endswith(" — Reserve Fund")}
    assert funds == {
        "Mezzanine bonds A — Reserve Fund": Decimal("74250"),      # $990,000 at 7.5%
        "Mezzanine bonds B — Reserve Fund": Decimal("32400"),      # $360,000 at 9%
    }
    sale = (await session.execute(select(CashFlow).where(
        CashFlow.scenario_id == sid, CashFlow.period_type == "exit"))).scalars().first()
    back = {li.label: (li.period, Decimal(str(li.net_amount))) for li in (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == sid,
                                       CashFlowLineItem.label.like("%Reserve Fund released")))).scalars()}
    assert back == {
        "Mezzanine bonds A — Reserve Fund released": (sale.period, Decimal("74250")),
        "Mezzanine bonds B — Reserve Fund released": (sale.period, Decimal("32400")),
    }


@pytest.mark.asyncio
async def test_the_senior_bonds_hold_property_tax_until_the_exemption(session):
    """FOLLOWUPS 285 (Steph 12-19): all four precedents closed with the
    nonprofit tax exemption pending and a funded Tax Escrow. The template's
    placeholder: six months of the property tax the OM shows ($31,200 a
    year: $15,600), raised at closing and handed back whole twelve months
    after the bonds start. FOLLOWUPS 304: the exemption reaches back to
    closing, so the deal pays no property tax over the bonds' term."""
    from app.models.cashflow import CashFlow, CashFlowLineItem
    from app.models.deal import OperatingExpenseLine

    _org, _user, project = await _build(session)
    sid = project.scenario_id
    lines = {u.label: Decimal(str(u.amount)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project.id))).scalars()}
    assert {k: v for k, v in lines.items() if k.endswith(" — Tax Escrow")} == {
        "Senior bonds (credit enhanced) — Tax Escrow": Decimal("15600")}
    rows = list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == sid).order_by(CashFlow.period))).scalars())
    first = rows[0].period
    back = [(li.label, li.period - first, Decimal(str(li.net_amount))) for li in (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == sid,
                                       CashFlowLineItem.label.like("%Tax Escrow handed back")))).scalars()]
    assert back == [("Senior bonds (credit enhanced) — Tax Escrow handed back", 12, Decimal("15600"))]

    # The OM's tax line stays on the deal, as what the property would pay,
    # but is charged in no month.
    taxes = [e for e in (await session.execute(select(OperatingExpenseLine).where(
        OperatingExpenseLine.project_id == project.id))).scalars() if e.label == "Real Estate Taxes"]
    assert [Decimal(str(e.annual_amount)) for e in taxes] == [Decimal("31200")]
    charged = [li for li in (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == sid, CashFlowLineItem.label.in_(
            ["Real Estate Taxes", "Property Tax"])))).scalars() if Decimal(str(li.net_amount)) != 0]
    assert charged == []

    # Modelled over the bonds' ten-year term (the template's own hold).
    assert 120 < len(rows) < 126

    # The exemption check still values the tax the homes would pay, so the
    # homes under the limits count as set aside and the bond rule passes
    # (FOLLOWUPS 306: it saw $0 tax saved once the tax line was left out).
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == sid))).scalars().first()
    analysis = out.affordable_analysis
    assert analysis["tax_saved"] > 0 and analysis["exempt_units"] == 24
    holder = next(m for m in (await session.execute(select(CapitalModule).where(
        CapitalModule.scenario_id == sid))).scalars() if "tax_check_result" in (m.source or {}))
    rental = next(c for c in holder.source["tax_check_result"]["checks"] if c["key"] == "residential_rental")
    assert rental["ok"] is True
    # Every home is already under the limits, with no rent cut, so the
    # property's note carries no caveat about cuts (FOLLOWUPS 324, P1).
    assert analysis["applied"] is False
    assert not any(t["verdict"] == "exempt_cut" for t in analysis["types"])
    (prop,) = holder.source["tax_check_result"]["properties"]
    assert "rents_not_cut" not in prop and prop["note"].startswith("24 of 24 homes are restricted")


@pytest.mark.asyncio
async def test_the_workbook_carries_the_financing_tables(session):
    """FOLLOWUPS 285, "Excel export of the bond tables": one sheet with the
    stored tables as plain numbers. A deal with none of them gets no sheet."""
    from io import BytesIO

    from openpyxl import load_workbook

    from app.exporters import financing_tables
    from app.exporters.investor_export import export_investor_workbook

    _org, _user, project = await _build(session)
    sid = project.scenario_id
    mods = {m.label: m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == sid))).scalars()}
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == sid))).scalars().first()

    wb = load_workbook(BytesIO(await export_investor_workbook(sid, session)))
    assert financing_tables.SHEET_NAME in wb.sheetnames
    ws = wb[financing_tables.SHEET_NAME]
    # Keyed by the label as written: rows inside a table are indented, so a
    # loan's row in "The loans" is not confused with its row among who was paid.
    rows = {str(r[0].value): [c.value for c in r[1:]] for r in ws.iter_rows() if r[0].value}

    # The loans, with each one's amount, how it is paid and its reserve fund.
    senior = mods["Senior bonds (credit enhanced)"]
    assert rows["Senior bonds (credit enhanced)"][0] == float(senior.source["amount"])
    assert rows["Senior bonds (credit enhanced)"][3] == "Scheduled payments"
    assert rows["Mezzanine bonds A"][0] == 990000
    assert rows["Mezzanine bonds A"][3].startswith("From leftover cash: 75% of the cash all the junior loans share")
    assert rows["Mezzanine bonds A"][5] == 74250                       # its reserve fund
    assert abs(rows["All debt"][0] - sum(float(m.source.get("amount") or 0) for m in mods.values()
                                         if m.vehicle_type == "debt")) < 1

    # How the senior loan was sized, the limits across the loans, the refinance check.
    assert "How Senior bonds (credit enhanced) was sized" in rows
    assert rows["What set the loan"][0] == "Coverage"
    assert rows["Allowed by coverage"][0] == float(senior.source["sizing_summary"]["dscr"])
    assert rows["Taxable share of this lender's financing"][2] == "Meets it"
    assert any(label.startswith("Senior bonds (credit enhanced): could it be refinanced in year") for label in rows)

    # Where each year's cash goes, with coverage for all the debt; sponsor earnings.
    yearly = out.yearly_cash
    assert rows["Cash to hand out"][yearly["years"]] == float(yearly["hand_out_total"])
    assert rows["   Through Mezzanine bonds A"][2] == float(yearly["coverage"]["rows"][1]["by_year"][2])
    assert rows["   Mezzanine bonds A"][yearly["years"]] > 0            # paid from the cash, by year
    assert "What the sponsor's side receives" in rows
    assert rows["Received less put in"][0] == float(out.sponsor_earnings["net_total"])

    # A plain deal has no such sheet.
    for m in mods.values():
        if m.vehicle_type == "debt":
            m.source = {"amount": m.source.get("amount"), "interest_rate_pct": 6.0}
    out.sponsor_earnings = None
    await session.flush()
    plain = load_workbook(BytesIO(await export_investor_workbook(sid, session)))
    assert financing_tables.SHEET_NAME not in plain.sheetnames


@pytest.mark.asyncio
async def test_the_senior_bonds_can_be_replaced_when_the_lenders_commitment_ends(session):
    """FOLLOWUPS 285, the tender as a real cash event. Ticked on the senior
    bonds with a date before the sale: from that month the cash flow pays the
    new loan, the lender's yearly fees end, the reserve held with the bonds
    comes back, the juniors are still paid from what is left, and the sale
    repays what the new loan owes. The year-by-year table still adds up."""
    from io import BytesIO

    from openpyxl import load_workbook

    from app.engines.cashflow import compute_cash_flows
    from app.engines.waterfall import compute_waterfall
    from app.exporters import financing_tables
    from app.exporters.investor_export import export_investor_workbook
    from app.models.cashflow import CashFlow, CashFlowLineItem

    _org, _user, project = await _build(session)
    sid = project.scenario_id
    label = "Senior bonds (credit enhanced)"

    async def senior():
        return (await session.execute(select(CapitalModule).where(
            CapitalModule.scenario_id == sid, CapitalModule.label == label))).scalar_one()

    async def rows():
        return list((await session.execute(
            select(CashFlow).where(CashFlow.scenario_id == sid).order_by(CashFlow.period))).scalars())

    before = [Decimal(str(r.debt_service)) for r in await rows()]
    loan = await senior()
    # As built the date (year 10) is past this deal's sale: nothing is replaced.
    assert "replaced" not in loan.source["refi_test_result"]
    loan.source = {**loan.source, "refi_test": {**loan.source["refi_test"], "at_year": 4,
                                                "replace": True, "cost_pct": 1}}
    await session.flush()
    for _ in range(2):
        await compute_cash_flows(sid, session)
    await compute_waterfall(session=session, deal_model_id=sid)
    await session.commit()
    session.expire_all()

    loan = await senior()
    replaced = loan.source["refi_test_result"]["replaced"]
    par = Decimal(str(loan.source["amount"]))
    # Still interest-only in year 4, so the new loan is the whole par.
    assert replaced["loan_month"] == 48 and Decimal(replaced["new_loan"]) == par
    assert replaced["paid_down"] == "0" and Decimal(replaced["cost"]) == (par / 100).quantize(Decimal("1"))

    after = await rows()
    sale = after[-1].period
    paid = [Decimal(str(r.debt_service)) for r in after]
    # Loan month 48 is month 49: loan month 0 is the month after closing
    # (FOLLOWUPS 324 ruling 1).
    assert paid[:49] == before[:49]
    assert all(p > b for p, b in zip(paid[49:sale], before[49:sale]))      # paying down at 6.5% now

    items: dict[str, list] = {}
    for li in (await session.execute(select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == sid))).scalars():
        items.setdefault(li.label, []).append((li.period, Decimal(str(li.net_amount))))
    assert items[f"{label} — replaced by a new loan"] == [(49, par)]
    assert items[f"{label} — cost of the new loan"] == [(49, Decimal(replaced["cost"]))]
    assert [p for p, _ in items["Operating Reserve — handed back"]] == [49]
    assert max(p for p, _ in items[f"{label} — Credit enhancement and servicing"]) == 48
    payoff = items[f"Loan Payoff Balance — {label}"][0][1]
    assert Decimal("0") < payoff < par                                    # the new loan has paid down

    # The juniors are still paid, and every dollar of each year is accounted for.
    mods = {m.id: m.label for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == sid))).scalars()}
    got: dict[str, Decimal] = {}
    for r in (await session.execute(select(WaterfallResult).where(WaterfallResult.scenario_id == sid))).scalars():
        name = mods.get(r.capital_module_id)
        if name:
            got[name] = got.get(name, Decimal("0")) + Decimal(str(r.cash_distributed or 0))
    assert got.get("Mezzanine bonds A", 0) > 0, got
    assert got.get("Subordinate bonds (sponsor's affiliate)", 0) > 0, got
    assert abs(got.get(label, Decimal("0")) - payoff) < 1, got       # the sale repays the new loan
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == sid))).scalars().first()
    assert out.yearly_cash["left_total"] == "0"

    ws = load_workbook(BytesIO(await export_investor_workbook(sid, session)))[financing_tables.SHEET_NAME]
    sheet = {str(r[0].value): r[1].value for r in ws.iter_rows() if r[0].value}
    assert sheet["In the cash flow the loan is replaced that year by a new loan of"] == float(par)
    assert sheet["Cost of the new loan"] == float(replaced["cost"])


@pytest.mark.parametrize("name", ["agency_bond_deal", "agency_bond_deal_variable",
                                  "agency_bond_new_construction"])
def test_the_bond_templates_pay_the_senior_bonds_monthly(name) -> None:
    """Steph 12-20: the default is monthly, as the borrower pays the servicer
    in the Freddie precedents (Crenshaw OS p.92 s.4.07, p.98); twice a year
    stays an option on the loan. Twice-yearly months left the junior pool
    short in those months on a tight deal."""
    import json
    from pathlib import Path

    tpl = json.loads((Path(__file__).resolve().parents[2] / "scripts" / "templates" / f"{name}.json")
                     .read_text(encoding="utf-8"))
    pays = [m["carry"]["payments"] for m in tpl["template_json"]["capital_modules"]
            if (m.get("carry") or {}).get("payments")]
    assert pays and all(p["interest_every_months"] == 1 and p["principal_every_months"] == 1
                        for p in pays)
