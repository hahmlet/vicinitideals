"""The Factory tab's running-cost inputs in the database: published by Factory-Sim, read by the tab.

One row per key: the Factory-Sim run config the inputs were built for, ``default`` for the one
in force (``python -m factory_sim.costs.page`` without ``--run-config``). A publish replaces
the row and dates it, as the materials list does. The inputs are the old Running Costs page's
data as ``factory_sim.costs.page.page_data`` builds it; they are checked before they are kept,
and refused when the site's sums would disagree with the calculator's own totals carried in
them, so the tab never shows figures the old page would have warned about.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.factory import costs as rc
from app.models.factory import FactoryCostInputs

DEFAULT_KEY = "default"
#: A key: the run config's name as Factory-Sim writes it, lower case.
COST_KEY = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,79}$")

_TOP = ("grade_labels", "cases", "machines", "forklift_hours_per", "building_kwh", "plan", "check")
_PLAN = ("people", "staff", "machines", "forklift", "switches", "pods")


async def get_inputs(session: AsyncSession, key: str) -> FactoryCostInputs | None:
    return await session.get(FactoryCostInputs, key)


async def list_keys(session: AsyncSession) -> list[tuple[str, datetime]]:
    rows = await session.execute(
        select(FactoryCostInputs.key, FactoryCostInputs.published_at).order_by(FactoryCostInputs.key)
    )
    return [(k, at) for k, at in rows.all()]


def check_inputs(data: Any) -> list[str]:
    """What is wrong with inputs about to be published (empty when they are fine)."""
    if not isinstance(data, dict):
        return ["the inputs must be an object"]
    errors = [f"{name} is missing" for name in _TOP if name not in data]
    if errors:
        return errors
    if not isinstance(data["cases"], dict) or set(data["cases"]) != set(rc.CASES):
        return ["cases must hold low, likely and high"]
    if not isinstance(data["grade_labels"], dict) or not data["grade_labels"]:
        return ["grade_labels must name at least one grade"]
    plan = data["plan"]
    if not isinstance(plan, dict):
        return ["plan must be an object"]
    errors = [f"plan.{name} is missing" for name in _PLAN if name not in plan]
    if errors:
        return errors
    if not isinstance(data["machines"], list) or not all(isinstance(m, dict) for m in data["machines"]):
        return ["machines must be a list of machines"]
    keys = [m.get("key") for m in data["machines"]]
    if len(set(keys)) != len(keys):
        errors.append("a machine key appears twice")
    if set(keys) != set(plan["machines"]):
        errors.append("plan.machines must name the same machines as machines")
    if "component_saw" not in keys:
        errors.append("machines must include the component_saw (its loan line counts it)")
    for m in data["machines"]:
        if m.get("follows") is not None and m["follows"] not in keys:
            errors.append(f"machine {m.get('key')} follows {m['follows']!r}, which is not listed")
    for p in plan["people"] if isinstance(plan["people"], list) else []:
        if not isinstance(p, dict) or p.get("grade") not in data["grade_labels"]:
            errors.append(f"plan person {p.get('name') if isinstance(p, dict) else p!r} has no known grade")
    for key in plan["staff"] if isinstance(plan["staff"], dict) else []:
        if not any(s.get("key") == key for s in data["cases"]["likely"].get("staff") or []):
            errors.append(f"plan staff {key!r} has no entry in the likely case")
    if errors:
        return errors
    try:
        result = rc.all_cases(data, rc.plan_state(data))
    except (KeyError, TypeError, ValueError, ZeroDivisionError, AttributeError, IndexError) as exc:
        return [f"the running costs cannot be worked from these inputs ({type(exc).__name__}: {exc})"]
    bad = rc.check_failures(data, result)
    if bad:
        return [
            "the site's sums disagree with the calculator's totals in check.year for the "
            + ", ".join(bad) + " case(s); the site's port of the page's sums needs updating first"
        ]
    return []


async def publish_inputs(
    session: AsyncSession, key: str, data: dict[str, Any], source: str
) -> FactoryCostInputs:
    """Replace the inputs under ``key`` and date them."""
    row = await session.get(FactoryCostInputs, key)
    if row is None:
        row = FactoryCostInputs(key=key)
        session.add(row)
    row.data = data
    row.source = (source or "")[:240]
    row.published_at = datetime.now(timezone.utc)
    await session.flush()
    return row
