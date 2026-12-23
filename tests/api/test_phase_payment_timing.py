"""Debt drawer: one control for how often a loan pays (FOLLOWUPS 250 leftover 2).

The Payments block ("Interest paid" / "Principal paid", carry.payments) is
the only payment-frequency control. The simple-carry phases' old "Payment
Frequency" selects (carry.phases[].payment_frequency) are gone from view;
nothing in the engine reads them, so their stored value rides along in a
hidden input and a save leaves it exactly as it was. A loan stored with a
non-monthly value is told that value never changed its numbers.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.capital import CapitalModule
from tests.api.test_ui_eligibility_editors import _auth, _debt_put_payload, _seed_scenario

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

_LEGACY_CARRY = {"phases": [
    {"name": "construction", "carry_type": "io_only", "payment_frequency": "quarterly"},
    {"name": "operation", "carry_type": "pi", "payment_frequency": "monthly",
     "amort_term_years": 30},
]}


async def _drawer(client, model_id, module_id) -> str:
    resp = await client.get(f"/ui/models/{model_id}/line-form",
                            params={"type": "capital_modules", "id": str(module_id)})
    assert resp.status_code == 200, resp.text
    return resp.text


async def test_one_payment_frequency_control_and_storage_kept(
    client: AsyncClient, session: AsyncSession
) -> None:
    user, deal_model, _project, _inputs = await _seed_scenario(session)
    module = CapitalModule(
        id=uuid4(), scenario_id=deal_model.id, label="Perm Loan", vehicle_type="debt",
        stack_position=1, source={"interest_rate_pct": 6.5}, carry=dict(_LEGACY_CARRY),
        exit_terms={},
    )
    session.add(module)
    await session.commit()
    model_id, module_id = deal_model.id, module.id
    await _auth(client, user.id)

    html = await _drawer(client, model_id, module_id)
    # The Payments block is the one visible frequency control.
    assert 'select class="form-select" name="payments_interest_every_months"' in html
    assert 'select class="form-select" name="payments_principal_every_months"' in html
    assert '<select class="form-select" name="construction_payment_frequency"' not in html
    assert '<select class="form-select" name="operation_payment_frequency"' not in html
    # Stored per-phase values ride along unchanged.
    assert 'type="hidden" name="construction_payment_frequency" value="quarterly"' in html
    assert 'type="hidden" name="operation_payment_frequency" value="monthly"' in html
    # The quarterly phase says it never changed the numbers; the monthly one is quiet.
    assert 'data-testid="construction_payment_frequency-legacy"' in html
    assert 'data-testid="operation_payment_frequency-legacy"' not in html

    # Saving what the drawer posts keeps the stored values as they were.
    resp = await client.put(
        f"/ui/forms/{model_id}/capital-modules/{module_id}",
        data=_debt_put_payload(construction_carry_type="io_only",
                               construction_payment_frequency="quarterly"),
    )
    assert resp.status_code in (200, 204), resp.text
    session.expire_all()
    row = await session.get(CapitalModule, module_id)
    freqs = {p["name"]: p.get("payment_frequency") for p in row.carry["phases"]}
    assert freqs == {"construction": "quarterly", "operation": "monthly"}
