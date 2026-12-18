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

from dataclasses import dataclass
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


#: The deal's NOI and the OM's are flagged as apart beyond this share of NOI.
BASIS_MARGIN_PCT = Decimal("2")


@dataclass(frozen=True)
class OmBasis:
    """The OM's replacement reserve beside the deal's (FOLLOWUPS 290 step 4)."""

    #: Yearly, as the OM has it; None when it shows none.
    om_reserve: Decimal | None
    #: in_expenses | below_noi | apart (stated, not taken from NOI) | none
    where: str
    #: Whether the OM's NOI is after its reserve; None = cannot be told.
    noi_after_reserve: bool | None
    deal_per_unit: Decimal
    deal_reserve: Decimal | None
    #: The OM's NOI restated the way the deal counts it (after the deal's reserve).
    deal_noi: Decimal | None
    #: The two NOIs are more than the margin apart.
    flag: bool
    text: str


def _dollars(value: Decimal) -> str:
    return "${:,.0f}".format(value)


def om_basis(
    *, noi: Decimal | None, income: Decimal | None, expenses: Decimal | None,
    reserve_in_expenses: Decimal | None, stated: Decimal | None, stated_per_unit: Decimal | None,
    units: int, standard_per_unit: Decimal,
) -> OmBasis:
    """Where the OM puts its replacement reserve, whether its NOI is before
    or after it, and what the OM's NOI comes to the way the deal counts it:
    after the larger of the OM's per-unit reserve and the organization's
    standard (Steph 12-17). Pure; figures are yearly dollars."""
    zero = Decimal("0")
    units = max(int(units or 0), 0)
    in_exp = reserve_in_expenses if reserve_in_expenses and reserve_in_expenses > zero else None
    said = stated if stated and stated > zero else None
    if said is None and stated_per_unit and stated_per_unit > zero and units:
        said = stated_per_unit * units

    after: bool | None
    if in_exp is not None:
        om_reserve, where, after = in_exp, "in_expenses", True
    elif said is not None:
        om_reserve, where, after = said, "apart", None
        if noi is not None and income is not None and expenses is not None:
            if abs(income - expenses - said - noi) <= 3:
                where, after = "below_noi", True
            elif abs(income - expenses - noi) <= 3:
                after = False
    else:
        om_reserve, where, after = None, "none", False

    om_per_unit = zero
    if om_reserve is not None:
        if units:
            om_per_unit = (om_reserve / units).quantize(Decimal("0.01"))
        elif stated_per_unit and stated_per_unit > zero:
            om_per_unit = stated_per_unit
    deal_per_unit = max(standard_per_unit or zero, om_per_unit)
    deal_reserve = deal_per_unit * units if units else None
    deal_noi = None
    if noi is not None and deal_reserve is not None and after is not None:
        deal_noi = (noi + om_reserve if after and om_reserve is not None else noi) - deal_reserve
    flag = bool(
        deal_noi is not None and noi is not None
        and abs(deal_noi - noi) > abs(noi) * BASIS_MARGIN_PCT / 100
    )

    each = f" ({_dollars(om_per_unit)} a unit)" if om_reserve is not None and units else ""
    if where == "none":
        first = "The OM shows no replacement reserve, so its NOI is before one."
    elif where == "in_expenses":
        first = (f"The OM's expenses include a replacement reserve of {_dollars(om_reserve)}{each}, "
                 "so its NOI is after it.")
    elif where == "below_noi":
        first = (f"The OM takes a replacement reserve of {_dollars(om_reserve)}{each} below its "
                 "expenses, and its NOI is after it.")
    elif after is False:
        first = f"The OM states a replacement reserve of {_dollars(om_reserve)}{each}, but its NOI is before it."
    else:
        first = (f"The OM states a replacement reserve of {_dollars(om_reserve)}{each}; its figures "
                 "do not show whether its NOI is before or after it.")
    if deal_reserve is None:
        second = (f" The deal sets aside {_dollars(deal_per_unit)} a unit a year; with no unit count "
                  "the yearly figure cannot be worked out.")
    else:
        why = ("the OM's figure, which is larger than your standard" if om_per_unit > (standard_per_unit or zero)
               else "your standard")
        second = f" The deal sets aside {_dollars(deal_per_unit)} a unit ({_dollars(deal_reserve)} a year): {why}."
    third = ""
    if deal_noi is not None and noi is not None:
        gap = deal_noi - noi
        if abs(gap) < 1:
            third = f" Counted the deal's way the NOI is the same, {_dollars(deal_noi)}."
        else:
            third = (f" Counted the deal's way the NOI is {_dollars(deal_noi)}, "
                     f"{_dollars(abs(gap))} {'lower' if gap < 0 else 'higher'} than the OM's {_dollars(noi)}.")
    return OmBasis(om_reserve, where, after, deal_per_unit, deal_reserve, deal_noi, flag, first + second + third)


async def standard_per_unit(session: Any, user: Any) -> Decimal:
    """The organization's replacement reserve per unit a year (0 when unset)."""
    from app.settings.resolver import resolve_default  # noqa: PLC0415

    raw = None
    if user is not None and getattr(user, "org_id", None) is not None:
        raw = await resolve_default("capex_reserve_per_unit_annual", user.id, user.org_id, session)
    return _number(raw)


async def take_balance(session: Any, project_id: UUID, balance: Any) -> bool:
    """A reserve balance the OM says is sold with the property starts the
    property's reserve account (``replacement_reserve_plan.transferred``).
    It is in the price already, so nothing is added to the costs."""
    from sqlalchemy import select  # noqa: PLC0415

    from app.engines.reserve_account import read_plan  # noqa: PLC0415
    from app.models.deal import OperationalInputs  # noqa: PLC0415

    amount = _number(balance)
    if amount <= 0:
        return False
    inputs = (await session.execute(
        select(OperationalInputs).where(OperationalInputs.project_id == project_id)
    )).scalar_one_or_none()
    if inputs is None:
        return False
    plan = read_plan({**(inputs.replacement_reserve_plan or {}), "transferred": amount})
    inputs.replacement_reserve_plan = plan.as_dict() if plan is not None else None
    session.add(inputs)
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
