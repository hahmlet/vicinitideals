"""Celery task: parse an inbound email into reviewable deal suggestions.

The task creates NOTHING deal-side (post-migration 0084). It stages data and
parks at ``pending_review``; Deal/Scenario/Project creation happens only when
a user submits the review page (``POST /ui/deals/email/{id}/create-deals`` in
``app/api/routers/email_ingest.py``).

Flow
----
1. Webhook handler creates InboundEmail row (status=pending) and queues this task.
2. Task fetches raw MIME from the Resend API, extracts body_text and
   attachments, stores body_text in DB.
3. Stages each .xlsx/.xlsm/.xlsb/.pdf attachment in Redis for the later
   proforma-parse flow (feature parity with manual upload).
4. LLM call (local Ollama) extracts: address, asking_price, unit_count,
   property_type, broker contact from subject+body.
5. Creates EmailDealSuggestion rows for each extracted field.
6. Updates status → pending_review (or failed on exception).
7. Sends review-link notification email to org members.

Redis key schema
----------------
``proforma:{task_id}:file|filename|kind|file_hash|org_id`` — staged
attachment bytes + metadata, 7-day TTL, consumed by the deal-setup wizard's
proforma import after the user creates deals from the review page.
"""

from __future__ import annotations

import asyncio
import base64
import email as email_lib
import logging
from decimal import Decimal
from typing import Any
from uuid import UUID

from celery.utils.log import get_task_logger
from pydantic import BaseModel, Field

from app.config import settings
from app.services.om_duplicates import file_sha, live_files, own_files
from app.tasks.celery_app import celery_app

logger = get_task_logger(__name__)

PROCESS_EMAIL_TASK = "app.tasks.email_ingest.process_inbound_email"

# ---------------------------------------------------------------------------
# LLM extraction schema
# ---------------------------------------------------------------------------

class ExtractedDealInfo(BaseModel):
    address: str | None = Field(
        default=None,
        description="Full property address including street, city, state",
    )
    asking_price: float | None = Field(
        default=None,
        description="Asking price or list price in dollars (numeric only, no $ signs)",
    )
    unit_count: int | None = Field(
        default=None,
        description="Number of residential or commercial units",
    )
    property_type: str | None = Field(
        default=None,
        description="Property type: multifamily, commercial, retail, industrial, mixed_use, land, or other",
    )
    broker_name: str | None = Field(
        default=None,
        description="Name of the listing broker or agent",
    )
    broker_email: str | None = Field(
        default=None,
        description="Email address of the listing broker or agent",
    )
    address_confidence: float = Field(
        default=0.0, ge=0.0, le=1.0,
        description="Confidence score 0-1 for address extraction",
    )
    price_confidence: float = Field(
        default=0.0, ge=0.0, le=1.0,
        description="Confidence score 0-1 for asking price extraction",
    )


def _suggestion_fields(info: ExtractedDealInfo) -> list[tuple[str, str | None, float]]:
    """Map extracted deal info to ``(field_path, value, confidence)`` rows.

    Empty/None values are filtered out by the persist step; this returns the
    full field vocabulary so callers/tests see every path we may suggest.
    """
    return [
        ("address",          info.address,       info.address_confidence),
        ("acquisition_cost", str(info.asking_price) if info.asking_price else None, info.price_confidence),
        ("unit_count",       str(info.unit_count) if info.unit_count else None, 0.8),
        ("property_type",    info.property_type,  0.7),
        ("broker_name",      info.broker_name,    0.7),
        ("broker_email",     info.broker_email,   0.7),
    ]


async def _persist_suggestions(
    session: Any,
    inbound_email_id: "UUID",
    info: ExtractedDealInfo,
) -> int:
    """Create one EmailDealSuggestion row per non-empty extracted field.

    opportunity_id stays NULL — suggestions are email-scoped until the user
    creates deals from the review page. Returns the number of rows added.
    """
    from app.models.email_ingest import EmailDealSuggestion, SuggestionSourceType

    src = SuggestionSourceType.llm_extraction.value
    count = 0
    for field_path, value, conf in _suggestion_fields(info):
        if value:
            session.add(EmailDealSuggestion(
                inbound_email_id=inbound_email_id,
                opportunity_id=None,
                field_path=field_path,
                suggested_value=value,
                confidence=conf,
                source_type=src,
            ))
            count += 1
    return count


# ---------------------------------------------------------------------------
# LLM client (same pattern as proforma_parse.py)
# ---------------------------------------------------------------------------

def _llm_client() -> Any:
    import instructor  # type: ignore
    from openai import OpenAI  # type: ignore

    raw = OpenAI(base_url=settings.ollama_base_url, api_key="ollama")
    return instructor.from_openai(raw, mode=instructor.Mode.JSON)


_STEP_TIMEOUT_SECONDS = 60.0
_GPU_CHECK_DELAY_SECONDS = 3.0


async def _gpu_inflight_check(
    log: list[str] | None,
    abort_event: "asyncio.Event | None" = None,
) -> None:
    """Sleep briefly, then snapshot Ollama running models to confirm GPU usage.

    Ollama's /api/ps returns each loaded model's ``size`` and ``size_vram``.
    If a loaded model has ``size_vram == 0`` the model is running on CPU
    (10-50x slower than GPU). When ``abort_event`` is passed, set it so the
    caller can fast-fail the LLM call instead of waiting out the full timeout.

    No models loaded at the check time means the model is still loading or
    queued — not aborted, just noted.
    """
    import traceback
    from datetime import UTC, datetime

    def _emit(msg: str) -> None:
        line = f"[{datetime.now(UTC).isoformat()}] {msg}"
        logger.info(line)
        if log is not None:
            log.append(line)

    try:
        await asyncio.sleep(_GPU_CHECK_DELAY_SECONDS)
        import httpx
        # ollama_base_url is the OpenAI-compatible endpoint (.../v1); the
        # /api/ps endpoint lives on the native Ollama root, so strip /v1.
        base = settings.ollama_base_url.rstrip("/")
        if base.endswith("/v1"):
            base = base[:-3]
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{base}/api/ps")
            if resp.status_code != 200:
                _emit(f"GPU check: /api/ps returned status {resp.status_code}")
                return
            models = (resp.json() or {}).get("models", [])
            if not models:
                _emit(
                    "GPU check: Ollama /api/ps returned no loaded models — "
                    "call may still be queued or model load in progress"
                )
                return
            cpu_only = True
            for m in models:
                name = m.get("name") or m.get("model")
                size = m.get("size") or 0
                vram = m.get("size_vram") or 0
                pct_gpu = (vram / size * 100) if size else 0
                where = "GPU" if vram > 0 else "CPU (NO GPU)"
                _emit(
                    f"GPU check: model={name} size={size:,}B vram={vram:,}B "
                    f"({pct_gpu:.0f}% on GPU) -> running_on={where}"
                )
                if vram > 0:
                    cpu_only = False
            if cpu_only and abort_event is not None:
                _emit(
                    "  >> ABORT: every loaded model is on CPU. Stopping the LLM "
                    "call immediately rather than waiting for the 60s timeout. "
                    "Fix the GPU on the Ollama host and re-trigger the email."
                )
                abort_event.set()
    except Exception as exc:
        _emit(f"GPU check: failed: {type(exc).__name__}: {exc}")
        if log is not None:
            log.append(traceback.format_exc())


