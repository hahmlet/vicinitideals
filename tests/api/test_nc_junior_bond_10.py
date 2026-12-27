"""The new-construction bond template's junior bonds: 10% compounding (Steph 12-27).

The figure the fixed and variable templates' sponsor's junior bond took in
FOLLOWUPS 402 (five real closings). ``scripts/nc_junior_bond_10.py`` moves an
organization's saved copy of the template, and the deals built from it,
where the junior bonds still hold the template's untouched 7.5% simple.
"""

from __future__ import annotations

import copy
import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.capital import CapitalModule
from app.models.scenario_template import ScenarioTemplate
from scripts.nc_junior_bond_10 import (
    JUNIOR_LABEL,
    OLD_NOTE,
    TEMPLATE_FILE,
    is_old_junior,
    patch_template_json,
    run,
)
from scripts.seed_scenario_template import REPO, load_definition, upsert_template
from tests.api.test_bond_construction_template import _build
from tests.conftest import seed_org


def _definition() -> dict:
    return load_definition(REPO / "scripts" / "templates" / f"{TEMPLATE_FILE}.json")


def _old_source(source: dict) -> dict:
    """A junior bond source as the template made it before 12-27."""
    src = copy.deepcopy(source)
    src["interest_rate_pct"] = 7.5
    src["leftover_cash"].pop("compounds", None)
    src["placeholder_note"] = OLD_NOTE
    return src


def _old(template_json: dict) -> dict:
    tj = copy.deepcopy(template_json)
    for mod in tj["capital_modules"]:
        if mod["label"] == JUNIOR_LABEL:
            mod["source"] = _old_source(mod["source"])
    return tj


def _junior(template_json: dict) -> dict:
    return next(m for m in template_json["capital_modules"] if m["label"] == JUNIOR_LABEL)["source"]


def test_the_template_file_holds_10_pct_compounding() -> None:
    junior = _junior(_definition()["template_json"])
    assert junior["interest_rate_pct"] == 10
    assert junior["leftover_cash"] == {"share_pct": 75, "share_of": "pool", "compounds": True}
    assert "held_by_sponsor" not in junior
    note = junior["placeholder_note"]
    assert "placeholder" in note and "five real closings" in note and "10% a year" in note
    assert "Replace it with the real terms" in note
    # The rest of the terms are unchanged.
    assert junior["reserve_fund"] == {"months": 24, "pays_interest": True}


def test_the_patch_turns_the_old_template_into_the_new_one() -> None:
    new = _definition()["template_json"]
    old = _old(new)
    assert is_old_junior(JUNIOR_LABEL, _junior(old)) and not is_old_junior(JUNIOR_LABEL, _junior(new))
    patched, changes = patch_template_json(old)
    assert changes == ["Subordinate bonds: 7.5% -> 10%, unpaid interest compounding"]
    assert patched == new
    assert _junior(old)["interest_rate_pct"] == 7.5          # input not mutated
    assert patch_template_json(new)[1] == []                  # nothing left to move


@pytest.mark.parametrize("edit", ["rate", "share", "compounds", "note", "months", "sponsor", "label"])
def test_the_patch_leaves_a_junior_someone_changed(edit) -> None:
    old = _old(_definition()["template_json"])
    mod = next(m for m in old["capital_modules"] if m["label"] == JUNIOR_LABEL)
    src = mod["source"]
    if edit == "rate":
        src["interest_rate_pct"] = 8
    elif edit == "share":
        src["leftover_cash"]["share_pct"] = 50
    elif edit == "compounds":
        src["leftover_cash"]["rate_pct"] = 9
    elif edit == "note":
        src["placeholder_note"] = "Our own terms."
    elif edit == "months":
        src["reserve_fund"]["months"] = 18
    elif edit == "sponsor":
        src["held_by_sponsor"] = True
    else:
        mod["label"] = "Junior bonds"
    patched, changes = patch_template_json(old)
    assert changes == [] and patched == old


@pytest.mark.asyncio
async def test_a_new_construction_deal_starts_at_10_pct_and_the_one_shot_moves_old_ones(
    client: AsyncClient, session: AsyncSession,
) -> None:
    b = await _build(client, session)
    built = b["mods"][JUNIOR_LABEL]
    assert float(built.source["interest_rate_pct"]) == 10
    assert built.source["leftover_cash"]["compounds"] is True
    assert built.source["placeholder_note"] == _junior(_definition()["template_json"])["placeholder_note"]

    # A deal built before 12-27 (the junior bonds as the old template made
    # them), and one where someone typed their own rate.
    scenario_id = b["model_id"]
    stale_src = _old_source(built.source)
    assert is_old_junior(JUNIOR_LABEL, stale_src)
    built.source = stale_src
    edited = CapitalModule(
        id=uuid.uuid4(), scenario_id=scenario_id, label=JUNIOR_LABEL, vehicle_type="debt",
        stack_position=3, source={**stale_src, "interest_rate_pct": 8},
        carry=dict(built.carry or {}))
    session.add(edited)
    # Two organizations' saved copies: one still on the old figure, one current.
    other_org, _ = await seed_org(session)
    definition = _definition()
    stale_tpl, _ = await upsert_template(
        session, other_org.id, {**definition, "template_json": _old(definition["template_json"])})
    await session.commit()
    stale_id, edited_id, tpl_id = built.id, edited.id, stale_tpl.id
    edited_before = json.dumps(edited.source, sort_keys=True)

    listed = await run(session, apply=False)
    assert [r[0] for r in listed["templates"]] == [tpl_id]
    assert [r[0] for r in listed["modules"]] == [stale_id]
    session.expire_all()
    assert float((await session.get(CapitalModule, stale_id)).source["interest_rate_pct"]) == 7.5

    applied = await run(session, apply=True)
    assert [r[0] for r in applied["templates"]] == [tpl_id]
    assert [r[0] for r in applied["modules"]] == [stale_id]
    session.expire_all()
    moved = (await session.get(CapitalModule, stale_id)).source
    assert moved == {**stale_src, "interest_rate_pct": 10, "placeholder_note": _junior(
        definition["template_json"])["placeholder_note"],
        "leftover_cash": {**stale_src["leftover_cash"], "compounds": True}}
    assert json.dumps((await session.get(CapitalModule, edited_id)).source, sort_keys=True) == edited_before
    tpls = (await session.execute(select(ScenarioTemplate).where(
        ScenarioTemplate.name == definition["name"]))).scalars().all()
    assert len(tpls) == 2 and all(t.template_json == definition["template_json"] for t in tpls)
    assert await run(session, apply=False) == {"templates": [], "modules": []}
