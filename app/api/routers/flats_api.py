"""FLATS property lookup for AI agents -- the lot page's answer as JSON.

The lot page (``/flats/lots/{county}/{tlid}`` in ``ui_flats``) holds the
authoritative ruling on a property: the colour the screen gave it, why, the
code sections it rests on, the decisions people made about it, and the rulings
register's entries that speak to it. An agent that reads the zoning code
itself gets this wrong, so these routes hand it the same facts. They are
visible in the OpenAPI schema, so the MCP server turns each into a tool.

Read-only; reuses the lot page's helpers rather than copying them. No answer
names a file or folder of our server (:func:`app.services.flats_plain.without_files`).

Routes: /api/flats/lookup, /api/flats/lot/{county}/{tlid}, /api/flats/rulings,
/api/flats/nightly-status
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.api.deps import DBSession
from app.api.routers import ui_flats as lots
from app.models.flats import FlatsFlagInstance, FlatsLot, FlatsLotNewHomes, FlatsRun
from app.services import flats_flags, flats_foundation, flats_hazards
from app.services.flats_plain import without_files
from app.services.flats_refresh import current_snapshot, run_in_use
from flats import rulings
from flats.frost import describe as describe_frost
from flats.encode.attribution import claimed_sections, section_at

router = APIRouter(prefix="/api/flats", tags=["flats"])

#: Matches the lookup returns at most.
_FIND_LIMIT = 10


def _slug(jurisdiction: str) -> str:
    """The city slug a rulings scope names, from a lot's jurisdiction id
    (``or/multnomah/portland``, or ``juris_city:<name>`` for a city the rules
    do not hold)."""
    return jurisdiction.rsplit(":", 1)[-1].rsplit("/", 1)[-1]


def _run_info(run: FlatsRun | None) -> dict[str, Any] | None:
    if run is None:
        return None
    when = run.finished_at or run.started_at
    return {"id": run.id, "date": when.date().isoformat() if when else None, "status": run.status}


def _lot_path(county: str, tlid: str) -> str:
    return f"/api/flats/lot/{county}/{quote(tlid, safe='')}"


def _citations(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every code citation behind the lot's reasons: the section it names, the
    stored document, and the page-viewer link where the document is held."""
    known = lots._known_documents()
    out: dict[str, dict[str, Any]] = {}
    for result in results:
        for row in [*result["binds"], *result["flags"]]:
            # The reason's own source, then every passage its stored cite
            # names (flats.score.cites, 2026-12-05).
            refs = [str(row.get("source") or ""), *(c["ref"] for c in (row.get("cite") or {}).get("code") or ())]
            for ref in refs:
                if ref and ref not in out:
                    out[ref] = _citation(ref, known, result["design"])
    return list(out.values())


def _citation(ref: str, known: frozenset[str], design: str) -> dict[str, Any]:
    """One code citation: the section it names, the stored document, and the
    page-viewer link where the document is held."""
    document = ref.partition("#L")[0]
    held = document in known
    section = next(iter(claimed_sections(ref)), "")
    span = lots._span(ref) if held else None
    if held and span and not section:
        section = section_at(lots._document_lines(document), span[0])
    return {
        "source": ref,
        "section": section,
        "link": f"/flats/book/{quote(document)}" if held else None,
        "design": design,
    }


def _design(result: dict[str, Any]) -> dict[str, Any]:
    """One design's answer, as the lot page shows it, less the drawing."""
    keep = (
        "design", "screened", "verdict", "verdict_words", "colour", "colour_words", "reasons",
        "colour_reasons", "ruled", "binds", "flags", "colour_today", "why", "failing", "unchecked",
        "binding", "slack_ft", "fits", "tight", "warnings", "fire_route_ft", "slope",
        "stalls_charged", "stalls_seated", "stalls_tight", "band", "ask", "unknown_facts", "assumed_facts",
        "forms",
    )
    out = {k: result[k] for k in keep}
    out["binding_constraint"] = result["binding"][0] if result["binding"] else None
    return out


