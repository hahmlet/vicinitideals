"""User-related API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import DBSession, OrgLimit, require_own_deal
from app.models.org import Organization, User
from app.schemas.org import UserRead

router = APIRouter(tags=["users"], dependencies=[Depends(require_own_deal)])


@router.get("/users", response_model=list[UserRead])
async def list_all_users(session: DBSession, org_limit: OrgLimit) -> list[User]:
    stmt = select(User).order_by(User.name.asc())
    if org_limit is not None:
        stmt = stmt.where(User.org_id == org_limit)
    result = await session.execute(stmt)
    return list(result.scalars())


@router.get("/orgs/{org_id}/users", response_model=list[UserRead])
async def list_org_users(org_id: UUID, session: DBSession) -> list[User]:
    organization = await session.get(Organization, org_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")

    result = await session.execute(
        select(User).where(User.org_id == org_id).order_by(User.name.asc())
    )
    return list(result.scalars())
