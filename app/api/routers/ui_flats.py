"""FLATS rule review — read the encoded zoning standards beside their source.

Every number FLATS screens against was read out of a code document and carries
a quote saying which line of which document it came from. Until now that quote
could only be followed at a terminal, which is why 645 values sit at `draft`
and none at `verified`: reviewing meant checking out the repository.

These pages put the value and the sentence it was read from on one screen, and
take the reviewer's verdict on it.

The verdict does not become trust here. Verification is a signature hashed over
the number and its citation, and it lives in the repository so that editing
either silently withdraws it — a property no database row has. What a browser
verdict does is land in ``flats.rule_signatures``, an inbox; a drain writes the
confirmations into ``flats/config/verifications.jsonl`` for commit, and the next
deploy is what promotes the value. An undrained signature is visibly pending
rather than silently ineffective.

There is a second surface here. **Plans** asks the question the other way
round: not "what does this zone require" but "what would a lot have to be
for this building to be legal here". A design is a fixed thing — 56 ft by
36, four units, two storeys, 26 ft — so the smallest lot it could sit on in
a zone is arithmetic over the encoded standards, and it needs no parcel
data at all. Laid out across every zone, it says which markets a design can
play in before a single lot is screened.

The plat path is a control on that page rather than a fact about a city: a
four-unit attached building can be permitted as one quadplex lot or as four
townhouse lots, cities state different standards for the two, and which one
is being built is a decision about the product.

Routes: /flats, /flats/plans, /flats/plans/{design}, /flats/review/{layer},
/flats/gaps, /flats/find/{layer}, /flats/feedback, /flats/why/{layer},
/flats/reading, /flats/reading/{queue}, /flats/{layer},
/ui/flats/quote,
/ui/flats/sign, /ui/flats/sign-passage, /ui/flats/bundle, /ui/flats/book,
/ui/flats/reading/rule,
/flats/book/{document}
"""
from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy import BigInteger, Integer, and_, case, false, func, literal, not_, or_, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool

from app.api.deps import DBSession
from app.api.routers.ui_helpers import _base_ctx, _get_counts, _get_user, templates
from app.models.flats import (
    FLATS_COLOUR_ORDER,
    FlatsCrossrefRuling,
    FlatsLotBest,
    FlatsLot,
    FlatsLotChurch,
    FlatsLotFlag,
    FlatsLotMark,
    FlatsLotOccupancy,
    FlatsLotSoil,
    FlatsSoilComponent,
    FlatsSoilMapUnit,
    FlatsLotPrice,
    FlatsLotResult,
    FlatsLotHomes,
    FlatsLotNewHomes,
    FlatsLotOwner,
    FlatsLotVacant,
    FlatsLotWorksAs,
    FlatsReadingRuling,
    FlatsReviewDecision,
    FlatsRuleSignature,
    FlatsRun,
    FlatsSnapshot,
    FlatsWordRuling,
)
from app.models.org import MembershipStatus, User
from app.services import flats_flags as flag_history
from app.services import flats_foundation
from app.services import flats_lot_flags
from app.services import flats_lot_words
from app.services.once import once
from app.services import flats_hazards
from app.services import flats_plain
from app.services import flats_price
from app.services import flats_refresh as refresh_service
from app.services.flats_refresh import refresh_notices
from flats.encode import legible
from flats.designs.model import Design, DesignStatus, Plat, load_catalog
from flats.encode.attribution import (
    HEADER_OR_XREF,
    HEADING_OTHER_FILE,
    HEADING_SAME_FILE,
    UNLOCATED,
    claimed_sections,
    resolved_sections,
    section_at,
)
from flats.encode.find import passages
from flats.encode.gaps import digest as gaps_digest
from flats.encode.gaps import read_ledger
from flats.encode.load import load_trusted
from flats.score import cites as reason_cites
from flats.encode.triage import Card, feed, fields_in, unscreened
from flats.encode.worklist import KINDS, QUEUES
from flats.ingest.finished_forms import door_words, line_words
from flats.encode.worklist import Card as ReadingCard
from flats.encode.worklist import card_key
from flats.encode.worklist import context as reading_context
from flats.encode.worklist import counts as reading_counts
from flats.encode.worklist import feed as reading_feed
from flats.encode.worklist import orders as reading_orders
from flats.encode.verify import fingerprint
from flats.encode.words import STANDINGS as WORD_STANDINGS
from flats.encode.words import QUEUES as WORD_QUEUES
from flats.encode.words import Card as WordCard
from flats.encode.words import feed as word_feed
from flats.ingest.occupancy import DISAGREEMENT_WORDS as OCCUPANCY_DISAGREEMENT_WORDS
from flats.ingest.occupancy import LABEL_SHORT as OCCUPANCY_SHORT
from flats.ingest.occupancy import LABEL_WORDS as OCCUPANCY_WORDS
from flats.ingest.occupancy import LABELS as OCCUPANCY_LABELS
from flats.ingest import new_homes, owner_types
from flats.ingest import sleep as scan_sleep
from flats.frost import describe as describe_frost
from flats.ingest.soil import describe as describe_soil
from flats.encode.words import orders as word_orders
from flats.encode.words import tally as word_tally
from flats.provenance import books, pages as page_map
from flats.provenance.store import ProvenanceError, ProvenanceStore
from flats.rules.fields import FIELDS
from flats.rules.net_area import SHOWN as net_area_shown
from flats.rules.ledger import CoverageRow, read_coverage
from flats.ingest import vacant as vacant_check
from flats.score import homes_per_lot
from flats.score import second_building as second_rules
from flats.score import price as price_calc
from flats.rules.loader import MIN_RULING, law_on, load_rules
from flats.rules.model import (
    CROSSREF_OUTCOMES,
    CROSSREF_WORK,
    READING_OUTCOMES,
    READING_WORK,
    WORD_OUTCOMES,
    WORD_WORK,
    Incorporation,
    Layer,
    Reading,
    Ruling,
    Status,
    Value,
)
from flats.rules.resolver import RuleSet
from flats.rules.resource_overlays import AREAS as RESOURCE_PERMITS
from flats.score import flags as flag_plan
from flats.score.paper import paper_fit

logger = logging.getLogger(__name__)

router = APIRouter(include_in_schema=False)

#: Lines of the document shown either side of a quoted line. Enough to see the
#: table row above and the footnote below, which is usually where the standard
#: turns out to be qualified.
_CONTEXT = 4

#: What a reviewer may say about a value. "verified" is a signature waiting to
#: be drained; "rejected" is the other half of a review — the number does not
#: match the line it cites — and it is recorded rather than dropped, because a
#: review whose only recordable outcome is agreement is not a review.
#:
#: "unclear" is the third thing a real reviewer says: the page does not answer
#: the question. That is a finding about the encoding — a quote pointing at the
#: wrong table, a standard that turns out to be conditional — and collapsing it
#: into "rejected" loses the distinction between a wrong number and an
#: unanswerable one.
_VERDICTS = frozenset({"verified", "rejected", "unclear"})

#: Verdicts that mean nothing without an explanation. Recording "wrong" with no
#: word about what is wrong produces a queue an encoder cannot act on, which is
#: the same as producing nothing.
_NEEDS_NOTE = frozenset({"rejected", "unclear"})

#: What the reviewer is told happened, in terms of what happens next rather
#: than of what was stored. "Recorded" is true of all three and useful about
#: none of them.
_SAID = {
    "verified": "confirmed — this one is done; the confirmation goes to the verification log",
    "unclear": "queried — it joins the batch an agent works through, and comes back answered",
    "rejected": "problem raised — it joins the batch as something to fix, not to explain",
}

#: What each gap cause means, said to somebody who is not going to run a
#: command about it. The encoder's phrasing names modules and flags; a reviewer
#: deciding where to spend an afternoon needs the shape of the work.
_MISATTRIBUTION_KINDS = {
    HEADING_SAME_FILE: "Printed under another heading in the same file",
    HEADING_OTHER_FILE: "Printed under a heading in another file",
    UNLOCATED: "Text found, section could not be located",
    HEADER_OR_XREF: "Running header or cross-reference",
}
_REAL_KINDS = (HEADING_SAME_FILE, HEADING_OTHER_FILE, UNLOCATED)

_CAUSE_WORDS = {
    "unofficial": "cites somebody's restatement of the code, not the code",
    "contested": "the file and the document state different numbers",
    "quotable": "the document says it plainly — a citation can be attached",
    "conditional": "the document qualifies it, by footnote or by lot size",
    "multi": "the document states more than one number for it",
    "undeclared": "cites a document nothing has fetched",
    "unread": "a document we hold prints it — nobody has read the line",
    "unsourced": "no document we hold states it — the chapter is still to find",
    "uncheckable": "a yes/no or a category, which only a person can cite",
    "unmapped": "a zone code the ordinance never uses — no document will state it",
}

#: The layer-wide block's zone label. Not a zone code, so it cannot collide.
_DEFAULTS = "(layer defaults)"


@once
def _layers() -> dict[str, Layer]:
    """The whole rule hierarchy, with trust applied, parsed once.

    Cached for the life of the process because everything it reads is baked
    into the image -- the YAML, the verification log, the dispute log -- and a
    deploy restarts the process.

    ``load_trusted`` rather than ``load_rules``: parsing alone leaves every
    value ``draft``, because trust may not be typed into a rule file. The
    signature logs are what promote and demote, so a screen reading the parse
    output would report a corpus nobody had ever confirmed or rejected, however
    many signatures had been drained into the repository.
    """
    return load_trusted(strict=False).layers


@once
def _read_layers() -> dict[str, Layer]:
    """The rule files as written, no trust applied: what the work queues read.

    Parsing them takes over 2 s on the server, and the hand-off did it twice
    an open.
    """
    return load_rules()


@once
def _store() -> ProvenanceStore:
    return ProvenanceStore()


@once
def _known_documents() -> frozenset[str]:
    """Every document path the provenance store holds.

    The quote reference arrives as a query parameter, so it is attacker-chosen
    text that ends up joined onto a filesystem root. Membership of this set is
    the gate: a reference naming anything the store did not fetch is refused
    before a path is built from it, which leaves no room for "..", an absolute
    path, or a symlink to argue about.

    A proof copy is held too: a citation spanning two sections stays on it.
    """
    return frozenset(_store().documents()) | _store().proofs()


@lru_cache(maxsize=1)
def _section_files() -> frozenset[str]:
    return _store().section_files()


@once
def _reading_tally() -> dict[str, tuple[int, int]]:
    """Cards and lines behind each reading queue, for the landing page.

    Minutes cold -- the uncited ledger walks every line of the corpus -- and
    everything it reads is baked into the image, so it is counted once per
    process and warmed at startup. Uncached, the first open after a deploy
    outran the browser's 30 s wait.
    """
    return reading_counts(store=_store())


def warm_reading() -> None:
    """Pay the reading pages' cold scans at startup, off the event loop.

    The landing counts, the reference ledger and the word scans the hand-off
    page reads; cold, the hand-off took over 20 s on the server. The
    start-up thread logs a failure: the first open is then as slow as it was.
    """
    _reading_tally()
    feed(store=_store(), ruled=True, layers=_read_layers())
    word_orders(_read_layers())


_LAYER_KIND_WORDS = {
    "state": "statewide rules",
    "county": "countywide rules",
    "city": "citywide rules",
    "unincorporated": "unincorporated-area rules",
}
_REVIEW_STATUS_WORDS = {
    "draft": "not yet reviewed",
    "encoded": "awaiting confirmation",
    "verified": "confirmed",
    "stale": "source changed since review",
    "disputed": "rejected by a reviewer",
}
_DESIGN_STATUS_WORDS = {
    "active": "available for new screening",
    "archived": "kept for older results",
}


def _display_words(value: str, words: Mapping[str, str]) -> str:
    return words.get(value, value.replace("_", " ").lower())


def _blocks(layer: Layer) -> list[tuple[str, dict[str, Value], str | None]]:
    out: list[tuple[str, dict[str, Value], str | None]] = [
        (_DEFAULTS, layer.defaults, None)
    ]
    for code in sorted(layer.zones):
        zone = layer.zones[code]
        out.append((code, zone.values, zone.notes))
    return out


def _value_rows(layer: Layer) -> list[dict[str, Any]]:
    """Every encoded number in a layer, as flat rows for the table.

    One row per *number*, not per field. A standard with an exception is two
    sentences in the code and two separate things to confirm, and a reviewer who
    checked the base has not thereby checked the exception — so each addresses,
    displays and signs on its own.
    """
    rows: list[dict[str, Any]] = []
    for zone_code, values, notes in _blocks(layer):
        for name in sorted(values):
            value = values[name]
            numbers = [(value, ())] + [(v, v.key) for v in value.variants]
            for number, when in numbers:
                rows.append(
                    {
                        # What a verdict on this number would be a verdict
                        # *about*. Change the number, its citation or its
                        # quote and this moves, which is how a decision stops
                        # applying to a value it was never made about.
                        "mark": fingerprint(
                            layer.layer,
                            zone_code,
                            name,
                            number.value,
                            cite=number.prov.cite,
                            quote=number.prov.quote,
                            when=when,
                        ),
                        "zone": zone_code,
                        "field": name,
                        "value": number.value,
                        "when": "+".join(when),
                        "when_label": ", ".join(when),
                        "status": number.status.value,
                        "status_words": _display_words(number.status.value, _REVIEW_STATUS_WORDS),
                        "trusted": number.status is Status.verified,
                        "reviewer": number.reviewer,
                        "quote": number.prov.quote,
                        "via": number.prov.via,
                        "cite": number.prov.cite,
                        "url": number.prov.url,
                        "variants": len(value.variants),
                        "zone_notes": notes,
                    }
                )
    return rows


def _number(layer: Layer, zone: str, field: str, when: str) -> Any:
    """The exact number a reviewer's verdict is about, found by its address.

    Refusing an address that names nothing is what keeps the inbox honest: a
    row about a value that does not exist could never be drained, and would sit
    in the queue looking like work somebody did.
    """
    for zone_code, values, _notes in _blocks(layer):
        if zone_code != zone or field not in values:
            continue
        value = values[field]
        if not when:
            return value
        for variant in value.variants:
            if "+".join(variant.key) == when:
                return variant
    return None


def _layer_summary(layer: Layer) -> dict[str, Any]:
    rows = _value_rows(layer)
    borrowed = sum(1 for zone in layer.zones.values() if isinstance(zone.like, Incorporation))
    return {
        "id": layer.layer,
        "label": layer.label,
        "kind": layer.kind,
        "kind_words": _display_words(layer.kind, _LAYER_KIND_WORDS),
        "eligible": layer.eligible,
        "zones": len(layer.zones),
        # Not "values". Jinja resolves an attribute before a key, so a dict
        # with a "values" key renders dict.values — the bound method, printed
        # as "<built-in method values of dict object at 0x...>" once per row.
        "standards": len(rows),
        "verified": sum(1 for row in rows if row["trusted"]),
        # Read and refused. Counted separately from both, because a rejected
        # number is neither confirmed nor merely unread, and a jurisdiction
        # carrying open rejections must not read as one nobody has looked at.
        "disputed": sum(1 for row in rows if row["status"] == Status.disputed.value),
        "quoted": sum(1 for row in rows if row["quote"]),
        # Standards this jurisdiction claims and cannot show. They are not in
        # `standards` — they are not rules — and a page that omitted them would
        # report a thinly encoded jurisdiction as a small one.
        "unread": len(layer.wanted),
        "borrowed": borrowed,
        "documents": len(layer.code),
    }


@router.get("/flats", response_class=HTMLResponse)
async def flats_index(request: Request, session: DBSession) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    summaries = [_layer_summary(layer) for _, layer in sorted(_layers().items())]
    totals = {
        "layers": len(summaries),
        "zones": sum(s["zones"] for s in summaries),
        "standards": sum(s["standards"] for s in summaries),
        "verified": sum(s["verified"] for s in summaries),
        "disputed": sum(s["disputed"] for s in summaries),
        "quoted": sum(s["quoted"] for s in summaries),
        "unread": sum(s["unread"] for s in summaries),
    }
    return templates.TemplateResponse(
        request,
        "flats_rules.html",
        {
            **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
            "summaries": summaries,
            "totals": totals,
        },
    )


async def _decisions(session: DBSession, layer_id: str) -> dict[tuple[str, str, str], Any]:
    """The latest verdict on each number in this layer, by address.

    Latest wins because changing your mind is allowed and supersedes rather than
    duplicates; the older rows stay so the history of who believed what survives.
    """
    rows = (
        await session.execute(
            select(FlatsRuleSignature)
            .where(FlatsRuleSignature.layer == layer_id)
            .order_by(FlatsRuleSignature.decided_at)
        )
    ).scalars()
    return {(r.zone, r.field, r.when_key): r for r in rows}


# --- plans: what a lot would have to be ------------------------------


@lru_cache(maxsize=1)
def _catalog() -> Any:
    """The design catalog, parsed once. Same reasoning as ``_layers``."""
    return load_catalog()


@lru_cache(maxsize=1)
def _ruleset() -> RuleSet:
    return RuleSet(_layers())


@lru_cache(maxsize=1)
def _zone_caps() -> dict[tuple[str, str], price_calc.ZoneCap]:
    """Which zones state a density ceiling, read once through the resolver."""
    return price_calc.zone_caps(_ruleset(), _layers())


@lru_cache(maxsize=1)
def _lot_limits() -> dict[tuple[str, str], homes_per_lot.LotLimit]:
    """The most homes each zone read so far lets stand on one lot."""
    return homes_per_lot.lot_limits(_ruleset())


def _designs() -> list[Design]:
    """Catalog entries a plan may be drawn for, active ones first.

    Archived designs stay listed. Results on disk name them, and a page that
    hid them would make an old answer unreadable rather than superseded.
    """
    got = list(_catalog())
    return sorted(got, key=lambda d: (d.status is not DesignStatus.active, d.label, d.version))


def _for_plat(design: Design, plat: str) -> Design:
    """The same building costed for the other plat path.

    Not a second catalog entry. The building has not changed — only how its
    four units are being platted — and making that a catalog entry would double
    the design matrix every screening run walks.
    """
    want = Plat.unit_lots if plat == Plat.unit_lots.value else Plat.one_lot
    return design if design.plat is want else design.model_copy(update={"plat": want})


def _plan_rows(design: Design) -> list[dict[str, Any]]:
    """One row per encoded zone: the lot this design would need there.

    Every zone is listed, including the ones that do not allow a fourplex at
    all. A zone that says no is a fact about the market and belongs on the
    page; dropping it would make the list read as though nobody had looked.
    """
    rules = _ruleset()
    rows: list[dict[str, Any]] = []
    for layer_id, layer in sorted(_layers().items()):
        for zone_code in sorted(layer.zones):
            got = rules.resolve(layer_id, zone_code, design.conditions)
            fit = paper_fit(design, got)
            allowed = got.get("quadplex_allowed")
            cap = got.get("max_units")
            stalls = got.get("parking_min_per_unit")
            rows.append(
                {
                    "layer": layer_id,
                    "jurisdiction": layer.label,
                    "zone": zone_code,
                    "allowed": allowed,
                    "capped": bool(isinstance(cap, (int, float)) and cap < design.units),
                    "width": fit.min_width_ft,
                    "depth": fit.min_depth_ft,
                    # Shown beside the depth rather than folded silently into
                    # it: a 118 ft answer for a 36 ft building is startling
                    # until you can see that 42 ft of it is where the cars go.
                    "court": fit.parking_depth_ft,
                    # And beside the width, the same courtesy: 64 ft for a
                    # 36 ft end of building is the six stalls behind it, or
                    # the lane down its flank, and the row says which.
                    "court_width": fit.parking_width_ft,
                    "lane": fit.lane_ft,
                    "stalls": fit.stalls,
                    "width_binding": fit.width_binding,
                    "area": fit.min_area_sqft,
                    "binding": fit.binding,
                    "orientation": fit.orientation,
                    "height_ok": fit.height_ok,
                    "unknown": fit.unknown,
                    "complete": fit.complete,
                    # Stated but unread. The number is used and labelled —
                    # a corpus of 650 encoded standards and no signatures
                    # would otherwise render as an empty page.
                    "unsigned": len(fit.unsigned),
                    "certain": fit.certain,
                    # A stall minimum above the design's floor is not a no —
                    # the paper lot already charges the raised count (that is
                    # `fit.stalls`); this is how many the law added.
                    "stalls_raised": (
                        round(stalls * design.units - design.stalls_required, 2)
                        if isinstance(stalls, (int, float))
                        and stalls * design.units > design.stalls_required
                        else 0
                    ),
                }
            )
    return rows


