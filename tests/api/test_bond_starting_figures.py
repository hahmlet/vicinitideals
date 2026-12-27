"""The bond templates start from five real closings' figures (FOLLOWUPS 402).

Steph 12-26 "Use the real figures": credit enhancement and servicing 0.93% a
year (0.67% before), the sponsor's junior bond 10% with unpaid interest
compounding (8% before), the taxable loan 5.75%, interest only seven years
then 30 years paying down (6.5% paying down from the start before). New deals
only: ``scripts/bond_starting_figures_402.py`` moves an organization's saved
copy of a ready-made template where it still holds the old placeholder.
"""

from __future__ import annotations

import copy
import json

import pytest
from sqlalchemy import select

from app.models.capital import CapitalModule
from app.models.scenario_template import ScenarioTemplate
from scripts.bond_starting_figures_402 import TEMPLATE_FILES, patch_template_json, run
from scripts.seed_scenario_template import REPO, load_definition, upsert_template
from tests.api.test_bond_template_build import _build
from tests.api.test_email_om_review import _seed

SENIOR = "Senior bonds (credit enhanced)"
TAXABLE = "Taxable loan (senior lender)"
SPONSOR = "Subordinate bonds (sponsor's affiliate)"


def _definition(name: str) -> dict:
    return load_definition(REPO / "scripts" / "templates" / f"{name}.json")


def _old(template_json: dict) -> dict:
    """The template as it was before 402: the old placeholders put back."""
    tj = copy.deepcopy(template_json)
    for mod in tj["capital_modules"]:
        src = mod.get("source") or {}
        for fee in src.get("annual_fees") or []:
            if fee["label"] == "Credit enhancement and servicing":
                fee["rate_pct"] = 0.67
        if src.get("held_by_sponsor"):
            src["interest_rate_pct"] = 8
            src["leftover_cash"].pop("compounds", None)
        if mod["label"] == TAXABLE:
            src["interest_rate_pct"] = 6.5
            mod["carry"]["schedule"] = [{
                "label": "Paying down", "carry_type": "pi", "duration": {"type": "remainder"},
                "rate_pct": 6.5, "amort_term_years": 30}]
    return tj


def _fee(src: dict) -> float:
    return next(f["rate_pct"] for f in src["annual_fees"]
                if f["label"] == "Credit enhancement and servicing")


@pytest.mark.parametrize("name", TEMPLATE_FILES)
def test_the_template_files_hold_the_five_closings_figures(name) -> None:
    mods = {m["label"]: m for m in _definition(name)["template_json"]["capital_modules"]}
    senior = next(m for label, m in mods.items() if label.startswith("Senior bonds"))
    assert _fee(senior["source"]) == 0.93
    assert "five real closings" in senior["source"]["placeholder_note"]
    if name == "agency_bond_new_construction":
        # No taxable loan; its junior bonds took the same 10% compounding on
        # 12-27 (scripts/nc_junior_bond_10.py, tests/api/test_nc_junior_bond_10.py).
        junior = mods["Subordinate bonds"]["source"]
        assert junior["interest_rate_pct"] == 10 and junior["leftover_cash"]["compounds"] is True
        assert "five real closings" in junior["placeholder_note"]
        return
    sponsor = mods[SPONSOR]["source"]
    assert sponsor["interest_rate_pct"] == 10 and sponsor["leftover_cash"]["compounds"] is True
    taxable = mods[TAXABLE]
    assert taxable["source"]["interest_rate_pct"] == 5.75
    io, pi = taxable["carry"]["schedule"]
    assert io["carry_type"] == "io_only" and io["duration"] == {"type": "months", "months": 84}
    assert pi["carry_type"] == "pi" and pi["amort_term_years"] == 30
    assert io["rate_pct"] == pi["rate_pct"] == 5.75
    # Still called placeholders: a lender's quote replaces them.
    for label in (SENIOR, TAXABLE, SPONSOR):
        if label in mods:
            assert "placeholder" in mods[label]["source"]["placeholder_note"]


@pytest.mark.parametrize("name", TEMPLATE_FILES)
def test_the_patch_turns_the_old_template_into_the_new_one(name) -> None:
    new = _definition(name)["template_json"]
    patched, changes = patch_template_json(_old(new))
    assert changes
    assert patched == new
    assert patch_template_json(new)[1] == []          # nothing left to move


def test_the_patch_leaves_a_figure_someone_changed() -> None:
    old = _old(_definition("agency_bond_deal")["template_json"])
    for mod in old["capital_modules"]:
        if mod["label"] == TAXABLE:
            mod["source"]["interest_rate_pct"] = 6.1
            mod["carry"]["schedule"][0]["rate_pct"] = 6.1
    patched, changes = patch_template_json(old)
    mods = {m["label"]: m for m in patched["capital_modules"]}
    assert mods[TAXABLE]["source"]["interest_rate_pct"] == 6.1
    assert len(mods[TAXABLE]["carry"]["schedule"]) == 1
    assert _fee(mods[SENIOR]["source"]) == 0.93 and mods[SPONSOR]["source"]["interest_rate_pct"] == 10
    assert not any(TAXABLE in line for line in changes)


@pytest.mark.asyncio
async def test_a_new_bond_deal_starts_from_the_five_closings_figures(session):
    _org, _user, project = await _build(session)
    mods = {m.label: m for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == project.scenario_id))).scalars()}
    assert float(_fee(mods[SENIOR].source)) == 0.93
    sponsor = mods[SPONSOR].source
    assert float(sponsor["interest_rate_pct"]) == 10 and sponsor["leftover_cash"]["compounds"] is True
    taxable = mods[TAXABLE]
    assert float(taxable.source["interest_rate_pct"]) == 5.75
    io, pi = taxable.carry["schedule"]
    assert io["carry_type"] == "io_only" and io["duration"]["months"] == 84
    assert pi["carry_type"] == "pi" and pi["amort_term_years"] == 30


@pytest.mark.asyncio
async def test_the_one_shot_moves_only_saved_templates_still_on_the_old_figures(session):
    org, _user, _row = await _seed(session)
    fixed = _definition("agency_bond_deal")
    stale, _ = await upsert_template(session, org.id, {**fixed, "template_json": _old(fixed["template_json"])})
    current, _ = await upsert_template(session, org.id, _definition("agency_bond_deal_variable"))
    own, _ = await upsert_template(session, org.id, {
        **fixed, "name": "My bond deal", "template_json": _old(fixed["template_json"])})
    await session.commit()
    stale_id, own_id, current_id, org_id = stale.id, own.id, current.id, org.id
    own_before = json.dumps(own.template_json, sort_keys=True)

    listed = await run(session, apply=False)
    assert [(row_id, len(changes)) for row_id, _name, changes in listed] == [(stale_id, 3)]
    session.expire_all()
    assert _fee((await session.get(ScenarioTemplate, stale_id)).template_json["capital_modules"][0]["source"]) == 0.67

    assert [row_id for row_id, _n, _c in await run(session, apply=True)] == [stale_id]
    session.expire_all()
    rows = {r.id: r for r in (await session.execute(
        select(ScenarioTemplate).where(ScenarioTemplate.org_id == org_id))).scalars()}
    assert rows[stale_id].template_json == fixed["template_json"]
    assert rows[current_id].template_json == _definition("agency_bond_deal_variable")["template_json"]
    assert json.dumps(rows[own_id].template_json, sort_keys=True) == own_before   # someone's own copy
    assert await run(session, apply=False) == []
