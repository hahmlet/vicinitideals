"""UI eligibility editors + per-module dscr_min (Slice 7 cross-surface sync).

Covers the three writeback paths wired up by the eligibility-editor UI work:

1. ``dscr_min`` form field on the debt Source drawer → ``source.dscr_min``
   JSONB key AND the ``OperationalInputs.debt_terms.permanent_debt.dscr_min``
   wizard-staging mirror (previously dead — no form input ever posted it).
2. ``eligible_use_tags`` checkbox group (sentinel-guarded) on the Source
   drawer → ``capital_modules.eligible_use_tags`` column.
3. ``eligible_module_ids`` checkbox group (sentinel-guarded) on the Use-line
   drawer → ``use_lines.eligible_module_ids`` column, plus the regression
   guard: saving a debt Source must NOT strip a use-side whitelist (the
   bidirectional grant sync only applies to fixed-amount vehicle types).

Also covers the Source Vehicle settings form persisting
``source_vehicles.eligible_use_tags`` (create + sentinel-guarded update).
"""
from __future__ import annotations

from decimal import Decimal
from html.parser import HTMLParser
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.capital import CapitalModule
from app.models.deal import OperationalInputs, UseLine
from app.models.project import Project

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]


async def _auth(client: AsyncClient, user_id) -> None:
    from tests.conftest import set_client_auth
    set_client_auth(client, user_id)
    # Drawer/wizard forms are HTMX posts in production. Also required here:
    # the onboarding_guard middleware (app/api/main.py) opens its own
    # AsyncSessionLocal (prod engine, not the test override) for non-HTMX
    # requests with a session cookie.
    client.headers["hx-request"] = "true"


async def _seed_scenario(session: AsyncSession):
    from tests.conftest import (
        seed_org, seed_opportunity, seed_deal_model_with_financials,
    )
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    deal_model, inputs, _, _ = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(
            select(Project).where(Project.scenario_id == deal_model.id)
        )
    ).scalar_one()
    return user, deal_model, project, inputs


def _debt_module(scenario_id, label="Perm Loan", **kw):
    return CapitalModule(
        id=uuid4(),
        scenario_id=scenario_id,
        label=label,
        vehicle_type="debt",
        stack_position=kw.pop("stack_position", 1),
        source=kw.pop("source", {"interest_rate_pct": 6.5}),
        carry=kw.pop("carry", {}),
        exit_terms=kw.pop("exit_terms", {}),
        **kw,
    )