def _extract_deal_info_sync(
    subject: str | None,
    body: str | None,
    log: list[str] | None = None,
) -> ExtractedDealInfo:
    """Call local Ollama LLM to extract deal fields from email subject+body.

    Appends diagnostic entries to ``log`` (caller-owned list) so failures
    can be surfaced to the UI as a downloadable .txt file.
    """
    import time
    import traceback
    from datetime import UTC, datetime

    def _emit(msg: str) -> None:
        line = f"[{datetime.now(UTC).isoformat()}] {msg}"
        logger.info(line)
        if log is not None:
            log.append(line)

    text = f"Subject: {subject or ''}\n\n{(body or '')[:2000]}"
    _emit("LLM extraction: start")
    _emit(f"  ollama_base_url={settings.ollama_base_url!r}")
    _emit(f"  ollama_model={settings.ollama_model!r}")
    _emit(f"  prompt_chars={len(text)}")
    _emit(f"  subject={subject!r}")

    t0 = time.monotonic()
    try:
        client = _llm_client()
        _emit("  client constructed (instructor + OpenAI shim)")
    except Exception as exc:
        _emit(f"FAIL: client construction error: {type(exc).__name__}: {exc}")
        if log is not None:
            log.append(traceback.format_exc())
        return ExtractedDealInfo()

    try:
        result = client.chat.completions.create(
            model=settings.ollama_model,
            response_model=ExtractedDealInfo,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a commercial real estate data extractor. "
                        "Extract structured deal information from broker emails. "
                        "Return null for any field you cannot find with reasonable confidence."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Extract deal information from this broker email:\n\n{text}"
                    ),
                },
            ],
            max_retries=2,
        )
        elapsed_ms = (time.monotonic() - t0) * 1000
        _emit(f"OK: LLM extraction succeeded in {elapsed_ms:.0f}ms")
        _emit(f"  address={result.address!r} (conf={result.address_confidence})")
        _emit(f"  asking_price={result.asking_price!r} (conf={result.price_confidence})")
        _emit(f"  unit_count={result.unit_count!r}")
        _emit(f"  property_type={result.property_type!r}")
        _emit(f"  broker={result.broker_name!r} <{result.broker_email!r}>")
        return result
    except Exception as exc:
        elapsed_ms = (time.monotonic() - t0) * 1000
        cause = type(exc).__name__
        _emit(f"FAIL: LLM extraction error after {elapsed_ms:.0f}ms: {cause}: {exc}")
        # Classify common failure modes for the user
        msg = str(exc).lower()
        if "connection" in msg or "refused" in msg or "unreachable" in msg:
            _emit("  >> classification: cannot reach Ollama service")
        elif "timeout" in msg or "timed out" in msg:
            _emit("  >> classification: request timed out")
        elif "model" in msg and ("not found" in msg or "404" in msg):
            _emit("  >> classification: model not pulled/registered on Ollama")
        elif "validation" in msg or "parse" in msg:
            _emit("  >> classification: model returned malformed JSON (instructor parse)")
        else:
            _emit("  >> classification: other (see traceback below)")
        if log is not None:
            log.append(traceback.format_exc())
        return ExtractedDealInfo()


async def _extract_deal_info(
    subject: str | None,
    body: str | None,
    log: list[str] | None = None,
) -> ExtractedDealInfo:
    """Async wrapper: run the LLM extraction with a 60s timeout and a parallel GPU check.

    The sync ``_extract_deal_info_sync`` is dispatched to a worker thread so we
    can enforce the timeout cooperatively. The GPU check runs as a sibling task
    so it lands in the same debug log regardless of whether the LLM call
    succeeded, failed, or hung.
    """
    import traceback
    from datetime import UTC, datetime

    def _emit(msg: str) -> None:
        line = f"[{datetime.now(UTC).isoformat()}] {msg}"
        logger.info(line)
        if log is not None:
            log.append(line)

    abort_event = asyncio.Event()
    gpu_task = asyncio.create_task(_gpu_inflight_check(log, abort_event=abort_event))
    llm_task = asyncio.create_task(
        asyncio.to_thread(_extract_deal_info_sync, subject, body, log)
    )
    abort_waiter = asyncio.create_task(abort_event.wait())

    try:
        done, _pending = await asyncio.wait(
            {llm_task, abort_waiter},
            timeout=_STEP_TIMEOUT_SECONDS,
            return_when=asyncio.FIRST_COMPLETED,
        )

        if llm_task in done:
            return llm_task.result()

        if abort_waiter in done:
            _emit(
                "ABORTED: GPU check detected CPU-only execution; LLM call "
                "abandoned. The worker thread will finish in the background "
                "but its result is discarded."
            )
            # Cancel the asyncio handle — the underlying thread keeps running
            # (Python limitation) but the Celery task returns immediately.
            llm_task.cancel()
            return ExtractedDealInfo()

        # Neither completed -> timeout fired
        _emit(
            f"FAIL: LLM extraction exceeded {_STEP_TIMEOUT_SECONDS:.0f}s timeout. "
            "Common causes: model running on CPU (see GPU check above), "
            "Ollama process unresponsive, or request stuck waiting on model load."
        )
        llm_task.cancel()
        return ExtractedDealInfo()
    except Exception as exc:
        _emit(f"FAIL: LLM extraction wrapper error: {type(exc).__name__}: {exc}")
        if log is not None:
            log.append(traceback.format_exc())
        return ExtractedDealInfo()
    finally:
        if not abort_waiter.done():
            abort_waiter.cancel()
        # Give the GPU check a moment to flush its lines into the log
        try:
            await asyncio.wait_for(gpu_task, timeout=5.0)
        except (asyncio.TimeoutError, Exception):
            if not gpu_task.done():
                gpu_task.cancel()


# ---------------------------------------------------------------------------
# OM reader (Claude, page citations) -- FOLLOWUPS 258
# ---------------------------------------------------------------------------

#: OM field key -> suggestion field_path the review/create routes already use.
_OM_FIELD_PATH = {"asking_price": "acquisition_cost"}

#: Claude takes 32 MB a request; base64 adds a third. Stay well under.
_OM_MAX_PDF_BYTES = 20 * 1024 * 1024

_STATE_CONFIDENCE = {"boxed": 1.0, "email": 0.9, "county": 0.9, "quoted": 0.3, "unsourced": 0.0}


def _staged_pdfs(attachments_meta: list[dict], r: Any) -> list[tuple[str, str, bytes]]:
    """(task_id, filename, bytes) for each staged PDF, biggest first, under the cap."""
    found: list[tuple[str, str, bytes]] = []
    for meta in own_files(attachments_meta):  # not the older versions set aside
        tid = meta.get("proforma_task_id")
        name = str(meta.get("filename") or "")
        if not tid or not name.lower().endswith(".pdf"):
            continue
        data = r.get(f"proforma:{tid}:file")
        if data:
            found.append((tid, name, data))
    found.sort(key=lambda t: len(t[2]), reverse=True)
    out, total = [], 0
    for item in found:
        if total + len(item[2]) > _OM_MAX_PDF_BYTES:
            continue
        out.append(item)
        total += len(item[2])
    return out