def _plan_tally(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """What the rows add up to. Counted here so the template stays a table."""
    allowed = [r for r in rows if r["allowed"] and not r["capped"]]
    # Not "clear". A dict key that shadows a dict method renders the method:
    # Jinja resolves the attribute first, so `tally.clear` prints
    # "<built-in method clear of dict object at 0x...>" where a count belongs.
    on_paper = [r for r in allowed if r["height_ok"] is not False and r["complete"]]
    areas = sorted(r["area"] for r in on_paper if r["area"] is not None)
    return {
        "zones": len(rows),
        "allowed": len(allowed),
        "on_paper": len(on_paper),
        "too_tall": sum(1 for r in allowed if r["height_ok"] is False),
        "incomplete": sum(1 for r in allowed if not r["complete"]),
        "reviewed": sum(1 for r in on_paper if r["certain"]),
        "smallest": areas[0] if areas else None,
        "median": areas[len(areas) // 2] if areas else None,
    }


def _design_card(design: Design, plat: str) -> dict[str, Any]:
    costed = _for_plat(design, plat)
    return {
        "key": design.key,
        "label": design.label,
        "status": design.status.value,
        "status_words": _display_words(design.status.value, _DESIGN_STATUS_WORDS),
        "width": design.footprint.width_ft,
        "depth": design.footprint.depth_ft,
        "ground": design.ground_sqft,
        "units": design.units,
        "stories": design.stories,
        "height": design.height_ft,
        # The floor the screen charges, and the two bands above it that are
        # reported beside the colour rather than asked of any lot.
        "stalls": design.stalls_required,
        "stalls_target": design.stalls_target,
        "stalls_preferred": design.stalls_preferred,
        # The design's own court, before any city raises it. Named on the page
        # because every depth in the table below now carries it -- and broken
        # into its three pieces, because 47 ft is not a number anyone can
        # check against a car until it reads as 5 off the wall, 18 of stall
        # and 24 of aisle.
        "court": design.parking.court_depth_ft,
        "gap": design.parking.building_gap_ft,
        "stall_depth": design.parking.stall_depth_ft,
        "aisle": design.parking.aisle_ft,
        "court_width": design.court_width_ft,
        "lane": design.parking.lane_width_ft,
        "typology": design.typology.value,
        "delivery": design.delivery.method.value,
        "plat": costed.plat.value,
        **_plan_tally(_plan_rows(costed)),
    }


@router.get("/flats/plans", response_class=HTMLResponse)
async def flats_plans(
    request: Request, session: DBSession, plat: str = Query("one_lot")
) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    cards = [_design_card(d, plat) for d in _designs()]
    return templates.TemplateResponse(
        request,
        "flats_plans.html",
        {
            **_base_ctx(user, dedup_count, "flats_plans", conflicts_count=conflicts_count),
            "designs": cards,
            "plat": plat if plat == Plat.unit_lots.value else Plat.one_lot.value,
        },
    )


@router.get("/flats/plans/{design_key}", response_class=HTMLResponse)
async def flats_plan(
    request: Request, session: DBSession, design_key: str, plat: str = Query("one_lot")
) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    catalog = _catalog()
    base = catalog.get(design_key) if design_key in catalog else None
    if base is None:
        return templates.TemplateResponse(
            request,
            "flats_plans.html",
            {
                **_base_ctx(user, dedup_count, "flats_plans", conflicts_count=conflicts_count),
                "designs": [_design_card(d, plat) for d in _designs()],
                "plat": Plat.one_lot.value,
                "missing": design_key,
            },
            status_code=404,
        )
    design = _for_plat(base, plat)
    rows = _plan_rows(design)
    return templates.TemplateResponse(
        request,
        "flats_plan.html",
        {
            **_base_ctx(user, dedup_count, "flats_plans", conflicts_count=conflicts_count),
            "design": _design_card(base, plat),
            "assumptions": list(base.assumptions),
            "notes": base.notes,
            "rows": rows,
            "tally": _plan_tally(rows),
            "plat": design.plat.value,
        },
    )


# --- review: one passage of code, and every number read out of it -------


#: A table caption, wherever the codifier put it. Municode repeats it across
#: three columns and eCode prints it once; either way it is the line that says
#: which zones the columns below belong to, and it is the single most useful
#: thing to show above a window of cells.
_CAPTION = re.compile(r"^\s*Table\s+[0-9A-Z]", re.I)

#: A section heading: "19.302.4 Development Standards", "§ 4.0130", "Section
#: 4.122". The same shape the encoder tracks, kept separately here because a
#: reviewer needs the words after the number and the encoder does not.
_HEADING = re.compile(
    r"^\s*(?:§\s*)?(?:Sec(?:tion|\.)?\s+)?(?P<sec>\d{1,3}\.\d{2,4}(?:\.\d{1,4})?)"
    r"(?P<rest>[ .\u2014-]+\S.*)?$"
)

#: How far above the window to look. Far enough to clear a long table, close
#: enough that the heading found is plausibly the one governing these lines.
_LOOK_BACK = 400


#: A capitalised word — what separates a heading from a wrapped line of
#: prose that happens to open on a number. Gresham prints "14.52 units per
#: acre" mid-paragraph, and read as a heading it files everything below it
#: under a section that does not exist.
_TITLED = re.compile(r"\b[A-Z][a-zA-Z]{2,}\b")


def _titled(line: str) -> bool:
    """Whether a line is a section heading rather than a sentence."""
    found = _HEADING.match(line)
    rest = found.group("rest") if found else None
    return bool(rest) and len(line) <= 120 and bool(_TITLED.search(rest))


def _above(document: str, first: int) -> dict[str, str]:
    """The section heading and table caption a window sits under.

    A setback read off a table row means one thing under "Table 19.302.4 High
    Density Residential Development Standards" and another under the plan
    district's table three pages later, and the window itself — cells and
    numbers — says neither. The reviewer is being asked whether a number
    belongs to this zone, which is a question about the heading.

    Both are reported when both exist: the caption says which columns, the
    section says which chapter, and a mismatch between them is itself a
    finding.
    """
    try:
        whole = _store().load(document).text.splitlines()
    except (ProvenanceError, OSError):
        return {}
    out: dict[str, str] = {}
    for n in range(min(first, len(whole)) - 1, max(first - _LOOK_BACK, 0) - 1, -1):
        line = whole[n].strip()
        if not line:
            continue
        if "caption" not in out and _CAPTION.match(line):
            out["caption"] = line[:160]
        if "section" not in out and _titled(line):
            out["section"] = line[:160]
        if len(out) == 2:
            break
    return out


#: A line of a grid: a label, a gap wide enough to be a column boundary, and
#: something in the next column. Cheap and deliberately loose — it decides
#: whether a card is flagged for a closer look, not whether a value is trusted.
_GRID = re.compile(r"^\S.*\S\s{3,}\S")


def _from_a_table(lines: Sequence[dict[str, Any]]) -> bool:
    """Whether the cited lines are grid rows rather than sentences.

    Worth saying out loud on the card. Extraction flattens a grid: the columns
    are gone, and which one a number belonged to is inferred from a heading
    rather than from where the ink sat. Every silent failure this system has
    had — rotated headers dropped, a footnote marker welded onto a value, a
    letter-spaced scan — has been in a table. A sentence carries its own
    context and a cell does not.
    """
    cited = [line for line in lines if line.get("quoted")]
    hits = sum(1 for line in cited if _GRID.match(line["text"].strip()))
    return bool(cited) and hits * 2 >= len(cited)


@lru_cache(maxsize=512)
def _page_index(document: str) -> Any:
    """A document's page map, if it has one and it still fits the stored text.

    Read once per process -- the store is baked in. Shared with ui_flats_check.
    """
    try:
        return page_map.read(_store(), document)
    except Exception:  # noqa: BLE001 — a bad sidecar reads as no map
        return None


def _pages(document: str, first: int, last: int) -> list[dict[str, Any]]:
    """Which pages of the book a span of lines was printed on.

    A line number is ours; a page number is the document's. The distinction
    matters the moment an encoded standard has to be defended to somebody who
    does not have this system in front of them — a planner, an architect, a
    lawyer reading the same code off paper. They cannot check "line 3,041".
    They can turn to page 28-5.

    Empty for the HTML half of the corpus, which has no pages. Their citations
    address a section anchor instead, which is what those codifiers give.
    """
    index = _page_index(document)
    if index is None:
        return []
    return [
        {"n": page.n, "label": page.label, "cite": page.cite}
        for page in index.span(first, last)
    ]


def _pages_in(document: str, ranges: Sequence[tuple[int, int]]) -> list[dict[str, Any]]:
    """The pages every stretch of a citation was printed on, in book order.

    Each range asked separately and the answers unioned, rather than one sweep
    across the hull. A citation naming a table row and the footnote pages under
    it is two or three pages; taken as the hull, Wilsonville's
    ``#L572-L574,L8314,L8318`` answers with two hundred and two, which is the
    whole back half of the chapter.

    That is the failure this function is least able to afford. A page number
    exists so a standard can be defended to somebody who does not have this
    system in front of them, and "pages CD4:15 through CD4:216" tells a planner
    to read the chapter.
    """
    seen: set[int] = set()
    out: list[dict[str, Any]] = []
    for first, last in ranges:
        for page in _pages(document, first, last):
            if page["n"] not in seen:
                seen.add(page["n"])
                out.append(page)
    return sorted(out, key=lambda page: page["n"])


def _page_note(quote: str) -> str:
    """A quote's pages, as one phrase for a written citation."""
    found = _pages_in(quote.partition("#L")[0], _ranges(quote))
    if not found:
        return ""
    # Both numbers, where both exist. The printed one is what a code cites and
    # what somebody holding the book will look for; the PDF one is what opens
    # the right sheet in a viewer, and the two are rarely the same.
    return ", ".join(
        f"p. {page['label']} (PDF page {page['n']})" if page["label"] else f"PDF page {page['n']}"
        for page in found
    )


@lru_cache(maxsize=64)
def _document_lines(document: str) -> tuple[str, ...]:
    """A whole stored document, cached. Empty where it cannot be read."""
    try:
        return tuple(_store().load(document).text.splitlines())
    except (ProvenanceError, OSError):
        return ()


def _misattributed(cite: str, quote: str) -> dict[str, str] | None:
    """Whether a citation names a section its own quoted text is not in.

    The failure no other check can see. The quote resolves, the text states the
    number, and the citation sends a reader to a section where none of it is
    printed — Wilsonville's RN zone cited 4.127 against lines that are 4.113,
    the citywide setbacks, which apply only where a master plan does not
    provide otherwise. Right number, wrong authority, and the reviewer is the
    only one who can say which half to correct.
    """
    span = _span(quote)
    lines = _document_lines(quote.partition("#L")[0]) if span else ()
    if not lines:
        return None
    # A table is read as the section it is printed in, as the ledger reads it.
    claimed = resolved_sections(cite or "", lines, span[0])
    document = quote.partition("#L")[0]
    found = _store().section_of(document, _section_files()) or section_at(lines, span[0])
    if not claimed or not found:
        return None
    if any(one.startswith(found) or found.startswith(one) for one in claimed):
        return None
    return {"claimed": ", ".join(claimed), "found": found}


def _span(ref: str) -> tuple[int, int] | None:
    """The line range a citation names, or None if it names no lines.

    A citation may name several disjoint ranges -- a table row and the
    footnote printed pages under it -- and they arrive comma separated::

        4.planning.txt#L13405-L13414,L13416-L13420

    What comes back is the hull covering all of them, which is what every
    caller wants: the stretch of document a reading was taken from.

    Splitting only on ``-`` raised on ``int("13414,13416")`` and returned
    None. None means "names no lines", so :func:`_within` matched nothing,
    the signing route wrote zero rows, and it reported success. 962 of 2,150
    cited values -- 45 percent of the corpus -- could not be signed at all,
    and nothing said so.
    """
    ranges = _ranges(ref)
    if not ranges:
        return None
    return min(a for a, _ in ranges), max(b for _, b in ranges)


def _ranges(ref: str) -> list[tuple[int, int]]:
    """Every line range a citation names, in the order it names them.

    The hull is what a signature is addressed to; these are what a reader is
    shown. Keeping them apart is not a nicety: the two stretches of
    ``#L874-L875,L4408-L4410`` are a table row and the footnote qualifying it,
    and a window drawn from the hull is three and a half thousand lines of
    unrelated code with two of them marked.
    """
    _, _, fragment = ref.partition("#L")
    out: list[tuple[int, int]] = []
    for part in fragment.replace("L", "").split(","):
        edges: list[int] = []
        for edge in part.split("-"):
            edge = edge.strip()
            if not edge:
                continue
            try:
                edges.append(int(edge))
            except ValueError:
                # One unreadable edge is not a reason to discard the ranges
                # that did parse.
                continue
        if edges:
            out.append((edges[0], edges[-1]))
    return out


#: How far apart two citations may sit and still be one reading. A zone's
#: dimensional standards are cited line by line — Tualatin's RL lot size at
#: L166, its front setback at L211 — and shown separately they are eleven
#: openings of one table. Sixteen lines is wide enough to chain a table and
#: narrow enough that the next section starts a new card.
_GAP = 16

#: The longest window a card will show. Past this the chain has stopped being
#: a passage and become a chapter, and the reviewer loses the highlighted
#: lines in the scroll.
_SPAN = 140


def _cluster(spans: list[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """Citations chained into readings, in the order the document prints them."""
    out: list[list[tuple[int, int]]] = []
    for first, last in sorted(spans):
        if out:
            running = out[-1]
            reach = max(x[1] for x in running)
            if first - reach <= _GAP and last - running[0][0] <= _SPAN:
                running.append((first, last))
                continue
        out.append([(first, last)])
    return out


def _stands(seen: Any, mark: str) -> bool:
    """Whether an existing verdict still covers this number.

    A verdict is about a value, not about a field. Correct a setback in
    response to somebody's note and their verdict no longer applies to what is
    there — so the item returns to the queue rather than sitting decided, which
    is what makes a round of fixes checkable instead of merely claimed.

    A verdict recorded before fingerprints existed carries none, and is taken
    at face value: resurfacing six hundred of them would bury the handful that
    genuinely changed.
    """
    return bool(seen) and (not seen.fingerprint or seen.fingerprint == mark)


def _passages(layer: Layer, decided: dict) -> list[dict[str, Any]]:
    """The layer's unreviewed numbers, gathered under the text they were read from.

    A zoning table states a dozen standards, and the rules table makes a
    reviewer open it a dozen times — once per value, scattered down a list
    ordered by zone, each opening four lines of the same page. Grouping
    inverts it: the passage is shown once and every number claiming it sits
    beside it. That is both far less clicking and a better check, because two
    numbers read off the same table that disagree with each other are only
    visible when they are adjacent.

    Citations are clustered by proximity rather than by exact match, since a
    table row is cited line by line and no two of those lines are the same
    reference. Ordered by document and line, so a pass reads the code front to
    back.
    """
    quoted: dict[str, list[dict[str, Any]]] = {}
    loose: list[dict[str, Any]] = []
    for row in _value_rows(layer):
        if not row["quote"]:
            continue
        seen = decided.get((row["zone"], row["field"], row["when"]))
        if _stands(seen, row["mark"]):
            continue
        # Decided once, then changed. The reviewer is owed what they said and
        # what it says now, side by side — that comparison is the whole point
        # of asking them to look again.
        row["was"] = seen
        span = _span(row["quote"])
        row["line"] = span[0] if span else 0
        # A citation naming two stretches pages apart -- a table row and the
        # footnote qualifying it -- gets a card of its own rather than joining
        # a cluster. ``_span`` answers with the range covering both, and a
        # cluster keyed on that would draw a window three thousand lines deep
        # and claim every unrelated standard printed in between.
        if span is None or "," in row["quote"].partition("#L")[2]:
            loose.append(row)
        else:
            quoted.setdefault(row["quote"].partition("#L")[0], []).append(row)

    cards: list[dict[str, Any]] = []
    for document, rows in quoted.items():
        by_span: dict[tuple[int, int], list[dict[str, Any]]] = {}
        for row in rows:
            by_span.setdefault(_span(row["quote"]), []).append(row)
        for chain in _cluster(list(by_span)):
            here = [row for span in chain for row in by_span[span]]
            lines = _window(document, chain)
            cards.append(
                {
                    "ref": f"{document}#L{chain[0][0]}-L{max(x[1] for x in chain)}",
                    "refs": [f"{document}#L{a}-L{b}" for a, b in chain],
                    "document": document,
                    "cite": here[0]["cite"],
                    "url": here[0]["url"],
                    "lines": lines,
                    "pages": _pages_in(document, chain),
                    "misattributed": _misattributed(here[0]["cite"], here[0]["quote"]),
                    "error": "",
                    "rows": sorted(here, key=lambda r: (r["line"], r["zone"], r["field"])),
                    **_above(document, chain[0][0]),
                    "gridded": _from_a_table(lines),
                }
            )
    # Grouped by citation, not one card per value: two standards read off the
    # same table row and its footnote are one passage, and shown as two cards
    # they are the same lines opened twice with no sign they are the same
    # reading.
    together: dict[str, list[dict[str, Any]]] = {}
    for row in loose:
        together.setdefault(row["quote"], []).append(row)
    for quote, here in together.items():
        lines, error = _cited_lines(quote)
        cards.append(
            {
                "ref": quote,
                "refs": [quote],
                "document": quote.partition("#L")[0],
                "cite": here[0]["cite"],
                "url": here[0]["url"],
                "lines": lines,
                "error": error,
                "rows": sorted(here, key=lambda r: (r["line"], r["zone"], r["field"])),
            }
        )
    return sorted(cards, key=lambda c: (c["document"], _span(c["ref"]) or (0, 0)))


def _line(n: int, text: str, quoted: bool) -> dict[str, Any]:
    """One line of a document as the review pages show it.

    Shared by the card and by the on-demand citation view, because the two sit
    inches apart on the same screen and a line squeezed in one and not the
    other reads as two different documents.

    ``text`` stays exactly as stored -- it is what a feedback bundle quotes and
    what a reviewer falls back to when the tidied version reads oddly. ``shown``
    is the same line with the extractor's artefacts taken out, and only where
    taking them out is lossless: a sentence's horizontal spacing carries
    nothing, a table row's runs of spaces are the columns.
    """
    grid = legible.is_grid(text)
    return {
        "n": n,
        "text": text,
        "shown": text.rstrip() if grid else legible.legible(text),
        "grid": grid,
        "quoted": quoted,
    }


def _window(document: str, chain: list[tuple[int, int]]) -> list[dict[str, Any]]:
    """One stretch of the document, with every cited line in it marked.

    Marking them all is the point of showing them together: the reviewer sees
    which lines of the table are claimed and, just as usefully, which are not.
    """
    try:
        whole = _store().load(document).text.splitlines()
    except (ProvenanceError, OSError):
        return []
    start = max(min(x[0] for x in chain) - _CONTEXT, 1)
    end = min(max(x[1] for x in chain) + _CONTEXT, len(whole))
    return [
        _line(n, whole[n - 1], any(first <= n <= last for first, last in chain))
        for n in range(start, end + 1)
    ]


# --- the feedback bundle -----------------------------------------------


def _bundle_text(rows: Sequence[Any]) -> str:
    """A reviewer's problems as one block of text an encoder can work from.

    Self-contained on purpose. Each item carries the address, the number, its
    citation, the code text that was on screen and the note — so it can be read
    by someone who was not there, after the document has been re-fetched and
    every line number in it has moved. A bundle that said "see the review page"
    would be worth nothing a week later.

    The fingerprint is included because it is how the fix gets checked: change
    the encoding and it stops matching, which is what makes the item resurface
    as answered rather than merely old.
    """
    out = [
        "# FLATS rule review — feedback",
        "",
        f"{len(rows)} item(s). Each is one encoded value, the text it was read from, "
        "and what the reviewer found wrong with it.",
        "",
    ]
    for n, row in enumerate(rows, 1):
        when = f" [{row.when_key.replace('+', ', ')}]" if row.when_key else ""
        out += [
            "---",
            "",
            f"## {n}. {row.layer} · {row.zone} · {row.field}{when}",
            "",
            f"- **encoded value:** `{row.value}`",
            f"- **verdict:** {row.verdict}",
            f"- **citation:** {row.cite}",
            f"- **quote:** `{row.quote}`",
            f"- **printed at:** {_page_note(row.quote) or '(no page map for this source)'}",
            f"- **reviewed:** {row.decided_at:%Y-%m-%d} by {row.reviewer}",
            f"- **fingerprint:** `{row.fingerprint or '(none recorded)'}`",
            "",
            "**Reviewer note**",
            "",
            (row.note or "(none)").strip(),
            "",
            "**What was on screen**",
            "",
            "```",
            (row.shown or "(not recorded — this verdict predates the feedback capture)").rstrip(),
            "```",
            "",
        ]
    return "\n".join(out)


# --- the work ordered ---------------------------------------------------
#
# The rule-review bundle above carries what a reviewer found *wrong*. This
# carries what a reviewer asked to be *done*, which until now went nowhere.
#
# Five reading outcomes and two triage outcomes order work -- encode this,
# open that chapter, we need a field, go and fetch this document -- and each
# was recorded in the queue that asked the question. That is the right place
# for a decision and the wrong place for a job: the work was spread across
# five screens, phrased as answers, and nobody doing a day of encoding could
# see it as a list.

#: The most statements printed under one reading order. A section with two
#: hundred is a chapter, and pasting a chapter into a work order buries the
#: other nineteen jobs beside it.
WORK_LINES = 12

#: The most glossary entries printed under one word order. A code that files a
#: word under nine headings has said something worth knowing in the first few;
#: the rest is the same job, and pasting them all buries the next order.
WORK_WORDS = 5


def _work_text(
    reading: Sequence[Any], fetches: Sequence[Any], words: Sequence[Any] = ()
) -> str:
    """Every ruling that ordered work, as a job somebody can pick up.

    Grouped by what is being asked for rather than by city, because those are
    different days: encoding numbers, opening chapters and fixing the
    extractor want different heads, and a list interleaving them makes the
    reader re-decide what kind of work they are doing on every item.

    Nothing here needs closing by hand. Cards are derived from the corpus and
    the current encoding, so encoding the value stops the line being uncited
    and the order stops existing on its own -- the same bargain the queues
    strike, and the reason this can be regenerated rather than maintained.

    Self-contained, like the feedback bundle and for the same reason: the
    document, the section, the statements and the reviewer's note all travel
    with the item, so it can be worked by somebody who was not there, after
    the document has been re-fetched and every line number in it has moved.
    """
    total = len(reading) + len(fetches) + len(words)
    out = [
        "# FLATS — work ordered by review",
        "",
        f"{total} job(s). Each is a decision somebody already made that asks "
        "for something to be done, grouped by the kind of doing and ordered "
        "by the cost of leaving it undone.",
        "",
        "These are answers, not questions: no card here is still waiting to "
        "be reviewed. A job disappears from this list when the work lands — "
        "encode the value and its line stops being uncited, so the card it "
        "came from stops existing. Nothing has to be ticked off.",
        "",
    ]

    for outcome, job in READING_WORK.items():
        here = [c for c in reading if c.outcome == outcome]
        if not here:
            continue
        out += ["", f"## {job} ({len(here)})", ""]
        for card in here:
            head = f"{card.layer} · {card.section or '(no heading)'}"
            out += [
                f"### {head}",
                "",
                f"- **document:** `{card.path}`",
                f"- **queue:** {card.kind} · **lots:** {card.lots:,}"
                f" · **statements:** {len(card.lines)}",
                f"- **standards named:** {', '.join(card.fields) or '(none)'}",
                f"- **fingerprint when ruled:** `{card.ruling.fingerprint or '(none)'}`"
                + ("  ⚠ the section has moved since" if card.moved else ""),
                "",
                "**Why**",
                "",
                (card.ruling.note or "(none)").strip(),
                "",
                "**What the code says**",
                "",
                "```",
            ]
            for ln in card.by_interest[:WORK_LINES]:
                held = f"   [we hold {ln.shown_held}]" if ln.held else ""
                out.append(f"{ln.line:>6}  {ln.text}{held}")
            if len(card.lines) > WORK_LINES:
                out.append(f"       … and {len(card.lines) - WORK_LINES} more")
            out += ["```", ""]

    for outcome, job in CROSSREF_WORK.items():
        here = [c for c in fetches if c.outcome == outcome]
        if not here:
            continue
        out += ["", f"## {job} ({len(here)})", ""]
        for card in here:
            out += [
                f"### {card.layer} · {card.kind} {card.ref}",
                "",
                f"- **called:** {card.title or '(nothing names it)'}",
                f"- **lots:** {card.lots:,} · **standards it stands beside:** "
                f"{', '.join(card.fields) or '(none)'}",
                "",
                "**Why**",
                "",
                # ``Ruling`` is a str subclass -- the note *is* the object, with
                # the outcome hung off it. Reading's ``Reading`` is a model and
                # carries ``.note``; the two are not interchangeable.
                (str(card.ruling or "") or "(none)").strip(),
                "",
            ]

    for outcome, job in WORD_WORK.items():
        here = [c for c in words if c.outcome == outcome]
        if not here:
            continue
        out += ["", f"## {job} ({len(here)})", ""]
        for card in here:
            out += [
                f"### {card.layer} · “{card.term}”",
                "",
                f"- **standing when asked:** {card.standing}"
                + ("" if card.exact else " (no entry for the word itself)"),
                f"- **numbers measured in it:** {card.values} · **lots:** {card.lots:,}",
                f"- **standards it sets the meaning of:** {', '.join(card.fields) or '(none)'}",
                f"- **fingerprint when ruled:** `{card.ruling.fingerprint or '(none)'}`"
                + ("  ⚠ what the city says has moved since" if card.moved else ""),
                "",
                "**Why**",
                "",
                (card.ruling.note or "(none)").strip(),
                "",
            ]
            if card.says:
                out += ["**What the city says**", "", "```"]
                for entry in card.says[:WORK_WORDS]:
                    out.append(f"{entry.cite}  {entry.term}: {entry.text}")
                if len(card.says) > WORK_WORDS:
                    out.append(f"       … and {len(card.says) - WORK_WORDS} more")
                out += ["```", ""]

    if total == 0:
        out += ["Nothing ordered. Every decision on record either closed its card "
                "or has already been acted on."]
    return "\n".join(out)


def _answered(rows: Sequence[Any]) -> list[dict[str, Any]]:
    """Raised problems whose value has since changed.

    A round of fixes is worth nothing to a reviewer who cannot tell which of
    their notes were acted on. The fingerprint answers it without anybody
    having to claim anything: it covers the value, its citation and its quote,
    so if what the repository now holds fingerprints differently, the encoding
    moved after the note was written. What moved, and to what, is shown — the
    reviewer still has to agree it moved the right way.

    Notes taken before fingerprints existed carry none and are left out: they
    cannot be told apart from notes nobody has touched, and guessing would
    report fixes that never happened.
    """
    out: list[dict[str, Any]] = []
    for row in rows:
        layer = _layers().get(row.layer)
        if layer is None or not row.fingerprint:
            continue
        number = _number(layer, row.zone, row.field, row.when_key)
        mark = _mark(layer.layer, row.zone, row.field, row.when_key, number) if number else ""
        if mark == row.fingerprint:
            continue
        out.append(
            {
                "was": row,
                "gone": number is None,
                "value": number.value if number else "",
                "cite": number.prov.cite if number else "",
                "quote": number.prov.quote if number else "",
            }
        )
    return out


# --- what is not encoded -------------------------------------------------


@lru_cache(maxsize=1)
def _gaps() -> dict[str, Any]:
    """The written answer to "what is missing", and whether it still holds.

    Measuring is a minute per jurisdiction — every value corroborated against
    every stored document — so it is written down by a command and read back
    here. The digest is over the encoded values and their citations, so a page
    can say the measurement has been overtaken instead of quietly presenting
    last week's work list as today's.
    """
    ledger = read_ledger() or {"layers": {}, "digest": ""}
    ledger["current"] = ledger.get("digest") == gaps_digest(_layers())
    return ledger


@lru_cache(maxsize=1)
def _coverage() -> dict[str, Any]:
    """What the holes cost, in lots, from the generated coverage ledger.

    The gap list says what is missing; this says which missing thing is worth
    an afternoon. They rank differently and the difference is the whole point:
    a jurisdiction with four gaps over eleven lots is finished for any purpose
    that matters, and one with a single unencoded zone can be sitting on
    fourteen thousand.

    Only what the parcel corpus has seen is counted, so an encoded jurisdiction
    with no rows is not a jurisdiction with no lots — it is one nothing has
    counted yet, and the page has to say which is which.
    """
    rows = read_coverage()
    if rows is None:
        return {"measured": False, "layers": [], "worst": [], "uncounted": []}

    layers = _layers()
    by_layer: dict[str, dict[str, Any]] = {}
    for row in rows:
        one = by_layer.setdefault(
            row.jurisdiction,
            {
                "layer": row.jurisdiction,
                "label": getattr(layers.get(row.jurisdiction), "label", row.jurisdiction),
                "known": row.jurisdiction in layers,
                "lots": 0,
                "blocked": 0,
                "missing": [],
                "partial": 0,
            },
        )
        one["lots"] += row.lots
        one["blocked"] += row.blocking
        if row.status in ("zone_missing", "jurisdiction_missing"):
            one["missing"].append({"zone": row.zone, "lots": row.lots})
        elif row.blocking:
            one["partial"] += 1
    for one in by_layer.values():
        one["missing"].sort(key=lambda z: -z["lots"])

    return {
        "measured": True,
        "layers": sorted(by_layer.values(), key=lambda one: -one["blocked"]),
        # A real gap (a zone, a value or a jurisdiction missing, or a changed
        # document) before a row that only waits on a person's sign-off: with no
        # sign-offs taken every lot "blocks", and ranked by lots alone the table
        # led with Portland R5, which is encoded (tab audit 2026-10-19).
        "worst": [
            _blocker(row)
            for row in sorted(
                (row for row in rows if row.blocking), key=lambda row: (not _real_gap(row), -row.blocking)
            )
        ][:15],
        # Encoded, but no lot has ever been counted against it. Silence about
        # these would read as "nothing blocked here", which is the exact
        # mistake the coverage ledger exists to prevent.
        "uncounted": sorted(
            {
                layer_id
                for layer_id, layer in _layers().items()
                if layer.kind in ("city", "unincorporated")
            }
            - {row.jurisdiction for row in rows}
        ),
        # Which counties the corpus actually reached, read off the data rather
        # than written down — the sentence that says what is not covered has to
        # move when the coverage does, or it becomes the lie it was warning about.
        "counties": sorted(
            {
                row.jurisdiction.split("/")[1].replace("-", " ").title()
                for row in rows
                if row.jurisdiction.count("/") >= 2
            }
        ),
        "lots": sum(row.lots for row in rows),
        "blocked": sum(row.blocking for row in rows),
        "real": sum(row.blocking for row in rows if _real_gap(row)),
    }


def _real_gap(row: CoverageRow) -> bool:
    """Whether something is missing, as against encoded and only unsigned."""
    return row.status in ("zone_missing", "jurisdiction_missing", "stale") or bool(row.missing_required)


def _blocker(row: CoverageRow) -> dict[str, Any]:
    """One coverage row, said in the words a reviewer would use."""
    missing = [one for one in row.missing_required.split(";") if one]
    untrusted = [one for one in row.untrusted_fields.split(";") if one]
    layers = _layers()
    layer = layers.get(row.jurisdiction)
    city = row.jurisdiction.removeprefix("UNMAPPED/")
    if layer is not None and layer.eligible is False:
        why = "switched off by Steph — this city is not screened"
    elif row.status == "jurisdiction_missing" and any(name.endswith("/" + city) for name in layers):
        # The lot list gave these lots a city but no zone; the city itself is
        # encoded (Tigard, Cornelius), so "nothing is encoded" would be false.
        why = "the city is encoded, but the lot list this counts from gives these lots no zone"
    elif row.status == "jurisdiction_missing":
        why = "nothing at all is encoded for this jurisdiction"
    elif row.status == "zone_missing":
        why = "this zone has no encoding — the jurisdiction has others"
    elif missing:
        why = "no value for " + ", ".join(missing)
    elif untrusted:
        why = f"{len(untrusted)} value(s) encoded but not yet confirmed by a person"
    else:
        why = "a cited document has changed since this was confirmed"
    return {
        "layer": row.jurisdiction,
        "zone": row.zone,
        "lots": row.lots,
        "status": row.status,
        "why": why,
        "known": row.jurisdiction in _layers(),
    }


@router.get("/flats/gaps", response_class=HTMLResponse)
async def flats_gaps(request: Request, session: DBSession) -> HTMLResponse:
    """Every value nothing backs, sorted by what would unstick it.

    The review queue can only show what has a quote. A standard with no
    citation never reaches it — so without this page the holes are the one
    thing the system does not show, and a jurisdiction can look finished
    because the half nobody encoded is invisible.
    """
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    ledger = _gaps()
    rows = [
        {"layer": layer_id, **one}
        for layer_id, one in sorted(ledger["layers"].items())
        if one["gaps"]
    ]
    wrong = [
        {"layer": layer_id, "label": one["label"], **item}
        for layer_id, one in sorted(ledger["layers"].items())
        for item in one.get("misattributed", ())
    ]
    for item in wrong:
        item["kind_label"] = _MISATTRIBUTION_KINDS.get(item.get("kind"), "Unclassified")
    wrong_real = sorted(
        (w for w in wrong if w.get("kind") != HEADER_OR_XREF),
        key=lambda w: (
            _REAL_KINDS.index(w["kind"]) if w.get("kind") in _REAL_KINDS else len(_REAL_KINDS)
        ),
    )
    wrong_harmless = [w for w in wrong if w.get("kind") == HEADER_OR_XREF]
    kind_counts = [
        (_MISATTRIBUTION_KINDS[k], sum(1 for w in wrong if w.get("kind") == k))
        for k in (*_REAL_KINDS, HEADER_OR_XREF)
    ]
    return templates.TemplateResponse(
        request,
        "flats_gaps.html",
        {
            **_base_ctx(user, dedup_count, "flats_gaps", conflicts_count=conflicts_count),
            "rows": sorted(rows, key=lambda r: -len(r["gaps"])),
            "total": sum(len(r["gaps"]) for r in rows),
            "current": ledger["current"],
            "causes": _CAUSE_WORDS,
            "coverage": _coverage(),
            "misattributed": wrong,
            "misattributed_real": wrong_real,
            "misattributed_harmless": wrong_harmless,
            "misattributed_kind_counts": kind_counts,
        },
    )


def _queue() -> dict[tuple[str, str, str], dict[str, Any]]:
    """Every standard held out of screening, addressed the way a link is.

    Keyed by (layer, zone, field) because that is what a row on the gaps page
    knows about itself and all a URL needs to carry.
    """
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for layer_id, layer in _layers().items():
        for want in layer.wanted:
            out[(layer_id, want.zone, want.field)] = {
                "layer": layer_id,
                "label": layer.label,
                "zone": want.zone,
                "field": want.field,
                "believed": want.value.value,
                "cite": want.cite,
                "url": want.url,
                "documents": [layer.document_path(doc.id) for doc in layer.code],
            }
    return out


def _candidates(item: dict[str, Any], limit: int = 60) -> tuple[list[dict[str, Any]], int]:
    """Lines in this jurisdiction's fetched code that could be the passage.

    The search itself is ``flats.encode.find`` — the same one the gaps ledger
    runs to decide whether a held-out standard is a chapter nobody fetched or a
    line nobody read. Sharing it is not tidiness: a page that ranked or matched
    differently from the ledger would send somebody to a hunt the ledger says
    is elsewhere, and the queue would stop meaning anything.

    What this adds is the page. A citation resolves to a line, and a line in a
    flattened table is a word; the printed sheet is where the columns and the
    footnote still are, so each candidate carries the page it sits on.
    """
    out: list[dict[str, Any]] = []
    dropped = 0
    for document in item["documents"]:
        found, more = passages(
            chr(10).join(_document_lines(document)),
            path=document,
            field=item["field"],
            believed=item["believed"],
            zone=item["zone"],
            limit=limit - len(out),
        )
        dropped += more
        for one in found:
            pages = _pages(document, one.line, one.line)
            out.append(
                {
                    "document": document,
                    "line": one.line,
                    "text": one.text,
                    "quote": one.quote,
                    "after": list(one.under),
                    "page": pages[0]["n"] if pages else 0,
                    "page_label": pages[0]["label"] if pages else "",
                }
            )
        if len(out) >= limit:
            break
    return out, dropped


@router.get("/flats/find/{layer_id:path}", response_class=HTMLResponse)
async def flats_find(
    request: Request,
    session: DBSession,
    layer_id: str,
    zone: str = Query(""),
    field: str = Query(""),
) -> HTMLResponse:
    """The hunt for one held-out standard, with the fetched code searched for it.

    The queue says a number has no passage behind it. This says where the
    passage might be: every line in the jurisdiction's own documents that
    prints that number, each with the page it sits on and the citation to
    paste. Where the answer is there, it is a minute's work; where it is not,
    that is the finding — the chapter stating it has never been fetched, and
    no amount of reading the ones that have will produce it.
    """
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    item = _queue().get((layer_id, zone, field))
    if item is None:
        return HTMLResponse("no such standard in the queue", status_code=404)
    candidates, dropped = _candidates(item)
    return templates.TemplateResponse(
        request,
        "flats_find.html",
        {
            **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
            "item": item,
            "candidates": candidates,
            "dropped": dropped,
        },
    )


@router.get("/flats/feedback", response_class=HTMLResponse)
async def flats_feedback(
    request: Request, session: DBSession, all: int = Query(0)
) -> HTMLResponse:
    """Everything a reviewer found wrong and has not yet handed on.

    Confirmations are not here. They travel a different road — the drain writes
    them into the repository's verification log — and mixing them in would bury
    the twelve items somebody has to act on under six hundred that need nothing.
    """
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    query = (
        select(FlatsRuleSignature)
        .where(FlatsRuleSignature.verdict.in_(("rejected", "unclear")))
        .order_by(FlatsRuleSignature.decided_at)
    )
    if not all:
        query = query.where(FlatsRuleSignature.bundled_at.is_(None))
    rows = list((await session.execute(query)).scalars())
    # Every problem ever raised, open or handed on: a fix lands after the batch
    # goes out, so the item to recheck is usually one the reviewer has already
    # cleared off the open list.
    raised = list(
        (
            await session.execute(
                select(FlatsRuleSignature)
                .where(FlatsRuleSignature.verdict.in_(("rejected", "unclear")))
                .order_by(FlatsRuleSignature.decided_at)
            )
        ).scalars()
    )
    # What somebody asked to be *done*, which is a different road from what
    # somebody found wrong, and until now had no road at all. Both scans are
    # cached in the process, so this is a page load, not a rebuild.
    ordered = await run_in_threadpool(
        reading_orders, _layers(), _store(), overrides=await _reading_inbox(session)
    )
    scanned = await run_in_threadpool(
        feed,
        store=_store(),
        ruled=True,
        layers=_read_layers(),
        overrides=await _inbox_rulings(session),
    )
    ordered_fetches = [c for c in scanned if c.outcome in CROSSREF_WORK]
    # Word rulings order work of a fourth kind, and the loudest of it: "this
    # city measures it differently" says numbers already in production were
    # read against the wrong thing.
    ordered_words = await run_in_threadpool(
        word_orders, _read_layers(), overrides=await _word_inbox(session)
    )
    return templates.TemplateResponse(
        request,
        "flats_feedback.html",
        {
            **_base_ctx(user, dedup_count, "flats_handoff", conflicts_count=conflicts_count),
            "rows": rows,
            "answered": _answered(raised),
            "bundle": _bundle_text(rows),
            "ordered": ordered,
            "ordered_fetches": ordered_fetches,
            "ordered_words": ordered_words,
            "work": _work_text(ordered, ordered_fetches, ordered_words),
            "reading_work": READING_WORK,
            "crossref_work": CROSSREF_WORK,
            "word_work": WORD_WORK,
            "showing_all": bool(all),
        },
    )


@router.post("/ui/flats/bundle", response_class=HTMLResponse)
async def flats_bundle(request: Request, session: DBSession) -> HTMLResponse:
    """Mark the open feedback as handed on.

    Stamping rather than deleting. The item stays readable, and the stamp is
    what lets the next bundle be the next batch rather than the same one again.
    """
    await _get_user(session, request)
    rows = list(
        (
            await session.execute(
                select(FlatsRuleSignature).where(
                    FlatsRuleSignature.verdict.in_(("rejected", "unclear")),
                    FlatsRuleSignature.bundled_at.is_(None),
                )
            )
        ).scalars()
    )
    stamped = datetime.now(timezone.utc)
    for row in rows:
        row.bundled_at = stamped
    await session.commit()
    return templates.TemplateResponse(
        request,
        "partials/flats_bundled.html",
        {"count": len(rows)},
    )


# --- the chain of authority ---------------------------------------------


def _says(layer: Layer, zone: str, field: str) -> tuple[Any, str]:
    """What one layer states about a standard, and where it states it.

    Returns the value and whether it came from the zone's own block or from the
    layer's defaults. A layer that says nothing returns (None, "").
    """
    got = layer.zones.get(zone)
    if got and field in got.values:
        return got.values[field], "zone"
    if field in layer.defaults:
        return layer.defaults[field], "defaults"
    return None, ""


def _evidence(number: Any) -> dict[str, Any]:
    """One number and everything needed to check it against the book."""
    quote = number.prov.quote or ""
    lines, error = _cited_lines(quote) if quote else ([], "")
    return {
        "value": number.value,
        "when": ", ".join(getattr(number, "key", ()) or ()),
        "status": number.status.value,
        "reviewer": number.reviewer,
        "reviewed": number.reviewed,
        "cite": number.prov.cite,
        "url": number.prov.url,
        "quote": quote,
        "document": quote.partition("#L")[0],
        "pages": _pages_in(quote.partition("#L")[0], _ranges(quote)),
        "page_note": _page_note(quote),
        "lines": lines,
        "error": error,
    }


def _chain(layer_id: str, zone: str, field: str) -> dict[str, Any]:
    """Every layer that bears on one standard, and what each one does to it.

    The question this answers is not "what is the setback" — the rules table
    says that — but "why". A number in this system is the end of a chain:
    the state says middle housing must be allowed, the county's code sets a
    setback, the city's own code overrides it, and an exception in a third
    document moves it again for corner lots. Somebody defending an encoding to
    a planner, an architect or a lawyer has to be able to walk that chain, and
    to open each document at the page it is printed on.

    Silent layers are listed too. "The county says nothing about this" is part
    of the answer, and a page that showed only the winner would read as though
    nobody had looked.
    """
    rules = _ruleset()
    resolution = rules.resolve(layer_id, zone)
    resolved = resolution.values.get(field)
    steps: list[dict[str, Any]] = []
    for layer in rules.chain_for(layer_id):
        number, origin = _says(layer, zone, field)
        won = bool(resolved) and resolved.layer == layer.layer
        steps.append(
            {
                "layer": layer.layer,
                "label": layer.label,
                "kind": layer.kind,
                "kind_words": _display_words(layer.kind, _LAYER_KIND_WORDS),
                "origin": origin,
                "won": won,
                "silent": number is None,
                "preempts": bool(number is not None and number.preempts.binds),
                "overridden": bool(
                    resolved and resolved.preempted and not won and number is not None
                ),
                "base": _evidence(number) if number is not None else None,
                "exceptions": [_evidence(v) for v in (number.variants if number else ())],
            }
        )
    return {
        "layer_id": layer_id,
        "zone": zone,
        "field": field,
        "answer": resolved,
        "answer_status_words": (
            _display_words(resolved.status.value, _REVIEW_STATUS_WORDS) if resolved else ""
        ),
        "winner": next((x["label"] for x in steps if x["won"]), None),
        "steps": steps,
        "verdict": resolution.verdict.value,
        # Taken off the encoded exceptions rather than off the resolution's
        # levers. A lever is something a developer elects; a lot-size band is
        # something a lot simply is, and both change which number applies, so
        # both belong in the sentence that says what would change it.
        "conditions": sorted(
            {e["when"] for step in steps for e in step["exceptions"] if e["when"]}
        ),
    }


@router.get("/flats/why/{layer_id:path}", response_class=HTMLResponse)
async def flats_why(
    request: Request,
    session: DBSession,
    layer_id: str,
    zone: str = Query(...),
    field: str = Query(...),
) -> HTMLResponse:
    """Why this jurisdiction's answer for this standard is what it is.

    Built to be printed. The people who have to be convinced by it — a city
    planner across a counter, an architect sizing a building, a lawyer reading
    the same code off paper — are not going to be handed a login.
    """
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    layer = _layers().get(layer_id.strip("/"))
    if layer is None or field not in FIELDS:
        return templates.TemplateResponse(
            request,
            "flats_rules.html",
            {
                **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
                "summaries": [_layer_summary(x) for _, x in sorted(_layers().items())],
                "totals": {},
                "missing": f"{layer_id} {field}",
            },
            status_code=404,
        )
    number = _number(layer, zone, field, "")
    seen = (await _decisions(session, layer.layer)).get((zone, field, ""))
    stands = bool(number) and _stands(seen, _mark(layer.layer, zone, field, "", number))
    return templates.TemplateResponse(
        request,
        "flats_why.html",
        {
            **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
            "layer": _layer_summary(layer),
            "chain": _chain(layer.layer, zone, field),
            "decision": {
                "verdict": seen.verdict if stands else "",
                "by": seen.reviewer if stands else "",
                "pending": bool(
                    stands and seen.exported_at is None and seen.verdict in _NEEDS_NOTE
                ),
                "restated": bool(seen and not stands),
            },
            "asked": datetime.now(timezone.utc),
        },
    )


@router.get("/flats/review/{layer_id:path}", response_class=HTMLResponse)
async def flats_review(request: Request, session: DBSession, layer_id: str) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    layer = _layers().get(layer_id.strip("/"))
    if layer is None:
        return templates.TemplateResponse(
            request,
            "flats_rules.html",
            {
                **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
                "summaries": [_layer_summary(x) for _, x in sorted(_layers().items())],
                "totals": {},
                "missing": layer_id,
            },
            status_code=404,
        )
    decided = await _decisions(session, layer.layer)
    passages = _passages(layer, decided)
    return templates.TemplateResponse(
        request,
        "flats_review.html",
        {
            **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
            "layer": _layer_summary(layer),
            "passages": passages,
            "left": sum(len(p["rows"]) for p in passages),
            "reviewed": len(decided),
        },
    )


@router.post("/ui/flats/sign-passage", response_class=HTMLResponse)
async def flats_sign_passage(
    request: Request,
    session: DBSession,
    layer_id: str = Form(...),
    ref: str = Form(...),
    verdict: str = Form(...),
    note: str = Form(""),
) -> HTMLResponse:
    """Record one verdict over every number the displayed passage states.

    The command line refuses to glob field names, and is right to: signing
    what you did not display is how a signature comes to certify text nobody
    read. Here the passage *is* the display — the card shows the lines and
    every number claiming them — so a verdict over that set is a verdict over
    what was on screen. The set is rebuilt from the rules rather than sent by
    the browser, for the same reason the single-value route rebuilds the
    number: the form carries an address and an opinion, never the evidence.
    """
    note = _no_nul(note)
    ref = _no_nul(ref)
    user = await _get_user(session, request)
    layer = _layers().get(layer_id.strip("/"))
    if layer is None or verdict not in _VERDICTS:
        return templates.TemplateResponse(
            request,
            "partials/flats_passage_done.html",
            {"signed": 0, "error": "not a passage we hold", "verdict": ""},
            status_code=400,
        )

    if verdict in _NEEDS_NOTE and not note.strip():
        return templates.TemplateResponse(
            request,
            "partials/flats_passage_done.html",
            {
                "signed": 0,
                "verdict": "",
                "error": "say what is wrong with it — a bare rejection is not actionable",
            },
            status_code=400,
        )

    decided = await _decisions(session, layer.layer)
    # The card, rebuilt the way the page built it, and signed over exactly the
    # rows it listed. Deciding membership by containment in the card's line
    # range is not the same thing and was not safe: a citation may name two
    # stretches pages apart, the range covering both swallows every standard
    # printed in between, and "Confirm all" on a card showing one number came
    # to sign a hundred more that were never on screen.
    cards = [card for card in _passages(layer, decided) if card["ref"] == ref]
    if not cards:
        return templates.TemplateResponse(
            request,
            "partials/flats_passage_done.html",
            {
                "signed": 0,
                "verdict": "",
                "error": "that passage is not in the queue any more — reload the page",
            },
            status_code=409,
        )
    shown = _shown(ref)
    signed = 0
    for row in [row for card in cards for row in card["rows"]]:
        number = _number(layer, row["zone"], row["field"], row["when"])
        if number is None:
            continue
        session.add(
            FlatsRuleSignature(
                layer=layer.layer,
                zone=row["zone"],
                field=row["field"],
                when_key=row["when"],
                value=number.value,
                cite=number.prov.cite,
                quote=number.prov.quote or "",
                verdict=verdict,
                note=note[:2000],
                reviewer=(user.email or str(user.id))[:80],
                reviewer_user_id=user.id,
                shown=shown,
                shown_ref=ref,
                fingerprint=_mark(layer.layer, row["zone"], row["field"], row["when"], number),
            )
        )
        signed += 1
    await session.commit()
    return templates.TemplateResponse(
        request,
        "partials/flats_passage_done.html",
        {"signed": signed, "error": "", "verdict": verdict},
    )


# Registered above the /flats/{layer_id:path} catch-all below, which is not
# style: FastAPI matches routes in registration order, so the catch-all
# answers /flats/book/... itself and tries to load the document path as a
# jurisdiction, which is what a reviewer sees as the app inside the app.
# --- the source page itself ----------------------------------------------



# --------------------------------------------------------------------------
# Fetch triage
# --------------------------------------------------------------------------
#
# One review vertical, deliberately alone on its own page. The queue it works
# is references to chapters the store cannot open, and the only question it
# asks is whether the chapter can change a number this screen uses. Everything
# a reviewer needs to answer that is on the card; nothing else is.

#: The order the outcome buttons are offered in. Not alphabetical and not the
#: dict's order: the two that leave the row open lead, because a reviewer
#: reaching this page is looking for gaps and the rest are ways of saying "not
#: a gap". ``read`` is absent -- it is the legacy tag for rulings written
#: before the vocabulary and nothing new should be filed under it.
_TRIAGE_ORDER = (
    "fetch",
    "other_building",
    "other_path",
    "narrows_only",
    "preempted",
    "procedure",
    # Portland's Title 11: it reaches, it is full of numbers, and every one of
    # them discharges in cash. Sits after `procedure` because it is the same
    # answer one step further on -- not "no number in it", but "a number that
    # takes money instead of ground".
    "fee_in_lieu",
    # What fills ground another section sized (planting, fence and wall
    # heights): it reaches, it has numbers, and it takes no ground.
    "design",
    "misread",
    "later",
)


async def _inbox_rulings(session: DBSession) -> dict[tuple[str, str], Ruling]:
    """The latest decision per reference from the review inbox.

    Rules load from the repository; this is what has been decided since and not
    yet drained into it. Applied over the rule files rather than merged with
    them, because a reviewer who changes their mind writes a new row and the
    newest is the one that counts.
    """
    rows = (
        await session.execute(
            select(FlatsCrossrefRuling).order_by(FlatsCrossrefRuling.decided_at)
        )
    ).scalars()
    return {(r.layer, r.ref): Ruling(r.note, r.outcome) for r in rows}


def _triage_ctx(
    rows: Sequence[Card],
    *,
    layer: str,
    field: str,
    doc: str,
    ruled: bool,
    skipped: int = 0,
    pending: int = 0,
    error: str = "",
    note: str = "",
) -> dict[str, Any]:
    layers = _layers()
    # Skipping walks the queue rather than reordering it: the card a reviewer
    # could not answer stays exactly where it was for whoever comes next, and
    # the offset lives in the URL so a reload does not silently rewind.
    ahead = rows[skipped:] if skipped < len(rows) else []
    return {
        "card": ahead[0] if ahead else None,
        "remaining": len(ahead),
        # The queue is still ranked on lots behind standards with slack; the
        # figure is no longer printed. A reviewer answering "can this chapter
        # change a number" was being handed a six-figure number they could do
        # nothing with, on every card.
        "min_note": MIN_RULING,
        # Over ``ahead`` and not ``rows``: it is printed directly under the
        # count of what is left, and two numbers side by side describing
        # different sets read as one number contradicting the other.
        "binding": sum(1 for c in ahead if c.binding),
        "outcomes": [(k, CROSSREF_OUTCOMES[k]) for k in _TRIAGE_ORDER],
        "jurisdictions": sorted(layers),
        "labels": {k: (v.label or k.rsplit("/", 1)[-1]) for k, v in layers.items()},
        "field_menu": fields_in(rows)[:14],
        # Which of these cards are for land the screen does not cover. This
        # queue keeps switched-off cities on purpose -- it ranks on lots at
        # stake and re-ranking by a second invisible criterion is how a queue
        # stops being explainable -- so the card has to say it. The terminal
        # has said it since the queue was built and this screen did not, which
        # is 156 of 737 cards and nine of the first twenty-five reading exactly
        # like work. Same list the terminal uses.
        "unscreened": unscreened(_layers()),
        "sel": {"layer": layer, "field": field, "doc": doc, "ruled": ruled},
        "error": error,
        "note": note,
        "pending": pending,
        "skipped": skipped,
    }


@router.get("/flats/triage", response_class=HTMLResponse)
async def flats_triage(
    request: Request,
    session: DBSession,
    layer: str = Query(""),
    field: str = Query(""),
    doc: str = Query(""),
    ruled: bool = Query(False),
    skipped: int = Query(0, ge=0),
) -> HTMLResponse:
    """The fetch-triage queue, worst first.

    Filters compose and are the whole point: "Gresham today", "setbacks
    everywhere", "I have this chapter open". A reviewer who cannot choose the
    shape of a session works whatever the queue puts in front of them, which
    over fourteen hundred rows means working Portland forever.
    """
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    overrides = await _inbox_rulings(session)
    rows = await run_in_threadpool(
        feed,
        layer=layer or None,
        field=field or None,
        doc=doc or None,
        ruled=ruled,
        overrides=overrides,
    )
    pending = await _pending_count(session)
    return templates.TemplateResponse(
        request,
        "flats_triage.html",
        {
            **_base_ctx(user, dedup_count, "flats_triage", conflicts_count=conflicts_count),
            **_triage_ctx(
                rows,
                layer=layer,
                field=field,
                doc=doc,
                ruled=ruled,
                skipped=skipped,
                pending=pending,
            ),
        },
    )


async def _pending_count(session: DBSession) -> int:
    """Decisions recorded and not yet written into the rule files.

    Surfaced rather than hidden. An undrained ruling has not taken effect —
    the screen still reads the chapter as unfetched — and a reviewer is
    entitled to know the difference between "decided" and "in force".
    """
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(FlatsCrossrefRuling)
                .where(FlatsCrossrefRuling.exported_at.is_(None))
            )
        ).scalar_one()
    )


@router.post("/ui/flats/triage/rule", response_class=HTMLResponse)
async def flats_triage_rule(
    request: Request,
    session: DBSession,
    layer_id: str = Form(...),
    ref: str = Form(...),
    outcome: str = Form(""),
    note: str = Form(""),
    action: str = Form("rule"),
    layer: str = Form(""),
    field: str = Form(""),
    doc: str = Form(""),
    ruled: bool = Form(False),
    skipped: int = Form(0),
) -> HTMLResponse:
    """Record one decision, or skip past it, and hand back the next card.

    Decisions land in the review inbox rather than in the rule files. The
    container rebuilds those files from git on every deploy, so a ruling
    spliced into a running container is gone at the next release; a row here
    survives, and the drain writes it into the repository for commit.

    The note is required and a refusal keeps what was typed. A tagged row with
    no reasoning is worse than an open one — the open row still shows the
    sentence, and the tagged row shows a word nobody can check.
    """
    note = _no_nul(note)
    user = await _get_user(session, request)

    async def render(error: str = "", keep: str = "", at: int = 0) -> HTMLResponse:
        overrides = await _inbox_rulings(session)
        rows = await run_in_threadpool(
            feed,
            layer=layer or None,
            field=field or None,
            doc=doc or None,
            ruled=ruled,
            overrides=overrides,
        )
        return templates.TemplateResponse(
            request,
            "partials/flats_triage_card.html",
            _triage_ctx(
                rows,
                layer=layer,
                field=field,
                doc=doc,
                ruled=ruled,
                skipped=at,
                pending=await _pending_count(session),
                error=error,
                note=keep,
            ),
            status_code=400 if error else 200,
        )

    # Skipping is a real answer to "I cannot rule on this yet" and needs to
    # cost nothing. It advances past the card without recording anything,
    # leaving it in place for whoever comes next.
    if action == "skip":
        return await render(at=skipped + 1)

    if outcome not in CROSSREF_OUTCOMES or outcome == "read":
        return await render("pick one of the outcomes", keep=note, at=skipped)
    tidy = " ".join(note.split())
    if len(tidy) < MIN_RULING:
        return await render(
            f"say why, in at least {MIN_RULING} characters — a tag on its own "
            f"is a row closed rather than answered",
            keep=note,
            at=skipped,
        )
    if layer_id.strip("/") not in _layers():
        return await render("not a jurisdiction we hold", keep=note, at=skipped)

    overrides = await _inbox_rulings(session)
    rows = await run_in_threadpool(
        feed, layer=layer_id.strip("/"), overrides=overrides, ruled=True
    )
    card = next((c for c in rows if c.ref == ref.strip()), None)

    session.add(
        FlatsCrossrefRuling(
            layer=layer_id.strip("/"),
            ref=ref.strip(),
            outcome=outcome,
            note=tidy,
            lots=card.lots if card else None,
            fields_touched=";".join(card.fields) if card else "",
            decided_by=getattr(user, "email", "") or "unknown",
        )
    )
    await session.commit()
    return await render(at=skipped)


@router.get("/flats/book/{document:path}", response_model=None)
async def flats_book(
    request: Request, session: DBSession, document: str
) -> FileResponse | HTMLResponse:
    """The PDF a document was read out of, so a browser can render its pages.

    Served from here rather than linked to the codifier for two reasons. A city
    web server is not a dependency a review session should have, and several of
    these books answer an ordinary browser request with a redirect chain or a
    rate limit. And the file served here is checked: its bytes hash to what the
    page map recorded, so page 239 is the page the map counted, not page 239 of
    a later edition that renumbered everything.
    """
    await _get_user(session, request)
    if document not in _known_documents():
        return HTMLResponse("no such stored document", status_code=404)
    try:
        # First view of a book is a twenty-megabyte download from a city web
        # server. Doing that on the event loop would stall every other request
        # in the worker behind one reviewer opening one page.
        path = await run_in_threadpool(books.ensure, _store(), document)
    except books.BookError as exc:
        return HTMLResponse(str(exc), status_code=409)
    return FileResponse(
        path,
        media_type="application/pdf",
        # inline, or the browser downloads it instead of rendering it in place.
        headers={
            "Content-Disposition": "inline",
            # The bytes are pinned to a hash, so a cached copy can never be the
            # wrong edition. Re-downloading 20 MB per card would make the
            # feature slower than the thing it replaces.
            "Cache-Control": "private, max-age=86400",
        },
    )


# --- reading queues ---------------------------------------------------------
#
# The uncited ledger counts every measured statement in a document we hold that
# no encoded value quotes: 4,693 rows, one per statement, grouped by city. It
# is the right ledger and an unworkable list, and for one reason -- the unit it
# prints is not the unit anybody decides in. One decision covers a section, and
# the same 4,693 lines are 649 sections.
#
# So these screens regroup by section and split by the question being asked.
# One queue, one question, one row of buttons. A reviewer opens a queue and
# knows what kind of reading the next hour is.


async def _reading_inbox(session: DBSession) -> dict[str, dict[str, Reading]]:
    """The latest reading decision per card, by layer, from the review inbox.

    Rules load from the repository; this is what has been decided since and not
    yet drained into it. Applied over the rule files rather than merged with
    them, because a reviewer who changes their mind writes a new row and the
    newest is the one that counts.
    """
    rows = (
        await session.execute(
            select(FlatsReadingRuling).order_by(FlatsReadingRuling.decided_at)
        )
    ).scalars()
    out: dict[str, dict[str, Reading]] = {}
    for r in rows:
        out.setdefault(r.layer, {})[card_key(r.path, r.section)] = Reading(
            queue=r.queue,
            outcome=r.outcome,
            note=r.note,
            fingerprint=r.fingerprint or "",
        )
    return out


async def _reading_pending(session: DBSession) -> int:
    """Decisions recorded and not yet written into the rule files.

    Surfaced rather than hidden. An undrained ruling has not taken effect, and
    a reviewer is entitled to know the difference between "decided" and "in
    force".
    """
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(FlatsReadingRuling)
                .where(FlatsReadingRuling.exported_at.is_(None))
            )
        ).scalar_one()
    )


