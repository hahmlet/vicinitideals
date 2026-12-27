"""Email ingest routes: webhook endpoint, inbox list, side-by-side review UI."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app.api.deps import DBSession, CurrentUserId
from app.config import settings

logger = logging.getLogger(__name__)

# Reject webhooks with timestamps more than 5 minutes off (Svix default)
_WEBHOOK_TOLERANCE_SECONDS = 300

def _can_view_debug_log(user_email: str | None) -> bool:
    """Debug-log download is gated to the operator email configured via
    EMAIL_INGEST_DEBUG_EMAIL — feature only meaningful for the person
    triaging AI extraction failures. Unset ⇒ nobody."""
    allowed = (settings.email_ingest_debug_email or "").strip().lower()
    return bool(allowed) and (user_email or "").lower() == allowed

# ---------------------------------------------------------------------------
# Template setup (same dir as ui.py)
# ---------------------------------------------------------------------------
_PACKAGE_DIR = Path(__file__).resolve().parent.parent.parent
_TEMPLATES_DIR = _PACKAGE_DIR / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))

# ---------------------------------------------------------------------------
# Two routers: api_router gets /api prefix via ROUTERS; ui_router has no prefix
# ---------------------------------------------------------------------------
router = APIRouter(tags=["email-ingest"], include_in_schema=False)
ui_router = APIRouter(include_in_schema=False)


# ===========================================================================
# API routes (mounted at /api/...)
# ===========================================================================

@router.post("/email-ingest", status_code=status.HTTP_200_OK)
async def receive_inbound_email(
    request: Request,
    session: DBSession,
) -> dict[str, Any]:
    """Resend inbound webhook. Verifies Svix signature, stores email metadata, queues Celery task to fetch full content."""
    raw_body = await request.body()
    _verify_svix_signature(request, raw_body)

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON") from exc

    if payload.get("type") != "email.received":
        return {"status": "ignored", "reason": "event type not email.received"}

    data = payload.get("data") or {}
    resend_email_id = data.get("email_id")
    if not resend_email_id:
        raise HTTPException(status_code=400, detail="Missing email_id")

    from app.models.email_ingest import InboundEmail, InboundEmailStatus
    from app.models.org import Organization

    if settings.inbound_email_org_id is not None:
        org = await session.get(Organization, settings.inbound_email_org_id)
        if org is None:
            raise HTTPException(status_code=500, detail="INBOUND_EMAIL_ORG_ID set but org not found")
    else:
        orgs = (await session.execute(select(Organization))).scalars().all()
        if len(orgs) != 1:
            raise HTTPException(
                status_code=500,
                detail=f"Set INBOUND_EMAIL_ORG_ID in .env — {len(orgs)} org(s) found",
            )
        org = orgs[0]

    # The address it was forwarded to picks the deal type (FOLLOWUPS 258).
    from app.services.om_presets import preset_for_recipients  # noqa: PLC0415

    recipients = data.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    preset = preset_for_recipients(recipients)

    email_row = InboundEmail(
        id=uuid.uuid4(),
        org_id=org.id,
        to_address=", ".join(str(r) for r in recipients) or None,
        preset=preset.value if preset is not None else None,
        sender_email=str(data.get("from") or ""),
        subject=data.get("subject") or None,
        raw_mime_b64=None,  # Fetched by Celery task via Resend API
        status=InboundEmailStatus.pending.value,
        proforma_task_ids=[],
        attachments_meta=data.get("attachments") or [],
    )
    session.add(email_row)
    await session.commit()
    await session.refresh(email_row)

    from app.api.queue_errors import (  # noqa: PLC0415
        BROKER_ERRORS,
        log_queue_unavailable,
        queue_unavailable_response,
    )
    from app.tasks.email_ingest import process_inbound_email  # noqa: PLC0415

    try:
        process_inbound_email.delay(str(email_row.id), resend_email_id)
    except BROKER_ERRORS as exc:
        # Resend retries a non-2xx webhook. Drop the row so the retry is not
        # a duplicate, and answer 503 so the retry happens at all.
        log_queue_unavailable(request, exc)
        await session.delete(email_row)
        await session.commit()
        return queue_unavailable_response(request)

    return {"status": "accepted", "id": str(email_row.id)}


def _verify_svix_signature(request: Request, body: bytes) -> None:
    """Verify Resend (Svix) webhook signature using HMAC-SHA256.

    Raises 403 if signature invalid, secret unset, or timestamp out of tolerance.
    """
    secret = settings.resend_webhook_secret
    if not secret:
        raise HTTPException(status_code=403, detail="Webhook secret not configured")

    svix_id = request.headers.get("svix-id", "")
    svix_timestamp = request.headers.get("svix-timestamp", "")
    svix_signature = request.headers.get("svix-signature", "")
    if not (svix_id and svix_timestamp and svix_signature):
        raise HTTPException(status_code=403, detail="Missing Svix headers")

    try:
        ts = int(svix_timestamp)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Invalid timestamp") from exc
    if abs(time.time() - ts) > _WEBHOOK_TOLERANCE_SECONDS:
        raise HTTPException(status_code=403, detail="Timestamp out of tolerance")

    # Strip "whsec_" prefix if present, then base64-decode the key
    secret_key = secret.removeprefix("whsec_")
    try:
        key_bytes = base64.b64decode(secret_key)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Malformed webhook secret") from exc

    signed_payload = f"{svix_id}.{svix_timestamp}.".encode() + body
    expected_sig = base64.b64encode(
        hmac.new(key_bytes, signed_payload, hashlib.sha256).digest()
    ).decode()

    # Header format: "v1,sig1 v1,sig2" — any version-prefixed match wins
    provided_sigs = [s.split(",", 1)[1] for s in svix_signature.split() if "," in s]
    if not any(hmac.compare_digest(expected_sig, sig) for sig in provided_sigs):
        raise HTTPException(status_code=403, detail="Invalid signature")


@router.post("/email-suggestions/{suggestion_id}/accept")
async def accept_suggestion(
    suggestion_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Mark a suggestion as accepted. Returns updated suggestion row HTML."""
    return await _set_suggestion(suggestion_id, True, current_user_id, session)