async def _read_om_for_email(
    email_row: Any,
    body_text: str | None,
    attachments_meta: list[dict],
    r: Any,
    debug_log: list[str],
) -> Any:
    """Run the OM reader on the email's PDFs + text. None on failure (logged)."""
    import time

    from app.services.om_pages import PdfPages
    from app.services.om_reader import OmDocument, OmNote, read_om
    from app.services.pdf_sandbox import PdfUnreadable

    pdfs = _staged_pdfs(attachments_meta, r)
    # Each PDF is read once in the PDF sandbox (memory and time capped)
    # before Claude sees it: one that cannot be read safely is left out with
    # a note, and the email's other files are read as usual.
    pages = PdfPages()
    docs: list[Any] = []
    unread: list[Any] = []
    for tid, name, data in pdfs:
        try:
            await asyncio.to_thread(pages.load, data)
        except PdfUnreadable as exc:
            debug_log.append(f"FAIL: PDF {name!r} not read: {exc.why}")
            unread.append(OmNote(text=f"{name}: {exc.reason}. It was not read; check it by hand."))
            continue
        docs.append(OmDocument(title=name, pdf=data, task_id=tid))
    if body_text:
        docs.append(OmDocument(
            title="Forwarded email",
            text=f"Subject: {email_row.subject or ''}\nFrom: {email_row.sender_email}\n\n{body_text}",
        ))
    if not docs:
        email_row.reader_notes = [n.as_dict() for n in unread]
        return None
    debug_log.append(
        f"OM reader: model={settings.om_reader_model} effort={settings.om_reader_effort} "
        f"pdfs={[d.title for d in docs if d.pdf]} email_text={'yes' if body_text else 'no'}"
    )
    t0 = time.monotonic()
    try:
        reading = await asyncio.to_thread(
            read_om, docs,
            api_key=settings.anthropic_api_key,
            model=settings.om_reader_model,
            effort=settings.om_reader_effort,
            page_reader=pages,
        )
    except Exception as exc:
        import traceback
        debug_log.append(f"FAIL: OM reader {type(exc).__name__}: {exc}")
        debug_log.append(traceback.format_exc())
        email_row.reader_notes = [
            *(n.as_dict() for n in unread),
            f"The OM reader failed ({type(exc).__name__}); fill the fields in by hand.",
        ]
        return None
    if unread:
        reading.notes = [*unread, *reading.notes]
    states: dict[str, int] = {}
    for f in reading.fields:
        states[f.state] = states.get(f.state, 0) + 1
    debug_log.append(
        f"OK: OM reader {time.monotonic() - t0:.1f}s model={reading.model} "
        f"tokens in={reading.usage['input_tokens']} out={reading.usage['output_tokens']} "
        f"fields={len(reading.fields)} states={states}"
    )
    for f in reading.fields:
        debug_log.append(
            f"  {f.key}: {f.printed!r} -> {f.normalized!r} [{f.state}] page={f.page}"
        )
    for item in reading.lines:
        debug_log.append(f"  {item.kind}: {item.parts!r} [{item.state}] page={item.page}")
    checks = getattr(reading, "checks", None)
    if checks is not None:
        debug_log.append(
            f"  checks: {checks.tied}/{checks.run} tie, second look={checks.second_look}, "
            f"missing={checks.missing}"
        )
        for c in checks.checks:
            debug_log.append(f"    {c.key}: {c.outcome}{' (fixed)' if c.fixed else ''} -- {c.detail}")
        email_row.om_checks = checks.as_dict()
    email_row.reader_notes = [n.as_dict() for n in reading.notes]
    # Every set of numbers the OM prints (268 slice 3); NULL for one set.
    models = reading.models_dict() if hasattr(reading, "models_dict") else None
    email_row.om_models = models
    for m in getattr(reading, "models", None) or []:
        if m.n == 1:
            continue
        debug_log.append(f"  model {m.n}: {m.name!r} ({m.kind}) fields={len(m.fields)} lines={len(m.lines)}"
                         + (f" checks {m.checks.tied}/{m.checks.run} tie" if m.checks is not None else ""))
    if models:
        debug_log.append(f"  recommended: model {models['recommended']} -- {models['reason']}")
    return reading


#: Oregon locator matches that are a real site address (not a street or an
#: intersection, which is all a "between X and Y" OM address gives).
_SITE_MATCHES = {"PointAddress", "StreetAddress", "StreetAddressExt", "Subaddress"}


async def _clean_address(reading: Any, debug_log: list[str]) -> None:
    """The OM's address as Oregon's address locator writes it (Steph 12-14).

    OMs print addresses loosely ("51376 Preble Way | La Pine, OR", no ZIP).
    A site-level match at score 90+ replaces the value the deal gets, ZIP
    included. Otherwise, when the OM prints a tax lot number, the county's
    records give the site address (``om_taxlot``). Anything less leaves the
    OM's text alone (it is still boxed on its page). Never fails the reading.
    """
    from app.utils.geocoder import geocode_oregon_address  # noqa: PLC0415

    f = next((x for x in reading.fields if x.key == "address" and x.normalized), None)
    if f is None:
        return
    query = " ".join(f.normalized.replace("|", ",").split())
    try:
        hit = await geocode_oregon_address(query, min_score=90, timeout=10.0, use_proxy=False)
    except Exception as exc:  # pragma: no cover - the helper already swallows errors
        debug_log.append(f"Address locator failed: {exc}")
        return
    if hit and hit.get("addr_type") in _SITE_MATCHES and hit.get("match_addr"):
        debug_log.append(f"Address cleaned: {f.normalized!r} -> {hit['match_addr']!r} "
                         f"({hit['addr_type']}, score {hit['score']})")
        f.normalized = str(hit["match_addr"])
        return
    # No street address to look up ("X Road between Y and Z"): the county's
    # records, by the tax lot number the OM prints (Steph 12-14).
    apn = next((x for x in reading.fields if x.key == "apn" and (x.normalized or x.printed)), None)
    if apn is not None:
        from app.services.om_taxlot import site_address  # noqa: PLC0415

        lot = (apn.normalized or apn.printed).split("|")[0].split(",")[0]
        found = await site_address(lot, f.printed or f.normalized)
        if found:
            address, where = found
            std = await geocode_oregon_address(address, min_score=90, timeout=10.0, use_proxy=False)
            if std and std.get("addr_type") in _SITE_MATCHES and std.get("match_addr"):
                address = str(std["match_addr"])
            debug_log.append(f"Address from tax lot {lot!r} ({where}): {f.normalized!r} -> {address!r}")
            f.normalized = address
            return
        debug_log.append(f"Tax lot {lot!r}: no county record found")
    debug_log.append(f"Address left as printed: {f.normalized!r} (locator: "
                     f"{(hit or {}).get('addr_type') or 'no match'})")


