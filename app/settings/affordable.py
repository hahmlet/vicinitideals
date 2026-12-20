"""Organization settings for affordable units (FOLLOWUPS 273).

``load_affordable_config`` gives the engine a deal's rule sets and its
worth-it bar: the org's saved values (``OrgSetting`` rows
``affordable_rule_sets`` / ``affordable_min_gain_per_unit_monthly``) over
the built-in ones in ``app/data/affordable_rules.py``. An org rule set
replaces the built-in rule set with the same key, whole.
"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.affordable_rules import DEFAULT_MIN_GAIN_PER_UNIT_MONTHLY, builtin_rule_sets
from app.models.settings import OrgSetting

RULE_SETS_KEY = "affordable_rule_sets"
BAR_KEY = "affordable_min_gain_per_unit_monthly"


def merge_rule_sets(raw: str | None) -> dict[str, dict]:
    """Built-in rule sets with the org's saved JSON laid over them."""
    sets = builtin_rule_sets()
    if raw:
        try:
            saved = json.loads(raw)
        except ValueError:
            saved = {}
        if isinstance(saved, dict):
            for key, rule in saved.items():
                if isinstance(rule, dict):
                    # The cities a built-in program runs in are a fact about
                    # the program, kept when a saved copy predates them.
                    keep = ({"places": sets[key]["places"]}
                            if "places" not in rule and "places" in sets.get(key, {}) else {})
                    sets[key] = {**keep, **rule, "key": key}
    return sets


async def org_affordable_rows(session: AsyncSession, org_id: uuid.UUID | None) -> dict[str, str]:
    if org_id is None:
        return {}
    rows = (await session.execute(
        select(OrgSetting.field_key, OrgSetting.value).where(
            OrgSetting.org_id == org_id,
            OrgSetting.field_key.in_((RULE_SETS_KEY, BAR_KEY)),
        )
    )).all()
    return {k: v for k, v in rows}


async def load_affordable_config(
    session: AsyncSession, org_id: uuid.UUID | None,
) -> tuple[dict[str, dict], Decimal]:
    """(rule sets by key, bar in $ per unit per month) for an org."""
    rows = await org_affordable_rows(session, org_id)
    try:
        bar = Decimal(str(rows.get(BAR_KEY) or DEFAULT_MIN_GAIN_PER_UNIT_MONTHLY))
    except ArithmeticError:
        bar = Decimal(str(DEFAULT_MIN_GAIN_PER_UNIT_MONTHLY))
    return merge_rule_sets(rows.get(RULE_SETS_KEY)), bar
