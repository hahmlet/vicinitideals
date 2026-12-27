"""Write a pro forma import's unit mix, income streams and OpEx lines to a project.

Shared by the builder's import step (``proforma_confirm`` in
``app/api/routers/ui_model_outputs.py``, which parses its form into rows) and
the OM one-click build (FOLLOWUPS 268), which builds the same rows from the
checked OM lines. Nothing is committed here.

Overwrite semantics, as the import step always had: unit rows replace the
project's unit mix and every income stream; expense rows (even an empty list)
replace every OpEx line, then the property management line is settled. A
reserve line is not an expense: it sets the deal's per-unit replacement
reserve (``app/services/replacement_reserve.py``).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.models.deal import IncomeStream, IncomeStreamType, OperatingExpenseLine
from app.models.project import Project
from app.services import replacement_reserve
from app.services.om_rent import is_rent_gap

#: The one line written for an OM set that prints only its total operating
#: expenses (no lines): the total holds the property management fee too, so
#: no standard management percent is added beside it.
OM_TOTAL_LABEL = "Total operating expenses (as the OM prints it)"


def _text(value: Any) -> str:
    return "" if value is None else str(value)


async def write_proforma_lines(
    session: AsyncSession,
    project_id: UUID,
    user: Any,
    *,
    unit_rows: list[dict],
    rent_type: str = "in_place",
    expense_rows: list[dict] | None = None,
) -> None:
    """Write the kept import rows.

    ``unit_rows``: dicts with name, count, sqft, rent, market_rent, mode
    ("unit" or "flat": a flat row's rent is a fixed monthly amount) and
    stream_type (for flat rows). ``expense_rows``: dicts with orig_label,
    label (the mapped category) and amount (annual); None leaves OpEx alone.
    """
    rent_field = "market_rent_per_unit" if rent_type == "market" else "in_place_rent_per_unit"

    unit_mix_rows: list[dict] = []
    flat_income_rows: list[dict] = []
    for r in unit_rows:
        name = _text(r.get("name")).strip()
        if not name:
            continue
        rent_s = _text(r.get("rent"))
        if (r.get("mode") or "unit") == "flat":
            try:
                flat_amt = Decimal((rent_s or "0").replace(",", ""))
            except Exception:
                flat_amt = Decimal("0")
            # A negative flat line is kept: the OM's rent-difference line
            # when the rent roll comes to more than the statement (Steph 12-23).
            if flat_amt:
                flat_income_rows.append({
                    "label": name,
                    "stream_type": r.get("stream_type") or "residential_rent",
                    "flat_monthly": flat_amt,
                    "rent_gap": is_rent_gap(r.get("made"), name),
                })
            continue
        try:
            row = {
                "label": name,
                "unit_count": int((_text(r.get("count")) or "0").replace(",", "")),
                "avg_sqft": float((_text(r.get("sqft")) or "0").replace(",", "")),
                "beds": None,
                "baths": None,
                "unit_strategy": "base_escalation",
                "notes": None,
            }
            row[rent_field] = float((rent_s or "0").replace(",", ""))
            # A Market Rent given alongside in-place is kept so LTL catchup can
            # be modeled later without re-entry.
            if rent_type == "in_place":
                mkt_s = _text(r.get("market_rent")).replace(",", "").strip()
                if mkt_s:
                    try:
                        mkt_v = float(mkt_s)
                        if mkt_v > 0:
                            row["market_rent_per_unit"] = mkt_v
                    except ValueError:
                        pass
            unit_mix_rows.append(row)
        except Exception:
            pass

    if unit_mix_rows:
        project = (await session.execute(
            select(Project).where(Project.id == project_id)
        )).scalar_one()
        project.unit_mix = unit_mix_rows
        flag_modified(project, "unit_mix")
        session.add(project)
        # The unit count follows the rent roll: every per-unit figure in the
        # engine (the replacement reserve among them) is multiplied by it.
        await replacement_reserve.set_unit_count(
            session, project_id, sum(int(row.get("unit_count") or 0) for row in unit_mix_rows))

    if unit_mix_rows or flat_income_rows:
        await session.execute(delete(IncomeStream).where(IncomeStream.project_id == project_id))
        # Rent starts at the organization's Stabilized Occupancy (Steph
        # 12-14); other income (flat rows) stays at 100%, as OMs do -- all
        # but the OM's rent-difference line, which is rent and takes the
        # rent's vacancy (Steph 12-26).
        from app.settings.resolver import stabilized_occupancy  # noqa: PLC0415

        occ = await stabilized_occupancy(user, session)
        for row in unit_mix_rows:
            rent = Decimal(str(row.get(rent_field) or 0))
            count = int(row.get("unit_count") or 0)
            if count <= 0:
                continue
            mkt_rent_raw = row.get("market_rent_per_unit")
            mkt_rent = Decimal(str(mkt_rent_raw)) if mkt_rent_raw else None
            session.add(IncomeStream(
                project_id=project_id,
                label=f"{row['label']} Rent",
                stream_type=IncomeStreamType.residential_rent,
                unit_count=count,
                amount_per_unit_monthly=rent,
                catchup_target_rent=mkt_rent,
                stabilized_occupancy_pct=occ,
                escalation_rate_pct_annual=Decimal("3"),
                active_in_phases=["lease_up", "stabilized"],
            ))
        for flat in flat_income_rows:
            try:
                stype = IncomeStreamType(flat["stream_type"])
            except ValueError:
                stype = IncomeStreamType.other
            session.add(IncomeStream(
                project_id=project_id,
                label=flat["label"],
                stream_type=stype,
                amount_fixed_monthly=flat["flat_monthly"],
                unit_count=None,
                amount_per_unit_monthly=None,
                stabilized_occupancy_pct=occ if flat["rent_gap"] else Decimal("100"),
                escalation_rate_pct_annual=Decimal("3"),
                active_in_phases=["lease_up", "stabilized"],
            ))

    if expense_rows is None:
        return
    # The label holds the mapped category (investor export groups by label);
    # the source label is kept in notes.
    await session.execute(
        delete(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project_id)
    )
    expense_rows = await replacement_reserve.take_from_rows(
        session, project_id, expense_rows,
        units=sum(int(row.get("unit_count") or 0) for row in unit_mix_rows),
    )
    for e in expense_rows:
        label = _text(e.get("label")).strip()
        if not label:
            continue
        orig_label = _text(e.get("orig_label")).strip()
        try:
            session.add(OperatingExpenseLine(
                project_id=project_id,
                label=label,
                annual_amount=Decimal((_text(e.get("amount")) or "0").replace(",", "")),
                escalation_rate_pct_annual=Decimal("3"),
                active_in_phases=["lease_up", "stabilized"],
                notes=orig_label if orig_label != label else None,
            ))
        except Exception:
            pass
    if any(_text(e.get("orig_label")).strip() == OM_TOTAL_LABEL for e in expense_rows):
        await session.flush()
        return  # the OM's printed total already holds its management fee
    # No property management fee among them: the standard percent, as a line.
    from app.services.management_fee import settle, standard_pct  # noqa: PLC0415

    await settle(session, project_id, await standard_pct(
        session, user.id if user else None, user.org_id if user else None))
