"""One-click deal from a checked OM (FOLLOWUPS 268, Steph 12-17).

The OM review page's "Build the deal" does in one request what the setup
wizard does over several screens, with the same shared pieces:

1. the picked saved financing template (``scenario_templates``) is applied
   before anything else, so its equity stands in for the default GP/LP pair;
2. the timeline starts at the offer date Steph types; every later step, and
   how long it runs, comes from the deal type's timeline defaults in Settings
   (user, then organization, then the system's);
3. the checked OM lines become the unit mix, income and OpEx, exactly as the
   builder's import step writes them (``app/services/proforma_lines.py``);
4. Deal Setup is finished as the wizard's last step finishes it
   (``finish_deal_setup``).

With an existing deal picked instead, the OM becomes another property of
that deal (``add_to_deal``, FOLLOWUPS 285 area 11): it joins every loan and
equity piece the deal has, so one issue runs over several properties. The
deal's financing is already there, so no template applies and Deal Setup is
not run again.

Nothing here commits; the caller commits, then runs Calculate.
"""
from __future__ import annotations

from dataclasses import replace

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.milestone import DEFAULT_DURATIONS, MilestoneType
from app.models.project import Project
from app.models.scenario_template import ScenarioTemplate
from app.services.milestones import MilestoneSpec, clear_project_timeline, create_milestone_chain

#: Stabilized runs 30 years when the timeline has no sale (as the timeline step does).
_STABILIZED_NO_SALE_DAYS = 10950


async def templates_for(session: AsyncSession, user: Any) -> tuple[list[ScenarioTemplate], UUID | None]:
    """The organization's saved templates (newest first) and the one to preselect:
    the user's default, else the organization's, when it still exists."""
    from app.models.org import Organization  # noqa: PLC0415

    if user is None or user.org_id is None:
        return [], None
    rows = list((await session.execute(
        select(ScenarioTemplate)
        .where(ScenarioTemplate.org_id == user.org_id)
        .order_by(ScenarioTemplate.created_at.desc())
    )).scalars())
    ids = {t.id for t in rows}
    org = await session.get(Organization, user.org_id)
    for pick in (getattr(user, "default_template_id", None), getattr(org, "default_template_id", None)):
        if pick in ids:
            return rows, pick
    return rows, None


async def org_template(session: AsyncSession, user: Any, raw: str) -> ScenarioTemplate | None:
    """The template named by a form value, if it is one of the user's organization's."""
    try:
        template_id = UUID(str(raw).strip())
    except (ValueError, AttributeError):
        return None
    template = await session.get(ScenarioTemplate, template_id)
    if template is None or user is None or template.org_id != user.org_id:
        return None
    return template


#: The longest hold a financing template may set, years.
MAX_HOLD_YEARS = 40


def template_hold_years(template_json: dict | None) -> int | None:
    """A financing template's own hold (``template_json["hold_years"]``,
    whole years from closing to the sale), or None when it sets none."""
    raw = (template_json or {}).get("hold_years")
    try:
        years = int(raw)
    except (TypeError, ValueError):
        return None
    return years if 0 < years <= MAX_HOLD_YEARS and years == raw else None


def timeline_specs(defaults: dict[str, dict], deal_type: str, offer_date: date,
                   hold_years: int | None = None) -> list[MilestoneSpec]:
    """The deal type's included steps, in order, anchored on the offer date.

    ``defaults`` is one deal type's slice of ``resolve_timeline_defaults``.
    The offer is the anchor when it is included, else the first step.
    ``hold_years`` (a financing template's, FOLLOWUPS 304) sets the time
    from closing to the sale: the stabilized years take what the steps
    between closing and them leave, at least one year.
    """
    system = DEFAULT_DURATIONS.get(deal_type) or DEFAULT_DURATIONS["acquisition"]
    types = [mt for mt in MilestoneType if (defaults.get(mt.value) or {}).get("included")]
    if not types:
        types = [mt for mt in MilestoneType if mt.value in system]
    anchor = MilestoneType.offer_made if MilestoneType.offer_made in types else types[0]
    has_sale = MilestoneType.divestment in types
    specs = []
    for mt in types:
        days = (defaults.get(mt.value) or {}).get("duration_days")
        if days is None:
            days = system.get(mt.value, 0)
        if mt == MilestoneType.operation_stabilized and not has_sale:
            days = _STABILIZED_NO_SALE_DAYS
        elif mt == MilestoneType.divestment:
            days = 1  # a single day: the sale closing
        specs.append(MilestoneSpec(
            milestone_type=mt,
            duration_days=max(0, int(days or 0)),
            target_date=offer_date if mt == anchor else None,
        ))
    if hold_years and has_sale:
        days = hold_stabilized_days([(s.milestone_type, s.duration_days) for s in specs], hold_years)
        if days is not None:
            stab = [s.milestone_type for s in specs].index(MilestoneType.operation_stabilized)
            specs[stab] = replace(specs[stab], duration_days=days)
    return specs


