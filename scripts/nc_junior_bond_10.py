"""Move the new-construction bond template's junior bonds to 10% compounding (one-shot).

Steph 12-27: the new-construction template's junior (subordinate) bonds move
from 7.5% simple to 10% with unpaid interest compounding, the figure the fixed
and variable templates' sponsor's junior bond took in FOLLOWUPS 402 (five
real Freddie Mac bond closings: 10% compounding on four, 8% compounding on
one). A lender's quote still replaces it.

Two places hold the old figure, and both are changed only where it is still
the template's own, untouched:

- the organizations' saved copies of the new-construction template
  (``scenario_templates`` rows matched by name), as 402 did;
- the deals already built from it: their ``Subordinate bonds`` capital module,
  recognized by the template's exact figures (7.5%, 75% of the leftover cash,
  not compounding, two years of interest raised up front) and its note word
  for word. A deal where any of those was changed is left alone.

A changed deal's results move only when it is next calculated. Run without
``--apply`` to list what would change.

Run inside the api container:
  python scripts/nc_junior_bond_10.py            # list only
  python scripts/nc_junior_bond_10.py --apply    # write
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

TEMPLATE_FILE = "agency_bond_new_construction"
#: The name the seed script gives the new-construction template.
TEMPLATE_NAME = json.loads(
    (REPO / "scripts" / "templates" / f"{TEMPLATE_FILE}.json").read_text(encoding="utf-8"))["name"]

JUNIOR_LABEL = "Subordinate bonds"
OLD_RATE, NEW_RATE = Decimal("7.5"), 10
OLD_NOTE_HEAD = ("The rate, the 75% share of leftover cash and the 24 months of interest"
                 " raised up front are placeholders.")
NEW_NOTE_HEAD = ("The rate is a placeholder: 10% a year with unpaid interest compounding,"
                 " a starting figure from five real closings (10% compounding on four, 8%"
                 " compounding on one). Replace it with the real terms. The 75% share of"
                 " leftover cash and the 24 months of interest raised up front are"
                 " placeholders too.")
#: The rest of the note, the same before and after.
NOTE_TAIL = (" These bonds are issued in full at closing and charged interest from the"
             " first month; the interest raised with them pays it while the building goes"
             " up and leases (set the months to the deal's schedule). The amount is"
             " whatever the costs still need after the senior bonds.")
OLD_NOTE, NEW_NOTE = OLD_NOTE_HEAD + NOTE_TAIL, NEW_NOTE_HEAD + NOTE_TAIL
CHANGE_LINE = f"{JUNIOR_LABEL}: 7.5% -> 10%, unpaid interest compounding"


def _is(value: Any, old: Decimal) -> bool:
    try:
        return value is not None and Decimal(str(value)) == old
    except (InvalidOperation, ValueError):
        return False


def is_old_junior(label: Any, source: Any) -> bool:
    """The new-construction template's junior bonds exactly as the template
    made them before 12-27: label, rate, leftover-cash terms, reserve fund
    and note all untouched."""
    if label != JUNIOR_LABEL or not isinstance(source, dict) or source.get("held_by_sponsor"):
        return False
    lc, fund = source.get("leftover_cash"), source.get("reserve_fund")
    return (_is(source.get("interest_rate_pct"), OLD_RATE)
            and isinstance(lc, dict) and lc.get("rate_pct") in (None, "") and not lc.get("compounds")
            and _is(lc.get("share_pct"), Decimal("75")) and lc.get("share_of") == "pool"
            and isinstance(fund, dict) and _is(fund.get("months"), Decimal("24"))
            and fund.get("pays_interest") is True
            and source.get("placeholder_note") == OLD_NOTE)


def patch_source(source: dict) -> dict:
    """The junior bonds' source at 10% compounding, with the new note. Never
    mutates the input; call only where :func:`is_old_junior` holds."""
    src = copy.deepcopy(source)
    src["interest_rate_pct"] = NEW_RATE
    src["leftover_cash"]["compounds"] = True
    src["placeholder_note"] = NEW_NOTE
    return src


def patch_template_json(template_json: dict) -> tuple[dict, list[str]]:
    """The template with its junior bonds at 10% compounding where they still
    hold the old 7.5%, and a line per change. Never mutates the input."""
    tj = copy.deepcopy(template_json)
    changes: list[str] = []
    for mod in tj.get("capital_modules") or []:
        if isinstance(mod, dict) and is_old_junior(mod.get("label"), mod.get("source")):
            mod["source"] = patch_source(mod["source"])
            changes.append(CHANGE_LINE)
    return tj, changes


async def run(session, *, apply: bool) -> dict[str, list[tuple[Any, Any, str]]]:
    """Patch the saved new-construction templates and the deals built from them.

    Returns ``{"templates": [(row id, org id, name)], "modules": [(capital
    module id, scenario id, label)]}`` for each row that would change (or
    did, with ``apply``). Commits only with ``apply``."""
    from sqlalchemy import select

    from app.models.capital import CapitalModule
    from app.models.scenario_template import ScenarioTemplate

    out: dict[str, list[tuple[Any, Any, str]]] = {"templates": [], "modules": []}
    rows = (await session.execute(
        select(ScenarioTemplate).where(ScenarioTemplate.name == TEMPLATE_NAME)
        .order_by(ScenarioTemplate.org_id)
    )).scalars().all()
    for row in rows:
        new_json, changes = patch_template_json(row.template_json or {})
        if not changes:
            continue
        out["templates"].append((row.id, row.org_id, row.name))
        if apply:
            row.template_json = new_json

    mods = (await session.execute(
        select(CapitalModule).where(CapitalModule.label == JUNIOR_LABEL)
        .order_by(CapitalModule.scenario_id, CapitalModule.id)
    )).scalars().all()
    for mod in mods:
        if not is_old_junior(mod.label, mod.source):
            continue
        out["modules"].append((mod.id, mod.scenario_id, mod.label))
        if apply:
            mod.source = patch_source(mod.source)
    if apply:
        await session.commit()
    return out


async def _main(apply: bool) -> int:
    from app.db import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        out = await run(session, apply=apply)
    verb = "changed" if apply else "would change"
    print(f"{len(out['templates'])} template row(s) {verb}.")
    for row_id, org_id, name in out["templates"]:
        print(f"- {name} ({row_id}, org {org_id})")
        print(f"    {CHANGE_LINE}")
    print(f"{len(out['modules'])} deal capital module(s) {verb}.")
    for mod_id, scenario_id, label in out["modules"]:
        print(f"- {label} ({mod_id}, scenario {scenario_id})")
        print(f"    {CHANGE_LINE}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default: list only)")
    raise SystemExit(asyncio.run(_main(parser.parse_args().apply)))