async def _county_facts(session: Any, email_row: Any, reading: Any, debug_log: list[str], *,
                        web: Any = None) -> None:
    """What the OM leaves out, from the county's records (Steph 12-23).

    Lot size, year built, building size and the tax billed, for the lot
    the OM's tax lot number (or Portland-area address) names; FLATS' stored
    copy first for Multnomah, Washington and Clackamas (``om_county_facts``).
    Each fills only an empty field, marked as the county's; the OM's own
    figure wins, with a note when the two differ a lot. Never fails the
    reading.
    """
    from app.services import om_county_facts as ocf  # noqa: PLC0415
    from app.services.om_reader import OmNote  # noqa: PLC0415

    apn, om_text, address = ocf.reading_inputs(reading)
    gaps = ocf.missing(reading)
    if (not apn and not address) or not gaps:
        return  # nothing to place, or the OM offers every figure: trust it
    # The tax bill rides along for information when the OM prints its own.
    want = sorted({*gaps, "assessor_tax"})
    try:
        if web is None:
            async with ocf.Web() as live:
                found = await ocf.look_up(apn, om_text, address=address, web=live,
                                          flats=ocf.flats_reader(session), want=want)
        else:
            found = await ocf.look_up(apn, om_text, address=address, web=web,
                                      flats=ocf.flats_reader(session), want=want)
    except Exception as exc:
        debug_log.append(f"County records lookup failed: {type(exc).__name__}: {exc}")
        return
    if found is None:
        debug_log.append(f"County records: nothing found for {apn or address!r}")
        return
    debug_log.extend(found.log)
    notes = ocf.apply(reading, found)
    for key in ocf.KEYS:
        f = next((x for x in reading.fields if x.key == key and x.state == ocf.STATE), None)
        if f is not None:
            debug_log.append(f"  {key}: {f.printed!r} from the county's records")
    for fact in getattr(reading, "county_info", None) or []:
        debug_log.append(f"  {fact.key}: {fact.shown!r} from the county's records, for information only "
                         "(the OM prints its own)")
    if notes:
        reading.notes = [*reading.notes, *(OmNote(text=t) for t in notes)]
    email_row.reader_notes = [n.as_dict() for n in reading.notes]
    if getattr(reading, "models", None):
        email_row.om_models = reading.models_dict()


def _info_from_reading(reading: Any) -> ExtractedDealInfo:
    """The few fields the ready email and old callers use, from pre-filled ones only."""
    vals = {f.key: f.normalized for f in reading.fields if f.prefill}
    price = vals.get("asking_price")
    units = vals.get("unit_count")
    return ExtractedDealInfo(
        address=vals.get("address"),
        asking_price=float(price) if price else None,
        unit_count=int(units) if units else None,
        property_type=vals.get("property_type"),
        broker_name=vals.get("broker_name"),
        broker_email=vals.get("broker_email"),
    )


def _persist_om_models(session: Any, email_row: Any, reading: Any) -> int:
    """Each other set's own fields and lines (268 slice 3), as suggestions
    whose path carries the set's prefix (``m2.noi``, ``m2.om_expense_1``)."""
    n = 0
    for m in getattr(reading, "models", None) or []:
        if m.n == 1:
            continue
        n += _persist_om_fields(session, email_row, reading, fields=m.fields, prefix=m.prefix)
        n += _persist_om_lines(session, email_row, reading, lines=[*m.units, *m.lines], prefix=m.prefix)
    return n


def _persist_om_fields(session: Any, email_row: Any, reading: Any, *,
                       fields: Any = None, prefix: str = "") -> int:
    """One suggestion per field the reader returned, with where it sits.

    ``suggested_value`` is set only for a value whose source was found (boxed
    on the PDF page, or quoted from the email): anything else keeps what
    Claude said in ``printed_value`` but never reaches the deal unless Steph
    types it in on the review page.
    """
    from app.models.email_ingest import EmailDealSuggestion, SuggestionSourceType

    n = 0
    for f in reading.fields if fields is None else fields:
        session.add(EmailDealSuggestion(
            inbound_email_id=email_row.id,
            opportunity_id=None,
            field_path=prefix + _OM_FIELD_PATH.get(f.key, f.key),
            suggested_value=f.normalized if f.prefill else None,
            confidence=_STATE_CONFIDENCE.get(f.state, 0.0),
            source_type=SuggestionSourceType.om_reader.value,
            printed_value=f.printed,
            source_state=f.state,
            source_task_id=f.task_id,
            source_page=f.page,
            source_quote=(f.quote or None),
            source_boxes=[b.as_dict() for b in f.boxes] or None,
        ))
        n += 1
    if fields is None:
        # A county figure the OM prints its own of: shown, never pre-filled.
        from app.services.om_county_facts import INFO, STATE  # noqa: PLC0415

        for fact in getattr(reading, "county_info", None) or []:
            session.add(EmailDealSuggestion(
                inbound_email_id=email_row.id, opportunity_id=None, field_path=INFO + fact.key,
                suggested_value=None, confidence=0.0, source_type=SuggestionSourceType.om_reader.value,
                printed_value=fact.shown, source_state=STATE, source_quote=fact.quote,
            ))
            n += 1
    return n


def _persist_om_lines(session: Any, email_row: Any, reading: Any, *,
                      lines: Any = None, prefix: str = "") -> int:
    """One suggestion per unit-mix or expense line (FOLLOWUPS 264).

    ``field_path`` is ``om_unit_<n>`` / ``om_expense_<n>``; ``printed_value``
    holds the line's values as JSON whether or not its amount was found, and
    ``suggested_value`` the same JSON only when it was (the review page ticks
    only those).
    """
    import json as _json

    from app.models.email_ingest import EmailDealSuggestion, SuggestionSourceType

    n = 0
    counters = {"unit": 0, "expense": 0, "income": 0}
    for item in (getattr(reading, "lines", None) or []) if lines is None else lines:
        values = item.values()
        if values is None:
            continue
        counters[item.kind] += 1
        as_json = _json.dumps(values)
        session.add(EmailDealSuggestion(
            inbound_email_id=email_row.id,
            opportunity_id=None,
            field_path=f"{prefix}om_{item.kind}_{counters[item.kind]}",
            suggested_value=as_json if item.prefill else None,
            confidence=_STATE_CONFIDENCE.get(item.state, 0.0),
            source_type=SuggestionSourceType.om_reader.value,
            printed_value=as_json,
            source_state=item.state,
            source_task_id=item.task_id,
            source_page=item.page,
            source_quote=(item.quote or None),
            source_boxes=[b.as_dict() for b in item.boxes] or None,
        ))
        n += 1
    return n


# ---------------------------------------------------------------------------
# MIME parsing
# ---------------------------------------------------------------------------

def _parse_mime(raw_mime_b64: str | None) -> tuple[str | None, list[dict]]:
    """Return (body_text, attachments_meta) from base64-encoded raw MIME."""
    if not raw_mime_b64:
        return None, []

    try:
        raw_bytes = base64.b64decode(raw_mime_b64)
        msg = email_lib.message_from_bytes(raw_bytes)
    except Exception as exc:
        logger.warning("MIME decode failed: %s", exc)
        return None, []

    body_parts: list[str] = []
    attachments: list[dict] = []

    for part in msg.walk():
        content_type = part.get_content_type()
        disposition = str(part.get("Content-Disposition", ""))

        if "attachment" in disposition or part.get_filename():
            filename = part.get_filename() or "attachment"
            payload = part.get_payload(decode=True)
            size = len(payload) if payload else 0
            attachments.append({
                "filename": filename,
                "content_type": content_type,
                "size_bytes": size,
                "payload_b64": base64.b64encode(payload).decode() if payload else None,
            })
        elif content_type == "text/plain" and "attachment" not in disposition:
            payload = part.get_payload(decode=True)
            if payload:
                charset = part.get_content_charset() or "utf-8"
                try:
                    body_parts.append(payload.decode(charset, errors="replace"))
                except Exception:
                    body_parts.append(payload.decode("utf-8", errors="replace"))

    body_text = "\n\n".join(body_parts) if body_parts else None
    return body_text, attachments


