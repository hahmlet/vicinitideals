"""The ready-made new-construction bond template, taken through the New Deal form.

FOLLOWUPS 285 (Steph 12-18: "New-construction template"). The definition is
data (``scripts/templates/agency_bond_new_construction.json``); nothing in
``app/`` names a lender. One senior bond loan stands in for the automatic
construction-to-permanent loan: interest and yearly fees come from the budget
while the building goes up, a letter of credit fee runs until the loan
converts at the end of lease-up, and a junior bond piece fills the rest.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.capital import CapitalModule, CapitalModuleProject, WaterfallResult
from app.models.cashflow import CashFlow, CashFlowLineItem
from app.models.deal import IncomeStream, OperatingExpenseLine, ScenarioSnapshot, UseLine
from app.models.project import Project
from scripts.seed_scenario_template import REPO, load_definition, upsert_template
from tests.conftest import PRODUCTION_ACTIVE_PHASES, seed_org, set_client_auth

DEFINITION = REPO / "scripts" / "templates" / "agency_bond_new_construction.json"
SENIOR = "Senior bonds (credit enhanced, forward)"
JUNIOR = "Subordinate bonds"
D = Decimal


async def _build(client: AsyncClient, session: AsyncSession, *, rent: str = "1900") -> dict:
    """New Deal form with the template, the timeline, Deal Setup, then a
    40-unit building's costs and rents, and Calculate."""
    org, user = await seed_org(session)
    template, outcome = await upsert_template(session, org.id, load_definition(DEFINITION))
    assert outcome == "created"
    await session.commit()
    set_client_auth(client, user.id)

    resp = await client.post("/ui/deals/create", data={
        "name": "Forty new homes", "deal_type": "new_construction", "acquisition_cost": "600000",
        "org_id": str(org.id), "template_id": str(template.id)}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    project = (await session.execute(
        select(Project).order_by(Project.created_at.desc()).limit(1))).scalar_one()
    project_id, model_id = project.id, project.scenario_id

    resp = await client.post(f"/ui/projects/{project_id}/timeline-wizard", data={
        "anchor_type": "close", "anchor_date": date(2027, 3, 1).isoformat(),
        "anchor_duration_days": "30",
        "milestone_types": ["close", "construction", "operation_lease_up",
                            "operation_stabilized", "divestment"],
        "duration_construction": "420", "duration_operation_lease_up": "240",
        "duration_operation_stabilized": "3650", "_wizard": "1"})
    assert resp.status_code == 303, resp.text
    resp = await client.post(f"/ui/projects/{project_id}/approve-timeline", data={"_wizard": "1"})
    assert resp.status_code == 303, resp.text
    resp = await client.post(f"/ui/models/{model_id}/setup/complete", data={})
    assert resp.status_code == 204, resp.text

    session.expire_all()
    for stream in (await session.execute(
            select(IncomeStream).where(IncomeStream.project_id == project_id))).scalars():
        await session.delete(stream)
    session.add(IncomeStream(
        project_id=project_id, stream_type="residential_rent", label="Homes", unit_count=40,
        amount_per_unit_monthly=D(rent), stabilized_occupancy_pct=D("95"),
        escalation_rate_pct_annual=D("3"), active_in_phases=list(PRODUCTION_ACTIVE_PHASES)))
    session.add(OperatingExpenseLine(
        project_id=project_id, label="Operating costs", annual_amount=D("240000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=list(PRODUCTION_ACTIVE_PHASES)))
    session.add(UseLine(project_id=project_id, label="Building", amount=D("7000000"),
                        phase="construction", cost_category="hard"))
    await session.commit()

    resp = await client.post(f"/api/models/{model_id}/compute")
    assert resp.status_code == 200, resp.text
    session.expire_all()
    mods = {m.label: m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == model_id))).scalars()}
    rows = list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == model_id).order_by(CashFlow.period))).scalars())
    items = list((await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == model_id))).scalars())
    uses = {u.label: D(str(u.amount or 0)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id))).scalars()}
    return {"mods": mods, "rows": rows, "items": items, "uses": uses,
            "model_id": model_id, "project_id": project_id}