def hold_stabilized_days(steps: list[tuple[Any, int]], hold_years: int) -> int | None:
    """How long stabilized runs so the sale lands ``hold_years`` after
    closing: what the steps between closing and stabilized leave, at least
    one year. None when the steps (in order) lack closing, stabilized or a sale."""
    kinds = [MilestoneType(str(getattr(k, "value", k))) for k, _ in steps]
    needed = (MilestoneType.close, MilestoneType.operation_stabilized, MilestoneType.divestment)
    if not all(k in kinds for k in needed):
        return None
    start, stab = kinds.index(MilestoneType.close), kinds.index(MilestoneType.operation_stabilized)
    if stab < start:
        return None
    between = sum(int(d or 0) for _, d in steps[start + 1:stab])
    return max(365, 365 * hold_years - between)


def fit_seeded_hold(milestones: list[Any], hold_years: int | None) -> None:
    """Set a new deal's seeded stabilized step (FOLLOWUPS 304 follow-on) so
    the sale lands a financing template's ``hold_years`` after closing, with
    the deal type's default steps between. The timeline step keeps it."""
    if not hold_years:
        return
    rows = sorted(milestones, key=lambda m: m.sequence_order or 0)
    days = hold_stabilized_days([(m.milestone_type, m.duration_days) for m in rows], hold_years)
    if days is None:
        return
    for m in rows:
        if str(getattr(m.milestone_type, "value", m.milestone_type)) == MilestoneType.operation_stabilized.value:
            m.duration_days = days


async def lay_timeline(
    session: AsyncSession, project: Project, user: Any, deal_type: str, offer_date: date,
    hold_years: int | None = None,
) -> None:
    """Replace the project's timeline with the default one from the offer date, approved."""
    from app.settings.resolver import resolve_timeline_defaults  # noqa: PLC0415

    defaults: dict[str, dict] = {}
    if user is not None and user.org_id is not None:
        defaults = (await resolve_timeline_defaults(user.id, user.org_id, session)).get(deal_type, {})
    await clear_project_timeline(session, project.id)
    await create_milestone_chain(session, project.id, timeline_specs(defaults, deal_type, offer_date, hold_years))
    project.timeline_approved = True
    session.add(project)


def om_rows(om_result: dict | None) -> tuple[list[dict], list[dict] | None]:
    """The checked OM lines as the import step's kept rows (units, expenses).

    Expenses None (the set has no expense lines and no printed total): the
    deal's OpEx is left alone. ``[]``: there were lines, all unticked."""
    if not om_result:
        return [], None
    units = [{
        "name": u.get("name"),
        "count": u.get("count") or 0,
        "sqft": u.get("avg_sqft") or 0,
        "rent": u.get("avg_monthly_rent") or 0,
        "market_rent": "",
        "mode": u.get("mode") or "unit",
        "stream_type": u.get("stream_type") or "residential_rent",
        "made": u.get("made") or "",
    } for u in om_result.get("unit_types") or []]
    expenses = [{
        "orig_label": e.get("original_label") or "",
        "label": e.get("mapped_category") or "Other",
        "amount": e.get("annual_amount") or 0,
    } for e in om_result.get("expense_lines") or [] if e.get("is_operating_expense", True)]
    return units, (expenses if om_result.get("expense_lines") is not None else None)


