"""Other income and vacancy from the OM into the deal (FOLLOWUPS 268, Steph 12-14).

- the review page lists RUBS / other income lines and says why a unit's rent
  is not the printed one
- ticked income lines reach the builder's import step as flat income rows
- the import step saves rent at the organization's Stabilized Occupancy and
  other income at 100%
"""

from __future__ import annotations

import json
import re
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.deal import IncomeStream
from app.models.email_ingest import EmailDealSuggestion
from app.models.project import Project
from app.models.settings import OrgSetting
from tests.api.test_email_om_review import TASK, _call, _seed
from tests.conftest import (
    seed_deal_model_with_financials,
    seed_opportunity,
    seed_org,
    set_client_auth,
)


async def _with_income(session):
    org, user, row = await _seed(session)
    rubs = '{"label": "RUBS", "amount": 33780.0, "type": "other"}'
    blank = ('{"name": "2/1.5", "count": 1, "sqft": 931.0, "rent": 1499.0, "basis": '
             '"no current rent printed: its market rent", "printed_rent": null, "market": 1499.0}')
    for path, value in (("om_income_1", rubs), ("om_unit_2", blank)):
        session.add(EmailDealSuggestion(
            inbound_email_id=row.id, field_path=path, suggested_value=value,
            source_type="om_reader", printed_value=value, source_state="boxed",
            source_task_id=TASK, source_page=3,
        ))
    await session.commit()
    return org, user, row


@pytest.mark.asyncio
async def test_review_page_lists_other_income_and_why_a_rent_was_set(session):
    _org, user, row = await _with_income(session)
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    body = resp.text
    assert 'id="om-income"' in body
    assert 'name="om_income_1__label" value="RUBS"' in body
    assert 'name="om_income_1__amount" value="$33,780"' in body
    assert 'name="om_income_1__on" value="1" checked' in body
    assert "no current rent printed: its market rent" in body
    assert 'name="om_unit_2__rent" value="$1,499"' in body


@pytest.mark.asyncio
async def test_ticked_income_lines_become_flat_income_rows(session):
    store: dict = {}
    _org, user, row = await _with_income(session)
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store, data={
        "field_property_name": "Brittany Place Apartments",
        "note_0": "keep", "note_1": "keep",
        "om_unit_1__on": "1", "om_unit_1__name": "2BR/1BA", "om_unit_1__count": "24",
        "om_unit_1__sqft": "890", "om_unit_1__rent": "1450",
        "om_income_1__on": "1", "om_income_1__label": "RUBS", "om_income_1__amount": "33,780",
        "om_income_1__type": "other",
        "task_id_0": TASK, "file_kind_0": "doc", "deal_name_0": "Brittany Place",
        "rev_pages_0": "3", "opex_pages_0": "3",
    })
    assert resp.status_code == 303, resp.text
    result = json.loads(store[f"proforma:{TASK}:om_result"])
    flat = [u for u in result["unit_types"] if u.get("mode") == "flat"]
    assert flat == [{"name": "RUBS", "count": 0, "avg_sqft": 0.0, "avg_monthly_rent": 2815.0,
                     "confidence": 1.0, "mode": "flat", "stream_type": "other"}]


class _FakeRedis:
    def __init__(self, store: dict, decode: bool):
        self._s, self._d = store, decode

    def get(self, key):
        v = self._s.get(key)
        if v is None:
            return None
        return v.decode() if self._d else v

    def set(self, key, value, ex=None):
        self._s[key] = value.encode() if isinstance(value, str) else value
        return True


@pytest.mark.asyncio
async def test_import_step_uses_the_orgs_stabilized_occupancy(
    client: AsyncClient, session: AsyncSession, monkeypatch
):
    import redis  # type: ignore

    store: dict = {}
    monkeypatch.setattr(redis, "from_url",
                        lambda _u, decode_responses=False, **_k: _FakeRedis(store, decode_responses))
    org, user = await seed_org(session)
    session.add(OrgSetting(org_id=org.id, field_key="stabilized_occupancy_pct", value="93"))
    opp = await seed_opportunity(session, org, user)
    scen, _i, _inc, _opx = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == scen.id))).scalar_one()
    await session.commit()
    model_id, project_id = scen.id, project.id
    set_client_auth(client, user.id)
    hx = {"hx-request": "true"}

    # The import step shows an OM income line as a flat row.
    tid = "t-om"
    store[f"proforma:{tid}:progress"] = json.dumps({"status": "done"}).encode()
    store[f"proforma:{tid}:result"] = json.dumps({
        "unit_types": [
            {"name": "2/1.5", "count": 24, "avg_sqft": 931, "avg_monthly_rent": 1540, "confidence": 1.0},
            {"name": "RUBS", "count": 0, "avg_sqft": 0, "avg_monthly_rent": 2815, "confidence": 1.0,
             "mode": "flat", "stream_type": "other"},
        ],
        "expense_lines": [], "warnings": [],
    }).encode()
    page = await client.get(f"/ui/models/{model_id}/proforma-status/{tid}", headers=hx)
    assert page.status_code == 200
    modes = re.findall(r'name="unit_type_mode\[\]" value="(\w+)"', page.text)
    assert modes[:2] == ["unit", "flat"]
    assert re.search(r'<option value="other" selected>Other</option>', page.text)

    resp = await client.post(f"/ui/models/{model_id}/proforma-confirm", data={
        "rent_type": "in_place",
        "unit_type_include[]": ["0", "1"],
        "unit_type_name[]": ["2/1.5", "RUBS"],
        "unit_type_count[]": ["24", "0"],
        "unit_type_sqft[]": ["931", "0"],
        "unit_type_rent[]": ["1540", "2815"],
        "unit_type_market_rent[]": ["", ""],
        "unit_type_mode[]": ["unit", "flat"],
        "unit_type_stream_type[]": ["commercial_rent", "other"],
    }, headers=hx)
    assert resp.status_code == 200, resp.text[:500]
    session.expire_all()
    streams = {s.label: s for s in (await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == project_id)
    )).scalars()}
    assert streams["2/1.5 Rent"].stabilized_occupancy_pct == Decimal("93")
    assert streams["RUBS"].stabilized_occupancy_pct == Decimal("100")
    assert streams["RUBS"].amount_fixed_monthly == Decimal("2815")