@pytest.mark.asyncio
async def test_the_templates_hold_sells_twelve_years_after_closing(
    client: AsyncClient, session: AsyncSession,
) -> None:
    """The template's 12-year hold (the bonds' term) reaches the timeline
    step: with no stabilized length typed, the sale lands 12 years after
    closing. A deal without a template keeps the usual five years."""
    from app.models.milestone import Milestone

    org, user = await seed_org(session)
    template, _ = await upsert_template(session, org.id, load_definition(DEFINITION))
    await session.commit()
    org_id, template_id_str = str(org.id), str(template.id)
    set_client_auth(client, user.id)

    async def lay(template_id: str | None) -> dict[str, int]:
        data = {"name": "Forty new homes", "deal_type": "new_construction",
                "acquisition_cost": "600000", "org_id": org_id}
        if template_id:
            data["template_id"] = template_id
        resp = await client.post("/ui/deals/create", data=data, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        project_id = (await session.execute(
            select(Project.id).order_by(Project.created_at.desc()).limit(1))).scalar_one()
        resp = await client.post(f"/ui/projects/{project_id}/timeline-wizard", data={
            "anchor_type": "close", "anchor_date": date(2027, 3, 1).isoformat(),
            "anchor_duration_days": "30",
            "milestone_types": ["close", "construction", "operation_lease_up",
                                "operation_stabilized", "divestment"],
            "duration_construction": "420", "duration_operation_lease_up": "240"})
        assert resp.status_code == 303, resp.text
        session.expire_all()
        return {str(getattr(m.milestone_type, "value", m.milestone_type)): m.duration_days
                for m in (await session.execute(
                    select(Milestone).where(Milestone.project_id == project_id))).scalars()}

    held = await lay(template_id_str)
    # The deal type's own steps between closing and stabilized (pre-development
    # 180, construction 365, lease-up 120) came out of the 12 years when the
    # deal was made; the timeline step keeps that length.
    assert held["operation_stabilized"] == 12 * 365 - 180 - 365 - 120
    plain = await lay(None)
    assert plain["operation_stabilized"] == 1825


@pytest.mark.asyncio
async def test_new_deal_with_the_template_builds_a_forward_bond_deal(
    client: AsyncClient, session: AsyncSession,
) -> None:
    b = await _build(client, session)
    mods, uses = b["mods"], b["uses"]

    # The template's own sources and nothing beside them: no automatic
    # construction loan, no default GP/LP pair.
    assert set(mods) == {SENIOR, JUNIOR, "Owner Equity"}
    senior, junior = mods[SENIOR].source, mods[JUNIOR].source

    def amt(label: str) -> Decimal:
        return D(str(mods[label].source.get("amount") or 0))

    # The senior bonds are held by the lender's tests, in $5,000s; the junior
    # piece takes the rest; the owner puts in nothing; the deal balances.
    summary = senior["sizing_summary"]
    assert summary["binding"] in ("ltv", "dscr"), summary
    assert summary["value_basis"] == "all_costs" and summary["test_payment"] == "amortizing"
    assert D("0") < amt(SENIOR) <= min(D(summary["ltv"]), D(summary["dscr"]))
    assert amt(SENIOR) % 5000 == 0 and amt(SENIOR) < D(summary["gap_fill"])
    assert amt(JUNIOR) > 100000 and amt("Owner Equity") == 0
    assert abs(sum(amt(label) for label in mods) - sum(uses.values())) < 1
    for label in (SENIOR, JUNIOR):
        assert mods[label].source.get("placeholder_note"), label

    rows = b["rows"]
    first = {t: next(r.period for r in rows if str(getattr(r.period_type, "value", r.period_type)) == t)
             for t in ("construction", "lease_up", "stabilized", "exit")}
    # While the building goes up the bonds' interest and yearly fees come from the budget.
    assert uses["Interest Reserve"] > 0
    assert uses[f"{SENIOR} \u2014 Fees During Construction"] > 0
    assert all(D(str(r.debt_service)) == 0 for r in rows[:first["lease_up"]])
    assert all(D(str(r.debt_service)) > 0 for r in rows[first["lease_up"]:first["exit"]])

    paid: dict[str, list[int]] = {}
    for item in b["items"]:
        paid.setdefault(item.label, []).append(item.period)
    # The letter of credit fee stops the month the loan converts; the
    # credit enhancement fee runs on to the sale.
    lc = sorted(paid[f"{SENIOR} \u2014 Construction letter of credit"])
    assert lc == list(range(first["lease_up"], first["stabilized"]))
    kept = sorted(paid[f"{SENIOR} \u2014 Credit enhancement and servicing"])
    assert kept[0] == first["lease_up"] and kept[-1] == first["exit"]

    # It converts when lease-up ends, and on these rents it passes the
    # permanent lender's test: nothing is paid down.
    result = senior["conversion_result"]
    assert result["loan_month"] + 1 == first["stabilized"]   # loan month 0 is the month after closing
    assert result["passes"] is True and result["shortfall"] == "0"
    assert "paid_down" not in result
    assert not [label for label in paid if "paid down when it converted" in label]

    # Bonds are issued in full at closing: the interest paid from the budget
    # is cash set aside that day, so every dollar of the costs is put in and
    # the junior piece is owed (and paid) on its whole amount.
    aside = [(i.period, D(str(i.net_amount))) for i in b["items"]
             if i.label == "Interest Reserve \u2014 set aside at closing"]
    assert len(aside) == 1 and aside[0][0] == 0 and aside[0][1] > 100000
    held = sum(D(str(i.net_amount)) for i in b["items"] if i.label == "Operating Reserve \u2014 deposit held")
    cash_out = sum(-D(str(r.net_cash_flow)) for r in rows if D(str(r.net_cash_flow)) < 0)
    assert abs(cash_out - sum(uses.values())) < 3, (cash_out, sum(uses.values()), aside, held)

    # All of that interest is set aside: the months of lease-up the rent
    # cannot cover the loan payment are in the lease-up reserve (with the
    # operating costs it always held), which those months draw on. What
    # they do not use is held and handed back.
    assert abs(aside[0][1] - uses["Interest Reserve"]) < 3
    short = sum(-D(str(r.net_cash_flow)) for r in rows[first["lease_up"]:first["stabilized"]]
                if D(str(r.net_cash_flow)) < 0)
    unused = sum(D(str(i.net_amount)) for i in b["items"]
                 if i.label == "Operating Deficit Reserve \u2014 unused part held")
    assert short > 100000 and abs(uses["Operating Deficit Reserve"] - unused - short) < 3
    assert unused < uses["Operating Deficit Reserve"] * D("0.03")

    # The junior bonds are issued at closing too and raise two years of their
    # own interest, which pays it while the building goes up and leases:
    # they take no cash for interest in those months, and nothing comes back
    # at the sale.
    assert junior["reserve_fund"] == {"months": 24, "pays_interest": True}
    assert junior["reserve_returned_at_payoff"] is True
    # Steph 12-27: 10% a year with unpaid interest compounding (7.5% simple before).
    assert junior["interest_rate_pct"] == 10 and junior["leftover_cash"]["compounds"] is True
    assert abs(uses[f"{JUNIOR} \u2014 Reserve Fund"] - amt(JUNIOR) * D("0.10") * 2) < 3
    assert not [label for label in paid if label.endswith("Reserve Fund released")]
    to_junior: dict[int, Decimal] = {}
    for w in (await session.execute(select(WaterfallResult).where(
            WaterfallResult.scenario_id == b["model_id"],
            WaterfallResult.capital_module_id == mods[JUNIOR].id))).scalars():
        to_junior[w.period] = to_junior.get(w.period, D("0")) + D(str(w.cash_distributed))
    # (Two years of interest left unpaid would be 20% of the bonds; all the
    # cash they see in that time is a little lease-up cash toward principal.)
    early = sum(v for p, v in to_junior.items() if p < 24)
    assert to_junior and early < amt(JUNIOR) * D("0.10") / 12, early
    assert sum(v for p, v in to_junior.items() if 24 <= p < first["exit"]) > early

    # Calculate kept its snapshot (the lease-up reserve line is stored with a
    # phase outside the form's list; reading it back used to fail).
    assert uses.get("Operating Deficit Reserve", D("0")) > 0
    snaps = (await session.execute(select(ScenarioSnapshot).where(
        ScenarioSnapshot.scenario_id == b["model_id"]))).scalars().all()
    assert snaps

    # Slice 10: every bond here is tax exempt and the owner puts in nothing,
    # so the costs of issuance over 2% have no other money to pay them: one
    # warning, on the first tax-exempt loan. A new building is first used
    # under the bonds, so the residential rental rule is met.
    tax = senior["tax_check_result"]
    assert "tax_check_result" not in junior
    by_key = {c["key"]: c for c in tax["checks"]}
    assert by_key["issuance_costs"]["ok"] is False and by_key["issuance_costs"]["pct"] > 2
    assert D(tax["other_money"]) == 0 and tax["warnings"] == 1 and tax["passes"] is False
    assert by_key["residential_rental"]["ok"] is True
    assert [p["basis"] for p in tax["properties"]] == ["first_use"]


@pytest.mark.asyncio
async def test_a_second_calculate_settles_and_a_stricter_lender_is_paid_down(
    client: AsyncClient, session: AsyncSession,
) -> None:
    b = await _build(client, session)
    model_id = b["model_id"]

    async def senior() -> CapitalModule:
        session.expire_all()
        return (await session.execute(select(CapitalModule).where(
            CapitalModule.scenario_id == model_id, CapitalModule.label == SENIOR))).scalar_one()

    # The loan's size and its own costs chase each other: one more Calculate
    # settles them, and a third changes nothing.
    amounts = [D(str((await senior()).source["amount"]))]
    for _ in range(2):
        assert (await client.post(f"/api/models/{model_id}/compute")).status_code == 200
        amounts.append(D(str((await senior()).source["amount"])))
    assert abs(amounts[1] - amounts[0]) <= amounts[0] / 100
    assert amounts[2] == amounts[1]

    # A permanent lender asking for more coverage than the loan was sized
    # on: the shortfall is paid down in cash the month it converts.
    loan = await senior()
    loan.source = {**loan.source, "conversion": {**loan.source["conversion"], "dscr_min": 1.6}}
    await session.commit()
    assert (await client.post(f"/api/models/{model_id}/compute")).status_code == 200
    loan = await senior()
    result = loan.source["conversion_result"]
    assert result["passes"] is False and D(result["paid_down"]) > 0
    events = [(i.period, D(str(i.net_amount))) for i in (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == model_id,
        CashFlowLineItem.label == f"{SENIOR} \u2014 paid down when it converted"))).scalars()]
    assert events == [(result["loan_month"] + 1, D(result["paid_down"]))]   # loan month 0 = month 1