async def deals_to_join(session: AsyncSession, user: Any, limit: int = 60) -> list[dict]:
    """The organization's active deals an OM can join as another property,
    newest first: ``{"id", "name", "properties"}``."""
    from sqlalchemy import func  # noqa: PLC0415

    from app.models.deal import Deal, Scenario  # noqa: PLC0415

    if user is None or user.org_id is None:
        return []
    rows = (await session.execute(
        select(Scenario.id, Deal.name, func.count(Project.id))
        .join(Deal, Deal.id == Scenario.deal_id)
        .join(Project, Project.scenario_id == Scenario.id)
        .where(Deal.org_id == user.org_id, Deal.status == "active", Scenario.is_active.is_(True))
        .group_by(Scenario.id, Deal.name, Scenario.created_at)
        .order_by(Scenario.created_at.desc())
        .limit(limit)
    )).all()
    return [{"id": sid, "name": name, "properties": int(count)} for sid, name, count in rows]


async def org_deal(session: AsyncSession, user: Any, raw: str) -> Any | None:
    """The deal named by a form value, if it is one of the user's organization's."""
    from app.models.deal import Deal, Scenario  # noqa: PLC0415

    try:
        scenario_id = UUID(str(raw).strip())
    except (ValueError, AttributeError):
        return None
    scenario = await session.get(Scenario, scenario_id)
    if scenario is None or user is None:
        return None
    deal = await session.get(Deal, scenario.deal_id)
    if deal is None or deal.org_id != user.org_id:
        return None
    return scenario


async def add_to_deal(
    session: AsyncSession,
    *,
    deal: Any,
    opportunity: Any,
    user: Any,
    name: str,
    deal_type: str,
    offer_date: date,
    om_result: dict | None,
    acquisition_cost: Any,
) -> Project | str:
    """The OM as another property of ``deal``, sharing every source the deal
    has. Returns the new property, or an error text."""
    from app.api.routers.ui_wizards import ensure_operating_reserve_line, seed_standard_opex  # noqa: PLC0415
    from app.models.deal import ProjectType  # noqa: PLC0415
    from app.services import replacement_reserve  # noqa: PLC0415
    from app.services.deal_property import MAX_PROPERTIES, add_property, property_count  # noqa: PLC0415
    from app.services.proforma_lines import write_proforma_lines  # noqa: PLC0415

    if await property_count(session, deal.id) >= MAX_PROPERTIES:
        return f"That deal already has {MAX_PROPERTIES} properties, the most a deal can hold."
    try:
        project_type = ProjectType(deal_type)
    except ValueError:
        project_type = ProjectType.acquisition
    project = await add_property(
        session, deal=deal, opportunity=opportunity, user=user, name=name,
        project_type=project_type, acquisition_cost=acquisition_cost,
        shared_ids=None, seed_timeline=False, inherit_assumptions=True,
    )
    await lay_timeline(session, project, user, deal_type, offer_date)
    units, expenses = om_rows(om_result)
    if units or expenses is not None:
        await write_proforma_lines(
            session, project.id, user, unit_rows=units, rent_type="in_place", expense_rows=expenses,
        )
    else:
        # No rent roll in the OM: the unit count it states, so per-unit figures are not zero.
        await replacement_reserve.set_unit_count(session, project.id, int(getattr(opportunity, "units", 0) or 0))
    await replacement_reserve.take_balance(session, project.id, (om_result or {}).get("reserve_balance"))
    await ensure_operating_reserve_line(session, project.id)
    await seed_standard_opex(session, project.id)
    await session.flush()
    return project


async def build_rest(
    session: AsyncSession,
    *,
    scenario: Any,
    project: Project,
    user: Any,
    deal_type: str,
    offer_date: date,
    om_result: dict | None,
    hold_years: int | None = None,
) -> str | None:
    """Steps 2-4 above, after the template (applied before the equity preload).
    ``hold_years`` is the template's own hold, if it sets one.
    Returns an error text from Deal Setup, or None."""
    from app.api.routers.ui_wizards import finish_deal_setup  # noqa: PLC0415
    from app.services.proforma_lines import write_proforma_lines  # noqa: PLC0415

    await lay_timeline(session, project, user, deal_type, offer_date, hold_years)
    units, expenses = om_rows(om_result)
    if units or expenses is not None:
        await write_proforma_lines(
            session, project.id, user, unit_rows=units, rent_type="in_place", expense_rows=expenses,
        )
    # A reserve balance sold with the property starts its reserve account.
    from app.services import replacement_reserve  # noqa: PLC0415

    await replacement_reserve.take_balance(session, project.id, (om_result or {}).get("reserve_balance"))
    await session.flush()
    error = await finish_deal_setup(session, scenario, user, {})
    if error is None:
        # A saved template's sources come without a junction row, and the
        # engine only attaches them itself when the property has none at
        # all. With an automatic loan beside them (which has one) they were
        # left out of the deal, and a stand-in owner took their place.
        from app.services.deal_property import attach_unattached  # noqa: PLC0415

        await session.flush()
        await attach_unattached(session, scenario.id, project.id)
    return error