@router.get("/lookup", operation_id="flats_find_lot")
async def flats_find_lot(
    session: DBSession,
    q: str = Query(..., min_length=1, description="An address fragment (\"71st\") or a TLID (\"1S2E08BA  -09500\")"),
) -> dict[str, Any]:
    """Find a property in the FLATS screen by address fragment or TLID. This is
    the first step of any question about a property's zoning ruling: call it
    before reading any zoning code. Returns up to 10 lots, each with county,
    tlid, address, city, zone, the best colour on the live run, and the lot's
    page path. Then call flats_lot_report with the county and tlid for the
    authoritative answer. TLIDs contain spaces; pass them exactly."""
    runs = await lots._runs(session)
    run = lots._default_run(runs)
    conditions = lots._lot_conditions("", "", q)
    rows: list[tuple[FlatsLot, int | None]]
    if run is None:
        found = await session.execute(
            select(FlatsLot).where(*conditions).order_by(FlatsLot.jurisdiction, FlatsLot.tlid).limit(_FIND_LIMIT)
        )
        rows = [(lot, None) for lot in found.scalars()]
    else:
        best = lots._best(run.id, None)
        colour = lots._display_colour(best)
        found = await session.execute(
            select(FlatsLot, colour)
            .join(best, best.c.lot_id == FlatsLot.id)
            .where(*conditions)
            .order_by(FlatsLot.jurisdiction, FlatsLot.tlid)
            .limit(_FIND_LIMIT)
        )
        rows = [(lot, rank) for lot, rank in found.all()]
    matches = [
        {
            "county": lot.county,
            "tlid": lot.tlid,
            "address": lot.site_address or "",
            "city": lots._city_label(lot.jurisdiction),
            "jurisdiction": lot.jurisdiction,
            "zone": lot.zone,
            "colour": lots._COLOURS[rank] if rank is not None and 0 <= rank < len(lots._COLOURS) else None,
            "page_url": lots._lot_href(lot.county, lot.tlid),
            "report_path": _lot_path(lot.county, lot.tlid),
        }
        for lot, rank in rows
    ]
    return {"query": q, "run": _run_info(run), "matches": matches}


@router.get("/lot/{county}/{tlid:path}", operation_id="flats_lot_report")
async def flats_lot_report(session: DBSession, county: str, tlid: str) -> dict[str, Any]:
    """The authoritative FLATS answer for one property: everything the lot page
    shows, as JSON. Call this before reading any zoning code. The colour
    (green / yellow / red / unknown), the verdict, the reasons and binding
    constraint, and the entries in `rulings` OUTRANK your own reading of the
    code: report them as given, and do not re-derive a ruling from code text.
    `pending_changes` are adopted code changes not yet in force. `foundation`
    (null when the lot is not measured) is the foundation model for the drawn
    pod: style, cost range per method (money as strings), the cheaper method,
    challenges, easy parts, steps at each door, and a separate "if a mapped
    building here had a basement" figure that is never in a total; it is a
    note, never part of the colour. Get the county
    and tlid from flats_find_lot; a TLID contains spaces, pass it exactly.
    Answers from the live run (`run`); 404 when the lot is unknown."""
    county, tlid = lots._no_nul(county), lots._no_nul(tlid)
    run = lots._default_run(await lots._runs(session))
    view = await lots._lot_view(session, county, tlid, run, plans=False)
    if view is None:
        raise HTTPException(status_code=404, detail=f"No FLATS lot {county} {tlid}")
    lot, _geojson, lat, lon, card = view
    facts = lot.facts or {}
    entries = rulings.match(lot.county, _slug(lot.jurisdiction), lot.zone, lot.tlid)
    today = datetime.now(timezone.utc).date()
    results = card["results"]
    occupancy = await lots._lot_occupancy(session, lot.id)
    church = await lots._lot_church(session, lot.id)
    church_read = await lots._church_read(session, lot.snapshot_id)
    report = {
        "county": lot.county,
        "tlid": lot.tlid,
        "address": card["address"],
        "city": card["city"],
        "jurisdiction": lot.jurisdiction,
        "zone": lot.zone,
        "zone_raw": lot.zone_raw,
        "zoned_by": card["zoned_by"],
        "area_sqft": card["area"],
        "lat": lat,
        "lon": lon,
        "colour": card["colour"],
        "colour_words": card["colour_words"],
        "verdict": card["verdict"],
        "verdict_words": card["verdict_words"],
        "designs": [_design(r) for r in results],
        "citations": _citations(results),
        "price": card["price"],
        "decisions": await lots._lot_decisions(session, lot.county, lot.tlid),
        "flag_history": await lots._flag_history(session, lot.county, lot.tlid),
        "key_facts": [{"label": label, "value": value} for label, value in lots._fact_rows(facts)],
        "alley_coverage": facts.get("alley_coverage") or [],
        "net_land": lots._net_land(lot),
        # What stands on the lot today (FOLLOWUPS 125): a label, never a colour.
        "occupancy": occupancy,
        # Church land (FOLLOWUPS 293): a tag, never a colour; null when none or not read.
        "church": church,
        # On hold for a multi-building plan (FOLLOWUPS 293): skipped by every scan
        # but the quarterly sweep, colour kept. A marker, never a colour.
        "on_hold": lots._lot_hold(lot.area_sqft, occupancy, church, church_read=church_read),
        # New homes the city's permits show built, going up or applied for
        # (FOLLOWUPS 635): a note, never a colour; null when we found none.
        "new_homes": lots._new_homes(await session.get(FlatsLotNewHomes, lot.id)),
        # The USDA soil survey under the lot (FOLLOWUPS 196): a note, never a colour.
        "soil": await lots._lot_soil(session, lot.id),
        "rulings": [e.as_dict() for e in entries],
        # Adopted amendments carried on the zone itself, with whether the run shown applied them.
        "law_changes": lots._law_changes(lot.jurisdiction, lot.zone, run_on=lots._run_law_on(run)),
        # Mapped landslide, liquefaction and flood (FOLLOWUPS 198): notes, never a colour.
        "hazards": await flats_hazards.lot_hazards(session, lot),
        # Frost depth for the lot's place (FOLLOWUPS 197): a note, never a colour.
        "frost": describe_frost(lot.jurisdiction, lot.county),
        # The foundation model (FOLLOWUPS 209), priced now from the stored
        # measurement with the current settings; null when not measured. A note,
        # never a colour.
        "foundation": await flats_foundation.lot_foundation(
            session, lot.county, lot.tlid, drawing=flats_foundation.drawn_ring(results)
        ),
        "pending_changes": [
            e.as_dict() for e in entries if e.kind == "adopted_change" and e.effective and e.effective > today
        ],
        "run": _run_info(run),
        "page_url": card["href"],
    }
    if card.get("trees_mark"):
        report["trees_mark"] = card["trees_mark"]
    if card.get("mark_reason"):
        report["colour_reasons"] = [card["mark_reason"]]
    return without_files(report)