@pytest.mark.asyncio
async def test_the_senior_bonds_can_float_under_a_rate_cap(
    client: AsyncClient, session: AsyncSession,
) -> None:
    """Slice 10: the template's senior bonds as variable-rate bonds with a
    rate cap, tested by the lender 2 points over the rate they pay. The deal
    still balances, the cap is a cost at closing and the next one is saved for."""
    b = await _build(client, session)
    model_id, project_id = b["model_id"], b["project_id"]
    fixed = D(str(b["mods"][SENIOR].source["amount"]))

    async def senior() -> CapitalModule:
        session.expire_all()
        return (await session.execute(select(CapitalModule).where(
            CapitalModule.scenario_id == model_id, CapitalModule.label == SENIOR))).scalar_one()

    loan = await senior()
    loan.source = {
        **loan.source,
        "variable_rate": {"index_pct": 3.25, "index_label": "SIFMA", "spread_pct": 0.1,
                          "cap_strike_pct": 4.5, "cap_term_years": 5, "cap_cost_pct": 1.5,
                          "cap_escrow_pct": 125},
        "sizing_tests": {**loan.source["sizing_tests"], "rate_addon_pct": 2.0},
    }
    await session.commit()
    for _ in range(3):
        assert (await client.post(f"/api/models/{model_id}/compute")).status_code == 200
    loan = await senior()
    src = loan.source
    amount = D(str(src["amount"]))

    # It pays the index plus what is added to it, in every phase of the loan.
    assert src["interest_rate_pct"] == 3.35
    assert [p["rate_pct"] for p in loan.carry["schedule"]] == [3.35, 3.35, 3.35]
    # Tested at 3.35% + the 1.01% of fees it keeps after converting + 2 points;
    # the most it can pay under the cap, with those fees, is 5.61%.
    result = src["variable_rate_result"]
    assert src["sizing_summary"]["test_rate_pct"] == 6.36
    assert result["test_rate_pct"] == 6.36 and result["max_rate_with_fees_pct"] == 5.61
    assert result["test_covers_cap"] is True and result["max_rate_pct"] == 4.6
    # The harder test allows a smaller loan than the fixed 4.5% one (tested at 5.51%).
    assert D("0") < amount < fixed and amount % 5000 == 0

    session.expire_all()
    mods = {m.label: D(str(m.source.get("amount") or 0)) for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == model_id))).scalars()}
    uses = {u.label: D(str(u.amount or 0)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id))).scalars()}
    cap = uses[f"{SENIOR} \u2014 Interest Rate Cap"]
    assert abs(cap - amount * D("0.015")) <= 1 and abs(D(result["cap_cost"]) - cap) <= 1
    assert abs(sum(mods.values()) - sum(uses.values())) < 1

    # 1.5% x 125% over 5 years = 0.375% of the bonds a year for the next cap:
    # paid with the loan's payments once they start, and inside the fees
    # raised at closing for the months before that.
    escrow = [(i.period, D(str(i.net_amount))) for i in (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == model_id,
        CashFlowLineItem.label == f"{SENIOR} \u2014 Rate cap replacement escrow"))).scalars()]
    assert escrow and all(abs(v - amount * D("0.375") / 1200) < D("0.01") for _p, v in escrow)
    assert abs(D(result["escrow_annual"]) - amount * D("0.00375")) <= 1
    assert uses[f"{SENIOR} \u2014 Fees During Construction"] > b["uses"][f"{SENIOR} \u2014 Fees During Construction"] * D("0.9")
    # The tax warnings are still worked out beside it.
    assert src["tax_check_result"]["warnings"] >= 1

    # What the escrow still holds comes back the month the bonds are paid off
    # (the sale): what was paid in, with its share of the fees raised at
    # closing, less a cap for each five years that ran out before then.
    async def cash() -> tuple[list, list]:
        session.expire_all()
        rows_ = list((await session.execute(select(CashFlow).where(
            CashFlow.scenario_id == model_id).order_by(CashFlow.period))).scalars())
        items_ = list((await session.execute(select(CashFlowLineItem).where(
            CashFlowLineItem.scenario_id == model_id))).scalars())
        return rows_, items_

    rows, items = await cash()
    sale_period = next(r.period for r in rows
                       if str(getattr(r.period_type, "value", r.period_type)) == "exit")
    back = [i for i in items if i.label == f"{SENIOR} \u2014 Rate cap escrow handed back"]
    assert len(back) == 1 and back[0].period == sale_period
    caps_bought = back[0].adjustments["caps_bought"]
    assert caps_bought == (sale_period - 1) // 60 and caps_bought >= 1
    paid_in = D(back[0].adjustments["paid_in"])
    assert paid_in > sum(v for _p, v in escrow)                     # the months before payments began count
    # A cap bought for less than five years costs its share (FOLLOWUPS 324).
    caps_cost = D(back[0].adjustments["caps_cost"])
    assert (caps_bought - 1) * cap < caps_cost <= caps_bought * cap + 1
    assert abs(D(str(back[0].net_amount)) - (paid_in - caps_cost)) < 1

    # The index rises a quarter point a year for three years and is then held
    # by the cap: same bonds, same pay-down, more interest from the second year.
    flat_ds = {r.period: D(str(r.debt_service)) for r in rows}
    loan = await senior()
    loan.source = {**loan.source, "variable_rate": {
        **loan.source["variable_rate"], "index_later_years": [3.5, 3.75, 4.0, 9.0]}}
    await session.commit()
    for _ in range(2):
        assert (await client.post(f"/api/models/{model_id}/compute")).status_code == 200
    loan = await senior()
    assert D(str(loan.source["amount"])) == amount and loan.source["interest_rate_pct"] == 3.35
    assert loan.source["variable_rate_result"]["rates_by_year"] == [3.35, 3.6, 3.85, 4.1, 4.6]
    rows, _items = await cash()
    moved_ds = {r.period: D(str(r.debt_service)) for r in rows}
    assert all(moved_ds[p] >= flat_ds[p] - D("0.01") for p in flat_ds)
    assert all(abs(moved_ds[p] - flat_ds[p]) < D("0.01") for p in flat_ds if p < 12)
    later = [p for p in flat_ds if 60 <= p < 84 and flat_ds[p] > 0 and p < sale_period]
    # In years six and seven the bonds pay 1.25 points more than the first year's rate
    # (on a balance a little under what was issued).
    assert later and all(moved_ds[p] - flat_ds[p] > amount * D("0.0125") / 12 * D("0.8") for p in later)
    mods = {m.label: D(str(m.source.get("amount") or 0)) for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == model_id))).scalars()}
    uses = {u.label: D(str(u.amount or 0)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id))).scalars()}
    assert abs(sum(mods.values()) - sum(uses.values())) < 1