# ---------------------------------------------------------------------------
# Async core
# ---------------------------------------------------------------------------

async def _fetch_resend_raw_mime(
    resend_email_id: str,
    log: list[str] | None = None,
) -> str | None:
    """Fetch raw MIME from Resend received-email API. Returns base64-encoded bytes or None on failure."""
    import time
    import traceback
    from datetime import UTC, datetime

    def _emit(msg: str) -> None:
        line = f"[{datetime.now(UTC).isoformat()}] {msg}"
        logger.info(line)
        if log is not None:
            log.append(line)

    if not settings.resend_api_key:
        _emit("FAIL: resend_api_key not configured")
        return None

    _emit(f"Resend MIME fetch: start (email_id={resend_email_id})")
    t0 = time.monotonic()
    try:
        import httpx
        async with httpx.AsyncClient(timeout=30.0) as client:
            meta_resp = await client.get(
                f"https://api.resend.com/emails/receiving/{resend_email_id}",
                headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            )
            _emit(f"  metadata GET status={meta_resp.status_code}")
            meta_resp.raise_for_status()
            meta = meta_resp.json()
            raw_obj = meta.get("raw") or {}
            download_url = raw_obj.get("download_url")
            if not download_url:
                _emit("FAIL: response missing raw.download_url")
                return None

            raw_resp = await client.get(download_url)
            _emit(f"  raw MIME GET status={raw_resp.status_code} bytes={len(raw_resp.content)}")
            raw_resp.raise_for_status()
            elapsed_ms = (time.monotonic() - t0) * 1000
            _emit(f"OK: raw MIME fetched in {elapsed_ms:.0f}ms")
            return base64.b64encode(raw_resp.content).decode()
    except Exception as exc:
        elapsed_ms = (time.monotonic() - t0) * 1000
        _emit(f"FAIL: Resend MIME fetch after {elapsed_ms:.0f}ms: {type(exc).__name__}: {exc}")
        if log is not None:
            log.append(traceback.format_exc())
        return None


