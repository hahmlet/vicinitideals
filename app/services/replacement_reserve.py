"""An OM's reserve line sets the deal's replacement reserve; it is not an expense.

The engine already takes a replacement reserve out of NOI: units x
``OperationalInputs.capex_reserve_per_unit_annual`` (the organization's
standard on a new deal). An OM or pro forma line read as the "CapEx Reserve"
category used to become an operating expense as well, so the reserve was
taken twice. Steph, 2026-12-17 (FOLLOWUPS 290): such a line never becomes an
expense; the deal's per-unit reserve is the larger of the OM's figure and the
one it already has. The building is bought with no reserve balance.

Used by the import step and the OM build (``proforma_lines``) and by the OM
merge (``om_merge``). With no unit count there is nothing to divide by, and
the line stays an expense as before.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

#: The expense category a reserve line is read into (STANDARD_OPEX_CATEGORIES).
RESERVE_CATEGORY = "CapEx Reserve"


def is_reserve(category: Any) -> bool:
    return str(category or "").strip().lower() == RESERVE_CATEGORY.lower()


def _number(value: Any) -> Decimal:
    try:
        return Decimal(str(value if value is not None else 0).replace(",", "") or "0")
    except (InvalidOperation, ValueError):
        return Decimal("0")


def rent_roll_units(project: Any) -> int:
    return sum(
        int(row.get("unit_count") or 0)
        for row in (getattr(project, "unit_mix", None) or []) if isinstance(row, dict)
    )


def unit_count(project: Any, inputs: Any) -> int:
    """The rent roll's units (the deal's unit count follows them), else the
    count the engine multiplies the per-unit reserve by."""
    units = rent_roll_units(project)
    if units > 0:
        return units
    for attr in ("unit_count_after_conversion", "unit_count_new", "unit_count_existing"):
        n = int(getattr(inputs, attr, None) or 0) if inputs is not None else 0
        if n > 0:
            return n
    return 0


async def set_unit_count(session: Any, project_id: UUID, units: int) -> None:
    """The deal's unit count follows its rent roll. The engine multiplies
    every per-unit figure (this reserve among them) by
    ``OperationalInputs.unit_count_new``; an import that left it at zero
    made each of them zero."""
    from sqlalchemy import select  # noqa: PLC0415

    from app.models.deal import OperationalInputs  # noqa: PLC0415

    if units <= 0:
        return
    inputs = (await session.execute(
        select(OperationalInputs).where(OperationalInputs.project_id == project_id)
    )).scalar_one_or_none()
    if follow_rent_roll(inputs, units):
        session.add(inputs)


def follow_rent_roll(inputs: Any, units: int) -> bool:
    if inputs is None or units <= 0 or int(inputs.unit_count_new or 0) == units:
        return False
    inputs.unit_count_new = units
    return True


def per_unit(total: Any, units: int) -> Decimal | None:
    """Dollars per unit a year, or None when it cannot be worked out."""
    amount = _number(total)
    if amount <= 0 or units <= 0:
        return None
    return (amount / units).quantize(Decimal("0.01"))


def current(inputs: Any) -> Decimal:
    return _number(getattr(inputs, "capex_reserve_per_unit_annual", None))


def raise_to(inputs: Any, figure: Decimal) -> bool:
    """Set the deal's per-unit reserve to ``figure`` when that is larger."""
    if figure <= current(inputs):
        return False
    inputs.capex_reserve_per_unit_annual = figure
    return True


async def take_from_rows(
    session: Any, project_id: UUID, rows: list[dict], *, units: int = 0,
) -> list[dict]:
    """Import rows (label = category, amount = dollars a year) without their
    reserve lines, whose total has raised the deal's per-unit reserve.
    Returned unchanged when there is no reserve line, no unit count, or no
    inputs row to hold the figure."""
    from sqlalchemy import select  # noqa: PLC0415

    from app.models.deal import OperationalInputs  # noqa: PLC0415
    from app.models.project import Project  # noqa: PLC0415

    reserve = [r for r in rows if is_reserve(r.get("label"))]
    if not reserve:
        return rows
    inputs = (await session.execute(
        select(OperationalInputs).where(OperationalInputs.project_id == project_id)
    )).scalar_one_or_none()
    if inputs is None:
        return rows
    if units <= 0:
        units = unit_count(await session.get(Project, project_id), inputs)
    figure = per_unit(sum((_number(r.get("amount")) for r in reserve), Decimal("0")), units)
    if figure is None:
        return rows
    if raise_to(inputs, figure):
        session.add(inputs)
    return [r for r in rows if not is_reserve(r.get("label"))]
