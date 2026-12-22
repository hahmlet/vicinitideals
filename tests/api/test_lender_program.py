"""A loan's settings saved as a reusable lender preset (FOLLOWUPS 285 area 1).

Save a fully set-up loan (rate, coverage, yearly fees, the lender's NOI
floors, payment terms) as an organization preset; Deal Setup then gives a
new deal's loan the same settings. The amount, engine output and one
property's dollar figures never travel.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers.ui_wizards import finish_deal_setup
from app.models.capital import CapitalModule
from app.models.source_vehicle import SourceVehicle
from app.services.lender_program import keep_program_keys, program_from_loan, program_summary
from tests.api.test_ui_eligibility_editors import _auth, _debt_module, _seed_scenario

FEES = [{"label": "Credit enhancement fee", "rate_pct": 0.45, "basis": "outstanding",
         "counts_in_coverage": True},
        {"label": "Servicing fee", "rate_pct": 0.22, "basis": "original",
         "counts_in_coverage": True}]
SOURCE = {
    "amount": "9500000", "interest_rate_pct": 5.4, "amort_term_years": 35, "dscr_min": 1.25,
    "ltv_pct": 80, "auto_size": True, "dscr_test": "every_year", "par_round_to": 5000,
    "annual_fees": FEES,
    "underwriting": {"vacancy_floor_pct": 5.0, "replacement_reserve_per_unit": 300.0,
                     "property_tax_annual": 185000.0, "noi_override_annual": 700000.0},
    "sizing_tests": {"payment": "amortizing", "amort_years": 35, "rate_addon_pct": 0.25,
                     "appraised_value": 41500000.0, "value_cap": "purchase_price"},
    "refi_test": {"at_year": 10, "rate_pct": 7.0, "added_tax_annual": 185000.0},
    "stack_tests": {"taxable_share_max_pct": 25.0, "combined_ltv_max_pct": 100.0},
    "tax_status": "tax_exempt", "financing_group": "Agency",
    "tax_checks": {"private_use_amount": 250000.0, "set_aside": "40_60"},
    "tax_check_result": {"warnings": 1},
    "variable_rate": {"index_pct": 3.25, "cap_strike_pct": 4.5, "cap_cost_pct": 1.5},
    "variable_rate_result": {"pay_rate_pct": 3.25},
    "reserve_fund": {"months": 6.0, "amount": 428625.0},
    "tax_escrow": {"months": 6.0, "tax_rate_pct": 1.0, "released_month": 12, "amount": 49517.0},
    "conversion": {"at": "operation_stabilized", "dscr_min": 1.25, "pay_down": True},
    # Engine output from this deal's last compute:
    "loan_cost": {"all_in_tic_pct": 5.6}, "coverage_by_year": [{"year": 1}],
    "underwriting_noi": {"underwritten_noi": 1.0}, "binding_constraint": "dscr",
    "dscr_binding_year": 3, "sizing_summary": {"binding": "dscr"},
    "refi_test_result": {"passes": True}, "stack_test_result": {"passes": True},
    "conversion_result": {"passes": False, "paid_down": "571429"},
}
CARRY = {"schedule": [{"label": "IO", "carry_type": "io_only",
                       "duration": {"type": "months", "months": 84}, "rate_pct": 5.4},
                      {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
                       "rate_pct": 5.4, "amort_term_years": 35}],
         "payments": {"interest_every_months": 6, "principal_every_months": 12,
                      "linked_issue": "2027 bonds", "payoff_order": 2, "linked_factor": "0.0061"}}


@pytest.mark.unit
def test_a_program_keeps_the_lenders_terms_and_drops_the_deals() -> None:
    src, carry, exit_cfg = program_from_loan(
        SOURCE, CARRY, {"exit_type": "full_payoff", "exit_vehicle": "0b1c-some-other-loan"},
    )
    assert src == {
        "interest_rate_pct": 5.4, "amort_term_years": 35, "dscr_min": 1.25, "ltv_pct": 80,
        "auto_size": True, "dscr_test": "every_year", "par_round_to": 5000, "annual_fees": FEES,
        "underwriting": {"vacancy_floor_pct": 5.0, "replacement_reserve_per_unit": 300.0},
        # How the lender tests the loan travels; this property's appraisal does not.
        "sizing_tests": {"payment": "amortizing", "amort_years": 35, "rate_addon_pct": 0.25,
                         "value_cap": "purchase_price"},
        # The refinance check travels; this property's tax figure does not.
        "refi_test": {"at_year": 10, "rate_pct": 7.0},
        # The limits across all the loans and the loan's two marks travel.
        "stack_tests": {"taxable_share_max_pct": 25.0, "combined_ltv_max_pct": 100.0},
        "tax_status": "tax_exempt", "financing_group": "Agency",
        # The set-aside the program commits to travels; this deal's dollars and warnings do not.
        "tax_checks": {"set_aside": "40_60"},
        # The index, the cap and its cost as a percent travel; the answer does not.
        "variable_rate": {"index_pct": 3.25, "cap_strike_pct": 4.5, "cap_cost_pct": 1.5},
        # The loan's reserve fund rule travels; this deal's dollar figure does not.
        "reserve_fund": {"months": 6.0},
        # The tax escrow rule travels (months, tax rate, when it comes back);
        # this deal's dollar figure does not.
        "tax_escrow": {"months": 6.0, "tax_rate_pct": 1.0, "released_month": 12},
        # When the loan converts and how it is tested then travel; the answer does not.
        "conversion": {"at": "operation_stabilized", "dscr_min": 1.25, "pay_down": True},
    }
    assert carry["schedule"] == CARRY["schedule"]
    assert carry["payments"] == {"interest_every_months": 6, "principal_every_months": 12,
                                 "linked_issue": "2027 bonds", "payoff_order": 2}
    assert exit_cfg == {"exit_type": "full_payoff"}
    assert SOURCE["amount"] == "9500000" and "linked_factor" in CARRY["payments"]  # inputs untouched
    assert program_summary(src) == [
        "2 yearly fees (0.67% a year)", "lender's own NOI rules", "lender's sizing tests",
        "refinance check", "converts part-way", "variable rate", "tax escrow until the exemption",
        "limits across all the loans",
        "coverage tested every year"]
    assert program_summary({"interest_rate_pct": 6}) == []
    # A loan whose only sizing setting was the appraisal leaves no block behind.
    only_value, _c, _e = program_from_loan(
        {"sizing_tests": {"appraised_value": 1.0}, "reserve_fund": {"amount": 428625.0},
         "tax_escrow": {"amount": 49517.0}, "tax_checks": {"private_use_amount": 5.0},
         # Passing on what one property does not need names a property of the deal.
         "pass_extra": {"from": "5d0c0f6e-0000-0000-0000-000000000001"}}, None, None)
    assert only_value == {}


@pytest.mark.unit
def test_a_settings_edit_keeps_the_program_extras() -> None:
    existing = {"interest_rate_pct": 5.4, "dscr_min": 1.25, "annual_fees": FEES,
                "underwriting": {"vacancy_floor_pct": 5.0},
                "sizing_tests": {"payment": "amortizing"}}
    edited = keep_program_keys({"interest_rate_pct": 5.9, "dscr_min": 1.3, "auto_size": True}, existing)
    assert edited == {"interest_rate_pct": 5.9, "dscr_min": 1.3, "auto_size": True,
                      "annual_fees": FEES, "underwriting": {"vacancy_floor_pct": 5.0},
                      "sizing_tests": {"payment": "amortizing"}}
    assert keep_program_keys({"interest_rate_pct": 6}, {"interest_rate_pct": 5}) == {"interest_rate_pct": 6}
    assert keep_program_keys(None, None) is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_save_as_preset_then_deal_setup_gives_a_new_deal_the_same_loan(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _project, _inputs = await _seed_scenario(session)
    user.is_org_admin = True
    loan = _debt_module(deal_model.id, label="Senior bonds", source=dict(SOURCE), carry=dict(CARRY),
                        exit_terms={"exit_type": "full_payoff", "trigger": "sale"})
    session.add(loan)
    await session.commit()
    await _auth(client, user.id)
    url = f"/ui/models/{deal_model.id}/capital-modules/{loan.id}/save-as-preset"

    resp = await client.post(url, data={"preset_name": ""})
    assert resp.status_code == 200 and "Type a name" in resp.text

    resp = await client.post(url, data={"preset_name": "Agency credit enhancement"})
    assert resp.status_code == 200, resp.text
    assert "Saved the preset" in resp.text and "2 yearly fees (0.67% a year)" in resp.text
    assert "for your organization" in resp.text
    preset = (await session.execute(
        select(SourceVehicle).where(SourceVehicle.label == "Agency credit enhancement")
    )).scalar_one()
    assert preset.scope == "org" and preset.owner_id == user.org_id
    assert preset.vehicle_type == "debt" and float(preset.interest_rate_pct) == 5.4
    cfg = preset.source_config
    assert cfg["annual_fees"] == FEES and cfg["dscr_min"] == 1.25
    assert cfg["underwriting"] == {"vacancy_floor_pct": 5.0, "replacement_reserve_per_unit": 300.0}
    assert "amount" not in cfg and "loan_cost" not in cfg and "underwriting_noi" not in cfg
    assert "linked_factor" not in preset.carry_config["payments"]

    # Same name again: updated, not duplicated.
    resp = await client.post(url, data={"preset_name": "Agency credit enhancement"})
    assert "Updated the preset" in resp.text
    assert len((await session.execute(
        select(SourceVehicle).where(SourceVehicle.label == "Agency credit enhancement")
    )).scalars().all()) == 1

    # A new deal that picks the preset in Deal Setup gets the same loan.
    user2_ctx = await _seed_scenario(session)
    _other_user, new_deal, _p2, new_inputs = user2_ctx
    new_deal_obj = new_deal
    # Same organization as the preset: reuse the first user's org on the new deal.
    from app.models.deal import Deal

    deal_row = await session.get(Deal, new_deal_obj.deal_id)
    deal_row.org_id = user.org_id
    new_inputs.debt_types = ["permanent_debt"]
    new_inputs.debt_terms = {"permanent_debt": {"vehicle_id": str(preset.id)}}
    await session.flush()
    assert await finish_deal_setup(session, new_deal_obj, user, {}) is None
    await session.flush()
    auto = [m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == new_deal_obj.id)
    )).scalars() if "(auto)" in m.label]
    assert len(auto) == 1 and auto[0].label == "Agency credit enhancement (auto)"
    got = auto[0].source
    assert got["annual_fees"] == FEES
    assert got["underwriting"] == {"vacancy_floor_pct": 5.0, "replacement_reserve_per_unit": 300.0}
    assert got["dscr_test"] == "every_year" and got["dscr_min"] == 1.25 and got["auto_size"] is True
    assert auto[0].carry["payments"]["interest_every_months"] == 6
    assert auto[0].source_vehicle_id == preset.id


@pytest.mark.asyncio
@pytest.mark.integration
async def test_save_as_preset_refuses_another_deals_loan(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _p, _i = await _seed_scenario(session)
    _u2, other_deal, _p2, _i2 = await _seed_scenario(session)
    loan = _debt_module(other_deal.id, source=dict(SOURCE))
    session.add(loan)
    await session.commit()
    await _auth(client, user.id)
    resp = await client.post(
        f"/ui/models/{deal_model.id}/capital-modules/{loan.id}/save-as-preset",
        data={"preset_name": "Sneaky"},
    )
    assert resp.status_code == 404
    assert (await session.execute(
        select(SourceVehicle).where(SourceVehicle.label == "Sneaky")
    )).first() is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_someone_who_is_not_an_org_admin_saves_their_own_preset(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _p, _i = await _seed_scenario(session)
    user.is_org_admin = False
    loan = _debt_module(deal_model.id, source=dict(SOURCE))
    session.add(loan)
    await session.commit()
    await _auth(client, user.id)
    resp = await client.post(
        f"/ui/models/{deal_model.id}/capital-modules/{loan.id}/save-as-preset",
        data={"preset_name": "My lender"},
    )
    assert resp.status_code == 200 and "for you." in resp.text
    preset = (await session.execute(
        select(SourceVehicle).where(SourceVehicle.label == "My lender")
    )).scalar_one()
    assert preset.scope == "user" and preset.owner_id == user.id