def _reading_ctx(
    queue: str,
    rows: Sequence[ReadingCard],
    *,
    layer: str,
    field: str,
    ruled: bool,
    skipped: int = 0,
    pending: int = 0,
    error: str = "",
    note: str = "",
) -> dict[str, Any]:
    layers = _layers()
    # Skipping walks the queue rather than reordering it: the card a reviewer
    # could not answer stays exactly where it was for whoever comes next, and
    # the offset lives in the URL so a reload does not silently rewind.
    ahead = rows[skipped:] if skipped < len(rows) else []
    title, question = QUEUES[queue]
    # The document's own lines around the statements, fetched for the one card
    # on screen. A statement lifted out of a table is unreadable alone, and
    # putting that behind a link labelled with a line number meant nobody saw
    # it. One document read per page view; the store caches the file.
    around = reading_context(ahead[0], _store()) if ahead else ()
    fields: dict[str, int] = {}
    for card in rows:
        for name in card.fields:
            fields[name] = fields.get(name, 0) + 1
    return {
        "queue": queue,
        "queue_title": title,
        "queue_question": question,
        "card": ahead[0] if ahead else None,
        "around": around,
        "remaining": len(ahead),
        # The lines behind what is left, not behind the whole queue. Two
        # numbers side by side describing different sets read as one number
        # contradicting the other.
        "lines_ahead": sum(len(c.lines) for c in ahead),
        "min_note": MIN_RULING,
        "outcomes": list(READING_OUTCOMES[queue].items()),
        "jurisdictions": sorted(layers),
        "labels": {k: (v.label or k.rsplit("/", 1)[-1]) for k, v in layers.items()},
        "field_menu": sorted(fields.items(), key=lambda kv: (-kv[1], kv[0]))[:14],
        "sel": {"layer": layer, "field": field, "ruled": ruled},
        "error": error,
        "note": note,
        "pending": pending,
        "skipped": skipped,
    }


@router.get("/flats/reading", response_class=HTMLResponse)
async def flats_reading_index(request: Request, session: DBSession) -> HTMLResponse:
    """Pick a mode for the session.

    The landing page exists because the first decision of the day is not about
    a card, it is about what kind of reading to do. Four counts and four
    questions; everything else is one click away.
    """
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    tally = await run_in_threadpool(_reading_tally)
    return templates.TemplateResponse(
        request,
        "flats_reading_index.html",
        {
            **_base_ctx(user, dedup_count, "flats_reading", conflicts_count=conflicts_count),
            "queues": [
                {
                    "key": kind,
                    "title": QUEUES[kind][0],
                    "question": QUEUES[kind][1],
                    "cards": tally[kind][0],
                    "lines": tally[kind][1],
                }
                for kind in KINDS
            ],
            "pending": await _reading_pending(session),
        },
    )


@router.get("/flats/reading/{queue}", response_class=HTMLResponse)
async def flats_reading(
    request: Request,
    session: DBSession,
    queue: str,
    layer: str = Query(""),
    field: str = Query(""),
    ruled: bool = Query(False),
    skipped: int = Query(0, ge=0),
) -> HTMLResponse:
    """One queue, worst first.

    Ranked by disagreement before consequence. Most cards confirm a figure we
    already hold and a handful print a different one; sorted by lots alone,
    Portland's bulk would bury every finding in the corpus.
    """
    if queue not in KINDS:
        return RedirectResponse("/flats/reading", status_code=303)
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    overrides = await _reading_inbox(session)
    rows = await run_in_threadpool(
        reading_feed,
        queue,
        layer=layer or None,
        field=field or None,
        ruled=ruled,
        overrides=overrides,
    )
    return templates.TemplateResponse(
        request,
        "flats_reading.html",
        {
            **_base_ctx(user, dedup_count, "flats_reading", conflicts_count=conflicts_count),
            **_reading_ctx(
                queue,
                rows,
                layer=layer,
                field=field,
                ruled=ruled,
                skipped=skipped,
                pending=await _reading_pending(session),
            ),
        },
    )


@router.post("/ui/flats/reading/rule", response_class=HTMLResponse)
async def flats_reading_rule(
    request: Request,
    session: DBSession,
    queue: str = Form(...),
    layer_id: str = Form(...),
    path: str = Form(...),
    section: str = Form(""),
    fingerprint: str = Form(""),
    outcome: str = Form(""),
    note: str = Form(""),
    action: str = Form("rule"),
    layer: str = Form(""),
    field: str = Form(""),
    ruled: bool = Form(False),
    skipped: int = Form(0),
) -> HTMLResponse:
    """Record one decision, or skip past it, and hand back the next card.

    Decisions land in the review inbox rather than in the rule files. The
    container rebuilds those files from git on every deploy, so a ruling
    spliced into a running container is gone at the next release; a row here
    survives, and the drain writes it into the repository for commit.

    The note is required and a refusal keeps what was typed. A tagged card with
    no reasoning is worse than an open one — the open one still shows the
    sentences, and the tagged one shows a word nobody can check.
    """
    note = _no_nul(note)
    user = await _get_user(session, request)

    async def render(error: str = "", keep: str = "", at: int = 0) -> HTMLResponse:
        overrides = await _reading_inbox(session)
        rows = await run_in_threadpool(
            reading_feed,
            queue if queue in KINDS else KINDS[0],
            layer=layer or None,
            field=field or None,
            ruled=ruled,
            overrides=overrides,
        )
        return templates.TemplateResponse(
            request,
            "partials/flats_reading_card.html",
            _reading_ctx(
                queue if queue in KINDS else KINDS[0],
                rows,
                layer=layer,
                field=field,
                ruled=ruled,
                skipped=at,
                pending=await _reading_pending(session),
                error=error,
                note=keep,
            ),
            status_code=400 if error else 200,
        )

    # Skipping is a real answer to "I cannot rule on this yet" and needs to
    # cost nothing. It advances past the card without recording anything,
    # leaving it in place for whoever comes next.
    if action == "skip":
        return await render(at=skipped + 1)

    if queue not in KINDS:
        return await render("that queue does not exist", keep=note, at=skipped)
    if outcome not in READING_OUTCOMES[queue]:
        return await render(
            "pick one of the answers this queue asks for", keep=note, at=skipped
        )
    if len(" ".join(note.split())) < MIN_RULING:
        return await render(
            f"say why, in at least {MIN_RULING} characters — a card closed with "
            f"a word nobody can check is worse than an open one",
            keep=note,
            at=skipped,
        )
    if layer_id not in _layers():
        return await render("that is not a jurisdiction we hold", keep=note, at=skipped)

    session.add(
        FlatsReadingRuling(
            layer=layer_id,
            path=path,
            section=section,
            queue=queue,
            outcome=outcome,
            note=" ".join(note.split()),
            fingerprint=fingerprint,
            decided_by=getattr(user, "email", "") or "unknown",
        )
    )
    await session.commit()
    return await render(at=skipped)


# --- word review -------------------------------------------------------------
#
# The queue underneath signing. Signing asks whether a number matches the
# sentence it was taken from; this asks whether the sentence measures what we
# think it measures. Four cities in this corpus give four incompatible tests
# for "corner lot" and seven subtract seven different lists from a "net acre",
# so a number read perfectly can still be the wrong number -- and finding that
# out after three hundred signatures means signing some of them again.


async def _word_inbox(session: DBSession) -> dict[str, dict[str, Reading]]:
    """The latest word decision per card, by layer, from the review inbox.

    Rules load from the repository; this is what has been decided since and not
    yet drained into it. ``Reading`` is reused rather than a third model being
    invented for it: the shape a word ruling needs is exactly what queue asked,
    what was answered, why, and against what text.
    """
    rows = (
        await session.execute(
            select(FlatsWordRuling).order_by(FlatsWordRuling.decided_at)
        )
    ).scalars()
    out: dict[str, dict[str, Reading]] = {}
    for r in rows:
        out.setdefault(r.layer, {})[r.term] = Reading(
            queue=r.standing,
            outcome=r.outcome,
            note=r.note,
            fingerprint=r.fingerprint or "",
        )
    return out


#: The last landing-page count of the words queues, and the decisions it was taken with.
_WORD_TALLY: list[tuple[dict[str, dict[str, Reading]], dict[str, tuple[int, int]]]] = []


def _word_tally(overrides: dict[str, dict[str, Reading]]) -> dict[str, tuple[int, int]]:
    """Cards and numbers per standing, worked out again only after a new decision.

    Everything else it reads -- the rules, the codes' own glossaries, the lot
    coverage -- is baked into the image, and reading every city's glossary
    took 7 to 12 s an opening.
    """
    for seen, counted in _WORD_TALLY:
        if seen == overrides:
            return counted
    counted = word_tally(layers=_read_layers(), overrides=overrides)
    _WORD_TALLY[:] = [(overrides, counted)]
    return counted


async def _word_pending(session: DBSession) -> int:
    """Word decisions recorded and not yet written into the rule files."""
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(FlatsWordRuling)
                .where(FlatsWordRuling.exported_at.is_(None))
            )
        ).scalar_one()
    )


def _word_ctx(
    queue: str,
    rows: Sequence[WordCard],
    *,
    layer: str,
    field: str,
    ruled: bool,
    skipped: int = 0,
    pending: int = 0,
    error: str = "",
    note: str = "",
) -> dict[str, Any]:
    layers = _layers()
    ahead = rows[skipped:] if skipped < len(rows) else []
    title, question = WORD_QUEUES[queue]
    fields: dict[str, int] = {}
    for card in rows:
        for name in card.fields:
            fields[name] = fields.get(name, 0) + 1
    return {
        "queue": queue,
        "queue_title": title,
        "queue_question": question,
        "card": ahead[0] if ahead else None,
        "remaining": len(ahead),
        # The numbers behind what is *left*, not behind the whole queue. Two
        # counts side by side describing different sets read as one number
        # contradicting the other.
        "values_ahead": sum(c.values for c in ahead),
        "min_note": MIN_RULING,
        "outcomes": list(WORD_OUTCOMES[queue].items()),
        "jurisdictions": sorted(layers),
        "labels": {k: (v.label or k.rsplit("/", 1)[-1]) for k, v in layers.items()},
        "field_menu": sorted(fields.items(), key=lambda kv: (-kv[1], kv[0]))[:14],
        "sel": {"layer": layer, "field": field, "ruled": ruled},
        "error": error,
        "note": note,
        "pending": pending,
        "skipped": skipped,
    }


@router.get("/flats/words", response_class=HTMLResponse)
async def flats_words_index(request: Request, session: DBSession) -> HTMLResponse:
    """Pick a standing for the session.

    Three, and they are three different jobs — go and fetch a book nobody has
    opened, decide what a silent code lets us assume, compare a definition to
    how we measure. Mixing them is the tax the verticals design exists to
    avoid.
    """
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    overrides = await _word_inbox(session)
    tally = await run_in_threadpool(_word_tally, overrides)
    return templates.TemplateResponse(
        request,
        "flats_words_index.html",
        {
            **_base_ctx(user, dedup_count, "flats_words", conflicts_count=conflicts_count),
            "standings": [
                {
                    "key": kind,
                    "title": WORD_QUEUES[kind][0],
                    "question": WORD_QUEUES[kind][1],
                    "cards": tally[kind][0],
                    # Not "values". Jinja resolves an attribute before a key, so
                    # a dict with a "values" key renders dict.values -- the bound
                    # method, printed as "<built-in method values ...>".
                    "numbers": tally[kind][1],
                }
                for kind in WORD_STANDINGS
            ],
            "pending": await _word_pending(session),
        },
    )


@router.get("/flats/words/{queue}", response_class=HTMLResponse)
async def flats_words(
    request: Request,
    session: DBSession,
    queue: str,
    layer: str = Query(""),
    field: str = Query(""),
    ruled: bool = Query(False),
    skipped: int = Query(0, ge=0),
) -> HTMLResponse:
    """One standing, heaviest first.

    Ranked by the numbers resting on the word here, then by lots. Consequence
    is the sort and never a filter — a small city's word is still wrong if it
    is wrong.
    """
    if queue not in WORD_STANDINGS:
        return RedirectResponse("/flats/words", status_code=303)
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    overrides = await _word_inbox(session)
    rows = await run_in_threadpool(
        word_feed,
        queue,
        layer=layer or None,
        field=field or None,
        ruled=ruled,
        overrides=overrides,
    )
    return templates.TemplateResponse(
        request,
        "flats_words.html",
        {
            **_base_ctx(user, dedup_count, "flats_words", conflicts_count=conflicts_count),
            **_word_ctx(
                queue,
                rows,
                layer=layer,
                field=field,
                ruled=ruled,
                skipped=skipped,
                pending=await _word_pending(session),
            ),
        },
    )


@router.post("/ui/flats/words/rule", response_class=HTMLResponse)
async def flats_words_rule(
    request: Request,
    session: DBSession,
    queue: str = Form(...),
    layer_id: str = Form(...),
    term: str = Form(...),
    fingerprint: str = Form(""),
    outcome: str = Form(""),
    note: str = Form(""),
    action: str = Form("rule"),
    values_touched: int = Form(0),
    lots: int = Form(0),
    fields_touched: str = Form(""),
    layer: str = Form(""),
    field: str = Form(""),
    ruled: bool = Form(False),
    skipped: int = Form(0),
) -> HTMLResponse:
    """Record one decision about a word, or skip past it, and hand back the next.

    Decisions land in the review inbox rather than in the rule files, because
    the container rebuilds those from git on every deploy and a ruling spliced
    into a running container would be gone at the next release.

    The outcome is checked against the standing that asked, not against the
    whole vocabulary. "Nobody has read this city's definitions" is not an
    answer to a word the city plainly defines, and a screen that accepts it
    silently records a decision nobody made.
    """
    note = _no_nul(note)
    user = await _get_user(session, request)

    async def render(error: str = "", keep: str = "", at: int = 0) -> HTMLResponse:
        overrides = await _word_inbox(session)
        rows = await run_in_threadpool(
            word_feed,
            queue if queue in WORD_STANDINGS else WORD_STANDINGS[0],
            layer=layer or None,
            field=field or None,
            ruled=ruled,
            overrides=overrides,
        )
        return templates.TemplateResponse(
            request,
            "partials/flats_word_card.html",
            _word_ctx(
                queue if queue in WORD_STANDINGS else WORD_STANDINGS[0],
                rows,
                layer=layer,
                field=field,
                ruled=ruled,
                skipped=at,
                pending=await _word_pending(session),
                error=error,
                note=keep,
            ),
            status_code=400 if error else 200,
        )

    if action == "skip":
        return await render(at=skipped + 1)

    if queue not in WORD_STANDINGS:
        return await render("that queue does not exist", keep=note, at=skipped)
    if outcome not in WORD_OUTCOMES[queue]:
        return await render(
            "pick one of the answers this queue asks for", keep=note, at=skipped
        )
    if len(" ".join(note.split())) < MIN_RULING:
        return await render(
            f"say why, in at least {MIN_RULING} characters — a word closed with "
            f"a word nobody can check is worse than an open one",
            keep=note,
            at=skipped,
        )
    if layer_id not in _layers():
        return await render("that is not a jurisdiction we hold", keep=note, at=skipped)

    session.add(
        FlatsWordRuling(
            layer=layer_id,
            term=term,
            standing=queue,
            outcome=outcome,
            note=" ".join(note.split()),
            fingerprint=fingerprint,
            lots=lots,
            values_touched=values_touched,
            fields_touched=fields_touched,
            decided_by=getattr(user, "email", "") or "unknown",
        )
    )
    await session.commit()
    return await render(at=skipped)


# --- lots: what the screen said about each one -------------------------
#
# The county run lands in ``flats.lots`` / ``flats.lot_results`` and until
# these two pages nothing read it: 289,845 lots and their verdicts, visible
# only through psql. The list counts by colour and filters by city, zone and
# colour; the lot page shows one lot, the facts the screen read off it, and
# what each building design was told -- the verdict first, and the colour it
# would take once the rules are signed beside it, never in its place (the
# 2026-09-17 ruling). Read-only: a ruling on a lot is a ruling on the code
# that produced it, and those live on the signing pages.

#: The colours in the order a lot is best described by them. A lot with one
#: green design and one red is a green lot -- the buyer picks the design --
#: so "either design" takes the lowest rank across the run's designs, the
#: same choice ``flats.ingest.quadfit.per_lot`` makes.
_COLOURS = FLATS_COLOUR_ORDER

#: What each colour means, said once and reused on both pages.
_COLOUR_WORDS = {
    "green": "clears every standard we hold",
    "yellow": "clears, with an exception to ask the city for",
    "unknown": "cannot be told yet",
    "red": "misses a standard no exception covers",
}

#: What each colour means under the colour rule (flats/config/colour.yaml,
#: FOLLOWUPS 37, Steph 2026-10-02/03): RED is a standard missed -- no
#: variance is counted on -- YELLOW an open question big enough to turn the
#: lot red, GREEN neither. A run screened before the rule carries only
#: ``if_signed`` and keeps the words above; "unknown" survives only on a lot
#: nothing measured.
_RULE_COLOUR_WORDS = {
    "green": "clears every standard we hold, and no open question is big enough to change that",
    "yellow": "clears what we hold, but an open question could still turn it red",
    "unknown": "cannot be told yet: nothing measured this lot",
    "red": "misses a standard -- the building does not fit, or the rules here do not allow it",
}

#: The checks a lot can miss, said plainly. Anything else reads as its name.
_CHECK_WORDS = {
    "fit_ft": "the building and its parking do not fit",
    "use": "the zone does not allow four attached homes",
    "mapped_open_space": "mapped open space reaches into the lot",
    "min_lot_area_sqft": "lot smaller than the minimum",
    "min_frontage_ft": "street frontage shorter than the minimum",
    "min_lot_width_ft": "lot narrower than the minimum",
    "min_average_lot_width_ft": "lot narrower on average than the minimum",
    "min_lot_depth_ft": "lot shallower than the minimum",
    "max_lot_depth_ratio": "lot deeper for its width than allowed",
    "coverage_pct": "building covers more of the lot than allowed",
    "impervious_pct": "more paving and roof than allowed",
    "far": "more floor area than allowed",
    "height_ft": "building taller than allowed",
    "stories": "more storeys than allowed",
    "min_height_ft": "building shorter than the minimum",
    "min_stories": "fewer storeys than the minimum",
    "min_ground_story_ft": "ground storey lower than the minimum",
    "min_far": "less floor area than the minimum",
    "roof_pitch": "the district requires a pitched roof and the pod's roof is flat",
    "mass_footprint": "the district caps the footprint under one roof below the pod's",
    "max_units": "more homes than the zone allows here",
    "min_units": "fewer homes than the zone requires here",
    "density_du_per_acre": "more homes per acre than allowed",
    "min_density_du_per_acre": "fewer homes per acre than required",
    "parking_stalls": "fewer parking spaces than required",
    "parking_cap": "more parking spaces than allowed",
    "parking_court": "the plan parks in a shared parking court, which this plan district allows only as part of a planned unit development (PUD), not on an ordinary lot",
    "parking_lot_street": "the plan's parking court is a parking lot under the county code, and building one here (on Local Street Connectivity lands, in a Pedestrian/Bicycle District, or where a street ends at the lot to be carried through it) owes a new street connection the lot cannot carry",
    "covered_parking": "covered parking required",
    "open_space_pct": "less open space than required",
    "open_space_sqft": "less open space than required",
    "open_space_shape": "open space too narrow",
    "landscaped_pct": "less landscaping than required",
    "fire_access_ft": "the fire hose cannot reach the far wall within 150 ft",
    "townhouse_offset": "the district wants townhouses in a row of four or more to step their front wall back at least 2 ft every two homes, and this building's front is one straight wall",
    "front_porch_sqft": "the code wants a covered front porch of a set size on every home (Oregon City's Park Place plan 80 sq ft, Tigard rowhouses 48 sq ft), and this building has none",
    "front_porch_gap_ft": "the code wants a front porch on any home this near the street (Oregon City's South End plan: within 20 ft of the sidewalk or the front lot line; Milwaukie townhouses: within 50 ft of a front or side street lot line), and this building has none and cannot stand farther back",
    "front_porch_depth_ft": "the code wants a covered porch at least 5 ft deep at every front door of homes beside a transit street (Sandy), and this building has none",
    "wall_opening_gap_ft": "a wall with the homes' doors, or one the city wants windows in, stands under 3 ft from a side or rear lot line, where the building code allows none",
    "steep_ground": "too steep: the building and its parking do not fit on the ground under 15% slope",
    "site_grade_pct": "too steep: the ground under the building and its parking falls more than 15%",
    "driveway_frontage_share": "driveway takes more of the frontage than allowed",
    "parking_frontage_share": "the parking faces more of a street frontage than allowed (front, side or rear street)",
    "parking_frontage_width": "the parking faces a longer stretch of a street than the feet allowed (front, side or rear street)",
    "front_yard_vehicle_share": "parking takes more of the front yard than allowed",
    "side_street_yard_vehicle_share": "the driveway takes more of the corner's side-street yard than allowed",
    "drive_street_setback": "the driveway may cross a street setback facing homes across the street, which the city allows only when that street is the lot's only one",
    "building_frontage_share": "the building fills less of the street frontage than the code asks (one pod on a wide lot)",
    "building_frontage_other_share": "the building fills less of the side or far street frontage than the code asks",
    "institutional_share": "institutional land, never a pod site",
    # Said where no row names the reason; where one does, :func:`flats_plain.ruled_out` says that reason alone.
    "roll_red": "the county's records or the map rule it out: public land, a school, a mall or shopping center, common ground, or a parcel the county values at $0",
    "fire_street_ft": "the only street a fire truck can come by is under the 20 ft it needs, by two photos or more, and the homes have no sprinklers",
    "one_home_parcel": "this lot was split off to hold one home of a fourplex or cottage group, and the code allows no more than one home on such a lot",
    "alley_open": "the only way in is the alley behind, and no car can get through it: trees, hedge, lawn or a shed stand in it",
    "outside_ugb": "outside the Portland-area urban growth boundary: state middle-housing and affordability rules do not apply, or (county land in a small town's growth area) do not require the county to allow fourplexes (Steph 2026-12-05)",
    "jurisdiction_off": "the city is switched off and ruled red (Lake Oswego: the Mountain Park covenants; Steph 2026-12-05)",
    "pod_footprint_area": "the lot is smaller than the building's footprint",
    "pod_width": "the lot is too narrow: no 20 ft circle fits inside it, and the building is wider than that",
    "pdx_min_far": "too little building for the lot: Portland's main street overlay asks for more floor area than the four homes give",
    "pdx_protected_resource": "a protected historic building stands on the lot: removing it needs the city's demolition review",
    "historic_listed": "a landmark on the city's historic list or the National Register stands on the lot: removing it needs a public hearing that can refuse it",
    "entrance_grade": "the main entrance more than 4 ft from grade: on the floor the foundation stands the drawn building at, its street-facing entrance is more than 4 ft above the average ground at the outer corners of the street-facing wall (Portland 33.110.230.D, 33.120.231.D)",
    "foundation_steps_cap": "the six-step cap at the doors: on every foundation method open to the lot, a door of the drawn building stands more than six precast steps (51.5 in) above the ground",
    "foundation_stair_room": "no room for the steps: a door's precast steps land on the parking court, the drive lane or past the lot line wherever the building can stand",
    "public_sewer_service": "no public sewer: the lot is outside every sewer district and service area, and its sewer provider has no main within 800 ft",
    "pdx_historic_review": "a new building here needs Portland's historic resource review, decided on whether it fits the district's character",
    "pdx_design_review": "a new building here needs Portland's design review, decided on the city's design guidelines",
    "pdx_active_use": "the lot is on a Portland transit street in the main street overlay: from 2029 a quarter of the ground floor near the street must be a shop, office or similar, and four homes have none",
    "front_setback_max_ft": "the building stands farther back from the front street than allowed",
    "side_setback_max_ft": "the building stands farther from a side lot line than allowed",
    "street_side_setback_max_ft": "the building stands farther back from the side street than allowed",
    "street_climb_pct": "too steep to drive in: the ground from the street to the parking climbs more than 30%",
    "court_turns": "a car cannot be shown to turn into every parking space",
    "private_open_space_shape": "a private patio narrower than the code asks",
    "home_lot_area_sqft": "a lot of its own for each home smaller than the minimum",
    "home_lot_frontage_ft": "a lot of its own for each home with less street frontage than the minimum",
    "home_lot_width_ft": "a lot of its own for each home narrower than the minimum",
    "fit_across_ft": "the building and its parking side by side do not fit across the lot",
    "pdx_design_corner": "the lot is a corner lot in a Portland neighborhood or town center under the design overlay, where the corner building needs a lobby or shop entrance at the corner, and four homes have none; Steph ruled this a fail",
}

#: What the verdict the screen actually gave means. Today it is "unknown" on
#: every lot because no rule is signed; the colour beside it is the answer
#: *if* the rules it rests on are confirmed as read.
_VERDICT_WORDS = {
    "unknown": "cannot be told yet — the rules behind it are not signed",
    "green": "clears every signed standard",
    "yellow": "clears, with an exception to ask for",
    "red": "misses a signed standard",
}

