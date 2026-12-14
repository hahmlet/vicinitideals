"""Email ingest routes: webhook endpoint, inbox list, side-by-side review UI."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app.api.deps import DBSession, CurrentUserId
from app.config import settings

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
    """Email inbox — lists all inbound emails for the org."""
    from app.api.routers.ui_helpers import _base_ctx, _get_counts  # noqa: PLC0415
    from app.models.email_ingest import InboundEmail
    from app.models.org import User

    user = await session.get(User, current_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    dedup_count, conflicts_count = await _get_counts(session)

    result = await session.execute(
        select(InboundEmail)
        .where(InboundEmail.org_id == user.org_id)
        .order_by(InboundEmail.received_at.desc())
        .limit(100)
    )
    emails = result.scalars().all()

    ctx = _base_ctx(user, dedup_count, "email_inbox", conflicts_count=conflicts_count)
    ctx.update({
        "emails": emails,
        "can_view_debug_log": _can_view_debug_log(user.email),
    })

    return templates.TemplateResponse(request, "email_inbox.html", ctx)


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

    from app.services.om_presets import PRESET_LABELS  # noqa: PLC0415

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

    ctx = _base_ctx(user, dedup_count, "email_inbox", conflicts_count=conflicts_count)
    ctx.update({
        "email": email_row,
        "suggestions": legacy_suggestions,
        "om_fields": om_fields,
        "om_brokers": om_brokers,
        "om_notes": om_notes,
        "om_checks": summarize_checks(email_row.om_checks),
        "om_units": om_lines["unit"],
        "om_expenses": om_lines["expense"],
        "opex_categories": _opex_categories(),
        "om_ticked_of": sum(1 for f in all_fields if f["value"]),
        "first_source": first_source,
        "preset_options": PRESET_LABELS,
        "staged_attachments": staged_attachments,
        "pdf_files": [a for a in staged_attachments if a["file_kind"] == "doc"],
        "can_view_debug_log": _can_view_debug_log(user.email),
    })

    return templates.TemplateResponse(request, "email_deal_review.html", ctx)


def _build_staged_attachments(email_row: Any) -> list[dict]:
    """Return one dict per staged proforma attachment, with sheet names for xlsx files."""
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
    for task_id in (email_row.proforma_task_ids or []):
        meta = meta_by_task.get(task_id, {})
        filename = meta.get("filename") or "attachment"
        ext = os.path.splitext(filename)[1].lower().lstrip(".")
        file_kind = "xlsx" if ext in _XLSX_EXTS else "doc"

        sheet_names: list[str] = []
        page_count = None
        if file_kind == "doc" and filename.lower().endswith(".pdf"):
            # Page count for the OM viewer; the review page still works
            # without it (Redis down, file expired, PDF unreadable).
            try:
                file_bytes = r.get(f"proforma:{task_id}:file")
                if file_bytes:
                    from app.services.om_pages import page_count as _page_count
                    page_count = _page_count(file_bytes)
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


def _om_review_fields(suggestions: list[Any]) -> list[dict]:
    """The OM reader's fields in reading order, with where each one sits.

    Every field the reader knows about gets a row, found or not, so Steph can
    type in what the OM states and the reader missed.
    """
    from app.services.om_pages import Box  # noqa: PLC0415
    from app.services.om_reader import FIELDS  # noqa: PLC0415

    by_path = {s.field_path: s for s in suggestions if s.source_type == "om_reader"}
    if not by_path:
        return []
    rows = []
    for spec in FIELDS:
        path = "acquisition_cost" if spec.key == "asking_price" else spec.key
        s = by_path.get(path)
        boxes = [Box.from_dict(b) for b in (s.source_boxes or [])] if s is not None else []
        rows.append({
            "path": path,
            "label": spec.label,
            "kind": spec.kind,
            "id": str(s.id) if s is not None else None,
            "value": (s.suggested_value or "") if s is not None else "",
            "printed": (s.printed_value or "") if s is not None else "",
            "state": (s.source_state or "unsourced") if s is not None else "missing",
            "page": s.source_page if s is not None else None,
            "task_id": s.source_task_id if s is not None else None,
            "quote": (s.source_quote or "") if s is not None else "",
            "boxes": [b.css() for b in boxes],
            "accepted": s.accepted if s is not None else None,
        })
    return rows


def _opex_categories() -> tuple[str, ...]:
    from app.models.deal import STANDARD_OPEX_CATEGORIES  # noqa: PLC0415

    return STANDARD_OPEX_CATEGORIES


def _om_review_lines(suggestions: list[Any]) -> dict[str, list[dict]]:
    """The unit-mix and expense lines the reader copied (FOLLOWUPS 264).

    Each line shows its values whether or not its amount was found on the
    cited page; only found lines start ticked to go into the deal.
    """
    import json as _json  # noqa: PLC0415

    from app.services.om_pages import Box  # noqa: PLC0415

    out: dict[str, list[dict]] = {"unit": [], "expense": []}
    for s in suggestions:
        if s.source_type != "om_reader" or not s.field_path.startswith(("om_unit_", "om_expense_")):
            continue
        kind = "unit" if s.field_path.startswith("om_unit_") else "expense"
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


def _om_line_result(form: Any) -> dict | None:
    """The ticked unit-mix and expense lines as a pro forma import result.

    Same shape the builder's import step reads (``unit_types`` /
    ``expense_lines``), so the deal's income and expense lines come from the
    checked OM lines and the local model never runs. None when the review
    page carried no lines.
    """
    paths = {k.split("__", 1)[0] for k in form if k.startswith(("om_unit_", "om_expense_"))}
    if not paths:
        return None
    units: list[dict] = []
    expenses: list[dict] = []

    def num(key: str) -> float:
        v = _form_decimal(str(form.get(key) or ""))
        return float(v) if v is not None else 0.0

    def order(p: str) -> tuple[str, int]:
        head, _, n = p.rpartition("_")
        return head, int(n) if n.isdigit() else 0

    for path in sorted(paths, key=order):
        if not form.get(f"{path}__on"):
            continue
        if path.startswith("om_unit_"):
            name = str(form.get(f"{path}__name") or "").strip()
            if not name:
                continue
            units.append({
                "name": name[:120], "count": int(num(f"{path}__count")),
                "avg_sqft": num(f"{path}__sqft"), "avg_monthly_rent": num(f"{path}__rent"),
                "confidence": 1.0,
            })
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
    if not units and not expenses:
        return None
    return {"unit_types": units, "expense_lines": expenses, "warnings": [], "from_om_review": True}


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
    if task_id not in (email_row.proforma_task_ids or []):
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
        try:
            acq_cost = Decimal(str(acq_suggestion.suggested_value))
        except InvalidOperation:
            pass

    # Checked fields from the OM review form (FOLLOWUPS 258): what Steph
    # left or typed in each box wins over the stored suggestion.
    om_values = _om_form_values(form)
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
    om_line_result = _om_line_result(form)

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
        for milestone in _seed_milestones(dev_project, deal_type):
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

        await preload_equity_modules(session, scenario.id, org_id, project_id=dev_project.id)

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

    return RedirectResponse(
        url=f"/models/{first_scenario_id}/builder?module=timeline&wizard=1",
        status_code=303,
    )


#: OM review field path -> (Opportunity attribute, kind).
_OM_OPPORTUNITY_FIELDS: dict[str, tuple[str, str]] = {
    "property_name": ("listing_name", "text"),
    "address": ("address_raw", "text"),
    "acquisition_cost": ("asking_price", "decimal"),
    "unit_count": ("units", "int"),
    "property_type": ("property_type", "text"),
    "building_sf": ("gba_sqft", "decimal"),
    "lot_size": ("lot_sqft", "decimal"),
    "year_built": ("year_built", "int"),
    "noi": ("noi", "decimal"),
    "cap_rate": ("cap_rate", "decimal"),
    "occupancy": ("occupancy_pct", "decimal"),
    "zoning": ("zoning", "text"),
    "apn": ("apn", "text"),
}


#: Plausible ranges for whole-number Opportunity fields; outside = left unset.
_INT_RANGES: dict[str, tuple[int, int]] = {
    "units": (0, 100_000),
    "year_built": (1700, 2100),
}


def _om_form_values(form: Any) -> dict[str, str]:
    """``field_<path>`` inputs from the OM review form, trimmed."""
    out: dict[str, str] = {}
    for key in form:
        if key.startswith("field_"):
            out[key[len("field_"):]] = str(form.get(key) or "").strip()
    return out


def _form_decimal(text: str) -> Any:
    from decimal import Decimal, InvalidOperation  # noqa: PLC0415

    cleaned = (text or "").replace("$", "").replace(",", "").replace("%", "").strip()
    # Typed text: refuse anything that is not a plain, sane-sized number
    # ("1e999999", "NaN", 40-digit strings) before it reaches a column.
    if not cleaned or len(cleaned) > 30:
        return None
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not value.is_finite() or abs(value.adjusted()) > 15:
        return None
    return value


def _apply_om_values(opportunity: Any, values: dict[str, str]) -> None:
    """Copy the checked OM fields onto the new Opportunity (blank = leave unset)."""
    for path, (attr, kind) in _OM_OPPORTUNITY_FIELDS.items():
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
            low, high = _INT_RANGES.get(attr, (0, 1_000_000))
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

    checked = {k[len("checked_"):] for k in form if k.startswith("checked_")}
    checked |= {k[: -len("__on")] for k in form if k.startswith("om_") and k.endswith("__on")}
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
            if row.field_path.startswith(("om_unit_", "om_expense_")):
                continue
            typed = str(form.get(f"field_{row.field_path}") or "").strip()
            if typed and typed != (row.suggested_value or ""):
                row.suggested_value = typed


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
