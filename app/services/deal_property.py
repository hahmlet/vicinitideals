"""Add a property (Project) to an existing deal (Scenario).

One body for the two ways a property joins a deal:

* the builder's "Add project" drawer (``create_deal_project``), where the
  user picks which loans the new property shares and which it gets a copy
  of; and
* "Build the deal" on an OM review page with an existing deal picked
  (``app/services/om_build.add_to_deal``, FOLLOWUPS 285 area 11), where the
  property joins every loan and equity piece of the deal: one issue over
  several properties.

Sharing a source adds a junction row for the new property with amount 0 and
the source's own ``auto_size``: the engine then sizes the property's share
on its own numbers (its lender tests, its purchase price, its costs), and
the loan is the sum of the shares.

Nothing here commits.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.capital import CapitalModule, CapitalModuleProject
from app.models.deal import OperationalInputs, ProjectType, Scenario, UseLine, UseLinePhase
from app.models.project import Project

MAX_PROPERTIES = 8

#: Deal Setup's choices, held on each property's inputs: always copied.
_SETUP_FIELDS = (
    "debt_types", "debt_structure", "debt_milestone_config", "debt_sizing_mode",
    "construction_floor_pct", "operation_reserve_months", "deal_setup_complete",
)
#: Assumptions a property that joins from an OM takes from the deal's first
#: property (its template and its organization's standards), never anything
#: that describes one building.
_ASSUMPTION_FIELDS = (
    "expense_growth_rate_pct_annual", "exit_cap_rate_pct", "selling_costs_pct",
    "going_in_cap_rate_pct", "capex_reserve_per_unit_annual", "closing_costs_pct",
    "lease_up_months", "initial_occupancy_pct", "lease_up_curve", "lease_up_curve_steepness",
    "hold_phase_enabled", "hold_months", "hold_vacancy_rate_pct",
    "operation_reserve_sizing", "operation_reserve_earnings_rate_pct",
    "operation_reserve_earnings_yield_capped",
    "debt_terms", "asset_mgmt_fee_pct", "noi_escalation_rate_pct",
)


async def property_count(session: AsyncSession, deal_id: Any) -> int:
    return int((await session.execute(
        select(func.count()).select_from(Project).where(Project.scenario_id == deal_id)
    )).scalar_one())


async def attach_unattached(session: AsyncSession, deal_id: Any, project_id: Any) -> int:
    """Attach to ``project_id`` every source of the deal that is attached to
    no property at all; returns how many. The engine sees a source only
    through its junction row, and not every path that creates a source
    writes one (a saved template's sources among them)."""
    attached = set((await session.execute(
        select(CapitalModuleProject.capital_module_id)
        .join(CapitalModule, CapitalModule.id == CapitalModuleProject.capital_module_id)
        .where(CapitalModule.scenario_id == deal_id)
    )).scalars())
    count = 0
    for module in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == deal_id)
    )).scalars():
        if module.id in attached:
            continue
        session.add(CapitalModuleProject(
            capital_module_id=module.id,
            project_id=project_id,
            amount=Decimal(str((module.source or {}).get("amount") or 0)),
            active_from=module.active_phase_start,
            active_to=module.active_phase_end,
            active_from_milestone_id=getattr(module, "active_from_milestone_id", None),
            active_to_milestone_id=getattr(module, "active_to_milestone_id", None),
            auto_size=bool((module.source or {}).get("auto_size")),
        ))
        count += 1
    if count:
        await session.flush()
    return count


async def _attach_before_second_property(session: AsyncSession, deal_id: Any) -> None:
    """A one-property deal that has never been calculated may have no
    junction rows yet: the engine writes them on the first Calculate, but
    only while the deal has one property. Do the same here, before it has
    two. A deal whose property already has sources attached is left as the
    engine sees it."""
    projects = list((await session.execute(
        select(Project.id).where(Project.scenario_id == deal_id)
    )).scalars())
    if len(projects) != 1:
        return
    has_any = (await session.execute(
        select(func.count()).select_from(CapitalModuleProject)
        .where(CapitalModuleProject.project_id == projects[0])
    )).scalar_one()
    if not has_any:
        await attach_unattached(session, deal_id, projects[0])