#: Reason codes, said to somebody who will not open ``flats/score/screen.py``.
_REASON_WORDS = {
    "WINDOWS_SHORT": "a wall facing a street has less window than the code asks for, and nothing tried fixes it: not the side-door building, and not more glass in the front, home 1's end or the far end wall",
    "WINDOWS_FRONT": "a wall facing a street has less window than the code asks for: each home needs a bigger upstairs front window",
    "WINDOWS_HOME1_END": "a wall facing a street has less window than the code asks for: it needs one more window in home 1's end wall",
    "WINDOWS_SIDE_DOOR": "a wall facing a street has less window than the code asks for: the side-door building, or the plan turned end for end, fixes it",
    "WINDOWS_FAR_END": "a wall facing a street has less window than the code asks for: it needs windows in the far end wall",
    "WINDOWS_SEVERAL": "a wall facing a street has less window than the code asks for: it needs more glass in two walls or more at once, and the lot's flag says which",
    "WINDOWS_NOT_DESIGNED": "a wall facing a street has less window than the code asks for, and the version of the building this lot needs is not designed yet: the lot's flag says which",
    "WINDOWS_BARE_BASE": "every wall facing a street has enough window unless bare foundation counts as wall, which the code's words do not say",
    "WINDOWS_ESTIMATE": "a wall facing a street has within 5 percent of the window the code asks for, so the answer rests on the factory's estimate of the glass",
    "WINDOWS_UNCHECKED": "the building's windows could not be checked against the place's rule",
    "STATE_WAIVER_ROOF": "only a roof slope rule makes this lot red, and state law makes the city waive it when asked, which costs a request — the lot stays red",
    "STATE_WAIVER_PORCH": "only a front porch rule makes this lot red, and state law makes the city waive it when asked, which costs a request — the lot stays red",
    "STATE_WAIVER_OFFSET": "only a rule that the front wall steps back every few homes makes this lot red, and state law makes the city waive it when asked, which costs a request — the lot stays red",
    "STATE_WAIVER_SEVERAL": "only design rules on the roof, porch or front wall make this lot red, and state law makes the city waive them when asked, which costs a request — the lot stays red",
    "STATE_WAIVER_UNCLEAR": "only a design rule makes this lot red, and whether state law makes the city waive that one is not settled",
    "RULE_UNVERIFIED": "a rule this rests on has not been signed",
    "RELIEF_UNCONFIRMED": "the exception it would ask for has not been read",
    "SUSPECT_CONDO_UNKNOWN_AREA": "condominium interest; parcel area is not known",
    "SUSPECT_CONDO_COMMON_AREA": "likely condominium common-element land; real land that is encumbered",
    "SUSPECT_STACKED_UNIT": "likely a condominium unit in a larger building, not a lot the building sits on",
    "CONDO_AIR_PARCEL": "condominium air parcel, not land",
    "CLOSER_LOOK_MIN_DENSITY": "closer look: the lot is big enough that the city wants more homes on it than four",
    "CLOSER_LOOK_MIN_FAR": "closer look: the city asks for more floor area on a lot this size than the four homes give — a bigger building could meet it",
    "CLOSER_LOOK_USE_DENSITY": "closer look: the city allows the four homes here only if the lot carries a minimum number of homes per acre, and one building on a lot this size is below it — more homes could meet it",
    "CLOSER_LOOK_GROUND_FLOOR_USE": "closer look: on this street the city wants most of a building's ground floor near the street to be shops or offices, and these are four homes — it may work only if the building can sit far enough back",
    "DRIVEWAY_NEAR_INTERSECTION_100FT": "Durham asks the driveway to stand at least 100 ft from a street intersection, and on this lot it cannot, so a new driveway needs the city's agreement; worth a call about access",
    "CLOSER_LOOK_SLOPE": "closer look: the ground under the building and its parking slopes between 5% and 15% — a stepped foundation or retaining walls to price",
    "CLOSER_LOOK_STEEP_COARSE": "closer look: the coarse elevation map shows ground too steep to build on where the building and its parking would go — the lot was screened as though it were buildable until the detailed lidar map or a survey checks it",
    "CLOSER_LOOK_ROOF_BOOK": "closer look: the city holds new homes here to the styles of a design book we have not read (the Villebois Architectural Pattern Book in Wilsonville), so we do not know whether a flat roof is allowed -- get the book and check its roof forms",
    "CLOSER_LOOK_ROOF_ELEMENTS": "closer look: the city wants the street face to show three roof design features from its list (Tualatin), half of which need a sloped roof, and this building's flat roof reaches three only with deep eaves, an overhang and roof sections at different heights, none of them in the design yet -- a design change to confirm with the architect",
    "CLOSER_LOOK_ENTRANCE_SIDE": "closer look: fits only turned sideways, its doors to a side yard — the code wants a front door to face the street, and either one door on the street end of the building is not shown to be enough here or no plan with that door was found that passes",
    "END_DOOR": "front door on the street end: the building stands end-on to the street with the first home's front door on its 25 ft street wall, and the other three front doors facing right as seen from the street (a note; the colour does not move)",
    "WINDOW_GRIDS": "needs window grids: the city's list of design features is met only with grids in every window that faces a street, so order the building for this lot with them (a note; the colour does not move)",
    "CLOSER_LOOK_DRIVEWAY_SIDEWALK": "closer look: the driveway sits between the code's two distances from a neighbour's lot line (Beaverton 3 or 6 ft; Gladstone 8 or 11 ft, the curb cut's 5 ft plus its 3 or 6 ft wing); which one applies depends on the street's sidewalk type, which we do not hold, so it is only clear at the smaller",
    "CLOSER_LOOK_ALLEY_STREET": "closer look: the city's code may count an alley as a street (Milwaukie, Happy Valley, Wood Village, King City), so the alley beside this lot may make it a through lot or a corner-like lot, with bigger yards, and may bar parking between the building and the alley",
    "CLOSER_LOOK_SINGLE_HOUSE_SETBACKS": "closer look: Troutdale may also hold a fourplex to the single-house front and rear yards, which are deeper than the fourplex table's; the plan fits at the fourplex yards but not at the single-house ones (in the Town Center's MDR, the single-house 20 ft of street frontage against the fourplex 16), so the lot stays yellow until that reading is settled (Steph 2026-11-30)",
    "NEIGHBOUR_DRIVEWAY_GAP": "neighbour's driveway: the city wants a gap between our new driveway and any driveway on the lot next door (5 ft of plain curb in Portland, more in some cities), and we do not have a map of the neighbours' driveways, so it is not checked — the lot keeps its colour (Steph 2026-12-10), but check the neighbours' driveways on site before fixing where ours goes",
    "FRONT_YARD_AVERAGING": "Wilsonville front-yard averaging: the front yard may have to be as deep as the average of the neighbours' existing front yards within 150 feet, which we do not measure — the lot keeps its colour (Steph 2026-11-30), but check the neighbours' front yards before relying on the plan",
    "OPEN_SPACE_SET_ASIDE": "Wilsonville open space: if the lot is split into four townhouse lots, the city's rule asks a quarter of the land to be set aside as shared open space; we read state middle-housing law as taking that rule off (a call Steph has not yet confirmed), so the lot keeps its colour, but check the open space before relying on the split-lot plan",
    "CLOSER_LOOK_PLANNED_DEVELOPMENT": "closer look: the lot is over two acres, and Wilsonville then requires a planned development permit before any building permit, with its own review and a quarter of the land as open space, which we do not check",
    "CLOSER_LOOK_DRIVEWAY_LOT_LINE": "closer look: no plan was found that draws the driveway as far from a neighbour's lot line as the city's standards ask, with the building, its steps and its parking where they fit; a driveway shared with the neighbour, or the city's approval, is the way through",
    "PDX_PLAN_VEHICLE_AREA": "the Gateway, East Corridor or Hollywood plan district bars parking and driveways between the building and the street, and a drive past the building's side counts as between (East Corridor allows a straight one); with only one street, no alley and no private road, no plan was found that keeps the rule and passes every other check (in Gateway none can)",
    "DRIVE_NO_STREET": "with the building placed where it fits, no driveway as wide as the lane can get from the street to the parking without crossing a neighbour's lot or the building, so the cars would have no way in; Steph ruled this a fail, not a closer look",
    "DRIVE_STRIP": "the planted strip the code asks beside a neighbour's lot line does not fit: with the building placed where it fits, the parking court, the lane or the driveway to the street comes closer to a neighbour's line than the strip's width by more than half a foot, and no other driveway route keeps it; Steph ruled the strip is drawn into the plan, so this is a fail",
    "CLOSER_LOOK_DRIVE_STRIP": "closer look: the parking court, lane or driveway to the street could not be measured against the planted strip the code asks beside a neighbour's lot line, or comes within half a foot of fitting it on a plan whose building already misses its own fit, or whose steps already stand on that paving, by part of that half foot; a survey of the lot lines decides",
    "DRIVE_STRIP_TIGHT": "planted strip: the parking court, lane or driveway to the street comes within half a foot of fitting the planted strip the code asks beside a neighbour's lot line, the same allowance the building's own fit has; Steph ruled a fit within half a foot is green with a note, so the survey decides it (a note; the colour does not move)",
    "CORNER_TIE_PLANNER": "Canby: on an equal corner the City Planner may designate the front (16.04.320); the screen took the front that fits. The lot's two street sides are the same length, so the city's planner may pick which one is the front; that pick is a judgement, so the lot keeps its colour with a note (a note; the colour does not move)",
    "DRIVEWAY_LOT_LINE": "the driveway cannot stand far enough from a neighbour's lot line: the code asks at least 3 ft (6 ft on some sidewalk types), and the building and parking leave less",
    "CLOSER_LOOK_STREET_SETBACK_ACCESS": "closer look: the drive crosses a street setback that Portland keeps free of vehicle access where the street faces a residential zone, and this lot has another street the drive could use; the street's class and nearby transit streets, which could lift the bar, are not read",
    "CLOSER_LOOK_DRIVE_TOUCH": "closer look: the lot meets its street along less line than the narrowest driveway the code allows, so the drive to the parking would cross a neighbouring lot; a shared driveway with a recorded easement may answer it",
    "CLOSER_LOOK_L_COURT_UNDRAWN": "closer look: the parking court fits only as an L behind the building, set against the driveway's side, and the plan drawn for this lot does not show that court standing on it, so nothing measured it",
    "CLOSER_LOOK_COURT_END": "closer look: the parking court is reached straight off the side street (or an alley) with no driveway from the front, but the court as drawn does not reach that street's or alley's lot line along a driveway's width, so the cars would have no way in",
    "CLOSER_LOOK_COURT_MOUTH": "closer look: the driveway into the end of the parking court is narrower than the space cars need to turn in the parking court, and no spot was found for it where a car can get in and out of every stall",
    "CLOSER_LOOK_WINDOWS_LINE": "closer look: a long wall of the building, with windows of homes that have none on a street, stands less than 5 feet from the line of a commercial, employment or industrial neighbour, where Portland wants 5 feet; no other spot was found that keeps it, so the windows would have to move or a 10 foot open space be set aside",
    "CLOSER_LOOK_FRONT_WALK": "closer look: the code wants a hard walk 3 to 6 feet wide from the front doors to the street, and it is not shown to fit: either there is no clear ground for it beside the front steps as drawn, nor at any other spot found for the building, so the steps would have to turn or the plan be drawn another way, or this zone asks for walks we do not measure yet",
    "FRONT_WALK_IN_DRIVE": "note: the walk Portland wants from the front doors to the street only has room over the driveway: crossing it takes a marked strip of different paving, and running along it takes the whole driveway paved in blocks or bricks, so count on that paving",
    "CLOSER_LOOK_FRONTAGE_LANE": "closer look: the drawn parking, with the strip of paving beside the building that cars turn on, takes more of the street front than the code lets parking take, so the plan would have to be drawn another way",
    "CLOSER_LOOK_ALLEY_APRON": "closer look: the parking stands back from the alley its cars reverse into, and either the ground between them could not be paved across the whole row of stalls or paving it leaves less yard or open ground than the zone asks for",
    "CLOSER_LOOK_REAR_YARD_SHARE": "closer look: the parking and driveway as drawn cover more of the deep back yard Portland asks for here than the half the code lets cars use, even with only four stalls drawn, and no other spot for the building was found that keeps to it",
    "CLOSER_LOOK_DRIVE_NO_STREET": "closer look: as the plan is drawn, no driveway as wide as the lane can get from the street to the parking without crossing a neighbour's lot or the building, so the cars would have no way in; another placement of the building may leave room",
    "CLOSER_LOOK_DRIVE_UNDRAWN": "closer look: the plan as drawn shows no driveway from the street to the parking (the drawn one runs into a neighbour's line or past the lot's corner); a bent one might be found, but nobody has drawn it or checked it, and other spots for the building were tried first",
    "CLOSER_LOOK_DRIVE_BEND": "closer look: the driveway drawn for this lot bends on its way to the parking, and an ordinary car driven over it on paper does not get through (or could not be tested); a wider bend may work where the lot has room, and other spots for the building were tried first",
    "CLOSER_LOOK_DRIVE_ANGLE": "closer look: this place's code wants a driveway to meet the street square (at a right angle), the one drawn for this lot comes in at a slant, and no square driveway or other spot for the building was found that passes every check; drawn by hand one may, or the public works office may allow the angle",
    "CLOSER_LOOK_PLAN_ON_STEEP": "closer look: part of the building, its lane or the parking as drawn stands on ground too steep to build or park on (over 15 percent), or part of the plan on ground a mapped overlay keeps clear, and no other spot for the plan was found that avoids it; a retaining wall or a plan drawn by hand may answer it",
    "CLOSER_LOOK_STREET_CLIMB": "closer look: the ground between the street and the parking climbs or falls more steeply than this city lets a driveway, or over 30 percent once the bank in the public strip beside the pavement is counted, which is not the owner's to cut, or over 30 percent on a reading a survey has to settle, or could not be read, and no gentler spot for the plan was found",
    "street_climb_pct": "too steep to drive in: the lot climbs or falls more than 30 percent between the street line and the parking, on the gentlest way in of every plan tried; Steph ruled this a fail",
    "STREET_CLIMB_NOTED": "the ground between the street and the parking climbs or falls steeply (15 to 30 percent, with 4 feet or more of rise), or the driveway crosses a steep bank; this is a cost to price, not a bar (a note; the colour does not move)",
    "GROUND_CLOSE_NOTED": "confirm by survey: the ground under the plan, or the climb from the street to the parking, is inside its limit by less than the ground map's own error, about 4 inches (a note; the colour does not move)",
    "PARKING_GRADE_NOTED": "the ground under the parking is steeper than this place lets a finished parking area be (5 percent), so it has to be graded flatter; that takes under 4 feet of cut or fill, a cost to price and not a bar (a note; the colour does not move)",
    "CLOSER_LOOK_PARKING_GRADE": "closer look: the ground under the parking is steeper than this place lets a finished parking area be (5 percent), and grading it flat enough takes 4 feet or more of cut or fill, or its slope could not be read; a grading plan may answer it",
    "DRIVE_BENDS": "the driveway bends on its way to the parking; an ordinary car was driven over it on paper and gets in and out (a note; the colour does not move)",
    "CLOSER_LOOK_DISTRICT_EDGE": "closer look: the lot was read as wholly inside (or wholly outside) a mapped district because nearly all of it is, but the building or its parking stands on the part across the district's line, where the other side's rules apply and were not checked",
    "CLOSER_LOOK_PLAN_OFF_LOT": "closer look: the drawn driveway or parking court stands more than a foot past the lot line, so the plan that passed is not one this lot holds; another placement may fit",
    "CLOSER_LOOK_CORNER_RADIUS": "closer look: the drawn building stands too near the rounded corner the city takes for the curb at a street intersection, or the driveway or parking court stands on that corner, or no plan clear of it was drawn; another placement may fit",
    "CLOSER_LOOK_DRIVE_FRONT_YARD": "closer look: the driveway as drawn crosses the ground between the front doors and the street, and where every street the lot fronts is a busy one the county keeps townhouse driveways off that ground; it has to run in past the end of the building, or from another side",
    "CLOSER_LOOK_OTHERS_WAY": "closer look: somebody else's road or driveway probably runs over this lot (a private road, or the only way in to a neighbour whose lot touches no road) and where it runs has not been measured, or the drawn building, driveway or parking stands on it; that strip has to stay open, so measure it on the aerial or in the title report before counting on the plan",
    "OTHERS_WAY_TAKEN": "somebody else's road or driveway runs on this lot: its pavement was measured on the aerial and kept clear of the building and the parking; the recorded easement may be wider than the pavement, so check it in the title report (a note; the colour does not move)",
    "CLOSER_LOOK_PLAN_ON_CARVE": "closer look: the drawn building, driveway or parking court stands on ground a mapped overlay keeps building and paving off (a river, stream, wetland, flood or hillside area), or no plan clear of it was drawn; another placement may fit",
    "CLOSER_LOOK_POCKET_CITY_CODE": "closer look: the lot is inside a city but still carries the county's zoning from before it was annexed; it was measured under the county's zone, and which of the city's own development rules (parking, design) take the county's place there has not been read",
    "CLOSER_LOOK_PLAN_UNDRAWN": "closer look: the lot passed every rule that was read, but no full site plan (the building and its parking court) could be drawn on it, so the rules that are checked against the drawn plan, such as keeping the parking out of the front yard, were never checked",
    "CLOSER_LOOK_LEVEE_REVIEW": "closer look: the building stands within 100 ft of a Columbia River or Columbia Slough levee, where the drainage district must review new development before it is built; the district's rules were not read, so check with it, or place the building farther from the levee",
    "CLOSER_LOOK_LOT_LINE_BUFFER": "closer look: the drawn building, driveway or parking court stands inside the planted buffer the city requires along a side or rear line next to apartments, shops, schools or other uses that are not houses, or next to land whose use was not read (Gresham: 10 ft), or the yard the county keeps between an apartment building and a low-density neighbourhood next door (Multnomah County MR-4: as deep as the building is tall); another placement may fit",
    "CLOSER_LOOK_ALLEY_CENTRELINE": "closer look: the building stands within 10 ft of the middle of a narrow alley (under 20 ft wide), which the city keeps clear as a fire lane (Hillsboro), or the alley's width was not measured so its middle was taken at the lot line; move the building back from the alley or measure the alley",
    "CLOSER_LOOK_ENTRANCE_WALKWAY": "closer look: in this commercial or mixed-use zone the city asks for a 10 ft walkway along the wall with the front doors, on the lot and kept apart from the parking, and the drawn plan leaves no such strip before either long wall (Beaverton); another placement may fit",
    "CLOSER_LOOK_ROW_WIDTH_UNREAD": "closer look: the city takes a strip of the lot for the street when the building permit is issued, and this street has no class on the city's street map (where the city publishes none, it is not a plain local street) or belongs to the state, the county or a private owner, so the width it takes is not one the city's street plan sets; find the width the street's owner requires and keep the building behind the new line",
    "CLOSER_LOOK_ROW_WIDTH_RANGE": "closer look: the code prints the street's right-of-way as a range of widths, and the building fits only if the city takes less than the widest; it fits at the narrowest, so whether it fits turns on the width the city engineer sets for this street",
    "CLOSER_LOOK_STREET_THROUGH_LOT": "closer look: a street's centre line runs through the lot near the drawn building, driveway or parking court, so the plan may stand on road land the lot does not own; check the deed and the county road records for the street's right-of-way",
    "CLOSER_LOOK_PARALLEL_UNREAD": "closer look: the building fits only with its four parking stalls lined up along the back of the lot like street parking, and this city's code has not been read for the size of a parallel stall or its aisle, so the parking was drawn to what a car needs and the city's own figures still have to be checked",
    "CARS_ALONG_DRIVE": "a record, not a question: the building stands with its end to the street and the four cars park in line along the drive beside it, like street parking, with a space at the back to turn round in; each car can get in and out without any other car moving",
    "RAISED_WALK_DRIVE": "a record, not a question: the strip between the building and the drive is 3 ft wide, too narrow for steps at each back door, so the doors on that side need one raised concrete walk along the wall, with a landing at each door and its steps down at the end",
    "CARS_AT_DRIVE_END": "a record, not a question: the building stands with its end to the street and the four parking stalls stand side by side at the back end of a wide drive beside it, with room in front of them to turn round; each car can get in and out without any other car moving",
    "TWO_ROW_COURT": "a record, not a question: one long row of parking stalls did not fit, so the stalls stand in two rows facing each other across one driving aisle behind the building, at the city's stall and aisle sizes, and each car can get in and out without any other car moving",
    "PARALLEL_COURT_READ": "a record, not a question: the four parking stalls are lined up along the back of the lot like street parking, sized to the city's parallel stall and aisle, and each car can get in and out without any other car moving",
    "EDGE_SAG_READ": "a record, not a question: the lot's own line bows inside the traced outline, so its yards were measured from the true line and the building was placed on that slightly smaller area",
    "DEDICATION_JOG_READ": "a record, not a question: a short step in the street line was read with the street across it, not as road drawn into the lot, when working out the land given up for the street",
    "CLOSER_LOOK_SPLIT_ZONE": "closer look: the lot lies in more than one zoning district and the building or its parking stands across the line; the city's code has no rule that puts the whole lot in one, and the standards were read from the district that covers most of it",
    "HAPPY_VALLEY_CENTER_PLAN": "Happy Valley center plan: the lot is in the Pleasant Valley or Carver center overlay, where development needs a master plan (or, in Carver under five acres, a showing of the overlay's street, trail and park alignments) that we do not measure — the lot keeps its colour (Steph 2026-11-30), but check the plan's street, trail, park and open-space ground before relying on it",
    "BETHANY_ASC1_PD": "Central Bethany: the lot is in Area of Special Concern 1 of the Bethany Community Plan, where development must follow the conditions of approval of the 1994 Central Bethany Planned Development (Resolution and Order 94-104), which we do not hold — the lot keeps its colour (Steph 2026-10-30), but read those conditions before relying on the plan",
    "GRESHAM_LARGE_LOT": "Gresham large lot subdivision: the lot is in LDR-5 or LDR-7 and at least 8,000 sq ft, so it may be inside a large lot subdivision (GDC 4.0137), whose yards are larger (side 7.5 ft, street side 15 ft, rear 25 ft); no map shows which subdivisions used that option, so the lot is screened on the ordinary yards and keeps its colour (Steph 2026-12-09) -- check the plat",
    "GLADSTONE_MULTIFAMILY_ROOF": "Gladstone 17.44 flat-roof ban: applies if 'multifamily' covers a fourplex (undefined term; read as 5+) -- in C-2, C-3 and MR a quadplex goes through design review, whose standards bar flat roofs on \"new multifamily buildings\"; the code defines multi-household as five or more and the quadplex separately, so the lot keeps its colour (coordinator call 2026-12-18), but if Steph reads \"multifamily\" as any building of more than one home, the pod's flat roof is barred and the lot is red",
    "RALEIGH_HILLS_ASC_U": "Raleigh Hills ASC U: the lot is Area of Special Concern U of the Raleigh Hills - Garden Home Community Plan, where the conditions Washington County set in its 1974 case #74-96C still apply — we do not hold them (they are not online), so the lot stays yellow until they are read (Steph 2026-10-31)",
    "ACTIVE_USE_ILLUSTRATIVE": "South Hillsboro Active Use Street: the lot fronts a street the city's Figure 12.65.930-A draws as an Active Use Street, which holds the building to more design standards (coverage of the street frontage, windows, awnings, entries) — the figure is only illustrative and the final street is set when the area's planned development is approved, so the lot keeps its colour (Steph 2026-11-04), but check the approved plan before relying on it",
    "CENTER_CORE_ILLUSTRATIVE": "South Hillsboro centre core boundary: the lot is in the MU-VTC zone, where a building inside the Town Center or Village Center core must be 3 storeys and outside it 2 — the core boundary is from an illustrative figure in the city's code (Figure 12.65.930-A) and the final boundary is set when the area's planned development is approved, so the lot keeps its colour (Steph 2026-11-04), but check the approved plan before relying on it",
    "CLOSER_LOOK_REVIEW_CONDITIONS": "closer look: the city's review of this building may add conditions or weigh judgement beyond its measured standards — ask the planner before counting on the plan as drawn",
    "CLEAR_OBJECTIVE": "state law voids the judgement test: inside an urban growth boundary the city may apply only clear and objective standards to housing (ORS 197A.400), so this lot is judged on its measured standards alone — the city may refuse at first and an appeal may be needed",
    "CLOSER_LOOK_ROOF_GARDEN": "closer look: the county wants a hipped, gambrel or gabled roof on a building of one or two stories and allows a flat one only as a roof garden or other outdoor space, and this building's flat roof is not shown as one yet -- a design change to confirm with the architect",
    "CLOSER_LOOK_ROOF_CORNICE": "closer look: the code allows a flat roof here only with a cornice or a parapet (12 inches in Tigard and Beaverton; no height set in the county's transit districts or in Villebois) or, in Tigard, a small roof deck, and this building's flat roof shows none of them yet -- a design detail to confirm with the architect",
    "CLOSER_LOOK_HEIGHT_AS_MEASURED": "closer look: the city sets a minimum building height and this building reaches it only on its stated overall height; its walls and roof framing are 18 ft 4 in above the slab, and the city measures from its own ground level to its own top (roof or parapet), so whether it counts as tall enough waits on the slab, roofing and parapet figures -- a design detail to confirm",
    "CLOSER_LOOK_SECOND_APPROACH": "closer look: the city asks one driveway entrance for every two homes, which is two for this building, and the plan draws one shared drive — whether a second entrance fits on the street side, with its width, its distance from the lot line and its spacing, has not been drawn or measured yet",
    "CLOSER_LOOK_RESOURCE": "closer look: part of the lot is a mapped stream, wetland, habitat or flood area where the city allows building only with a permit — a report, replanting or a raised floor to price",
    "FACT_UNOBSERVED": "a fact about the site nothing has measured decides which number applies",
    "FACT_ASSUMED": "a fact about the site was assumed rather than measured",
    "GEOMETRY_UNREADABLE": "the lot's outline could not be read",
    "LINES_BY_RULE": "the lot's odd outline was read by the city's own definition of its back and side lot lines (or, where the code has none, one consistent rule), so it is screened, not held for a person to look at",
    "AREA_ACCESS_STRIP_UNSEEN": "the lot passes a lot-area limit (minimum lot size, homes per acre, coverage or floor area) only by a thin margin, and West Linn leaves out of lot area any strip that carries a neighbour's access across the lot; no map shows such strips, so it is held until someone checks the title",
    "NO_FRONTAGE": "no street frontage was found",
    "STANDARD_NOT_ENCODED": "a standard the zone states is not encoded",
    "USE_NOT_ENCODED": "whether the zone allows a fourplex is not encoded",
    "USE_PROHIBITED": "the zone forbids the use outright",
    "MAPPED_OPEN_SPACE": "open space mapped on Clackamas County's Comprehensive Plan Map 4-06 reaches into the lot, by more than the width of the map's own line — red, whatever would fit beside it: we are not fighting to develop open space (Steph, 2026-11-18)",
    "LOT_OUTLINE_CHANGED": "the county's newest lot map no longer shows this lot as it was measured: the lot is gone, or part of its ground is now in another lot or the street, so it has to be measured again",
    "INSTITUTIONAL_USE": "institutional land — a school, park, hospital, public site, utility, airport, marina, transit hub, railway, public pool or plaza, mall, or cemetery — red and left out of the scan (churches and charities are still screened)",
    "CEMETERY_ON_LOT": "graves are on part of this lot, or may be — a map marks them, or the county's record ties the lot to a cemetery — so it is held yellow until a person finds where they lie",
    "MAY_BE_COMMON_LAND": "the county's tax roll values this lot at $0, and it is not in a newly built block, where a lot simply has not been valued yet — it may be the neighbourhood's common land, or a utility's or railroad's — so it is held yellow until a person looks at who owns it",
    "OUTLINE_OWNER_DISAGREE": "the map draws a school or a park over this lot, but the region's tax records show a private owner paying tax on it — the lot was screened, and is held yellow until a person looks at which of the two is right",
    "OWNER_NOT_PRIVATE": "the region's tax records show a homeowners' association or a public body owns this lot — it may be common land, public land nobody sells, or a public building still in use, and nothing we read settles which, so it is held yellow for a person to look at",
    "INSTITUTION_OWNS_LOT": "the region's tax records show a school, college, hospital, utility or railroad owns this lot, and the county's roll does not show it is an ordinary house or bare lot the owner pays tax on — it may be part of a campus or a working site, so it is held yellow for a person to look at",
    "LOT_IN_INSTITUTION_SITE": "a school, college, hospital or a church with a school owns this lot, and the city's map of land use cases draws it inside the owner's own site — four homes there need a city review unless the lot can be taken out of the site, and nobody has read the approval that says whether it can — so it is held yellow",
    "RETAIL_LAND": "this lot is, or may be, ground a working shop uses — a big store, a shop's car park, a business we could not name, or ground the map draws as shops and nobody has looked at yet — so it is held yellow; a shopping center is red",
    "GROUND_CLEANUP": "a car business, fuel station, dry cleaner or shooting range is, was or may have been on this lot — the ground may be contaminated and need cleaning up, so it is held yellow",
    "SHOP_VALUE_IN_BUSINESS": "a shop or other business works on this lot, and its value is in the building and the business rather than the land, or the county has no figures to say — held yellow",
    "SHOP_BUYOUT": "a working shop stands on this lot, so buying it means buying the shop out — the county puts most of the value in the land, so this changes no color",
    "SHOP_BELOW_HOMES": "a shop works in the apartment building on this lot — the building is mainly homes, and an existing building changes no color",
    "CAR_PARK_IN_USE": "used by the building next door as its car park — an office, a church or homes, not a shop — so buying it means buying their parking; a parking lot counts as vacant land, so this changes no color",
    "BUILDING_IN_USE": "an office, a church or another working building that is not a shop stands on this lot — buying it means buying them out, and an existing building changes no color",
    "ONE_HOME_PARCEL": "this lot was split off to hold one home of a fourplex or cottage group (a middle housing land division), and the code allows no more than one home on such a lot",
    "MIDDLE_PARCEL_UNREAD": "a recent plat made this lot, or is about to split it, and it may be the kind that allows one home a lot — it is held yellow until the plat has been checked",
    "ALLEY_BLOCKED": "the lot must take its cars in from the alley behind, and no car can get through that alley — trees, hedge, lawn or a shed stand in it — so it is red until the alley is opened",
    "ALLEY_SURFACE": "the lot must take its cars in from the alley behind, and on the aerial photos that alley is unpaved, or trees hide it — drive it before buying; this changes no color",
    "BUILDING_ACROSS_UNREAD": "a building on this lot appears to stand over the line to the lot next door — such a lot cannot be cleared or sold alone, so it is held yellow until a person has looked at the photo",
    "READER_NOTE": "a person read this lot's plan and passed it, with something to know before buying; the note says what (this changes no color)",
    "MAP_SHIFT": "the county's map of this block looks shifted, so the lot lines drawn here may not be the real ones. Get a survey before buying (a note; this changes no color)",
    "MAP_SHIFT_UNREAD": "the county's map of this block, or of one near it, looks shifted, so the plan drawn here may stand on a neighbor's ground — it is held yellow until a person has checked it on the photos",
    "PAST_CAR_WORK": "city or state records mention car work, junk, a machine yard or a paint booth here, or a building or machine yard works here now. Test the soil before buying (a note; this changes no color)",
    "RAISED_WALK": "the front doors stand on a narrow side yard, and their steps leave less than 3 ft to walk past — one raised concrete walk along that wall, with a landing at each door, solves it (a note; this changes no color)",
    "ONE_HOME_TWO_LOTS": "one home stands on this lot and the lot next door, with one owner — you would buy both, so the price per home counts both; this changes no color",
    "COUNTY_DRIVE_WIDTH": "the plan's driveway is the 12 ft the county asks of a house, and one county drawing shows 20 ft for a private drive serving four homes — state law holds four homes to the house's standard, so this changes no color",
    "READER_HOLD": "a person read this lot's plan before it went live and found something the screen had missed or could not settle — it is held yellow until that is fixed or answered, or for good where the owner has ruled it yellow",
    "PLAN_NEEDS_UNPROVEN_GROUND": "the map draws this lot larger than the county's own records or tax map show it, and the plan needs that extra ground, which nobody has shown is the lot's — it is held yellow until the deed or the plat settles where the lot ends",
    "NEW_LOT_NO_STREET_LINE": "the plan works here only as four townhouses, each on its own new lot — the city asks each new lot to touch a street for 10 ft, and the way the building stands not all four would — so it is held yellow until a plan is drawn that gives every home its piece of street",
    "NEW_LOT_STREET_LINE_UNREAD": "the plan works here only as four townhouses, each on its own new lot, and whether each new lot would touch the street as the city asks could not be measured — so it is held yellow",
    "FAST_SPLIT_UNAVAILABLE": "the fast split into four for-sale lots isn't available here (in Portland, from January 1, 2027), or the city's code doesn't show that it is, so the homes could be sold as condos but not one by one with their land — so it is held yellow",
    "COUNTY_ROLL_RED": "the county's records or the map rule it out — public land, a school, a mall or shopping center, a tract or common parcel, open space, or a parcel the county values at $0 — red and left out of the scan (churches and charities are still screened)",
    "STREET_LINE_LIMITED_WAY": "one side of the lot faces a freeway, a ramp or a railroad rather than a street it can use — checked both as a street side and as an ordinary side, and held yellow for a person to look at that side",
    "HOUSING_AUTHORITY_LAND": "a housing authority owns the lot — held yellow for a person to decide, not ruled out as other public land is",
    "MINOR_ACCESS_HOMES_UNCOUNTED": "the lot's only street may be one of Gresham's short dead-end streets, which no more than ten homes may use — held yellow until someone counts the homes already on it",
    "POD_CANNOT_FIT": "red by arithmetic: the lot is smaller than the building's footprint, or too narrow for a building 20 ft or wider — no zoning changes that",
    "COURT_WIDTH_UNMEASURED": "the fit was searched without the parking court's width",
    "STREET_RANK_UNKNOWN": "closer look: the lot's parking works off only one of its two streets, and a street has no class on file, so it is not known the street that works is the quieter one the code sends the driveway to",
    "THROUGH_ACCESS_BACK_STREET": "closer look: the lot has a street at each end, and the city sends the driveway to the quieter one, which is the street behind the building (or a street has no class on file); parking entered from the back street was not drawn",
    "STREET_UNCONFIRMED": "one of the lot's streets may only be a private drive, or lies behind a strip of land someone else owns, and the lot's answer rests on it",
    "ROAD_RIGHT_ASSUMED": "note: the only street is a private road over a neighbour's land or across the lot; the right to use it is assumed (Steph 2026-12-05) for the title report to confirm, and its paving is not known",
    "ROAD_ON_PUBLIC_LAND": "the only street, or the one the driveway opens onto, is a private road on land that belongs to a public body, a school or a utility (a park's entrance road, for one), so a right to use it is not assumed: ask the owner, or find a recorded right, before buying",
    "ROAD_OF_ANOTHER_PLAT": "the driveway as drawn opens onto a private road made for the homes beside it, and nothing read shows this lot is one of them; the lot has its own street and may still work with the driveway there",
    "DRIVEWAY_SPACING_BLOCKED": "every street the lot fronts is one where the city keeps a new driveway farther from corners or other driveways than the lot allows, so a new driveway needs the city's (or ODOT's) agreement; worth a call about access",
    "DRIVEWAY_SPACING_UNREAD": "the city keeps new driveways a set distance from corners by street type, and the street types or corners here could not be read to show the driveway clears",
    "STATE_HIGHWAY_DRIVEWAY": "the driveway as drawn opens onto a state highway, where the state keeps a new driveway a long way from the neighbours' driveways and no map shows where those are; worth a call to ODOT about access",
    "LOT_SHORT_BY_AN_INCH": "have it surveyed: on the county map the lot is an inch or less short of the minimum width, depth or street frontage, or short of the minimum area by no more than an inch along its longest side, which is closer than the map can tell",
    "DRIVE_BUSIER_STREET": "closer look: the city sends the driveway to the lot's alley or its quietest street, and the plan as drawn puts it on a busier one; another layout may work",
    "DRIVE_ON_OTHERS_GROUND": "closer look: the driveway as drawn leaves the lot over a neighbour's land, a strip between the lot and the street, or a private road nobody has shown the lot may use; the lot has another street, and another layout may work",
    "PARKING_SETBACK_DOUBT": "fits the neighbour district's quadplex setback but the parking court may also owe the larger single-house setback, a question still open",
    "REAR_COURT_SHORT": "the parking court as drawn stands closer to the line opposite the front than the rear yard the city keeps parking out of",
    "COURT_FRONT_YARD": "the parking court as drawn stands in a front yard (between the building and the street, or nearer a street than the code lets parking stand), and no other spot tried keeps it out",
    "VEHICLE_FAR_FROM_DOORS": "the city wants the driveway or parking brought within a set distance of the front doors (Canby: 50 ft), and as drawn some of the doors may be further than that",
    "CLOSER_LOOK_ALLEY_DRIVEWAY": "closer look: the lot is on an alley the parking may use, and the city keeps a driveway on an alley a set distance from the street corner (Canby: 50 ft), which no map shows",
    "CLOSER_LOOK_PLAN_DENSITY": "closer look: as four townhouses, the homes may sit in an existing planned development whose approved density caps how many townhouses the lot may hold (Wilsonville), and no map shows those plans",
    "COURT_IN_DRIVE_THROAT": "the parking spaces as drawn open off the driveway within the first stretch from the street that the city wants kept clear of parking (Wilsonville: the first 50 feet of the driveway); a layout with the parking court at the driveway's end may still work",
    "ALLEY_COURT_OFF_STRETCH": "the cars would back straight out into the alley, but the parking court as drawn does not stand with its back to the alley, so they would back into a neighbour's yard",
    "SIGHT_CORNER_CURB": "the building clears the corner's clear-vision triangle only if the street's curb stands back from the lot line; check where the curb is",
    "SIGHT_CORNER_UNSETTLED": "the building stands where the city's corner clear-vision triangle might reach, and the city's rule for it is not yet read, so it was taken at its largest",
    "SIGHT_DRIVEWAY": "the building stands inside the clear-vision area the city keeps where the drive meets the street, at least if the curb is at the lot line; the drive's place or the curb's may clear it",
    "SIGHT_DRIVEWAY_UNREAD": "the maps do not show which street the drive comes in from, so the clear-vision area the city keeps at its mouth could not be measured; check that the building stands outside it",
    "SIGHT_CORNER_ALLEY": "the building stands where the city's clear-vision triangle at the corner of a street and an alley may reach; where the alley's paving runs is not mapped, so check it",
    "SIGHT_CORNER_PARKING": "the parking court or the drive as drawn reaches the corner's clear-vision triangle, which the city keeps parked cars or driveways out of; placing them elsewhere may clear it",
    "SIGHT_CORNER_ENGINEER": "the building, or its parking where the city keeps cars out, stands where the corner's clear-vision area might reach; the city engineer sets that area's size case by case, so the lot stays green with this note",
    "SIGHT_DRIVEWAY_ENGINEER": "the building stands where the clear-vision area at the drive's mouth might reach; the city engineer sets that area's size case by case, so the lot stays green with this note",
    "SIGHT_DRIVEWAY_NOTE": "Portland's driveway clear zone may reach the building; a note for the street permit, the colour is unchanged",
    "SIGHT_CURB_RECORDED": "curb placed from the county's recorded road width; confirm on site. With it there, the building stands outside the clear-vision area at the drive's mouth; the colour is unchanged",
    "COURT_GROUND_UNREAD": "the lot's yards could not be read from the lot lines, so it is not known whether the parking court stays out of the front and side yards",
    "PARKING_STRIP_UNCONFIRMED": "fits only without the planted strip the city keeps between parking and the lot lines; whether a townhome project owes that strip is still open",
    "PARKING_STALLS_ASSIGNED": "fits with each of the four parking spaces beside its own townhouse and assigned to it, which Hillsboro lets skip the planted strip and parking islands; a note, the colour is unchanged",
    "PARKING_STRIP_DRAWN": "the parking court and drive as drawn stand clear of the planted strip the city keeps along the neighbours' lines; a note, the colour is unchanged",
    "FIRE_HOSE_START": "the fire hose reaches if measured from the curb, not from 10 ft out from it; where the street's width is not measured, from the curb of the narrowest street a fire truck may use",
    "FIRE_WIDE_ROAD": "the fire hose reaches with the fire engine standing on a wide main road or state highway beside the lot, its centre line more than 50 ft from the lot line; Steph ruled 2026-11-19 that this counts, and the fire chief makes the final call",
    "FIRE_HOSE_VALIDATE": "the fire hose route measures over the code's 150 ft; up to 155 ft is green because the hose is already measured from a cautious starting point (Steph 2026-11-21), but the length needs checking on the site plan",
    "CORNER_READ_AS_BEND": "the lot's street lines are all one street that bends, and the city's code does not say whether that makes a corner lot, so it was screened the stricter way: one front on one street",
    "PDX_MAIN_STREET_MIN_FAR": "Portland's Centers Main Street overlay (the \"m\" on the zoning map) sets a minimum floor area: half the lot's area in the inner neighbourhoods, a quarter in the eastern and western, counted on the part of the lot inside the overlay -- on a lot this big the four homes are too little building, so it is red",
    "PDX_PROTECTED_RESOURCE": "a protected historic building stands on the lot -- a city or National Register landmark, or a contributing building in a historic, conservation or National Register district -- and removing it needs the city's demolition review, a hearing nobody can count on, so it is red",
    "HISTORIC_LISTED": "a landmark on the city's historic list or the National Register stands on the lot, and removing it needs a public hearing that can refuse it, a hearing nobody can count on, so it is red",
    "NO_PUBLIC_SEWER": "the lot has no public sewer: it is outside every sewer district and service area, and its sewer provider has no main within 800 ft, so four homes would need their own septic system, which is red",
    "PIPE_UNDER_BUILDING": "a public pipe or its easement runs where the building would stand, and no other spot on the lot holds the plan: it is yellow until the pipe's owner says whether it can be moved or built by",
    "POWER_LINE_AT_BUILDING": "a high-voltage power line or tower stands on or within 10 ft of where the building would stand, and no other spot on the lot holds the plan: it is yellow until the utility says how far off a building must be",
    "MAIN_LINE_AT_BUILDING": "the power company's map runs a main power line within 9.5 ft of where the building would stand, and no other spot on the lot holds the plan clear of it: it is yellow until someone sees where the wires hang or the utility says",
    "POWER_LINE_APPROVAL": "the driveway or the parking would stand under Bonneville Power's high-voltage line or on its right-of-way, and no other spot on the lot keeps clear of it: Bonneville requires its own approval, so it is yellow until that is given",
    "POWER_OVER_PAVING_NOTED": "the driveway or the parking stands under or within 10 ft of a high-voltage power line, which is allowed (a note; the colour does not move)",
    "RECORDED_EASEMENT_AT_BUILDING": "the city's map of recorded easements shows one where the building would stand, and no other spot on the lot holds the plan: it is yellow until the easement paper is read",
    "RECORDED_EASEMENT_AT_PAVING": "the driveway or the parking would stand on a recorded easement that protects trees or natural ground, or that gives someone else the way across, and no other spot on the lot keeps clear of it: it is yellow until the easement paper is read",
    "RECORDED_EASEMENT_NOTED": "a recorded easement crosses the driveway or the parking, or an upkeep agreement covers the whole lot; paving may cross this kind, but read the paper before the site plan (a note; the colour does not move)",
    "PIPE_MAP_NOT_HELD": "we hold no map of the water, storm or sewer pipes here, so nothing checked the building against them; ask the utility before placing the building (a note; the colour does not move)",
    "DRIVE_IN_SIDE_YARD": "the driveway stands in the side yard, close to the side lot line, and the county's code does not say whether it may; Steph allowed it 2026-12-27, no nearer than the 2 ft the county prints for a driveway and with the parking kept out of that yard, so confirm it with the county at permit (a note; the colour does not move)",
    "DOORS_AT_STREET_END": "front doors: the building's doors would face only the end of a dead-end street, which Hillsboro does not count as street frontage, so it is yellow; a lot like this would probably take several of our buildings, so this one-building plan is not the final word",
    "STREET_UNBUILT_STRIP": "a strip of public street land with no street built on it runs along another side of the lot and counts as a second street, so it is yellow; a lot like this would probably take several of our buildings, so this one-building plan is not the final word",
    "STREET_MISSED_COUNTED": "another side of the lot also lies on a street or an alley that the lot map does not show: a street that runs along it or ends at it, a jog in the lot's own street, a strip as narrow as an alley, or a public footpath or a private lane for two or more homes where the code counts one as a street; the plan works without counting it and not with it, so it is yellow until someone checks that side",
    "PUBLIC_FOOTPATH_BESIDE_THE_LOT": "a public footpath runs along one side of the lot: the plan keeps a street's yards on that side and no car comes in off it — a note, the lot keeps its colour",
    "DRIVE_ONTO_GRAVEL_STREET": "gravel street: the driveway opens onto a street the city's own records call gravel, though it may have been paved since, so look at the street before buying — a note, the lot keeps its colour",
    "TOWNHOUSE_DOOR_OFF_STREET": "the lot works only as four townhouses, and as drawn at least one home's front door does not have the street in front of it, which this zone asks of every townhouse",
    "FRONTAGE_90_UNSETTLED": "the city's 90 ft street-width rule may stop four homes here: the city has not settled what counts as the site",
    "STREET_NOT_MAINTAINED": "the city's own map says no city, county or state keeps up the only street this lot fronts, and Portland does not allow a fourplex on such a street — a state law may overrule that, so it is yellow, but expect the permit desk to say no",
    "STREET_UNDER_20": "fire truck: the only street it can come by is under the 20 ft it needs, seen on two photos or more, and the homes have no sprinklers, so it is red until the street is widened",
    "STREET_WIDTH_NOT_PROVEN": "fire truck: no record gives a width for the street it comes by, and the photos do not show the 20 ft it needs all the way, so it is yellow until the street is measured",
    "STREET_UPKEEP_UNREAD": "Portland allows a fourplex only on a lot that fronts a street the city, a county or the state keeps up, and the city's map does not say who keeps this one up — ask the city before buying",
    "STREET_NOT_ON_PAVING_RECORD": "the drive opens onto a mapped street, or the front doors face one, that the city's own record of its paved streets does not show beside the lot, or calls impassable: it may never have been built, so it is yellow until someone looks",
    "SEWER_STREET_MAIN": "the lot is outside every sewer district and service area, but another provider's public sewer main (usually a city's) runs in its street: hooking up needs that provider's agreement or annexation into it, so it is yellow until that is asked",
    "FOUNDATION_STEPS_CAP": "foundation: a door needs more than six steps on every method -- on the ground under the drawn building, every foundation method open to the lot puts a door's floor more than 51.5 in above the ground, so it is red",
    "ENTRANCE_GRADE": "main entrance: Portland's code puts the main entrance within 4 ft of grade, the average ground at the outer corners of the street-facing wall; on the floor the foundation stands the building at, the entrance is more than 4 ft above it, by more than ground heights can be wrong, and neither a flag lot, a 20 percent slope from the street nor the flood area exempts the lot, so it is red",
    "ENTRANCE_GRADE_HELD": "main entrance: the entrance stands more than 4 ft above the average ground at the corners of the street-facing wall, but only by an inch or two, or the lot may be exempt (a flag lot, a 20 percent slope from the street, or the flood area) and that is not read, so it is yellow until checked",
    "FOUNDATION_NEAR_CAP": "foundation: on every method a door is just over the six-step cap, by 2 in or less; ground heights are good to an inch or two, so it is yellow until the ground at that door is surveyed",
    "FOUNDATION_CLASS_UNREAD": "foundation: the lot's soil class is not read; the shallow foundation clears the six-step cap but the raised one does not, and soft or swelling ground would leave only the raised one on piles, so it is yellow until the soil is read",
    "FOUNDATION_UNMEASURED": "foundation: the ground under the drawn building could not be read from the elevation models, so the six-step cap was not checked and it is yellow",
    "FOUNDATION_STAIR_TIGHT": "foundation: the precast steps at a door land on the parking, the drive, past the lot line or in a yard by half a foot or less, the same allowance the building's own fit has; Steph ruled a miss of about an inch is not a failure, so the survey decides it (a note; the colour does not move)",
    "FOUNDATION_LOWER_FLOOR": "foundation: the building works here with its floor set lower into the slope -- the ground is dug about 5 ft out all round, a low wall holds back the uphill side, and doors facing it have a landing and steps up; the note gives the dig, the wall, the doors, the drain and the cost, all our own estimates, with a permit assumed (a note; the colour does not move)",
    "FOUNDATION_LOWER_WALL_UNREAD": "foundation: the building works here only with its floor set lower into the slope behind a low wall, and this place's rule on walls in a yard is not in the code we hold, so it is yellow until that is read",
    "FOUNDATION_LOWER_WALL_PIPE": "foundation: the building works here only with its floor set lower into the slope, and the low wall that needs would be dug too close to a public pipe or tower, so it is yellow until the pipe's owner says how near a wall may stand",
    "FOUNDATION_CAP_CLOSE": "foundation: the best method clears the six-step cap, but a door is within 2 in of it (a note; the colour does not move)",
    "DRIVE_CROSS_SLOPE": "drive: the ground falls across the drive more steeply than the city lets the drive fall along it; the city caps only the fall along it, so a retaining wall or a cut beside the drive is a cost, not a failure (a note; the colour does not move)",
    "FOUNDATION_PILES": "foundation: soft or swelling ground, so the building needs screw piles, which stand the doors about 25 in higher; piles are a foundation cost, not a failure, so the steps and the six-step cap are judged as on ordinary ground (a note; the colour does not move)",
    "FOUNDATION_PILES_UNREAD": "foundation: the lot's soil class is not read, so the ground may need screw piles, which stand the doors about 25 in higher; the steps and the six-step cap are judged as on ordinary ground (a note; the colour does not move)",
    "FOUNDATION_EXPOSED_CUT": "foundation: Gladstone lets no more than 12 in of foundation show above grade on the uphill side; the slab as the screen draws it shows more, so it is set that much into the slope, leaving a bank under 4 ft, which counts as ordinary regrading (a note; the colour does not move)",
    "FOUNDATION_EXPOSED_HELD": "foundation: Gladstone lets no more than 12 in of foundation show above grade on the uphill side; meeting that here needs the building cut 4 ft or more into the slope, which the screen does not draw, so it is yellow until a foundation design shows it",
    "FOUNDATION_STAIR_ROOM": "foundation: no room for the steps -- the precast steps at a door land on the parking court's stalls, on the drive lane or past the lot line, even with the building stood again to leave them room, so it is red (the flag names the door, so the lot can come back if the parking, the steps or the front doors change)",
    "FOUNDATION_STAIR_SHARED": "foundation: the building fits only on its half-foot allowance and the precast steps land on the parking only on theirs, so the plan would use both allowances on the same strip of ground: held yellow until it is settled whether both may be used at once",
    "FOUNDATION_STAIR_MOVED": "foundation: the building was stood again to leave the steps room and reads a different colour there than where it was first placed: where it reads better it is held yellow rather than turned green, and where it reads worse the new colour stands, and where it reads the same yellow for a different reason that reason is the new placement's",
    "SEWER_UNMEASURED": "whether public sewer serves the lot is not mapped for this place, so it was not checked",
    "HISTORIC_DEMOLITION_DELAY": "Fairview may delay a demolition up to 4 months: the lot is on the state's historic survey, and Fairview's board may only postpone (120 days at most), not refuse, so the building is not protected (a note; the colour does not move)",
    "HISTORIC_LISTING_UNSETTLED": "the lot appears on a city's, county's or the state's historic list, and whether that protects a building here is not settled: the state may only have surveyed it, the city's list or code is not all held, it may be an object rather than a building, or the address only nearly fixes the lot. It stays yellow until that is read",
    "PDX_HISTORIC_REVIEW": "the lot is in one of Portland's historic districts (or a conservation district inside the Central City), where any new building needs the city's historic resource review, decided on whether it fits the district -- a judgement nobody can count on, so it is red",
    "PDX_DESIGN_REVIEW": "the lot is in Portland's Central City in a zone (RX, EX or CX) where four homes must pass the city's design review, decided on its design guidelines rather than measured standards -- a judgement nobody can count on, so it is red",
    "PDX_MAIN_STREET_TRANSIT": "closer look: Portland's main street overlay (the \"m\") bars townhouses on their own lots within 100 ft of a transit street, and we do not hold the city's map of which streets those are",
    "PDX_MAIN_STREET_VEHICLE_AREA": "closer look: Portland's main street overlay (the \"m\") limits how much of a transit street's frontage the driveway and parking may take, this plan takes more than that on one street (or was not drawn), and we do not hold the map of which streets are transit streets",
    "PDX_MAIN_STREET_SETBACK": "closer look: Portland's main street overlay (the \"m\") wants most of the building's street face close to the street, and the plan as drawn stands too far back (or was not drawn); the building may be movable forward",
    "PDX_MAIN_STREET_ACTIVE_USE": "Portland's main street overlay (the \"m\") will require part of the ground floor on a transit street to be a shop, office or similar use from January 1, 2029; homes are exempt until then, so a permit before that day is fine. From that day it is a closer look, and we do not hold the map of which streets are transit streets",
    "PDX_COMMUNITY_DESIGN_STANDARDS": "closer look: the lot is in one of Portland's conservation districts, where a new building can skip the historic review by meeting the city's written design standards -- but those also fix where the building sits (lined up with the neighbours' houses, no more than 25 ft back) and where the car comes in, which we have not measured",
    "PDX_DESIGN_STANDARDS": "Portland's design overlay (the \"d\") applies here, and four homes can meet its written design standards instead of a design review; the design details are for the architect",
    "PDX_DESIGN_CORNER": "Portland's design overlay asks a corner building in a neighborhood or town center for a lobby or shop entrance at the corner, which four homes do not have; Steph ruled that a fail, and it may reach this lot (a center's edge, the overlay or the street setback is not settled), so it is held for a look",
    "PDX_HOLLYWOOD_FOURPLEX": "Hollywood bans single-dwelling development here; the pod is treated as a fourplex under middle-housing rules -- confirm with the city",
    "PDX_NW_ACTIVE_USE_2029": "in Northwest Portland the parking may sit behind the building only because homes are excused from the 12 ft ground-floor rule until January 1, 2029; a permit after that day loses the excuse",
    "CURVE_ON_THE_LINE": "the street's curve measured within a degree of the angle the city's corner rule turns on, closer than the map can be trusted, so it was read as one street that bends, not a corner",
    "THROUGH_FRONT_GUESSED": "the lot has a street on two opposite sides and the city leaves which one is the front to its planner, so it was screened with both streets as fronts -- the usual reading, but the planner could pick one",
    # The county copy's own reasons (flats.ingest.normalize gates and the
    # assign stage): why a lot on the map was never screened.
    "JURISDICTION_NOT_ENCODED": "the city this lot is in has no encoded rules",
    "JURISDICTION_OFF": "the city this lot is in is switched off",
    "OUTSIDE_UGB": "outside the urban growth boundary",
    "NO_ZONE": "no zoning polygon covers this lot",
    "ZONE_NOT_ENCODED": "a new zone code, under evaluation: nobody has ruled on it yet, so this lot is neither green nor red",
    "ZONE_POCKET": "the zone code on the map is another jurisdiction's zoning inside this one's line",
    "ZONE_UNENCODABLE": "the zone was read; it asks a measurement the screen cannot take",
    "ZONE_TO_READ": "the zone was seen on the map; its chapter is not encoded yet (use table unread, or use permitted and dimensions unread)",
    "ZONE_REFERENCE_MISSING": "the zone points at a zone the rules do not hold",
    "ZONE_REFERENCE_CYCLE": "the zone's references loop",
    "RULE_AMBIGUOUS": "two readings of a rule this rests on disagree",
    "NOT_MEASURED": "the county map's measurement never reached this lot",
    "quadfit:sliver_area": "the county map's measurement skipped it: under 1,000 sq ft",
    "quadfit:too_narrow_20ft": "the county map's measurement skipped it: under 20 ft wide",
    "quadfit:zone_quadplex_not_allowed": "the county map's measurement skipped it: its rules say the zone does not allow a fourplex",
    "quadfit:zone_not_in_rules": "the county map's measurement skipped it: the zone is not in its rules",
    "quadfit:no_zone_assigned": "the county map's measurement skipped it: no zone was assigned",
    "quadfit:outside_ugb": "the county map's measurement skipped it: outside the growth boundary",
    "quadfit:jurisdiction_unmapped": "the county map's measurement skipped it: the city is not mapped",
    "quadfit:jurisdiction_ineligible_no_rules": "the county map's measurement skipped it: the city has no rules there",
    "quadfit:condo_stack": "the county map's measurement skipped it: a condo stack",
    "quadfit:not_a_taxlot": "the county map's measurement skipped it: not a taxlot",
    "quadfit:unknown": "the county map's measurement did not reach it and no step claims it",
    "quadfit:pocket_zone_disagrees": "the county map's measurement read this pocket lot under another zone than the lot table did, so it was set aside",
}

