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


DBSession = Annotated[AsyncSession, Depends(get_db)]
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
    Opportunity. Ids are UUIDs, so at most one of them matches.
    """
    from app.models.deal import Deal, Scenario
    from app.models.opportunity import Opportunity
    from app.models.project import Project

    async def deal_org(deal_id: UUID | None) -> UUID | None:
        deal = await session.get(Deal, deal_id) if deal_id else None
        return deal.org_id if deal else None

    async def scenario_org(scenario_id: UUID | None) -> UUID | None:
        scenario = await session.get(Scenario, scenario_id) if scenario_id else None
        return await deal_org(scenario.deal_id) if scenario else None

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


_DEAL_PATH_PARAMS = ("model_id", "deal_id", "project_id", "opportunity_id")


async def require_own_deal(request: Request, session: DBSession) -> None:
    """Router-level guard: a signed-in user reaches only their own org's deals.

    Answers 404 when a deal, scenario, project or opportunity named in the path
    belongs to another org, so a foreign id looks the same as an unknown one.
    Sits on the router, so a new route is covered without remembering to ask.

    Only session callers are checked. The X-API-Key (MCP, scripts) is the
    operator's own key and reaches every org. A guest share link (/d/, /share/)
    is opened by its secret slug, whoever is signed in.
    """
    if not settings.org_isolation_enabled:
        return
    if getattr(request.state, "auth_via", None) != "session":
        return
    if request.url.path.startswith(("/d/", "/share/")):
        return
    user_org: UUID | None = None
    for name in _DEAL_PATH_PARAMS:
        raw = request.path_params.get(name)
        if raw is None:
            continue
        try:
            record_id = UUID(str(raw))
        except ValueError:
            continue  # the route's own validation answers
        owner = await _owning_org(session, name, record_id)
        if owner is None:
            continue
        if user_org is None:
            user = await session.get(User, UUID(str(request.state.user_id)))
            user_org = user.org_id if user else None
        if user_org != owner:
            raise HTTPException(status_code=404, detail="Not found")


__all__ = [
    "CurrentUser",
    "CurrentUserId",
    "DBSession",
    "VerifiedUserId",
    "get_current_user",
    "get_current_user_id",
    "get_db",
    "get_verified_user_id",
    "require_own_deal",
]
