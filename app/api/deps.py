"""FastAPI dependencies for database access and header-based identity."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db as db_get_db
from app.models.org import User


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield the shared async database session dependency."""
    async for session in db_get_db():
        yield session


async def get_current_user_id(
    request: Request,
    x_user_id: Annotated[str | None, Header(alias="X-User-ID")] = None,
) -> UUID:
    """Return the caller's user UUID, or 401.

    Sources, in order:
    1. ``request.state.user_id`` — pinned by the auth middleware from the
       signed session cookie (or, for API-key callers on non-/api paths, from
       the X-User-ID header).
    2. The X-User-ID header — trusted ONLY when the request carried a valid
       X-API-Key (``request.state.auth_via == "api_key"``: MCP, scripts).
       From anyone else the header is ignored; it is attacker-settable.
    3. The signed session cookie.
    """
    candidate = getattr(request.state, "user_id", None)
    if not candidate and getattr(request.state, "auth_via", None) == "api_key":
        candidate = x_user_id
    if candidate:
        try:
            return UUID(str(candidate))
        except ValueError as exc:  # pragma: no cover
            raise HTTPException(status_code=400, detail="Invalid X-User-ID header") from exc

    # Browser HTMX requests carry a signed session cookie instead of the header.
    from app.api.auth import COOKIE_NAME, decode_session_token
    token = request.cookies.get(COOKIE_NAME)
    if token:
        uid = decode_session_token(token)
        if uid is not None:
            return uid

    raise HTTPException(status_code=401, detail="Authentication required")


# scope="function": the commit runs before the response is sent. FastAPI's
# default ("request") runs it after, so a caller could read the old rows right
# after a 200 (a deal still marked "has edits" after its compute, CI
# 2026-12-24), and a save that failed at the commit still answered 200.
# So a streamed body must be built before the route returns, never read from
# the session while it streams.
DBSession = Annotated[AsyncSession, Depends(get_db, scope="function")]
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


async def get_current_user(user_id: CurrentUserId, session: DBSession) -> User:
    """Resolve the caller's identity to a ``User`` row that exists, or 401.

    ``get_current_user_id`` only checks that the X-User-ID header (or session
    cookie) is shaped like a UUID. A route that writes that id into a column
    with a foreign key to ``users`` must depend on this instead: an unknown id
    otherwise reaches the INSERT/UPDATE and surfaces as an unhandled 500. 401
    matches ``get_current_user_id`` (no identity) and the settings router's
    ``_get_user_or_401`` (identity that names no user).
    """
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user


async def get_verified_user_id(user: Annotated[User, Depends(get_current_user)]) -> UUID:
    """The caller's user id, guaranteed to name an existing ``users`` row."""
    return user.id


CurrentUser = Annotated[User, Depends(get_current_user)]
VerifiedUserId = Annotated[UUID, Depends(get_verified_user_id)]


async def _owning_org(session: AsyncSession, name: str, record_id: UUID) -> UUID | None:
    """The org that owns the record a path parameter names, or None when the id
    matches nothing (the route then gives its own 404).

    Some parameter names are historical and stand for either of two tables:
    ``deal_id`` is a Deal or a Scenario, ``project_id`` a Project or an
    Opportunity. ``scenario_id`` is a sensitivity sweep; a listing is an
    Opportunity. Ids are UUIDs, so at most one table matches.
    """
    from app.models.deal import Deal, Scenario
    from app.models.opportunity import Opportunity
    from app.models.portfolio import Portfolio
    from app.models.project import Project
    from app.models.scenario import Sensitivity

    async def deal_org(deal_id: UUID | None) -> UUID | None:
        deal = await session.get(Deal, deal_id) if deal_id else None
        return deal.org_id if deal else None

    async def scenario_org(scenario_id: UUID | None) -> UUID | None:
        scenario = await session.get(Scenario, scenario_id) if scenario_id else None
        return await deal_org(scenario.deal_id) if scenario else None

    if name == "org_id":
        return record_id
    if name == "portfolio_id":
        portfolio = await session.get(Portfolio, record_id)
        return portfolio.org_id if portfolio else None
    if name == "scenario_id":
        sweep = await session.get(Sensitivity, record_id)
        return await scenario_org(sweep.scenario_id) if sweep else None
    if name == "model_id":
        return await scenario_org(record_id)
    if name == "deal_id":
        return await scenario_org(record_id) or await deal_org(record_id)
    if name == "project_id":
        project = await session.get(Project, record_id)
        if project is not None:
            return await scenario_org(project.scenario_id)
    opportunity = await session.get(Opportunity, record_id)
    return opportunity.org_id if opportunity else None


_OWNED_PATH_PARAMS = (
    "model_id", "deal_id", "project_id", "opportunity_id", "opp_id", "listing_id",
    "scenario_id", "portfolio_id", "org_id",
)


async def get_org_limit(request: Request, session: DBSession) -> UUID | None:
    """The one org this caller may see, or None when the caller has no limit.

    Only session callers are limited. The X-API-Key (MCP, scripts) is the
    operator's own key and reaches every org. A signed-in user without an org
    gets the nil UUID, which no row carries, so they see nothing.
    """
    if not settings.org_isolation_enabled:
        return None
    if getattr(request.state, "auth_via", None) != "session":
        return None
    user = await session.get(User, UUID(str(request.state.user_id)))
    return (user.org_id if user else None) or UUID(int=0)


OrgLimit = Annotated[UUID | None, Depends(get_org_limit)]


async def require_own_deal(
    request: Request, session: DBSession, org_limit: OrgLimit
) -> None:
    """Router-level guard: a signed-in user reaches only their own org's deals.

    Answers 404 when a record named in the path belongs to another org, so a
    foreign id looks the same as an unknown one. Sits on the router, so a new
    route is covered without remembering to ask.

    An opportunity nobody owns is a market listing every org may open; a route
    that lists the deals on one must narrow them by ``OrgLimit`` itself.
    A guest share link (/d/, /share/) is opened by its secret slug, whoever is
    signed in.
    """
    if org_limit is None or request.url.path.startswith(("/d/", "/share/")):
        return
    for name in _OWNED_PATH_PARAMS:
        raw = request.path_params.get(name)
        if raw is None:
            continue
        try:
            record_id = UUID(str(raw))
        except ValueError:
            continue  # the route's own validation answers
        owner = await _owning_org(session, name, record_id)
        if owner is not None and owner != org_limit:
            raise HTTPException(status_code=404, detail="Not found")


__all__ = [
    "CurrentUser",
    "CurrentUserId",
    "DBSession",
    "OrgLimit",
    "VerifiedUserId",
    "get_current_user",
    "get_current_user_id",
    "get_db",
    "get_org_limit",
    "get_verified_user_id",
    "require_own_deal",
]