#: The badge class each colour wears.
_BADGE = {"green": "badge-green", "yellow": "badge-yellow", "unknown": "badge-gray", "red": "badge-red"}

#: Lots per page of the list. Fifty rows is one screen with the filters
#: still in view; the counts above the table are what say how many there are.
_LOTS_PAGE = 50

#: Pixels across the lot outline drawn on the lot page.
_OUTLINE_PX = 260


#: What each screening warning asks a person to do. A warning never moves
#: the colour (``flats.score.screen.Screening.warnings``); it is the check a
#: buyer runs before an offer. Only Cornelius states the sun-shading rule
#: (``solar_shade_limit``, pinned in flats/tests/test_washington_cornelius.py).
_WARNING_WORDS = {
    "solar_shade": (
        "Cornelius's sun-shading rule (CMC 18.160, solar balance point) is not "
        "checked here. It caps how high the roof may stand by the shadow it "
        "casts on the lot to the north. Confirm the building's shadow on the "
        "lot to the north before an offer."
    ),
}


#: The elevation model a slope was read off, said plainly.
_SLOPE_MAP_WORDS = {
    "dem_1m": "1 m lidar map",
    "dem_1m_state": "State of Oregon 1 m lidar map, flown 2014",
    "dem_10m": "coarse 10 m elevation map",
}