async def _process_async(inbound_email_id: str, resend_email_id: str) -> None:
    from app.db import AsyncSessionLocal
    from app.models.email_ingest import InboundEmail, InboundEmailStatus

    email_uuid = UUID(inbound_email_id)
    debug_log: list[str] = []

    async with AsyncSessionLocal() as session:
        email_row = await session.get(InboundEmail, email_uuid)
        if email_row is None:
            logger.error("InboundEmail %s not found", inbound_email_id)
            return

        try:
            email_row.status = InboundEmailStatus.processing.value
            await session.commit()

            debug_log.append(f"inbound_email_id={inbound_email_id}")
            debug_log.append(f"resend_email_id={resend_email_id}")

            # --- Fetch raw MIME from Resend (60s ceiling) ---
            try:
                raw_mime_b64 = await asyncio.wait_for(
                    _fetch_resend_raw_mime(resend_email_id, log=debug_log),
                    timeout=_STEP_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                raw_mime_b64 = None
                debug_log.append(
                    f"FAIL: Resend MIME fetch exceeded {_STEP_TIMEOUT_SECONDS:.0f}s timeout"
                )
            email_row.raw_mime_b64 = raw_mime_b64
            email_row.message_id = _message_id(raw_mime_b64)

            # --- Parse MIME ---
            body_text, attachments = _parse_mime(raw_mime_b64)
            debug_log.append(
                f"MIME parse: body_chars={len(body_text or '')}, attachments={len(attachments)}"
            )
            email_row.body_text = body_text
            # Strip raw MIME after parsing (72h retention not needed at task time)
            email_row.raw_mime_b64 = None

            # --- Stage proforma attachments in Redis before flushing meta ---
            # Each .xlsx/.pdf gets a task_id so the deal-setup wizard can load
            # it directly from Redis without re-upload (feature parity with
            # manual upload flow). payload_b64 is kept in `attachments` but
            # stripped from attachments_meta stored to the DB.
            import redis as _redis  # type: ignore
            _r = _redis.from_url(settings.redis_url, decode_responses=False)

            attachments_meta: list[dict] = []
            seen: set[str] = set()
            for att in attachments:
                meta: dict = {k: v for k, v in att.items() if k != "payload_b64"}
                if att.get("payload_b64"):
                    data = base64.b64decode(att["payload_b64"])
                    sha = file_sha(data)
                    if sha in seen:  # attached twice: one copy is enough
                        debug_log.append(f"Attached twice, one kept: {att.get('filename')!r}")
                        continue
                    seen.add(sha)
                    staged = stage_file(
                        _r, email_row.org_id, att.get("filename") or "", data, debug_log,
                    )
                    if staged:
                        meta["proforma_task_id"] = staged
                        meta["sha256"] = sha
                attachments_meta.append(meta)

            email_row.attachments_meta = attachments_meta
            await session.commit()

            # --- Several properties in one email: one job each (FOLLOWUPS 272)
            children = await _split(session, email_row, attachments_meta, _r, debug_log)
            if children is not None:
                await _start_jobs(email_row, children)
                return
            attachments_meta = list(email_row.attachments_meta or [])

            # --- The same files were sent before: not read again (FOLLOWUPS 275)
            earlier = await _already_sent(session, email_row, attachments_meta, _r, debug_log)
            if earlier is not None:
                await _notify_duplicate(session, email_row, earlier)
                return

            # --- Resolve org ---
            from app.models.org import Organization
            org = await session.get(Organization, email_row.org_id)
            if org is None:
                raise ValueError(f"Org {email_row.org_id} not found")

            info = await _read_job(session, email_row, body_text, attachments_meta, _r, debug_log)

            # --- Notification: files ready for review ---
            await _notify_org(org, email_row, info)

        except Exception as exc:
            await _mark_failed(session, email_row, exc, debug_log)
            # Say so, so Steph is not left waiting on a reading that stopped.
            from types import SimpleNamespace  # noqa: PLC0415

            await _notify_org(SimpleNamespace(id=email_row.org_id), email_row, ExtractedDealInfo())


async def _mark_failed(session: Any, row: Any, exc: Exception, debug_log: list[str]) -> None:
    import traceback

    from app.models.email_ingest import InboundEmailStatus

    logger.exception("OM job failed for %s", getattr(row, "id", "?"))
    debug_log.append(f"FAIL: pipeline exception {type(exc).__name__}: {exc}")
    debug_log.append(traceback.format_exc())
    try:
        row.status = InboundEmailStatus.failed.value
        row.error_message = str(exc)[:500]
        row.debug_log = "\n".join(debug_log)[-50000:]
        await session.commit()
    except Exception:
        pass


_PROFORMA_TTL = 7 * 86_400  # 7 days, same as manual upload
_PROFORMA_EXTS = {"xlsx", "xlsm", "xlsb", "pdf"}


def stage_file(r: Any, org_id: Any, filename: str, data: bytes, debug_log: list[str]) -> str | None:
    """Stage one .xlsx/.pdf in Redis for the review page and the wizard.

    Returns its task id, or None for a file of another kind (left unstaged).
    """
    import os
    import uuid

    ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
    if ext not in _PROFORMA_EXTS or not data:
        return None
    task_id = str(uuid.uuid4())
    file_kind = "xlsx" if ext in {"xlsx", "xlsm", "xlsb"} else "doc"
    file_hash = file_sha(data)
    r.set(f"proforma:{task_id}:file", data, ex=_PROFORMA_TTL)
    r.set(f"proforma:{task_id}:filename", filename.encode(), ex=_PROFORMA_TTL)
    r.set(f"proforma:{task_id}:kind", file_kind.encode(), ex=_PROFORMA_TTL)
    r.set(f"proforma:{task_id}:file_hash", file_hash.encode(), ex=_PROFORMA_TTL)
    r.set(f"proforma:{task_id}:org_id", str(org_id).encode(), ex=_PROFORMA_TTL)
    debug_log.append(f"Staged proforma: {filename!r} task_id={task_id} kind={file_kind}")
    return task_id


async def _read_job(
    session: Any,
    email_row: Any,
    body_text: str | None,
    attachments_meta: list[dict],
    r: Any,
    debug_log: list[str],
) -> "ExtractedDealInfo":
    """Read one property's files, store the suggestions, park it for review."""
    from app.models.email_ingest import InboundEmailStatus

    # --- Reading: Claude reads the OM with page citations when a key
    # is set (FOLLOWUPS 258); otherwise the old email-text-only path.
    om_reading = None
    if settings.anthropic_api_key and (body_text or _staged_pdfs(attachments_meta, r)):
        om_reading = await _read_om_for_email(
            email_row, body_text, attachments_meta, r, debug_log
        )
    if om_reading is not None:
        await _clean_address(om_reading, debug_log)
        await _county_facts(session, email_row, om_reading, debug_log)
        info = _info_from_reading(om_reading)
    elif settings.anthropic_api_key:
        info = ExtractedDealInfo()
    else:
        # --- LLM extraction (60s timeout + parallel GPU usage check) ---
        info = await _extract_deal_info(email_row.subject, body_text, log=debug_log)

    # --- Collect staged proforma task IDs ---
    # Opportunities are NOT created here; the user assigns deal names
    # and file configs in the review page config table, then submits
    # to create deals. proforma_task_ids lets the review route know
    # which Redis keys hold the staged files.
    all_task_ids = [m["proforma_task_id"] for m in own_files(attachments_meta)]

    # --- Email-level suggestions (context for the review page) ---
    # opportunity_id is nullable — suggestions are email-scoped here;
    # they get linked to Opportunities when the user creates deals.
    # Includes broker_name/broker_email so review-submit can
    # find-or-create a Broker and link it to the Opportunity.
    if om_reading is not None:
        n_suggestions = _persist_om_fields(session, email_row, om_reading)
        n_suggestions += _persist_om_lines(session, email_row, om_reading)
        n_suggestions += _persist_om_models(session, email_row, om_reading)
    else:
        n_suggestions = await _persist_suggestions(session, email_row.id, info)
    debug_log.append(f"Suggestions persisted: {n_suggestions}")

    email_row.proforma_task_ids = all_task_ids
    await session.flush()
    if om_reading is not None:
        from app.services.om_derived import add_derived  # noqa: PLC0415

        await add_derived(session, email_row.id)  # occupancy, other income (Steph 12-16)

    email_row.status = InboundEmailStatus.pending_review.value
    debug_log.append(
        f"OK: staged {len(all_task_ids)} proforma file(s); awaiting user review"
    )
    email_row.debug_log = "\n".join(debug_log)[-50000:]
    await session.commit()
    return info


# ---------------------------------------------------------------------------
# Batches: several properties in one email or upload (FOLLOWUPS 272)
# ---------------------------------------------------------------------------

READ_JOB_TASK = "app.tasks.email_ingest.read_om_job"
UPLOAD_TASK = "app.tasks.email_ingest.process_om_upload"


async def _split(
    session: Any,
    email_row: Any,
    attachments_meta: list[dict],
    r: Any,
    debug_log: list[str],
    *,
    client: Any = None,
) -> list[Any] | None:
    """One child job per property when the files are several; else None.

    Only when two or more PDFs came in: Claude sorts them (and any
    spreadsheets, by name) by property. One property is read as before, on
    the row itself. The email text stays on the parent: a batch email's text
    speaks of all of them, so no single property's reading quotes it.
    """
    import uuid

    from app.models.email_ingest import InboundEmail, InboundEmailStatus
    from app.services import om_batch
    from app.services.om_duplicates import find_earlier, refresh_files

    staged = [m for m in attachments_meta if m.get("proforma_task_id")]
    pdfs = [m for m in staged if str(m.get("filename") or "").lower().endswith(".pdf")]
    if len(pdfs) < 2 or not settings.anthropic_api_key:
        return None
    if len(staged) > om_batch.MAX_FILES:
        debug_log.append(
            f"Batch: {len(staged)} files; only the first {om_batch.MAX_FILES} are read"
        )
        staged = staged[: om_batch.MAX_FILES]
    files = []
    for i, m in enumerate(staged, 1):
        name = str(m.get("filename") or f"file {i}")
        head, about = None, ""
        if name.lower().endswith(".pdf"):
            data = r.get(f"proforma:{m['proforma_task_id']}:file")
            if data:
                head, about = await asyncio.to_thread(om_batch.head_and_about, data)
        files.append(om_batch.BatchFile(
            n=i, filename=name, task_id=m["proforma_task_id"], head=head, about=about,
        ))
    try:
        groups, reply = await asyncio.to_thread(
            om_batch.group_files, files,
            api_key=settings.anthropic_api_key, model=settings.om_reader_model, client=client,
        )
        debug_log.append("Batch grouping reply:\n" + reply.strip())
    except Exception as exc:
        groups = om_batch.one_each(files)
        debug_log.append(
            f"Batch grouping failed ({type(exc).__name__}: {exc}); one job per PDF"
        )
    # Older versions are set aside: kept on the job by name, never read. New
    # dicts, so the JSON column sees the change.
    older = {files[n - 1].task_id for g in groups for n in g.older}
    if older:
        debug_log.append(
            f"Older versions, not read: {[f.filename for f in files if f.task_id in older]}"
        )

    def _marked(m: dict) -> dict:
        return {**m, "superseded": True} if m.get("proforma_task_id") in older else m

    if len(groups) <= 1:
        debug_log.append("Batch: one property; read together")
        if older:
            email_row.attachments_meta = [_marked(m) for m in attachments_meta]
            await session.commit()
        return None

    by_n = {f.n: _marked(m) for f, m in zip(files, staged)}
    children = []
    for g in groups:
        metas = [by_n[n] for n in [*g.members, *g.older]]
        earlier = await find_earlier(session, email_row, metas)
        if earlier is not None:
            refresh_files(r, earlier, metas)
            debug_log.append(f"Already sent as {earlier.id}; not read again: {g.label!r}")
        child = InboundEmail(
            id=uuid.uuid4(),
            org_id=email_row.org_id,
            parent_id=email_row.id,
            source=email_row.source or "email",
            sender_email=email_row.sender_email,
            sender_name=email_row.sender_name,
            subject=g.label or str(metas[0].get("filename") or "") or email_row.subject,
            to_address=email_row.to_address,
            preset=email_row.preset,
            status=(
                InboundEmailStatus.pending if earlier is None else InboundEmailStatus.duplicate
            ).value,
            duplicate_of_id=earlier.id if earlier is not None else None,
            # The batch's own time: which of two copies came first goes by it.
            received_at=email_row.received_at,
            attachments_meta=metas,
            proforma_task_ids=[m["proforma_task_id"] for m in live_files(metas)],
            reader_notes=[],
        )
        session.add(child)
        children.append(child)
        debug_log.append(
            f"Batch job {child.id}: {child.subject!r} <- {[m.get('filename') for m in metas]}"
        )
    email_row.status = InboundEmailStatus.split.value
    email_row.debug_log = "\n".join(debug_log)[-50000:]
    await session.commit()
    return children


async def _already_sent(
    session: Any, row: Any, attachments_meta: list[dict], r: Any, debug_log: list[str],
) -> Any | None:
    """Park the row as a duplicate when an earlier job had all its files."""
    from app.models.email_ingest import InboundEmailStatus
    from app.services.om_duplicates import find_earlier, refresh_files

    earlier = await find_earlier(session, row, attachments_meta)
    if earlier is None:
        return None
    refresh_files(r, earlier, attachments_meta)
    debug_log.append(f"Already sent as {earlier.id}; not read again")
    row.status = InboundEmailStatus.duplicate.value
    row.duplicate_of_id = earlier.id
    row.proforma_task_ids = [m["proforma_task_id"] for m in live_files(attachments_meta)]
    row.debug_log = "\n".join(debug_log)[-50000:]
    await session.commit()
    return earlier


async def _start_jobs(parent: Any, children: list[Any]) -> None:
    """Queue the jobs to read; when every one was sent before, close the batch."""
    todo = [c for c in children if c.status == "pending"]
    _enqueue_jobs(todo)
    if not todo:
        await _finish_batch(parent.id)


def _enqueue_jobs(children: list[Any]) -> None:
    """Queue one reading per child; a queue that is down fails that job."""
    for child in children:
        try:
            read_om_job.delay(str(child.id))
        except Exception as exc:  # broker down: the board shows it stuck otherwise
            logger.warning("Could not queue OM job %s: %s", child.id, exc)


async def _read_job_async(job_id: str) -> None:
    import redis as _redis  # type: ignore

    from app.db import AsyncSessionLocal
    from app.models.email_ingest import InboundEmail, InboundEmailStatus

    parent_id = None
    async with AsyncSessionLocal() as session:
        row = await session.get(InboundEmail, UUID(job_id))
        if row is None:
            logger.error("OM job %s not found", job_id)
            return
        if row.status == InboundEmailStatus.deleted.value:
            return  # taken off the inbox while it waited
        parent_id = row.parent_id
        debug_log = [f"inbound_email_id={job_id}", f"batch parent={parent_id}"]
        try:
            row.status = InboundEmailStatus.processing.value
            await session.commit()
            r = _redis.from_url(settings.redis_url, decode_responses=False)
            await _read_job(session, row, row.body_text, list(row.attachments_meta or []), r, debug_log)
        except Exception as exc:
            await _mark_failed(session, row, exc, debug_log)
    if parent_id is not None:
        await _finish_batch(parent_id)


async def _job_info(session: Any, row_ids: list[Any]) -> dict[Any, "ExtractedDealInfo"]:
    """Address and price per job, from its pre-filled suggestions."""
    from sqlalchemy import select

    from app.models.email_ingest import EmailDealSuggestion

    out: dict[Any, ExtractedDealInfo] = {i: ExtractedDealInfo() for i in row_ids}
    if not row_ids:
        return out
    res = await session.execute(
        select(EmailDealSuggestion).where(
            EmailDealSuggestion.inbound_email_id.in_(row_ids),
            EmailDealSuggestion.field_path.in_(["address", "acquisition_cost"]),
        )
    )
    for s in res.scalars().all():
        info = out[s.inbound_email_id]
        if s.field_path == "address" and s.suggested_value:
            info.address = s.suggested_value
        elif s.field_path == "acquisition_cost" and s.suggested_value:
            try:
                info.asking_price = float(s.suggested_value)
            except ValueError:
                pass
    return out


async def _finish_batch(parent_id: Any) -> None:
    """When every job of a split email is done, send its one reply (once)."""
    from sqlalchemy import func, select, update

    from app.db import AsyncSessionLocal
    from app.models.email_ingest import InboundEmail
    from app.services.om_batch import batch_reply

    async with AsyncSessionLocal() as session:
        res = await session.execute(
            select(InboundEmail)
            .where(InboundEmail.parent_id == parent_id, InboundEmail.status != "deleted")
            .order_by(InboundEmail.subject)
        )
        jobs = list(res.scalars().all())
        if not jobs or any(j.status in ("pending", "processing") for j in jobs):
            return
        claimed = await session.execute(
            update(InboundEmail)
            .where(InboundEmail.id == parent_id, InboundEmail.notified_at.is_(None))
            .values(notified_at=func.now())
            .returning(InboundEmail.id)
        )
        if claimed.first() is None:
            return
        await session.commit()
        parent = await session.get(InboundEmail, parent_id)
        if parent is None or (parent.source or "email") != "email":
            return
        # A repeat is named by what the first one read.
        repeats = {j.id: j.duplicate_of_id for j in jobs if j.status == "duplicate"}
        firsts = {e.id: e for e in (await session.execute(
            select(InboundEmail).where(InboundEmail.id.in_([i for i in repeats.values() if i]))
        )).scalars().all()}
        earlier = {j: firsts[first] for j, first in repeats.items() if first in firsts}
        infos = await _job_info(session, [*(j.id for j in jobs), *firsts])
        subject, body = batch_reply(
            parent,
            [(j, infos[earlier[j.id].id if j.id in earlier else j.id]) for j in jobs],
            settings.app_base_url,
            earlier,
        )
    await _send_om_email(parent, subject, body)


async def _upload_async(parent_id: str) -> None:
    """An upload from the OM inbox page: sort by property, then read each."""
    import redis as _redis  # type: ignore

    from app.db import AsyncSessionLocal
    from app.models.email_ingest import InboundEmail, InboundEmailStatus

    async with AsyncSessionLocal() as session:
        row = await session.get(InboundEmail, UUID(parent_id))
        if row is None:
            logger.error("OM upload %s not found", parent_id)
            return
        debug_log = [f"inbound_email_id={parent_id}", "source=upload"]
        try:
            row.status = InboundEmailStatus.processing.value
            await session.commit()
            r = _redis.from_url(settings.redis_url, decode_responses=False)
            meta = list(row.attachments_meta or [])
            children = await _split(session, row, meta, r, debug_log)
            if children is not None:
                await _start_jobs(row, children)
                return
            meta = list(row.attachments_meta or [])
            if await _already_sent(session, row, meta, r, debug_log) is not None:
                return
            await _read_job(session, row, None, meta, r, debug_log)
        except Exception as exc:
            await _mark_failed(session, row, exc, debug_log)


def _message_id(raw_mime_b64: str | None) -> str | None:
    """The forwarded email's Message-ID, so the ready email threads under it."""
    if not raw_mime_b64:
        return None
    try:
        msg = email_lib.message_from_bytes(base64.b64decode(raw_mime_b64))
        mid = (msg.get("Message-ID") or "").strip()
        return mid or None
    except Exception:
        return None


def models_line(stored: dict | None) -> str:
    """One line naming the sets of numbers the OM prints and the one Claude
    recommends (268 slice 3); empty for a one-set OM."""
    models = list((stored or {}).get("models") or [])
    if len(models) < 2:
        return ""
    names = [str(m.get("name") or f"Set {m.get('n')}") for m in models]
    pick = next((m for m in models if m.get("n") == stored.get("recommended")), models[0])
    reason = str(stored.get("reason") or "").strip().rstrip(".")
    return (f"The OM prints {len(models)} sets of numbers: {', '.join(names)}. "
            f"Claude recommends {pick.get('name') or 'the first'}" + (f": {reason}." if reason else "."))


def ready_email(email_row: Any, info: "ExtractedDealInfo") -> tuple[str, str]:
    """Subject and body of the ready email: complete, or what is missing or off.

    Brief on purpose (Steph 12-13): the status, the totals that do not add up,
    what the OM does not print, and the link; the review page does the rest.
    """
    from app.services.om_presets import PRESET_LABELS  # noqa: PLC0415

    subject = (email_row.subject or "").strip() or f"Deal from {email_row.sender_email}"
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    from app.services.om_checks import summarize  # noqa: PLC0415

    view = summarize(email_row.om_checks)
    head = []
    where = info.address or "(address not found)"
    price = "${:,.0f}".format(info.asking_price) if info.asking_price else "price not found"
    head.append(f"Read: {where}, asking {price}.")
    preset = PRESET_LABELS.get(email_row.preset or "", "")
    if preset:
        head.append(f"Deal type: {preset}.")
    lines = [" ".join(head), ""]
    sets = models_line(getattr(email_row, "om_models", None))
    if sets:
        lines = [" ".join(head), sets, ""]
    if getattr(email_row, "status", None) == "failed":
        lines = [f"Status: could not be read ({email_row.error_message or 'unknown error'}).",
                 "Open it to see what came in, or forward it again."]
    elif view is None:
        lines.append("Status: read, but not checked. Look over the numbers before creating the deal.")
    elif view["complete"]:
        lines.append(f"Status: complete. All {view['run']} checks tie.")
    else:
        lines.append(f"Status: needs a look ({view['tied']} of {view['run']} checks tie).")
        if view["asks"]:
            lines += ["", "Does not add up:"]
            lines += [f"- {c.get('label')}: {c.get('detail')}" for c in view["asks"]]
        if view["notes"]:
            lines += ["", "Two places disagree (the statement or rent roll is used):"]
            lines += [f"- {c.get('label')}: {c.get('detail')}" for c in view["notes"]]
        if view["missing"]:
            lines += ["", "Not in the OM: " + ", ".join(view["missing"]) + "."]
        if not view["run"]:
            lines.append("Nothing could be checked against a total.")
        from app.services.om_broker_note import broker_note  # noqa: PLC0415

        note = broker_note(view["missing"], address=info.address or "",
                           broker_name=info.broker_name or "", broker_email=info.broker_email or "")
        if note is not None:
            to = f" (to {note.to})" if note.to else ""
            lines += ["", f"Note for the broker{to}, ready to copy:", "", note.body]
    from app.services.om_batch import older_note  # noqa: PLC0415

    older = older_note(email_row)
    if older:
        lines += ["", older]
    lines += ["", f"{settings.app_base_url}/ui/deals/email/{email_row.id}/review"]
    return subject, "\n".join(lines)


async def _notify_duplicate(session: Any, email_row: Any, earlier: Any) -> None:
    """Say the OM was already sent, with the first one's link."""
    from app.services.om_batch import sent_on  # noqa: PLC0415

    if (email_row.source or "email") != "email":
        return
    info = (await _job_info(session, [earlier.id]))[earlier.id]
    subject = (email_row.subject or "").strip() or f"Deal from {email_row.sender_email}"
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    where = info.address or earlier.subject or "this OM"
    await _send_om_email(email_row, subject, "\n".join([
        f"Already sent {sent_on(earlier)}: {where}. The file is the same, so it was not read again.",
        "If the email itself says something new (a price change), press Read anyway on the OM Inbox.",
        "",
        f"First one: {settings.app_base_url}/ui/deals/email/{earlier.id}/review",
        f"OM Inbox: {settings.app_base_url}/ui/email-inbox",
    ]))


async def _notify_org(
    org: Any,
    email_row: Any,
    info: "ExtractedDealInfo",
) -> None:
    """Tell Steph the reading is done, and what it found.

    Only for a forwarded email (an upload is watched on the board); see
    ``_send_om_email`` for who gets it.
    """
    if (getattr(email_row, "source", None) or "email") != "email":
        return
    try:
        subject, body = ready_email(email_row, info)
    except Exception as exc:
        logger.warning("Ready email not built: %s", exc)
        return
    await _send_om_email(email_row, subject, body)


async def _send_om_email(email_row: Any, subject: str, body: str) -> None:
    """Send the "OM read" email: to ``settings.om_notify_to`` and nobody else.

    Steph 12-13: no notification goes outside. When that address forwarded
    the email, it is a reply threaded under the forward; when someone else
    did, it is a separate summary naming who sent it.
    """
    to = (settings.om_notify_to or "").strip()
    if not settings.resend_api_key or not to:
        return

    try:
        import httpx

        payload: dict[str, Any] = {
            "from": f"{settings.email_from_name} <{settings.email_from}>",
            "to": [to],
            "text": body,
        }
        sender = (email_row.sender_email or "").strip()
        mid = getattr(email_row, "message_id", None) or _message_id(email_row.raw_mime_b64)
        if sender.lower() == to.lower():
            payload["subject"] = subject
            if mid:
                payload["headers"] = {"In-Reply-To": mid, "References": mid}
        else:
            payload["subject"] = f"OM read: {(email_row.subject or '').strip() or '(no subject)'}"
            payload["text"] = f"Sent in by {sender or 'an unknown sender'}.\n\n{body}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                json=payload,
                headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            )
        if resp.status_code >= 300:
            logger.warning("Ready email refused (%s): %s", resp.status_code, resp.text[:300])
    except Exception as exc:
        logger.warning("Notification email failed: %s", exc)


