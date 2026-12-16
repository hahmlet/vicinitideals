"""Property management on a deal: its own fee, else the standard percent as a line.

Steph 12-16 (FOLLOWUPS 280): a deal uses the property management fee it has.
Without one it gets a "Property Management" expense line at the organization's
"Property Mgmt Fee (%)", charged on income collected. Either way it is one line
among the expenses. Before, the percent sat hidden in
``OperationalInputs.mgmt_fee_pct`` and was charged on top of the deal's own line;
deals that still carry it keep it until their expenses are written afresh.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.models.deal import (
    PERCENT_OF_INCOME,
    IncomeStream,
    OperatingExpenseLine,
    OperationalInputs,
    is_percent_of_income,
    normalize_opex_label,
)

PROPERTY_MANAGEMENT = "Property Management"


def is_management(label: str | None) -> bool:
    return normalize_opex_label((label or "").strip()) == PROPERTY_MANAGEMENT


def percent_line(project_id: UUID, pct: Any) -> OperatingExpenseLine:
    return OperatingExpenseLine(
        project_id=project_id, label=PROPERTY_MANAGEMENT, annual_amount=Decimal(0),
        per_type=PERCENT_OF_INCOME, per_value=Decimal(str(pct)),
        # A share of income moves with the rent: no growth or ramp of its own.
        escalation_rate_pct_annual=Decimal(0), scale_with_lease_up=False,
        active_in_phases=["lease_up", "stabilized"],
    )


async def standard_pct(session: Any, user_id: UUID | None, org_id: UUID | None) -> Decimal:
    """The organization's (or user's) Property Mgmt Fee; 0 = no standard fee."""
    from app.settings.resolver import resolve_default

    raw = await resolve_default("management_fee_pct", user_id, org_id, session)
    try:
        pct = Decimal(str(raw))
    except (ArithmeticError, ValueError):
        return Decimal(0)
    return pct if pct.is_finite() and 0 < pct <= 100 else Decimal(0)


async def _lines(session: Any, project_id: UUID) -> list[OperatingExpenseLine]:
    return list((await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project_id)
    )).scalars())


async def refresh_estimates(session: Any, project_id: UUID) -> None:
    """Show a percent line's yearly dollars without waiting for a recalculation."""
    from app.engines.cashflow import refresh_percent_lines

    lines = await _lines(session, project_id)
    if any(is_percent_of_income(line) for line in lines):
        refresh_percent_lines(list((await session.execute(
            select(IncomeStream).where(IncomeStream.project_id == project_id)
        )).scalars()), lines)


async def settle(session: Any, project_id: UUID, pct: Any) -> None:
    """Leave the deal one property management cost, as a line.

    For when a deal's expenses are first written: creation, the OM / pro forma
    import, the first OM merged into an empty deal.
    """
    await session.flush()
    inputs = (await session.execute(
        select(OperationalInputs).where(OperationalInputs.project_id == project_id)
    )).scalar_one_or_none()
    if inputs is not None and inputs.mgmt_fee_pct:
        inputs.mgmt_fee_pct = Decimal(0)
    mine = [line for line in await _lines(session, project_id) if is_management(line.label)]
    if any(_is_real(line) for line in mine):
        await _drop(session, (line for line in mine if is_percent_of_income(line)))
    elif not any(is_percent_of_income(line) for line in mine) and pct and Decimal(str(pct)) > 0:
        await _drop(session, mine)  # $0 placeholders
        session.add(percent_line(project_id, pct))
    await session.flush()
    await refresh_estimates(session, project_id)


async def use_own_fee(session: Any, project_id: UUID) -> None:
    """A dollar fee was just typed in: the standard percent line gives way to it."""
    await session.flush()
    mine = [line for line in await _lines(session, project_id) if is_management(line.label)]
    if any(_is_real(line) for line in mine):
        await _drop(session, (line for line in mine if is_percent_of_income(line)))


def _is_real(line: OperatingExpenseLine) -> bool:
    return not is_percent_of_income(line) and (
        Decimal(str(line.annual_amount or 0)) > 0 or Decimal(str(line.per_value or 0)) > 0)


async def _drop(session: Any, lines: Iterable[OperatingExpenseLine]) -> None:
    for line in list(lines):
        await session.delete(line)
    await session.flush()