@pytest.mark.asyncio
async def test_a_template_picked_on_the_new_deal_form_brings_its_own_equity_and_its_loans_count(
    client: AsyncClient, session: AsyncSession,
) -> None:
    """The New Deal form used to add the default GP/LP pair first and leave
    the template's sources attached to no property, so the engine never saw
    them. Now it matches the OM build: the template's equity stands in, and
    every source is on the property."""
    org, user = await seed_org(session)
    template, _ = await upsert_template(
        session, org.id, load_definition(REPO / "scripts" / "templates" / "agency_bond_deal.json"))
    await session.commit()
    set_client_auth(client, user.id)
    resp = await client.post("/ui/deals/create", data={
        "name": "Bought with bonds", "deal_type": "acquisition", "acquisition_cost": "6000000",
        "org_id": str(org.id), "template_id": str(template.id)}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    project = (await session.execute(
        select(Project).order_by(Project.created_at.desc()).limit(1))).scalar_one()
    mods = list((await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == project.scenario_id))).scalars())
    labels = {m.label for m in mods}
    assert "Senior bonds (credit enhanced)" in labels and "Owner Equity" in labels
    assert not labels & {"GP Equity", "LP Equity"}
    attached = set((await session.execute(select(CapitalModuleProject.capital_module_id).where(
        CapitalModuleProject.project_id == project.id))).scalars())
    assert attached == {m.id for m in mods}

    # With no template the form still adds the default pair.
    resp = await client.post("/ui/deals/create", data={
        "name": "Plain", "deal_type": "acquisition", "acquisition_cost": "1000000",
        "org_id": str(org.id)}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    plain = (await session.execute(
        select(Project).order_by(Project.created_at.desc()).limit(1))).scalar_one()
    assert {m.label for m in (await session.execute(select(CapitalModule).where(
        CapitalModule.scenario_id == plain.scenario_id))).scalars()} == {"GP Equity", "LP Equity"}


@pytest.mark.unit
def test_a_stored_cost_line_reads_back_with_a_phase_outside_the_forms_list() -> None:
    import uuid

    from pydantic import ValidationError

    from app.schemas.deal import UseLineCreate, UseLineRead, UseLineStored

    row = {"id": uuid.uuid4(), "project_id": uuid.uuid4(), "label": "Operating Deficit Reserve",
           "phase": "lease_up", "amount": "30604"}
    assert UseLineRead.model_validate(row).model_dump(mode="json")["phase"] == "lease_up"
    assert UseLineRead.model_validate({**row, "phase": "construction"}).model_dump(mode="json")[
        "phase"] == "construction"
    assert UseLineStored.model_validate({"label": "x", "phase": "operation_lease_up"}).phase == "operation_lease_up"
    # The write API still takes only the listed phases.
    with pytest.raises(ValidationError):
        UseLineCreate.model_validate({"label": "Site work", "phase": "lease_up"})


@pytest.mark.asyncio
async def test_deal_setup_says_the_templates_loan_takes_the_automatic_loans_place(
    client: AsyncClient, session: AsyncSession,
) -> None:
    b = await _build(client, session)
    resp = await client.get(f"/ui/models/{b['model_id']}/setup?step=2")
    assert resp.status_code == 200, resp.text
    assert 'data-testid="stood-in-construction_to_perm"' in resp.text
    assert "takes this loan" in resp.text and "Senior bonds (credit enhanced, forward)" in resp.text
    assert 'data-testid="stood-in-permanent_debt"' not in resp.text
