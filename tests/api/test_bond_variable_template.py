"""The ready-made variable-rate agency bond template, taken through the real
"Build the deal" (FOLLOWUPS 285: Steph's pick 12-19).

The definition is data (``scripts/templates/agency_bond_deal_variable.json``):
the fixed-rate agency bond template with its senior bonds floating on SIFMA
under a rate cap, every figure a placeholder. Nothing in ``app/`` names the
lender; each setting is one the site already had (FINANCIAL_MODEL 2.31).
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.capital import CapitalModule
from app.models.cashflow import CashFlow, CashFlowLineItem
from app.models.deal import UseLine
from scripts.seed_scenario_template import REPO, load_definition, upsert_template
from tests.api.test_email_om_review import _call, _seed
from tests.api.test_om_build import OFFER, _built, _form

DEFINITION = REPO / "scripts" / "templates" / "agency_bond_deal_variable.json"
FIXED = REPO / "scripts" / "templates" / "agency_bond_deal.json"
SENIOR = "Senior bonds (credit enhanced, variable rate)"


async def _build(session, definition=DEFINITION, price: str = "6,000,000"):
    org, user, row = await _seed(session)
    template, outcome = await upsert_template(session, org.id, load_definition(definition))
    assert outcome == "created"
    await session.commit()
    row_id = row.id
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row_id}/create-deals", {},
                       data=_form(build="1", template_id=str(template.id), offer_date=OFFER,
                                  field_acquisition_cost=price))
    assert resp.status_code == 303, resp.text
    _row, project = await _built(session, row_id)
    mods = {m.label: m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == project.scenario_id))).scalars()}
    return project, mods


def test_the_variable_template_is_the_fixed_one_with_its_senior_floating() -> None:
    """Only the senior bonds differ from the fixed-rate template: the rest of
    the stack (the taxable loan, the two mezzanine pieces, the sponsor's
    piece, the owner) is the same."""
    fixed = load_definition(FIXED)["template_json"]["capital_modules"]
    floating = load_definition(DEFINITION)["template_json"]["capital_modules"]
    assert [m["label"] for m in floating[1:]] == [m["label"] for m in fixed[1:]]
    assert floating[1:] == fixed[1:]
    senior = floating[0]["source"]
    vr = senior["variable_rate"]
    # Guide 28.12(k): a cap of at least five years, about 125% of its cost set aside.
    assert vr["cap_term_years"] >= 5 and vr["cap_escrow_pct"] == 125
    # Guide 28.2(a): tested at the index plus the fees plus 200 basis points.
    assert senior["sizing_tests"]["rate_addon_pct"] == 2.0
    assert senior["interest_rate_pct"] == vr["index_pct"] + vr["spread_pct"]
    assert "placeholder" in senior["placeholder_note"]


@pytest.mark.asyncio
async def test_build_with_the_variable_template_makes_a_balanced_floating_bond_deal(session):
    project, mods = await _build(session)
    sid = project.scenario_id
    assert SENIOR in mods and not [lbl for lbl in mods if "(auto)" in lbl], sorted(mods)

    def amt(label):
        return Decimal(str(mods[label].source.get("amount") or 0))

    senior = mods[SENIOR].source
    amount = amt(SENIOR)
    assert amount > 0 and amount % 5000 == 0

    # It pays SIFMA plus 0.10% (3.10%); at the cap, 5.10%. The lender tests
    # it at 3.10% + 0.95% of yearly fees + 2% = 6.05%, which already covers
    # the capped rate with its fees: the test the Guide's add-on is for.
    result = senior["variable_rate_result"]
    assert result["pay_rate_pct"] == 3.1 and result["max_rate_pct"] == 5.1
    assert senior["sizing_summary"]["test_rate_pct"] == 6.05
    assert result["max_rate_with_fees_pct"] == 6.05 and result["test_covers_cap"] is True
    assert senior["interest_rate_pct"] == 3.1

    # The cap is a cost at closing: 1% of the bonds.
    lines = {u.label: Decimal(str(u.amount)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project.id))).scalars()}
    assert abs(lines[f"{SENIOR} — Interest Rate Cap"] - amount / 100) <= 1

    # Each month 0.25% a year of the bonds goes into the cap escrow. The
    # template holds the deal ten years (FOLLOWUPS 304), so the five-year
    # cap runs out twice before the sale: the escrow buys the second, and a
    # third for the month left before the sale at that month's share of a
    # cap (FOLLOWUPS 322: it cost a whole cap), and what it still holds
    # comes back at the sale.
    months = len(list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == sid))).scalars()))
    assert 120 < months < 126
    items: dict[str, Decimal] = {}
    for i in (await session.execute(
            select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == sid))).scalars():
        items[i.label] = items.get(i.label, Decimal("0")) + Decimal(str(i.net_amount))
    escrow = items[f"{SENIOR} — Rate cap replacement escrow"]
    back = items[f"{SENIOR} — Rate cap escrow handed back"]
    assert Decimal(result["escrow_annual"]) == amount * Decimal("0.0025")
    assert abs(escrow - amount * Decimal("0.0025") / 12 * months) < 1
    loan_months = months - 1                       # paid off in the last month, period months - 1
    assert loan_months - 120 in (1, 2, 3, 4)
    caps = Decimal(60 + (loan_months - 120)) / 60   # the second cap, and the third's share
    assert abs(back - (escrow - caps * amount / 100)) < 1
    # The liquidity fee is 0.20% a year of the bonds outstanding: the full
    # amount while they pay interest only, a little less once they pay down
    # (the ten-year hold reaches into those years).
    flat = amount * Decimal("0.002") / 12 * months
    assert flat * Decimal("0.97") < items[f"{SENIOR} — Liquidity facility"] <= flat + 1

    # Sources equal uses; the sponsor piece takes what is left; placeholders stay.
    uses = sum(lines.values(), Decimal("0"))
    assert abs(sum((amt(lbl) for lbl in mods), Decimal("0")) - uses) < 1
    assert amt("Owner Equity") == 0
    for label, module in mods.items():
        if module.vehicle_type == "debt":
            assert module.source.get("placeholder_note"), label


@pytest.mark.asyncio
async def test_floating_borrows_less_than_fixed_on_the_same_property(session):
    """The same OM built on both templates: tested at 6.05% the floating
    senior bonds come out smaller than the fixed ones tested at 5.25%, and
    the sponsor's piece fills the difference."""
    sponsor = "Subordinate bonds (sponsor's affiliate)"

    def amounts(mods) -> dict[str, Decimal]:
        return {label: Decimal(str(m.source.get("amount") or 0)) for label, m in mods.items()}

    floating = amounts((await _build(session))[1])
    fixed = amounts((await _build(session, definition=FIXED))[1])
    assert floating[SENIOR] < fixed["Senior bonds (credit enhanced)"]
    assert floating[sponsor] > fixed[sponsor]