@router.post("/email-suggestions/{suggestion_id}/reject")
async def reject_suggestion(
    suggestion_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Mark a suggestion as rejected. Returns updated suggestion row HTML."""
    return await _set_suggestion(suggestion_id, False, current_user_id, session)


async def _set_suggestion(
    suggestion_id: uuid.UUID,
    accepted: bool,
    current_user_id: uuid.UUID,
    session: Any,
) -> HTMLResponse:
    from app.models.email_ingest import EmailDealSuggestion, InboundEmail

    suggestion = await session.get(EmailDealSuggestion, suggestion_id)
    if suggestion is None:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    email_row = await session.get(InboundEmail, suggestion.inbound_email_id)
    user_org = await _get_user_org(session, current_user_id)
    if email_row is None or email_row.org_id != user_org:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    suggestion.accepted = accepted
    await session.commit()

    accepted_class = "active" if accepted else ""
    return HTMLResponse(
        f'<div class="suggestion-row" id="suggestion-{suggestion_id}" '
        f'style="opacity:{0.6 if not accepted else 1}">'
        f'<div class="suggestion-label">{suggestion.field_path.replace("_", " ").title()}</div>'
        f'<div class="suggestion-value">{suggestion.suggested_value or "—"}</div>'
        f'<div class="suggestion-actions">'
        f'<span class="chip chip-accept {accepted_class}">{"✓ Accepted" if accepted else "✓ Accept"}</span>'
        f'</div></div>'
    )


# ===========================================================================
# UI routes (no /api prefix)
# ===========================================================================

@ui_router.get("/ui/email-inbox", response_class=HTMLResponse)
async def email_inbox(
    request: Request,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """The OM inbox: one row per OM job, and a drop box for a batch of PDFs.

    A job is a forwarded email, an upload, or one property split out of
    either (FOLLOWUPS 272); the split email or upload itself is not a row.
    """
    from app.api.routers.ui_helpers import _base_ctx, _get_counts  # noqa: PLC0415
    from app.models.org import User

    user = await session.get(User, current_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    dedup_count, conflicts_count = await _get_counts(session)
    jobs = await _board_jobs(session, user.org_id)

    ctx = _base_ctx(user, dedup_count, "email_inbox", conflicts_count=conflicts_count)
    ctx.update(_board_ctx(jobs, user.email))
    return templates.TemplateResponse(request, "email_inbox.html", ctx)


@ui_router.get("/ui/email-inbox/rows", response_class=HTMLResponse)
async def email_inbox_rows(
    request: Request,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """The board's table alone, for its refresh while anything is reading."""
    from app.models.org import User

    user = await session.get(User, current_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    jobs = await _board_jobs(session, user.org_id)
    return templates.TemplateResponse(request, "partials/om_board_rows.html", _board_ctx(jobs, user.email))


def _board_ctx(jobs: list[dict], user_email: str | None) -> dict[str, Any]:
    from app.services.om_batch import MAX_FILES, busy  # noqa: PLC0415

    return {
        "jobs": jobs,
        "board_busy": busy([j["status"] for j in jobs]),
        "max_files": MAX_FILES,
        "can_view_debug_log": _can_view_debug_log(user_email),
    }


async def _board_jobs(session: Any, org_id: Any, limit: int = 200) -> list[dict]:
    """One dict per OM job for the board, newest first."""
    from app.models.email_ingest import EmailDealSuggestion, InboundEmail
    from app.services.om_batch import job_status, sent_on  # noqa: PLC0415
    from app.services.om_checks import summarize  # noqa: PLC0415
    from app.services.om_delete import can_delete  # noqa: PLC0415
    from app.services.om_duplicates import older_files  # noqa: PLC0415
    from app.services.om_merge import find_seen  # noqa: PLC0415

    rows = (await session.execute(
        select(InboundEmail)
        .where(InboundEmail.org_id == org_id, InboundEmail.status.not_in(["split", "merged", "deleted"]))
        .order_by(InboundEmail.received_at.desc(), InboundEmail.subject)
        .limit(limit)
    )).scalars().all()
    ids = [r.id for r in rows]
    parent_ids = {r.parent_id for r in rows if r.parent_id}
    parents = {}
    if parent_ids:
        parents = {p.id: p for p in (await session.execute(
            select(InboundEmail).where(InboundEmail.id.in_(parent_ids))
        )).scalars().all()}
    # A repeat shows what the first one read (FOLLOWUPS 275).
    first_ids = {r.duplicate_of_id for r in rows if r.status == "duplicate" and r.duplicate_of_id}
    firsts = {}
    if first_ids:
        firsts = {f.id: f for f in (await session.execute(
            select(InboundEmail).where(InboundEmail.id.in_(first_ids))
        )).scalars().all()}
        ids = list({*ids, *first_ids})
    found: dict[Any, dict[str, str]] = {i: {} for i in ids}
    if ids:
        for sug in (await session.execute(
            select(EmailDealSuggestion).where(
                EmailDealSuggestion.inbound_email_id.in_(ids),
                EmailDealSuggestion.field_path.in_(["address", "acquisition_cost"]),
            )
        )).scalars().all():
            value = sug.suggested_value or sug.printed_value
            if value:
                found[sug.inbound_email_id].setdefault(sug.field_path, value)

    matches = await find_seen(session, org_id, rows)
    jobs = []
    for r in rows:
        first = firsts.get(r.duplicate_of_id) if r.status == "duplicate" else None
        seen = found[first.id if first is not None else r.id]
        view = summarize(r.om_checks)
        label, tone = job_status(r.status, view)
        files = [m.get("filename") or "file" for m in (r.attachments_meta or [])
                 if not m.get("superseded") and not m.get("from_merge")]
        parent = parents.get(r.parent_id)
        price = seen.get("acquisition_cost")
        try:
            price_text = "${:,.0f}".format(float(price)) if price else ""
        except ValueError:
            price_text = price or ""
        origin = parent or r
        jobs.append({
            "id": r.id,
            "title": seen.get("address") or r.subject or (files[0] if files else "(no subject)"),
            "subtitle": r.subject if seen.get("address") and r.subject else "",
            "price": price_text,
            "status": r.status,
            "label": label,
            "tone": tone,
            "checks": f"{view['tied']}/{view['run']}" if view and view["run"] else "",
            # Sets of numbers the OM prints, when more than one (268 slice 3).
            "sets": len((r.om_models or {}).get("models") or []),
            "missing": (view or {}).get("missing") or [],
            "error": r.error_message if r.status in ("failed", "duplicate") else "",
            "files": files,
            "older": older_files(r.attachments_meta),
            "first_sent": sent_on(first) if first is not None else "",
            "seen": _seen_view(matches.get(r.id)),
            "merged_rows": [_merged_view(m) for m in (r.merge_info or {}).get("rows") or []],
            "merged_deal": bool((r.merge_info or {}).get("deal")),
            "first_is_deal": first is not None and first.opportunity_id is not None,
            "first_url": (
                "" if first is None or first.status == "deleted"
                else f"/opportunities/{first.opportunity_id}" if first.opportunity_id
                else f"/ui/deals/email/{first.id}/review"
            ),
            "can_delete": can_delete(r),
            "source": origin.source or "email",
            "batch": (origin.subject or "(no subject)") if parent else "",
            "sender": r.sender_email,
            "received_at": r.received_at,
        })
    return jobs


def _seen_view(seen: Any) -> dict | None:
    """The "Seen before" line of a row, or None (``om_merge.find_seen``)."""
    from app.services.om_merge import _money  # noqa: PLC0415

    if seen is None:
        return None
    return {
        "kind": seen.kind,
        "when": f"{seen.when:%b} {seen.when.day}" if seen.when else "earlier",
        "price": _money(seen.price) if seen.price else "",
        "id": seen.id,
    }


def _merged_view(entry: dict) -> dict:
    from datetime import datetime

    sent = entry.get("sent")
    at = datetime.fromisoformat(sent) if sent else None
    return {"when": f"{at:%b} {at.day}" if at else "earlier", "what": entry.get("what") or []}


@ui_router.post("/ui/deals/email/{inbound_email_id}/read-anyway", response_class=HTMLResponse)
async def om_read_anyway(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Read an OM that was set aside as already sent (FOLLOWUPS 275)."""
    import redis as _redis  # type: ignore

    from app.api.queue_errors import BROKER_ERRORS, log_queue_unavailable  # noqa: PLC0415
    from app.models.email_ingest import InboundEmail
    from app.models.org import User
    from app.tasks.email_ingest import read_om_job  # noqa: PLC0415

    user = await session.get(User, current_user_id)
    row = await session.get(InboundEmail, inbound_email_id, with_for_update=True)
    if user is None or row is None or row.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Email not found")
    if row.status == "duplicate":  # a second click finds it already queued
        r = _redis.from_url(settings.redis_url, decode_responses=False)
        if all(r.get(f"proforma:{t}:filename") for t in row.proforma_task_ids or []):
            row.status, row.error_message = "pending", None
            await session.commit()
            try:
                read_om_job.delay(str(row.id))
            except BROKER_ERRORS as exc:
                log_queue_unavailable(request, exc)
                row.status = "duplicate"
                row.error_message = "The reading queue is down; try again in a few minutes."
                await session.commit()
        else:
            row.error_message = "The file is no longer held here. Send it again, then press Read anyway."
            await session.commit()
    jobs = await _board_jobs(session, user.org_id)
    return templates.TemplateResponse(request, "partials/om_board_rows.html", _board_ctx(jobs, user.email))


async def _om_job(session: Any, job_id: uuid.UUID, current_user_id: uuid.UUID) -> tuple[Any, Any]:
    """(user, job) for a merge route, the job locked; 404 outside the org."""
    from app.models.email_ingest import InboundEmail
    from app.models.org import User

    user = await session.get(User, current_user_id)
    row = await session.get(InboundEmail, job_id, with_for_update=True)
    if user is None or row is None or row.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Email not found")
    return user, row


async def _board_response(
    request: Request, session: Any, user: Any, *, undo: dict | None = None,
) -> HTMLResponse:
    """The table; with ``undo``, also the "Deleted ... Undo" line ({} clears it)."""
    ctx = _board_ctx(await _board_jobs(session, user.org_id), user.email)
    if undo is not None:
        ctx["undo"] = undo
    return templates.TemplateResponse(request, "partials/om_board_rows.html", ctx)


@ui_router.post("/ui/deals/email/{inbound_email_id}/merge-row", response_class=HTMLResponse)
async def om_merge_row(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Fold the earlier row of the same property under this newer one."""
    from app.models.email_ingest import InboundEmail
    from app.services import om_merge  # noqa: PLC0415

    user, row = await _om_job(session, inbound_email_id, current_user_id)
    # Looked up again, not taken from the page: it may have become a deal.
    seen = (await om_merge.find_seen(session, user.org_id, [row])).get(row.id)
    if seen is not None and seen.kind == "row":
        older = await session.get(InboundEmail, seen.id, with_for_update=True)
        if older is not None and older.status == "pending_review":
            await om_merge.merge_row(session, row, older)
            await session.commit()
    return await _board_response(request, session, user)


@ui_router.post("/ui/deals/email/{inbound_email_id}/unmerge-row", response_class=HTMLResponse)
async def om_unmerge_row(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Put the last row folded under this one back on the board."""
    from app.services import om_merge  # noqa: PLC0415

    user, row = await _om_job(session, inbound_email_id, current_user_id)
    if row.status == "pending_review":
        await om_merge.unmerge_row(session, row)
        await session.commit()
    return await _board_response(request, session, user)


@ui_router.post("/ui/deals/email/{inbound_email_id}/delete", response_class=HTMLResponse)
async def om_delete_row(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Take an OM off the inbox; the reply offers Undo (FOLLOWUPS 283)."""
    from app.models.email_ingest import EmailDealSuggestion
    from app.services import om_delete  # noqa: PLC0415

    user, row = await _om_job(session, inbound_email_id, current_user_id)
    if not om_delete.can_delete(row):  # a second click, or it is being read
        return await _board_response(request, session, user)
    address = (await session.execute(
        select(EmailDealSuggestion.suggested_value).where(
            EmailDealSuggestion.inbound_email_id.in_([i for i in (row.id, row.duplicate_of_id) if i]),
            EmailDealSuggestion.field_path == "address",
            EmailDealSuggestion.suggested_value.is_not(None),
        ).limit(1)
    )).scalar_one_or_none()
    copy = await om_delete.delete_row(session, row)
    undo = {
        "id": row.id,
        "title": address or row.subject or "(no subject)",
        "has_copy": copy is not None,
        "has_deal": row.opportunity_id is not None,
        "has_merged": bool((row.merge_info or {}).get("rows")),
    }
    await session.commit()
    return await _board_response(request, session, user, undo=undo)


@ui_router.post("/ui/deals/email/{inbound_email_id}/restore", response_class=HTMLResponse)
async def om_restore_row(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Put a deleted OM back on the inbox."""
    from app.services import om_delete  # noqa: PLC0415

    user, row = await _om_job(session, inbound_email_id, current_user_id)
    om_delete.restore_row(row)
    await session.commit()
    return await _board_response(request, session, user, undo={})


async def _merge_target(
    session: Any, user: Any, row: Any, opp: str | None, project: str | None,
) -> tuple[Any, Any, list[dict]]:
    """(opportunity, chosen project, every version of the deal) to merge into.

    The deal is the one asked for, else the one this OM's property matched;
    the version is the one asked for, else the first made.
    """
    from app.models.deal import Scenario
    from app.models.opportunity import Opportunity
    from app.models.project import Project
    from app.services import om_merge  # noqa: PLC0415

    def _uuid(text: str | None) -> uuid.UUID | None:
        try:
            return uuid.UUID(str(text)) if text else None
        except ValueError:
            return None

    opp_id = _uuid(opp)
    if opp_id is None and row.status == "opportunity_created":
        opp_id = row.opportunity_id
    if opp_id is None:
        seen = (await om_merge.find_seen(session, user.org_id, [row])).get(row.id)
        opp_id = seen.id if seen is not None and seen.kind == "deal" else None
    opportunity = await session.get(Opportunity, opp_id) if opp_id else None
    if opportunity is None or opportunity.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="No deal found for this property")
    merged_here = (row.merge_info or {}).get("deal") and row.opportunity_id == opportunity.id
    if row.status == "deleted" or (row.status != "pending_review" and not merged_here):
        raise HTTPException(status_code=409, detail="This OM is not waiting to be merged")
    found = (await session.execute(
        select(Project, Scenario).join(Scenario, Scenario.id == Project.scenario_id)
        .where(Project.opportunity_id == opportunity.id).order_by(Project.created_at)
    )).all()
    if not found:
        raise HTTPException(status_code=404, detail="That deal has no model to merge into")
    want = _uuid(project)
    chosen = next((p for p, _ in found if p.id == want), found[0][0])
    versions = [{"project_id": p.id, "name": s.name, "current": p.id == chosen.id} for p, s in found]
    return opportunity, chosen, versions


async def _om_comparison(session: Any, user: Any, row: Any, opportunity: Any, project: Any) -> Any:
    """The OM beside the deal, at the organization's occupancy and management fee."""
    from app.services.management_fee import standard_pct  # noqa: PLC0415
    from app.services.om_merge import compare  # noqa: PLC0415
    from app.settings.resolver import stabilized_occupancy  # noqa: PLC0415

    return await compare(
        session, row, opportunity, project,
        occupancy=await stabilized_occupancy(user, session),
        management_pct=await standard_pct(session, user.id, user.org_id),
    )


async def _merge_page(
    request: Request, session: Any, user: Any, row: Any, opp: str | None, project: str | None,
    *, moved: bool = False,
) -> HTMLResponse:
    from app.api.routers.ui_helpers import _base_ctx, _get_counts  # noqa: PLC0415
    from app.services import om_merge  # noqa: PLC0415
    from app.services.om_batch import sent_on  # noqa: PLC0415

    opportunity, chosen, versions = await _merge_target(session, user, row, opp, project)
    comparison = await _om_comparison(session, user, row, opportunity, chosen)
    dedup_count, conflicts_count = await _get_counts(session)
    ctx = _base_ctx(user, dedup_count, "email_inbox", conflicts_count=conflicts_count)
    ctx.update({
        "email": row,
        "sent": sent_on(row),
        "opportunity": opportunity,
        "project": chosen,
        "versions": versions,
        "cmp": comparison,
        "sections": [(key, title, comparison.section(key)) for key, title in _MERGE_SECTIONS],
        "notes": _om_review_notes(row.reader_notes or []),
        "moved": moved,
    })
    return templates.TemplateResponse(request, "email_om_merge.html", ctx)


_MERGE_SECTIONS = (
    ("price", "Price"), ("rents", "Rents"), ("income", "Other income (a year)"),
    ("expenses", "Expenses (a year)"), ("property", "Property facts"),
)


@ui_router.get("/ui/deals/email/{inbound_email_id}/merge", response_class=HTMLResponse)
async def om_merge_page(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
    opp: str | None = None,
    project: str | None = None,
) -> HTMLResponse:
    """The deal's numbers beside this OM's, to tick which the deal takes."""
    user, row = await _om_job(session, inbound_email_id, current_user_id)
    return await _merge_page(request, session, user, row, opp, project)


@ui_router.post("/ui/deals/email/{inbound_email_id}/merge", response_class=HTMLResponse)
async def om_merge_apply(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> Any:
    """Write the ticked numbers into the deal, then recalculate it.

    The deal as it stood is saved in its History first, so the whole merge can
    be taken back there.
    """
    import redis as _redis  # type: ignore
    from datetime import UTC, datetime

    from fastapi.responses import RedirectResponse

    from app.exporters.snapshot import capture_snapshot
    from app.services import om_merge  # noqa: PLC0415
    from app.services.om_batch import sent_on  # noqa: PLC0415

    user, row = await _om_job(session, inbound_email_id, current_user_id)
    form = await request.form()
    opp, project = str(form.get("opp") or ""), str(form.get("project") or "")
    opportunity, chosen, _versions = await _merge_target(session, user, row, opp, project)
    comparison = await _om_comparison(session, user, row, opportunity, chosen)
    if str(form.get("seen") or "") != comparison.fingerprint:
        # The deal was edited after the page was opened: show it again.
        return await _merge_page(request, session, user, row, opp, project, moved=True)

    scenario_id, project_id, opportunity_id = chosen.scenario_id, chosen.id, opportunity.id
    before = await capture_snapshot(session, scenario_id, triggered_by="before_merge")
    before.label = f"Before merging the OM sent {sent_on(row)}"
    taken = await om_merge.apply(comparison, set(form.getlist("take")))

    now = datetime.now(UTC)
    kept = _kept_notes_text(
        row.reader_notes or [],
        {i: "keep" if form.get(f"note_{i}") else "dismiss" for i in range(len(row.reader_notes or []))},
    )
    opportunity.notes = "\n\n".join(
        t for t in (opportunity.notes, om_merge.history_line(row, taken, now), kept) if t
    )
    row.status = "opportunity_created"
    row.opportunity_id = opportunity_id
    row.merge_info = {**(row.merge_info or {}), "deal": {
        "opportunity_id": str(opportunity_id), "scenario_id": str(scenario_id), "at": now.isoformat(),
        "taken": [{"label": c.label, "from": c.deal, "to": c.om} for c in taken],
    }}
    await session.commit()

    # A setup wizard still waiting on the first OM's lines would overwrite these.
    try:
        _redis.from_url(settings.redis_url).delete(f"proforma:scenario:{scenario_id}:email_task_id")
    except Exception:  # pragma: no cover - Redis down: the wizard just asks
        logger.warning("Could not clear the first OM's import for %s", scenario_id)

    from app.api.routers.models import compute_model_cashflows  # noqa: PLC0415

    try:
        await compute_model_cashflows(scenario_id, request, session)
    except Exception as exc:  # the numbers are saved; Calculate says what is wrong
        logger.warning("Merged OM %s: recalculation failed: %s", inbound_email_id, exc)
        await session.rollback()
    return RedirectResponse(f"/models/{scenario_id}/builder?project={project_id}", status_code=303)


# --- Batch upload: drop PDFs on the OM inbox (FOLLOWUPS 272) ----------------

#: One file's ceiling; Claude takes 32 MB a request.
_UPLOAD_MAX_BYTES = 32 * 1024 * 1024


async def _upload_row(session: Any, batch_id: uuid.UUID, current_user_id: uuid.UUID) -> Any:
    from app.models.email_ingest import InboundEmail
    from app.models.org import User

    user = await session.get(User, current_user_id)
    row = await session.get(InboundEmail, batch_id)
    if user is None or row is None or row.org_id != user.org_id or row.source != "upload":
        raise HTTPException(status_code=404, detail="Upload not found")
    if row.status != "pending":
        raise HTTPException(status_code=409, detail="This upload has already started")
    return row


@ui_router.post("/ui/om-batch")
async def om_batch_create(current_user_id: CurrentUserId, session: DBSession) -> dict[str, Any]:
    """Open an upload; its files follow one request each, then ``start``."""
    from app.models.email_ingest import InboundEmail, InboundEmailStatus
    from app.models.org import User

    user = await session.get(User, current_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    row = InboundEmail(
        id=uuid.uuid4(), org_id=user.org_id, source="upload",
        sender_email=user.email or "", sender_name=getattr(user, "name", None),
        subject="Upload", status=InboundEmailStatus.pending.value,
        proforma_task_ids=[], attachments_meta=[], reader_notes=[],
    )
    session.add(row)
    await session.commit()
    return {"id": str(row.id)}


@ui_router.post("/ui/om-batch/{batch_id}/file")
async def om_batch_file(
    batch_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Stage one dropped file (PDF or spreadsheet) on an open upload."""
    import os

    import redis as _redis  # type: ignore

    from app.services.om_batch import MAX_FILES  # noqa: PLC0415
    from app.services.om_duplicates import file_sha  # noqa: PLC0415
    from app.tasks.email_ingest import _PROFORMA_EXTS, stage_file  # noqa: PLC0415

    row = await _upload_row(session, batch_id, current_user_id)
    name = os.path.basename(file.filename or "file")
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if ext not in _PROFORMA_EXTS:
        raise HTTPException(status_code=400, detail=f"{name}: only PDFs and spreadsheets are read")
    if len(row.attachments_meta or []) >= MAX_FILES:
        raise HTTPException(status_code=400, detail=f"At most {MAX_FILES} files at a time")
    data = await file.read(_UPLOAD_MAX_BYTES + 1)
    if len(data) > _UPLOAD_MAX_BYTES:
        raise HTTPException(status_code=400, detail=f"{name} is over 32 MB")
    if not data:
        raise HTTPException(status_code=400, detail=f"{name} is empty")
    sha = file_sha(data)
    if any(m.get("sha256") == sha for m in row.attachments_meta or []):
        return {"ok": True, "filename": name}  # dropped twice: one copy is enough
    log: list[str] = []
    r = _redis.from_url(settings.redis_url, decode_responses=False)
    task_id = stage_file(r, row.org_id, name, data, log)
    meta = {"filename": name, "content_type": file.content_type, "size_bytes": len(data),
            "proforma_task_id": task_id, "sha256": sha}
    row.attachments_meta = [*(row.attachments_meta or []), meta]
    await session.commit()
    return {"ok": True, "filename": name}


@ui_router.post("/ui/om-batch/{batch_id}/start")
async def om_batch_start(
    request: Request,
    batch_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> dict[str, Any]:
    """Queue the upload: sort its files by property, then read each."""
    from app.api.queue_errors import BROKER_ERRORS, log_queue_unavailable  # noqa: PLC0415
    from app.tasks.email_ingest import process_om_upload  # noqa: PLC0415

    row = await _upload_row(session, batch_id, current_user_id)
    files = [m.get("filename") or "file" for m in (row.attachments_meta or [])]
    if not files:
        raise HTTPException(status_code=400, detail="No files were uploaded")
    row.subject = files[0] if len(files) == 1 else f"Upload of {len(files)} files"
    row.status = "processing"  # closed to more files, and started once only
    await session.commit()
    try:
        process_om_upload.delay(str(row.id))
    except BROKER_ERRORS as exc:
        log_queue_unavailable(request, exc)
        row.status = "failed"
        row.error_message = "The reading queue is down; upload again in a few minutes."
        await session.commit()
        raise HTTPException(status_code=503, detail=row.error_message) from exc
    return {"ok": True, "files": len(files)}


@ui_router.get("/ui/deals/email/{inbound_email_id}/review", response_class=HTMLResponse)
async def email_deal_review(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> HTMLResponse:
    """Config table: one row per staged proforma file. User assigns deal names
    and sheet/page ranges, then submits to create deals in bulk."""
    from app.api.routers.ui_helpers import _base_ctx, _get_counts  # noqa: PLC0415
    from app.models.email_ingest import EmailDealSuggestion, InboundEmail
    from app.models.org import User

    user = await session.get(User, current_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    email_row = await session.get(InboundEmail, inbound_email_id)
    if email_row is None or email_row.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Email not found")
    if email_row.status == "split":
        # Several properties: each has its own row and review page.
        from fastapi.responses import RedirectResponse  # noqa: PLC0415

        return RedirectResponse("/ui/email-inbox", status_code=303)
    if email_row.status in ("duplicate", "merged", "deleted"):
        # The one sent before has the reading; or, merged, the newer one
        # this was folded under (FOLLOWUPS 275); or, deleted, its other copy.
        from fastapi.responses import RedirectResponse  # noqa: PLC0415

        first = email_row.duplicate_of_id
        return RedirectResponse(
            f"/ui/deals/email/{first}/review" if first else "/ui/email-inbox", status_code=303
        )

    dedup_count, conflicts_count = await _get_counts(session)

    suggestions_result = await session.execute(
        select(EmailDealSuggestion)
        .where(EmailDealSuggestion.inbound_email_id == inbound_email_id)
        .order_by(EmailDealSuggestion.field_path)
    )
    suggestions = suggestions_result.scalars().all()

    # Build attachment config list — one entry per staged proforma file.
    # For xlsx: read bytes from Redis, extract sheet names with openpyxl.
    staged_attachments = _build_staged_attachments(email_row)
    # An older OM merged in shows beside this one, but makes no deal of its own.
    merged_in = _build_staged_attachments(email_row, [
        m["proforma_task_id"] for m in email_row.attachments_meta or [] if m.get("from_merge")
    ])
    from app.services.om_merge import find_seen  # noqa: PLC0415

    seen = (await find_seen(session, user.org_id, [email_row])).get(email_row.id)

    from app.services.om_presets import PRESET_LABELS  # noqa: PLC0415

    from app.services.om_batch import older_note  # noqa: PLC0415
    from app.services.om_checks import summarize as summarize_checks  # noqa: PLC0415
    from app.services.om_reader import BROKER_KEYS  # noqa: PLC0415

    all_fields = _om_review_fields(suggestions)
    om_fields = [f for f in all_fields if f["path"] not in BROKER_KEYS]
    om_brokers = _om_broker_slots(all_fields)
    om_notes = _om_review_notes(email_row.reader_notes or [])
    om_lines = _om_review_lines(suggestions)
    legacy_suggestions = [s for s in suggestions if s.source_type != "om_reader"]
    _prefill_config_rows(email_row, staged_attachments, om_fields)
    first_source = next((f for f in om_fields if f["state"] == "boxed"), None)

    from datetime import date as _date  # noqa: PLC0415

    from app.services.om_build import templates_for  # noqa: PLC0415

    financing_templates, financing_pick = await templates_for(session, user)

    from app.services.om_build import deals_to_join  # noqa: PLC0415

    om_checks = _total_only_check(
        summarize_checks(email_row.om_checks), om_lines["expense"],
        next((f["value"] for f in om_fields if f["path"] == "operating_expenses"), None))
    from app.services.om_broker_note import broker_note  # noqa: PLC0415

    values = {f["path"]: f["value"] or f["printed"] for f in all_fields}
    ctx = _base_ctx(user, dedup_count, "email_inbox", conflicts_count=conflicts_count)
    ctx.update({
        "email": email_row,
        # What the OM leaves out, as a note to copy to the broker (268 slice 5).
        "om_broker_note": broker_note(
            (om_checks or {}).get("missing") or [],
            property_name=values.get("property_name", ""), address=values.get("address", ""),
            broker_name=values.get("broker_name", ""), broker_email=values.get("broker_email", ""),
        ) if om_checks else None,
        "join_deals": await deals_to_join(session, user),
        "financing_templates": financing_templates,
        "financing_pick": financing_pick,
        "offer_date_default": _date.today().isoformat(),
        "suggestions": legacy_suggestions,
        "om_fields": om_fields,
        "om_brokers": om_brokers,
        "om_notes": om_notes,
        "om_checks": om_checks,
        "om_models": _om_models_view(email_row, list(suggestions)),
        "om_model_paths": _model_paths(),
        "om_units": om_lines["unit"],
        "om_expenses": om_lines["expense"],
        "om_reserve_basis": await _om_reserve_basis(session, user, om_fields, om_lines),
        "om_income": om_lines["income"],
        "om_income_types": _OM_INCOME_TYPES,
        "opex_categories": _opex_categories(),
        "om_ticked_of": sum(1 for f in all_fields if f["value"]),
        "first_source": first_source,
        "older_note": older_note(email_row),
        "preset_options": PRESET_LABELS,
        "staged_attachments": staged_attachments,
        "pdf_files": [a for a in [*staged_attachments, *merged_in] if a["file_kind"] == "doc"],
        "seen": _seen_view(seen),
        "merged_rows": [_merged_view(m) for m in (email_row.merge_info or {}).get("rows") or []],
        "can_view_debug_log": _can_view_debug_log(user.email),
    })

    return templates.TemplateResponse(request, "email_deal_review.html", ctx)


def _build_staged_attachments(email_row: Any, task_ids: list[str] | None = None) -> list[dict]:
    """Return one dict per staged proforma attachment, with sheet names for xlsx files.

    ``task_ids`` picks other files than the job's own (``proforma_task_ids``).
    """
    import io
    import os

    import redis as _redis  # type: ignore
    from app.config import settings as _settings

    _XLSX_EXTS = {"xlsx", "xlsm", "xlsb"}
    r = _redis.from_url(_settings.redis_url, decode_responses=False)

    # Index attachment meta by task_id for fast lookup
    meta_by_task: dict[str, dict] = {}
    for m in (email_row.attachments_meta or []):
        tid = m.get("proforma_task_id")
        if tid:
            meta_by_task[tid] = m

    result = []
    for task_id in (email_row.proforma_task_ids or []) if task_ids is None else task_ids:
        meta = meta_by_task.get(task_id, {})
        filename = meta.get("filename") or "attachment"
        ext = os.path.splitext(filename)[1].lower().lstrip(".")
        file_kind = "xlsx" if ext in _XLSX_EXTS else "doc"

        sheet_names: list[str] = []
        page_count = None
        if file_kind == "doc" and filename.lower().endswith(".pdf"):
            # Page count for the OM viewer; the review page still works
            # without it (Redis down, file expired, PDF unreadable). Counted
            # once in the PDF sandbox, then kept beside the file.
            try:
                cached = r.get(f"proforma:{task_id}:page_count")
                if cached:
                    page_count = int(cached)
                else:
                    file_bytes = r.get(f"proforma:{task_id}:file")
                    if file_bytes:
                        from app.services.om_pages import page_count as _page_count
                        page_count = _page_count(file_bytes)
                        r.set(f"proforma:{task_id}:page_count", str(page_count).encode(),
                              ex=7 * 86_400)
            except Exception:
                page_count = None
        if file_kind == "xlsx":
            file_bytes = r.get(f"proforma:{task_id}:file")
            if file_bytes:
                try:
                    from openpyxl import load_workbook  # type: ignore
                    wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
                    sheet_names = wb.sheetnames
                    wb.close()
                except Exception:
                    sheet_names = []

        result.append({
            "task_id": task_id,
            "filename": filename,
            "file_kind": file_kind,
            "sheet_names": sheet_names,
            "single_sheet": len(sheet_names) == 1,
            "size_bytes": meta.get("size_bytes"),
            "page_count": page_count,
        })

    return result


def _om_review_fields(suggestions: list[Any], prefix: str = "") -> list[dict]:
    """The OM reader's fields in reading order, with where each one sits.

    Every field the reader knows about gets a row, found or not, so Steph can
    type in what the OM states and the reader missed. With a set's
    ``prefix`` (``m2.``, 268 slice 3): that set's own fields only.
    """
    from app.services.om_county_facts import INFO  # noqa: PLC0415
    from app.services.om_county_facts import STATE as COUNTY  # noqa: PLC0415
    from app.services.om_county_facts import source_of  # noqa: PLC0415
    from app.services.om_derived import MARK  # noqa: PLC0415
    from app.services.om_pages import Box  # noqa: PLC0415
    from app.services.om_reader import FIELDS, MODEL_FIELDS  # noqa: PLC0415

    by_path = {s.field_path: s for s in suggestions if s.source_type == "om_reader"}
    if not by_path:
        return []
    rows = []
    for spec in FIELDS:
        if prefix and spec.key not in MODEL_FIELDS:
            continue
        path = prefix + ("acquisition_cost" if spec.key == "asking_price" else spec.key)
        s = by_path.get(path)
        boxes = [Box.from_dict(b) for b in (s.source_boxes or [])] if s is not None else []
        rows.append({
            "path": path,
            "key": spec.key,
            "label": spec.label.replace(" (in place)", "") if prefix else spec.label,
            "kind": spec.kind,
            "id": str(s.id) if s is not None else None,
            "value": _shown(spec.kind, s.suggested_value) if s is not None else "",
            "printed": (s.printed_value or "") if s is not None else "",
            "state": (s.source_state or "unsourced") if s is not None else "missing",
            "page": s.source_page if s is not None else None,
            "task_id": s.source_task_id if s is not None else None,
            "quote": (s.source_quote or "") if s is not None else "",
            "boxes": [b.css() for b in boxes],
            "accepted": s.accepted if s is not None else None,
            # Worked out, not printed (om_derived): how.
            "basis": (s.printed_value or "")[len(MARK):] if s is not None and (s.printed_value or "").startswith(MARK) else "",
            # From the county's records, not the OM (om_county_facts): where.
            "county": source_of(s.source_quote) if s is not None and s.source_state == COUNTY else None,
            # The county's figure beside the OM's own, for information only.
            "county_info": ({**source_of(info.source_quote), "figure": info.printed_value or ""}
                            if (info := by_path.get(INFO + spec.key)) is not None and not prefix else None),
        })
    return rows


def _model_paths() -> frozenset[str]:
    """The field rows that belong to a set of numbers, not shared (268 slice 3)."""
    from app.services.om_reader import MODEL_FIELDS  # noqa: PLC0415

    return frozenset(MODEL_FIELDS)


def _shown(kind: str, value: str | None) -> str:
    """A stored value as the review page shows it: $ and commas on money,
    commas on areas (Steph 12-14). The create route reads either form."""
    if not value:
        return ""
    if kind not in ("money", "area", "lot"):
        return value
    number = _form_decimal(value)
    if number is None:
        return value
    text = "{:,.0f}".format(number)
    if kind == "money":
        return text.replace("-", "-$") if number < 0 else f"${text}"
    return text


def money_text(value: Any) -> str:
    """$ and commas for a line amount on the review page (Jinja filter)."""
    try:
        text = "${:,.0f}".format(float(value))
    except (TypeError, ValueError):
        return ""
    return text.replace("$-", "-$")


templates.env.filters["money"] = money_text


def _opex_categories() -> tuple[str, ...]:
    from app.models.deal import STANDARD_OPEX_CATEGORIES  # noqa: PLC0415

    return STANDARD_OPEX_CATEGORIES


def _om_review_lines(suggestions: list[Any], prefix: str = "") -> dict[str, list[dict]]:
    """The unit-mix and expense lines the reader copied (FOLLOWUPS 264).

    Each line shows its values whether or not its amount was found on the
    cited page; only found lines start ticked to go into the deal. With a
    set's ``prefix`` (268 slice 3): that set's own lines.
    """
    import json as _json  # noqa: PLC0415

    from app.services.om_pages import Box  # noqa: PLC0415

    out: dict[str, list[dict]] = {"unit": [], "expense": [], "income": []}
    for s in suggestions:
        if (s.source_type != "om_reader"
                or not s.field_path.startswith(tuple(prefix + p for p in _OM_LINE_PREFIXES))):
            continue
        kind = s.field_path[len(prefix):].split("_")[1]
        try:
            values = _json.loads(s.printed_value or "{}")
        except ValueError:
            continue
        out[kind].append({
            "path": s.field_path,
            "n": int(s.field_path.rsplit("_", 1)[1]),
            "values": values,
            "found": s.suggested_value is not None,
            "state": s.source_state or "unsourced",
            "page": s.source_page,
            "task_id": s.source_task_id,
            "quote": s.source_quote or "",
            "boxes": [Box.from_dict(b).css() for b in (s.source_boxes or [])],
        })
    for rows in out.values():
        rows.sort(key=lambda r: r["n"])
    return out


#: How each kind of set reads on the review page.
_KIND_LABELS = {"actual": "Actual", "current": "Current / in place", "pro forma": "Broker's projection"}


def _om_models_view(email_row: Any, suggestions: list[Any]) -> dict | None:
    """Every set of numbers the OM prints, side by side (268 slice 3).

    None for a one-set OM or one read before this (the page is as before).
    Model 1's rows are the page's own; each other set brings its own field
    rows and lines (``m<n>.`` inputs). The picked set starts as the one
    already picked, else the one Claude recommends.
    """
    from app.services.om_checks import summarize  # noqa: PLC0415

    stored = getattr(email_row, "om_models", None) or {}
    models = [m for m in stored.get("models") or [] if isinstance(m, dict) and m.get("n")]
    if len(models) < 2:
        return None
    ns = {int(m["n"]) for m in models}
    recommended = int(stored.get("recommended") or 1)
    recommended = recommended if recommended in ns else 1
    picked = stored.get("picked")
    picked = int(picked) if picked in ns else recommended
    out = []
    for m in sorted(models, key=lambda x: int(x["n"])):
        n = int(m["n"])
        prefix = "" if n == 1 else f"m{n}."
        own = _om_review_lines(suggestions, prefix)
        lines = own if prefix else None
        name = m.get("name") or f"Set {n}"
        fields = _om_review_fields(suggestions, prefix) if prefix else None
        for f in fields or []:
            f["label"] = f"{f['label']} — {name}"
        out.append({
            "n": n, "prefix": prefix, "name": name,
            "kind": m.get("kind") or "current",
            "kind_label": _KIND_LABELS.get(m.get("kind") or "", "Current / in place"),
            "totals": m.get("totals") or {},
            "checks": _total_only_check(summarize(m.get("checks")), own["expense"],
                                        (m.get("totals") or {}).get("operating_expenses")),
            "notes": list(m.get("notes") or []),
            "recommended": n == recommended,
            "fields": fields,
            "units": lines["unit"] if lines else None,
            "expenses": lines["expense"] if lines else None,
            "income": lines["income"] if lines else None,
        })
    return {"recommended": recommended, "reason": stored.get("reason") or "",
            "picked": picked, "models": out}


def _total_only_check(checks: dict | None, expense_lines: list[dict], total: Any) -> dict | None:
    """A set that prints its total operating expenses but no expense lines:
    its expense check says so plainly, and what the deal does with it."""
    if not checks or expense_lines:
        return checks
    amount = _form_decimal(str(total or ""))
    if not amount:
        return checks
    from app.services.om_checks import money  # noqa: PLC0415

    detail = (f"This set prints only a total, {money(amount)}, and no expense lines. "
              "The deal takes that total as one expense line, so its NOI is the set's.")
    checks = {**checks, "checks": [{**c, "detail": detail} if c.get("key") == "expenses" else c
                                   for c in checks.get("checks") or []]}
    return checks


async def _om_reserve_basis(session: Any, user: Any, om_fields: list[dict], om_lines: dict) -> Any:
    """The OM's replacement reserve beside the deal's, for the review page
    (FOLLOWUPS 290): where the OM puts it, whether its NOI is before or
    after it, and the OM's NOI counted the deal's way. None without a reading."""
    from app.services import replacement_reserve  # noqa: PLC0415

    if not om_fields:
        return None
    value = {f["path"]: _form_decimal(f["value"]) for f in om_fields}
    in_expenses = sum((
        _form_decimal(str(ln["values"].get("amount") or "")) or 0
        for ln in om_lines.get("expense") or []
        if ln["found"] and replacement_reserve.is_reserve(ln["values"].get("category"))
    ), 0)
    units = value.get("unit_count")
    return replacement_reserve.om_basis(
        noi=value.get("noi"), income=value.get("effective_gross_income"),
        expenses=value.get("operating_expenses"), reserve_in_expenses=in_expenses or None,
        stated=value.get("replacement_reserve"), stated_per_unit=value.get("replacement_reserve_per_unit"),
        units=int(units) if units else 0,
        standard_per_unit=await replacement_reserve.standard_per_unit(session, user),
    )


#: The reader's line rows on the review page (FOLLOWUPS 264 / 268).
_OM_LINE_PREFIXES = ("om_unit_", "om_expense_", "om_income_")

#: Another set of numbers' line (268 slice 3): ``m2.om_expense_1``.
_MODEL_LINE = re.compile(r"^m[2-9]\.om_(unit|expense|income)_")

#: Other-income line types offered on the review page -> label.
_OM_INCOME_TYPES = {"other": "Other / RUBS", "parking": "Parking", "laundry": "Laundry"}


def _om_line_result(form: Any, prefix: str = "") -> dict | None:
    """The ticked unit-mix and expense lines as a pro forma import result.

    Same shape the builder's import step reads (``unit_types`` /
    ``expense_lines``), so the deal's income and expense lines come from the
    checked OM lines and the local model never runs. None when the review
    page carried no lines. ``prefix`` (``m2.``, 268 slice 3) takes another
    set of numbers' lines and its own stated reserve.
    """
    starts = tuple(prefix + p for p in _OM_LINE_PREFIXES)
    paths = {k.split("__", 1)[0] for k in form if k.startswith(starts)}
    if not paths:
        return None
    units: list[dict] = []
    expenses: list[dict] | None = []
    # The set prints no expense lines at all (only its totals): its total
    # goes in below, else the deal's lines are left alone. ``[]`` means the
    # lines were there and every one was unticked.
    has_expense_lines = any(p[len(prefix):].startswith("om_expense_") for p in paths)

    def num(key: str) -> float:
        v = _form_decimal(str(form.get(key) or ""))
        return float(v) if v is not None else 0.0

    def order(p: str) -> tuple[str, int]:
        head, _, n = p.rpartition("_")
        return head, int(n) if n.isdigit() else 0

    for path in sorted(paths, key=order):
        if not form.get(f"{path}__on"):
            continue
        bare = path[len(prefix):]
        if bare.startswith("om_unit_"):
            name = str(form.get(f"{path}__name") or "").strip()
            if not name:
                continue
            units.append({
                "name": name[:120], "count": int(num(f"{path}__count")),
                "avg_sqft": num(f"{path}__sqft"), "avg_monthly_rent": num(f"{path}__rent"),
                "confidence": 1.0,
            })
        elif bare.startswith("om_income_"):
            # RUBS, laundry, parking...: a flat monthly income line in the
            # builder's import step (FOLLOWUPS 268), not a unit type. The
            # rent-difference line (Steph 12-23) is negative when the rent
            # roll comes to more than the statement's rent. It is rent, so it
            # keeps its mark: the deal's vacancy comes off it (Steph 12-26).
            from app.services.om_rent import RENT_GAP, is_rent_gap  # noqa: PLC0415

            label = str(form.get(f"{path}__label") or "").strip()
            amount = num(f"{path}__amount")
            if not label or not amount:
                continue
            stype = str(form.get(f"{path}__type") or "other")
            row = {
                "name": label[:120], "count": 0, "avg_sqft": 0.0,
                "avg_monthly_rent": round(amount / 12, 2), "confidence": 1.0,
                "mode": "flat", "stream_type": stype if stype in _OM_INCOME_TYPES else "other",
            }
            if is_rent_gap(form.get(f"{path}__made"), label):
                row["made"] = RENT_GAP
            units.append(row)
        else:
            label = str(form.get(f"{path}__label") or "").strip()
            if not label:
                continue
            category = str(form.get(f"{path}__category") or "Other")
            if category not in _opex_categories():
                category = "Other"
            expenses.append({
                "original_label": label[:120], "annual_amount": num(f"{path}__amount"),
                "mapped_category": category, "confidence": 1.0, "is_operating_expense": True,
            })
    if not has_expense_lines:
        # Only a total printed: it goes in as one line, so the deal's NOI is
        # the set's printed NOI (Steph: the OM statement is truth). No total
        # either: None, and the deal keeps the expenses it has.
        from app.services.proforma_lines import OM_TOTAL_LABEL  # noqa: PLC0415

        total = num(f"field_{prefix}operating_expenses")
        expenses = [{
            "original_label": OM_TOTAL_LABEL, "annual_amount": total, "mapped_category": "Other",
            "confidence": 1.0, "is_operating_expense": True,
        }] if total > 0 else None
    if not units and not expenses:
        return None
    # A reserve the OM states apart from its expense lines (below NOI, or in
    # the text) joins them as a reserve line: the import step turns it into
    # the deal's per-unit reserve, never an expense (FOLLOWUPS 290).
    from app.services import replacement_reserve  # noqa: PLC0415

    stated = num(f"field_{prefix}replacement_reserve") or (
        num("field_replacement_reserve_per_unit") * num("field_unit_count"))
    if (stated > 0 and expenses is not None
            and not any(replacement_reserve.is_reserve(e["mapped_category"]) for e in expenses)):
        expenses.append({
            "original_label": "Replacement reserve (as the OM states it)", "annual_amount": stated,
            "mapped_category": replacement_reserve.RESERVE_CATEGORY, "confidence": 1.0,
            "is_operating_expense": True,
        })
    result = {"unit_types": units, "expense_lines": expenses, "warnings": [], "from_om_review": True}
    if num("field_reserve_balance") > 0:
        result["reserve_balance"] = num("field_reserve_balance")
    return result


def _om_broker_slots(all_fields: list[dict]) -> list[dict]:
    """The brokers the OM names, one slot each, for the review page.

    A slot the reader found anything for is shown open and ticked to go on
    the deal; empty slots are offered for typing a broker in by hand.
    """
    from app.services.om_reader import BROKER_SLOTS  # noqa: PLC0415

    by_path = {f["path"]: f for f in all_fields}
    slots = []
    for n, *keys in BROKER_SLOTS:
        rows = [by_path[k] for k in keys if k in by_path]
        found = any(r["printed"] or r["value"] for r in rows)
        slots.append({
            "n": n,
            "rows": rows,
            "found": found,
            "has_email": bool(by_path.get(keys[1], {}).get("value")),
            "role": "listing" if n == 1 else "co_listing",
        })
    return slots


def _om_review_notes(reader_notes: list[Any]) -> list[dict]:
    """The reader's notes with the page buttons each one cites.

    Old rows hold plain strings; new ones ``{"text", "pins", "decision"}``.
    """
    from app.services.om_pages import Box  # noqa: PLC0415

    out = []
    for i, raw in enumerate(reader_notes):
        note = raw if isinstance(raw, dict) else {"text": str(raw), "pins": []}
        pins = []
        for pin in note.get("pins") or []:
            if pin.get("email"):
                pins.append({"email": True, "quote": pin.get("quote") or ""})
            elif pin.get("task_id") and pin.get("page"):
                pins.append({
                    "task_id": pin["task_id"],
                    "page": int(pin["page"]),
                    "quote": pin.get("quote") or "",
                    "boxes": [Box.from_dict(b).css() for b in pin.get("boxes") or []],
                })
        out.append({
            "i": i,
            "text": str(note.get("text") or ""),
            "pins": pins,
            "decision": note.get("decision"),
        })
    return out


def _prefill_config_rows(email_row: Any, staged: list[dict], om_fields: list[dict]) -> None:
    """Deal name and revenue/opex pages from the reading, so nothing is typed."""
    vals = {f["path"]: f["value"] for f in om_fields if f["value"]}
    name = vals.get("property_name") or vals.get("address") or (email_row.subject or "").strip()
    pages_task = {f["path"]: f["task_id"] for f in om_fields if f["value"]}
    for att in staged:
        att["default_deal_name"] = name[:200]
        if att["task_id"] == pages_task.get("rent_roll_pages"):
            att["default_rev_pages"] = vals.get("rent_roll_pages", "")
        if att["task_id"] == pages_task.get("operating_statement_pages"):
            att["default_opex_pages"] = vals.get("operating_statement_pages", "")


@ui_router.get("/ui/deals/email/{inbound_email_id}/om/{task_id}/page/{n}.png")
async def email_om_page(
    inbound_email_id: uuid.UUID,
    task_id: str,
    n: int,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> Any:
    """One page of a staged OM PDF as a PNG, for the review page's viewer."""
    from fastapi.responses import Response  # noqa: PLC0415
    from starlette.concurrency import run_in_threadpool  # noqa: PLC0415

    import redis as _redis  # type: ignore  # noqa: PLC0415

    from app.models.email_ingest import InboundEmail  # noqa: PLC0415
    from app.services.om_pages import render_png  # noqa: PLC0415

    email_row = await session.get(InboundEmail, inbound_email_id)
    user_org = await _get_user_org(session, current_user_id)
    if email_row is None or email_row.org_id != user_org:
        raise HTTPException(status_code=404, detail="Email not found")
    if task_id not in {
        *(email_row.proforma_task_ids or []),
        *(m.get("proforma_task_id") for m in email_row.attachments_meta or [] if m.get("from_merge")),
    }:
        raise HTTPException(status_code=404, detail="File not found")

    r = _redis.from_url(settings.redis_url, decode_responses=False)
    cache_key = f"proforma:{task_id}:page:{n}.png"
    png = r.get(cache_key)
    if not png:
        pdf = r.get(f"proforma:{task_id}:file")
        if not pdf:
            raise HTTPException(status_code=410, detail="File expired (kept 7 days)")
        try:
            png = await run_in_threadpool(render_png, pdf, n)
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Could not draw this page") from exc
        if png is None:
            raise HTTPException(status_code=404, detail="No such page")
        r.set(cache_key, png, ex=7 * 86_400)
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=86400"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_user_org(session: Any, user_id: uuid.UUID) -> uuid.UUID | None:
    from app.models.org import User
    user = await session.get(User, user_id)
    return user.org_id if user else None


@ui_router.post("/ui/deals/email/{inbound_email_id}/create-deals")
async def email_create_deals(
    request: Request,
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> Any:
    """Parse the deal config table submitted from email_deal_review.html.

    Creates one Deal per unique deal name (preserving row order), stores
    sheet/page choices per file in Redis, then redirects to the first
    deal's wizard.
    """
    import json as _json
    from decimal import Decimal, InvalidOperation

    import redis as _redis  # type: ignore
    from fastapi.responses import RedirectResponse
    from sqlalchemy import select as _select

    from app.api.routers.ui_helpers import (
        _auto_assign_opportunity_to_project,
        _seed_milestones,
    )
    from app.models.deal import Deal, ProjectType, UseLine, UseLinePhase
    from app.models.broker import OpportunityBroker
    from app.models.email_ingest import EmailDealSuggestion, InboundEmail, InboundEmailStatus
    from app.models.opportunity import Opportunity, OpportunityStatus
    from app.models.org import User
    from app.services.scenario_factory import create_scenario as _create_scenario
    from app.services.vehicle_preload import preload_equity_modules

    user = await session.get(User, current_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    email_row = await session.get(InboundEmail, inbound_email_id)
    if email_row is None or email_row.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Email not found")

    form = await request.form()
    if (email_row.status == InboundEmailStatus.opportunity_created.value and email_row.opportunity_id
            and not form.get("second_deal")):
        # It already made a deal (a second click, or an old tab): open that one.
        return RedirectResponse(url=f"/opportunities/{email_row.opportunity_id}", status_code=303)
    if email_row.status in ("merged", "duplicate", "deleted"):
        return RedirectResponse(url="/ui/email-inbox", status_code=303)

    # "Build the deal" (FOLLOWUPS 268, Steph 12-17): the picked financing
    # template, a timeline from the offer date, the checked lines, setup
    # finished and calculated -- no wizard.
    build = str(form.get("build") or "") == "1"
    template = None
    offer_date = None
    # An existing deal picked on the review page: the OM joins it as another
    # property instead of becoming a deal of its own (FOLLOWUPS 285 area 11).
    join_deal = None
    joined_project_id: uuid.UUID | None = None
    if build:
        from datetime import date as _date  # noqa: PLC0415

        from app.services.om_build import org_deal, org_template  # noqa: PLC0415

        try:
            offer_date = _date.fromisoformat(str(form.get("offer_date") or "").strip()[:10])
        except ValueError:
            return HTMLResponse("Enter the offer date to build the deal.", status_code=400)
        join_raw = str(form.get("join_deal_id") or "").strip()
        if join_raw:
            join_deal = await org_deal(session, user, join_raw)
            if join_deal is None:
                return HTMLResponse("That deal is not available to add a property to.", status_code=400)
        template_raw = str(form.get("template_id") or "").strip()
        if template_raw and join_deal is None:  # a joined deal already has its financing
            template = await org_template(session, user, template_raw)
            if template is None:
                return HTMLResponse("That financing template is not available.", status_code=400)

    # Collect rows in submission order
    rows: list[dict] = []
    i = 0
    while True:
        task_id = form.get(f"task_id_{i}")
        if task_id is None:
            break
        rows.append({
            "task_id": str(task_id),
            "file_kind": str(form.get(f"file_kind_{i}") or "doc"),
            "deal_name": (str(form.get(f"deal_name_{i}") or "")).strip() or "Unnamed Deal",
            "rev_sheet": str(form.get(f"rev_sheet_{i}") or ""),
            "rev_range": str(form.get(f"rev_range_{i}") or ""),
            "opex_sheet": str(form.get(f"opex_sheet_{i}") or ""),
            "opex_range": str(form.get(f"opex_range_{i}") or ""),
            "rev_pages": str(form.get(f"rev_pages_{i}") or ""),
            "opex_pages": str(form.get(f"opex_pages_{i}") or ""),
        })
        i += 1

    if not rows:
        raise HTTPException(status_code=400, detail="No files submitted")

    # Group by deal name, preserving first-seen order
    deal_groups: dict[str, list[dict]] = {}
    for row in rows:
        deal_groups.setdefault(row["deal_name"], []).append(row)

    # Pull asking price from suggestions (shared across all deals from this email)
    acq_result = await session.execute(
        _select(EmailDealSuggestion)
        .where(EmailDealSuggestion.inbound_email_id == inbound_email_id)
        .where(EmailDealSuggestion.field_path == "acquisition_cost")
        .limit(1)
    )
    acq_suggestion = acq_result.scalar_one_or_none()
    acq_cost = Decimal("0")
    if acq_suggestion and acq_suggestion.suggested_value:
        acq_cost = _form_decimal(str(acq_suggestion.suggested_value)) or Decimal("0")

    # Checked fields from the OM review form (FOLLOWUPS 258): what Steph
    # left or typed in each box wins over the stored suggestion.
    # The set of numbers picked (268 slice 3): its fields and lines make the
    # deal; every other set becomes an alternate scenario on it.
    picked, om_sets = _om_picked(form, email_row)
    om_values = _om_form_values(form, picked)
    if "acquisition_cost" in om_values:
        acq_cost = _form_decimal(om_values["acquisition_cost"]) or Decimal("0")

    # Every reader note must be kept (copied onto the deal) or dismissed.
    note_decisions: dict[int, str] = {}
    if om_values:
        for i, _note in enumerate(email_row.reader_notes or []):
            choice = str(form.get(f"note_{i}") or "")
            if choice not in ("keep", "dismiss"):
                return HTMLResponse(
                    "Keep or dismiss every note on the review page before creating the deal.",
                    status_code=400,
                )
            note_decisions[i] = choice
    await _record_checks(session, inbound_email_id, form)
    om_line_result = _om_line_result(form, "" if picked == 1 else f"m{picked}.")
    om_alternates = _om_alternates(form, om_sets, picked) if om_sets else []
    if om_sets:
        from sqlalchemy.orm.attributes import flag_modified  # noqa: PLC0415

        email_row.om_models = {**(email_row.om_models or {}), "picked": picked}
        flag_modified(email_row, "om_models")

    # Broker suggestions: find-or-create a Broker and link it to each created
    # Opportunity — unless the user explicitly rejected the suggestion
    # (accepted=False). Like acquisition_cost above, an unreviewed suggestion
    # (accepted=None) is still applied. Dedupe key is the email address
    # (case-insensitive); a bare name is not safe to dedupe on, so without an
    # email suggestion no Broker is created and the name only enriches.
    from app.services.broker_dedup import find_or_create_broker_by_email

    broker_sugg_result = await session.execute(
        _select(EmailDealSuggestion)
        .where(EmailDealSuggestion.inbound_email_id == inbound_email_id)
        .where(EmailDealSuggestion.field_path.in_(["broker_name", "broker_email"]))
    )
    broker_suggs = {s.field_path: s for s in broker_sugg_result.scalars()}
    broker_email_sugg = broker_suggs.get("broker_email")
    broker_name_sugg = broker_suggs.get("broker_name")

    from app.services.om_reader import BROKER_KEYS  # noqa: PLC0415

    broker = None
    deal_brokers: list[tuple[Any, str]] = []
    if BROKER_KEYS & set(om_values):
        deal_brokers = await _om_deal_brokers(session, form, om_values)
        main = next((b for b, role in deal_brokers if role == "listing"), None)
        broker = main or (deal_brokers[0][0] if deal_brokers else None)
    elif (
        broker_email_sugg is not None
        and broker_email_sugg.accepted is not False
        and (broker_email_sugg.suggested_value or "").strip()
    ):
        broker_full_name = None
        if broker_name_sugg is not None and broker_name_sugg.accepted is not False:
            broker_full_name = broker_name_sugg.suggested_value
        broker = await find_or_create_broker_by_email(
            session,
            broker_email_sugg.suggested_value,
            full_name=broker_full_name,
        )

    org_id = user.org_id
    # Deal type: the review page's pick, else the address it was forwarded to,
    # else value-add (the old behaviour).
    deal_type = ProjectType.value_add
    for candidate in (form.get("deal_type"), email_row.preset):
        try:
            deal_type = ProjectType(str(candidate))
            break
        except ValueError:
            continue
    r = _redis.from_url(settings.redis_url, decode_responses=True)

    first_scenario_id: uuid.UUID | None = None
    built: list[uuid.UUID] = []

    for deal_name, deal_rows in deal_groups.items():
        opportunity = Opportunity(
            org_id=org_id,
            name=deal_name,
            opp_status=OpportunityStatus.active.value,
            source="manual",
            source_id=uuid.uuid4().hex,
            source_url="",
            created_by_user_id=user.id,
            broker_id=broker.id if broker is not None else None,
        )
        _apply_om_values(opportunity, om_values)
        kept = _kept_notes_text(email_row.reader_notes or [], note_decisions)
        if kept:
            opportunity.notes = kept
        session.add(opportunity)
        await session.flush()
        for deal_broker, role in deal_brokers:
            session.add(OpportunityBroker(
                opportunity_id=opportunity.id, broker_id=deal_broker.id, role=role,
            ))

        if join_deal is not None:
            from app.services.om_build import add_to_deal  # noqa: PLC0415

            joined = await add_to_deal(
                session, deal=join_deal, opportunity=opportunity, user=user, name=deal_name,
                deal_type=deal_type.value, offer_date=offer_date, om_result=om_line_result,
                acquisition_cost=acq_cost,
            )
            if isinstance(joined, str):
                await session.rollback()
                return HTMLResponse(joined, status_code=400)
            # A deal that already exists keeps one version: the other sets
            # are listed in the property's notes instead (12-21).
            others = _om_other_sets_note(om_sets, picked) if om_sets else ""
            if others:
                opportunity.notes = "\n\n".join(x for x in (opportunity.notes, others) if x)
            if join_deal.id not in built:
                built.append(join_deal.id)
            if first_scenario_id is None:
                first_scenario_id = join_deal.id
                joined_project_id = joined.id
                email_row.opportunity_id = opportunity.id
            continue

        top_deal = Deal(
            org_id=org_id,
            name=deal_name,
            created_by_user_id=user.id,
        )
        session.add(top_deal)
        await session.flush()

        scenario, dev_project, _ = await _create_scenario(
            session=session,
            deal_id=top_deal.id,
            deal_type=deal_type,
            user_id=user.id,
            org_id=org_id,
            opportunity_id=opportunity.id,
        )

        await _auto_assign_opportunity_to_project(opportunity, dev_project, session)
        _seeded = []
        if not build:  # a build lays its own timeline from the offer date
            _seeded = _seed_milestones(dev_project, deal_type)
            for milestone in _seeded:
                session.add(milestone)

        session.add(UseLine(
            project_id=dev_project.id,
            label=f"{deal_name} - Acquisition",
            phase=UseLinePhase.acquisition,
            cost_category="acquisition",
            dev_fee_basis_bucket="acquisition",
            amount=acq_cost,
            timing_type="first_day",
        ))

        if template is not None:
            # Before the equity preload, so the template's equity stands in
            # for the default GP/LP pair.
            from app.exporters.template_apply import apply_template_to_project  # noqa: PLC0415

            await session.flush()
            try:
                async with session.begin_nested():
                    await apply_template_to_project(session, template.template_json, dev_project.id)
                    from app.services.om_build import fit_seeded_hold, template_hold_years  # noqa: PLC0415
                    fit_seeded_hold(_seeded, template_hold_years(template.template_json))
            except Exception as exc:
                logger.warning("OM %s: template %s failed: %s", inbound_email_id, template.id, exc)
                await session.rollback()
                return HTMLResponse(
                    f"The financing template \"{template.name}\" could not be applied; "
                    "nothing was created.", status_code=400,
                )

        await preload_equity_modules(session, scenario.id, org_id, project_id=dev_project.id)

        if build:
            from app.services.om_build import build_rest, template_hold_years  # noqa: PLC0415

            setup_error = await build_rest(
                session, scenario=scenario, project=dev_project, user=user,
                deal_type=deal_type.value, offer_date=offer_date, om_result=om_line_result,
                hold_years=template_hold_years(template.template_json) if template is not None else None,
            )
            if setup_error:
                await session.rollback()
                return HTMLResponse(f"The deal could not be set up: {setup_error}", status_code=400)
            built.append(scenario.id)
            # Every other set of numbers the OM prints, as an alternate
            # scenario: a copy of this one with that set's lines (Steph 12-13).
            from app.services.om_build import make_alternates  # noqa: PLC0415

            try:
                built += [alt.id for alt in await make_alternates(session, scenario, user, om_alternates)]
            except Exception as exc:
                logger.warning("OM %s: alternate scenarios failed: %s", inbound_email_id, exc)
                await session.rollback()
                return HTMLResponse("The other sets of numbers could not be made into alternate "
                                    "scenarios; nothing was created.", status_code=400)
            if first_scenario_id is None:
                first_scenario_id = scenario.id
                email_row.opportunity_id = opportunity.id
            continue

        # Store sheet/page config per file so proforma-from-staged skips the picker
        for row in deal_rows:
            config = {
                "file_kind": row["file_kind"],
                "rev_sheet": row["rev_sheet"],
                "rev_range": row["rev_range"],
                "opex_sheet": row["opex_sheet"],
                "opex_range": row["opex_range"],
                "rev_pages": row["rev_pages"],
                "opex_pages": row["opex_pages"],
                "import_revenue": bool(row["rev_sheet"] or row["rev_pages"]),
                "import_opex": bool(row["opex_sheet"] or row["opex_pages"]),
            }
            r.set(f"proforma:{row['task_id']}:email_config", _json.dumps(config), ex=7 * 86_400)

        # Checked OM lines go straight to the builder's import step.
        if om_line_result is not None:
            r.set(f"proforma:{deal_rows[0]['task_id']}:om_result",
                  _json.dumps(om_line_result), ex=7 * 86_400)
        # The other sets wait for Deal Setup to finish, then become alternate
        # scenarios carrying the financing and timeline set there (268 slice 3).
        if om_alternates:
            from app.services.om_build import park_alternates  # noqa: PLC0415

            park_alternates(r, scenario.id, om_alternates)

        # Stash first file's task_id for wizard auto-load
        r.set(
            f"proforma:scenario:{scenario.id}:email_task_id",
            deal_rows[0]["task_id"],
            ex=7 * 86_400,
        )

        if first_scenario_id is None:
            first_scenario_id = scenario.id
            email_row.opportunity_id = opportunity.id

    if note_decisions:
        email_row.reader_notes = [
            {**(n if isinstance(n, dict) else {"text": str(n), "pins": []}),
             "decision": note_decisions.get(i)}
            for i, n in enumerate(email_row.reader_notes or [])
        ]
    email_row.status = InboundEmailStatus.opportunity_created.value
    await session.commit()

    if built:
        from app.api.routers.models import compute_model_cashflows  # noqa: PLC0415

        for scenario_id in built:
            try:
                await compute_model_cashflows(scenario_id, request, session)
            except Exception as exc:  # the deal is saved; Calculate says what is wrong
                logger.warning("OM %s: calculation of %s failed: %s", inbound_email_id, scenario_id, exc)
                await session.rollback()
        where = f"?project={joined_project_id}" if joined_project_id is not None else ""
        return RedirectResponse(url=f"/models/{first_scenario_id}/builder{where}", status_code=303)

    return RedirectResponse(
        url=f"/models/{first_scenario_id}/builder?module=timeline&wizard=1",
        status_code=303,
    )


def _om_form_values(form: Any, picked: int = 1) -> dict[str, str]:
    """``field_<path>`` inputs from the OM review form, trimmed.

    The deal-shaping fields come from the picked set of numbers (268 slice
    3): another set's own boxes (``field_m2.noi``) stand in for the current
    set's, and a figure that set does not print stays blank.
    """
    from app.services.om_reader import MODEL_FIELDS, MODEL_PATH  # noqa: PLC0415

    out: dict[str, str] = {}
    for key in form:
        if key.startswith("field_") and not MODEL_PATH.match(key[len("field_"):]):
            out[key[len("field_"):]] = str(form.get(key) or "").strip()
    if picked != 1 and out:
        for key in MODEL_FIELDS:
            out[key] = str(form.get(f"field_m{picked}.{key}") or "").strip()
    return out


def _om_picked(form: Any, email_row: Any) -> tuple[int, list[dict]]:
    """The set of numbers picked on the review page, and the stored sets
    (268 slice 3). One set (or an old reading): (1, [])."""
    models = [m for m in ((getattr(email_row, "om_models", None) or {}).get("models") or [])
              if isinstance(m, dict) and m.get("n")]
    if len(models) < 2:
        return 1, []
    ns = {int(m["n"]) for m in models}
    try:
        picked = int(str(form.get("om_model") or "").strip())
    except ValueError:
        picked = int((email_row.om_models or {}).get("recommended") or 1)
    return (picked if picked in ns else 1), models


def _om_alternates(form: Any, models: list[dict], picked: int) -> list[dict]:
    """Every set NOT picked, as ``{"n", "name", "result"}``: each becomes an
    alternate scenario on the deal (Steph 12-13). A set with no lines on the
    page would copy the picked one exactly, so it is left out."""
    out = []
    for m in models:
        n = int(m["n"])
        if n == picked:
            continue
        result = _om_line_result(form, "" if n == 1 else f"m{n}.")
        if result is not None:
            out.append({"n": n, "name": str(m.get("name") or f"Set {n}"), "result": result})
    return out


def _om_other_sets_note(models: list[dict], picked: int) -> str:
    """The sets not used, for the deal's notes when the OM joins a deal that
    already exists (the coordinator's call for Steph, 12-21)."""
    from app.services.om_checks import money  # noqa: PLC0415

    lines = []
    for m in models:
        if int(m["n"]) == picked:
            continue
        t = m.get("totals") or {}
        parts = [f"{label} {money(t[key])}" for key, label in (
            ("gross_rent", "rent"), ("operating_expenses", "expenses"), ("noi", "NOI"))
            if t.get(key) is not None]
        lines.append(f"- {m.get('name') or 'Set ' + str(m['n'])}: " + (", ".join(parts) or "no totals"))
    if not lines:
        return ""
    return "Other sets of numbers in the OM (not used for this property):\n" + "\n".join(lines)


def _form_decimal(text: str) -> Any:
    from app.services.om_merge import plain_number  # noqa: PLC0415

    return plain_number(text or "")


def _apply_om_values(opportunity: Any, values: dict[str, str]) -> None:
    """Copy the checked OM fields onto the new Opportunity (blank = leave unset)."""
    from app.services.om_merge import INT_RANGES, OPPORTUNITY_FIELDS  # noqa: PLC0415

    for path, (attr, kind) in OPPORTUNITY_FIELDS.items():
        raw = values.get(path, "")
        if not raw:
            continue
        if kind == "text":
            setattr(opportunity, attr, raw[:255] if attr in ("listing_name", "property_type") else raw)
            continue
        number = _form_decimal(raw)
        if number is None:
            continue
        if kind == "int":
            low, high = INT_RANGES.get(attr, (0, 1_000_000))
            if low <= number <= high:
                setattr(opportunity, attr, int(number))
        else:
            setattr(opportunity, attr, number)


async def _om_deal_brokers(session: Any, form: Any, values: dict[str, str]) -> list[tuple[Any, str]]:
    """(Broker, role) for each broker slot ticked to go on the deal.

    A broker needs an email to be saved (it is the only safe way to tell two
    brokers apart); a ticked slot without one is skipped. A phone fills an
    empty phone on an existing broker, never overwrites one.
    """
    from app.services.broker_dedup import find_or_create_broker_by_email  # noqa: PLC0415
    from app.services.om_reader import BROKER_SLOTS  # noqa: PLC0415

    out: list[tuple[Any, str]] = []
    seen: set[Any] = set()
    for n, name_key, email_key, phone_key in BROKER_SLOTS:
        if not form.get(f"broker_on_{n}"):
            continue
        email = values.get(email_key, "")
        if not email or "@" not in email or len(email) > 255:
            continue
        b = await find_or_create_broker_by_email(session, email, full_name=values.get(name_key) or None)
        phone = values.get(phone_key, "")[:50]
        if phone and not b.phone:
            b.phone = phone
        if b.id in seen:
            continue
        seen.add(b.id)
        role = str(form.get(f"broker_role_{n}") or "")
        out.append((b, role if role in ("listing", "co_listing") else "co_listing"))
    return out


def _kept_notes_text(reader_notes: list[Any], decisions: dict[int, str]) -> str:
    """The notes Steph kept, as the deal's notes, each with the pages it cites."""
    lines = []
    for i, raw in enumerate(reader_notes):
        if decisions.get(i) != "keep":
            continue
        note = raw if isinstance(raw, dict) else {"text": str(raw), "pins": []}
        pages = sorted({int(p["page"]) for p in note.get("pins") or [] if p.get("page")})
        where = f" (OM p. {', '.join(str(p) for p in pages)})" if pages else ""
        lines.append(f"- {note.get('text', '')}{where}")
    return ("From the OM review:\n" + "\n".join(lines)) if lines else ""


async def _record_checks(session: Any, inbound_email_id: uuid.UUID, form: Any) -> None:
    """Mark each OM suggestion Steph ticked as accepted, and keep a typed fix."""
    from app.models.email_ingest import EmailDealSuggestion  # noqa: PLC0415
    from app.services.om_merge import OPPORTUNITY_FIELDS  # noqa: PLC0415

    checked = {k[len("checked_"):] for k in form if k.startswith("checked_")}
    checked |= {k[: -len("__on")] for k in form
                if (k.startswith("om_") or _MODEL_LINE.match(k)) and k.endswith("__on")}
    if not checked:
        return
    rows = (await session.execute(
        select(EmailDealSuggestion)
        .where(EmailDealSuggestion.inbound_email_id == inbound_email_id)
        .where(EmailDealSuggestion.source_type == "om_reader")
    )).scalars().all()
    for row in rows:
        if row.field_path in checked:
            row.accepted = True
            if row.field_path.startswith(_OM_LINE_PREFIXES) or _MODEL_LINE.match(row.field_path):
                continue
            typed = str(form.get(f"field_{row.field_path}") or "").strip()
            if not typed or typed == (row.suggested_value or ""):
                continue
            # The page shows "$4,699,000" for a stored "4699000": not a change.
            old_n, new_n = _form_decimal(row.suggested_value or ""), _form_decimal(typed)
            if old_n is not None and new_n is not None and old_n == new_n:
                continue
            # A number field keeps what the OM said rather than a typed non-number.
            if new_n is None and OPPORTUNITY_FIELDS.get(row.field_path, ("", "text"))[1] != "text":
                continue
            row.suggested_value = str(new_n) if new_n is not None and old_n is not None else typed


@ui_router.get("/ui/email-inbox/{inbound_email_id}/debug-log.txt")
async def email_debug_log(
    inbound_email_id: uuid.UUID,
    current_user_id: CurrentUserId,
    session: DBSession,
) -> Any:
    """Return AI processing debug log as plain text. Hardcoded to a single operator email."""
    from fastapi.responses import PlainTextResponse  # noqa: PLC0415

    from app.models.email_ingest import InboundEmail
    from app.models.org import User

    user = await session.get(User, current_user_id)
    if user is None or not _can_view_debug_log(user.email):
        raise HTTPException(status_code=404, detail="Not found")

    email_row = await session.get(InboundEmail, inbound_email_id)
    if email_row is None or email_row.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Email not found")

    body = email_row.debug_log or "(no debug log captured for this email)"
    if email_row.parent_id:
        parent = await session.get(InboundEmail, email_row.parent_id)
        if parent is not None and parent.debug_log:
            body += "\n\n# --- the batch it came in (sorting by property) ---\n" + parent.debug_log
    header = (
        f"# Email ingest debug log\n"
        f"# inbound_email_id: {email_row.id}\n"
        f"# received_at: {email_row.received_at}\n"
        f"# status: {email_row.status}\n"
        f"# sender: {email_row.sender_email}\n"
        f"# subject: {email_row.subject}\n"
        f"# error_message: {email_row.error_message or '(none)'}\n"
        f"#" + ("-" * 60) + "\n\n"
    )
    return PlainTextResponse(
        header + body,
        headers={
            "Content-Disposition": f'attachment; filename="email-{email_row.id}-debug.txt"'
        },
    )