def _debt_put_payload(**overrides) -> dict:
    base = {
        "label": "Perm Loan",
        "vehicle_type": "debt",
        "source_interest_rate": "6.5",
        "hold_term_years": "10",
        "amort_term_years": "30",
        "stack_position": "1",
        "compounding_period": "monthly",
        "exit_type": "full_payoff",
        "exit_vehicle": "maturity",
        "construction_carry_type": "none",
        "construction_payment_frequency": "monthly",
        "operation_carry_type": "pi",
        "operation_payment_frequency": "monthly",
        "ds_active_from_milestone": "",
        "ds_active_from_offset_days": "0",
        "ds_draw_every_n_months": "1",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# 1. dscr_min — form field lands in source AND fires the debt_terms mirror
# ---------------------------------------------------------------------------


async def test_dscr_min_persists_to_source_and_debt_terms_mirror(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, project, inputs = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    session.add(module)
    await session.commit()
    module_id, inputs_id = module.id, inputs.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/capital-modules/{module_id}",
        data=_debt_put_payload(dscr_min="1.30"),
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(CapitalModule, module_id)
    assert row is not None
    assert row.source.get("dscr_min") == pytest.approx(1.30)

    # Wizard-staging mirror on OperationalInputs.debt_terms
    oi = await session.get(OperationalInputs, inputs_id)
    assert oi is not None
    perm = (oi.debt_terms or {}).get("permanent_debt") or {}
    assert perm.get("dscr_min") == pytest.approx(1.30), (
        "dscr_min mirror to debt_terms.permanent_debt must fire when the "
        "form posts dscr_min — this writeback was previously dead."
    )


async def test_dscr_min_blank_leaves_source_untouched(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    session.add(module)
    await session.commit()
    module_id = module.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/capital-modules/{module_id}",
        data=_debt_put_payload(),  # no dscr_min field
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(CapitalModule, module_id)
    assert row is not None
    assert "dscr_min" not in (row.source or {})


# ---------------------------------------------------------------------------
# 2. eligible_use_tags — sentinel-guarded checkbox group on the Source drawer
# ---------------------------------------------------------------------------


async def test_eligible_use_tags_persist_on_module(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    session.add(module)
    await session.commit()
    module_id = module.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/capital-modules/{module_id}",
        data={
            **_debt_put_payload(),
            "eligible_use_tags_section": "1",
            "eligible_use_tags": ["hard", "soft"],
        },
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(CapitalModule, module_id)
    assert row is not None
    assert sorted(row.eligible_use_tags or []) == ["hard", "soft"]


async def test_eligible_use_tags_cleared_when_all_unchecked(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, eligible_use_tags=["hard"])
    session.add(module)
    await session.commit()
    module_id = module.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/capital-modules/{module_id}",
        data=_debt_put_payload(eligible_use_tags_section="1"),
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(CapitalModule, module_id)
    assert row is not None
    assert list(row.eligible_use_tags or []) == []


async def test_eligible_use_tags_untouched_without_sentinel(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, eligible_use_tags=["hard"])
    session.add(module)
    await session.commit()
    module_id = module.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/capital-modules/{module_id}",
        data=_debt_put_payload(),  # no sentinel → legacy form; tags preserved
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(CapitalModule, module_id)
    assert row is not None
    assert list(row.eligible_use_tags or []) == ["hard"]


# ---------------------------------------------------------------------------
# 3. eligible_module_ids — use-line picker + debt-save regression guard
# ---------------------------------------------------------------------------


def _use_line(project_id, **kw):
    return UseLine(
        id=uuid4(),
        project_id=project_id,
        label=kw.pop("label", "Site Work"),
        phase=kw.pop("phase", "construction"),
        amount=kw.pop("amount", Decimal("180000")),
        cost_category=kw.pop("cost_category", "hard"),
        timing_type="first_day",
        **kw,
    )


def _use_line_put_payload(**overrides) -> dict:
    base = {
        "label": "Site Work",
        "amount": "180000",
        "cost_category": "hard",
        "timing_type": "first_day",
        "is_deferred": "false",
        "milestone_key": "",
        "milestone_key_to": "",
    }
    base.update(overrides)
    return base


async def test_use_line_eligible_module_ids_persist(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, project, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    use = _use_line(project.id)
    session.add_all([module, use])
    await session.commit()
    module_id, use_id = module.id, use.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/use-lines/{use_id}",
        data={
            **_use_line_put_payload(),
            "eligible_module_ids_section": "1",
            "eligible_module_ids": [str(module_id)],
        },
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(UseLine, use_id)
    assert row is not None
    assert [str(x) for x in (row.eligible_module_ids or [])] == [str(module_id)]


async def test_use_line_eligible_module_ids_cleared_when_unchecked(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, project, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    session.add(module)
    await session.flush()
    use = _use_line(project.id, eligible_module_ids=[module.id])
    session.add(use)
    await session.commit()
    use_id = use.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/use-lines/{use_id}",
        data=_use_line_put_payload(eligible_module_ids_section="1"),
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(UseLine, use_id)
    assert row is not None
    assert list(row.eligible_module_ids or []) == []


async def test_use_line_eligible_module_ids_untouched_without_sentinel(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, project, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    session.add(module)
    await session.flush()
    use = _use_line(project.id, eligible_module_ids=[module.id])
    session.add(use)
    await session.commit()
    module_id, use_id = module.id, use.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/use-lines/{use_id}",
        data=_use_line_put_payload(),  # no sentinel → whitelist preserved
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(UseLine, use_id)
    assert row is not None
    assert [str(x) for x in (row.eligible_module_ids or [])] == [str(module_id)]


async def test_use_line_eligible_module_ids_filters_foreign_ids(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Hand-crafted POST with a module UUID from another scenario is dropped."""
    user, deal_model, project, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    use = _use_line(project.id)
    session.add_all([module, use])
    await session.commit()
    module_id, use_id = module.id, use.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/use-lines/{use_id}",
        data={
            **_use_line_put_payload(),
            "eligible_module_ids_section": "1",
            # second entry is foreign / unknown — must be dropped
            "eligible_module_ids": [str(module_id), str(uuid4())],
        },
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(UseLine, use_id)
    assert row is not None
    assert [str(x) for x in (row.eligible_module_ids or [])] == [str(module_id)]


async def test_debt_module_save_preserves_use_side_whitelist(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Regression: the grant bidirectional sync must not run for debt saves.

    Before the guard, any debt-module save posted no ``eligible_use_ids``
    and the removal pass silently stripped that module from every Use's
    ``eligible_module_ids`` — clobbering whitelists set on the Use form.
    """
    user, deal_model, project, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id)
    session.add(module)
    await session.flush()
    use = _use_line(project.id, eligible_module_ids=[module.id])
    session.add(use)
    await session.commit()
    module_id, use_id = module.id, use.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/capital-modules/{module_id}",
        data=_debt_put_payload(),  # debt form: no eligible_use_ids checklist
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(UseLine, use_id)
    assert row is not None
    assert [str(x) for x in (row.eligible_module_ids or [])] == [str(module_id)], (
        "Saving a debt Source must not strip it from use-side whitelists."
    )


async def test_grant_sync_still_removes_unticked_uses(
    client: AsyncClient, session: AsyncSession
) -> None:
    """The fixed-amount sync path is unchanged: unticking clears the backref."""
    user, deal_model, project, _ = await _seed_scenario(session)
    grant = CapitalModule(
        id=uuid4(),
        scenario_id=deal_model.id,
        label="OR-MEP",
        vehicle_type="grant",
        stack_position=3,
        source={"maximum": 250000.0},
        carry={},
        exit_terms={},
    )
    session.add(grant)
    await session.flush()
    use = _use_line(project.id, eligible_module_ids=[grant.id])
    session.add(use)
    await session.commit()
    grant_id, use_id = grant.id, use.id

    await _auth(client, user.id)
    resp = await client.put(
        f"/ui/forms/{deal_model.id}/capital-modules/{grant_id}",
        data={
            "label": "OR-MEP",
            "vehicle_type": "grant",
            "source_amount": "100000",
            "stack_position": "3",
            "ds_active_from_milestone": "",
            "ds_active_from_offset_days": "0",
            "ds_draw_every_n_months": "1",
        },
    )
    assert resp.status_code in (200, 204), resp.text

    session.expire_all()
    row = await session.get(UseLine, use_id)
    assert row is not None
    assert list(row.eligible_module_ids or []) == []


# ---------------------------------------------------------------------------
# 4. Form rendering — new controls actually appear in the drawer HTML
# ---------------------------------------------------------------------------


async def test_debt_edit_form_renders_dscr_min_and_tag_editor(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, source={"interest_rate_pct": 6.5, "dscr_min": 1.4})
    session.add(module)
    await session.commit()

    await _auth(client, user.id)
    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(module.id)},
    )
    assert resp.status_code == 200
    html = resp.text
    assert 'name="dscr_min"' in html
    assert "1.4" in html  # saved value round-trips into the input
    assert 'name="eligible_use_tags_section"' in html
    assert 'name="eligible_use_tags"' in html


async def test_debt_edit_form_renders_annual_fee_rows(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285: saved yearly fees come back in the drawer's fee rows,
    with the rate that counts them in the loan cost block."""
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, source={
        "interest_rate_pct": 6.5,
        "annual_fees": [
            {"label": "Credit enhancement fee", "rate_pct": 0.45, "basis": "outstanding",
             "counts_in_coverage": True},
            {"label": "Servicing fee", "rate_pct": 0.22, "basis": "original",
             "counts_in_coverage": False, "min_annual": 500.0, "max_annual": 10000.0},
            # FOLLOWUPS 316: a fee on all the bonds, and a flat yearly fee.
            {"label": "Issuer fee", "rate_pct": 0.05, "basis": "all_bonds",
             "counts_in_coverage": True, "min_annual": 5000.0},
            {"label": "Trustee fee", "rate_pct": 0.0, "basis": "outstanding",
             "counts_in_coverage": True, "min_annual": 4500.0},
        ],
        "loan_cost": {"all_in_tic_pct": 6.61, "all_in_with_fees_pct": 7.28,
                      "arbitrage_yield_pct": 6.5, "nic_pct": 6.5, "average_coupon_pct": 6.5,
                      "average_life_years": 20.1, "duration_years": 11.2},
    })
    plain = _debt_module(deal_model.id, label="Plain Loan")
    session.add_all([module, plain])
    await session.commit()

    await _auth(client, user.id)
    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(module.id)},
    )
    assert resp.status_code == 200
    html = resp.text
    assert "Yearly fees charged on the loan (4)" in html
    assert 'name="source_fee_label_0"' in html and 'value="Credit enhancement fee"' in html
    assert 'name="source_fee_rate_1"' in html and 'value="0.22"' in html
    assert 'name="source_fee_rate_4"' in html  # five rows offered
    # FOLLOWUPS 309: the yearly dollar floor and cap come back; none is blank.
    assert 'data-testid="fee-min-1" value="500"' in html
    assert 'data-testid="fee-max-1" value="10000"' in html
    assert 'data-testid="fee-min-0" value=""' in html
    assert 'value="all_bonds" selected' in html
    assert 'data-testid="fee-rate-3" value=""' in html and 'data-testid="fee-min-3" value="4500"' in html
    assert "All-in with yearly fees" in html and "7.280%" in html

    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(plain.id)},
    )
    assert resp.status_code == 200
    assert "Yearly fees charged on the loan</summary>" in resp.text
    assert "All-in with yearly fees" not in resp.text


async def test_debt_edit_form_renders_lender_noi_settings_and_bridge(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 slice 2: the lender's NOI settings and, after a compute,
    the bridge from the deal's NOI to the lender's."""
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, source={
        "interest_rate_pct": 6.5,
        "underwriting": {"vacancy_floor_pct": 5.0, "replacement_reserve_per_unit": 300.0},
        "underwriting_noi": {
            "pro_forma_noi": 600000.0, "underwritten_noi": 560000.0, "adjustment_annual": -40000.0,
            "rows": [{"label": "Vacancy raised to 5% of rent", "amount": -20000.0},
                     {"label": "Replacement reserve at $300 a unit", "amount": -20000.0}],
        },
    })
    plain = _debt_module(deal_model.id, label="Plain Loan")
    session.add_all([module, plain])
    await session.commit()

    await _auth(client, user.id)
    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(module.id)},
    )
    assert resp.status_code == 200
    html = resp.text
    assert "Lender's own NOI for sizing this loan (on)" in html
    assert 'name="source_uw_vacancy_floor_pct"' in html and 'value="5.0"' in html
    assert 'name="source_uw_noi_override_annual"' in html
    assert 'data-testid="underwriting-bridge"' in html
    assert "Vacancy raised to 5% of rent" in html and "$560,000" in html
    # Save-as-preset sits inside the loan form, whose own handler closes the
    # drawer after any successful request; the button must stop that, or the
    # drawer shuts before "Saved the preset" can be read.
    button = html[html.index('data-testid="save-preset-btn"'):]
    button = button[:button.index("</button>")]
    assert 'hx-on::after-request="event.stopPropagation()"' in button

    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(plain.id)},
    )
    assert resp.status_code == 200
    assert "Lender's own NOI for sizing this loan</summary>" in resp.text
    assert 'data-testid="underwriting-bridge"' not in resp.text


async def test_debt_edit_form_renders_sizing_tests_and_what_each_allowed(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 slice 3: how the lender tests the loan's size and, after
    a compute, what each test allowed and which one set the loan."""
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, source={
        "interest_rate_pct": 6.0,
        "sizing_tests": {"payment": "amortizing", "amort_years": 35, "rate_addon_pct": 0.25,
                         "appraised_value": 1000000.0, "value_cap": "purchase_price"},
        "sizing_summary": {
            "gap_fill": "3000000", "dscr": "1150000", "ltv": "630000", "binding": "ltv",
            "noi": "95000", "dscr_min": 1.25, "value": "900000", "value_basis": "purchase_price",
            "ltv_pct": 70.0, "test_payment": "amortizing", "test_rate_pct": 6.75,
            "test_amort_years": 35,
        },
    })
    plain = _debt_module(deal_model.id, label="Plain Loan")
    session.add_all([module, plain])
    await session.commit()

    await _auth(client, user.id)
    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(module.id)},
    )
    assert resp.status_code == 200
    html = resp.text
    assert "How the lender tests the loan's size (on)" in html
    assert '<option value="amortizing" selected>' in html
    assert 'name="source_st_amort_years"' in html and 'value="35"' in html
    assert 'name="source_st_appraised_value"' in html and 'value="1000000"' in html
    assert '<option value="purchase_price" selected>' in html
    assert 'data-testid="sizing-summary"' in html
    assert "Coverage at 1.25x of $95,000 NOI allows (tested at 6.75% over 35 years)" in html
    assert "Loan-to-value at 70% of $900,000 (the purchase price) allows — sets the loan" in html
    assert "$630,000" in html and "$1,150,000" in html

    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(plain.id)},
    )
    assert resp.status_code == 200
    assert "How the lender tests the loan's size</summary>" in resp.text
    assert 'data-testid="sizing-summary"' not in resp.text


async def test_debt_edit_form_renders_the_refinance_check_and_its_answer(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285: the refinance check's settings and, after a compute,
    whether the balance refinances when the lender's commitment ends."""
    user, deal_model, _, _ = await _seed_scenario(session)
    result = {
        "year": 10, "balance": "9000000", "noi": "1000000", "added_tax": "185000",
        "noi_tested": "815000", "rate_pct": 7.0, "amort_years": 30, "dscr_min": 1.25,
        "allowed_dscr": "8166800", "allowed_ltv": None, "value": None, "ltv_pct": None,
        "cap_rate_pct": None, "allowed": "8166800", "shortfall": "833200", "passes": False,
        "binding": "dscr", "covers_up_to_rate_pct": 5.91, "noi_from": "last_projected_year",
    }
    short = _debt_module(deal_model.id, source={
        "interest_rate_pct": 6.0,
        "refi_test": {"at_year": 10, "rate_pct": 7.0, "added_tax_annual": 185000.0},
        "refi_test_result": result,
    })
    fine = _debt_module(deal_model.id, label="Fine Loan", source={
        "interest_rate_pct": 6.0, "refi_test": {"at_year": 10, "rate_pct": 7.0},
        "refi_test_result": {**result, "added_tax": "0", "allowed_dscr": "10020000",
                             "allowed": "10020000", "shortfall": "0", "passes": True,
                             "covers_up_to_rate_pct": 8.1, "noi_from": "year_after"},
    })
    plain = _debt_module(deal_model.id, label="Plain Loan")
    ticked = {"at_year": 10, "rate_pct": 7.0, "replace": True, "cost_pct": 1.0}
    replaced = _debt_module(deal_model.id, label="Replaced Loan", source={
        "interest_rate_pct": 6.0, "refi_test": ticked,
        "refi_test_result": {**result, "replaced": {
            "loan_month": 120, "new_loan": "8166800", "paid_down": "833200", "cost": "81668",
            "rate_pct": 7.0, "amort_years": 30}},
    })
    late = _debt_module(deal_model.id, label="Late Loan", source={
        "interest_rate_pct": 6.0, "refi_test": ticked, "refi_test_result": result,
    })
    session.add_all([short, fine, plain, replaced, late])
    await session.commit()
    ids = {"short": str(short.id), "fine": str(fine.id), "plain": str(plain.id),
           "replaced": str(replaced.id), "late": str(late.id)}

    await _auth(client, user.id)

    async def drawer(key: str) -> str:
        resp = await client.get(
            f"/ui/models/{deal_model.id}/line-form",
            params={"type": "capital_modules", "id": ids[key]},
        )
        assert resp.status_code == 200
        return resp.text

    html = await drawer("short")
    assert "Can it be refinanced when the lender&#39;s commitment ends? (on)" in html \
        or "Can it be refinanced when the lender's commitment ends? (on)" in html
    assert 'name="source_rt_at_year"' in html and 'name="source_rt_added_tax_annual"' in html
    assert 'data-testid="refi-test-result"' in html
    assert "Still owed at the end of loan year 10" in html and "$9,000,000" in html
    assert "Less property tax added" in html and "$-185,000" in html
    assert "1.25x at 7% over 30 years" in html and "$8,166,800" in html
    assert "It does not refinance: short by" in html and "$833,200" in html
    assert "any rate up to 5.91%" in html
    assert "its last year of NOI was used" in html

    assert 'name="source_rt_replace"' in html and 'name="source_rt_cost_pct"' in html
    assert 'data-testid="rt-replace" checked' not in html
    assert 'data-testid="refi-replaced"' not in html and 'data-testid="refi-not-replaced"' not in html

    html = await drawer("fine")
    assert "It refinances, with this much to spare" in html and "$1,020,000" in html
    assert "Less property tax added" not in html and "last year of NOI" not in html

    html = await drawer("plain")
    assert 'data-testid="refi-test-row"' in html
    assert 'data-testid="refi-test-result"' not in html

    # Ticked to replace the loan on that date: the drawer says what the cash
    # flow did, or that the date fell at or after the sale.
    html = await drawer("replaced")
    assert 'data-testid="rt-replace" checked' in html
    assert 'data-testid="refi-replaced"' in html
    assert "replaced after loan year 10 by a new loan of $8,166,800 at 7% over 30 years" in html
    assert "$833,200 paid down in cash that month" in html
    assert "$81,668 for the cost of the new loan" in html
    html = await drawer("late")
    assert 'data-testid="refi-not-replaced"' in html and 'data-testid="refi-replaced"' not in html


async def test_debt_edit_form_renders_the_limits_across_all_the_loans(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 slice 6: the whole-stack limits, the loan's two marks
    and, after a compute, the table of loans with each check's verdict."""
    user, deal_model, _, _ = await _seed_scenario(session)
    result = {
        "noi": "1000000", "value": "15000000", "value_basis": "appraised",
        "group_amount": "10000000", "group_dscr": "1.4706", "taxable_amount": "1000000",
        "taxable_share_pct": 10.0, "scheduled_amount": "12000000",
        "scheduled_payment": "800000", "combined_dscr": "1.2500",
        "leftover_cash_amount": "3000000", "all_debt_amount": "15000000",
        "rows": [
            {"label": "Senior", "role": "tested", "amount": "9000000", "share_pct": 60.0,
             "rate_pct": 4.0, "annual_payment": "600000", "tax_status": "tax_exempt"},
            {"label": "Taxable piece", "role": "group", "amount": "1000000", "share_pct": 6.67,
             "rate_pct": 6.5, "annual_payment": "80000", "tax_status": "taxable"},
            {"label": "Hard second", "role": "scheduled", "amount": "2000000",
             "share_pct": 13.33, "rate_pct": 5.0, "annual_payment": "120000",
             "tax_status": None},
            {"label": "Soft third", "role": "leftover_cash", "amount": "3000000",
             "share_pct": 20.0, "rate_pct": 3.0, "annual_payment": None, "tax_status": None},
        ],
        "group_ltv_pct": 66.67, "combined_ltv_pct": 80.0, "all_debt_ltv_pct": 100.0,
        "taxable_share_max_pct": 25.0, "taxable_ok": True,
        "combined_dscr_min": 1.3, "dscr_ok": False,
        "combined_ltv_max_pct": None, "ltv_ok": None, "passes": False,
    }
    tested = _debt_module(deal_model.id, source={
        "interest_rate_pct": 4.0, "tax_status": "tax_exempt", "financing_group": "Agency",
        "stack_tests": {"taxable_share_max_pct": 25.0, "combined_dscr_min": 1.3},
        "stack_test_result": result,
    })
    plain = _debt_module(deal_model.id, label="Plain Loan")
    session.add_all([tested, plain])
    await session.commit()
    ids = {"tested": str(tested.id), "plain": str(plain.id)}

    await _auth(client, user.id)

    async def drawer(key: str) -> str:
        resp = await client.get(
            f"/ui/models/{deal_model.id}/line-form",
            params={"type": "capital_modules", "id": ids[key]},
        )
        assert resp.status_code == 200
        return resp.text

    html = await drawer("tested")
    assert "Limits across all the loans together (on)" in html
    assert 'name="source_sk_taxable_share_max_pct"' in html and 'value="25.0"' in html
    assert 'name="source_financing_group"' in html and 'value="Agency"' in html
    assert '<option value="tax_exempt" selected>' in html
    assert 'data-testid="stack-test-result"' in html
    assert "Taxable piece (taxable)" in html and "same financing" in html
    assert "paid from leftover cash" in html and "$15,000,000" in html
    assert "10.00% against 25%" in html and "within the limit" in html
    assert "1.25x against 1.30x" in html and "below the floor" in html
    # No loan-to-value limit set: the figure is shown, with no verdict.
    assert "80.0%" in html and "the appraisal" in html
    assert ">over the limit</span>" not in html
    assert "All debt over the value, loans paid from leftover cash included" in html

    html = await drawer("plain")
    assert 'data-testid="stack-tests-row"' in html
    assert "Limits across all the loans together</summary>" in html
    assert 'data-testid="stack-test-result"' not in html


async def test_the_tax_warnings_show_in_the_drawer_and_on_the_sources_table(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 slice 10: the two typed facts save and re-open; after a
    compute the drawer lists each tax check and the Sources table flags the
    loan that carries a warning."""
    from app.models.capital import CapitalModuleProject

    user, deal_model, project, _ = await _seed_scenario(session)
    result = {
        "tax_exempt_proceeds": "10000000", "other_money": "50000", "warnings": 2, "passes": False,
        "checks": [
            {"key": "issuance_costs", "label": "Costs of issuance paid from tax-exempt bonds",
             "amount": "450000", "pct": 4.5, "max_pct": 2.0, "allowed": "200000", "over": "250000",
             "ok": False, "note": "$250,000 is over the 2% the tax-exempt bonds may pay."},
            {"key": "good_use", "label": "Tax-exempt bond money not used for the charity's own purpose",
             "amount": "450000", "pct": 4.5, "max_pct": 5.0, "ok": True,
             "note": "Costs of issuance: within the 5% allowed."},
            {"key": "residential_rental",
             "label": "Existing rental housing is set aside for low-income residents",
             "ok": False, "note": "Not shown for: The Alcoves."},
            {"key": "earnings", "label": "Earnings on bond money held", "pct": 3.0, "max_pct": None,
             "ok": None, "note": "The bonds' yield is not worked out for this deal."},
        ],
        "properties": [
            {"property": "The Alcoves", "ok": False, "basis": None, "note": "the deal shows none."},
            {"property": "The Tower", "ok": True, "basis": "substantial_rehabilitation",
             "note": "The work on it costs more than the property did."},
        ],
    }
    flagged = _debt_module(deal_model.id, label="Senior bonds", source={
        "interest_rate_pct": 4.0, "tax_status": "tax_exempt", "tax_check_result": result})
    clean = _debt_module(deal_model.id, label="Second bonds", stack_position=2, source={
        "interest_rate_pct": 4.0, "tax_status": "tax_exempt",
        "tax_check_result": {**result, "warnings": 0, "passes": True}})
    session.add_all([flagged, clean])
    session.add_all([CapitalModuleProject(capital_module_id=m.id, project_id=project.id,
                                          amount=5000000, auto_size=False) for m in (flagged, clean)])
    await session.commit()
    flagged_id, model_id = flagged.id, deal_model.id
    await _auth(client, user.id)

    async def drawer() -> str:
        resp = await client.get(f"/ui/models/{model_id}/line-form",
                                params={"type": "capital_modules", "id": str(flagged_id)})
        assert resp.status_code == 200
        return resp.text

    html = await drawer()
    assert 'data-testid="tax-facts"' in html and 'name="source_tx_private_use_amount"' in html
    assert 'data-testid="tax-check-result"' in html
    assert "Tax rules for the tax-exempt bonds (2 warnings)" in html
    for key in ("issuance_costs", "good_use", "residential_rental", "earnings"):
        assert f'data-testid="tax-check-{key}"' in html
    assert "4.50% against 2%" in html and "4.50% against 5%" in html
    assert ">warning</span>" in html and ">meets it</span>" in html and ">cannot be checked</span>" in html
    assert "The Alcoves" in html and "The Tower" in html
    assert "$10,000,000 of tax-exempt bonds and $50,000 of other money" in html

    # The Sources table: a pill on the loan with warnings, none on the clean one.
    panel = (await client.get(f"/ui/panel/{model_id}?module=sources_uses")).text
    assert panel.count('data-testid="tax-warning-tag"') >= 1
    assert "2 tax warnings</span>" in panel and "0 tax warning" not in panel

    # The typed facts save, re-open, and survive a save from a drawer without the section.
    resp = await client.put(
        f"/ui/forms/{model_id}/capital-modules/{flagged_id}",
        data=_debt_put_payload(label="Senior bonds", payments_section="1", source_tax_status="tax_exempt",
                               source_tx_private_use_amount="250000", source_tx_set_aside="40_60"),
    )
    assert resp.status_code in (200, 204), resp.text
    session.expire_all()
    src = dict((await session.get(CapitalModule, flagged_id)).source)
    assert src["tax_checks"] == {"private_use_amount": 250000.0, "set_aside": "40_60"}
    assert src["tax_check_result"]["warnings"] == 2          # kept until the next compute
    html = await drawer()
    assert 'value="250000"' in html and '<option value="40_60" selected>' in html
    resp = await client.put(f"/ui/forms/{model_id}/capital-modules/{flagged_id}",
                            data=_debt_put_payload(label="Senior bonds"))
    assert resp.status_code in (200, 204), resp.text
    session.expire_all()
    assert (await session.get(CapitalModule, flagged_id)).source["tax_checks"] == {
        "private_use_amount": 250000.0, "set_aside": "40_60"}
    # Blanked in the section: gone.
    resp = await client.put(
        f"/ui/forms/{model_id}/capital-modules/{flagged_id}",
        data=_debt_put_payload(label="Senior bonds", payments_section="1", source_tax_status="tax_exempt"),
    )
    assert resp.status_code in (200, 204), resp.text
    session.expire_all()
    assert "tax_checks" not in (await session.get(CapitalModule, flagged_id)).source


async def test_debt_drawer_sets_a_variable_rate_and_shows_what_the_cap_protects(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 slice 10: an index, what is added to it and a rate cap
    save and re-open; the loan's rate becomes the index plus the spread on
    save; after a compute the drawer states the capped rate and its cost."""
    user, deal_model, _project, _ = await _seed_scenario(session)
    result = {
        "index_pct": 3.25, "spread_pct": 0.1, "pay_rate_pct": 3.35, "at_the_cap": False,
        "cap_strike_pct": 4.5, "cap_term_years": 5, "max_rate_pct": 4.6,
        "extra_interest_at_cap": "125000", "cap_cost": "150000", "escrow_annual": "37500",
        "test_rate_pct": 5.95, "max_rate_with_fees_pct": 5.2, "test_covers_cap": True,
        "rates_by_year": [3.35, 3.6, 4.6], "highest_rate_pct": 4.6, "highest_year": 3,
    }
    shown = _debt_module(deal_model.id, label="Variable bonds", source={
        "interest_rate_pct": 3.35, "variable_rate": {"index_pct": 3.25, "spread_pct": 0.1,
                                                     "cap_strike_pct": 4.5,
                                                     "index_later_years": [3.5, 6.0]},
        "variable_rate_result": result})
    plain = _debt_module(deal_model.id, label="Fixed loan", stack_position=2)
    session.add_all([shown, plain])
    await session.commit()
    shown_id, plain_id, model_id = shown.id, plain.id, deal_model.id
    await _auth(client, user.id)

    async def drawer(module_id) -> str:
        resp = await client.get(f"/ui/models/{model_id}/line-form",
                                params={"type": "capital_modules", "id": str(module_id)})
        assert resp.status_code == 200
        return resp.text

    html = await drawer(shown_id)
    assert "Variable rate with a rate cap (on)" in html
    assert 'data-testid="vr-index_pct" value="3.25"' in html
    assert 'data-testid="variable-rate-result"' in html
    assert "3.35%" in html and "index 3.25% + 0.10%" in html and "4.60%" in html
    assert "$125,000" in html and "$150,000" in html and "$37,500" in html
    assert "covers the capped rate with its fees (5.20%)" in html
    assert 'data-testid="vr-index_later_years" value="3.5, 6.0"' in html
    assert 'data-testid="vr-rates-by-year"' in html
    assert "3.35%, 3.60%, 4.60%" in html and "highest 4.60% in year 3" in html

    html = await drawer(plain_id)
    assert 'data-testid="variable-rate-row"' in html
    assert "Variable rate with a rate cap</summary>" in html
    assert 'data-testid="variable-rate-result"' not in html

    async def save(**fields) -> CapitalModule:
        resp = await client.put(f"/ui/forms/{model_id}/capital-modules/{plain_id}",
                                data=_debt_put_payload(label="Fixed loan", stack_position="2", **fields))
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return await session.get(CapitalModule, plain_id)

    # Typed: stored as read, and the loan's rate is the index plus the spread at once.
    row = await save(payments_section="1", source_vr_index_pct="4", source_vr_index_label="SIFMA",
                     source_vr_spread_pct="0.5", source_vr_cap_strike_pct="5",
                     source_vr_cap_term_years="5", source_vr_cap_cost_pct="1.5",
                     source_vr_cap_escrow_pct="125", source_vr_index_later_years="4.5, 5")
    assert row.source["variable_rate"] == {
        "index_pct": 4.0, "index_later_years": [4.5, 5.0],
        "index_label": "SIFMA", "spread_pct": 0.5, "cap_strike_pct": 5.0,
        "cap_term_years": 5, "cap_cost_pct": 1.5, "cap_escrow_pct": 125.0}
    assert row.source["interest_rate_pct"] == 4.5
    rates = [p.get("io_rate_pct") or p.get("rate_pct")
             for p in (row.carry.get("phases") or row.carry.get("schedule") or [])]
    assert all(r in (None, 4.5) for r in rates), row.carry
    html = await drawer(plain_id)
    assert 'data-testid="vr-cap_strike_pct" value="5.0"' in html and 'value="SIFMA"' in html

    # A save from a drawer without the section keeps it; a blank index removes it.
    row = await save()
    assert row.source["variable_rate"]["index_pct"] == 4.0 and row.source["interest_rate_pct"] == 4.5
    row = await save(payments_section="1")
    assert "variable_rate" not in row.source and row.source["interest_rate_pct"] == 6.5


async def test_debt_edit_form_renders_junior_bond_terms(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 slice 5: the junior bond terms on a leftover-cash loan
    and, after a compute, what the fee behind it was paid."""
    user, deal_model, _, _ = await _seed_scenario(session)
    junior = _debt_module(deal_model.id, label="Junior Class A", source={
        "interest_rate_pct": 7.5,
        "leftover_cash": {
            "share_pct": 75, "share_of": "pool", "pays": "interest",
            "fee_after": {"label": "Administrator fee", "annual_amount": 55000.0,
                          "growth_pct": 3.0, "cumulative": True, "revenue_pct": 1.0},
        },
        "leftover_cash_fee_paid": {"label": "Administrator fee", "total": "111650",
                                   "by_year": ["55000", "56650"]},
    })
    note = _debt_module(deal_model.id, label="Seller Note", source={
        "interest_rate_pct": 5.0, "leftover_cash": {"share_pct": 50},
    })
    plain = _debt_module(deal_model.id, label="Plain Loan")
    session.add_all([junior, note, plain])
    await session.commit()
    ids = {"junior": str(junior.id), "note": str(note.id), "plain": str(plain.id)}

    await _auth(client, user.id)

    async def drawer(key: str) -> str:
        resp = await client.get(
            f"/ui/models/{deal_model.id}/line-form",
            params={"type": "capital_modules", "id": ids[key]},
        )
        assert resp.status_code == 200
        return resp.text

    html = await drawer("junior")
    assert "Junior bond terms (on)" in html
    assert '<option value="pool" selected>' in html
    box = html[html.index('data-testid="lc-interest-only"'):]
    assert "checked" in box[:box.index(">")]
    box = html[html.index('data-testid="lc-lapses"'):]
    assert "checked" not in box[:box.index(">")]
    assert 'name="source_leftover_fee_label"' in html and 'value="Administrator fee"' in html
    assert 'name="source_leftover_fee_amount"' in html and 'value="55000"' in html
    box = html[html.index('data-testid="lc-fee-revenue-pct"'):]
    assert 'value="1.0"' in box[:box.index(">")]  # FOLLOWUPS 309
    box = html[html.index('data-testid="lc-fee-cumulative"'):]
    assert "checked" in box[:box.index(">")]
    paid = html[html.index('data-testid="lc-fee-paid"'):]
    paid = paid[:paid.index("</div>")]
    assert "Administrator fee paid $111,650 in all" in paid
    assert "by year: $55,000, $56,650" in paid

    # A plain seller note: the section is there, closed, with nothing set.
    html = await drawer("note")
    assert "Junior bond terms</summary>" in html and '<option value="pool" selected>' not in html
    assert 'data-testid="lc-fee-paid"' not in html

    # A loan on a schedule: the junior terms are in the form but hidden.
    html = await drawer("plain")
    row = html[html.index('data-testid="junior-terms-row"'):]
    assert 'style="display:none"' in row[:row.index(">")]


async def test_use_line_edit_form_renders_source_whitelist_picker(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, project, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, label="Senior Loan")
    session.add(module)
    await session.flush()
    use = _use_line(project.id, eligible_module_ids=[module.id])
    session.add(use)
    await session.commit()

    await _auth(client, user.id)
    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "use_lines", "id": str(use.id)},
    )
    assert resp.status_code == 200
    html = resp.text
    assert 'name="eligible_module_ids_section"' in html
    assert f'value="{module.id}"' in html
    assert "Senior Loan" in html
    # Saved whitelist pre-ticks the checkbox
    assert "checked" in html


# ---------------------------------------------------------------------------
# 5. Source Vehicle settings — eligible_use_tags parse/persist
# ---------------------------------------------------------------------------


async def _seed_user(session: AsyncSession):
    from tests.conftest import seed_org
    org, user = await seed_org(session)
    await session.commit()
    return org, user


async def test_vehicle_create_persists_eligible_use_tags(
    client: AsyncClient, session: AsyncSession
) -> None:
    from app.models.source_vehicle import SourceVehicle

    org, user = await _seed_user(session)
    await _auth(client, user.id)
    resp = await client.post(
        "/settings/vehicles",
        data={
            "scope": "org",
            "label": "Tagged Construction Loan",
            "vehicle_type": "debt",
            "eligible_use_tags_section": "1",
            "eligible_use_tags": ["hard"],
        },
        follow_redirects=False,
    )
    assert resp.status_code in (200, 303), resp.text

    session.expire_all()
    vehicle = (
        await session.execute(
            select(SourceVehicle).where(SourceVehicle.label == "Tagged Construction Loan")
        )
    ).scalar_one()
    assert list(vehicle.eligible_use_tags or []) == ["hard"]


async def test_vehicle_create_drops_unknown_tags(
    client: AsyncClient, session: AsyncSession
) -> None:
    from app.models.source_vehicle import SourceVehicle

    org, user = await _seed_user(session)
    await _auth(client, user.id)
    resp = await client.post(
        "/settings/vehicles",
        data={
            "scope": "org",
            "label": "Bogus Tag Vehicle",
            "vehicle_type": "debt",
            "eligible_use_tags_section": "1",
            "eligible_use_tags": ["hard", "not_a_category"],
        },
        follow_redirects=False,
    )
    assert resp.status_code in (200, 303), resp.text

    session.expire_all()
    vehicle = (
        await session.execute(
            select(SourceVehicle).where(SourceVehicle.label == "Bogus Tag Vehicle")
        )
    ).scalar_one()
    assert list(vehicle.eligible_use_tags or []) == ["hard"]


async def test_vehicle_update_rewrites_and_clears_tags(
    client: AsyncClient, session: AsyncSession
) -> None:
    from app.models.source_vehicle import SourceVehicle

    org, user = await _seed_user(session)
    vehicle = SourceVehicle(
        scope="org",
        owner_id=org.id,
        label="Retag Me",
        vehicle_type="debt",
        eligible_use_tags=["hard"],
        created_by=user.id,
        updated_by=user.id,
    )
    session.add(vehicle)
    await session.commit()
    vehicle_id = vehicle.id

    await _auth(client, user.id)
    # Rewrite hard → soft
    resp = await client.post(
        f"/settings/vehicles/{vehicle_id}",
        data={
            "label": "Retag Me",
            "vehicle_type": "debt",
            "eligible_use_tags_section": "1",
            "eligible_use_tags": ["soft"],
        },
        follow_redirects=False,
    )
    assert resp.status_code in (200, 303), resp.text
    session.expire_all()
    row = await session.get(SourceVehicle, vehicle_id)
    assert list(row.eligible_use_tags or []) == ["soft"]

    # All unchecked (sentinel still present) → cleared to permissive
    resp = await client.post(
        f"/settings/vehicles/{vehicle_id}",
        data={
            "label": "Retag Me",
            "vehicle_type": "debt",
            "eligible_use_tags_section": "1",
        },
        follow_redirects=False,
    )
    assert resp.status_code in (200, 303), resp.text
    session.expire_all()
    row = await session.get(SourceVehicle, vehicle_id)
    assert list(row.eligible_use_tags or []) == []


async def test_vehicle_update_without_sentinel_preserves_tags(
    client: AsyncClient, session: AsyncSession
) -> None:
    from app.models.source_vehicle import SourceVehicle

    org, user = await _seed_user(session)
    vehicle = SourceVehicle(
        scope="org",
        owner_id=org.id,
        label="Sticky Tags",
        vehicle_type="debt",
        eligible_use_tags=["acquisition"],
        created_by=user.id,
        updated_by=user.id,
    )
    session.add(vehicle)
    await session.commit()
    vehicle_id = vehicle.id

    await _auth(client, user.id)
    resp = await client.post(
        f"/settings/vehicles/{vehicle_id}",
        data={"label": "Sticky Tags", "vehicle_type": "debt"},
        follow_redirects=False,
    )
    assert resp.status_code in (200, 303), resp.text
    session.expire_all()
    row = await session.get(SourceVehicle, vehicle_id)
    assert list(row.eligible_use_tags or []) == ["acquisition"]


async def test_vehicle_edit_form_renders_tag_editor(
    client: AsyncClient, session: AsyncSession
) -> None:
    from app.models.source_vehicle import SourceVehicle

    org, user = await _seed_user(session)
    vehicle = SourceVehicle(
        scope="org",
        owner_id=org.id,
        label="Render Check",
        vehicle_type="debt",
        eligible_use_tags=["hard"],
        created_by=user.id,
        updated_by=user.id,
    )
    session.add(vehicle)
    await session.commit()

    await _auth(client, user.id)
    resp = await client.get(f"/settings/vehicles/{vehicle.id}/form")
    assert resp.status_code == 200
    html = resp.text
    assert 'name="eligible_use_tags_section"' in html
    assert 'name="eligible_use_tags"' in html
    assert 'value="hard"' in html


async def test_debt_drawer_sets_how_the_amount_is_set_and_keeps_the_placeholder_mark(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285: a loan's amount can be sized by the app, typed, or a
    percent of the purchase price; a placeholder mark stays until confirmed;
    a save that leaves the amount alone moves nothing."""
    from app.models.capital import CapitalModuleProject

    user, deal_model, project, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, label="Mezzanine", source={
        "interest_rate_pct": 7.5, "amount": "400000.25", "stands_in_for": "permanent_debt",
        "placeholder_note": "Rate from the precedent.",
    })
    session.add(module)
    session.add(CapitalModuleProject(
        capital_module_id=module.id, project_id=project.id, amount=400000.25, auto_size=False))
    await session.commit()
    module_id, project_id, model_id = module.id, project.id, deal_model.id
    await _auth(client, user.id)

    async def junction():
        session.expire_all()
        return (await session.execute(select(CapitalModuleProject).where(
            CapitalModuleProject.capital_module_id == module_id,
            CapitalModuleProject.project_id == project_id))).scalar_one()

    async def save(**fields) -> dict:
        resp = await client.put(
            f"/ui/forms/{model_id}/capital-modules/{module_id}",
            data=_debt_put_payload(label="Mezzanine", payments_section="1", **fields),
        )
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return dict((await session.get(CapitalModule, module_id)).source)

    html = (await client.get(f"/ui/models/{model_id}/line-form",
                             params={"type": "capital_modules", "id": str(module_id)})).text
    assert 'data-testid="placeholder-note"' in html and "Rate from the precedent." in html
    assert 'data-testid="amount-mode-row"' in html
    assert '<option value="fixed" selected>' in html and 'value="400000.25"' in html
    assert 'name="source_amount_mode_was" value="fixed"' in html

    # Saved as it opened: amount, mark and the template link all stay.
    src = await save(source_amount_mode="fixed", source_amount_mode_was="fixed",
                     source_set_amount="400000.25", source_set_amount_was="400000.25",
                     source_placeholder_note="Rate from the precedent.")
    assert src["amount"] == "400000.25" and src["placeholder_note"] == "Rate from the precedent."
    assert src["stands_in_for"] == "permanent_debt"
    assert float((await junction()).amount) == 400000.25

    # A new typed amount reaches the engine's per-project row.
    src = await save(source_amount_mode="fixed", source_amount_mode_was="fixed",
                     source_set_amount="450,000", source_set_amount_was="400000.25",
                     source_placeholder_note="Rate from the precedent.")
    assert src["amount"] == 450000.0 and src.get("auto_size") is False
    row = await junction()
    assert float(row.amount) == 450000.0 and row.auto_size is False

    # A percent of the purchase price: the engine sets the amount.
    src = await save(source_amount_mode="pct_price", source_share_of_purchase_pct="16.5",
                     source_placeholder_note="Rate from the precedent.")
    assert src["amount_pct_of_price"] == 16.5 and "amount" not in src
    html = (await client.get(f"/ui/models/{model_id}/line-form",
                             params={"type": "capital_modules", "id": str(module_id)})).text
    assert '<option value="pct_price" selected>' in html and 'value="16.5"' in html

    # Sized by the app, and the lender has confirmed: the mark goes.
    src = await save(source_amount_mode="auto", source_placeholder_note="Rate from the precedent.",
                     source_placeholder_confirmed="1")
    assert src.get("auto_size") is True and "amount_pct_of_price" not in src
    assert "placeholder_note" not in src and src["stands_in_for"] == "permanent_debt"
    assert (await junction()).auto_size is True
    html = (await client.get(f"/ui/models/{model_id}/line-form",
                             params={"type": "capital_modules", "id": str(module_id)})).text
    assert 'data-testid="placeholder-note"' not in html
    assert '<option value="auto" selected>' in html


async def test_debt_drawer_marks_a_loan_and_a_fee_as_the_sponsors(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285: two ticks feed the sponsor earnings table - the loan is
    held by the sponsor's side, and the fee behind it is the sponsor's."""
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, label="Series C", source={
        "interest_rate_pct": 8.0, "leftover_cash": {"share_pct": 75, "share_of": "pool"},
    })
    session.add(module)
    await session.commit()
    module_id, model_id = module.id, deal_model.id
    await _auth(client, user.id)

    async def drawer() -> str:
        return (await client.get(f"/ui/models/{model_id}/line-form",
                                 params={"type": "capital_modules", "id": str(module_id)})).text

    async def save(**fields) -> dict:
        resp = await client.put(
            f"/ui/forms/{model_id}/capital-modules/{module_id}",
            data=_debt_put_payload(
                label="Series C", payments_section="1", source_payment_type="leftover_cash",
                source_leftover_share_pct="75", source_leftover_share_of="pool",
                source_leftover_fee_label="Administrator fee",
                source_leftover_fee_amount="55000", **fields),
        )
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return dict((await session.get(CapitalModule, module_id)).source)

    html = await drawer()
    assert 'data-testid="held-by-sponsor"' in html and 'data-testid="lc-fee-to-sponsor"' in html
    assert 'data-testid="held-by-sponsor"\n               checked' not in html

    assert 'data-testid="reserve-returned"' in html
    src = await save(source_held_by_sponsor="1", source_leftover_fee_to_sponsor="1",
                     source_reserve_returned_at_payoff="1")
    assert src["held_by_sponsor"] is True
    assert src["reserve_returned_at_payoff"] is True
    assert src["leftover_cash"]["fee_after"]["to_sponsor"] is True
    assert src["leftover_cash"]["share_of"] == "pool"
    html = await drawer()
    assert 'data-testid="held-by-sponsor"\n               checked' in html
    assert 'data-testid="lc-fee-to-sponsor"\n                 checked' in html

    # Unticked on a later save: both marks go.
    src = await save()
    assert "held_by_sponsor" not in src and "reserve_returned_at_payoff" not in src
    assert "to_sponsor" not in src["leftover_cash"]["fee_after"]


async def test_debt_drawer_sets_a_loans_own_reserve_fund(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 290: months of the loan's payments, or a set amount, held
    for this loan alone. Saved, shown again, kept by a save from a form that
    does not carry it, and cleared by blanking both boxes."""
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, label="Series B", source={"interest_rate_pct": 6.0})
    session.add(module)
    await session.commit()
    module_id, model_id = module.id, deal_model.id
    await _auth(client, user.id)

    async def drawer() -> str:
        return (await client.get(f"/ui/models/{model_id}/line-form",
                                 params={"type": "capital_modules", "id": str(module_id)})).text

    async def save(**fields) -> dict:
        resp = await client.put(
            f"/ui/forms/{model_id}/capital-modules/{module_id}",
            data=_debt_put_payload(label="Series B", **fields),
        )
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return dict((await session.get(CapitalModule, module_id)).source)

    html = await drawer()
    assert 'data-testid="reserve-fund-row"' in html and "A reserve fund held for this loan (on)" not in html

    src = await save(payments_section="1", source_rf_months="6")
    assert src["reserve_fund"] == {"months": 6.0}
    html = await drawer()
    assert "A reserve fund held for this loan (on)" in html
    assert 'data-testid="rf-months" value="6.0"' in html

    # A save from a form without the section leaves it alone.
    assert (await save())["reserve_fund"] == {"months": 6.0}

    # A set amount, typed with a comma; months out of range are dropped.
    src = await save(payments_section="1", source_rf_months="99", source_rf_amount="428,625")
    assert src["reserve_fund"] == {"amount": 428625.0}
    assert 'data-testid="rf-amount" value="428625"' in await drawer()

    # The fund can pay the loan's interest instead of being held; off until ticked.
    assert 'data-testid="rf-pays-interest"' in await drawer()
    src = await save(payments_section="1", source_rf_months="12", source_rf_pays_interest="1")
    assert src["reserve_fund"] == {"months": 12.0, "pays_interest": True}
    html = await drawer()
    assert html.split('data-testid="rf-pays-interest"')[1].split(">")[0].strip().endswith("checked")
    assert (await save(payments_section="1", source_rf_months="12"))["reserve_fund"] == {"months": 12.0}

    # Both boxes blank: no fund.
    assert "reserve_fund" not in await save(payments_section="1", source_rf_months="", source_rf_amount="")


async def test_debt_drawer_sets_a_tax_escrow_until_the_exemption(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 (Steph 12-19): property tax held with the loan until the
    tax exemption is granted: months of the yearly tax (a percent of the
    price, or the lender's figure), or a set amount, and when it comes back.
    Saved, shown again, kept by a save from a form that does not carry it,
    and cleared by blanking the months and the amount."""
    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, label="Series A", source={"interest_rate_pct": 6.0})
    session.add(module)
    await session.commit()
    module_id, model_id = module.id, deal_model.id
    await _auth(client, user.id)

    async def drawer() -> str:
        return (await client.get(f"/ui/models/{model_id}/line-form",
                                 params={"type": "capital_modules", "id": str(module_id)})).text

    async def save(**fields) -> dict:
        resp = await client.put(
            f"/ui/forms/{model_id}/capital-modules/{module_id}",
            data=_debt_put_payload(label="Series A", **fields),
        )
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return dict((await session.get(CapitalModule, module_id)).source)

    html = await drawer()
    assert 'data-testid="tax-escrow-row"' in html and "A tax escrow until the tax exemption is granted (on)" not in html

    src = await save(payments_section="1", source_te_months="6", source_te_tax_rate_pct="1.1%",
                     source_te_released_month="12")
    assert src["tax_escrow"] == {"months": 6.0, "tax_rate_pct": 1.1, "released_month": 12}
    html = await drawer()
    assert "A tax escrow until the tax exemption is granted (on)" in html
    assert 'data-testid="te-months" value="6.0"' in html
    assert 'data-testid="te-tax-rate" value="1.1"' in html
    assert 'data-testid="te-released-month" value="12"' in html

    # A save from a form without the section leaves it alone.
    assert (await save())["tax_escrow"] == {"months": 6.0, "tax_rate_pct": 1.1, "released_month": 12}

    # A set amount, typed with a dollar sign and a comma; a part month is dropped.
    src = await save(payments_section="1", source_te_amount="$49,517", source_te_released_month="2.5")
    assert src["tax_escrow"] == {"amount": 49517.0}
    assert 'data-testid="te-amount" value="49517"' in await drawer()

    # A rate alone holds nothing: no escrow.
    assert "tax_escrow" not in await save(payments_section="1", source_te_tax_rate_pct="1.0")

    # FOLLOWUPS 304: the box saying the exemption reaches back to closing
    # (no property tax while held), with or without an escrow to hold.
    src = await save(payments_section="1", source_te_months="6", source_te_no_tax="1")
    assert src["tax_escrow"] == {"months": 6.0, "no_tax": True}
    assert 'data-testid="te-no-tax" checked' in await drawer()
    assert (await save(payments_section="1", source_te_no_tax="1"))["tax_escrow"] == {"no_tax": True}
    # Steph 12-20: the share of the tax the exemption covers (Crenshaw 71.2%).
    src = await save(payments_section="1", source_te_no_tax="1", source_te_exempt_share_pct="71.2")
    assert src["tax_escrow"] == {"no_tax": True, "exempt_share_pct": 71.2}
    assert 'data-testid="te-exempt-share" value="71.2"' in await drawer()
    assert "tax_escrow" not in await save(payments_section="1")


async def test_debt_edit_form_shows_a_shared_loan_by_property(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 area 11: one loan over several properties lists each
    property's share and says the result tables are for all of them."""
    user, deal_model, _, _ = await _seed_scenario(session)
    sizing = {"gap_fill": "9000000", "dscr": "4143000", "ltv": "4800000", "binding": "by_property",
              "noi": "380000", "dscr_min": 1.25, "value": "7400000", "value_basis": "cap_rate",
              "ltv_pct": 65.0, "test_payment": "as_paid"}
    module = _debt_module(deal_model.id, source={
        "interest_rate_pct": 6.0, "amount": "4143000", "sizing_tests": {"value_cap": "all_costs"},
        "sizing_summary": sizing,
        "underwriting": {"vacancy_floor_pct": 7.0},
        "underwriting_noi": {"pro_forma_noi": 250000.0, "underwritten_noi": 240000.0,
                             "adjustment_annual": -10000.0, "rows": []},
        "issue_summary": {
            "properties": [
                {"project_id": "a", "name": "Alder Court", "amount": "1381000", "share_pct": 33.33,
                 "binding": "dscr", "noi": "127000", "value": "2460000", "value_basis": "cap_rate"},
                {"project_id": "b", "name": "Birch Place", "amount": "2762000", "share_pct": 66.67,
                 "binding": "ltv", "noi": "253000", "value": "4940000", "value_basis": "cap_rate"},
            ],
            "amount": "4143000", "noi": "380000", "value": "7400000",
            "underwriting_noi": {"pro_forma_noi": 395000.0, "underwritten_noi": 380000.0,
                                 "rows": [{"label": "Vacancy raised to 7% of rent", "amount": -15000.0}]},
        },
    })
    plain = _debt_module(deal_model.id, label="Plain Loan", source={
        "interest_rate_pct": 6.0, "sizing_tests": {"value_cap": "all_costs"},
        "sizing_summary": {**sizing, "binding": "dscr"},
    })
    session.add_all([module, plain])
    await session.commit()

    await _auth(client, user.id)
    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(module.id)},
    )
    assert resp.status_code == 200
    html = resp.text
    table = html[html.index('data-testid="issue-by-property"'):]
    table = table[:table.index("</table>")]
    assert table.count('data-testid="issue-property-row"') == 2
    assert "Alder Court" in table and "$1,381,000" in table and "33.3" in table and "Coverage" in table
    assert "Birch Place" in table and "$2,762,000" in table and "Loan-to-value" in table
    assert "All properties" in table and "$4,143,000" in table and "$7,400,000" in table
    assert "One loan over 2 properties" in html
    # No single test "sets the loan" for the issue; the lender's NOI is the issue's.
    assert "sets the loan" not in html
    assert "added up over the properties" in html
    assert "$380,000" in html and "Vacancy raised to 7% of rent" in html
    assert "all properties together" in html

    resp = await client.get(
        f"/ui/models/{deal_model.id}/line-form",
        params={"type": "capital_modules", "id": str(plain.id)},
    )
    assert resp.status_code == 200
    assert 'data-testid="issue-by-property"' not in resp.text
    assert "sets the loan" in resp.text


async def test_debt_edit_form_renders_the_conversion_and_its_answer(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285 area 10: when the loan converts, the permanent lender's
    test, and each yearly fee's own start or end."""
    user, deal_model, _, _ = await _seed_scenario(session)
    result = {
        "loan_month": 24, "balance": "4000000", "noi": "300000", "payment_annual": "280000",
        "coverage": 1.07, "dscr_min": 1.25, "allowed_dscr": "3428571", "allowed_ltv": None,
        "value": None, "ltv_pct": None, "cap_rate_pct": None, "allowed": "3428571",
        "shortfall": "571429", "passes": False, "binding": "dscr", "noi_from": "year_after",
    }
    settings = {"at": "operation_stabilized", "dscr_min": 1.25, "pay_down": True}
    fees = [{"label": "Letter of credit", "rate_pct": 1.5, "applies": "until_conversion"}]
    paid = _debt_module(deal_model.id, source={
        "interest_rate_pct": 6.0, "annual_fees": fees, "conversion": settings,
        "conversion_result": {**result, "paid_down": "571429"},
    })
    late = _debt_module(deal_model.id, label="Late Loan", source={
        "interest_rate_pct": 6.0, "conversion": {"after_months": 200, "pay_down": True},
        "conversion_result": result,
    })
    fine = _debt_module(deal_model.id, label="Fine Loan", source={
        "interest_rate_pct": 6.0, "conversion": {"at": "operation_lease_up"},
        "conversion_result": {**result, "allowed_dscr": "4571429", "allowed": "4571429",
                              "shortfall": "0", "passes": True, "noi_from": "last_projected_year"},
    })
    plain = _debt_module(deal_model.id, label="Plain Loan")
    session.add_all([paid, late, fine, plain])
    await session.commit()
    ids = {"paid": str(paid.id), "late": str(late.id), "fine": str(fine.id), "plain": str(plain.id)}

    await _auth(client, user.id)

    async def drawer(key: str) -> str:
        resp = await client.get(
            f"/ui/models/{deal_model.id}/line-form",
            params={"type": "capital_modules", "id": ids[key]},
        )
        assert resp.status_code == 200
        return resp.text

    html = await drawer("paid")
    assert "Does this loan convert part-way (construction backing to permanent)? (on)" in html
    assert '<option value="operation_stabilized" selected>' in html
    assert 'data-testid="cv-pay_down" checked' in html
    assert '<option value="until_conversion" selected>Until it converts</option>' in html
    assert 'data-testid="conversion-result"' in html
    assert "Owed when it converts (loan month 25)" in html and "$4,000,000" in html
    assert "(coverage 1.07x)" in html and "Loan that coverage allows (at 1.25x)" in html
    assert "It is too large to convert in full: short by" in html and "$571,429" in html
    assert 'data-testid="conversion-paid-down"' in html
    assert "the loan runs on at $3,428,571" in html

    html = await drawer("late")
    assert '<option value="months" selected>' in html and 'data-testid="cv-after_months" value="200"' in html
    assert 'data-testid="conversion-not-paid-down"' in html
    assert 'data-testid="conversion-paid-down"' not in html

    html = await drawer("fine")
    assert '<option value="operation_lease_up" selected>' in html
    assert "It converts in full, with this much to spare" in html and "$571,429" in html
    assert "its last year of NOI was used" in html
    assert 'data-testid="cv-pay_down" checked' not in html

    html = await drawer("plain")
    assert 'data-testid="conversion-row"' in html and 'name="source_fee_applies_0"' in html
    assert 'data-testid="conversion-result"' not in html
    assert "Does this loan convert part-way (construction backing to permanent)?</summary>" in html


async def test_debt_drawer_sets_a_loan_to_pass_on_what_one_property_does_not_need(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 285: on a deal of several properties a set-amount loan can
    pass on what one property does not need (`source.pass_extra`). The
    choice names the property it starts from; a newly typed amount, or
    switching it off, puts the whole amount back on that property."""
    from app.models.capital import CapitalModuleProject

    user, deal_model, first, _ = await _seed_scenario(session)
    first.name = "Alder Court"
    module = _debt_module(deal_model.id, label="Seller note", source={
        "interest_rate_pct": 7.0, "amount": "400000"})
    session.add(module)
    session.add(CapitalModuleProject(
        capital_module_id=module.id, project_id=first.id, amount=400000, auto_size=False))
    await session.commit()
    module_id, model_id, first_id, opp_id = module.id, deal_model.id, first.id, first.opportunity_id
    await _auth(client, user.id)

    async def drawer() -> str:
        resp = await client.get(f"/ui/models/{model_id}/line-form",
                                params={"type": "capital_modules", "id": str(module_id)})
        assert resp.status_code == 200
        return resp.text

    async def save(**fields) -> dict:
        resp = await client.put(
            f"/ui/forms/{model_id}/capital-modules/{module_id}",
            data=_debt_put_payload(label="Seller note", **fields),
        )
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return dict((await session.get(CapitalModule, module_id)).source)

    async def parts() -> dict:
        session.expire_all()
        return {r.project_id: float(r.amount) for r in (await session.execute(select(CapitalModuleProject).where(
            CapitalModuleProject.capital_module_id == module_id))).scalars()}

    async def split(here: int, there: int) -> None:
        for r in (await session.execute(select(CapitalModuleProject).where(
                CapitalModuleProject.capital_module_id == module_id))).scalars():
            r.amount = here if r.project_id == first_id else there
        await session.commit()

    as_opened = dict(payments_section="1", source_amount_mode="fixed", source_amount_mode_was="fixed",
                     source_set_amount="400000", source_set_amount_was="400000")

    # One property: there is nowhere to pass anything, so the choice is not offered.
    assert 'data-testid="pass-extra-row"' not in await drawer()

    second = Project(id=uuid4(), scenario_id=model_id, opportunity_id=opp_id, name="Birch Place")
    session.add(second)
    await session.flush()
    session.add(CapitalModuleProject(
        capital_module_id=module_id, project_id=second.id, amount=0, auto_size=False))
    await session.commit()
    second_id = second.id

    html = await drawer()
    row = html[html.index('data-testid="pass-extra-row"'):]
    row = row[:row.index("</select>")]
    assert '<option value="" selected>Leave it where it is</option>' in row
    assert f'<option value="{first_id}" >Pass the rest to the other properties, Alder Court first</option>' in row
    assert f'<option value="{second_id}" >Pass the rest to the other properties, Birch Place first</option>' in row

    # A property of some other deal is not a choice: nothing is stored.
    assert "pass_extra" not in await save(**as_opened, source_pass_extra_from=str(uuid4()))
    assert "pass_extra" not in await save(**as_opened, source_pass_extra_from="not an id")

    # Chosen: stored, shown, and the split is left for the engine.
    src = await save(**as_opened, source_pass_extra_from=str(second_id))
    assert src["pass_extra"] == {"from": str(second_id)}
    assert await parts() == {first_id: 400000.0, second_id: 0.0}
    html = await drawer()
    assert f'<option value="{second_id}" selected>' in html
    assert '<option value="" selected>Leave it where it is</option>' not in html

    # A save from a form without this block keeps it.
    assert (await save())["pass_extra"] == {"from": str(second_id)}

    # A copied deal still names the original's property: the drawer shows
    # the one the engine starts from instead, the property holding the most.
    row = await session.get(CapitalModule, module_id)
    row.source = {**row.source, "pass_extra": {"from": str(uuid4())}}
    await session.commit()
    assert f'<option value="{first_id}" selected>' in await drawer()
    assert (await save(**as_opened, source_pass_extra_from=str(second_id)))["pass_extra"] == {
        "from": str(second_id)}

    # The engine has split the loan; a newly typed amount goes back on the
    # property it starts from, whole, for the next Calculate to split.
    await split(150000, 250000)
    src = await save(**{**as_opened, "source_set_amount": "500000"}, source_pass_extra_from=str(second_id))
    assert src["amount"] == 500000.0 and src["pass_extra"] == {"from": str(second_id)}
    assert await parts() == {first_id: 0.0, second_id: 500000.0}

    # Switched off: the whole amount is back on that property and stays there.
    await split(200000, 300000)
    src = await save(payments_section="1", source_amount_mode="fixed", source_amount_mode_was="fixed",
                     source_set_amount="500000", source_set_amount_was="500000", source_pass_extra_from="")
    assert "pass_extra" not in src
    assert await parts() == {first_id: 0.0, second_id: 500000.0}


async def test_rent_drawer_shows_occupancy_for_per_unit_and_flat_streams(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 274: Occupancy must not sit inside a row that only one amount type shows."""
    user, deal_model, _, _ = await _seed_scenario(session)
    model_id = deal_model.id
    await _auth(client, user.id)

    resp = await client.get(f"/ui/models/{model_id}/line-form",
                            params={"type": "income_streams"})
    assert resp.status_code == 200

    class _Ancestors(HTMLParser):
        """Ids of the divs that enclose each named input."""

        def __init__(self) -> None:
            super().__init__()
            self.stack: list[str] = []
            self.found: dict[str, list[str]] = {}

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "div":
                self.stack.append(a.get("id") or "")
            elif tag == "input" and a.get("name"):
                self.found[a["name"]] = list(self.stack)

        def handle_endtag(self, tag):
            if tag == "div" and self.stack:
                self.stack.pop()

    parsed = _Ancestors()
    parsed.feed(resp.text)
    assert "rev-perunit-row" in parsed.found["amount_per_unit_monthly"]
    assert "rev-flat-row" in parsed.found["amount_fixed_monthly"]
    assert not {"rev-flat-row", "rev-perunit-row"} & set(parsed.found["stabilized_occupancy_pct"])


async def test_debt_drawer_sets_the_junior_papers_rules(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 401: the junior papers' rules on a loan paid from leftover
    cash - a second and third fee behind it, a deposit ahead of it, a target
    paydown schedule, a current-pay rate, overdue interest at a spread,
    redemption from surplus, reserves held. Saved, shown again, read by the
    engine as entered, and cleared by blanking the boxes."""
    from app.engines.equity_flows import held_reserves, leftover_cash_terms

    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, label="Class A", source={
        "interest_rate_pct": 7.5, "leftover_cash": {"share_pct": 85, "share_of": "pool"},
    })
    session.add(module)
    await session.commit()
    module_id, model_id = module.id, deal_model.id
    await _auth(client, user.id)

    async def drawer() -> str:
        return (await client.get(f"/ui/models/{model_id}/line-form",
                                 params={"type": "capital_modules", "id": str(module_id)})).text

    async def save(**fields) -> dict:
        resp = await client.put(
            f"/ui/forms/{model_id}/capital-modules/{module_id}",
            data=_debt_put_payload(
                label="Class A", payments_section="1", source_payment_type="leftover_cash",
                source_leftover_share_pct="85", source_leftover_share_of="pool",
                source_leftover_interest_only="1", **fields),
        )
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return dict((await session.get(CapitalModule, module_id)).source)

    html = await drawer()
    assert 'data-testid="lc-rules"' in html and "More rules from the bond papers</summary>" in html

    src = await save(
        source_leftover_fee_label="Managing Member fee", source_leftover_fee_amount="55,296",
        source_leftover_fee_growth_pct="3", source_leftover_fee_cumulative="1",
        source_leftover_fee2_label="Incentive fee", source_leftover_fee2_revenue_pct="1",
        source_leftover_fee3_label="Asset manager fee", source_leftover_fee3_amount="$150,000",
        source_leftover_fee3_to_sponsor="1",
        source_leftover_deposit_label="Capital expense deposit",
        source_leftover_deposit_amount="28800", source_leftover_deposit_growth_pct="3",
        source_leftover_deposit_cumulative="1",
        source_leftover_target_balances="15,250,000 15190000\n15110000",
        source_leftover_target_every_months="6", source_leftover_target_first_month="12",
        source_leftover_current_rate_pct="7", source_leftover_overdue_spread_pct="2",
        source_leftover_surplus="1",
        source_leftover_reserves_amount="1770958.25", source_leftover_reserves_rate_pct="4.79",
        source_leftover_reserves_released="1",
    )
    lc = src["leftover_cash"]
    assert [f["label"] for f in lc["fee_after"]] == [
        "Managing Member fee", "Incentive fee", "Asset manager fee"]
    assert lc["fee_after"][2] == {"label": "Asset manager fee", "annual_amount": 150000.0,
                                  "to_sponsor": True}
    assert lc["deposit_before"] == {"label": "Capital expense deposit", "annual_amount": 28800.0,
                                    "growth_pct": 3.0, "cumulative": True}
    assert lc["target_balances"] == {"every_months": 6, "first_month": 12,
                                     "balances": [15250000.0, 15190000.0, 15110000.0]}
    assert (lc["current_rate_pct"], lc["overdue_spread_pct"], lc["redeemed_from_surplus"]) == (
        7.0, 2.0, True)
    assert lc["reserves"] == {"amount": 1770958.25, "earnings_rate_pct": 4.79,
                              "released_at_payoff": True}
    # The engine reads what was stored.
    terms = leftover_cash_terms(src)
    assert len(terms.fees) == 3 and terms.deposit is not None and terms.target is not None
    assert terms.current_rate is not None and terms.surplus is True
    assert held_reserves(src).released_at_payoff is True

    html = await drawer()
    assert "More rules from the bond papers (on)" in html
    assert 'name="source_leftover_fee3_label"' in html and 'value="Asset manager fee"' in html
    assert 'value="Capital expense deposit"' in html
    assert "15250000, 15190000, 15110000</textarea>" in html
    box = html[html.index('data-testid="lc-current-rate"'):]
    assert 'value="7.0"' in box[:box.index(">")]
    box = html[html.index('data-testid="lc-reserves-released"'):]
    assert "checked" in box[:box.index(">")]

    # Blank boxes on a later save: the rules go, the plain junior terms stay.
    src = await save()
    assert src["leftover_cash"] == {"share_pct": 85.0, "share_of": "pool", "pays": "interest"}


async def test_debt_drawer_sets_the_three_more_bond_rules(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 405b: under 'More rules from the bond papers', the fee
    paid from the owner's part, the fee growing each January 1 (for the
    first fee and the second and third), and the reserves' earnings counted
    in the senior coverage. Saved, shown again ticked, read by the engine,
    and cleared by unticking."""
    from app.engines.equity_flows import held_reserves, leftover_cash_terms

    user, deal_model, _, _ = await _seed_scenario(session)
    module = _debt_module(deal_model.id, label="Series B-1", source={
        "interest_rate_pct": 7.5, "leftover_cash": {"share_pct": 75, "share_of": "pool"},
    })
    session.add(module)
    await session.commit()
    module_id, model_id = module.id, deal_model.id
    await _auth(client, user.id)

    async def drawer() -> str:
        return (await client.get(f"/ui/models/{model_id}/line-form",
                                 params={"type": "capital_modules", "id": str(module_id)})).text

    fees = dict(
        source_leftover_fee_label="Asset manager fee", source_leftover_fee_amount="75000",
        source_leftover_fee_growth_pct="3", source_leftover_fee_cumulative="1",
        source_leftover_fee2_label="Administrator fee", source_leftover_fee2_amount="55000",
        source_leftover_fee2_growth_pct="3",
        source_leftover_reserves_amount="764087.22", source_leftover_reserves_rate_pct="3.77",
    )

    async def save(**fields) -> dict:
        resp = await client.put(
            f"/ui/forms/{model_id}/capital-modules/{module_id}",
            data=_debt_put_payload(
                label="Series B-1", payments_section="1", source_payment_type="leftover_cash",
                source_leftover_share_pct="75", source_leftover_share_of="pool",
                source_leftover_interest_only="1", **fees, **fields),
        )
        assert resp.status_code in (200, 204), resp.text
        session.expire_all()
        return dict((await session.get(CapitalModule, module_id)).source)

    html = await drawer()
    for testid in ("lc-fee-owner-share", "lc-fee-calendar-steps", "lc-fee2-owner-share",
                   "lc-reserves-in-coverage"):
        assert f'data-testid="{testid}"' in html, testid

    # Fees and reserves alone: none of the three rules is stored.
    src = await save()
    lc = src["leftover_cash"]
    assert "from_owner_share" not in lc["fee_after"][0] and "steps_on" not in lc["fee_after"][1]
    assert "counts_in_senior_coverage" not in lc["reserves"]
    assert "More rules from the bond papers (on)" in await drawer()   # the second fee and reserves

    src = await save(source_leftover_fee_owner_share="1", source_leftover_fee2_calendar_steps="1",
                     source_leftover_reserves_in_coverage="1")
    lc = src["leftover_cash"]
    assert lc["fee_after"][0]["from_owner_share"] is True and "steps_on" not in lc["fee_after"][0]
    assert lc["fee_after"][1]["steps_on"] == "calendar_year"
    assert "from_owner_share" not in lc["fee_after"][1]
    assert lc["reserves"] == {"amount": 764087.22, "earnings_rate_pct": 3.77,
                              "counts_in_senior_coverage": True}
    terms = leftover_cash_terms(src)
    assert terms.fees[0].from_owner_share and terms.fees[1].calendar_steps
    assert held_reserves(src).counts_in_coverage is True

    html = await drawer()
    for testid in ("lc-fee-owner-share", "lc-reserves-in-coverage"):
        box = html[html.index(f'data-testid="{testid}"'):]
        assert "checked" in box[:box.index(">")], testid
    box = html[html.index('data-testid="lc-fee-calendar-steps"'):]
    assert "checked" not in box[:box.index(">")]
    box = html[html.index('name="source_leftover_fee2_calendar_steps"'):]
    assert "checked" in box[:box.index(">")]

    # Unticked on a later save: the three rules go, the fees stay.
    src = await save()
    lc = src["leftover_cash"]
    assert [set(f) & {"from_owner_share", "steps_on"} for f in lc["fee_after"]] == [set(), set()]
    assert "counts_in_senior_coverage" not in lc["reserves"]