# ---------------------------------------------------------------------------
# Celery task entry point
# ---------------------------------------------------------------------------

async def _with_fresh_loop(fn, *args):
    """Dispose the shared async engine at start and end of each task so its
    asyncpg connection pool stays aligned with the current asyncio.run() loop.

    See ``app/tasks/export.py`` for the same pattern. Celery's prefork worker
    reuses processes; without dispose, a second task in the same process
    crashes with "Future attached to a different loop" because pooled
    connections hold transport futures bound to the previous (now-closed) loop.
    """
    from app.db import engine as _db_engine  # noqa: PLC0415
    try:
        await _db_engine.dispose()
        return await fn(*args)
    finally:
        await _db_engine.dispose()


@celery_app.task(bind=True, name=PROCESS_EMAIL_TASK)
def process_inbound_email(self, inbound_email_id: str, resend_email_id: str) -> None:
    """Parse inbound email, extract deal data, create preliminary deal."""
    asyncio.run(_with_fresh_loop(_process_async, inbound_email_id, resend_email_id))


@celery_app.task(bind=True, name=READ_JOB_TASK)
def read_om_job(self, job_id: str) -> None:
    """Read one property of a batch (FOLLOWUPS 272)."""
    asyncio.run(_with_fresh_loop(_read_job_async, job_id))


@celery_app.task(bind=True, name=UPLOAD_TASK)
def process_om_upload(self, parent_id: str) -> None:
    """Sort an upload's files by property and read each (FOLLOWUPS 272)."""
    asyncio.run(_with_fresh_loop(_upload_async, parent_id))
