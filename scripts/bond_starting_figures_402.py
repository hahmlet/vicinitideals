"""Move the ready-made bond templates to the starting figures of five real closings (one-shot).

FOLLOWUPS 402, Steph 12-26 "Use the real figures". Five Freddie Mac bond
closings (4252 Crenshaw, Evergreen Heights, Elliot Baymeadows, Paddock Club &
Fairways, Clipper Cove) printed figures the templates' placeholders missed:

- credit enhancement and servicing: 0.83%, 0.93%, 0.94%, 0.94%, 0.99% a year
  -> 0.93% (their average), was 0.67%;
- the sponsor's junior bond: 10% with unpaid interest compounding on four,
  8% compounding on one -> 10% compounding, was 8% simple;
- the taxable loan beside the bonds: 5.44%-6.02%, seven to ten years interest
  only, then 30-35 years paying down -> 5.75%, interest only seven years, then
  30 years, was 6.5% paying down from the start.

A lender's quote still replaces every one of them (FOLLOWUPS 317).

Only the organizations' copies of the three ready-made templates
(``scripts/templates/*.json``, matched by name in ``scenario_templates``) are
changed, and in them only a figure that still holds the old placeholder: a
figure someone changed is left alone. Deals already built are not touched (a
deal copies the template when it is built). Run without ``--apply`` to list
what would change.

Run inside the api container:
  python scripts/bond_starting_figures_402.py            # list only
  python scripts/bond_starting_figures_402.py --apply    # write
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

TEMPLATE_FILES = ("agency_bond_deal", "agency_bond_deal_variable", "agency_bond_new_construction")
#: The names the seed script gives the three ready-made templates.
TEMPLATE_NAMES = tuple(
    json.loads((REPO / "scripts" / "templates" / f"{f}.json").read_text(encoding="utf-8"))["name"]
    for f in TEMPLATE_FILES
)

FEE_LABEL = "Credit enhancement and servicing"
OLD_FEE, NEW_FEE = Decimal("0.67"), 0.93
OLD_SPONSOR, NEW_SPONSOR = Decimal("8"), 10
TAXABLE_LABEL = "Taxable loan (senior lender)"
OLD_TAXABLE, NEW_TAXABLE = Decimal("6.5"), 5.75
TAXABLE_IO_MONTHS = 84
TAXABLE_AMORT_YEARS = 30

FEE_NOTE = (" The credit enhancement and servicing fee, 0.93% a year, is a starting figure:"
            " the average of five real closings (0.83% to 0.99%). A lender's quote replaces it.")
OLD_TAXABLE_NOTE = ("The share of the purchase price and the rate are placeholders from the"
                    " 4252 Crenshaw precedent. Replace them with the real terms.")
NEW_TAXABLE_NOTE = ("The share of the purchase price is a placeholder from the 4252 Crenshaw"
                    " precedent. The rate (5.75%) and the terms (interest only for seven years,"
                    " then paid down over 30) are placeholders too, starting figures from five"
                    " real closings (5.44% to 6.02%, seven to ten years interest only). Replace"
                    " them with the real terms.")
OLD_SPONSOR_NOTE = "The rate is a placeholder."
NEW_SPONSOR_NOTE = ("The rate is a placeholder: 10% a year with unpaid interest compounding,"
                    " a starting figure from five real closings (10% compounding on four, 8%"
                    " compounding on one). Replace it with the real terms.")


def _is(value: Any, old: Decimal) -> bool:
    try:
        return value is not None and Decimal(str(value)) == old
    except (InvalidOperation, ValueError):
        return False


def _old_taxable_carry(carry: Any) -> bool:
    """The taxable loan's placeholder carry: one paying-down phase at 6.5%."""
    sched = (carry or {}).get("schedule") if isinstance(carry, dict) else None
    if not isinstance(sched, list) or len(sched) != 1 or not isinstance(sched[0], dict):
        return False
    phase = sched[0]
    return (phase.get("carry_type") == "pi" and _is(phase.get("rate_pct"), OLD_TAXABLE)
            and (phase.get("duration") or {}).get("type") == "remainder")


