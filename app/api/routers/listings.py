"""Listing ingestion and conversion endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_, select

from app.api.deps import CurrentUser, DBSession, OrgLimit
from app.models.opportunity import Opportunity
from app.models.org import User
from app.schemas.project import ProjectRead, ScrapedListingRead

ScrapedListing = Opportunity

router = APIRouter(tags=["listings"])


class ListingConvertRequest(BaseModel):
    name: str | None = None
    org_id: UUID | None = None


@router.get("/listings", response_model=list[ScrapedListingRead])
async def list_scraped_listings(
    session: DBSession,
    org_limit: OrgLimit,
    is_new: bool | None = Query(default=None),
    matches_criteria: bool | None = Query(default=None),
) -> list[Opportunity]:
    stmt = select(Opportunity).order_by(Opportunity.last_seen_at.desc())
    if org_limit is not None:
        stmt = stmt.where(or_(Opportunity.org_id == org_limit, Opportunity.org_id.is_(None)))
    if is_new is not None:
        stmt = stmt.where(Opportunity.is_new == is_new)
    if matches_criteria is not None:
        stmt = stmt.where(Opportunity.matches_saved_criteria == matches_criteria)

    result = await session.execute(stmt)
    return list(result.scalars())


@router.post(
    "/listings/{listing_id}/convert",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
)
async def convert_listing_to_project(
    listing_id: UUID,
    payload: ListingConvertRequest,
    session: DBSession,
    current_user: CurrentUser,
    org_limit: OrgLimit,
) -> Opportunity:
    listing = await session.get(Opportunity, listing_id)
    if listing is None or (org_limit is not None and listing.org_id not in (None, org_limit)):
        raise HTTPException(status_code=404, detail="Listing not found")

    # Listing IS the opportunity — already promoted if org_id is set
    if listing.org_id is not None:
        return listing

    org_id = org_limit or payload.org_id or current_user.org_id

    listing.org_id = org_id
    listing.name = payload.name or listing.address_normalized or listing.address_raw or f"{listing.source.title()} listing"
    listing.opp_status = "hypothetical"
    listing.project_category = "proposed"
    listing.promotion_source = "manual"
    listing.created_by_user_id = current_user.id
    listing.is_new = False
    await session.flush()
    await session.refresh(listing)
    return listing