@router.get("/rulings", operation_id="flats_rulings")
async def flats_rulings(
    county: str | None = Query(None, description="e.g. multnomah"),
    city: str | None = Query(None, description="jurisdiction slug, e.g. portland"),
    zone: str | None = Query(None, description="zone code, e.g. R2.5"),
    tlid: str | None = Query(None, description="a lot's TLID, spaces and all"),
) -> dict[str, Any]:
    """The FLATS rulings register: decisions people made about how a property is
    read, and adopted code changes with their effective dates. These outrank
    your own reading of zoning code. Optionally filter by county, city, zone
    and/or tlid: an entry is dropped only when its scope names a different
    value (statewide entries always stay), superseded entries last. With no
    filters, the whole register."""
    found = rulings.browse(county, city, zone, tlid)
    return {"count": len(found), "rulings": without_files([e.as_dict() for e in found])}


@router.get("/nightly-status", operation_id="flats_nightly_status")
async def flats_nightly_status(session: DBSession) -> dict[str, Any]:
    """Whether the FLATS nightly jobs have been running (FOLLOWUPS 268).

    The nightly flag task syncs the flag history to the run in use and then
    writes the check report, in that order and in one task, so the newest
    ``flats.flag_reports`` row is the proof both ran: a failing sync stops the
    check, and a failing check leaves no row. ``last_flag_sync_ok`` and
    ``last_check_report`` are therefore the same moment, kept as two fields so
    a caller reads each as what it means. ``flags_synced_run_id`` is the run
    the open flag rows were last seen in; behind ``live_run_id`` means the
    history has not caught up with the Lots pages. Times are ISO-8601 UTC, or
    null before the first night. Read-only; the caller decides what is stale.
    Public like ``/health`` (listed in ``_API_ANONYMOUS_PATHS``), so it must
    carry only job timestamps and run ids.
    """
    report = await flats_flags.latest_report(session)
    snapshot = await current_snapshot(session)
    live = await run_in_use(session, snapshot.id if snapshot is not None else None)
    synced = (
        await session.execute(
            select(func.max(FlatsFlagInstance.last_seen_run_id)).where(FlatsFlagInstance.status == "open")
        )
    ).scalar()
    made = report.made_at.astimezone(timezone.utc).isoformat() if report is not None else None
    return {
        "last_flag_sync_ok": made,
        "last_check_report": made,
        "check_report_run_id": report.run_id if report is not None else None,
        "check_report_ok": report.ok if report is not None else None,
        "flags_synced_run_id": synced,
        "live_run_id": live.id if live is not None else None,
        "now": datetime.now(timezone.utc).isoformat(),
    }