async def add_property(
    session: AsyncSession,
    *,
    deal: Scenario,
    opportunity: Any,
    user: Any,
    name: str,
    project_type: ProjectType,
    acquisition_cost: Decimal,
    shared_ids: set[str] | None,
    seed_timeline: bool = True,
    inherit_assumptions: bool = False,
) -> Project:
    """Create the property with its acquisition cost line, inputs, management
    fee line and its place on the deal's sources.

    ``shared_ids``: the sources it shares (the rest are copied for it alone);
    None shares every one. ``seed_timeline``: lay the deal type's default
    steps (a caller that lays its own timeline passes False).
    ``inherit_assumptions``: also copy the first property's deal-wide
    assumptions, for a property that is not walked through by hand.
    """
    from app.api.routers.ui_helpers import (  # noqa: PLC0415
        _auto_assign_opportunity_to_project,
        _seed_milestones,
    )
    from app.services.document_task_seeding import seed_default_tasks  # noqa: PLC0415
    from app.services.management_fee import settle, standard_pct  # noqa: PLC0415

    deal_id = deal.id
    await _attach_before_second_property(session, deal_id)
    new_proj = Project(scenario_id=deal_id, opportunity_id=opportunity.id, name=name)
    session.add(new_proj)
    await session.flush()

    # Seed org-default document tasks onto this new project (no-op if none).
    await seed_default_tasks(session, opportunity.org_id, new_proj.id)
    await _auto_assign_opportunity_to_project(opportunity, new_proj, session)

    if seed_timeline:
        for milestone in _seed_milestones(new_proj, project_type):
            session.add(milestone)
        await session.flush()

    # The Acquisition cost line, as at deal creation: without it the property
    # has $0 of costs and the loans size against nothing.
    session.add(UseLine(
        project_id=new_proj.id,
        label=f"{opportunity.name or 'Property'} - Acquisition",
        phase=UseLinePhase.acquisition,
        cost_category="acquisition",
        dev_fee_basis_bucket="acquisition",
        amount=acquisition_cost,
        timing_type="first_day",
    ))

    # Deal Setup is deal-wide but held on each property's inputs: copy the
    # first property's, so the engine applies the same coverage cap, sizing
    # mode and reserve months. Without it the new property falls back to
    # gap-fill and shows no gap where there should be one.
    first_inputs = (await session.execute(
        select(OperationalInputs)
        .join(Project, Project.id == OperationalInputs.project_id)
        .where(Project.scenario_id == deal_id, Project.id != new_proj.id)
        .order_by(Project.created_at.asc())
        .limit(1)
    )).scalar_one_or_none()
    if first_inputs is not None:
        fields = _SETUP_FIELDS + (_ASSUMPTION_FIELDS if inherit_assumptions else ())
        session.add(OperationalInputs(
            project_id=new_proj.id, **{f: getattr(first_inputs, f) for f in fields},
        ))
        await session.flush()
    await settle(session, new_proj.id, await standard_pct(
        session, user.id if user else None, opportunity.org_id))

    # Sources: a shared one gets a junction row for the new property (one
    # principal over both); any other is copied for the new property alone.
    existing = list((await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == deal_id)
    )).scalars())
    if shared_ids is None:
        # Join the deal as the engine sees it: a source attached to no
        # property is not part of the deal's financing, and stays out.
        existing = [m for m in existing if m.id in set((await session.execute(
            select(CapitalModuleProject.capital_module_id)
            .where(CapitalModuleProject.capital_module_id.in_([m.id for m in existing]))
        )).scalars())]
    max_pos = max((m.stack_position or 0) for m in existing) if existing else 0
    for module in existing:
        if shared_ids is None or str(module.id) in shared_ids:
            already = (await session.execute(
                select(CapitalModuleProject).where(
                    CapitalModuleProject.capital_module_id == module.id,
                    CapitalModuleProject.project_id == new_proj.id,
                )
            )).scalar_one_or_none()
            if already is None:
                session.add(CapitalModuleProject(
                    capital_module_id=module.id,
                    project_id=new_proj.id,
                    amount=Decimal("0"),
                    active_from=module.active_phase_start,
                    active_to=module.active_phase_end,
                    auto_size=bool((module.source or {}).get("auto_size")),
                ))
        else:
            # An engine-sized amount is reset so the copy sizes for the new
            # property's own costs; a typed amount is kept as a starting point.
            source = dict(module.source or {})
            if source.get("auto_size"):
                source["amount"] = 0
            max_pos += 1
            copy = CapitalModule(
                scenario_id=deal_id,
                label=module.label,
                vehicle_type=module.vehicle_type,
                equity_role=module.equity_role,
                stack_position=max_pos,
                source=source,
                carry=dict(module.carry or {}),
                # No exit terms stays none: an empty set is not a valid one.
                exit_terms=dict(module.exit_terms) if module.exit_terms else None,
                active_phase_start=module.active_phase_start,
                active_phase_end=module.active_phase_end,
            )
            session.add(copy)
            await session.flush()
            session.add(CapitalModuleProject(
                capital_module_id=copy.id,
                project_id=new_proj.id,
                amount=Decimal("0"),
                active_from=copy.active_phase_start,
                active_to=copy.active_phase_end,
                auto_size=bool((copy.source or {}).get("auto_size")),
            ))
    await session.flush()
    return new_proj