# --- every set of numbers the OM prints (FOLLOWUPS 268 slice 3) -------------
#
# Steph 12-13: the sets not picked are kept as alternate scenarios on the
# deal. Each is the builder's variant copy of the finished deal (same
# financing, timeline and setup), with that set's own lines written on it,
# so the variant tabs compare them.

#: Where the step-by-step path parks the other sets until Deal Setup finishes.
_PARKED = "proforma:scenario:{}:om_alternates"
_PARKED_TTL = 7 * 86_400


async def make_alternate(session: AsyncSession, source: Any, user: Any, *, name: str,
                         om_result: dict) -> Any:
    """One alternate scenario: ``source`` copied, then ``om_result``'s unit
    mix, income and OpEx written over the copy's (as the import step writes
    them), the standard OpEx and the operating reserve put back. Not committed."""
    from app.api.routers.ui_model_builder import copy_scenario  # noqa: PLC0415
    from app.api.routers.ui_wizards import ensure_operating_reserve_line, seed_standard_opex  # noqa: PLC0415
    from app.services.proforma_lines import write_proforma_lines  # noqa: PLC0415

    copy = await copy_scenario(session, source, name=name[:120], user=user)
    projects = list((await session.execute(
        select(Project).where(Project.scenario_id == copy.id).order_by(Project.created_at)
    )).scalars())
    for project in projects[:1]:
        units, expenses = om_rows(om_result)
        await write_proforma_lines(
            session, project.id, user, unit_rows=units, rent_type="in_place", expense_rows=expenses,
        )
        await seed_standard_opex(session, project.id)
        await ensure_operating_reserve_line(session, project.id)
    await session.flush()
    return copy


def alternate_name(name: str) -> str:
    """An alternate scenario's name: the set's heading as printed, marked as the OM's."""
    return f"{(name or 'Other set').strip()} (OM)"


async def make_alternates(session: AsyncSession, source: Any, user: Any,
                          alternates: list[dict]) -> list[Any]:
    """Every ``{"name", "result"}`` as an alternate scenario of ``source``."""
    out = []
    for alt in alternates:
        out.append(await make_alternate(session, source, user, name=alternate_name(alt["name"]),
                                        om_result=alt["result"]))
    return out


def park_alternates(r: Any, scenario_id: UUID, alternates: list[dict]) -> None:
    """The step-by-step path: keep the other sets until Deal Setup finishes."""
    import json  # noqa: PLC0415

    r.set(_PARKED.format(scenario_id),
          json.dumps([{"name": a["name"], "result": a["result"]} for a in alternates]), ex=_PARKED_TTL)


async def make_parked_alternates(session: AsyncSession, scenario: Any, user: Any, r: Any) -> list[Any]:
    """When Deal Setup finishes: the parked sets as alternate scenarios,
    carrying the financing and timeline set in the wizard. Not committed.

    The copies are made in a savepoint and the parked sets are let go only
    once they are all made, so running Deal Setup again does not copy again.
    When a copy fails the savepoint is rolled back, the sets stay parked (the
    next Deal Setup tries again) and the error is raised for the caller to
    tell Steph. Redis down: nothing can be read, nothing is lost: []."""
    import json  # noqa: PLC0415
    import logging  # noqa: PLC0415

    key = _PARKED.format(scenario.id)
    try:
        raw = r.get(key)
    except Exception:  # Redis down
        return []
    if not raw:
        return []
    try:
        alternates = [a for a in json.loads(raw) if isinstance(a, dict) and a.get("result")]
    except ValueError:
        return []
    async with session.begin_nested():  # a half-made copy is rolled back
        made = await make_alternates(session, scenario, user, alternates)
    try:
        r.delete(key)
    except Exception as exc:  # made; only a later Deal Setup could copy again
        logging.getLogger(__name__).warning("OM alternates for %s made but still parked: %s", scenario.id, exc)
    return made