def _slope_words(slope: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The slope a run measured for one plan, banded by Steph's ruling of
    2026-10-04 (``flats/config/slope.yaml``) for the lot page."""
    if not slope:
        return None
    from flats.fit.slope import load_rules as slope_rules

    ruling = slope_rules()
    grade = slope.get("grade_pct")
    source = slope.get("grade_source") or ""
    return {
        "grade_pct": grade,
        "grade_band": None if grade is None else ruling.band(float(grade), source),
        "grade_map": _SLOPE_MAP_WORDS.get(source, source.replace("_", " ")),
        "green_max": ruling.grade_green_max_pct,
        "red_over": ruling.grade_red_over_pct,
        "steep_over": ruling.steep_over_pct,
        "steep_sqft": slope.get("steep_sqft"),
        "steep_map": _SLOPE_MAP_WORDS.get(
            slope.get("steep_source") or "", (slope.get("steep_source") or "").replace("_", " ")
        ),
        "steep_blocks": bool(slope.get("steep_blocks")),
        "steep_unconfirmed": bool(slope.get("steep_unconfirmed")),
    }


#: What a reason says on a GREEN lot where its ordinary words speak of a hold
#: (fg6 leftovers, 2026-12-12): the unsigned view can carry a reason the
#: signed colour cleared -- 93 run-144 greens carried FOUNDATION_STAIR_MOVED,
#: whose words say "held yellow" -- and a green lot never reads as held.
_GREEN_REASON_WORDS = {
    "FOUNDATION_STAIR_MOVED": "foundation: the building was stood again to leave the steps room, and the colour shown is the one it reads where it now stands; the first spot's reading is not carried over to it",
}


def _said_reason(code: str, colour: str | None = None) -> str:
    if colour == "green" and code in _GREEN_REASON_WORDS:
        return _GREEN_REASON_WORDS[code]
    if code in _REASON_WORDS:
        return _REASON_WORDS[code]
    if code.startswith("quadfit:"):
        return f"the county map's measurement skipped it: {code[8:].replace('_', ' ')}"
    return code.replace("_", " ").lower()


def _check_words(check: str) -> str:
    """A check name in words: its own, the reason of the same name, else its
    lowercase spaced name."""
    return _CHECK_WORDS.get(check) or _REASON_WORDS.get(check) or check.replace("_", " ").lower()


#: The same checks in a word or two, for the lots list ("misses lot size, the fit").
_CHECK_SHORT = {
    "fit_ft": "the fit", "fit_across_ft": "the fit across", "use": "homes allowed by the zone", "steep_ground": "steep ground",
    "site_grade_pct": "slope under the building", "street_climb_pct": "climb to the parking", "mapped_open_space": "mapped open space",
    "min_lot_area_sqft": "lot size", "min_frontage_ft": "street frontage", "min_lot_width_ft": "lot width",
    "min_average_lot_width_ft": "average lot width", "min_lot_depth_ft": "lot depth", "max_lot_depth_ratio": "lot depth to width",
    "home_lot_area_sqft": "size of each home's lot", "home_lot_frontage_ft": "frontage of each home's lot",
    "home_lot_width_ft": "width of each home's lot", "coverage_pct": "building coverage", "impervious_pct": "paving and roof",
    "landscaped_pct": "landscaping", "open_space_pct": "open space", "open_space_sqft": "open space", "open_space_shape": "open space width",
    "private_open_space_shape": "patio width", "far": "floor area", "min_far": "minimum floor area", "height_ft": "height",
    "stories": "storeys", "min_height_ft": "minimum height", "min_stories": "minimum storeys", "min_ground_story_ft": "ground storey height",
    "roof_pitch": "pitched roof", "mass_footprint": "footprint under one roof", "max_units": "homes allowed", "min_units": "minimum homes",
    "density_du_per_acre": "density", "min_density_du_per_acre": "minimum density", "parking_stalls": "parking spaces",
    "parking_cap": "parking limit", "parking_court": "parking court", "parking_lot_street": "street owed through the parking",
    "covered_parking": "covered parking", "court_turns": "turning into the parking",
    "front_setback_max_ft": "distance from the front street", "side_setback_max_ft": "distance from the side line",
    "street_side_setback_max_ft": "distance from the side street", "fire_access_ft": "fire hose reach",
    "townhouse_offset": "stepped front wall", "front_porch_sqft": "front porch size", "front_porch_gap_ft": "front porch",
    "front_porch_depth_ft": "front porch depth", "wall_opening_gap_ft": "doors too near a lot line",
    "driveway_frontage_share": "driveway width", "parking_frontage_share": "parking along the street",
    "parking_frontage_width": "parking along the street", "front_yard_vehicle_share": "paving in the front yard",
    "side_street_yard_vehicle_share": "paving in the side-street yard", "drive_street_setback": "driveway across the street setback",
    "building_frontage_share": "building along the street", "building_frontage_other_share": "building along the other street",
    "institutional_share": "institutional land", "roll_red": "ruled out by the county's records or the map",
    "fire_street_ft": "fire truck's street under 20 ft", "alley_open": "blocked alley", "one_home_parcel": "one home allowed on this lot", "outside_ugb": "outside the urban growth boundary", "jurisdiction_off": "city switched off",
    "pod_footprint_area": "lot smaller than the building", "pod_width": "lot narrower than the building",
    "pdx_min_far": "minimum floor area", "pdx_protected_resource": "protected historic building", "historic_listed": "historic landmark",
    "entrance_grade": "entrance too high above the ground", "foundation_steps_cap": "more than six steps at a door",
    "foundation_stair_room": "no room for the steps", "public_sewer_service": "no public sewer",
    "pdx_historic_review": "historic review", "pdx_design_review": "design review", "pdx_active_use": "shop on the ground floor",
    "pdx_design_corner": "shop or lobby at the corner", "DRIVE_NO_STREET": "no way in for the cars", "DRIVE_STRIP": "planted strip",
    "DRIVEWAY_LOT_LINE": "driveway too near a neighbour", "PDX_PLAN_VEHICLE_AREA": "parking between building and street",
    "DRIVEWAY_NEAR_INTERSECTION_100FT": "driveway near a corner",
}


def _key_words(key: str) -> str:
    """A compound flag key with its machine-style parts said as words."""
    return " · ".join(_check_words(part) for part in key.split(flag_plan.SEP) if part)


def _city_label(jurisdiction: str) -> str:
    layer = _layers().get(jurisdiction)
    if layer is not None:
        return layer.label
    if jurisdiction.startswith("juris_city:"):
        # A lot in a city the rules do not hold: the loader keeps the county
        # map's city name behind this prefix (scripts/flats_load_bridge.py).
        return f"{jurisdiction[len('juris_city:'):].replace('_', ' ').title()} (no rules encoded)"
    return jurisdiction


def _lot_href(county: str, tlid: str) -> str:
    return f"/flats/lots/{county}/{quote(tlid, safe='')}"


#: Runs the Lots pages will show. A candidate is a refresh loaded beside the
#: copy in use and not yet promoted: reachable by ``?run=``, never the default.
_SHOWN_RUN_STATUSES = ("complete", "candidate")


async def _runs(session: DBSession) -> list[FlatsRun]:
    """Completed and candidate runs, newest first. The list and the lot page
    read one run; another is reachable by ``?run=`` so two can be compared."""
    stmt = (
        select(FlatsRun)
        .where(FlatsRun.status.in_(_SHOWN_RUN_STATUSES))
        .order_by(FlatsRun.id.desc())
    )
    return list((await session.execute(stmt)).scalars())


def _default_run(runs: list[FlatsRun]) -> FlatsRun | None:
    """The newest complete run; a candidate is never shown unasked."""
    return next((r for r in runs if r.status == "complete"), None)


def _chosen_run(runs: list[FlatsRun], run: int | None) -> FlatsRun | None:
    if run:
        return next((r for r in runs if r.id == run), None)
    return _default_run(runs)


async def _refresh(session: DBSession) -> dict[str, Any]:
    """The county-copy banner: warnings computed from rows, and the footer."""
    found = await refresh_notices(session)
    return {
        "level": found.level,
        "notices": [
            {"level": n.level, "code": n.code, "text": n.text, "details": n.details} for n in found.notices
        ],
        "footer": found.footer,
        # The refresh page's table: what the newest check found, source by source.
        "sources": found.sources,
        "checked_on": found.checked_on,
    }


def _colour_of(checks: dict[str, Any]) -> str:
    """The lot's colour: the colour rule's where the run wrote one, else the
    older signed colour (a run screened before the rule, or a row the screen
    never wrote)."""
    return checks.get("colour") or checks.get("if_signed") or "unknown"


def _units(check: str) -> str:
    if check == "steep_ground":
        # The fit's own numbers: the depth found on the flat ground, and needed.
        return " ft"
    if check.endswith("_sqft"):
        return " sq ft"
    if check.endswith("_ft"):
        return " ft"
    if check.endswith("_pct") or check.endswith("_share"):
        return "%"
    return ""


def _why(colour: str, ruled: bool, binds: list[dict[str, Any]], flags: list[dict[str, Any]], head: Any) -> str | None:
    """What holds this design at its colour, short enough for the lots list
    (FOLLOWUPS 49(g)): on a RED, every standard it misses, worst first (by
    the share of the limit it misses by); on a YELLOW, the open question
    that holds it there, most severe first. ``head`` -- the tightest failing
    check, what is nearly solved -- is not why a lot is red: a lot missing
    its coverage by a hair and its ground by half the lot read "coverage"
    (run 65: 807 Portland lots red on slope). Before the colour rule, the
    head is all a row has."""
    if not ruled:
        return (_CHECK_SHORT.get(str(head)) or str(head).replace("_", " ").lower()) if head else None
    if colour == "red" and binds:
        def share(b: dict[str, Any]) -> float:
            try:
                return abs(float(b["shortfall"])) / max(abs(float(b["threshold"])), 1e-9)
            except (KeyError, TypeError, ValueError):
                return 0.0

        names = list(dict.fromkeys(
            b.get("ruled_out") or _CHECK_SHORT.get(b["check"]) or b["check"].replace("_", " ").lower()
            for b in sorted(binds, key=share, reverse=True)
        ))
        if any(b.get("ruled_out") for b in binds):
            return "ruled out: " + ", ".join(names)
        return "misses " + ", ".join(names)
    if colour == "yellow":
        held = [f for f in flags if f["counts"]]
        if held:
            names = list(dict.fromkeys(re.sub(r"^(?:fact|measure) ", "", f["code"].replace("-", " ").lower()) for f in held))
            return "open: " + ", ".join(names[:2]) + (f" (+{len(names) - 2})" if len(names) > 2 else "")
    return None


#: The pod's two forms, as the lot page names them (Steph 2026-10-15).
_FORM_NAMES = {"apartment": "apartment (1 lot)", "townhomes": "townhomes (4 lots)"}
#: What the Lots filter offers, in the order it offers them.
_FORM_CHOICES = ("both", "townhomes", "apartment", "neither")

#: What stands on the lot (FOLLOWUPS 125): a label and a filter, never a
#: colour (ruling 2026-10-14-existing-buildings-stay-green).
#: "Vacant" is what later records confirm; the two others are what they do not
#: (FOLLOWUPS 550, ruling 2026-12-27-vacant-means-no-economic-value).
_OCCUPANCY_CHOICES = (*vacant_check.STATUSES, *(k for k in OCCUPANCY_LABELS if k != "vacant"))
_OCCUPANCY_CHOICE_WORDS = {**OCCUPANCY_SHORT, **vacant_check.STATUS_SHORT}


def _occupancy_lots(choice: str) -> Any:
    """The ids of the lots one choice of the "what stands there" filter keeps."""
    label = "vacant" if choice in vacant_check.STATUSES else choice
    stmt = select(FlatsLotOccupancy.lot_id).where(FlatsLotOccupancy.label == label)
    if choice not in vacant_check.STATUSES:
        return stmt
    # A vacant lot nobody checked yet is not confirmed either. One with new homes
    # built or going up is not vacant, whatever the check said (FOLLOWUPS 635).
    stmt = stmt.outerjoin(FlatsLotVacant, FlatsLotVacant.lot_id == FlatsLotOccupancy.lot_id)
    status = func.coalesce(FlatsLotVacant.status, "vacant_unconfirmed")
    taken = FlatsLotOccupancy.lot_id.in_(
        select(FlatsLotNewHomes.lot_id).where(FlatsLotNewHomes.stage.in_(new_homes.TAKES_THE_LAND))
    )
    if choice == "not_vacant":
        return stmt.where((status == choice) | taken)
    return stmt.where(status == choice, ~taken)


def _new_home_lots(choice: str, snapshot_id: int) -> Any:
    """The ids of the lots whose permits one choice of the new-homes filter asks about."""
    stmt = select(FlatsLotNewHomes.lot_id).where(FlatsLotNewHomes.snapshot_id == snapshot_id)
    if choice == "not_started":
        return stmt.where(FlatsLotNewHomes.stage.in_(new_homes.TAKES_THE_LAND))
    return stmt


def _new_homes(row: FlatsLotNewHomes | None) -> dict[str, Any] | None:
    """What the city's permits show on the lot, in words (FOLLOWUPS 635); ``None``
    where we found no permit. A note, never a colour."""
    if row is None:
        return None
    return {
        **new_homes.note(row.stage, row.kind, row.parts),
        "homes": row.homes,
        "on": row.stage_on.isoformat(),
        "source": row.source or "",
        "as_of": row.as_of.isoformat(),
        "never_a_colour": True,
    }


def _vacancy(row: FlatsLotVacant | None, built: FlatsLotNewHomes | None = None) -> dict[str, Any]:
    """The second look at a lot the building map calls vacant, in words. ``built``:
    what the permits show there, newer than the look."""
    status = row.status if row is not None else "vacant_unconfirmed"
    reason = row.reason if row is not None else "not_checked"
    if built is not None and new_homes.takes_the_land(built.stage):
        status, reason = "not_vacant", "permit" if built.kind != "other" else "permit_other"
    return {
        "status": status,
        "short": vacant_check.STATUS_SHORT.get(status, status),
        "words": vacant_check.STATUS_WORDS.get(status, status),
        "reason": reason,
        "reason_words": vacant_check.REASON_WORDS.get(reason, reason),
        "parking": bool(row and row.parking),
        "next_door": bool(row and row.next_door),
        "checked_on": row.checked_on.isoformat() if row is not None and row.checked_on else None,
        "source": row.source if row is not None else None,
    }


def _nearby_sales(row: FlatsLotVacant | None) -> dict[str, Any] | None:
    """What land sales near a vacant lot say it is worth, beside the county's
    value; ``None`` for a lot that was not priced that way."""
    if row is None or row.near_amount is None:
        return None
    return {
        "amount": float(row.near_amount),
        "low": float(row.near_low) if row.near_low is not None else None,
        "high": float(row.near_high) if row.near_high is not None else None,
        "count": row.near_count,
        "miles": float(row.near_miles) if row.near_miles is not None else None,
        "as_of": row.near_as_of or "",
        "agrees": row.agrees,
    }


async def _lot_occupancy(session: DBSession, lot_id: int) -> dict[str, Any] | None:
    """The lot's occupancy row in words, or None when it was not measured."""
    row = await session.get(FlatsLotOccupancy, lot_id)
    if row is None:
        return None

    def num(value: Any) -> float | None:
        return None if value is None else float(value)

    coverage = num(row.coverage)
    vacancy = (
        _vacancy(await session.get(FlatsLotVacant, lot_id), await session.get(FlatsLotNewHomes, lot_id))
        if row.label == "vacant"
        else None
    )
    # A lot newer records show is built on, or being built on, is never called
    # vacant (FOLLOWUPS 620): the second look's answer stands for the map's.
    label = "not_vacant" if vacancy and vacancy["status"] == "not_vacant" else row.label
    return {
        "label": label,
        "short": vacancy["short"] if vacancy else OCCUPANCY_SHORT.get(row.label, row.label),
        "words": vacancy["words"] if vacancy else OCCUPANCY_WORDS.get(row.label, row.label),
        "disagreement": row.disagreement,
        "disagreement_words": OCCUPANCY_DISAGREEMENT_WORDS.get(row.disagreement or "", row.disagreement),
        "building_count": row.building_count,
        "main_count": row.main_count,
        "footprint_sqft": num(row.footprint_sqft),
        "largest_sqft": num(row.largest_sqft),
        "coverage_pct": None if coverage is None else round(coverage * 100, 1),
        "building_value": num(row.building_value),
        "total_value": num(row.total_value),
        "year_built": row.year_built,
        "roll_building_sqft": num(row.roll_building_sqft),
        "source": row.source,
        "vacancy": vacancy,
        "never_a_colour": True,
    }


#: Church land (FOLLOWUPS 293): how the place of worship was found, in words.
_CHURCH_HOW_WORDS = {
    "share": "places of worship cover half the lot or more",
    "point": "a place of worship is mapped on the lot",
    "outline": "a place of worship's building stands on the lot",
}


async def _church_read(session: DBSession, snapshot_id: int | None) -> bool:
    """Whether church land was loaded for the snapshot at all: with no reading
    a lot is never called church land, and nothing is put on hold."""
    if snapshot_id is None:
        return False
    row = await session.execute(
        select(FlatsLotChurch.lot_id).where(FlatsLotChurch.snapshot_id == snapshot_id).limit(1)
    )
    return row.first() is not None


async def _lot_church(session: DBSession, lot_id: int) -> dict[str, Any] | None:
    """The lot's church-land tag in words, or None. A tag, never a colour:
    churches are not institutional land (Steph 2026-10-06)."""
    row = await session.get(FlatsLotChurch, lot_id)
    if row is None:
        return None
    return {
        "how": row.how,
        "how_words": _CHURCH_HOW_WORDS.get(row.how, row.how),
        "share_pct": None if row.share is None else round(float(row.share) * 100, 1),
        "name": row.name or "",
        "religion": row.religion or "",
        "source": row.source or "",
        "never_a_colour": True,
    }


async def _owners_read(session: DBSession, snapshot_id: int | None) -> bool:
    """Whether owner types were loaded for the snapshot at all."""
    if snapshot_id is None:
        return False
    row = await session.execute(select(FlatsLotOwner.lot_id).where(FlatsLotOwner.snapshot_id == snapshot_id).limit(1))
    return row.first() is not None


async def _lot_owner_words(session: DBSession, lot_id: int) -> str:
    """The type of owner the county's records name, in words; empty where they do
    not say. A type, never a name, and never a colour (FOLLOWUPS 620)."""
    row = await session.get(FlatsLotOwner, lot_id)
    return "" if row is None else owner_types.load_rules().words.get(row.kind, "")


def _lot_hold(
    area_sqft: Any, occupancy: Mapping[str, Any] | None, church: Mapping[str, Any] | None, *, church_read: bool
) -> dict[str, Any] | None:
    """The on-hold marker (FOLLOWUPS 293): an acre or more with a large current
    use and no church on it waits for a multi-building plan. A marker, never a
    colour; with no church reading nothing is on hold."""
    if not church_read:
        return None
    label = (occupancy or {}).get("label")
    if not scan_sleep.on_hold(area_sqft, label, church is not None):
        return None
    return {"words": scan_sleep.HOLD_WORDS, "why": scan_sleep.HOLD_WHY, "never_a_colour": True}


def _hold_lots(snapshot_id: int) -> Any:
    """Lot ids on hold in a snapshot whose church land was read (the same rule
    as :func:`flats.ingest.sleep.on_hold`). The lot's size is read off
    ``flats.lot_prices``, the loader's copy of it for every lot: the lot rows
    themselves are 5 GB (FOLLOWUPS 594)."""
    return (
        select(FlatsLotOccupancy.lot_id)
        .join(FlatsLotPrice, FlatsLotPrice.lot_id == FlatsLotOccupancy.lot_id)
        .where(
            FlatsLotOccupancy.snapshot_id == snapshot_id,
            FlatsLotPrice.area_sqft >= scan_sleep.HOLD_SQFT,
            FlatsLotOccupancy.label == scan_sleep.HOLD_LABEL,
            FlatsLotOccupancy.lot_id.not_in(
                select(FlatsLotChurch.lot_id).where(FlatsLotChurch.snapshot_id == snapshot_id)
            ),
        )
    )


async def _tag_rows(
    session: DBSession, rows: list[dict[str, Any]], snapshot_id: int, *, church_read: bool
) -> None:
    """Mark the Lots page's rows with church land, the on-hold marker and new homes."""
    ids = [row["id"] for row in rows]
    built = {
        row.lot_id: row
        for row in (await session.execute(select(FlatsLotNewHomes).where(FlatsLotNewHomes.lot_id.in_(ids)))).scalars()
    } if ids else {}
    church_ids: set[int] = set()
    hold_ids: set[int] = set()
    if ids and church_read:
        church_ids = set(
            (await session.execute(select(FlatsLotChurch.lot_id).where(FlatsLotChurch.lot_id.in_(ids)))).scalars()
        )
        hold_ids = set((await session.execute(_hold_lots(snapshot_id).where(FlatsLotOccupancy.lot_id.in_(ids)))).scalars())
    for row in rows:
        row["church"] = row["id"] in church_ids
        row["on_hold"] = row["id"] in hold_ids
        row["new_homes"] = _new_homes(built.get(row["id"]))
        if row["vacancy"] and row["new_homes"] and new_homes.takes_the_land(row["new_homes"]["stage"]):
            row["vacancy"] = None  # the new-homes tag says it


async def _lot_soil(session: DBSession, lot_id: int) -> dict[str, Any] | None:
    """What the USDA soil survey says lies under the lot (FOLLOWUPS 196): every
    map unit largest first, the dominant and worst-rated one, or None when the
    lot was not measured. A note, never a colour."""
    rows = list((await session.execute(select(FlatsLotSoil).where(FlatsLotSoil.lot_id == lot_id))).scalars())
    if not rows:
        return None
    mukeys = sorted({r.mukey for r in rows if r.mukey})

    def plain(obj: Any) -> dict[str, Any]:
        return {
            c.key: (float(v) if isinstance(v, Decimal) else v)
            for c in obj.__table__.columns
            for v in (getattr(obj, c.key),)
        }

    units: dict[str, dict[str, Any]] = {}
    components: dict[str, list[dict[str, Any]]] = {}
    if mukeys:
        for unit in (await session.execute(select(FlatsSoilMapUnit).where(FlatsSoilMapUnit.mukey.in_(mukeys)))).scalars():
            units[unit.mukey] = plain(unit)
        for comp in (
            await session.execute(select(FlatsSoilComponent).where(FlatsSoilComponent.mukey.in_(mukeys)))
        ).scalars():
            components.setdefault(comp.mukey, []).append(plain(comp))
    source = "; ".join(sorted({u["source"] for u in units.values() if u.get("source")})) or None
    return describe_soil(
        [{"mukey": r.mukey, "area_sqft": float(r.area_sqft), "share": float(r.share)} for r in rows],
        units,
        components,
        source=source,
    )


def _form_fails(name: str, form: Mapping[str, Any]) -> str:
    """Why one form does not work, in a sentence: what it misses where it is
    red, what is still open where it is yellow."""
    if form.get("unfinished"):
        return f"the {name} form was not put through the last checks"
    if isinstance(form.get("door_homes"), int) and not isinstance(form.get("door_homes"), bool):
        # Each townhouse's own front door must face the street (FOLLOWUPS 519).
        return door_words(int(form["door_homes"]))
    if form.get("lot_lines") is not None:
        # Each new lot must touch the street (FOLLOWUPS 615).
        return line_words(form["lot_lines"])
    colour = str(form.get("colour") or "unknown")
    binds, flags = _bind_rows(form), _flag_rows(form)
    if colour == "red" and binds:
        words = list(dict.fromkeys(b["words"] for b in binds))
        return f"the {name} form fails because " + "; ".join(words)
    if colour == "yellow":
        why = _why(colour, True, binds, flags, None)
        return f"the {name} form is a closer look" + (f" ({why})" if why else "")
    return f"the {name} form is {colour}"


def _forms_words(forms: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Which of the pod's two forms works on this lot, in plain words -- one
    apartment building on the one lot, or four townhouses on four unit lots
    (Steph 2026-10-15: "I need to know which of the two works on every lot
    (or if both/neither)"). A form works when it comes out GREEN. None for a
    run screened before both forms were, or a design with one form."""
    if not forms or forms.get("works_as") not in _FORM_CHOICES:
        return None
    works = str(forms["works_as"])
    if works == "both":
        text = f"Works as: {_FORM_NAMES['townhomes']} and {_FORM_NAMES['apartment']}"
    elif works in _FORM_NAMES:
        other = "apartment" if works == "townhomes" else "townhomes"
        text = f"Works as: {works} only -- {_form_fails(other, forms.get(other) or {})}"
    else:
        text = "Works as: neither -- " + "; ".join(
            _form_fails(name, forms.get(name) or {}) for name in ("apartment", "townhomes")
        )
    return {
        "works_as": works,
        "text": text,
        "kept": forms.get("kept"),
        "apartment": str((forms.get("apartment") or {}).get("colour") or "unknown"),
        "townhomes": str((forms.get("townhomes") or {}).get("colour") or "unknown"),
    }


@lru_cache(maxsize=1)
def _ruling_words() -> dict[str, str]:
    """Each ruling id's one-line answer, for a reason's citation."""
    from flats import rulings

    try:
        return {e.id: e.ruling for e in rulings.load()}
    except Exception:  # noqa: BLE001 -- a bad register must not take the page down
        return {}


def _cite_view(cite: Any) -> dict[str, Any] | None:
    """What one reason rests on, as the lot page and the lot report show it
    (Steph 2026-12-05: "traceability to its reasoning"): each held code
    passage with a link to its lines in the code library, each ruling id with
    its answer, and the measurement or design note. None for a row written
    before reasons carried citations, and for a stored key with no lot to
    re-read it against (:func:`_cite_resolver` does that)."""
    if not isinstance(cite, Mapping) or not cite:
        return None
    known = _known_documents()
    words = _ruling_words()
    code = []
    for ref in cite.get("code") or ():
        ref = str(ref)
        document = ref.partition("#L")[0]
        span = _span(ref)
        held = document in known
        code.append(
            {
                "ref": ref,
                "section": next(iter(claimed_sections(ref)), "") or (
                    section_at(_document_lines(document), span[0]) if held and span else ""
                ),
                "link": (f"/flats/code/{quote(document)}" + (f"#L{span[0]}" if span else "")) if held else None,
            }
        )
    return {
        "code": code,
        "ruling": [{"id": str(r), "ruling": words.get(str(r), "")} for r in cite.get("ruling") or ()],
        "measure": str(cite.get("measure") or ""),
        "design": str(cite.get("design") or ""),
    }


#: A stored reason (a bind or flag dict) to what it rests on, as shown.
CiteOf = Callable[[Mapping[str, Any]], "dict[str, Any] | None"]


def _cite_resolver(lot: FlatsLot, run: FlatsRun | None) -> CiteOf:
    """Each stored reason's citation, re-read from today's config for this
    lot's zone (2026-12-05: a row stores only each cite's key,
    :attr:`flats.score.cites.Cite.key`, to keep VM 114's pool small).

    The key is the run's own citation: today's text whose key matches is
    exactly what the run cited; one that does not is marked, naming the run
    whose ``code_version``/``rules_version`` resolve the stored key."""
    held: dict[str, Any] = {}

    def rules() -> Any:
        if "rules" not in held:
            held["rules"] = None
            if lot.zone:
                layer_id = _pocket_of(lot.facts or {}) or lot.jurisdiction
                area = float(lot.area_sqft) if lot.area_sqft is not None else None
                try:
                    held["rules"] = _ruleset().resolve(layer_id, lot.zone, lot={"lot_sqft": area} if area else None)
                except Exception:  # noqa: BLE001 -- a zone today's rules lack still shows its reasons
                    held["rules"] = None
        return held["rules"]

    def view(item: Mapping[str, Any]) -> dict[str, Any] | None:
        stored = item.get("cite")
        if not stored or not isinstance(stored, str):
            return _cite_view(stored)
        try:
            # The screen's own name for the place (a per-place config is
            # keyed by it); the lot row holds the layer id.
            where = (lot.facts or {}).get("quadfit_jurisdiction") or lot.jurisdiction
            today = reason_cites.resolve(item, rules(), jurisdiction=str(where))
        except Exception:  # noqa: BLE001 -- an unreadable reason shows no citation, never breaks the page
            return None
        out = _cite_view(today.as_json()) or {"code": [], "ruling": [], "measure": "", "design": ""}
        out["key"] = stored
        out["same_as_run"] = today.key == stored
        out["note"] = None
        if not out["same_as_run"]:
            # Both keys stay in the JSON report; the page says it in words (FOLLOWUPS 571).
            out["note"] = "this reference has been updated since the lot was last screened"
        return out

    return view


#: The rulings behind each thing the records or the map can say a lot is
#: (``words`` in flats/config/roll_red.yaml). The stored citation is one for all
#: of them and names the tract and condominium rulings (FOLLOWUPS 571).
_INSTITUTIONAL_RULING = "2026-10-06-institutional-land-red"
_TRACT_RULING = "2026-10-09-tracts-and-zero-value-red"
_RULED_OUT_BY: dict[str, tuple[str, ...]] = {
    "a neighbourhood's common area": (_TRACT_RULING,),
    "a power substation": (_INSTITUTIONAL_RULING,),
    "a public water tank": (_INSTITUTIONAL_RULING, "2026-12-24-public-building-in-use-red"),
    "a school": (_INSTITUTIONAL_RULING, "2026-10-06-church-school-is-school"),
    "a school, preschool or day care": ("2026-12-27-preschool-and-day-care-is-a-school", _INSTITUTIONAL_RULING),
    "a mall or shopping center": (_INSTITUTIONAL_RULING,),
    "a public body's building or ground, in use": ("2026-12-24-public-building-in-use-red", _INSTITUTIONAL_RULING),
    "public land": (_INSTITUTIONAL_RULING,),
    "a tract or common parcel the county values at $0": (_TRACT_RULING,),
    "a condominium's shared (common-element) ground, owned by the unit owners": ("2026-11-18-condo-common-ground-red",),
    "recreation or open space the county values at $0": (_TRACT_RULING,),
    "a parcel the county values at $0 with no street address": (_TRACT_RULING,),
}


def _ruled_out_cite(cite: dict[str, Any], what: str, source: Any) -> dict[str, Any]:
    """The citation of a lot the records or the map rule out, saying what was
    read for this lot and which ruling answers it. A note with no words of ours
    keeps the stored citation."""
    said = flats_plain.rolled_measure(source)
    if not said:
        return cite
    out = {**cite, "measure": said}
    if ids := _RULED_OUT_BY.get(what):
        words = _ruling_words()
        out["ruling"] = [{"id": r, "ruling": words.get(r, "")} for r in ids]
    return out


def _bind_rows(checks: Mapping[str, Any], cite_of: CiteOf | None = None) -> list[dict[str, Any]]:
    """The standards this design misses, each with the way round it the code
    offers -- logged, never counted on (Steph 2026-10-02: no variances)."""
    out = []
    for b in checks.get("binds") or []:
        check = str(b.get("check") or "")
        relief = b.get("relief")
        what, source = flats_plain.ruled_out(b.get("source")) if check == "roll_red" else ("", b.get("source") or "")
        cite = cite_of(b) if cite_of else _cite_view(b.get("cite"))
        if check == "roll_red" and cite:
            cite = _ruled_out_cite(cite, what, b.get("source"))
        out.append(
            {
                "check": check,
                "words": f"the lot is {what}" if what else _check_words(check),
                "ruled_out": what,
                "observed": b.get("observed"),
                "threshold": b.get("threshold"),
                "shortfall": b.get("shortfall"),
                "units": _units(check),
                "source": source,
                "relief": relief.replace("_", " ").replace("+", " and ") if relief else None,
                "relief_tier": b.get("relief_tier"),
                "cite": cite,
            }
        )
    return out


#: What a flag says on every lot it stands on, where the register's text argues
#: from one city's code: it was read on lots of all the others (FOLLOWUPS 581).
_ANY_PLACE_WORDS: dict[str, str] = {
    "MEASURE-WALL-OPENINGS": "The building code allows no door or window in a wall within 3 ft of a side or rear lot line, and the building's long walls have both; no fitting building was drawn here, so how far its walls would stand from those lines is not measured",
    "NEIGHBOUR-DRIVEWAY-GAP": "The code here asks a gap between this lot's new driveway and a driveway on the lot next door. The neighbours' driveways are not mapped, so the gap is not checked: look on site. A note; the colour does not move",
    # A lane measured on an aerial photo says its own width (flats_lot_words).
    "FIRE-NARROW-STREET": "Narrow street: the fire truck reaches the lot only along a street too narrow for a 20 ft fire road (26 ft in Canby): its paving is recorded, or measured on an aerial photo, as narrower than that, or its right-of-way cannot hold the road and its curbs (under 22 ft; under 28 ft in Canby) and its paving is not measured, or it is a lane the lot map draws no street strip for and nobody has measured its paving. Fire review often refuses such a street",
    "FRONT-YARD-AVERAGING": "The code here may set this lot's front yard by the front yards of the homes beside it. Those are not measured, so the front yard asked may be deeper than the one screened. A note; the colour does not move",
}


def _flag_words(code: str, kind: Any) -> str:
    """What one kind of flag asks, right for the place it is shown in."""
    if code in _ANY_PLACE_WORDS:
        return _ANY_PLACE_WORDS[code]
    return kind.description if kind is not None else code.replace("-", " ").lower()


def _key_beyond(code: str, key: str, tlid: str = "") -> str:
    """What a flag's key says that its lot page does not already: not the lot,
    the place, the building or, for a site fact, the fact its words just named."""
    if code.startswith("FACT-"):
        return ""
    own = " ".join(tlid.split()).lower()
    parts = [
        p for p in (part.strip() for part in key.split(flag_plan.SEP))
        if p and "@" not in p and "/" not in p and " ".join(p.split()).lower() != own
    ]
    return " · ".join(p if re.fullmatch(r"[A-Z0-9.()/-]+", p) else _check_words(p) for p in parts)


def _flag_rows(
    checks: Mapping[str, Any], cite_of: CiteOf | None = None, tlid: str = ""
) -> list[dict[str, Any]]:
    """The open questions on this design, most severe first, each marked
    with whether it is big enough to hold the colour at yellow under the
    colour rule in force."""
    try:
        reg = flag_plan.registry()
        line: int | None = flag_plan.colour_rules().yellow_at_severity
    except Exception:  # noqa: BLE001 -- a bad rule file must not take the page down
        reg, line = None, None
    out = []
    for f in checks.get("flags") or []:
        code = str(f.get("code") or "")
        try:
            kind = reg[code] if reg is not None else None
        except KeyError:
            kind = None
        severity = f.get("severity")
        if severity is None and kind is not None:
            severity = kind.severity
        what = _flag_words(code, kind)
        if code == "RESOURCE-PERMIT":
            what = _resource_words(what, str(f.get("key") or ""))
        if code in (*_WINDOWS_FLAGS, _WINDOWS_NEAR, *_WAIVER_FLAGS) and f.get("source"):
            # Which wall, how far short and what fixes it (FOLLOWUPS 187); which
            # design rule and what asking takes (FOLLOWUPS 557). A rule's
            # own passage, in brackets at the end, is shown below them.
            said = str(f["source"]).rpartition(" (flats/")[0] or str(f["source"])
            what = said[:1].upper() + said[1:]
        if code == _SIDE_DRIVE_FLAG and f.get("source"):
            # How far off the line this lot's driveway stands (FOLLOWUPS 351).
            said = str(f["source"]).partition(" -- ")[0]
            what = said[:1].upper() + said[1:]
        cite = cite_of(f) if cite_of else _cite_view(f.get("cite"))
        if code == _READER_HOLD_FLAG and f.get("source"):
            # What the person found on this lot (FOLLOWUPS 571).
            what = f"A person read this lot's plan and held it: {flats_plain.held_because(f['source'])}"
            if cite:
                cite = {**cite, "measure": cite["measure"].partition(", named with its reason")[0]}
        if code == _READER_NOTE_FLAG and f.get("source"):
            what = f"A person read this lot's plan and passed it: {flats_plain.held_because(f['source'])}"
        if code in (
            _UNPROVEN_GROUND_FLAG, _NEW_LOT_FLAG, *_PRIVATE_ROAD_FLAGS, *_STREET_UPKEEP_FLAGS, *_ACROSS_FLAGS, *_NOTE_FLAGS,
            _STREET_WIDTH_FLAG, _FAST_SPLIT_FLAG,
        ) and f.get("source"):
            said = _CITES_LAST.sub("", str(f["source"]))  # the cite has its own line under the words
            what = said[:1].upper() + said[1:]
        if code == _OUTLINE_CHANGED_FLAG and f.get("source"):
            what = f"{what}. Here: {f['source']}"
        out.append(
            {
                "code": code,
                "what": what,
                "key": _key_words(str(f.get("key") or "")),
                "beyond": _key_beyond(code, str(f.get("key") or ""), tlid),
                "severity": severity,
                "counts": line is not None and severity is not None and severity >= line,
                "bounds": f.get("bounds"),
                "source": f.get("source") or "",
                "cite": cite,
            }
        )
    out.sort(key=lambda r: (-(r["severity"] or 0), r["code"]))
    return out


def _resource_words(what: str, key: str) -> str:
    """A permit-area flag names the area it is about (FOLLOWUPS 42): the last
    part of its key is quadfit's overlay key."""
    area = RESOURCE_PERMITS.get(key.split(flag_plan.SEP)[-1])
    if area is None:
        return what
    return f"{what}. Here: {area.words} ({area.cite})"


async def _flag_history(session: DBSession, county: str, tlid: str) -> list[dict[str, Any]]:
    """Every flag this lot has carried, newest first: which run opened it,
    which run cleared it and why (the flag plan keeps cleared flags so their
    history shows which checks rarely block)."""
    try:
        reg = flag_plan.registry()
    except Exception:  # noqa: BLE001 -- a bad rule file must not take the page down
        reg = None
    out = []
    for row in await flag_history.lot_history(session, county, tlid):
        kind = reg.types.get(row.code) if reg is not None else None
        out.append(
            {
                "id": row.id,
                "code": row.code,
                "what": _flag_words(row.code, kind),
                "key": _key_words(row.key),
                "beyond": _key_beyond(row.code, row.key, tlid),
                "design": row.design_key,
                "open": row.status == "open",
                "severity": row.severity,
                "opened_run": row.opened_run_id,
                "last_seen_run": row.last_seen_run_id,
                "cleared_run": row.cleared_run_id,
                "note": row.resolution_note or "",
            }
        )
    return out


def _colour_today(checks: dict[str, Any]) -> str | None:
    """The colour this design takes under the colour rule in force now, where
    that differs from the colour the run wrote; None where it does not (or
    the row predates the rule). A number changed in colour.yaml recolours a
    lot without a re-screen, and the page says so before the next run does."""
    if not checks.get("colour"):
        return None
    try:
        now = flag_plan.colour(
            [flag_plan.Bind.from_json(b) for b in checks.get("binds") or []],
            [flag_plan.Flag.from_json(f) for f in checks.get("flags") or []],
        ).value
    except Exception:  # noqa: BLE001 -- a kind the registry no longer holds
        return None
    return now if now != checks["colour"] else None


async def _ruled_run(session: DBSession, run_id: int) -> bool:
    """Whether the run was screened under the colour rule. Every screened
    row of such a run carries the colour, so 200 of its rows (off the
    run_id index) settle it."""
    sample = (
        select(FlatsLotResult.checks.has_key("colour").label("ruled"))
        .where(FlatsLotResult.run_id == run_id)
        .limit(200)
        .subquery()
    )
    return bool((await session.execute(select(func.bool_or(sample.c.ruled)))).scalar())


def _colour_column() -> Any:
    """The colour as SQL: the rule's, else the older signed one -- the same
    expression the index carries (migration 0140), so the per-lot best colour
    stays an index-only read."""
    checks = FlatsLotResult.checks
    return func.coalesce(checks["colour"].astext, checks["if_signed"].astext)


def _rank(column: Any) -> Any:
    """0..3 for the four colours in ``_COLOURS`` order, 4 for anything else.

    The simple ``CASE column WHEN ...`` form reads the column once; the
    searched form read the colour out of ``checks`` once per colour."""
    return case({c: i for i, c in enumerate(_COLOURS)}, value=column, else_=len(_COLOURS))


def _best(
    run_id: int,
    design: str | None,
    lot_ids: Sequence[int] | None = None,
    *,
    stored: bool = False,
    conditions: Sequence[Any] = (),
) -> Any:
    """One row per lot: the lowest verdict rank and the lowest colour rank
    across the run's designs (or the one design asked for). ``lot_ids`` limits
    it to a page's lots, so the aggregate does not run over the whole run.
    ``conditions`` are filters on the stored table, applied inside (``stored``
    only): outside the subquery they would be a cross join."""
    if stored and design is None:
        best = FlatsLotBest
        stmt = select(
            best.lot_id.label("lot_id"),
            best.jurisdiction.label("jurisdiction"),
            best.zone.label("zone"),
            best.tlid.label("tlid"),
            best.site_address.label("site_address"),
            best.best_verdict.label("verdict"),
            best.best_colour.label("colour"),
        ).where(best.run_id == run_id, *conditions)
        if lot_ids is not None:
            stmt = stmt.where(best.lot_id.in_(lot_ids))
        return stmt.subquery("best")
    result = FlatsLotResult
    colour = _colour_column()
    stmt = select(
        result.lot_id.label("lot_id"),
        func.min(_rank(result.tier)).label("verdict"),
        func.min(_rank(colour)).label("colour"),
    ).where(result.run_id == run_id)
    if design:
        stmt = stmt.where(result.design_key == design)
    if lot_ids is not None:
        stmt = stmt.where(result.lot_id.in_(lot_ids))
    return stmt.group_by(result.lot_id).subquery("best")


def _display_colour(best: Any) -> Any:
    """A person's open tree mark overrides GREEN only in the display layer."""
    marked = (
        select(FlatsLotMark.id)
        .where(
            FlatsLotMark.lot_id == best.c.lot_id,
            FlatsLotMark.kind == "trees",
            FlatsLotMark.cleared_at.is_(None),
        )
        .exists()
    )
    return case(
        (and_(best.c.colour == _COLOURS.index("green"), marked), _COLOURS.index("yellow")),
        else_=best.c.colour,
    )


async def _tree_mark_rows(
    session: DBSession, lot_ids: Sequence[int], *, open_only: bool
) -> dict[int, list[dict[str, Any]]]:
    if not lot_ids:
        return {}
    creator = aliased(User)
    clearer = aliased(User)
    stmt = (
        select(FlatsLotMark, creator.name, clearer.name)
        .outerjoin(creator, creator.id == FlatsLotMark.created_by)
        .outerjoin(clearer, clearer.id == FlatsLotMark.cleared_by)
        .where(FlatsLotMark.lot_id.in_(lot_ids), FlatsLotMark.kind == "trees")
        .order_by(FlatsLotMark.created_at.desc(), FlatsLotMark.id.desc())
    )
    if open_only:
        stmt = stmt.where(FlatsLotMark.cleared_at.is_(None))
    marks: dict[int, list[dict[str, Any]]] = {}
    for row, creator_name, clearer_name in (
        await session.execute(stmt)
    ).all():
        created_at = row.created_at or datetime.now(timezone.utc)
        created_utc = (
            created_at.replace(tzinfo=timezone.utc)
            if created_at.tzinfo is None
            else created_at.astimezone(timezone.utc)
        )
        cleared_utc = None
        if row.cleared_at is not None:
            cleared_utc = (
                row.cleared_at.replace(tzinfo=timezone.utc)
                if row.cleared_at.tzinfo is None
                else row.cleared_at.astimezone(timezone.utc)
            )
        marks.setdefault(row.lot_id, []).append(
            {
                "id": row.id,
                "kind": row.kind,
                "note": row.note,
                "who": (creator_name or "").strip() or "Teammate",
                "created_at": created_utc,
                "created_date": created_utc.date().isoformat(),
                "created_display": created_utc.strftime("%Y-%m-%d %H:%M UTC"),
                "open": row.cleared_at is None,
                "cleared_by": ((clearer_name or "").strip() or "Teammate") if row.cleared_by else "",
                "cleared_at": cleared_utc,
                "cleared_display": cleared_utc.strftime("%Y-%m-%d %H:%M UTC") if cleared_utc else "",
                "clear_note": row.clear_note or "",
            }
        )
    return marks


def _apply_tree_mark(card: dict[str, Any], mark: dict[str, Any] | None) -> None:
    """Apply a tree mark to GREEN display colours, leaving run data untouched."""
    if mark is None:
        return
    reason = (
        "Marked as having trees that may need a tree permit: "
        f"{mark['note']} ({mark['who']}, {mark['created_date']})"
    )
    card["trees_mark"] = mark
    changes_colour = card["colour"] == "green" or any(
        result["colour"] == "green" for result in card["results"]
    )
    if changes_colour:
        card["mark_reason"] = reason
    for result in card["results"]:
        if changes_colour and result["colour"] == "green":
            result["colour"] = "yellow"
            words = _RULE_COLOUR_WORDS if result["ruled"] else _COLOUR_WORDS
            result["colour_words"] = words["yellow"]
            result["badge"] = _BADGE["yellow"]
            result["colour_reasons"] = [*result["colour_reasons"], reason]
    if changes_colour:
        card["colour"] = "yellow"
        card["colour_words"] = (
            _RULE_COLOUR_WORDS if any(r.get("ruled") for r in card["results"]) else _COLOUR_WORDS
        )["yellow"]
        card["badge"] = _BADGE["yellow"]


def _flag_lots(run: FlatsRun, design: str | None, any_of: Sequence[Mapping[str, str]], *, unless: str | None = None) -> Any:
    """The lots of a run with a result that carries one of ``any_of`` flags (a
    ``code``, with a ``by`` where that matters too), on any design or the one
    asked for. ``unless`` leaves out a result carrying one of them by that
    reason. Off ``flats.lot_flags`` where the run was filled for these codes
    (FOLLOWUPS 594), else out of the results' JSON: the same answer, slow on a
    whole run."""
    codes = {flag["code"] for flag in any_of}
    if codes <= set(run.lot_flag_codes or ()):
        flag = FlatsLotFlag
        stmt = select(flag.lot_id).where(
            flag.run_id == run.id,
            or_(*(and_(flag.code == f["code"], *([flag.reason == f["by"]] if "by" in f else [])) for f in any_of)),
        )
        if unless is not None:
            other = aliased(FlatsLotFlag)
            stmt = stmt.where(
                ~select(other.lot_id)
                .where(
                    other.run_id == run.id, other.lot_id == flag.lot_id, other.design_key == flag.design_key,
                    other.code.in_(sorted(codes)), other.reason == unless,
                )
                .exists()
            )
        return stmt.where(flag.design_key == design) if design else stmt
    result = FlatsLotResult
    if codes == {flats_lot_flags.TIGHT}:
        carries = result.checks["fit"]["tight"].astext == "true"
    else:
        carries = or_(*(result.checks["flags"].contains([dict(f)]) for f in any_of))
    stmt = select(result.lot_id).where(result.run_id == run.id, carries)
    if unless is not None:
        for f in any_of:
            stmt = stmt.where(~result.checks["flags"].contains([{**f, "by": unless}]))
    return stmt.where(result.design_key == design) if design else stmt


def _works_as(run_id: int, design: str | None, form: str, *, stored: bool = False) -> Any:
    """The lots of a run on which the pod works as ``form`` (one of
    ``_FORM_CHOICES``), across its designs or the one asked for: a form
    works on the lot where any design comes out GREEN in it. Only rows the
    screen recorded both forms on are read -- a run screened before both
    were, or a lot nothing measured, matches no choice.

    ``stored`` reads ``flats.lot_works_as`` (worked out at load, FOLLOWUPS 121);
    otherwise the results' ``checks`` JSON is grouped, which is the same answer
    but slow on a whole run -- the fallback for a run not yet backfilled."""
    if stored:
        table = FlatsLotWorksAs
        apartment = func.bool_or(table.apartment_green)
        townhomes = func.bool_or(table.townhomes_green)
        stmt = select(table.lot_id).where(table.run_id == run_id)
        if design:
            stmt = stmt.where(table.design_key == design)
        return stmt.group_by(table.lot_id).having(_works_as_want(form, apartment, townhomes))
    result = FlatsLotResult
    forms = result.checks["forms"]
    apartment = func.bool_or(forms["apartment"]["colour"].astext == "green")
    townhomes = func.bool_or(forms["townhomes"]["colour"].astext == "green")
    stmt = select(result.lot_id).where(result.run_id == run_id, result.checks.has_key("forms"))
    if design:
        stmt = stmt.where(result.design_key == design)
    return stmt.group_by(result.lot_id).having(_works_as_want(form, apartment, townhomes))


def _works_as_want(form: str, apartment: Any, townhomes: Any) -> Any:
    return {
        "both": and_(apartment, townhomes),
        "apartment": and_(apartment, not_(townhomes)),
        "townhomes": and_(not_(apartment), townhomes),
        "neither": and_(not_(apartment), not_(townhomes)),
    }[form]


def _no_nul(value: str) -> str:
    """The text without NUL bytes, which Postgres cannot store or compare."""
    return value.replace("\x00", "")


def _lot_conditions(jurisdiction: str, zone: str, q: str, *, lot: Any = FlatsLot) -> list[Any]:
    jurisdiction, zone, q = _no_nul(jurisdiction), _no_nul(zone), _no_nul(q)
    conditions: list[Any] = []
    if jurisdiction:
        conditions.append(lot.jurisdiction == jurisdiction)
    if zone:
        conditions.append(lot.zone == zone)
    if q.strip():
        like = f"%{q.strip()}%"
        conditions.append(or_(lot.tlid.ilike(like), lot.site_address.ilike(like)))
    return conditions


#: The Lots page's own limits for one request: memory so the per-lot best
#: aggregate hashes instead of spilling a gigabyte to disk, and a clock so a
#: bad filter answers "too slow" instead of hanging the site (2026-10-10).
_LOTS_WORK_MEM = "128MB"
_LOTS_TIMEOUT_MS = 25_000


async def _lots_limits(session: DBSession) -> None:
    """Apply the Lots page limits to this request's transaction only."""
    await session.execute(text(f"SET LOCAL work_mem = '{_LOTS_WORK_MEM}'"))
    await session.execute(text(f"SET LOCAL statement_timeout = {_LOTS_TIMEOUT_MS}"))
    # The per-lot best colour groups ~590,000 lots a run, and the planner's
    # sample guesses ~176,000. At 128MB it then picks one hash aggregate that
    # spills to disk (17 s on run 101, 2026-10-31) over the parallel sort
    # (under 5 s). Sorting is never much worse here, so hashing is off.
    await session.execute(text("SET LOCAL enable_hashagg = off"))
    # Compiling these queries takes longer than it saves: 0.65 s of each (FOLLOWUPS 626).
    await session.execute(text("SET LOCAL jit = off"))


def _timed_out(exc: DBAPIError) -> bool:
    """Whether the database stopped the query for running past the clock."""
    orig = exc.orig
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code == "57014" or "statement timeout" in str(orig)


async def _lot_counts(
    session: DBSession,
    run_id: int,
    design: str | None,
    conditions: list[Any],
    price: Mapping[str, Any] | None = None,
    *,
    stored: bool = False,
    conditions_on_best: bool = False,
) -> dict[str, dict[str, int]]:
    """How many lots wear each verdict and each signed colour under the filter."""
    best = _best(run_id, design, stored=stored, conditions=conditions if conditions_on_best else ())
    colour = _display_colour(best)
    stmt = select(best.c.verdict, colour, func.count()).select_from(best)
    if conditions and not conditions_on_best:
        stmt = stmt.join(FlatsLot, FlatsLot.id == best.c.lot_id).where(*conditions)
    if price is not None and price.get("ceiling") is not None:
        homes = flats_price.homes_column(price["cfg"], best.c.colour)
        amount = flats_price.amount_column()
        stmt = _join_prices(stmt, best, price).where(
            flats_price.within(flats_price.per_home_column(homes, amount), homes, price["ceiling"], amount)
        )
    stmt = stmt.group_by(best.c.verdict, colour)
    return _as_counts((await session.execute(stmt)).all())


def _join_prices(stmt: Any, best: Any, price: Mapping[str, Any]) -> Any:
    """Outer-join what the price columns read. The price table holds every county copy;
    naming the run's (``snapshot_id``) keeps the other copy's half out of the join."""
    own = FlatsLotPrice.lot_id == best.c.lot_id
    if price.get("snapshot_id") is not None:
        own = and_(own, FlatsLotPrice.snapshot_id == price["snapshot_id"])
    return (
        stmt.outerjoin(FlatsLotPrice, own)
        .outerjoin(FlatsLotVacant, FlatsLotVacant.lot_id == best.c.lot_id)
        .outerjoin(FlatsLotHomes, FlatsLotHomes.lot_id == best.c.lot_id)
    )


def _sold_low_lots(run_id: int, design: str | None, price: Mapping[str, Any], *, stored: bool) -> Any:
    """The ids of the lots shown at over the page's usual ceiling per home that sold
    at or under it in the last two years (:func:`app.services.flats_price.sold_within`)."""
    best = _best(run_id, design, stored=stored)
    homes = flats_price.homes_column(price["cfg"], best.c.colour)
    per_home = flats_price.per_home_column(homes, flats_price.amount_column())
    return _join_prices(select(best.c.lot_id).select_from(best), best, price).where(
        flats_price.sold_within(per_home, homes, price["cfg"].default_per_home_max, f"{date.today():%Y-%m}")
    )


async def _priced_list(
    session: DBSession,
    run_id: int,
    conditions: list[Any],
    colour: str,
    page: int,
    price: Mapping[str, Any],
    cheapest_first: bool,
) -> tuple[dict[str, dict[str, int]], list[int]]:
    """:func:`_lot_counts` and the page's lots in order, off the stored best colours, in
    one query: the price of every lot is worked out once, not once for the counts and
    again for the page (FOLLOWUPS 626). For a list with a price ceiling: 1.6 s against
    2.9 s. With no ceiling the counts read no price and the two queries are quicker."""
    best = _best(run_id, None, stored=True, conditions=conditions)
    homes = flats_price.homes_column(price["cfg"], best.c.colour)
    amount = flats_price.amount_column()
    per_home = flats_price.per_home_column(homes, amount)
    order_by = [per_home.label("first")] if cheapest_first else [best.c.jurisdiction.label("first"), best.c.tlid]
    stmt = _join_prices(
        select(best.c.lot_id, best.c.verdict, _display_colour(best).label("colour"), *order_by).select_from(best),
        best, price,
    )
    if price.get("ceiling") is not None:
        stmt = stmt.where(flats_price.within(per_home, homes, price["ceiling"], amount))
    priced = stmt.cte("priced").prefix_with("MATERIALIZED", dialect="postgresql")
    order = [priced.c.first.asc().nulls_last(), priced.c.lot_id] if cheapest_first else [priced.c.first, priced.c.tlid]
    listed = select(priced.c.lot_id, func.row_number().over(order_by=order).label("place"))
    if colour in _COLOURS:
        listed = listed.where(priced.c.colour == _COLOURS.index(colour))
    on_page = listed.order_by(*order).offset((page - 1) * _LOTS_PAGE).limit(_LOTS_PAGE).subquery("on_page")
    counted = select(
        priced.c.verdict, priced.c.colour, func.count().label("n"), literal(None, BigInteger).label("lot_id")
    ).group_by(priced.c.verdict, priced.c.colour)
    rows = (
        await session.execute(
            counted.union_all(select(literal(None, Integer), literal(None, Integer), on_page.c.place, on_page.c.lot_id))
        )
    ).all()
    ids = [row.lot_id for row in sorted((row for row in rows if row.lot_id is not None), key=lambda row: row.n)]
    return _as_counts([(row.verdict, row.colour, row.n) for row in rows if row.lot_id is None]), ids


def _as_counts(rows: Sequence[Any]) -> dict[str, dict[str, int]]:
    verdicts = {c: 0 for c in _COLOURS}
    colours = {c: 0 for c in _COLOURS}
    for verdict, colour, n in rows:
        if 0 <= verdict < len(_COLOURS):
            verdicts[_COLOURS[verdict]] += n
        if 0 <= colour < len(_COLOURS):
            colours[_COLOURS[colour]] += n
    return {"verdict": verdicts, "if_signed": colours, "lots": sum(colours.values())}


def _cars_seated(checks: Mapping[str, Any]) -> tuple[int | None, bool]:
    """How many cars the stored plan seats, and whether they sit only inside
    the 6-inch survey margin (then the count is the one charged).

    The screen's own count (``stalls.seated``) asks the lot for a row in the
    plainest court, not in the longer or wider one the plan was drawn with, so
    it wrote 0 beside 1,818 GREEN plans that seat every car (FOLLOWUPS 583).
    Where it falls short of the charge the stored plan is asked instead: a
    building and court drawn standing whole on the lot (``drawing.fits``) were
    searched at the charged count, so that is the count they hold, once the
    court was driven and passed. A plan never driven gives no count (None). A
    lot whose plan does not stand, or whose court fails, keeps the 0.
    """
    stalls, fit = checks.get("stalls") or {}, checks.get("fit") or {}
    charged, seated = stalls.get("charged"), stalls.get("seated")
    if not charged or seated is None or seated >= charged:
        return seated, False
    drawing = checks.get("drawing") or {}
    if not drawing:  # a run from before the plan was stored
        return (charged, True) if fit.get("tight") else (seated, False)
    missed = {b.get("check") for b in checks.get("binds") or []} | set(checks.get("failing") or [])
    if missed & {"fit_ft", "steep_ground", "court_turns", "parking_stalls", "parking_cap"}:
        return seated, False
    if not (drawing.get("fits") and drawing.get("building") and drawing.get("court")):
        return seated, False
    if "court_turns" in (checks.get("unchecked") or []):
        return None, False
    # A tight fit (6 inches or less either way, Steph 2026-09-25) whose plan,
    # building AND court, is the one inside the margin: said in words, not as
    # a count the survey has yet to settle (FOLLOWUPS 222 green check).
    slack = fit.get("slack_ft")
    if drawing.get("tight") or (fit.get("tight") and slack is not None and slack < 0):
        return charged, True
    return charged, False


def _result_card(row: FlatsLotResult, cite_of: CiteOf | None = None, tlid: str = "") -> dict[str, Any]:
    """One design's answer on one lot, flattened for the template. The verdict
    is the first key and the signed colour the second, on purpose."""
    checks = row.checks or {}
    stalls = checks.get("stalls") or {}
    seated, seated_tight = _cars_seated(checks)
    leaning = checks.get("leaning") or {}
    colour = _colour_of(checks)
    ruled = bool(checks.get("colour"))
    words = _RULE_COLOUR_WORDS if ruled else _COLOUR_WORDS
    # A row the screen never wrote (the assign stage's ``unknown`` for a lot
    # nobody measured) has no checks to call failing and no fit to call
    # missing; the older bridge rows predate the flag and were all screened.
    screened = checks.get("screened", True)
    fit = (checks.get("fit") or {}) if screened else {}
    binds, flags = _bind_rows(checks, cite_of), _flag_rows(checks, cite_of, tlid)
    # What the county's records or the map say the lot is, in place of the list of what they may say.
    said = {b["check"]: b["words"] for b in binds if b["ruled_out"]}

    def why(code: str) -> str:
        if code == "COUNTY_ROLL_RED" and said:
            return f"{said['roll_red']} — red and left out of the scan (churches and charities are still screened)"
        return _said_reason(code, colour)

    return {
        "design": row.design_key,
        "screened": screened,
        "verdict": row.tier,
        "verdict_words": _VERDICT_WORDS.get(row.tier, row.tier),
        "colour": colour,
        "colour_words": words.get(colour, colour),
        "badge": _BADGE.get(colour, "badge-gray"),
        "reasons": [why(x) for x in checks.get("reasons") or []],
        "colour_reasons": [why(x) for x in checks.get("if_signed_reasons") or []],
        # The colour rule's own reasons (FOLLOWUPS 37): what this design
        # misses and what is still open about the site.
        "ruled": ruled,
        "binds": binds,
        "flags": flags,
        "colour_today": _colour_today(checks),
        "head": checks.get("head"),
        "head_words": said.get(str(checks.get("head"))) or _check_words(str(checks.get("head") or "")),
        "why": _why(colour, ruled, binds, flags, checks.get("head")),
        "failing": list(checks.get("failing") or []),
        "unchecked": list(checks.get("unchecked") or []),
        "unchecked_words": [_check_words(str(check)) for check in checks.get("unchecked") or []],
        "binding": list(row.binding or []),
        "binding_words": [said.get(str(check)) or _check_words(str(check)) for check in row.binding or []],
        "slack_ft": float(row.slack_ft) if row.slack_ft is not None else None,
        "fits": checks.get("fits") if screened else None,
        "fit": fit,
        # Fits or misses by no more than 6 inches: green, and flagged for the
        # acquisition review -- the survey settles it (Steph 2026-09-25).
        "tight": bool(fit.get("tight")),
        # Rules the screen does not check and may not hold the colour on
        # (Cornelius's sun-shading rule, "Green with a warning", 2026-10-01).
        "warnings": [
            _WARNING_WORDS.get(w, w.replace("_", " ")) for w in checks.get("warnings") or []
        ],
        # The stalls stand in a column along a side alley and back out into it.
        "column": bool(fit.get("column")),
        # A corner lot screened with the front its code names, and whether
        # the driveway comes in off the side street (FOLLOWUPS 4(e)).
        "front_deg": fit.get("front_deg"),
        "side_street": bool(fit.get("side_street")),
        # Where the fit stood the building and its parking (FOLLOWUPS 5);
        # absent from a run screened before the bridge drew it.
        "drawing": (checks.get("drawing") or None) if screened else None,
        # The fire hose's walk from the street to the farthest wall, against
        # OFC 503.1.1's 150 ft (FOLLOWUPS 28); absent before it was measured
        # and on a plan already red.
        "fire_route_ft": checks.get("fire_route_ft") if screened else None,
        # The slope (FOLLOWUPS 38): steep ground kept out of the plan and
        # the fall across the ground it stands on; absent before it was read.
        "slope": _slope_words(checks.get("slope")) if screened else None,
        "stalls_charged": stalls.get("charged"),
        "stalls_seated": seated,
        "stalls_tight": seated_tight,
        "band": stalls.get("band"),
        "ask": checks.get("ask"),
        "ask_words": str(checks.get("ask") or "").replace("_", " "),
        "unknown_facts": list(leaning.get("unknown") or []),
        "unknown_facts_words": [
            _check_words(str(fact)) for fact in leaning.get("unknown") or []
        ],
        "assumed_facts": list(leaning.get("assumed") or []),
        # Which of the pod's two forms works here (Steph 2026-10-15); None
        # for a run screened before both were.
        "forms": _forms_words(checks.get("forms")) if screened else None,
        "assumed_facts_words": [
            _check_words(str(fact)) for fact in leaning.get("assumed") or []
        ],
    }


def _pocket_of(facts: dict[str, Any]) -> str | None:
    """The layer a pocket lot is screened under, from ``facts.snapshot_zone.of``.

    Older loads (and fixtures) stored ``snapshot_zone`` as the bare zone
    string; those name no other layer.
    """
    zone = facts.get("snapshot_zone")
    return zone.get("of") if isinstance(zone, dict) else None


def _net_land(lot: FlatsLot) -> list[dict[str, Any]]:
    """What the lot's own code takes off it before a density counts, and what
    the screen assumed is not there (FOLLOWUPS 30, Steph's option A).

    Read from the rules the page serves, under the layer the lot is screened
    under (a pocket's, where it has one). One entry per distinct list: a zone
    whose floor and ceiling share a list shows it once, naming both.
    """
    if not lot.zone:
        return []
    layer_id = _pocket_of(lot.facts or {}) or lot.jurisdiction
    area = float(lot.area_sqft) if lot.area_sqft is not None else None
    got = _ruleset().resolve(layer_id, lot.zone, lot={"lot_sqft": area} if area else None)
    out: dict[tuple[Any, ...], dict[str, Any]] = {}
    for name, held in sorted(got.values.items()):
        net = held.net_area
        if net is None:
            continue
        key = (net.less, net.may_less, net.assumed_none)
        entry = out.setdefault(
            key,
            {
                "fields": [],
                "less": [net_area_shown.get(k, k.replace("_", " ")) for k in net.less],
                "may_less": [net_area_shown.get(k, k.replace("_", " ")) for k in net.may_less],
                "assumed_none": [_check_words(str(name)) for name in net.assumed_none],
            },
        )
        field = FIELDS.get(name)
        entry["fields"].append(field.shown if field is not None else name.replace("_", " "))
    return list(out.values())


_MAX_CEILING = Decimal(10) ** 12


#: What a price per home is over, by the colour the lot shows (FOLLOWUPS 561).
_PRICE_HOMES_WORDS = {
    "green": "best estimate, over the {n} homes shown to fit",
    "yellow": "if {n} homes work here",
    "red": "for comparison only: {n} homes do not work here today",
    "unknown": "for comparison only: this lot has not been checked",
}


def _price_homes_words(card: Mapping[str, Any]) -> str:
    """The words beside a lot's price per home. Asked of the finished card,
    because a tree mark can turn a GREEN lot YELLOW after it is priced."""
    homes = card["price"]["homes"]
    return _PRICE_HOMES_WORDS[card["colour"]].format(n=homes) if homes else ""


#: What the theoretical maximum rests on: the words after its price.
_MOST_HOMES_WORDS = {
    homes_per_lot.DIVIDED: "could hold {n} homes if the land is divided, not checked",
    homes_per_lot.FLOOR: "if {n} homes fit: by lot size and the zone's floor area limit only, not checked",
    homes_per_lot.ACRE: "if {n} homes fit: by lot size and the zone's homes-per-acre limit only, not checked",
    homes_per_lot.UNREAD: "if {n} homes fit: by lot size only, not checked. Zoning limit not read, so it may allow fewer",
}


def _theoretical_maximum(
    lot: FlatsLot, facts: Mapping[str, Any], zone: tuple[str, str], cfg: price_calc.PriceSettings,
    amount: Decimal | None, shown: int,
) -> dict[str, Any] | None:
    """The most homes the lot might hold and the price over them (Steph
    2026-12-27, FOLLOWUPS 561); ``None`` where that is no more than the ``shown``
    homes, those shown to fit. Shown beside the price per home; no filter or sort reads it."""
    most = homes_per_lot.most_homes(
        lot.area_sqft, cfg, limit=_lot_limits().get(zone), cap=_zone_caps().get(zone),
        net_area_sqft=facts.get("net_area_sqft"),
    )
    if most is None or most.homes <= shown:
        return None
    return {
        "homes": most.homes,
        "per_home": float(amount / most.homes) if amount is not None else None,
        "words": _MOST_HOMES_WORDS[most.basis].format(n=most.homes),
        "basis": most.basis,
        "cite": most.cite,
    }


def _second_building(row: FlatsLotHomes | None, proven: int | None) -> dict[str, Any]:
    """What was looked for beyond the first building, in plain words. ``proven``
    is None where nobody looked, or the answer no longer stands."""
    if row is None or proven is None:
        return {"homes": None, "words": "Only one building has been tried here, however big the lot is."}
    if proven > price_calc.settings().homes_shown:
        words = (
            f"Two buildings of four were placed here together, sharing one car park, and passed every check: "
            f"{proven} homes on this one lot."
        )
        if (row.measured or {}).get("fire_truck_on_drive"):
            words += " A fire truck would have to pull into the lot's own drive to reach the second building."
    else:
        tried = "was tried here and not shown to fit" if row.why in second_rules.TRIED else "was not tried here"
        words = f"A second building {tried}: {second_rules.reason_words(row.why)}."
    return {"homes": proven, "words": words}


def _price_params(on: str, ceiling: str) -> dict[str, Any]:
    """The price-per-home filter a request carries: its ceiling (the default
    where none is given), applied only when ``on`` is "1"."""
    cfg = price_calc.settings()
    amount = price_calc.as_decimal(ceiling)
    if amount is None or amount <= 0:
        amount = cfg.default_per_home_max
    # A ceiling past what the database's numeric type can compare against overflows it.
    amount = min(amount, _MAX_CEILING)
    return {"cfg": cfg, "on": on == "1", "ceiling_value": amount, "ceiling": amount if on == "1" else None}


async def _county_as_of(session: DBSession, snapshot_id: int | None) -> str:
    """When the county roll in this copy dates from, for a price's as-of."""
    if snapshot_id is None:
        return ""
    snap = await session.get(FlatsSnapshot, snapshot_id)
    if snap is None:
        return ""
    release = f"RLIS {snap.rlis_release} release, " if snap.rlis_release else ""
    return f"{release}county copy of {snap.snapshot_date.isoformat()}"


def _last_sale(roll: Mapping[str, Any]) -> dict[str, Any] | None:
    """The county's last recorded sale as an amount and a month, or ``None``
    when the roll holds no real price. Shown beside the price per home; what a
    recent one does to the price is ``flats.lot_prices.recent_sale``."""
    amount = price_calc.as_decimal(roll.get("sale_price"))
    if amount is None or amount < price_calc.MIN_SALE:
        return None
    digits = str(roll.get("sale_date") or "").strip()
    month = f"{digits[:4]}-{digits[4:6]}" if digits.isdigit() and len(digits) in (6, 8) else ""
    return {"amount": float(amount), "month": month}


def _recent_sale(row: FlatsLotPrice | None) -> dict[str, Any] | None:
    """What the lot sold for lately, off its price row: its share where one deal
    took in several lots. ``None`` where it did not sell."""
    if row is None or row.recent_sale is None:
        return None
    return {"amount": float(row.recent_sale), "month": row.recent_sale_month or "", "lots": row.recent_sale_lots or 1}


def _sold_lower(sold: dict[str, Any] | None, amount: Any, homes: int | None) -> dict[str, Any] | None:
    """The lot's recent sale in words where it was for less than the price shown, or
    None (FOLLOWUPS 652). The price stays the larger of the two."""
    if sold is None or amount is None or Decimal(str(sold["amount"])) >= amount:
        return None
    try:
        when = datetime.strptime(sold["month"], "%Y-%m")
    except ValueError:
        return None
    if when.date() > date.today():
        return None
    return {**sold, "when": f"{when:%B %Y}", "per_home": sold["amount"] / homes if homes else None}


def _older_sale(row: FlatsLotPrice | None) -> dict[str, Any] | None:
    """The lot's last sale where it is over two years before the county copy: a
    dated note beside the price, never the price (FOLLOWUPS 636)."""
    if row is None or row.older_sale is None:
        return None
    return {"amount": float(row.older_sale), "month": row.older_sale_month or "", "lots": row.older_sale_lots or 1}


def _newest_sale(roll: Mapping[str, Any], *stored: dict[str, Any] | None) -> dict[str, Any] | None:
    """The last sale to show: the county copy's, or the county's newer one."""
    shown = _last_sale(roll)
    for sale in stored:
        if sale and (shown is None or sale["month"] > shown["month"]):
            shown = sale
    return shown


def _price_label(
    lot: FlatsLot,
    colour: int,
    cfg: price_calc.PriceSettings,
    as_of: str,
    vacant: FlatsLotVacant | None = None,
    second: FlatsLotHomes | None = None,
    stored: FlatsLotPrice | None = None,
) -> dict[str, Any]:
    """The lot's price per home and how it was reached, for the page. Nearby land
    sales can raise a vacant parking lot's price, and the lot's own recent sale any
    lot's (FOLLOWUPS 620); one home on two lots counts both (632). ``second``: what was found when a second building was
    looked for. ``stored``: the lot's price row, for that sale, for the county's
    newest figure over every account on the lot, and for why the price is not known
    where that figure is only part of it (FOLLOWUPS 636)."""
    facts = lot.facts or {}
    near = _nearby_sales(vacant)
    floors: list[price_calc.PriceSource] = []
    parking = bool(vacant and vacant.parking)
    if parking and near:
        facts = {**facts, "nearby_sales": near}
        floors.append(price_calc.NEARBY_LAND_SALES)
    accounts = (stored.county_accounts or 1) if stored else 1
    if stored is not None and stored.county_now is not None:
        now = {"amount": float(stored.county_now), "as_of": f"{stored.county_now_as_of} county records"}
        facts = {**facts, "county_now": now}
        source = price_calc.COUNTY_NOW
        if accounts > 1:
            source = replace(source, basis=f"land + buildings, all {accounts} county accounts on this lot added together")
        floors.append(source)
    sold, older = _recent_sale(stored), _older_sale(stored)
    if sold:
        facts = {**facts, "recent_sale": sold}
        floors.append(price_calc.RECENT_SALE)
    # One home on this lot and the next: both are bought, so both are counted (FOLLOWUPS 632).
    if stored is not None and stored.source == price_calc.BOTH_LOTS.name and stored.amount is not None:
        facts = {**facts, "both_lots": {"amount": float(stored.amount)}}
        floors.append(price_calc.BOTH_LOTS)
    zone = (_pocket_of(facts) or lot.jurisdiction, lot.zone or "")
    placed = colour <= 1
    proven = flats_price.proven_homes(second, lot.area_sqft, green=colour == 0)
    got = price_calc.price_per_home(
        lot.area_sqft, facts, cfg, cap=_zone_caps().get(zone), placed=placed, proven=proven, county_as_of=as_of,
        floors=floors,
    )
    unknown = flats_price.unknown_reason(stored, near=bool(parking and near and near["amount"] > 0))
    if unknown is not None:
        got = replace(got, per_home=None)
    if unknown is not None and got.homes:
        text = "price unknown" if unknown == price_calc.NO_VALUE else "price unknown, likely higher"
    elif got.per_home is not None:
        text = f"${got.per_home:,.0f}"
    elif got.homes == 0:
        text = f"fewer than {cfg.homes_shown} homes"
    else:
        text = "no price"
    roll = facts.get("assessor") or {}
    newest, newer = _newest_sale(roll, sold, older), {}
    if newest and newest != _last_sale(roll):
        newer = {"sale_price": newest["amount"], "sale_date": newest["month"]}
    return {
        "text": text,
        "per_home": float(got.per_home) if got.per_home is not None else None,
        "homes": got.homes,
        # Only beside a building that was placed: a lot where none works has no maximum to offer.
        "maximum": _theoretical_maximum(
            lot, facts, zone, cfg, got.quote.amount if got.quote and unknown is None else None, got.homes
        )
        if placed
        else None,
        "second_building": _second_building(second, proven),
        "amount": float(got.quote.amount) if got.quote else None,
        "source": got.quote.source if got.quote else "",
        "basis": got.quote.basis if got.quote else "",
        "as_of": got.quote.as_of if got.quote else "",
        "sale_price": roll.get("sale_price"),
        "sale_date": _roll_date(roll["sale_date"]) if roll.get("sale_date") else "",
        **newer,
        "last_sale": newest,
        # Why there is no price per home though the county has a figure (FOLLOWUPS 636).
        "unknown": {"code": unknown, "words": price_calc.UNKNOWN_WORDS[unknown]} if unknown else None,
        # A caution beside a price that stands.
        "note": price_calc.NOTE_WORDS.get(stored.price_note or "") if stored and unknown is None else None,
        # County accounts on the lot that hold a value; the price is all of them together.
        "accounts": accounts,
        # Its last sale where that is older, and dearer than the price shown: a dated note.
        "older_sale": {**older, "per_home": older["amount"] / got.homes if got.homes else None}
        if older and (got.quote is None or Decimal(str(older["amount"])) > got.quote.amount)
        else None,
        # A sale in the two years before the county copy: the lowest price shown.
        "recent_sale": sold,
        # The same where it was for less than the price shown (FOLLOWUPS 652).
        "sold_lower": _sold_lower(sold, got.quote.amount if got.quote and unknown is None else None, got.homes),
        "sale_used": bool(got.quote and got.quote.source == price_calc.RECENT_SALE.name),
        # What nearby land sales say, beside the county's value (vacant lots only).
        "nearby": near,
        "nearby_per_home": near["amount"] / got.homes if near and got.homes else None,
        "county_amount": max(
            [float(v) for v in (price_calc.as_decimal(roll.get("total_value")), stored and stored.county_now) if v],
            default=None,
        ),
        # The two disagree: the asking price settles it.
        "check_asking": bool(near and near["agrees"] is False),
        # A parking lot is vacant only while its price holds (Steph 2026-12-27):
        # doubtful where the two disagree, or where only the county's value is held.
        "doubtful": parking and (near is None or near["agrees"] is not True),
        # A live listing's asking price goes here (FOLLOWUPS 556); nothing fills it yet.
        "asking": None,
    }


def _lot_row(
    lot: FlatsLot,
    verdict: int,
    colour: int,
    results: list[dict[str, Any]],
    price: Mapping[str, Any] | None = None,
    vacant: FlatsLotVacant | None = None,
    second: FlatsLotHomes | None = None,
    stored: FlatsLotPrice | None = None,
) -> dict[str, Any]:
    facts = lot.facts or {}
    words = _RULE_COLOUR_WORDS if any(r.get("ruled") for r in results) else _COLOUR_WORDS
    best_colour = _COLOURS[colour] if 0 <= colour < len(_COLOURS) else "unknown"
    best_verdict = _COLOURS[verdict] if 0 <= verdict < len(_COLOURS) else "unknown"
    return {
        "id": lot.id,
        "tlid": lot.tlid,
        "county": lot.county,
        "jurisdiction": lot.jurisdiction,
        "city": _city_label(lot.jurisdiction),
        "zone": lot.zone,
        "zone_raw": lot.zone_raw,
        # A pocket: another jurisdiction's zoning inside this one's line,
        # screened under that jurisdiction's rules (flats.ingest.normalize).
        "zoned_by": _city_label(of) if (of := _pocket_of(facts)) else None,
        "address": lot.site_address or "",
        "area": float(lot.area_sqft) if lot.area_sqft is not None else None,
        "verdict": best_verdict,
        "verdict_words": _VERDICT_WORDS.get(best_verdict, best_verdict),
        "colour": best_colour,
        "colour_words": words.get(best_colour, best_colour),
        "badge": _BADGE.get(best_colour, "badge-gray"),
        "results": results,
        "quadfit": facts.get("quadfit") or {},
        "href": _lot_href(lot.county, lot.tlid),
        "price": _price_label(lot, colour, price["cfg"], price["as_of"], vacant, second, stored)
        if price is not None else None,
    }


async def _lot_rows(
    session: DBSession,
    run_id: int,
    design: str | None,
    conditions: list[Any],
    colour: str,
    page: int,
    price: Mapping[str, Any],
    cheapest_first: bool = False,
    *,
    stored: bool = False,
    conditions_on_best: bool = False,
    ids_page: Sequence[int] | None = None,
) -> list[dict[str, Any]]:
    """The page's lots as rows. ``ids_page``: the lots, where :func:`_priced_list` found them."""
    if ids_page is None:
        ids_page = await _page_lots(
            session, run_id, design, conditions, colour, page, price, cheapest_first,
            stored=stored, conditions_on_best=conditions_on_best,
        )
    rank = {lot_id: i for i, lot_id in enumerate(ids_page)}
    page_best = _best(run_id, design, ids_page, stored=stored)
    page_colour = _display_colour(page_best)
    found_lots = (
        (
            await session.execute(
                select(FlatsLot, page_best.c.verdict, page_colour)
                .join(page_best, page_best.c.lot_id == FlatsLot.id)
            )
        ).all()
        if ids_page
        else []
    )
    lots = sorted(found_lots, key=lambda row: rank[row[0].id])
    by_lot: dict[int, list[dict[str, Any]]] = {}
    ids = [lot.id for lot, _, _ in lots]
    if ids:
        found = await session.execute(
            select(FlatsLotResult)
            .where(FlatsLotResult.run_id == run_id, FlatsLotResult.lot_id.in_(ids))
            .order_by(FlatsLotResult.design_key)
        )
        for row in found.scalars():
            if design and row.design_key != design:
                continue
            by_lot.setdefault(row.lot_id, []).append(_result_card(row))
    vacant = {
        row.lot_id: row
        for row in (await session.execute(select(FlatsLotVacant).where(FlatsLotVacant.lot_id.in_(ids)))).scalars()
    } if ids else {}
    second = {
        row.lot_id: row
        for row in (await session.execute(select(FlatsLotHomes).where(FlatsLotHomes.lot_id.in_(ids)))).scalars()
    } if ids else {}
    prices = {
        row.lot_id: row
        for row in (await session.execute(select(FlatsLotPrice).where(FlatsLotPrice.lot_id.in_(ids)))).scalars()
    } if ids else {}
    open_marks = await _tree_mark_rows(session, ids, open_only=True)
    cards = []
    for lot, verdict, colour_rank in lots:
        card = _lot_row(
            lot, verdict, colour_rank, by_lot.get(lot.id, []), price,
            vacant.get(lot.id), second.get(lot.id), prices.get(lot.id),
        )
        card["vacancy"] = _vacancy(vacant[lot.id]) if lot.id in vacant else None
        _apply_tree_mark(card, next(iter(open_marks.get(lot.id, [])), None))
        card["price"]["homes_words"] = _price_homes_words(card)
        cards.append(card)
    return cards


async def _page_lots(
    session: DBSession,
    run_id: int,
    design: str | None,
    conditions: list[Any],
    colour: str,
    page: int,
    price: Mapping[str, Any],
    cheapest_first: bool,
    *,
    stored: bool,
    conditions_on_best: bool,
) -> list[int]:
    """The lots on one page of the list, in order."""
    best = _best(run_id, design, stored=stored, conditions=conditions if conditions_on_best else ())
    homes = flats_price.homes_column(price["cfg"], best.c.colour)
    amount = flats_price.amount_column()
    per_home = flats_price.per_home_column(homes, amount)
    ceiling = price.get("ceiling")
    base = select(best.c.lot_id).select_from(best)
    joined_lots = False
    if conditions and not conditions_on_best:
        base = base.join(FlatsLot, FlatsLot.id == best.c.lot_id).where(*conditions)
        joined_lots = True
    if not cheapest_first and not stored:
        if not joined_lots:
            base = base.join(FlatsLot, FlatsLot.id == best.c.lot_id)
            joined_lots = True
    if cheapest_first or ceiling is not None:
        base = _join_prices(base, best, price)
    display_colour = _display_colour(best)
    if colour in _COLOURS:
        base = base.where(display_colour == _COLOURS.index(colour))
    if ceiling is not None:
        base = base.where(flats_price.within(per_home, homes, ceiling, amount))
    if cheapest_first:
        # Cheapest first never reads the wide lot row to sort: the page's
        # fifty ids come off the stored price columns, then the lots are fetched.
        order = [per_home.asc().nulls_last(), best.c.lot_id]
    elif stored:
        order = [best.c.jurisdiction, best.c.tlid]
    else:
        order = [FlatsLot.jurisdiction, FlatsLot.tlid]
    found = await session.execute(base.order_by(*order).offset((page - 1) * _LOTS_PAGE).limit(_LOTS_PAGE))
    return list(found.scalars())


async def _zones_in(
    session: DBSession, jurisdiction: str, snapshot_id: int | None, *, run_id: int | None = None
) -> list[str]:
    """The zone codes the chosen run's copy of the county holds for a city.
    ``run_id``: read off that run's stored best colours, whose index holds them
    (Portland's cold: 24 ms, against 5 s over the wide lot rows)."""
    if not jurisdiction:
        return []
    if run_id is not None:
        best = FlatsLotBest
        stmt = select(best.zone).where(best.run_id == run_id, best.jurisdiction == jurisdiction, best.zone.is_not(None))
        return [z for z in (await session.execute(stmt.distinct().order_by(best.zone))).scalars() if z]
    stmt = (
        select(FlatsLot.zone)
        .where(FlatsLot.jurisdiction == jurisdiction, FlatsLot.zone.is_not(None))
        .distinct()
        .order_by(FlatsLot.zone)
    )
    if snapshot_id is not None:
        stmt = stmt.where(FlatsLot.snapshot_id == snapshot_id)
    return [z for z in (await session.execute(stmt)).scalars() if z]


def _run_card(run: FlatsRun) -> dict[str, Any]:
    counts = (run.params or {}).get("counts") or {}
    return {
        "id": run.id,
        "status": run.status,
        "snapshot_id": run.snapshot_id,
        "finished": run.finished_at.strftime("%Y-%m-%d %H:%M UTC") if run.finished_at else "",
        "code_version": (run.code_version or "")[:8],
        "designs": list(run.design_keys or []),
        "counties": list(run.counties or []),
        "lots": counts.get("lots"),
        "notes": run.notes or "",
    }


#: The windows flag, and the lots page's choices by what would fix it
#: (:mod:`flats.ingest.window_check`, FOLLOWUPS 187): a filter, never a colour.
_WINDOWS_FLAGS = ("WINDOWS-SHORT", "WINDOWS-HELD")  # a note on the lot, and a hold
_SIDE_DRIVE_FLAG = "DRIVE-IN-SIDE-YARD"  # a note: the driveway in a side yard the code is silent on
_WINDOWS_NEAR = "WINDOWS-NEAR"  # enough or not, by a margin inside the glass estimate
#: Holds whose own note says what was found on this lot (FOLLOWUPS 571).
_READER_HOLD_FLAG = "READER-HOLD"
_UNPROVEN_GROUND_FLAG = "PLAN-ON-UNPROVEN-GROUND"
_NEW_LOT_FLAG = "NEW-LOT-STREET-LINE"
#: FOLLOWUPS 619: each says in the lot's own words which road it is and whose.
_PRIVATE_ROAD_FLAGS = ("ACCESS-ROAD-PUBLIC-LAND", "ACCESS-ROAD-OTHER-PLAT")
#: FOLLOWUPS 632: each names the lot next door the building stands on too.
_ACROSS_FLAGS = ("BUILDING-ACROSS-UNREAD", "ONE-HOME-TWO-LOTS")
_OUTLINE_CHANGED_FLAG = "LOT-OUTLINE-CHANGED"
#: In the lot's own words: a reader's note, a shifted county map (a note, and a hold until it is read), past car work, a raised walk (FOLLOWUPS 630, 632, 637, 638).
_READER_NOTE_FLAG = "READER-NOTE"
_NOTE_FLAGS = ("MAP-SHIFT", "MAP-SHIFT-UNREAD", "MIDDLE-PARCEL-UNREAD", "PAST-CAR-WORK", "RAISED-WALK")
#: FOLLOWUPS 608: each says in the lot's own words who keeps up its street.
_STREET_UPKEEP_FLAGS = ("ACCESS-STREET-NOT-MAINTAINED", "ACCESS-STREET-UPKEEP-UNREAD")
#: FOLLOWUPS 648: names the fire truck's street and what was seen of it.
_STREET_WIDTH_FLAG = "FIRE-STREET-WIDTH"
#: FOLLOWUPS 614: names the lot's zone, or the part of it in another, and the place's rule.
_FAST_SPLIT_FLAG = "FAST-SPLIT-UNAVAILABLE"
#: The held passage and the ruling a flag's words end with, in one bracket.
_CITES_LAST = re.compile(r"\s*\((?:or/|\d{4}-\d{2}-\d{2}-)[^()]*\)\s*$")
_WINDOWS_CHOICES = {
    "short": ("Any wall short of window", None),
    "side-door": ("The side-door building fixes it", "WINDOWS_SIDE_DOOR"),
    "far-end": ("Needs windows in the far end wall", "WINDOWS_FAR_END"),
    "front": ("Needs a bigger front window in each home", "WINDOWS_FRONT"),
    "home-1-end": ("Needs one more window in home 1's end wall", "WINDOWS_HOME1_END"),
    "several": ("Needs more glass in two walls or more", "WINDOWS_SEVERAL"),
    "not-designed": ("Needs a version of the building not designed yet", "WINDOWS_NOT_DESIGNED"),
    "neither": ("None of these fixes it", "WINDOWS_SHORT"),
    "foundation": ("Short only if bare foundation counts", "WINDOWS_BARE_BASE"),
    "estimate": ("Enough or not, within 5% on the glass estimate", "WINDOWS_ESTIMATE"),
}

#: A RED lot that misses only a design rule the city must waive on request
#: (:mod:`flats.ingest.state_waiver`, FOLLOWUPS 557): a filter, never a colour.
_WAIVER_FLAGS = ("STATE-WAIVER", "STATE-WAIVER-UNCLEAR")
_WAIVER_CHOICES: dict[str, tuple[str, dict[str, str]]] = {
    "yes": ("Red only on a rule the city must waive", {"code": "STATE-WAIVER"}),
    "roof": ("The roof's slope", {"code": "STATE-WAIVER", "by": "STATE_WAIVER_ROOF"}),
    "porch": ("A front porch", {"code": "STATE-WAIVER", "by": "STATE_WAIVER_PORCH"}),
    "offset": ("A front wall that steps back", {"code": "STATE-WAIVER", "by": "STATE_WAIVER_OFFSET"}),
    "several": ("More than one of these", {"code": "STATE-WAIVER", "by": "STATE_WAIVER_SEVERAL"}),
    "unclear": ("Not settled whether it must", {"code": "STATE-WAIVER-UNCLEAR"}),
}


def _lots_ctx(
    runs: list[FlatsRun],
    run: FlatsRun | None,
    *,
    jurisdiction: str = "",
    zone: str = "",
    colour: str = "",
    design: str = "",
    q: str = "",
    tight: bool = False,
    page: int = 1,
    price: Mapping[str, Any] | None = None,
    cheapest_first: bool = False,
    form: str = "",
    occupancy: str = "",
    church: bool = False,
    hold: bool = False,
    nearby: bool = False,
    windows: str = "",
    waiver: str = "",
    newhomes: str = "",
    soldlow: bool = False,
    skipowners: bool = False,
) -> dict[str, Any]:
    cities = sorted(
        ((layer_id, layer.label) for layer_id, layer in _layers().items()), key=lambda kv: kv[1]
    )
    return {
        "runs": [_run_card(r) for r in runs],
        "run": _run_card(run) if run is not None else None,
        "cities": cities,
        "design_labels": {item.key: item.label for item in _designs()},
        "jurisdiction": jurisdiction,
        "zone": zone,
        "colour": colour if colour in _COLOURS else "",
        "design": design,
        "q": q,
        "tight": tight,
        # Which of the pod's two forms works (Steph 2026-10-15).
        "form": form if form in _FORM_CHOICES else "",
        "form_choices": _FORM_CHOICES,
        # What stands on the lot (FOLLOWUPS 125): a filter, never a colour.
        "occupancy": occupancy if occupancy in _OCCUPANCY_CHOICES else "",
        "occupancy_choices": [(key, _OCCUPANCY_CHOICE_WORDS[key]) for key in _OCCUPANCY_CHOICES],
        # Church land and the on-hold marker (FOLLOWUPS 293): filters, never a colour.
        "church": church,
        "hold": hold,
        # Vacant lots whose county value nearby land sales back (FOLLOWUPS 550).
        "nearby": nearby,
        "windows": windows if windows in _WINDOWS_CHOICES else "",
        "windows_choices": [(key, words) for key, (words, _by) in _WINDOWS_CHOICES.items()],
        "waiver": waiver if waiver in _WAIVER_CHOICES else "",
        "waiver_choices": [(key, words) for key, (words, _flag) in _WAIVER_CHOICES.items()],
        # New homes the city's permits show (FOLLOWUPS 635): a filter, never a colour.
        "newhomes": newhomes if newhomes in new_homes.FILTERS else "",
        "newhomes_choices": list(new_homes.FILTERS.items()),
        # Sold lately for less than the price shown (FOLLOWUPS 652), and churches,
        # nonprofits and public owners left out (620): filters, never a colour.
        "soldlow": soldlow,
        "sold_ceiling": f"{price_calc.settings().default_per_home_max:,.0f}",
        "skipowners": skipowners,
        "hold_words": scan_sleep.HOLD_WORDS,
        "hold_why": scan_sleep.HOLD_WHY,
        "page": page,
        "price_on": bool(price and price["on"]),
        "price_ceiling": f"{price['ceiling_value']:.0f}" if price else f"{price_calc.settings().default_per_home_max:.0f}",
        "price_homes": price_calc.settings().homes_shown,
        "cheapest_first": cheapest_first,
        "per_page": _LOTS_PAGE,
        "colours": _COLOURS,
        "colour_words": _COLOUR_WORDS,
        "verdict_words": _VERDICT_WORDS,
        "badges": _BADGE,
    }

# --- the county copy: every snapshot, the gate, promote / roll back ---------------

#: Badge per snapshot status on the refresh page.
_SNAPSHOT_BADGE = {"current": "badge-green", "candidate": "badge-yellow", "retired": "badge-gray", "failed": "badge-red"}


async def _refresh_ctx(session: DBSession) -> dict[str, Any]:
    """One card per county copy, newest first, with what the page needs to say
    about it: its runs, the gate (candidates only), the delta and drift
    summaries, and how many review decisions its promotion put in doubt.

    The copy in use may carry a re-screen -- a candidate run loaded on it
    because the rules or the screen changed and the ground did not -- and
    then its card shows that run's gate (the loader's checks and the drift
    against the run in use) and the promote button for the run; after a
    run promotion the card offers to put the earlier run back."""
    snapshots = list(
        (
            await session.execute(
                select(FlatsSnapshot).order_by(FlatsSnapshot.snapshot_date.desc(), FlatsSnapshot.id.desc())
            )
        ).scalars()
    )
    runs = list((await session.execute(select(FlatsRun).order_by(FlatsRun.id.desc()))).scalars())
    flagged = dict(
        (
            await session.execute(
                select(FlatsReviewDecision.needs_rereview_snapshot_id, func.count())
                .where(FlatsReviewDecision.needs_rereview_snapshot_id.is_not(None))
                .group_by(FlatsReviewDecision.needs_rereview_snapshot_id)
            )
        ).all()
    )
    cards = []
    for snap in snapshots:
        counts = snap.counts or {}
        report = snap.report or {}
        own = [r for r in runs if r.snapshot_id == snap.id]
        rerun = next((r for r in own if r.status == "candidate"), None) if snap.status == "current" else None
        in_use = next((r for r in own if r.status == "complete"), None) if snap.status == "current" else None
        earlier = next((r for r in own if r.status == "complete" and in_use is not None and r.id < in_use.id), None)
        cards.append(
            {
                "id": snap.id,
                "snapshot_date": snap.snapshot_date.isoformat(),
                "status": snap.status,
                "badge": _SNAPSHOT_BADGE.get(snap.status, "badge-gray"),
                "host": snap.host,
                "rlis_release": snap.rlis_release,
                "features": counts.get("features") or 0,
                "datasets": len(counts.get("datasets") or {}),
                "lots": counts.get("lots") or 0,
                "measured": counts.get("measured") or 0,
                "promoted_at": snap.promoted_at.strftime("%Y-%m-%d %H:%M") if snap.promoted_at else None,
                "promoted_by": snap.promoted_by,
                "runs": [
                    {"id": r.id, "status": r.status, "rules_version": r.rules_version, "code_version": r.code_version}
                    for r in own
                ],
                "notes": snap.notes or "",
                "flagged": flagged.get(snap.id, 0),
                "gate": refresh_service.gate(snap) if snap.status == "candidate" else [],
                "blocks": refresh_service.blocks(snap) if snap.status == "candidate" else [],
                "warns": refresh_service.warns(snap) if snap.status == "candidate" else [],
                "delta": report.get("delta") or None,
                "new_zones": counts.get("new_zones") or None,
                "ruled_zones": counts.get("ruled_zones") or None,
                "prohibited_by_zone": counts.get("prohibited_by_zone") or None,
                "drift": report.get("drift") or None,
                "loaded": any(r.status == "candidate" for r in own),
                "rerun": (
                    {
                        "id": rerun.id,
                        "rules_version": rerun.rules_version,
                        "code_version": rerun.code_version,
                        "gate": refresh_service.gate(snap, rerun),
                        "blocks": refresh_service.blocks(snap, rerun),
                        "warns": refresh_service.warns(snap),
                        "drift": refresh_service.drift_for(snap, rerun) or None,
                        "replaces": in_use.id if in_use is not None else None,
                    }
                    if rerun is not None
                    else None
                ),
                "run_rollback": (
                    {"id": in_use.id, "earlier": earlier.id} if in_use is not None and earlier is not None else None
                ),
            }
        )
    return {"snapshots": cards}


async def _refresh_page(
    request: Request,
    session: DBSession,
    *,
    error: str | None = None,
    done: str | None = None,
    override: str = "",
    override_for: int | None = None,
    reason: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    ctx = {
        **_base_ctx(user, dedup_count, "flats_refresh", conflicts_count=conflicts_count),
        **(await _refresh_ctx(session)),
        "refresh": await _refresh(session),
        "error": error,
        "done": done,
        "override": override,
        "override_for": override_for,
        "reason": reason,
    }
    return templates.TemplateResponse(request, "flats_refresh.html", ctx, status_code=status_code)


def _who(user: Any) -> str:
    """Who is promoting, as the row records it. A name over an address: the
    page says "promoted by Steph", not by an email."""
    if user is None:
        return ""
    return (getattr(user, "name", None) or getattr(user, "email", None) or str(getattr(user, "id", ""))).strip()


@router.get("/flats/refresh", response_class=HTMLResponse)
async def flats_refresh(request: Request, session: DBSession, done: str = Query("")) -> HTMLResponse:
    return await _refresh_page(request, session, done=done or None)


@router.post("/flats/refresh/promote", response_class=HTMLResponse)
async def flats_refresh_promote(
    request: Request,
    session: DBSession,
    snapshot: int = Form(...),
    override: str = Form(""),
) -> HTMLResponse:
    """Make a candidate copy the copy in use. Steph's rule: the agent promotes
    a clean gate on the standing word; a warned gate is promoted here, by a
    person, with a written reason the row keeps."""
    user = await _get_user(session, request)
    by = _who(user)
    try:
        done = await refresh_service.promote(session, snapshot, by=by, override=override.strip() or None)
    except refresh_service.PromotionBlocked as exc:
        await session.rollback()
        return await _refresh_page(
            request, session, error=str(exc), override=override, override_for=snapshot, status_code=422
        )
    except refresh_service.PromotionError as exc:
        await session.rollback()
        return await _refresh_page(request, session, error=str(exc), status_code=422)
    await session.commit()
    said = (
        f"Copy {done.snapshot.snapshot_date.isoformat()} is the copy in use; run {done.run.id} is the Lots pages' default"
        + (f"; {done.flagged:,} review decisions marked look again" if done.flagged else "")
        + (f"; promoted over {', '.join(done.blocks)}" if done.blocks else "")
        + "."
    )
    return RedirectResponse(f"/flats/refresh?done={quote(said)}", status_code=303)


@router.post("/flats/refresh/promote-run", response_class=HTMLResponse)
async def flats_refresh_promote_run(
    request: Request,
    session: DBSession,
    run: int = Form(...),
    override: str = Form(""),
) -> HTMLResponse:
    """Make a re-screen of the copy in use the run the Lots pages show. The
    same rule as a copy: the agent on a clean gate, a person with a written
    reason over a warning."""
    user = await _get_user(session, request)
    try:
        done = await refresh_service.promote_run(session, run, by=_who(user), override=override.strip() or None)
    except refresh_service.PromotionBlocked as exc:
        await session.rollback()
        return await _refresh_page(
            request, session, error=str(exc), override=override, override_for=-run, status_code=422
        )
    except refresh_service.PromotionError as exc:
        await session.rollback()
        return await _refresh_page(request, session, error=str(exc), status_code=422)
    await session.commit()
    said = (
        f"Run {done.run.id} is the Lots pages' default on copy {done.snapshot.snapshot_date.isoformat()}"
        + (f"; run {done.previous.id} stays reachable by ?run=" if done.previous else "")
        + (f"; promoted over {', '.join(done.blocks)}" if done.blocks else "")
        + "."
    )
    return RedirectResponse(f"/flats/refresh?done={quote(said)}", status_code=303)


@router.post("/flats/refresh/rollback-run", response_class=HTMLResponse)
async def flats_refresh_rollback_run(
    request: Request, session: DBSession, run: int = Form(...), reason: str = Form("")
) -> HTMLResponse:
    """Undo a re-screen's promotion: the run goes back to waiting, the earlier run is the default again."""
    user = await _get_user(session, request)
    try:
        done = await refresh_service.rollback_run(session, run, by=_who(user), reason=reason.strip())
    except refresh_service.PromotionError as exc:
        await session.rollback()
        return await _refresh_page(request, session, error=str(exc), reason=reason, status_code=422)
    await session.commit()
    said = f"Run {done.restored.id} is the Lots pages' default again; run {done.demoted.id} is a candidate."
    return RedirectResponse(f"/flats/refresh?done={quote(said)}", status_code=303)


@router.post("/flats/refresh/rollback", response_class=HTMLResponse)
async def flats_refresh_rollback(request: Request, session: DBSession, reason: str = Form("")) -> HTMLResponse:
    """Put the previous copy back in use; the demoted one becomes a candidate again."""
    user = await _get_user(session, request)
    try:
        done = await refresh_service.rollback(session, by=_who(user), reason=reason.strip())
    except refresh_service.PromotionError as exc:
        await session.rollback()
        return await _refresh_page(request, session, error=str(exc), reason=reason, status_code=422)
    await session.commit()
    said = (
        f"Copy {done.restored.snapshot_date.isoformat()} is the copy in use again; "
        f"copy {done.demoted.snapshot_date.isoformat()} is a candidate."
    )
    return RedirectResponse(f"/flats/refresh?done={quote(said)}", status_code=303)


@router.get("/flats/lots", response_class=HTMLResponse)
async def flats_lots(
    request: Request,
    session: DBSession,
    jurisdiction: str = Query(""),
    zone: str = Query(""),
    colour: str = Query(""),
    design: str = Query(""),
    q: str = Query(""),
    tight: str = Query(""),
    ppu: str = Query(""),
    ppu_max: str = Query(""),
    sort: str = Query(""),
    form: str = Query(""),
    occupancy: str = Query(""),
    church: str = Query(""),
    hold: str = Query(""),
    nearby: str = Query(""),
    windows: str = Query(""),
    waiver: str = Query(""),
    newhomes: str = Query(""),
    soldlow: str = Query(""),
    skipowners: str = Query(""),
    run: int | None = Query(None),
    page: int = Query(1, ge=1, le=100000),
) -> HTMLResponse:
    jurisdiction, zone, q = _no_nul(jurisdiction), _no_nul(zone), _no_nul(q)
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    runs = await _runs(session)
    chosen = _chosen_run(runs, run)
    tight_only = tight == "1"
    price = _price_params(ppu, ppu_max)
    cheapest = sort == "ppu"
    ctx = {
        **_base_ctx(user, dedup_count, "flats_lots", conflicts_count=conflicts_count),
        **_lots_ctx(
            runs, chosen, jurisdiction=jurisdiction, zone=zone, colour=colour, design=design, q=q,
            tight=tight_only, page=page, price=price, cheapest_first=cheapest, form=form,
            occupancy=occupancy, church=church == "1", hold=hold == "1", nearby=nearby == "1",
            windows=windows, waiver=waiver, newhomes=newhomes,
            soldlow=soldlow == "1", skipowners=skipowners == "1",
        ),
        "refresh": await _refresh(session),
        "counts": {"verdict": {}, "if_signed": {}, "lots": 0},
        "lots": [],
        "list_state": "read",
        "zones": [],
        "pages": 0,
    }
    if chosen is None:
        return templates.TemplateResponse(request, "flats_lots.html", ctx)
    designs = list(chosen.design_keys or [])
    picked = design if design in designs else None
    ctx["design"] = picked or ""
    ctx["designs"] = designs
    has_best_rows = (
        await session.execute(select(FlatsLotBest.lot_id).where(FlatsLotBest.run_id == chosen.id).limit(1))
    ).first() is not None
    # A run of one design has one answer a lot: asking for that design by name is
    # asking for the best one, and need not group the whole run again (17 to 20 s).
    use_stored_best = has_best_rows and (picked is None or designs == [picked])
    of_design = None if use_stored_best else picked
    condition_row = FlatsLotBest if use_stored_best else FlatsLot
    lot_id_col = condition_row.id if condition_row is FlatsLot else condition_row.lot_id
    conditions = _lot_conditions(jurisdiction, zone, q, lot=condition_row)
    if tight_only:
        # Lots with a fit inside 6 inches either way (Steph 2026-09-25): the
        # ones the acquisition review looks at twice.
        conditions.append(lot_id_col.in_(_flag_lots(chosen, picked, [{"code": flats_lot_flags.TIGHT}])))
    if windows in _WINDOWS_CHOICES:
        by = _WINDOWS_CHOICES[windows][1]
        if by is None:
            # A lot whose windows could not be checked is not known to be short.
            short = _flag_lots(chosen, picked, [{"code": c} for c in _WINDOWS_FLAGS], unless="WINDOWS_UNCHECKED")
        else:
            short = _flag_lots(chosen, picked, [{"code": c, "by": by} for c in (*_WINDOWS_FLAGS, _WINDOWS_NEAR)])
        conditions.append(lot_id_col.in_(short))
    if waiver in _WAIVER_CHOICES:
        conditions.append(lot_id_col.in_(_flag_lots(chosen, picked, [_WAIVER_CHOICES[waiver][1]])))
    if form in _FORM_CHOICES:
        has_rows = (
            await session.execute(select(FlatsLotWorksAs.lot_id).where(FlatsLotWorksAs.run_id == chosen.id).limit(1))
        ).first() is not None
        conditions.append(lot_id_col.in_(_works_as(chosen.id, picked, form, stored=has_rows)))
    if occupancy in _OCCUPANCY_CHOICES:
        # A label filter only: the colours and counts of the lots it keeps are untouched.
        conditions.append(lot_id_col.in_(_occupancy_lots(occupancy)))
    if newhomes in new_homes.FILTERS:
        named = _new_home_lots(newhomes, chosen.snapshot_id)
        conditions.append(lot_id_col.in_(named) if newhomes == "only" else lot_id_col.not_in(named))
    if nearby == "1":
        conditions.append(lot_id_col.in_(select(FlatsLotVacant.lot_id).where(FlatsLotVacant.agrees.is_(True))))
    church_read = await _church_read(session, chosen.snapshot_id)
    ctx["church_read"] = church_read
    if church == "1":
        # A tag filter only (FOLLOWUPS 293): colours and counts are untouched.
        conditions.append(
            lot_id_col.in_(select(FlatsLotChurch.lot_id).where(FlatsLotChurch.snapshot_id == chosen.snapshot_id))
        )
    if hold == "1":
        # With no church reading nothing is on hold, so the filter keeps no lot.
        conditions.append(lot_id_col.in_(_hold_lots(chosen.snapshot_id)) if church_read else false())
    if skipowners == "1":
        # Only what the records say: an unknown owner's lot stays (Steph 2026-12-31).
        ctx["owners_read"] = await _owners_read(session, chosen.snapshot_id)
        conditions.append(
            lot_id_col.not_in(select(FlatsLotOwner.lot_id).where(FlatsLotOwner.snapshot_id == chosen.snapshot_id))
        )
    if await _ruled_run(session, chosen.id):
        ctx["colour_words"] = _RULE_COLOUR_WORDS
        ctx["ruled"] = True
    price["as_of"] = await _county_as_of(session, chosen.snapshot_id)
    price["snapshot_id"] = chosen.snapshot_id
    ctx["price_as_of"] = price["as_of"]
    if soldlow == "1":
        conditions.append(lot_id_col.in_(_sold_low_lots(chosen.id, of_design, price, stored=use_stored_best)))
    try:
        # A savepoint, so a query the clock stops leaves the page's other reads usable.
        async with session.begin_nested():
            await _lots_limits(session)
            on_page: list[int] | None = None
            if use_stored_best and price["ceiling"] is not None:
                counts, on_page = await _priced_list(session, chosen.id, conditions, colour, page, price, cheapest)
            else:
                counts = await _lot_counts(
                    session,
                    chosen.id,
                    of_design,
                    conditions,
                    price,
                    stored=use_stored_best,
                    conditions_on_best=use_stored_best,
                )
            shown = counts["if_signed"].get(colour, counts["lots"]) if colour in _COLOURS else counts["lots"]
            ctx["counts"] = counts
            ctx["shown"] = shown
            ctx["pages"] = max(1, -(-shown // _LOTS_PAGE))
            ctx["lots"] = await _lot_rows(
                session,
                chosen.id,
                of_design,
                conditions,
                colour,
                page,
                price,
                cheapest,
                stored=use_stored_best,
                conditions_on_best=use_stored_best,
                ids_page=on_page,
            )
            await _tag_rows(session, ctx["lots"], chosen.snapshot_id, church_read=church_read)
    except DBAPIError as exc:
        # A list that was not read is never shown as an empty one, and half an
        # answer (counts, no rows) is not shown at all (FOLLOWUPS 511).
        ctx["list_state"] = "failed"
        ctx["too_slow"] = _timed_out(exc)
        ctx.update(counts={"verdict": {}, "if_signed": {}, "lots": 0}, lots=[], shown=0, pages=0)
        if not ctx["too_slow"]:
            logger.exception("the Lots list could not be read (run %s)", chosen.id)
    try:
        async with session.begin_nested():
            ctx["zones"] = await _zones_in(
                session, jurisdiction, chosen.snapshot_id, run_id=chosen.id if has_best_rows else None
            )
    except DBAPIError:
        # The zone box falls back to free text; the list above still stands.
        logger.exception("the zone choices could not be read (run %s)", chosen.id)
    return templates.TemplateResponse(request, "flats_lots.html", ctx)


def _outline(geojson: str | None) -> dict[str, Any] | None:
    """The lot's rings scaled into a ``_OUTLINE_PX`` box, north up.

    EPSG:2913 is a projected grid in feet with y increasing northward, so the
    only transform is a flip and a scale; the box's width in feet is printed
    beside it so the drawing has a size.
    """
    if not geojson:
        return None
    rings = _geojson_rings(geojson)
    if not rings:
        return None
    _plot, width_px, height_px, across_ft, deep_ft = _ring_plotter(rings)
    paths = [_plot(ring) for ring in rings]
    return {
        "paths": paths,
        "width": round(width_px),
        "height": round(height_px),
        "feet_across": round(across_ft),
        "feet_deep": round(deep_ft),
    }


#: The layers of a design's plan, drawn in this order (last on top).
_PLAN_LAYERS = ("envelope", "court", "lane", "drive", "room", "building")


def _plan(geojson: str | None, drawing: dict[str, Any] | None) -> dict[str, Any] | None:
    """One design's plan over the lot: the lot, the ground searched, and
    where the fit stood the building, its lane and its court (FOLLOWUPS 5).

    The same flip-and-scale as :func:`_outline`, fitted to the lot and the
    plan together -- a court that runs past the lot line on a lot too
    shallow for it is the point of the drawing, so it is kept in the box.
    """
    if not drawing or not geojson:
        return None
    lot = _geojson_rings(geojson)
    if not lot:
        return None
    lot = [[(float(x), float(y)) for x, y in ring] for ring in lot]
    layers: dict[str, list[list[list[float]]]] = {"envelope": [r for r in drawing.get("envelope") or [] if len(r) >= 3]}
    # ``drive``: the drive off the side street, where one was proven
    # (:mod:`flats.ingest.side_drive`).
    for name in ("court", "lane", "drive", "room", "building"):
        # A court whose stalls stand against the building draws the ground its
        # cars use, and leaves the corner its steps stand on (FOLLOWUPS 585).
        ring = (drawing.get("court_used") if name == "court" else None) or drawing.get(name)
        layers[name] = [ring] if ring and len(ring) >= 3 else []
    if not layers["building"]:
        return None
    normalized_layers: dict[str, list[list[tuple[float, float]]]] = {
        name: [[(float(x), float(y)) for x, y in ring] for ring in rings] for name, rings in layers.items()
    }
    every = lot + [ring for rings in normalized_layers.values() for ring in rings]
    points, width_px, height_px, _across_ft, _deep_ft = _ring_plotter(every)

    return {
        "lot": [points(r) for r in lot],
        **{name: [points(r) for r in normalized_layers[name]] for name in _PLAN_LAYERS if name != "drive" or layers[name]},
        "fits": bool(drawing.get("fits")),
        "tight": bool(drawing.get("tight")),
        # FOLLOWUPS 92: the stalls stand parallel along the back of the court
        # (named only where they do, so every other plan reads as before).
        **({"parallel": True} if drawing.get("court_kind") == "parallel" else {}),
        # FOLLOWUPS 282: the stalls stand in two facing rows on one aisle.
        **({"two_rows": True} if drawing.get("court_kind") == "two_rows" else {}),
        # FOLLOWUPS 660: the cars stand along the drive, or across its end.
        **({"drive_along": True} if drawing.get("court_kind") == "drive_along" else {}),
        **({"drive_end": True} if drawing.get("court_kind") == "drive_end" else {}),
        # FOLLOWUPS 585.
        **({"by_wall": True} if drawing.get("court_used") else {}),
        "width": round(width_px),
        "height": round(height_px),
    }


def _geojson_rings(geojson: str | None) -> list[list[list[Any]]] | None:
    if not geojson:
        return None
    try:
        shape = json.loads(geojson)
    except ValueError:
        return None
    polygons = shape.get("coordinates") or []
    if shape.get("type") == "Polygon":
        polygons = [polygons]
    return [ring for polygon in polygons for ring in polygon if len(ring) >= 3]


def _ring_plotter(
    rings: Sequence[Sequence[Sequence[float]]],
) -> tuple[Any, float, float, float, float]:
    xs = [x for ring in rings for x, _y in ring]
    ys = [y for ring in rings for _x, y in ring]
    x0, y0 = min(xs), min(ys)
    across_ft = max(xs) - x0
    deep_ft = max(ys) - y0
    span = max(across_ft, deep_ft) or 1.0
    pad = 8
    scale = (_OUTLINE_PX - 2 * pad) / span
    width_px = across_ft * scale + 2 * pad
    height_px = deep_ft * scale + 2 * pad

    def points(ring: Sequence[Sequence[float]]) -> str:
        return " ".join(f"{pad + (x - x0) * scale:.1f},{height_px - pad - (y - y0) * scale:.1f}" for x, y in ring)

    return points, width_px, height_px, across_ft, deep_ft


def _alley_coverage_rows(facts: dict[str, Any]) -> list[tuple[str, str]]:
    """Describe measured partial alley coverage as lot-page fact rows."""
    entries = facts.get("alley_coverage")
    if not isinstance(entries, list):
        return []
    rows: list[tuple[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("line"), str):
            continue
        if entry["line"] not in {"rear", "side"}:
            continue
        try:
            covered = float(entry["covered_ft"])
            line = float(entry["line_ft"])
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(covered) or not math.isfinite(line) or line <= 0 or not 0 < covered < line:
            continue
        count = entry.get("line_count")
        number = entry.get("line_number")
        line_name = entry["line"].title()
        if isinstance(count, int) and count > 1 and isinstance(number, int) and number > 0:
            line_name += f" line {number}"
        else:
            line_name += " line"
        rows.append(
            (
                f"{line_name} alley cover",
                f"{covered:,.1f} ft of {line:,.1f} ft ({covered / line:.0%}); "
                "only the covered stretch counts as alley.",
            )
        )
    return rows


#: The screen's public sewer states (flats.geom.sewer.STATES) in words.
_SEWER_SERVICE_WORDS = {
    "served": "served",
    "outside": "not served (outside every sewer district, no main of its provider in reach)",
    "street_main": "only another provider's main in its street (needs that provider's agreement)",
    "unmeasured": "not measured",
}


def _sewer_service_words(service: Any) -> str:
    """The screen's sewer reading in a line: its state, then why."""
    if not isinstance(service, dict) or not service.get("state"):
        return ""
    state = str(service["state"])
    said = _SEWER_SERVICE_WORDS.get(state, state.replace("_", " "))
    why = str(service.get("why") or "")
    return f"{said}: {why}" if why else said


def _fact_rows(facts: dict[str, Any]) -> list[tuple[str, str]]:
    """The facts the screen read, as label / value pairs a person can scan.
    Only what is present is listed; a missing fact is left out rather than
    printed as None."""

    def ft(value: Any) -> str:
        return f"{float(value):,.0f} ft" if value is not None else ""

    def sqft(value: Any) -> str:
        return f"{float(value):,.0f} sf" if value is not None else ""

    def yes(value: Any) -> str:
        return "" if value is None else ("yes" if value else "no")

    def money(value: Any) -> str:
        return f"${float(value):,.0f}" if value is not None else ""

    observed = facts.get("observed") or {}
    envelope = facts.get("envelope") or {}
    sewer = facts.get("sewer") or {}
    flood = facts.get("flood") or {}
    transit = facts.get("transit") or {}
    roll = facts.get("assessor") or {}
    condo = facts.get("condo") or {}
    unmeasured = facts.get("unmeasured") or {}
    bearings = facts.get("front_bearings_deg") or []
    rows = [
        (
            "Not measured",
            " -- ".join(
                x for x in (_said_reason(unmeasured["reason"]) if unmeasured.get("reason") else "",
                            _said_reason(f"quadfit:{unmeasured['quadfit_step']}") if unmeasured.get("quadfit_step") else "")
                if x
            ),
        ),
        ("Frontage", ft(facts.get("frontage_ft"))),
        ("Lot width", ft(facts.get("lot_width_ft"))),
        ("Lot depth", ft(facts.get("lot_depth_ft"))),
        ("Street side faces", ", ".join(f"{float(b):.0f}°" for b in bearings)),
        ("Outline quality", str(facts.get("geometry_tier") or "")),
        ("Corner lot", yes(observed.get("corner_lot"))),
        ("Alley", yes(observed.get("abuts_alley"))),
        ("Alley at the rear", yes(observed.get("alley_at_rear"))),
        ("Alley at the side", yes(observed.get("alley_at_side"))),
        ("Alley width", ft(facts.get("alley_width_ft"))),
        *_alley_coverage_rows(facts),
        ("On a cul-de-sac bulb", yes(facts.get("fronts_cul_de_sac"))),
        # Gresham measures its street setbacks from a sidewalk easement where
        # there is one, and nothing maps them: the screen takes the deepest
        # the city's standards allow (7 ft on a local street, 20 ft else).
        ("Sidewalk easement assumed (street setbacks start this far in)", ft(facts.get("sidewalk_easement_ft"))),
        ("Split between zones", yes(facts.get("split_zone"))),
        (
            "Share in this zone",
            f"{float(facts['zone_frac']) * 100:.0f}%" if facts.get("zone_frac") is not None else "",
        ),
        ("Inside the urban growth boundary", yes(facts.get("inside_ugb"))),
        ("Carries a z overlay", yes(facts.get("has_z_overlay"))),
        ("Buildable envelope", sqft(envelope.get("sqft"))),
        ("Envelope after setbacks", sqft(envelope.get("setback_sqft"))),
        ("Envelope after carving", sqft(envelope.get("carved_sqft"))),
        # No slope row: ``facts.slope`` is quadfit's stored reading (10 m on the
        # east side, about 4 ft off elsewhere: FOLLOWUPS 501, 510) and carries
        # nothing that says which lots were read again. The plan's own slope
        # line, which the colour rests on, is the only one shown.
        # The screen's own sewer reading (flats.geom.sewer), the one the
        # colour rests on; the two rows after it are quadfit's older proxy,
        # which pools only some cities' mains (fg6 leftovers, 2026-12-12).
        ("Public sewer service (what the colour uses)", _sewer_service_words(sewer.get("service"))),
        ("Public sewer", yes(observed.get("public_sewer"))),
        ("In a sewer district", yes(sewer.get("in_district"))),
        (
            "Nearest city sewer main (older measure; leaves out Clean Water Services and WES mains)",
            ft(sewer.get("main_dist_ft")),
        ),
        ("In a flood hazard area", yes(flood.get("sfha"))),
        ("In a floodway", yes(flood.get("floodway"))),
        # Portland's own flood map beside FEMA's, PCC 24.50.040 E (FOLLOWUPS 202).
        ("In Portland's 1996 flood area", yes(flood.get("pdx_1996"))),
        # Distance to transit, measured once per TriMet release. Shown, not
        # screened (Steph 2026-09-30): the pod parks four either way.
        ("Near transit: no parking can be required", _reform_said(transit.get("parking_reform")) if transit else ""),
        ("Nearest MAX / streetcar / WES station", ft(transit.get("rail_stop_ft"))),
        ("Nearest frequent bus or rail line", ft(transit.get("frequent_route_ft"))),
        ("Nearest transit stop", ft(transit.get("transit_stop_ft"))),
        # The assessor's roll, adopted from the county copy on every refresh.
        (
            "Condo",
            f"{condo['verdict']}"
            + (f" ({_said_reason(str(condo['reason']))})" if condo.get("reason") else "")
            if condo.get("verdict") and condo["verdict"] != "land"
            else "",
        ),
        ("Assessed value", money(roll.get("assessed_value"))),
        ("Real market value (land / building / total)", " / ".join(money(roll.get(k)) or "-" for k in ("land_value", "building_value", "total_value")) if any(roll.get(k) is not None for k in ("land_value", "building_value", "total_value")) else ""),
        ("Year built", str(roll["year_built"]) if roll.get("year_built") else ""),
        ("Building size", sqft(roll.get("building_sqft")) if roll.get("building_sqft") else ""),
        ("Last sale", (f"{money(roll['sale_price'])} " if roll.get("sale_price") else "") + (f"on {_roll_date(roll['sale_date'])}" if roll.get("sale_date") else "")),
        ("Property code / state class", " / ".join(str(roll[k]) for k in ("prop_code", "state_class") if roll.get(k))),
        ("Land use", str(roll["land_use"]) if roll.get("land_use") else ""),
    ]
    return [(label, value) for label, value in rows if value]


def _reform_said(reach: bool | None) -> str:
    """The state parking reform's transit reach (OAR 660-012-0440), in words.
    A "no" is only as wide as TriMet's own Frequent Service flag."""
    if reach is True:
        return "yes -- within 3/4 mile of rail or 1/2 mile of a frequent line (OAR 660-012-0440)"
    if reach is False:
        return "no -- beyond TriMet's rail and frequent lines"
    return "too close to the line to say"


def _roll_date(value: Any) -> str:
    """RLIS's ``YYYYMMDD`` sale date as ``YYYY-MM-DD``; anything else as it came."""
    text = str(value).strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text


async def _lot_decisions(session: DBSession, county: str, tlid: str) -> list[dict[str, Any]]:
    """A person's standing decisions about this lot, newest first, each with
    the "look again" mark promotion sets when the ground under it moved
    (``review_decisions.needs_rereview_*``, migration 0134). The decision
    stands until a person supersedes it; the mark says it was made about
    different ground."""
    rows = await session.execute(
        select(FlatsReviewDecision)
        .where(
            FlatsReviewDecision.county == county,
            FlatsReviewDecision.tlid == tlid,
            FlatsReviewDecision.superseded_at.is_(None),
        )
        .order_by(FlatsReviewDecision.decided_at.desc(), FlatsReviewDecision.id.desc())
    )
    out = []
    for d in rows.scalars():
        out.append(
            {
                "id": d.id,
                "design": d.design_key or "either design",
                "check": _check_words(d.check_code),
                "verdict": d.verdict,
                "badge": _BADGE.get(d.verdict, "badge-gray"),
                "reason": d.reason,
                "decided_at": d.decided_at.strftime("%Y-%m-%d") if d.decided_at else "",
                "look_again": d.needs_rereview_snapshot_id is not None,
                "look_again_why": d.needs_rereview_reason or "",
                "look_again_snapshot": d.needs_rereview_snapshot_id,
            }
        )
    return out


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def _run_law_on(run: FlatsRun | None) -> date | None:
    """The date whose law a run applied: the bridge records it (``law_on`` in
    its meta, carried into the run's params); an older run is taken at the
    Oregon date it started."""
    if run is None:
        return None
    pinned = (run.params or {}).get("law_on")
    if pinned:
        try:
            return date.fromisoformat(str(pinned))
        except ValueError:
            pass
    if run.started_at is None:
        return None
    try:
        from zoneinfo import ZoneInfo

        return run.started_at.astimezone(ZoneInfo("America/Los_Angeles")).date()
    except Exception:  # noqa: BLE001 -- no tz database: the stored instant's own date
        return run.started_at.date()


def _law_changes(
    layer_id: str, zone: str | None, *, run_on: date | None = None, today: date | None = None
) -> list[dict[str, Any]]:
    """The adopted changes to a lot's zone, said against today and the run shown.

    The corpus is read as written (:func:`_layers`), so every amendment is
    still on the zone whatever the date; whether it is in force is decided
    here, against the same Oregon date the screens use. A run that started
    before an amendment took effect screened under the old text, and the page
    says so rather than letting its colour read as the new law's answer.
    """
    layer = _layers().get(layer_id or "")
    block = layer.zones.get(zone or "") if layer is not None else None
    if block is None or not block.amended:
        return []
    on = law_on(today)
    out = []
    for a in block.amended:
        if not a.in_force(on):
            status = "pending"
            words = (
                f"Adopted {_day(a.adopted)}; takes effect {_day(a.effective)}. "
                "Until then this zone screens under the code as printed, and the first run "
                "on or after that date screens it under the change."
            )
        elif run_on is not None and run_on < a.effective:
            status = "arrived"
            words = (
                f"In force since {_day(a.effective)}. The run shown started before then and "
                "screened this lot under the old text; the next run screens it under the change."
            )
        else:
            status = "applied"
            words = f"In force since {_day(a.effective)}, and the run shown screened this lot under it."
        out.append(
            {
                "id": a.id,
                "label": a.label,
                "effect": a.effect,
                "status": status,
                "words": words,
                "url": a.prov.url,
                "cite": a.prov.cite,
            }
        )
    return out


async def _lot_view(
    session: DBSession,
    county: str,
    tlid: str,
    chosen: FlatsRun | None,
    plans: bool = True,
) -> tuple[FlatsLot, str | None, float | None, float | None, dict[str, Any]] | None:
    """The lot as the chosen run read it, with its card; None when the lot is
    unknown. The lot page and the JSON lookup both read it here."""
    county, tlid = _no_nul(county), _no_nul(tlid)
    # The lot as the chosen run read it: a run's results point at the lot
    # rows of the county copy it screened, so the row is looked up in that
    # copy. A run that names no copy falls back to the newest row for the id.
    stmt = select(
        FlatsLot,
        func.ST_AsGeoJSON(FlatsLot.geom),
        func.ST_Y(FlatsLot.centroid),
        func.ST_X(FlatsLot.centroid),
    ).where(FlatsLot.county == county, FlatsLot.tlid == tlid)
    if chosen is not None and chosen.snapshot_id is not None:
        stmt = stmt.where(FlatsLot.snapshot_id == chosen.snapshot_id)
    else:
        stmt = stmt.order_by(FlatsLot.snapshot_id.desc()).limit(1)
    found = (await session.execute(stmt)).first()
    if found is None:
        return None
    lot, geojson, lat, lon = found
    results: list[dict[str, Any]] = []
    if chosen is not None:
        rows = await session.execute(
            select(FlatsLotResult)
            .where(FlatsLotResult.run_id == chosen.id, FlatsLotResult.lot_id == lot.id)
            .order_by(FlatsLotResult.design_key)
        )
        cite_of = _cite_resolver(lot, chosen)
        results = [_result_card(r, cite_of, lot.tlid) for r in rows.scalars()]
        if plans:
            for r in results:
                r["plan"] = _plan(geojson, r["drawing"])
        # What the stored row leaves unsaid (FOLLOWUPS 599).
        strip = flats_lot_words.behind_strip(lot.tlid)
        for r in results:
            flats_lot_words.say_lane(r["flags"], geojson, lot.jurisdiction)
            if strip:
                flats_lot_words.say_strip(r)
            r["way_in"] = flats_lot_words.way_in(r)
    ranks = [_COLOURS.index(r["colour"]) if r["colour"] in _COLOURS else len(_COLOURS) for r in results]
    verdicts = [_COLOURS.index(r["verdict"]) if r["verdict"] in _COLOURS else len(_COLOURS) for r in results]
    price = _price_params("", "")
    price["as_of"] = await _county_as_of(session, lot.snapshot_id)
    open_marks = await _tree_mark_rows(session, [lot.id], open_only=True)
    card = _lot_row(
        lot, min(verdicts) if verdicts else 2, min(ranks) if ranks else 2, results, price,
        await session.get(FlatsLotVacant, lot.id),
        # An open tree mark takes the lot out of GREEN, and a second building with it.
        None if open_marks.get(lot.id) else await session.get(FlatsLotHomes, lot.id),
        await session.get(FlatsLotPrice, lot.id),
    )
    _apply_tree_mark(card, next(iter(open_marks.get(lot.id, [])), None))
    card["price"]["homes_words"] = _price_homes_words(card)
    return lot, geojson, lat, lon, card


def _quadfit_words(quadfit: Mapping[str, Any]) -> dict[str, Any]:
    """Keep the county result intact while saying its codes on the lot page."""
    out = dict(quadfit)
    for key in ("binding_constraint", "policy_exclusion", "layout_method"):
        if out.get(key):
            out[key] = _check_words(str(out[key]))
    # The county map gives a lot it stopped on before the parking step -1 cars, "not_evaluated".
    cars = out.get("stalls_provided")
    if out.get("parking_tier") == "not_evaluated" or (isinstance(cars, (int, float)) and cars < 0):
        out.update(stalls_provided=None, parking_tier=None, parking_unread=True)
        if str(quadfit.get("layout_method") or "") in ("", "none", "not_evaluated"):
            out["layout_method"] = None
    return out


@router.get("/flats/lots/{county}/{tlid:path}", response_class=HTMLResponse)
async def flats_lot(
    request: Request,
    session: DBSession,
    county: str,
    tlid: str,
    run: int | None = Query(None),
) -> HTMLResponse:
    county, tlid = _no_nul(county), _no_nul(tlid)
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    runs = await _runs(session)
    chosen = _chosen_run(runs, run)
    refresh = await _refresh(session)
    view = await _lot_view(session, county, tlid, chosen)
    if view is None:
        ctx = {
            **_base_ctx(user, dedup_count, "flats_lots", conflicts_count=conflicts_count),
            **_lots_ctx(runs, chosen),
            "refresh": refresh,
            "counts": {"verdict": {}, "if_signed": {}, "lots": 0},
            "lots": [],
            # Only the one lot was looked for; the list itself was never read.
            "list_state": "not_asked",
            "zones": [],
            "pages": 0,
            "missing": f"{county} {tlid}",
        }
        return templates.TemplateResponse(request, "flats_lots.html", ctx, status_code=404)
    lot, geojson, lat, lon, card = view
    facts = lot.facts or {}
    occupancy = await _lot_occupancy(session, lot.id)
    church = await _lot_church(session, lot.id)
    church_read = await _church_read(session, lot.snapshot_id)
    tree_marks = (await _tree_mark_rows(session, [lot.id], open_only=False)).get(lot.id, [])
    return templates.TemplateResponse(
        request,
        "flats_lot.html",
        {
            **_base_ctx(user, dedup_count, "flats_lots", conflicts_count=conflicts_count),
            **_lots_ctx(runs, chosen),
            "refresh": refresh,
            "lot": card,
            "law_changes": _law_changes(
                lot.jurisdiction, lot.zone, run_on=_run_law_on(chosen)
            ),
            "decisions": await _lot_decisions(session, county, tlid),
            "flag_history": await _flag_history(session, county, tlid),
            "tree_marks": tree_marks,
            "open_tree_mark": next((mark for mark in tree_marks if mark["open"]), None),
            # What partials/flats_lot_marks.html needs when included on the full page.
            "user": user,
            "lot_id": lot.id,
            "county": lot.county,
            "tlid": lot.tlid,
            "run_id": chosen.id if chosen else 0,
            "facts": _fact_rows(facts),
            "net_land": _net_land(lot),
            "occupancy": occupancy,
            # Church land and the on-hold marker (FOLLOWUPS 293): never a colour.
            "church": church,
            "on_hold": _lot_hold(lot.area_sqft, occupancy, church, church_read=church_read),
            # The type of owner, never a name (FOLLOWUPS 620): never a colour.
            "owner_words": await _lot_owner_words(session, lot.id),
            # New homes the city's permits show (FOLLOWUPS 635): never a colour.
            "new_homes": _new_homes(await session.get(FlatsLotNewHomes, lot.id)),
            "soil": await _lot_soil(session, lot.id),
            "quadfit": _quadfit_words(facts.get("quadfit") or {}),
            "quadfit_jurisdiction": facts.get("quadfit_jurisdiction") or "",
            # Mapped ground hazards (FOLLOWUPS 198): notes, never a colour.
            "hazards": await flats_hazards.lot_hazards(session, lot),
            # Frost depth for the lot's place (FOLLOWUPS 197): a note, never a colour.
            "frost": describe_frost(lot.jurisdiction, lot.county),
            # The foundation model, priced now (FOLLOWUPS 209): a note, never a colour.
            "foundation": await flats_foundation.lot_foundation(
                session, lot.county, lot.tlid, drawing=flats_foundation.drawn_ring(card["results"])
            ),
            "outline": _outline(geojson),
            "lat": lat,
            "lon": lon,
            "source": facts.get("source") or "",
        },
    )


def _teammate(user: Any) -> bool:
    """An approved member of an org. The onboarding guard lets HTMX requests
    through, so a pending sign-up must be refused here, not there."""
    return (
        user is not None
        and user.org_id is not None
        and user.membership_status != MembershipStatus.PENDING
    )


async def _lot_mark_target(
    session: DBSession, county: str, tlid: str, run_id: int, lot_id: int
) -> tuple[FlatsLot, FlatsRun | None]:
    county, tlid = _no_nul(county), _no_nul(tlid)
    chosen = _chosen_run(await _runs(session), run_id or None)
    view = await _lot_view(session, county, tlid, chosen, plans=False)
    if view is None or view[0].id != lot_id:
        raise HTTPException(status_code=404, detail="Lot not found in the selected run")
    return view[0], chosen


async def _tree_marks_partial(
    request: Request,
    session: DBSession,
    lot: FlatsLot,
    run_id: int,
    user: Any,
    *,
    error: str = "",
    note: str = "",
) -> HTMLResponse:
    marks = (await _tree_mark_rows(session, [lot.id], open_only=False)).get(lot.id, [])
    return templates.TemplateResponse(
        request,
        "partials/flats_lot_marks.html",
        {
            "lot_id": lot.id,
            "county": lot.county,
            "tlid": lot.tlid,
            "run_id": run_id,
            "tree_marks": marks,
            "open_tree_mark": next((mark for mark in marks if mark["open"]), None),
            "user": user,
            "error": error,
            "note": note,
        },
    )


@router.post("/ui/flats/lot-marks", response_class=HTMLResponse)
async def flats_lot_mark_add(
    request: Request,
    session: DBSession,
    lot_id: int = Form(...),
    county: str = Form(...),
    tlid: str = Form(...),
    run: int = Form(0),
    note: str = Form(""),
) -> HTMLResponse:
    user = await _get_user(session, request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to mark this lot")
    if not _teammate(user):
        raise HTTPException(status_code=403, detail="Only approved teammates can mark lots")
    lot, chosen = await _lot_mark_target(session, county, tlid, run, lot_id)
    target_run_id = chosen.id if chosen else 0
    note = _no_nul(note).strip()
    if not note:
        return await _tree_marks_partial(
            request, session, lot, target_run_id, user, error="Add a note about the trees.", note=note
        )
    if len(note) > 2000:
        return await _tree_marks_partial(
            request, session, lot, target_run_id, user, error="The note must be 2,000 characters or fewer.", note=note
        )
    lot_id_for_conflict = lot.id
    session.add(
        FlatsLotMark(
            lot_id=lot_id_for_conflict,
            kind="trees",
            note=note,
            created_by=user.id,
        )
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        original: BaseException | None = exc.orig
        constraint = None
        while original is not None and constraint is None:
            constraint = getattr(original, "constraint_name", None) or getattr(
                getattr(original, "diag", None), "constraint_name", None
            )
            original = original.__cause__
        if constraint != "uq_flats_lot_marks_open":
            raise
        lot = await session.get(FlatsLot, lot_id_for_conflict)
        if lot is None:
            raise HTTPException(status_code=404, detail="Lot no longer exists")
        return await _tree_marks_partial(
            request,
            session,
            lot,
            target_run_id,
            user,
            error="An open trees mark already exists for this lot.",
            note=note,
        )
    response = await _tree_marks_partial(request, session, lot, target_run_id, user)
    # The mark changes the lot's colour, reasons and result cards above the panel: reload them all.
    response.headers["HX-Refresh"] = "true"
    return response


@router.post("/ui/flats/lot-marks/{mark_id}/clear", response_class=HTMLResponse)
async def flats_lot_mark_clear(
    request: Request,
    session: DBSession,
    mark_id: int,
    lot_id: int = Form(...),
    county: str = Form(...),
    tlid: str = Form(...),
    run: int = Form(0),
    clear_note: str = Form(""),
) -> HTMLResponse:
    user = await _get_user(session, request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to clear this lot mark")
    if not _teammate(user):
        raise HTTPException(status_code=403, detail="Only approved teammates can clear lot marks")
    lot, chosen = await _lot_mark_target(session, county, tlid, run, lot_id)
    target_run_id = chosen.id if chosen else 0
    clear_note = _no_nul(clear_note).strip()
    if len(clear_note) > 2000:
        return await _tree_marks_partial(
            request,
            session,
            lot,
            target_run_id,
            user,
            error="The clear note must be 2,000 characters or fewer.",
        )
    mark = await session.scalar(
        select(FlatsLotMark).where(
            FlatsLotMark.id == mark_id,
            FlatsLotMark.lot_id == lot.id,
            FlatsLotMark.kind == "trees",
            FlatsLotMark.cleared_at.is_(None),
        )
    )
    if mark is None:
        raise HTTPException(status_code=404, detail="Open trees mark not found")
    mark.cleared_by = user.id
    mark.cleared_at = datetime.now(timezone.utc)
    mark.clear_note = clear_note or None
    await session.commit()
    response = await _tree_marks_partial(request, session, lot, target_run_id, user)
    # The mark changes the lot's colour, reasons and result cards above the panel: reload them all.
    response.headers["HX-Refresh"] = "true"
    return response


@router.get("/flats/{layer_id:path}", response_class=HTMLResponse)
async def flats_layer(request: Request, session: DBSession, layer_id: str) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    layer = _layers().get(layer_id.strip("/"))
    if layer is None:
        return templates.TemplateResponse(
            request,
            "flats_rules.html",
            {
                **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
                "summaries": [_layer_summary(x) for _, x in sorted(_layers().items())],
                "totals": {},
                "missing": layer_id,
            },
            status_code=404,
        )
    decided = await _decisions(session, layer.layer)
    rows = _value_rows(layer)
    for row in rows:
        seen = decided.get((row["zone"], row["field"], row["when"]))
        stands = _stands(seen, row["mark"])
        row["decision"] = seen.verdict if stands else ""
        row["decided_by"] = seen.reviewer if stands else ""
        row["pending"] = bool(stands and seen.exported_at is None)
        row["restated"] = bool(seen and not stands)
    return templates.TemplateResponse(
        request,
        "flats_layer.html",
        {
            **_base_ctx(user, dedup_count, "flats", conflicts_count=conflicts_count),
            "layer": _layer_summary(layer),
            "notes": layer.notes,
            "documents": [
                {"url": doc.url, "title": doc.title, "id": doc.id} for doc in layer.code
            ],
            "rows": rows,
        },
    )


def _shown(ref: str) -> str:
    """The code text a card displayed, rebuilt from its citation.

    Rebuilt rather than posted back, for the same reason the number is: what
    the browser sends is an address and an opinion, and evidence that arrives
    from the browser is evidence somebody could have written. Stored verbatim
    so a note stays readable months later, by someone who was not there, after
    the document has been re-fetched and every line in it has moved.

    Every range the citation names, each with its own context -- the same
    rendering :func:`_cited_lines` gives the card. This used to take the hull
    from :func:`_span` and draw one window across it, which is the thing the
    :func:`_ranges` docstring warns about in as many words: for Wilsonville's
    ``#L572-L574,L8314,L8318`` the hull is seven thousand seven hundred lines,
    six of them cited. So the column that exists to say "this is what the
    reviewer was looking at" held most of a municipal code, and a reader
    checking a signature months later would have had to find the six lines
    themselves -- which is the work the column was recording them to save.

    It also put text on screen that no card ever showed. That is how this
    surfaced: seven thousand unread lines of Wilsonville swept up two glyphs
    pypdf could not decode, and Postgres refuses a NUL byte inside text, so
    signing those two cards failed outright with an encoding error naming a
    roofing-materials table nobody had cited.
    """
    return "\n".join(
        f"{line['n']:>6}  {line['text']}" for line in _cited_lines(ref)[0]
    )


def _mark(layer_id: str, zone: str, field: str, when: str, number: Any) -> str:
    """The fingerprint of exactly what a reviewer was looking at.

    The conditions come off the number itself, never off the address. A band
    token is "lot_sqft:>10000+", so the "+" that joins a key into an address
    also occurs inside one, and splitting it back apart does not always return
    what went in. Rebuilding a fingerprint from a lossy round trip would make a
    verdict stop matching the value it was just recorded against — the item
    would resurface as changed the moment it was signed.
    """
    return fingerprint(
        layer_id,
        zone,
        field,
        number.value,
        cite=number.prov.cite,
        quote=number.prov.quote,
        when=getattr(number, "key", ()),
    )


@router.post("/ui/flats/sign", response_class=HTMLResponse)
async def flats_sign(
    request: Request,
    session: DBSession,
    layer_id: str = Form(...),
    zone: str = Form(...),
    field: str = Form(...),
    when: str = Form(""),
    verdict: str = Form(...),
    note: str = Form(""),
    ref: str = Form(""),
    shape: str = Form(""),
    anchor: str = Form(""),
) -> HTMLResponse:
    """Record what a reviewer decided about one number, and why.

    The value, citation, quote and the code text that was on screen are all
    read from the server's own copies rather than from the form. What the
    browser sends is an address and an opinion; if it could send the evidence
    as well, a signature could be recorded over text nobody displayed.
    """
    note = _no_nul(note)
    ref = _no_nul(ref)
    user = await _get_user(session, request)
    layer = _layers().get(layer_id.strip("/"))
    number = _number(layer, zone, field, when) if layer else None

    def refused(why: str, *, keep: str = "") -> HTMLResponse:
        """The same refusal in whichever shape asked for it.

        The bar hands back the note the reviewer was in the middle of writing.
        Losing it is how a reviewer learns to click Confirm instead.
        """
        if shape == "bar":
            return templates.TemplateResponse(
                request,
                "partials/flats_verdict_bar.html",
                {
                    "chain": {"layer_id": layer_id.strip("/"), "zone": zone, "field": field},
                    "decision": {"verdict": "", "by": "", "pending": False, "restated": False},
                    "error": why,
                    "note": keep,
                    "note_open": verdict in _NEEDS_NOTE,
                },
                status_code=400,
            )
        if shape == "row":
            # The row hands back the whole control, not a verdict badge. A
            # refusal that swapped in a one-line message would take the note
            # box away at the moment the reviewer is being told to write one.
            return templates.TemplateResponse(
                request,
                "partials/flats_row_verdict.html",
                {
                    "chain": {
                        "layer_id": layer_id.strip("/"),
                        "zone": zone,
                        "field": field,
                        "when": when,
                        "anchor": anchor,
                    },
                    "row": {"decision": "", "pending": False},
                    "error": why,
                    "note": keep,
                    "note_open": verdict in _NEEDS_NOTE,
                },
                status_code=400,
            )
        return templates.TemplateResponse(
            request,
            "partials/flats_decision.html",
            {"row": {"decision": "", "pending": False}, "error": why},
            status_code=400,
        )

    if number is None or verdict not in _VERDICTS:
        return refused("not a value we hold")
    if verdict in _NEEDS_NOTE and not note.strip():
        return refused(
            "say what is wrong with it — a bare rejection is not actionable", keep=note
        )

    session.add(
        FlatsRuleSignature(
            layer=layer.layer,
            zone=zone,
            field=field,
            when_key=when,
            value=number.value,
            cite=number.prov.cite,
            quote=number.prov.quote or "",
            verdict=verdict,
            note=note[:2000],
            reviewer=(user.email or str(user.id))[:80],
            reviewer_user_id=user.id,
            shown=_shown(ref or number.prov.quote or ""),
            shown_ref=ref or number.prov.quote or "",
            fingerprint=_mark(layer.layer, zone, field, when, number),
        )
    )
    await session.commit()
    if shape == "bar":
        return templates.TemplateResponse(
            request,
            "partials/flats_verdict_bar.html",
            {
                "chain": {"layer_id": layer.layer, "zone": zone, "field": field},
                "decision": {
                    "verdict": verdict,
                    "by": user.email,
                    "pending": verdict in _NEEDS_NOTE,
                    "restated": False,
                },
                "error": "",
                "note": "",
                "said": _SAID.get(verdict, ""),
            },
        )
    if shape == "row":
        return templates.TemplateResponse(
            request,
            "partials/flats_row_verdict.html",
            {
                "chain": {
                    "layer_id": layer.layer,
                    "zone": zone,
                    "field": field,
                    "when": when,
                    "anchor": anchor,
                },
                "row": {"decision": verdict, "pending": True},
                "error": "",
                "note": "",
                "said": _SAID.get(verdict, ""),
            },
        )
    return templates.TemplateResponse(
        request,
        "partials/flats_decision.html",
        {
            "row": {
                "decision": verdict,
                "decided_by": user.email,
                "pending": True,
                "zone": zone,
                "field": field,
                "when": when,
            },
            "layer_id": layer.layer,
            "error": "",
        },
    )


def _cited_lines(ref: str) -> tuple[list[dict[str, Any]], str]:
    """The stored text a citation points at, with a few lines either side.

    The surrounding lines are the point. A setback read off a table row means
    one thing under the heading above it and another under the footnote below,
    and a reviewer shown the row alone cannot tell which.

    Returns the lines and an error message; never both.
    """
    store = _store()
    path = ref.partition("#L")[0]
    if path not in _known_documents():
        return [], "no such stored document"

    # Every range the citation names, each with its own context, rather than
    # one window covering the lot. Parsed on "," first: splitting only on "-"
    # raised on int("875,4408") and reported the citation as unresolvable,
    # which is what a reviewer saw on every citation naming three stretches.
    spans = _ranges(ref)
    try:
        whole = store.load(path).text.splitlines()
        quoted = "" if spans else store.quote(ref)
    except (ProvenanceError, ValueError, OSError):
        # The reason is not shown: the reference is user-supplied, and an
        # error carrying a filesystem path back to the browser answers
        # questions about the server that a review page has no business
        # answering.
        return [], "this citation does not resolve to stored text"

    if not spans:
        return [_line(0, quoted, True)], ""

    wanted: set[int] = set()
    for first, last in spans:
        wanted.update(range(max(first - _CONTEXT, 1), min(last + _CONTEXT, len(whole)) + 1))
    # The line numbers jump where a stretch was skipped, which is the honest
    # rendering: the reader can see that what is between them was not cited.
    return [
        _line(n, whole[n - 1], any(a <= n <= b for a, b in spans))
        for n in sorted(wanted)
    ], ""


@router.get("/ui/flats/book", response_class=HTMLResponse)
async def flats_book_view(
    request: Request,
    session: DBSession,
    ref: str = Query(...),
    page: int = Query(1, ge=1, le=100000),
) -> HTMLResponse:
    """The embedded viewer for one citation, swapped in when a reviewer asks.

    On demand rather than on load: a review queue is twenty-five cards, and
    twenty-five embedded books is forty megabytes nobody asked for.
    """
    await _get_user(session, request)
    document = ref.partition("#L")[0]
    if document not in _known_documents():
        return HTMLResponse("", status_code=404)
    index = page_map.read(_store(), document)
    return templates.TemplateResponse(
        request,
        "partials/flats_book.html",
        {
            "document": document,
            "page": page,
            "pages": len(index.pages) if index else 0,
            "url": _store().load(document).url,
        },
    )


@router.get("/ui/flats/quote", response_class=HTMLResponse)
async def flats_quote(request: Request, ref: str = Query(...)) -> HTMLResponse:
    """One citation's stored text, fetched on demand from the rules table."""
    lines, error = _cited_lines(ref)
    return templates.TemplateResponse(
        request,
        "partials/flats_quote.html",
        {
            "ref": ref,
            "error": error,
            "lines": lines,
            "path": ref.partition("#L")[0],
        },
    )