def patch_template_json(template_json: dict) -> tuple[dict, list[str]]:
    """The template with the five closings' starting figures where it still
    holds the old placeholders, and a line per change. Never mutates the input."""
    tj = copy.deepcopy(template_json)
    changes: list[str] = []
    for mod in tj.get("capital_modules") or []:
        if not isinstance(mod, dict) or not isinstance(mod.get("source"), dict):
            continue
        label, src = mod.get("label") or "?", mod["source"]

        fee_moved = False
        for fee in src.get("annual_fees") or []:
            if isinstance(fee, dict) and fee.get("label") == FEE_LABEL and _is(fee.get("rate_pct"), OLD_FEE):
                fee["rate_pct"] = NEW_FEE
                fee_moved = True
                changes.append(f"{label}: {FEE_LABEL} 0.67% -> 0.93%")
        note = src.get("placeholder_note")
        if fee_moved and isinstance(note, str) and "five real closings" not in note:
            src["placeholder_note"] = note + FEE_NOTE

        lc = src.get("leftover_cash")
        if (src.get("held_by_sponsor") and _is(src.get("interest_rate_pct"), OLD_SPONSOR)
                and isinstance(lc, dict) and lc.get("rate_pct") in (None, "")
                and not lc.get("compounds")):
            src["interest_rate_pct"] = NEW_SPONSOR
            lc["compounds"] = True
            note = src.get("placeholder_note")
            if isinstance(note, str) and note.startswith(OLD_SPONSOR_NOTE):
                src["placeholder_note"] = NEW_SPONSOR_NOTE + note[len(OLD_SPONSOR_NOTE):]
            changes.append(f"{label}: 8% -> 10%, unpaid interest compounding")

        if (label == TAXABLE_LABEL and src.get("tax_status") == "taxable"
                and _is(src.get("interest_rate_pct"), OLD_TAXABLE) and _old_taxable_carry(mod.get("carry"))):
            src["interest_rate_pct"] = NEW_TAXABLE
            mod["carry"]["schedule"] = [
                {"label": "Interest only", "carry_type": "io_only",
                 "duration": {"type": "months", "months": TAXABLE_IO_MONTHS}, "rate_pct": NEW_TAXABLE},
                {"label": "Paying down", "carry_type": "pi", "duration": {"type": "remainder"},
                 "rate_pct": NEW_TAXABLE, "amort_term_years": TAXABLE_AMORT_YEARS},
            ]
            if src.get("placeholder_note") == OLD_TAXABLE_NOTE:
                src["placeholder_note"] = NEW_TAXABLE_NOTE
            changes.append(f"{label}: 6.5% paying down -> 5.75%, interest only 7 years then 30-year")
    return tj, changes


async def run(session, *, apply: bool) -> list[tuple[Any, str, list[str]]]:
    """Patch every organization's copy of the ready-made templates.

    Returns ``(row id, name, changes)`` for each row that would change (or
    did, with ``apply``). Commits only with ``apply``."""
    from sqlalchemy import select

    from app.models.scenario_template import ScenarioTemplate

    rows = (await session.execute(
        select(ScenarioTemplate).where(ScenarioTemplate.name.in_(TEMPLATE_NAMES))
        .order_by(ScenarioTemplate.org_id, ScenarioTemplate.name)
    )).scalars().all()
    touched = []
    for row in rows:
        new_json, changes = patch_template_json(row.template_json or {})
        if not changes:
            continue
        touched.append((row.id, row.name, changes))
        if apply:
            row.template_json = new_json
    if apply:
        await session.commit()
    return touched


async def _main(apply: bool) -> int:
    from app.db import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        touched = await run(session, apply=apply)
    verb = "changed" if apply else "would change"
    print(f"{len(touched)} template row(s) {verb}.")
    for row_id, name, changes in touched:
        print(f"- {name} ({row_id})")
        for line in changes:
            print(f"    {line}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default: list only)")
    raise SystemExit(asyncio.run(_main(parser.parse_args().apply)))
