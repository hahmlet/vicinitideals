"""Rule value model — every encoded number carries its own proof.

The unit of encoding is a :class:`Value`, not a bare scalar. A value knows the
code clause it came from, the URL and quoted excerpt backing it, when that text
was retrieved, and whether a human has confirmed it. Provenance survives
resolution (see :mod:`flats.rules.resolver`) so a lot detail page can name the
layer and the code section behind every threshold it displays.

Two authoring forms, both valid:

.. code-block:: yaml

    # full — value carries its own citation
    setback_front_ft:
      value: 10
      cite: "PCC 33.110.220, Table 110-4"
      url: "https://www.portland.gov/code/33/100s/110"
      quote: provenance/or/multnomah/portland/33.110-t110-4.txt#L42-L48
      retrieved: 2026-08-12
      status: verified
      reviewer: sjk
      reviewed: 2026-08-14

    # shorthand — inherits the zone's cite_default, status defaults to draft
    setback_side_ft: 5

Shorthand plus ``cite_default`` is what keeps the format writable; per-value
override is what keeps it auditable. Both are required.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Collection, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic import GetCoreSchemaHandler
from pydantic_core import core_schema

from flats.rules.conditions import condition
from flats.rules.net_area import NetArea
from flats.rules.fields import (
    ACRE_PER_DWELLING_FIELDS,
    ACRE_STATED_FIELDS,
    BEARING_FIELDS,
    HEIGHT_RATIO_FIELDS,
    MEASURED_ON_FIELDS,
    PARKING_TOTAL_FIELDS,
    PER_DWELLING_FIELDS,
    PER_UNIT_AREA_FIELDS,
    STEP_BACK_FIELDS,
    FieldDef,
    field,
)


class Status(str, enum.Enum):
    """Encoding lifecycle. Only ``verified`` is trusted by the screen."""

    #: Extraction output. Loadable, never trusted.
    draft = "draft"
    #: Hand-entered but not yet confirmed against the quoted text.
    encoded = "encoded"
    #: A human confirmed the value against its quote.
    verified = "verified"
    #: Was verified; the source text hash has since changed.
    stale = "stale"
    #: A human read it against its quote and said no. Not `draft`: draft is
    #: nobody has looked, and this is somebody looked and disagreed, which is
    #: a different queue and strictly more information. Lifts on its own when
    #: the value changes -- see flats/encode/dispute.py.
    disputed = "disputed"

    @property
    def trusted(self) -> bool:
        return self is Status.verified



#: What a reviewer decided about a cross-reference, as a word rather than an
#: essay.
#:
#: The vocabulary is not invented. Seventeen references had been read and ruled
#: by hand before this existed, in prose, and every one of them turns out to be
#: one of these seven shapes -- manufactured homes in a mobile home park, a
#: conditional-use path a permitted-outright use never takes, an exemption list
#: that can only narrow, a chapter the state already caps below what we screen.
#: Writing the shape down is what lets the queue be counted, filtered and
#: revisited; the prose beside it is what lets it be understood.
#:
#: ``read`` is the untagged legacy state, and it is deliberately in the list
#: rather than silently allowed: a ruling that predates the vocabulary is a
#: ruling nobody has classified, and that is a fact about the queue worth being
#: able to see.
CROSSREF_OUTCOMES: dict[str, str] = {
    "fetch": "Get it — it can change a number we screen on",
    "other_building": "Different building",
    "other_path": "A branch we never take",
    "narrows_only": "Can only narrow, never add",
    "preempted": "State law already caps it",
    "procedure": "A process — no number in it",
    "later": "Only matters if we change the building",
    "misread": "Not a reference — a table cell read as one",
    # Added 2026-09-02, reading Portland's Title 11. A tenth shape, and the
    # first one that is not about whether a rule REACHES this building: it
    # reaches, it is full of numbers, and every one of them discharges in cash.
    # 11.50.040 requires a fourplex site to keep a third of its 12-inch trees
    # and every 20-inch tree, then says "Each tree not preserved and protected
    # may be removed" on payment of a fee; 11.50.050 sets a required tree area
    # of 40 percent of the site, then credits a payment in lieu at the rate of
    # one medium tree with no cap anywhere in the chapter. Calling that
    # `procedure` would be false -- there are real numbers -- and calling it
    # `narrows_only` would be worse. It belongs in the pro forma, not the
    # envelope.
    "fee_in_lieu": "Satisfiable by payment — costs money, not ground",
    # Added 2026-11-08 (FOLLOWUPS 105), reading Portland's 33.248. An eleventh
    # shape: the chapter reaches the pod and is full of numbers, and every
    # number says what fills ground some other section has already sized --
    # plants per linear foot, a fence 6 feet high, a berm 4 to 6 feet tall.
    # The width of a landscaped strip is stated by the section that cites
    # 33.248, never by 33.248. `procedure` would be false (there are
    # numbers) and `narrows_only` would be wrong (it narrows nothing).
    "design": "Specifies what fills ground already sized elsewhere — takes none",
    "read": "Read and ruled before the outcomes existed",
}

#: The outcomes that close a row. ``fetch`` and ``later`` do not: one is work
#: ordered and the other is work deferred, and a queue that hid either would be
#: reporting a decision as a disposal.
CROSSREF_CLOSED = frozenset(CROSSREF_OUTCOMES) - {"fetch", "later"}


#: What a reviewer can answer in each of the four reading queues, and the words
#: the button carries. Keyed by queue rather than flattened into one vocabulary,
#: and that keying is the whole design: a screen offering every outcome anybody
#: has ever needed is a screen where the reviewer re-reads the vocabulary before
#: each card. One queue asks one question and shows one row of buttons.
#:
#: The order inside each queue is the order the buttons are drawn, commonest
#: answer first, so the hand learns the position.
READING_OUTCOMES: dict[str, dict[str, str]] = {
    "missed": {
        "duplicate": "Same number — our reader missed it",
        "encode": "Different — encode this one",
        "not_here": "Doesn't apply here",
    },
    "condition": {
        "applies": "Applies to our pod",
        "never": "Never applies",
        "cant_tell": "Depends on the site — we can't tell yet",
    },
    "chapter": {
        "nothing_here": "Nothing for us here",
        "read_it": "Read it — queue for encoding",
    },
    "nofield": {
        "other_building": "Different building or use",
        "other_stage": "Different stage",
        "design": "Design standard — not modelled",
        "not_a_statement": "Not a statement",
        "need_a_field": "We need a field for this",
    },
}

#: Every reading outcome, whichever queue offers it. Two queues can name the
#: same shape and must mean the same thing by it.
READING_ALL: dict[str, str] = {
    key: why for queue in READING_OUTCOMES.values() for key, why in queue.items()
}

#: The outcomes that close a card. The rest are work ordered, work deferred, or
#: a question handed to somebody else, and a queue that hid them would be
#: reporting a decision as a disposal -- the same rule as ``CROSSREF_CLOSED``.
#:
#: ``cant_tell`` is the one worth naming. It is not a dodge and not a failure:
#: it says the number turns on a site fact nothing measures -- transit, corner,
#: alley, sewer, slope -- which is a real finding that belongs in the
#: unmeasured-facts list, where data can answer it later and reading never
#: will.
READING_CLOSED = frozenset(READING_ALL) - {
    "encode",
    "applies",
    "cant_tell",
    "read_it",
    "need_a_field",
}


#: What a decision asks somebody to *do*, and what kind of doing it is.
#:
#: Deliberately not the same list as "what leaves the card open". Those are two
#: questions and one outcome answers them differently: ``not_a_statement``
#: closes the card -- the reviewer is right and it will not come back to them
#: -- and still orders work, because a wrapped line or a metes-and-bounds
#: description reaching this ledger is our extractor's bug and Oregon has
#: nothing to do with it.
#:
#: An outcome absent here asks for nothing, which is most of them, and is what
#: makes this list worth printing at all.
#:
#: Order is cost of being wrong, heaviest first. A number the code contradicts
#: is live in production and scoring lots today; a line our extractor mangled
#: is a tidying job.
READING_WORK: dict[str, str] = {
    "encode": "Encode this — the code says something we do not hold",
    "applies": "Encode this condition — it applies to our pod",
    "need_a_field": "The model has nowhere to put this",
    "read_it": "Open this chapter — nothing in it has ever been read",
    # Not automatable, and worth saying why. ``flats.rules.caps`` hangs an
    # unmeasured fact on a (zone, field) pair so the screen returns UNKNOWN
    # instead of GREEN; a reading card names fields but never zones, because
    # a section of code is not addressed to one. Somebody has to say which
    # zones it reaches. Until they do the condition is read and inert, which
    # is the state this list exists to make visible.
    "cant_tell": "Register the site fact it turns on — nothing measures it yet",
    "not_a_statement": "Our extractor produced this, not Oregon",
}

#: The same, for the crossref queue. ``fetch`` is a document to go and get;
#: ``later`` is work deliberately deferred, and printing it beside the live
#: work is what keeps "deferred" from quietly becoming "forgotten".
CROSSREF_WORK: dict[str, str] = {
    "fetch": "Fetch this document — it can change a number we screen on",
    "later": "Deferred — only matters if we change the building",
}


#: What a word means *here*, keyed by what we know about it already.
#:
#: Keyed by standing rather than by queue, for the same reason
#: ``READING_OUTCOMES`` is keyed by queue: one screen, one question, one row of
#: buttons. The three standings are three different questions and share no
#: answer. "Means what we assumed" is meaningless where the code says nothing,
#: and "the code is quiet" is a claim nobody can make about a glossary they
#: have not opened.
#:
#: See :mod:`flats.encode.words`.
WORD_OUTCOMES: dict[str, dict[str, str]] = {
    "defined": {
        "matches": "Means what we assumed",
        "differs": "Measured differently here — re-read our numbers",
        "not_binding": "Doesn't move a number we hold",
        "needs_test": "Needs a per-city test",
        "cant_tell": "Turns on a site fact nothing measures",
    },
    "silent": {
        "silent_safe": "Quiet, and the ordinary meaning is safe",
        "silent_gap": "Quiet, and that is a gap",
        "elsewhere": "Defined elsewhere in this code — go and find it",
    },
    "unread": {
        "find_glossary": "Nobody has read this city's definitions — go and get them",
        "no_glossary": "This code has no definitions chapter",
    },
    # A word a section defines again, differently from the main chapter
    # (FOLLOWUPS 222-28). Its own answers, as every standing has: the question
    # is whether the section's meaning moves a number we hold.
    "local": {
        "local_not_binding": "The local meaning doesn't move a number we hold",
        "local_same": "The local meaning is what we assumed",
        "local_differs": "Measured differently in that section — re-read our numbers there",
        "local_cant_tell": "Turns on a site fact nothing measures",
    },
}

WORD_ALL: dict[str, str] = {
    key: why for standing in WORD_OUTCOMES.values() for key, why in standing.items()
}

#: The outcomes that close a word. ``no_glossary`` closes because it is a
#: finding about the code and there is nothing left to go and get; ``silent_gap``
#: does not, because deciding what the screen should assume in the absence of a
#: definition is a decision nobody has made yet.
WORD_CLOSED = frozenset(WORD_ALL) - {
    "differs",
    "needs_test",
    "cant_tell",
    "silent_gap",
    "elsewhere",
    "find_glossary",
    "local_differs",
    "local_cant_tell",
}

#: Ordered by cost of being wrong. ``differs`` is first because it is the only
#: one that says numbers *already in production* are measured against the wrong
#: thing; everything under it is a question still open rather than an answer
#: already wrong.
WORD_WORK: dict[str, str] = {
    "differs": "Re-read every number this word measures — the city measures it differently",
    "needs_test": "The screen needs a per-city test for this word",
    "silent_gap": "The code never defines this — decide what the screen may assume",
    "elsewhere": "Find where this code defines it — the definitions chapter does not",
    "find_glossary": "Fetch this jurisdiction's definitions chapter",
    "cant_tell": "Register the site fact it turns on — nothing measures it yet",
    "local_differs": "Re-read the numbers that section measures in this word — it defines it its own way",
    "local_cant_tell": "Register the site fact the local meaning turns on — nothing measures it yet",
}


class Reading(BaseModel):
    """One decision about a section of code the reading queues asked about.

    A model rather than a ``str`` subclass -- the shape ``Ruling`` takes -- for
    the one reason that matters here: this carries a ``fingerprint``, and a
    fingerprint that could be read as the note is a fingerprint that will be,
    on the day somebody prints the ruling.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: Which of the four queues asked. Kept because the same section is
    #: re-routed when the encoding changes, and an answer read back without
    #: its question is a word without a sentence.
    queue: str
    outcome: str
    note: str
    #: The section as it read when this was decided. Empty only for a ruling
    #: written by hand before the queues existed, which is a state worth being
    #: able to see rather than a default worth hiding.
    fingerprint: str = ""

    @property
    def closed(self) -> bool:
        return self.outcome in READING_CLOSED


#: Why a zone code on the map is not a zone block in this layer, and what it
#: is instead. The fourth ledger of the read-and-ruled shape, and the one that
#: faces the county map rather than the code: every quarter the map is read
#: against the rules, and a code the rules do not hold is either a zone nobody
#: has read yet -- a city creating or renaming a district, which is the one
#: thing worth flagging -- or one of these four, which somebody has already
#: looked at and should not be asked about again.
#:
#: A zone where the building is FORBIDDEN is not ruled here: it is a zone
#: block carrying ``quadplex_allowed: false`` with its quote, and the screen
#: answers RED at the use gate for every lot in it without another number.
#: A zone where the building is permitted and the dimensions are unread is
#: NOT a zone block yet: a block with a use and no numbers is a gap in every
#: coverage ledger and an unfinished rule on the lots, so it is ``to_read``
#: here -- with the note saying what the use table said -- until its chapter
#: is encoded, and the districts ledger (test_districts) holds it as
#: ``encode`` or ``conditional`` meanwhile. This ledger is for the codes that
#: are not zones of this layer's code at all, that the model cannot hold, or
#: that nobody has encoded yet.
#: A pocket ruling's ``zone`` when the map's label names no district and the
#: ``of`` layer's own zoning map says which one each lot is in.
POCKET_ZONE_FROM_MAP = "map"

ZONE_RULING_OUTCOMES: dict[str, str] = {
    "alias": "The map's spelling of a zone this layer holds",
    "pocket": "Another jurisdiction's zoning carried on this layer's map",
    "unencodable": "Read; asks a measurement this model cannot take",
    "to_read": "Seen; the chapter is not encoded yet (use table unread, or use permitted and dimensions unread)",
}


class ZoneRuling(BaseModel):
    """What a zone code on the map is, when it is not a zone block here.

    ``of`` names the other thing: for ``alias`` the held code the map's
    spelling stands for (``MURm2`` -> ``MURM2``), for ``pocket`` the layer
    whose code it is (``RRFF5`` inside Happy Valley -> the county). The note
    is the argument, held to the same length as a cross-reference ruling,
    because a code closed with a tag and no reasoning tells the next reader
    less than an open row does.

    ``zone`` is, for a ``pocket``, the code the lot screens under in the
    ``of`` layer: absent when the map's spelling is the other layer's own
    (``RRFF5`` is the county's ``RRFF5``), a code when the map prints a label
    the other layer spells differently (Multnomah's ``UPAR-10`` is
    Troutdale's ``LDR-1``), or :data:`POCKET_ZONE_FROM_MAP` when the label
    names no district at all (Troutdale's ``NSA``, Oregon City's ``County``)
    and the ``of`` layer's own zoning map has to be read for each lot.

    ``lots`` is, for a ``zone: map`` pocket only, a per-lot reading of another
    map where the ``of`` layer's own map prints nothing on the lot: TLID ->
    the district that map shows covering the lot, and ``lots_read`` names the
    map, its date and the share it covered (Beaverton's ``WAcnty`` -- the
    county's map drops annexed land, Metro's regional fabric keeps the
    county district; Oregon City's ``County`` -- Metro's fabric has a hole
    there, the county's own map does not). The of-layer's map still wins
    where it reads a district; a lot neither reads stays a pocket.
    """

    model_config = ConfigDict(frozen=True)

    outcome: str
    note: str
    of: str | None = None
    zone: str | None = None
    lots: dict[str, str] = Field(default_factory=dict)
    lots_read: str | None = None
    #: For an ``alias`` only: site facts a lot holds BY BEING MAPPED with this
    #: code. Fairview's map prints ``FLX`` for the "VC flex" area that FMC
    #: 19.135.030(A)(1)(e) draws inside the VC zone, and VC's use variant is
    #: switched by ``inside_mapped_use_area`` -- the map has already drawn the
    #: boundary the fact asks about. Each name is a registered site fact that
    #: a variant of the aliased block turns on; the note carries the citation.
    observes: tuple[str, ...] = ()

    def pocket_code(self, code: str) -> str | None:
        """The code a pocket lot screens under in the ``of`` layer; None when
        it has to be read off that layer's map, lot by lot."""
        if self.zone == POCKET_ZONE_FROM_MAP:
            return None
        return self.zone or code

    def read_by_hand(self, tlid: object) -> str | None:
        """The district ``lots`` reads for this TLID (trailing blanks off), or None."""
        return self.lots.get(str(tlid).rstrip()) if self.lots else None


class SetAside(BaseModel):
    """A passage of our own documents read and deliberately left out.

    The prose refusals ("NOT ENCODED: ...") live in notes and comments with no
    line reference, so nothing could show a reviewer which untinted text on a
    printed page was weighed and refused and which nobody has read. This is
    the located form: the lines, and a few words of why. The page check tints
    these apart from the encoded numbers, so an untinted line is a blind miss.
    """

    model_config = ConfigDict(frozen=True)

    #: ``<document>#L<a>-L<b>[,L<c>...]``, the same shape a value's quote takes.
    quote: str
    why: str = ""
    #: The zones it was weighed for; empty for the whole layer.
    zones: tuple[str, ...] = ()


class Parity(BaseModel):
    """A state rule that one of a zone's standards may be no stricter than
    another of the SAME zone's standards, read after every layer has spoken.

    OAR 660-046-0220(2)(a)(B), as amended for 2027-01-01: "the minimum Lot or
    Parcel size for a Quadplex may be no greater than the minimum Lot or Parcel
    size for a detached single-unit dwelling". There is no number to write on
    the state layer -- the ceiling is each zone's own detached-house row -- so
    neither a value nor ``preempts: cap`` can say it. The resolver clips
    ``field`` down to ``ceiling`` where both are held for the zone, the clip is
    a base value (no condition picked a variant), and the scope flags admit
    the lot. Where the ceiling is not encoded nothing moves: an unread
    detached minimum is the cautious answer, the city's own figure.
    """

    model_config = ConfigDict(frozen=True)

    #: The standard clipped, e.g. ``min_lot_sqft``.
    field: str
    #: The zone's standard it may not exceed, e.g. ``detached_min_lot_sqft``.
    ceiling: str
    large_city_only: bool = False
    residential_use_only: bool = False
    #: Layer kinds the rule reaches (``city``, ``unincorporated``); empty for all.
    kinds: tuple[str, ...] = ()
    #: Conditions under which the rule is silent (the split-plat path).
    unless: tuple[str, ...] = ()
    #: The day the sentence takes effect. A corpus loaded for an earlier date
    #: drops the rule (:func:`flats.rules.loader.law_in_force`), so a screen
    #: run before that day answers under the law of its own day.
    effective: date | None = None
    prov: Provenance

    def in_force(self, on: date) -> bool:
        return self.effective is None or on >= self.effective


class PrivateDriveRuling(BaseModel):
    """Whether a private road or drive the lot abuts is a street here, for
    the lot lines, the corner and the yards, in this code's own words.

    s4 counts a lot line within 50 ft of any road in the street file as a
    street line, and the file carries private roads and unnamed drives
    beside the public ways. ``street: true`` -- the code counts a private
    drive the lot abuts (Wilsonville 4.001(157): "a street or private
    drive") and such a line is a street line. ``street: false`` -- the code
    says a street is a public way, and the line is an ordinary lot line.
    A layer that declares nothing is SILENT and the bridge screens such a
    lot both ways and keeps the worse answer
    (:func:`flats.ingest.quadfit.screen_lot`). A drive on someone else's
    land, or through the lot itself, is a street by no code and is screened
    both ways whatever this says.

    ``access_choice: true`` (with ``street: true``) -- the drive line is a
    front only where the car comes in from it, and an ordinary lot line
    otherwise (Clackamas ZDO 202, Lot Line, Front, exception 2): the
    applicant chooses, so the lot is screened both ways and the BETTER
    answer kept; with no street left without the drive it is the front.

    Whatever the code says of the yards, the car may come in off a private
    road the lot abuts (Steph, 2026-09-30: "treat private roads as streets
    for purpose of where parking should be. But we shouldn't use it for
    governing setbacks etc unless that's how the city handles it"): where
    the line is an ordinary lot line it is still a line the court's drive
    may reach (:attr:`flats.ingest.quadfit.QuadfitLot.access`).

    ``quote`` points at the line (``path#Lnn``) and ``says`` is words that
    line holds verbatim, checked against the store; ``note`` is the
    argument. Declared per layer and never inherited.
    """

    model_config = ConfigDict(frozen=True)

    street: bool
    access_choice: bool = False
    #: Whether a front door may face the private drive where the code makes
    #: the doors face a street. None -- the default -- follows ``street``;
    #: ``false`` (only with ``street: true``) where the code counts a private
    #: street for the lot lines but s4's drive may be an unproven tract
    #: (Washington County, FOLLOWUPS 64 round 5).
    doors: bool | None = None
    quote: str
    says: str
    cite: str | None = None
    note: str | None = None

    @property
    def faces_doors(self) -> bool:
        """A door may face a private drive the lot abuts."""
        return self.street if self.doors is None else self.doors


class FreewayRuling(BaseModel):
    """Whether a freeway or a freeway ramp is a street here, for the lot
    lines, the corner and the yards, in this code's own words.

    s4 marks a street line whose only way is an interstate, the Sunset or
    one of their ramps (``street_kind_json`` ``freeway``). ``street: false``
    -- the code says so (Portland 33.910.030: street "does not include ...
    the interstate freeways and the Sunset Highway including their ramps"):
    the line is an ordinary lot line and the lot is read without it, with
    no way in given back -- nobody builds a driveway onto a freeway. A
    layer that declares nothing is SILENT: the lot is screened both ways,
    the worse answer kept, and held for a closer look
    (:func:`flats.ingest.quadfit.limited_reading`).

    ``quote`` points at the line (``path#Lnn``) and ``says`` is words that
    line holds verbatim, checked against the store; ``note`` is the
    argument. Declared per layer and never inherited.

    ``connectors_street`` -- whether a slip road of the ordinary street
    grid (s4 ``connector``: RLIS 1321/1421/1471/1521, a ramp into or out of
    an arterial, a tertiary or a residential street) is a street here, in
    the code's own definition of street (``connectors_quote`` /
    ``connectors_says``, held to the store as ``quote`` is). True: a line on
    one is an ordinary street line, read as s4 read it (FOLLOWUPS 215 F2).
    False, the default: screened both ways like any ramp.

    ``street`` None -- the layer declares only the slip roads (FOLLOWUPS
    220: Clackamas County, Milwaukie, Multnomah County): its code was read
    on what a street is, not on freeways, and a freeway line there is
    screened both ways as on a silent layer. Only ``street is False`` reads
    a lot without its freeway line.
    """

    model_config = ConfigDict(frozen=True)

    street: bool | None = None
    quote: str | None = None
    says: str | None = None
    cite: str | None = None
    note: str | None = None
    connectors_street: bool = False
    connectors_quote: str | None = None
    connectors_says: str | None = None


#: How a clear-vision area's legs are measured (FOLLOWUPS 161). ``lot_line``
#: -- along the lot lines (or the right-of-way lines, which are the lot
#: lines), from where they meet or, on a rounded corner, where they meet
#: extended. ``curb`` / ``back_of_curb`` / ``pavement_edge`` /
#: ``travel_lane`` -- from a street edge the maps do not hold, so the curb
#: middle way applies (rulings.yaml 2026-11-09-curb-position-middle-way).
#: ``unstated`` -- the code gives no basis: read both ways, as ``curb``.
CLEAR_VISION_BASES = (
    "lot_line", "curb", "back_of_curb", "pavement_edge", "travel_lane", "unstated",
)
#: ``read`` -- the figure and the basis are stated and read. ``unsettled``
#: -- not read, or read and unclear (whether it bars a building, which
#: figure): the conservative default (rulings.yaml
#: 2026-11-09-sight-triangle-corner-check) -- it bars buildings, at the
#: largest plausible size, and a lot it reaches is YELLOW, never GREEN and
#: never RED on it. ``none`` -- the rule keeps nothing off the lot (it
#: covers the right of way only, or bars no building).
CLEAR_VISION_STATUSES = ("read", "unsettled", "none")
#: :attr:`SightRule.alley`.
CLEAR_VISION_ALLEY = ("read", "unread", "none")


class SightRule(BaseModel):
    """One clear-vision area this code keeps clear of buildings, as printed
    (FOLLOWUPS 161; :mod:`flats.geom.sight_triangle` draws it).

    ``kind`` -- ``triangle``: legs ``legs_ft`` along both lines from the
    corner; several figures are OPTIONS the screen cannot choose between
    (a street class nobody mapped), the smallest the area surely kept and
    the largest the area that may be. ``asymmetric``: ``legs_ft`` is
    ``[along the through street, along the other]``, and which street is
    which is not mapped: both ways. ``wedge``: a sight-distance rule -- the
    driver's eye ``eye_back_ft`` behind the near travel lane's edge, seeing
    ``sight_ft`` along the street; the area is what lies between that line
    and the corner. ``apex`` (driveways): a triangle whose base runs
    ``base_ft`` each way along the street line from the drive's centre and
    whose apex is on the drive's centre ``depth_ft`` in from ``depth_from``
    (``curb``, ``lot_line`` or ``front_setback``). ``edge`` (driveways):
    legs ``legs_ft`` along the drive's edge and the street line, both
    sides of the drive.

    ``quote`` is a store pointer (``path#Lnn``) whose lines hold ``says``;
    ``source`` points into a manual held outside the store
    (``data/flats/books/...``), where the figure is not in stored code.
    """

    model_config = ConfigDict(frozen=True)

    status: str
    kind: str = "triangle"
    legs_ft: tuple[float, ...] = ()
    #: Zones whose figure differs (Canby's C-1, 15 ft against 30).
    zone_legs_ft: dict[str, tuple[float, ...]] = {}
    base_ft: float | None = None
    depth_ft: float | None = None
    depth_from: str | None = None
    sight_ft: tuple[float, ...] = ()
    eye_back_ft: float | None = None
    basis: str = "lot_line"
    #: Zones the rule does not reach (Tigard's MU-CBD, Cornelius's CMU).
    except_zones: tuple[str, ...] = ()
    #: Zones where it reaches case by case (Beaverton's centers): unsettled.
    unsettled_zones: tuple[str, ...] = ()
    #: "Where no setbacks are required, buildings may be constructed within
    #: the clear vision area" (Sherwood 16.58.010(3), Troutdale 5.040 D.9).
    exempt_no_setback: bool = False
    #: Portland TRN-10.40: "buildings built at the property line" are exempt.
    exempt_at_lot_line: bool = False
    #: Colour untouched, a note only (Portland, rulings.yaml
    #: 2026-11-09-portland-driveway-clear-zone-note).
    note_only: bool = False
    #: Corners: the area keeps out a parked vehicle or a parking area too
    #: (Gresham PWS 6.04 "parked vehicle", Tigard 18.930.030.B "vehicles",
    #: a "temporary ... obstruction"), so the drawn court is checked against
    #: it after the drawing (FOLLOWUPS 161). ``vehicles_quote`` holds the
    #: words, ``path#Lnn`` (store or manual).
    vehicles: bool = False
    #: Corners: the area keeps out a driveway (Gresham PWS 6.04 "No driveway
    #: or off-street parking area shall be located in the Clear Vision
    #: Area"): the drawn lane is checked too.
    driveways: bool = False
    vehicles_quote: str | None = None
    #: Corners where a street meets an ALLEY (FOLLOWUPS 161): ``read`` --
    #: the code sizes them, ``alley_legs_ft`` along both lines from the
    #: corner (``alley_quote`` holds the words); ``unread`` -- the corner
    #: rule's own largest figure is taken; ``none`` -- the code's area is at
    #: street corners only (``alley_quote`` cites the words that say so).
    #: Never RED on an alley corner: where the alley's paving runs is not
    #: mapped, so a building there is held YELLOW
    #: (:data:`flats.score.screen.SIGHT_CORNER_ALLEY`).
    alley: str = "unread"
    alley_legs_ft: tuple[float, ...] = ()
    alley_quote: str | None = None
    #: Corners whose figure turns on the streets' class (Tigard 18.930.040:
    #: 35 ft at an arterial, 30 ft otherwise): the TSP map
    #: (:data:`flats.geom.street_class.CLASS_MAPS`) whose ranks the lot
    #: lines carry (:attr:`flats.geom.edges.Edge.street_rank`), and the
    #: lowest rank that takes the LARGEST figure. A corner both of whose
    #: streets rank below it takes the smallest; a street the map does not
    #: rank leaves the corner's figures as options.
    class_map: str | None = None
    class_rank_min: int | None = None
    #: Corners whose figure turns on the street's right-of-way width
    #: (Gladstone GMC 17.54.020(1): 80 ft -> 20, 60 -> 30, 50 or less -> 40),
    #: as printed ``(right-of-way, leg)`` rows; ``row_width_quote`` points at
    #: the table. Each street sizes its own side: the leg along a street's
    #: lot line is the one its measured width
    #: (:func:`flats.geom.row_width.full_width_ft`) earns
    #: (:func:`flats.geom.row_width.leg_ft`), and an unmeasured street's side
    #: takes the largest figure (Steph 2026-12-07, rulings.yaml
    #: 2026-12-07-gladstone-sight-each-street-own-side; FOLLOWUPS 239).
    row_width_legs_ft: tuple[tuple[float, float], ...] = ()
    row_width_quote: str | None = None
    #: Corners: the code leaves the area's size to the city engineer, case by
    #: case (Oregon City 10.32.020, Hillsboro DCS 230.5.1), and a ruling
    #: makes a lot held by it alone GREEN with a flag: the ruling's id
    #: (rulings.yaml 2026-11-14-oregon-city-/hillsboro-engineer-sight-area-
    #: green). Only on an ``unsettled`` rule, or on a read rule for its
    #: ``unsettled_zones`` alone (Cornelius CMU, 18.150.070 (C): the
    #: facilities and design review committee, case by case; coordinator call
    #: 2026-12-09-cornelius-cmu-sight-case-by-case-green); the area is still
    #: drawn at its largest plausible size, and a measured rule elsewhere
    #: still binds (:data:`flats.score.screen.SIGHT_CORNER_ENGINEER`).
    #: Driveways the same way where a ruling says so (Hillsboro DCS 230.5.1,
    #: Steph 2026-12-13, rulings.yaml
    #: 2026-12-13-hillsboro-driveway-engineer-sight-green;
    #: :data:`flats.score.screen.SIGHT_DRIVEWAY_ENGINEER`).
    engineer_set: str | None = None
    #: Driveways whose code sizes the area by the drive's width (West Linn
    #: CDC 42.040 and 42.050): a drawn drive at least ``wide_from_ft`` wide
    #: (less :data:`flats.geom.sight_triangle.WIDE_TOL_FT`) also keeps clear
    #: an ``edge`` area with legs ``wide_legs_ft``, on top of this rule's own
    #: (clack-gaps-1204). Both or neither.
    wide_from_ft: float | None = None
    wide_legs_ft: tuple[float, ...] = ()
    quote: str | None = None
    says: str | None = None
    source: str | None = None
    cite: str = ""
    ruling: str | None = None
    note: str = ""

    @model_validator(mode="after")
    def _wide_is_a_pair(self) -> "SightRule":
        if (self.wide_from_ft is None) != (not self.wide_legs_ft):
            raise ValueError("wide_from_ft and wide_legs_ft go together")
        return self

    @model_validator(mode="after")
    def _engineer_set_is_unsettled(self) -> "SightRule":
        if self.engineer_set and self.status != "unsettled" and not self.unsettled_zones:
            raise ValueError(
                "engineer_set is only for an unsettled rule or its unsettled_zones (its size is the engineer's)"
            )
        return self


class ClearVision(BaseModel):
    """The clear-vision areas a code keeps buildings out of, per layer
    (``clear_vision:`` in a jurisdiction YAML; FOLLOWUPS 161). A layer that
    declares none is not checked; every eligible layer declares one, and
    a test holds it to that."""

    model_config = ConfigDict(frozen=True)

    corner: SightRule | None = None
    driveway: SightRule | None = None


class DrawnArea(BaseModel):
    """A boundary the code draws inside a zone, traced here because nobody
    publishes it as data, and the site fact a lot holds when it lies inside.

    Tualatin's Residential Sub-District is ten blocks of Comprehensive Plan
    Map 10-3 (TDC 58.110, 58.200(2)(a)): the code switches housing on there
    and nowhere else in the CC zone, and the city's GIS has no layer for the
    blocks. ``file`` is a GeoJSON FeatureCollection in EPSG:2913 under
    ``flats/config/areas`` -- the tracing, with how it was made in ``source``
    -- and ``zones`` the zone blocks whose lots it answers ``condition`` for.
    A lot of any other zone is not asked. The answer is the share of the lot
    inside the area (:func:`flats.geom.drawn.observed_drawn`): nearly all of
    it is inside, nearly none is outside, and a lot the line cuts through is
    left unanswered rather than guessed.

    The same block holds a boundary the city does publish, apart from its
    zoning (West Linn's Willamette Historic District, from its RegulatoryZones
    layer), and one the code draws in words along a named line (Gresham's
    "land lying north of Marine Drive", cut at the street centerline). What
    makes it a drawn area is that the zoning layer does not carry it.

    ``quote`` points at the code's own words naming the area; ``note`` is the
    argument. Declared per layer and never inherited.

    ``within_ft`` makes it a LINE the code measures from rather than an area
    a lot lies in (FOLLOWUPS 222): ``file`` holds line features, and the fact
    is True where any portion of the lot comes within that many feet of the
    line (:func:`flats.geom.drawn.observed_within`) -- Oregon City's "where
    any portion of a lot is within twenty feet of the southern boundary"
    (OCMC 17.10.070.C). No share and no cut: either some of the lot is that
    near or none of it is.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    condition: str
    zones: tuple[str, ...]
    file: str
    source: str
    quote: str
    cite: str | None = None
    note: str
    within_ft: float | None = None


class LotZone(BaseModel):
    """One tax lot whose zone the city's own map settles and the county's
    regional layer cannot print: Cornelius's single R-10 parcel, which Metro's
    layer spells as a county district. ``zone`` is a zone block this layer
    holds, ``source`` names the map, ``note`` is the argument.
    """

    model_config = ConfigDict(frozen=True)

    tlid: str
    zone: str
    source: str
    note: str


class NeighbourRule(BaseModel):
    """Which zone codes across a lot line make one neighbour-zoning
    condition true here, and which make it false, in this code's own words.

    ``true_for`` are the codes on the condition's side of the line -- for
    ``abuts_residential_zone`` the residential zones, for
    ``abuts_nonresidential_zone`` the zones a commercial building may stand
    on the line against, for ``abuts_lower_density_zone`` the districts the
    footnote names. ``false_for`` are the codes that are not. (Not ``yes``
    and ``no``: YAML reads those two words as booleans.) A code in neither
    list is a neighbour the reading cannot place -- an institutional or
    open-space district the section does not mention -- and a line against
    it is left unresolved rather than guessed, which is the conservative
    answer whichever way the condition cuts. The lists are this
    jurisdiction's codes as the map prints them after the layer's own
    normalisation; a neighbour across a city line is never on either list.

    ``quote`` points at the sentence the lists are read from and ``note``
    is the argument, held to a ruling's length, because which side of a
    line "residential" falls on is the whole of the question.
    """

    model_config = ConfigDict(frozen=True)

    condition: str
    true_for: tuple[str, ...]
    false_for: tuple[str, ...]
    quote: str
    cite: str | None = None
    note: str


#: ORCA's unit types (Metro RLIS LAND/orca.shp, UNITTYPE), as the member's
#: own metadata defines them. A ``parks:`` list naming anything else is a typo
#: or a vocabulary Metro has changed, and either way it would read nothing.
ORCA_UNIT_TYPES: frozenset[str] = frozenset(
    {
        "Park",
        "Natural Area",
        "Home Owners Association",
        "Other",
        "School Land",
        "Cemetery",
        "Golf Course",
    }
)


class ParkRule(BaseModel):
    """Which kinds of Metro ORCA open land are a park in this code's words,
    for ``abuts_park`` -- and which are not.

    ``true_for`` are ORCA unit types the code's definition of a park
    reaches; ``false_for`` are types it cannot reach. A type in neither list
    is land the definition may or may not reach (a natural area, where the
    code asks who owns it), and a line against it leaves the fact
    unresolved rather than guessed. A point in no ORCA unit at all is not a
    park: ORCA is Metro's inventory of the region's parks, registered to
    the taxlots, and that reliance is the reading's one assumption.

    ``quote`` points at the code's definition of a park and ``note`` is the
    argument for the lists, held to a ruling's length.
    """

    model_config = ConfigDict(frozen=True)

    condition: str
    true_for: tuple[str, ...]
    false_for: tuple[str, ...] = ()
    quote: str
    cite: str | None = None
    note: str


class Ruling(str):
    """Why a cross-reference does not need fetching, and which shape of why.

    A ``str`` subclass rather than a model, because the note is the thing
    everybody already reads: ledgers print it, tests assert substrings of it,
    and the loader has always handed back a string. Attaching the outcome to
    that string keeps every one of those callers working while making the
    decision countable -- ``len(ruling)``, ``"mobile home" in ruling`` and
    ``ruling.outcome`` are all true of the same object.
    """

    __slots__ = ("outcome",)

    def __new__(cls, note: str, outcome: str = "read") -> "Ruling":
        obj = super().__new__(cls, note)
        obj.outcome = outcome if outcome in CROSSREF_OUTCOMES else "read"
        return obj

    @property
    def closed(self) -> bool:
        """Whether this ruling takes the row out of the queue."""
        return self.outcome in CROSSREF_CLOSED

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_plain_validator_function(
            lambda v: v if isinstance(v, cls) else cls(str(v))
        )


#: A Census GEOID prefix on a directory name, e.g. '4159000-portland'.
_GEOID = re.compile(r"^\d{5,7}-")

#: Meta keys permitted alongside field names inside a zone block.
ZONE_META = frozenset(
    {"zone", "cite_default", "notes", "clauses", "like", "section", "amended", "residential_use"}
)
#: Meta keys permitted at the top level of a jurisdiction/layer file.
LAYER_META = frozenset(
    {
        "layer",
        "code",
        "crossrefs",
        # Sections of our own documents that have been read and ruled out
        # of the reading queues. ``crossrefs`` twin, one step nearer home.
        "readings",
        # What the words our standards are written in mean here. The ledger
        # under the other two: a number read correctly out of a sentence is
        # still wrong if the sentence measures it in a word this city defines
        # its own way.
        "words",
        # Zone codes on the county map that are not zone blocks here, read and
        # ruled: an alias, another jurisdiction's pocket, an unholdable
        # district, a chapter not encoded yet. The refresh gate flags only a
        # code that is neither a zone nor one of these.
        "zone_rulings",
        # Which of this jurisdiction's zone codes are the residential side,
        # the lower-density side, the non-residential side of a lot line,
        # for the three neighbour-zoning conditions. A reading of the code,
        # not of the map: Portland's list is 33.130.215.B.2's.
        "neighbours",
        # Which kinds of Metro ORCA open land this jurisdiction's code calls
        # a park, for `abuts_park`. A reading of the code's own definition.
        "parks",
        # Whether a private drive the lot abuts is a street here, for the
        # lot lines, the corner and the yards (`PrivateDriveRuling`).
        "private_drives",
        # Whether a freeway or its ramp is a street here (`FreewayRuling`).
        "freeways",
        # The clear-vision areas at corners and driveways the code keeps
        # buildings out of (`ClearVision`, FOLLOWUPS 161).
        "clear_vision",
        # Boundaries the code draws inside a zone that no GIS publishes,
        # traced here, for `inside_mapped_use_area` (`DrawnArea`).
        "drawn_areas",
        # Single tax lots whose zone the city's own map settles and the
        # regional layer cannot print (`LotZone`).
        "lot_zones",
        # Passages of our documents read and left out on purpose, with the
        # lines, so a printed page can show them apart from a blind miss.
        "set_aside",
        # A state rule that a local standard may be no stricter than the same
        # zone's standard for another building (`Parity`).
        "parity",
        "kind",
        "label",
        "eligible",
        "large_city",
        "cite_default",
        "notes",
        "defaults",
        "zones",
        "ingest",
        # What a term means in this jurisdiction -- corner lot, front lot line.
        # A measurement is a rule and belongs beside the numbers it governs.
        "definitions",
        "definitions_from",
    }
)


class Provenance(BaseModel):
    """Where a value came from. Never optional on a loaded value."""

    model_config = ConfigDict(frozen=True)

    cite: str = Field(min_length=3, description="Human-readable code citation.")
    url: str = Field(min_length=5, description="Fetchable source URL — the drift-watch target.")
    retrieved: date = Field(description="Date the source text was fetched and hashed.")
    quote: str | None = Field(
        default=None,
        description="Path into flats/provenance/ with a line range, e.g. 'or/.../33.110.txt#L42-L48'.",
    )
    clause: str | None = Field(
        default=None,
        description="Clause-ledger id. Links this value to its RASE-tagged source clause.",
    )
    #: The passage that sends the reader to the quoted text, where the quote is
    #: another zone's or another table's: Gresham's CMF corridor setbacks are
    #: quoted from Table 4.0131's TLDR column, and Table 4.0430 note 14 is why.
    #: The page check shows it boxed beside the quote; without it Steph had
    #: "no evidence that the cross-table references ... are accurate"
    #: (2026-10-22). Also the other half of a split cell -- Portland's
    #: "5/10 ft.", whose section says which number is ours (2026-10-28).
    #: Same form as `quote`.
    via: str | None = Field(
        default=None,
        description="Path#Lnn of the cross-reference that sends the reader to `quote`.",
    )
    #: The number is DRAWN rather than written, and a named person read it off
    #: the sheet. Clackamas County is the case this exists for: ZDO
    #: 1015.02(A)(4) hands stall and aisle dimensions to the Roadway Standards,
    #: 320.3(a) hands them to Standard Drawings P100 and P200, and both sheets
    #: carry three lines of title block and every dimension as CAD geometry.
    #: The chain of authority is complete and it terminates in a picture.
    #:
    #: This is weaker evidence than a quote and the difference is not effort,
    #: it is repeatability: a second reviewer cannot re-read a `quote:` that
    #: does not exist, so `drawn` says *whose* reading this is and *when*, and
    #: the readiness ledger keeps counting these forever instead of clearing
    #: them. It is not `exempt` -- the standard exists -- and it is not a
    #: missing quote, which is a number nobody has sourced yet.
    #:
    #: A quote alongside it is a contradiction: a drawing has no text to point
    #: at, and if the number turns out to be written somewhere after all, that
    #: sentence is the evidence and this flag should come off.
    drawn: bool = Field(
        default=False,
        description="The figure is drawn, not written; a named person read it off the sheet.",
    )
    #: Who read the sheet, and when. Deliberately NOT `reviewer`/`reviewed` on
    #: the value: those mean somebody signed this encoding after reading the
    #: cited text, and reusing them here would make "I read the drawing" and "I
    #: approve this row" the same mark. They are different acts, they can be
    #: done by different people months apart, and a value can be drawn and
    #: unsigned -- which is what every drawn number in this corpus is until the
    #: signing pass reaches it.
    read_by: str | None = Field(
        default=None, description="Who read the figure off the drawing."
    )
    read_on: date | None = Field(
        default=None, description="The date they read it."
    )


def _check_drawn(prov: Provenance, who: str) -> None:
    """A drawn figure has to say whose reading it is, and cannot have a quote.

    Both halves are about the same thing: a drawing is the one source in this
    corpus a later reader cannot re-read from stored text. Without a name and a
    date it is an unsourced number wearing a flag that tells the readiness
    ledger to stop asking about it, which is strictly worse than an unsourced
    number. And a quote alongside `drawn` is a contradiction -- if the figure
    turns out to be written in words somewhere, that sentence is the evidence
    and the flag should come off.
    """
    if not prov.drawn:
        return
    if not (prov.read_by and prov.read_on):
        raise ValueError(
            f"{who}: a drawn figure requires 'read_by' and 'read_on' — the name of "
            f"the person who read the sheet, and the date they read it"
        )
    if prov.quote:
        raise ValueError(
            f"{who}: a drawn figure has no text to quote. Either the number is "
            f"written somewhere, in which case cite that sentence and drop "
            f"'drawn', or it is drawn, in which case there is no quote"
        )


#: Lot measurements a standard may be banded on. Registered for the same
#: reason conditions and fields are: "lot_size" beside "lot_sqft" would be two
#: axes nobody can reconcile, and the units have to be unambiguous — a band
#: read in square feet and applied in acres is off by 43,560.
#:
#: The four distances to transit (:mod:`flats.geom.transit`) are lot measures
#: too: Hillsboro's station community zones set a minimum height within 800 ft
#: of a light rail station and none beyond, which is a band on a distance the
#: way Milwaukie's table is a band on an area.
TRANSIT_MEASURES: tuple[str, ...] = (
    "rail_stop_ft",
    "lrt_station_ft",
    "transit_stop_ft",
    "frequent_route_ft",
)
#: Distances measured as an interval rather than a point with a slack: the
#: lot carries the far end under the measure's name and the near end under
#: ``<measure>:near`` (:data:`NEAR_SUFFIX`), and :meth:`Band.holds` places the
#: lot only where both ends agree. ``lrt_station_land_ft`` is Hillsboro's
#: station read as the land its code defines (:mod:`flats.geom.station_land`).
STATION_LAND_MEASURES: tuple[str, ...] = ("lrt_station_land_ft",)
NEAR_SUFFIX = ":near"
#: Every distance key a lot's ``transit_ft`` may carry.
DISTANCE_KEYS: tuple[str, ...] = (
    TRANSIT_MEASURES
    + STATION_LAND_MEASURES
    + tuple(f"{m}{NEAR_SUFFIX}" for m in STATION_LAND_MEASURES)
)
LOT_MEASURES: tuple[str, ...] = (
    ("lot_sqft", "lot_width_ft", "lot_depth_ft") + TRANSIT_MEASURES + STATION_LAND_MEASURES
)

#: How much NEARER the true value may be than the measured one. A station is
#: published as one point mid-platform and codes measure to the platform, up
#: to ~100 ft nearer; a route is a centreline and some codes measure to the
#: right-of-way edge. A band edge inside that interval cannot be told either
#: way, and :meth:`Band.holds` says so rather than guessing -- the same rule
#: tightens near a station in one zone and relaxes in the next, so either
#: guess is somebody's false GREEN.
MEASURE_SLACK: dict[str, float] = {
    "rail_stop_ft": 100.0,
    "lrt_station_ft": 100.0,
    "frequent_route_ft": 50.0,
    # Read only where a lot lacks its ``:near`` end, which flats.geom.
    # station_land always writes: the point's doubt, never none.
    "lrt_station_land_ft": 100.0,
}


class Band(BaseModel):
    """A range of lot sizes one column of a banded table was written for.

    Milwaukie's Table 19.301.4 is one zone, R-MD, in four columns: lots of
    1,500–2,999 sq ft, 3,000–4,999, 5,000–6,999, and 7,000 and up. The street
    side setback is 5 ft in the first and 20 ft in the last. Neither number is
    "the R-MD street side setback", and encoding either one as though it were
    applies a four-times error to most of the city.

    That is not a condition. Nobody elects it, nobody applies for it, and it
    is not observed the way a corner or an alley is — it is arithmetic on the
    lot we are already screening. So it selects a variant the way a condition
    does, and is expressed as what it is: a range on a measurement.

    Bounds are inclusive, because codes write inclusive bands ("3,000–4,999")
    and the next band starts at the next whole foot. An open end is ``None``:
    "7,000 and up" is ``at_least=7000`` with no ceiling. Where a code splits on
    a single figure instead — "over 10,000" against "not exceeding 10,000" —
    the exclusive side is ``more_than``, so the two columns meet exactly and
    neither shares a lot with the other nor leaves a gap between them.
    """

    model_config = ConfigDict(frozen=True)

    measure: str
    at_least: float | None = None
    at_most: float | None = None
    #: An exclusive lower bound, for the codes that write "over 10,000 square
    #: feet" against "not exceeding 10,000". Wilsonville 4.113(.02) is the
    #: pattern, and it is the commonest two-column banding in Oregon. Written
    #: with inclusive bounds it can only be wrong: ``at_least: 10000`` beside
    #: ``at_most: 10000`` hands a 10,000 sq ft lot to whichever variant sorted
    #: first, and ``at_least: 10001`` leaves a 1 sq ft hole a lot falls
    #: silently through to the base value in.
    more_than: float | None = None
    #: An exclusive upper bound, the mirror of ``more_than``. Lake Oswego
    #: permits four townhouses per the lot area one single-family dwelling
    #: would need, so the pod is allowed at exactly 7,500 sq ft in R-7.5 and
    #: not below -- and a band written ``at_most: 7499`` leaves a hole the
    #: width of one square foot, through which a lot reaches the base value
    #: unannounced.
    less_than: float | None = None

    @model_validator(mode="after")
    def _is_a_range_on_a_known_measure(self) -> Band:
        if self.measure not in LOT_MEASURES:
            raise ValueError(
                f"unknown lot measure {self.measure!r} — "
                f"one of {', '.join(LOT_MEASURES)}"
            )
        if self.at_least is not None and self.more_than is not None:
            raise ValueError(
                f"{self.measure}: a band has one lower bound — "
                f"'at_least' includes it, 'more_than' does not"
            )
        if self.at_most is not None and self.less_than is not None:
            raise ValueError(
                f"{self.measure}: a band has one upper bound — "
                f"'at_most' includes it, 'less_than' does not"
            )
        if (
            self.at_least is None
            and self.at_most is None
            and self.more_than is None
            and self.less_than is None
        ):
            # A band with no bounds is every lot, which is the base value
            # written twice under a name that hides it.
            raise ValueError(f"{self.measure}: a band needs at least one bound")
        if self.at_least is not None and self.at_most is not None:
            if self.at_least > self.at_most:
                raise ValueError(
                    f"{self.measure}: band {self.at_least}–{self.at_most} is empty"
                )
        if self.more_than is not None and self.at_most is not None:
            if self.more_than >= self.at_most:
                raise ValueError(
                    f"{self.measure}: band over {self.more_than} to {self.at_most} is empty"
                )
        low, _ = self.lower
        if self.less_than is not None and low >= self.less_than:
            raise ValueError(
                f"{self.measure}: band {_num(low)} to under {_num(self.less_than)} is empty"
            )
        return self

    @property
    def lower(self) -> tuple[float, bool]:
        """The lower bound and whether a lot sitting exactly on it is in.

        Read by the overlap check, which has to tell "10,000 and up" beside
        "up to 10,000" (they share a lot) from "over 10,000" beside the same
        (they do not).
        """
        if self.more_than is not None:
            return self.more_than, False
        return (self.at_least if self.at_least is not None else float("-inf")), True

    @property
    def upper(self) -> float:
        if self.less_than is not None:
            return self.less_than
        return self.at_most if self.at_most is not None else float("inf")

    @property
    def upper_closed(self) -> bool:
        """Whether a lot sitting exactly on the upper bound is in the band."""
        return self.less_than is None

    @property
    def token(self) -> str:
        """How a reviewer names this band on the command line.

        A signature is over one sentence, and for a banded table the sentence
        is one column. ``--when lot_sqft:3000-4999`` addresses it the way
        ``--when affordable`` addresses a footnote.
        """
        if self.less_than is not None:
            high = f"<{_num(self.less_than)}"
        else:
            high = _num(self.at_most) if self.at_most is not None else ""
        if self.more_than is not None:
            low = f">{_num(self.more_than)}"
        elif self.at_least is not None:
            low = _num(self.at_least)
        else:
            # A ceiling with no floor. Written as the comparison rather than as
            # an empty low end, because "lot_sqft:-10000" reads as a range
            # somebody forgot to finish typing.
            return f"{self.measure}:<={high}"
        return f"{self.measure}:{low}-{high}" if high else f"{self.measure}:{low}+"

    def holds(self, lot: Mapping[str, float] | None) -> bool | None:
        """Whether a lot falls in this band — ``None`` when it cannot be told.

        ``None`` rather than ``False``, and the difference decides a lot's
        colour. A lot we have not measured is not outside the band; it is a
        lot we cannot place, and treating that as "outside" would hand it the
        residual column's numbers with no warning.
        """
        if lot is None or self.measure not in lot:
            return None
        got = lot[self.measure]
        measured_near = lot.get(f"{self.measure}{NEAR_SUFFIX}")
        if measured_near is not None:
            # An interval measured both ways (STATION_LAND_MEASURES): the
            # true value lies in [near, got].
            near = max(0.0, min(float(measured_near), got))
        else:
            slack = MEASURE_SLACK.get(self.measure, 0.0)
            if not slack:
                return self._contains(got)
            # The true value lies somewhere in [got - slack, got].
            near = max(0.0, got - slack)
        # In the band at both ends is in the band (a band is one interval);
        # touching it anywhere else is a lot we cannot place.
        if self._contains(near) and self._contains(got):
            return True
        low, low_closed = self.lower
        high = self.upper
        reaches_low = got >= low if low_closed else got > low
        reaches_high = near <= high if self.upper_closed else near < high
        return None if reaches_low and reaches_high else False

    def _contains(self, got: float) -> bool:
        if self.at_least is not None and got < self.at_least:
            return False
        if self.more_than is not None and got <= self.more_than:
            return False
        if self.at_most is not None and got > self.at_most:
            return False
        if self.less_than is not None and got >= self.less_than:
            return False
        return True


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


#: The lot measures a setback may be stated as a share of, and the rule-file
#: key each is written under.
SHARE_MEASURES: dict[str, str] = {
    "lot_width_ft": "pct_of_lot_width",
    "lot_depth_ft": "pct_of_lot_depth",
}


class LotWidthShare(BaseModel):
    """A setback stated as a share of the lot's own width, with a floor.

    WDC 4.113(.02)A.2: on a corner lot over 10,000 sq ft and less than 100 ft
    wide, "the side yard on the street or private drive side of such lot
    shall be not less than 20 percent of the width of the lot, but not less
    than ten feet." The code prints 20 and prints 10 and prints 15.6 -- what
    a 78 ft lot owes -- nowhere. Same bargain as `reduce_pct` and
    `per_dwelling`: the file states the operands the sentence contains, and
    the arithmetic is done here, on the lot, where it can be checked.

    Not a form of :class:`Value`. A share of the lot's width is a number only
    once a lot is in hand, and a base standard is read with no lot at all --
    the rules table, the paper lot, the why-page all print it. So it lives on
    a :class:`Variant`, where a lot is already what selects it, and
    :meth:`Value.under` turns it into feet from the lot's measured width or
    refuses when the width is unmeasured, exactly as it refuses an unmeasured
    lot against a band. Until then it reads as one number in the ledgers:
    the fingerprint, the gaps digest and the why-page all print it as the
    sentence states it.
    """

    model_config = ConfigDict(frozen=True)

    #: The share, as the code prints it: 20 for "20 percent".
    pct: float
    #: The least the yard may be, in feet, where the sentence states one.
    floor_ft: float | None = None
    #: The lot measure the share is of. The lot's width by default; PCC
    #: 33.120.220.B.2.a states the Eastern Pattern Area rear setback as "an
    #: amount equal to 25 percent of the total depth of the site", the same
    #: bargain on the other axis (``pct_of_lot_depth`` in a rule file). The
    #: depth is the one :data:`LOT_MEASURES` already carries for bands.
    of: str = "lot_width_ft"

    @model_validator(mode="after")
    def _a_share_is_a_percentage(self) -> LotWidthShare:
        if self.of not in SHARE_MEASURES:
            raise ValueError(f"a share of {self.of!r}: one of {', '.join(SHARE_MEASURES)}")
        if isinstance(self.pct, bool) or not 0 < self.pct <= 100:
            raise ValueError(f"{self.key} {self.pct} is not a percentage of the {self.noun}")
        if self.floor_ft is not None and (isinstance(self.floor_ft, bool) or self.floor_ft < 0):
            raise ValueError(f"floor_ft {self.floor_ft} is not a length")
        return self

    @property
    def key(self) -> str:
        """The rule-file key this share is written under."""
        return SHARE_MEASURES[self.of]

    @property
    def noun(self) -> str:
        return "lot depth" if self.of == "lot_depth_ft" else "lot width"

    def feet(self, width_ft: float) -> float:
        """What this lot owes: the share of its width (or depth), never under the floor.

        Rounded the way `_reduced` rounds a cut base, so 20 percent of 78 ft
        reads 15.6 and not 15.600000000000001.
        """
        return max(float(self.floor_ft or 0), round(self.pct / 100 * float(width_ft), 6))

    def __str__(self) -> str:
        # Deterministic, because the signing fingerprint and the gaps digest
        # both hash `str(value)`; and readable, because the why-page prints it.
        floor = f", not less than {_num(self.floor_ft)} ft" if self.floor_ft is not None else ""
        return f"{_num(self.pct)}% of {self.noun}{floor}"


class Variant(BaseModel):
    """The same standard, at a different number, under stated conditions.

    "5 ft., or 10 ft. where the development is affordable" is one rule with two
    numbers, not two rules. Encoding only the base silently applies the wrong
    one to every project that took the incentive; encoding only the exception
    does the same in reverse.

    A variant carries its own citation and is signed on its own, because a
    reviewer who confirmed the base has not thereby confirmed the exception —
    they are usually in different sentences and often in different chapters.
    """

    model_config = ConfigDict(frozen=True)

    value: Any = None
    #: True where the conditions do not change this standard's number but
    #: switch it off. Codes state this constantly and it is not a number:
    #: Fairview caps lot depth at three times the width and then writes
    #: "Townhomes and cottage clusters none" in the same cell; Lake Oswego
    #: exempts cottage clusters from lot coverage outright. Encoding the
    #: exemption as some very large number would be a lie that screens
    #: correctly, right up until somebody reads it.
    exempt: bool = False
    #: A percentage the code allows the base to be cut by, where the code
    #: states the percentage and never the result. Portland's Table 110-7
    #: zones may have their minimum lot area "reduced by up to 10 percent",
    #: and 33.110 prints 12,000 and prints 10 and prints 10,800 nowhere. A
    #: file that typed 10,800 would be citing a sentence for a number the
    #: sentence does not contain, which is the misquote this whole ladder
    #: exists to catch -- so the file states the percentage the code states,
    #: and the arithmetic is done here where it can be checked.
    reduce_pct: float | None = None
    #: The square footage per dwelling unit the code prints, where a condition
    #: decides that the standard is stated per unit rather than per lot.
    #: Gladstone's R-5 table states a townhouse project's minimum lot area as
    #: 5,000 sq ft and then adds "the average minimum lot area for a townhouse
    #: dwelling shall be 1,500 sf", so four of them want 6,000 — a figure
    #: 17.12.050 prints nowhere, and the larger of the two, which is the whole
    #: reason it may not be dropped. Same bargain as `acres_per_dwelling`, in
    #: the unit a parcel record answers in.
    per_dwelling: float | None = None
    #: The acreage per dwelling unit the code prints, where a condition
    #: changes which acreage applies. Multnomah County's Planned Development
    #: overlay turns a rural district's minimum lot size into a per-dwelling
    #: divisor -- one acre in Orient Rural Center Residential, so four acres
    #: for this building -- and prints the product nowhere. Same bargain as
    #: `reduce_pct`: the file states the figure a reader will find, and the
    #: arithmetic is done where it can be checked.
    acres_per_dwelling: float | None = None
    #: The area per dwelling unit the code prints, where a condition decides
    #: that a density is stated that way -- the variant twin of the base
    #: value's own ``sqft_per_unit``.
    sqft_per_unit: float | None = None
    #: A multiple of the figure beside it that the code prints and never
    #: works out: TDC 3.140.B.3.a allows townhouse projects "four (4) times
    #: the allowed density for detached single-family dwellings", which is
    #: one per 10,000 sq ft in LDR-1 (3.130.A). The file states the 10,000
    #: and the four; 17.424 units per acre is in no ordinance anywhere.
    times: float | None = None
    #: The acreage the code prints, where a condition decides which acreage
    #: applies. MCC 39.4375(A) asks twenty acres of a Rural Residential parcel
    #: within a mile of the Urban Growth Boundary and five of one beyond it,
    #: in one sentence, and prints no square footage at all.
    acres: float | None = None
    #: The count of off-street spaces a code states for the whole building,
    #: where a condition -- or, as the state rule writes it, a lot-size band --
    #: decides which count applies. OAR 660-046-0220(2)(e)(B) states four of
    #: them, one per band, and states a rate in none of them. Same bargain as
    #: `acres_per_dwelling`: the file states the figure a reader will find and
    #: the arithmetic runs through :data:`DWELLINGS` where it can be checked.
    spaces_total: float | None = None
    #: A parking ceiling a code states as a margin over a minimum another
    #: chapter prints, and never as a total. Troutdale's Town Center Overlay
    #: (TDC 4.690) allows "at least one (1) parking space in excess of the
    #: minimum"; TDC 9.010 Table 1 prints the quadplex minimum (1, 2, 3, 4 by
    #: lot size). The file states both printed figures -- the minimum checked
    #: against ``via``, the margin against ``quote`` -- and ``spaces_total``
    #: holds their sum, which neither chapter prints.
    minimum_spaces: float | None = None
    spaces_over_minimum: float | None = None
    #: A height this exception states in stories, and the feet a story may be,
    #: with that second figure's own citation -- the variant twin of the base
    #: value's ``stories`` / ``story_ft``. East Hillsboro's overlay (FOLLOWUPS
    #: 138) lays Hillsboro's "2 1/2 stories" at "not more than 10 feet" on a
    #: county district that states feet; ``value`` holds the product, which
    #: neither code prints, so the citation check reads these instead.
    stories: float | None = None
    story_ft: float | None = None
    story_ft_quote: str | None = None
    #: The quantity this exception's rate is measured on, and where the code
    #: defines it -- the variant twin of the base value's ``measured_on``.
    #: East Hillsboro's overlay (FOLLOWUPS 138) lays Hillsboro MR-2's
    #: densities, printed per net acre, on a county R-24 district whose own
    #: plex density is "not a consideration": the base has no denominator to
    #: lend, and a ceiling read on the whole lot would pass a lot whose net
    #: acre is smaller.
    measured_on: str | None = None
    measured_on_cite: str | None = None
    measured_on_quote: str | None = None
    net_area: NetArea | None = None
    #: This exception's own printed figure, before the standard's step-back was
    #: added to it. Gresham's LDR-PV rear yard is 10 ft, or 8 with an alley,
    #: and 7.0420(G)(1) pushes a 26 ft box five feet off whichever of the two
    #: applies -- a step-back belongs to the standard, not to its base. Kept so
    #: the citation check compares the 8 the table prints against the table's
    #: own quote, exactly as `before_step_back` does for the base.
    before_step_back: float | None = None
    #: A step-back that belongs to THIS exception rather than to the standard.
    #: Wood Village Table 235-2 note (2): "the maximum height is twenty-five
    #: (25) feet within the first twenty-five (25) feet from the lot line
    #: abutting the light residential zone. One (1) additional foot in height
    #: is permitted above twenty-five (25) feet for each two (2) feet in
    #: lateral distance" -- a plane that exists only where a light
    #: residential zone is across the line, so it cannot hang off the base the
    #: way Gresham's does. Same arithmetic, same meaning as the base value's
    #: two fields; the variant's own quote is the citation for both halves,
    #: because the exception and its plane are one sentence.
    step_back_at_ft: float | None = None
    step_back_rise: float | None = None
    #: Registered condition names, all of which must hold. Empty is allowed
    #: only alongside a band: a variant with neither is the base value written
    #: twice, and two bases cannot be told apart.
    when: tuple[str, ...] = ()
    #: The lot sizes this number was written for, where the table bands them.
    #: A band narrows the same way a condition does, and both may apply: the
    #: affordable exception to the 3,000–4,999 sq ft column is one sentence.
    #: More than one band is one sentence too, on different measures -- WDC
    #: 4.113(.02)A.2 governs a lot "over 10,000 square feet" that is "less
    #: than 100 feet in width" -- and every band must hold. The common case
    #: is still written `band:`, singular, and folded in below.
    bands: tuple[Band, ...] = ()
    #: Conditions that exclude this variant even when its `when` and bands
    #: match. Used where the code states a standard for every lot except a
    #: named configuration.
    unless: tuple[str, ...] = ()
    prov: Provenance
    status: Status = Status.draft
    reviewer: str | None = None
    reviewed: date | None = None

    @model_validator(mode="before")
    @classmethod
    def _one_band_is_a_tuple_of_one(cls, data: Any) -> Any:
        # Every file and most callers write `band:`, singular. Folded here
        # rather than kept as a second field, so there is one place a band
        # lives and nothing can read the singular and miss the plural.
        if not isinstance(data, dict) or "band" not in data:
            return data
        data = dict(data)
        band = data.pop("band")
        if band is None:
            return data
        if data.get("bands"):
            raise ValueError("a variant states 'band' or 'bands', not both")
        data["bands"] = (band,)
        return data

    @property
    def trusted(self) -> bool:
        return self.status.trusted

    @property
    def band(self) -> Band | None:
        """The one band, where there is one. Readers that only know the
        singular keep working; a two-band variant answers None here and is
        read through `bands`."""
        return self.bands[0] if len(self.bands) == 1 else None

    @property
    def pct_of_lot_width(self) -> float | None:
        """The share the code prints, where this number is one -- the figure
        the citation check looks for on the page."""
        v = self.value
        return v.pct if isinstance(v, LotWidthShare) and v.of == "lot_width_ft" else None

    @property
    def pct_of_lot_depth(self) -> float | None:
        """The share of the lot's depth the code prints, where this number is
        one (PCC 33.120.220.B.2.a's 25 percent)."""
        v = self.value
        return v.pct if isinstance(v, LotWidthShare) and v.of == "lot_depth_ft" else None

    @property
    def floor_ft(self) -> float | None:
        """The floor under that share, where the sentence states one."""
        return self.value.floor_ft if isinstance(self.value, LotWidthShare) else None

    @property
    def key(self) -> tuple[str, ...]:
        """What addresses this variant — its conditions, plus its bands.

        Signing, orphan detection and the review queue all identify a variant
        by the set of things that select it. Before bands that set was the
        conditions alone, and a banded variant carrying none of them would
        have addressed as the base.
        """
        names = (
            self.when
            + tuple(b.token for b in self.bands)
            + tuple(f"unless:{name}" for name in self.unless)
        )
        return tuple(sorted(names))

    @model_validator(mode="after")
    def _bands_are_on_different_measures(self) -> Variant:
        # Two bands on one measure are one band written twice, or a
        # contradiction; either way not what a sentence says.
        seen: set[str] = set()
        for b in self.bands:
            if b.measure in seen:
                raise ValueError(f"a variant states one band per lot measure — {b.measure} twice")
            seen.add(b.measure)
        return self

    @model_validator(mode="after")
    def _conditions_are_registered(self) -> Variant:
        # Same refusal as the field registry: an unregistered name is a typo
        # that would become a second lever nobody can satisfy.
        for name in (*self.when, *self.unless):
            try:
                condition(name)
            except KeyError as exc:
                # Re-raised as a ValueError so pydantic collects it with every
                # other problem in the file instead of aborting the load on the
                # first typo. Porting a jurisdiction should surface all of them.
                raise ValueError(exc.args[0]) from None
        overlap = set(self.when) & set(self.unless)
        if overlap:
            raise ValueError(f"a variant both requires and excludes {sorted(overlap)}")
        return self

    @model_validator(mode="after")
    def _verified_needs_a_reviewer(self) -> Variant:
        if self.status is Status.verified and not (self.reviewer and self.reviewed):
            raise ValueError("a verified variant requires both 'reviewer' and 'reviewed'")
        return self

    @model_validator(mode="after")
    def _a_drawn_number_names_who_read_it(self) -> Variant:
        # Same bargain as on the base value, and it has to be checked here
        # rather than inherited: an exception cites its own sentence, so it can
        # be drawn while the standard it excepts is written, or the reverse.
        _check_drawn(self.prov, "a drawn variant")
        return self

    @model_validator(mode="after")
    def _a_reduction_is_a_percentage(self) -> Variant:
        if self.reduce_pct is None:
            return self
        if self.exempt:
            raise ValueError("a variant is exempt or reduced, not both")
        if not 0 < self.reduce_pct <= 100:
            raise ValueError(
                f"reduce_pct {self.reduce_pct} is not a percentage of the base value"
            )
        return self

    @model_validator(mode="after")
    def _an_acreage_is_an_area(self) -> Variant:
        if self.acres is None:
            return self
        if self.exempt or self.reduce_pct is not None:
            raise ValueError(
                "a variant states an acreage, a reduction or an exemption, "
                "not more than one"
            )
        if self.acres <= 0:
            raise ValueError(f"acres {self.acres} is not an area")
        return self

    @model_validator(mode="after")
    def _a_per_dwelling_area_is_an_area(self) -> Variant:
        if self.per_dwelling is None:
            return self
        if self.exempt or self.reduce_pct is not None:
            raise ValueError(
                "a variant states an area per dwelling, a reduction or an "
                "exemption, not more than one"
            )
        if self.per_dwelling <= 0:
            raise ValueError(f"per_dwelling {self.per_dwelling} is not an area")
        return self

    @model_validator(mode="after")
    def _a_per_dwelling_acreage_is_an_area(self) -> Variant:
        if self.acres_per_dwelling is None:
            return self
        if self.exempt or self.reduce_pct is not None:
            raise ValueError(
                "a variant states an acreage per dwelling, a reduction or an "
                "exemption, not more than one"
            )
        if self.acres_per_dwelling <= 0:
            raise ValueError(
                f"acres_per_dwelling {self.acres_per_dwelling} is not an area"
            )
        return self

    @model_validator(mode="after")
    def _exempt_carries_no_number(self) -> Variant:
        # The two are alternatives, not a value with a flag on it. A variant
        # that said both "exempt" and "3" would leave every reader of the file
        # to guess which half the engine honours.
        if self.exempt and self.value is not None:
            raise ValueError("an exempt variant states no value — the standard does not apply")
        if not self.exempt and self.value is None:
            raise ValueError("a variant states a value, or states that it is exempt")
        return self


@dataclass(frozen=True, slots=True)
class Effective:
    """The number that applies to one lot, and where it came from.

    Separate from :class:`Value` because a value is what the code says and this
    is what the code says *here* — under this configuration, for this lot.
    """

    value: Any
    prov: Provenance
    status: Status
    reviewer: str | None = None
    reviewed: date | None = None
    #: Conditions that selected this number. Empty means the base applied.
    when: tuple[str, ...] = ()
    #: Populated when two variants applied equally well. The number carried is
    #: the base, but nothing may treat it as an answer.
    ambiguous: tuple[str, ...] = ()
    #: Where this number was derived rather than read: the percentage the
    #: code allows the base to be cut by. Carried so attribution can say "the
    #: base, reduced by ten percent under 33.110.240.B.2" rather than
    #: presenting a number that appears nowhere in the cited text.
    reduce_pct: float | None = None
    #: True where the standard does not apply to this configuration at all.
    #: ``value`` is None and there is nothing to compare a lot against — not a
    #: pass by a wide margin, an absence of the test. A screen that read the
    #: None as a zero would fail every lot on a standard the code exempts it
    #: from, which is the worst of the two ways to be wrong.
    exempt: bool = False
    #: Where this number is a share of the lot's own width: the share and
    #: floor it was computed from, so attribution can say "20 percent of the
    #: lot's 78 ft, under 4.113(.02)A.2" rather than presenting 15.6 as a
    #: figure somebody read.
    lot_width_share: LotWidthShare | None = None
    #: True where the number was stated per dwelling and multiplied out to
    #: the building (`per_dwelling`, `acres_per_dwelling`): it is already the
    #: whole project's figure, so a reader that multiplies a `unit_lots`
    #: number by the lot count must not do it a second time. Hillsboro R-8.5's
    #: 1,500 sq ft townhouse average came to 24,000 that way, not 6,000.
    whole_project: bool = False
    #: The winning variant's own denominator, where it states one (FOLLOWUPS
    #: 138); None means the base value's, as before.
    measured_on: str | None = None
    net_area: NetArea | None = None

    @property
    def trusted(self) -> bool:
        """Verified, and unambiguous. Ambiguity is not a trust question a
        signature can settle — both variants may be correctly transcribed and
        the encoding still not say which one governs."""
        return self.status.trusted and not self.ambiguous

    @property
    def conditional(self) -> bool:
        return bool(self.when)


class Preempt(str, enum.Enum):
    """How a less specific layer's value survives a more specific one.

    Preemption is not one thing. Two statutes in this rule set preempt in
    genuinely different shapes, and collapsing them cost real buildable area:

    ``always``  the ancestor answers the question and the local layer does not
                get a say either way. ORS 92.031(2)(b) settles WHICH standards
                a middle housing land division is measured against; a city may
                not decide that differently in any direction.

    ``cap``     the ancestor states the strictest a local layer may be. OAR
                660-046-0220 caps required parking at one stall per unit: a
                city asking two is clipped to one, and a city asking none --
                Portland, since it repealed its minimums -- keeps none. A lock
                here would invent a requirement the city does not impose.

    Which way "looser" runs is not stored on the preemption; it is read off the
    field, because it is a property of the standard. A minimum gets looser as
    it falls and a maximum as it rises, and `FieldDef.is_maximum` already
    knows which is which.
    """

    none = "none"
    always = "always"
    cap = "cap"

    @property
    def binds(self) -> bool:
        return self is not Preempt.none

    @classmethod
    def read(cls, raw: object) -> "Preempt":
        """Parse what a rule file wrote.

        ``true`` predates the distinction and every existing use of it means
        ``always``, so it keeps that reading. Anything else unrecognised is
        refused rather than guessed at -- a typo that quietly resolved to
        "no preemption" would drop a statute without a word.
        """
        if isinstance(raw, cls):
            return raw
        if raw is None or raw is False:
            return cls.none
        if raw is True:
            return cls.always
        try:
            return cls(str(raw))
        except ValueError:
            raise ValueError(
                f"preempts: expected true, false, or one of "
                f"{', '.join(x.value for x in cls)} \u2014 got {raw!r}"
            ) from None


class Value(BaseModel):
    """One encoded standard plus its proof and review state."""

    model_config = ConfigDict(frozen=True)

    name: str
    #: None only where `exempt` is set -- the code states no such standard
    #: here. A non-exempt value with no number is refused by `check_kind`.
    value: Any = None
    prov: Provenance
    status: Status = Status.draft
    reviewer: str | None = None
    reviewed: date | None = None
    #: Exceptions to this standard, each under its own conditions. The base
    #: value applies when none of them do.
    variants: tuple[Variant, ...] = ()
    #: How this value survives a more specific layer. ``"always"`` wins
    #: outright; ``"cap"`` is the strictest a local layer may be, so a looser
    #: local number passes through and a stricter one is clipped to this; the
    #: default binds nothing. The one place the flat rule set needs
    #: defeasibility, and it needs a direction with it -- see `Preempt`.
    preempts: Preempt = Preempt.none
    #: Whether this state value is limited to jurisdictions that meet the
    #: Large City definition. Unmarked values retain the existing hierarchy.
    large_city_only: bool = False
    #: Whether this state value reaches only zones "Zoned for Residential Use"
    #: (OAR 660-046-0010(2)(a), 660-046-0020). Skipped in a zone marked
    #: ``residential_use: false``; an unmarked zone keeps the hierarchy.
    residential_use_only: bool = False
    #: The per-dwelling figure the code prints, where it prints one instead of
    #: the total. MCC 39.4862(C) states the LR-7 minimum lot size as "5,000
    #: square feet for each dwelling unit"; 20,000 appears nowhere in the
    #: article. `value` carries the product because that is what the field
    #: means, and this carries what the sentence says, so the citation check
    #: compares the number a reader will find. Same shape as `reduce_pct` on a
    #: variant, and for the same reason.
    per_dwelling: float | None = None
    #: The site area per dwelling unit the code prints, where it states a
    #: density that way. Portland's Table 120-4 asks "1 unit per 2,500 sq. ft.
    #: of site area" in RM1; `value` carries the density that comes to and this
    #: carries the figure a reader will find. Same bargain as `per_dwelling`.
    sqft_per_unit: float | None = None
    #: The number of dwelling units a code shares one parking space between,
    #: where it prints the ratio that way instead of printing the rate.
    #: Portland's Table 266-2 caps Household Living parking in EX at "1 per 2
    #: units"; the field means half a space per unit and the table prints 0.5
    #: nowhere. `value` carries the rate because that is what the field means
    #: and what a lot is measured against, and this carries the denominator a
    #: reader will find on the page. Same bargain as `sqft_per_unit`, in the
    #: unit a parking table answers in.
    per_units: float | None = None
    #: The minimum lot width/depth ratio a code prints, where it caps a lot's
    #: proportions that way round. Gresham Table 4.0430 row C asks "0.5 : 1"
    #: (width over depth, 4.0431.A); `max_lot_depth_ratio` means depth over
    #: width, so `value` carries the 2 that comes to and this carries the 0.5 a
    #: reader will find. Same bargain as `per_units`.
    width_to_depth: float | None = None
    #: The number of off-street spaces a code states FOR THE WHOLE BUILDING,
    #: where it counts spaces instead of stating a rate. OAR
    #: 660-046-0220(2)(e)(B) caps a quadplex at "two spaces in total" on a lot
    #: between 3,000 and 5,000 square feet; the field means half a space per
    #: unit and the rule prints 0.5 nowhere. `value` carries the rate because
    #: that is what the field means and what a lot is measured against, and
    #: this carries the count a reader will find. The denominator is not typed
    #: either -- it is :data:`DWELLINGS`, which the sentence names by calling
    #: the building a Quadplex. The inverse of `per_units`, and it exists
    #: because the state rule and every city that copied its model code state
    #: parking this way round.
    spaces_total: float | None = None
    #: The acreage the code prints, where it states an area that way. MCC
    #: 39.4245(A) asks 80 acres of a new EFU parcel and prints 3,484,800
    #: square feet nowhere. `value` carries the square footage because that is
    #: the unit the field is defined in and the unit a parcel record answers
    #: in; this carries the figure the ordinance shows. Same bargain as
    #: `per_dwelling` and `sqft_per_unit`, and it exists because every rural
    #: zone in Oregon states its lot minimum this way.
    acres: float | None = None
    #: The length the code prints in METRES, where it states a length that
    #: way. Multnomah County's Design and Construction Manual draws its urban
    #: cross sections in metres (Table 2.2.1: a principal arterial's
    #: right-of-way is 35.1 m at most) and prints 115.157 feet nowhere.
    #: `value` carries the feet because that is the unit every length field is
    #: defined in; this carries the figure the page shows. Same bargain as
    #: `acres`.
    metres: float | None = None
    #: The acreage the code prints where it states an area PER DWELLING UNIT.
    #: Multnomah County's Planned Development overlay computes the units a site
    #: may hold by dividing the site by "the minimum lot area per dwelling unit
    #: required by the underlying district", and the rural districts state that
    #: minimum in acres -- one in Orient Rural Center Residential, five in Rural
    #: Residential. `value` carries four of them because that is what this
    #: building needs; this carries the one figure the article prints.
    acres_per_dwelling: float | None = None
    #: The height ratio the code prints, where it states a standard as a
    #: function of the building instead of a constant. Portland's Table 150-2
    #: gives IR one merged cell across all three minimum-setback rows: "1 ft.
    #: for every 2 ft. of building height but not less than 10 ft.", so this
    #: carries the 2 and :data:`~flats.rules.fields.DESIGN_HEIGHT_FT` supplies
    #: the height. `value` carries what that comes to, because a lot is checked
    #: against a distance.
    #:
    #: The only form in this model that reads a dimension of the BUILDING. Every
    #: other one converts a unit or multiplies by the dwelling count, and both of
    #: those are properties of the standard; this is a property of what is being
    #: put on the lot, which is why the constant it uses is the tallest design
    #: rather than a typical one.
    per_height_ft: float | None = None
    #: The angle the code prints for a line drawn from the TOP of the building
    #: down to the ground, measured from the vertical. Clackamas ZDO
    #: 1005.02(L) separates HDR, SHD and RCHDR buildings from the lot line on
    #: their north by "a 60-degree angle line from the top of the structure",
    #: and on their east and west by a 15-degree one -- "Separation = b x .267
    #: (tan 15 degrees)", which is what says the angle is off the vertical.
    #: `value` is the height times the tangent: 45.03 ft and 6.97 ft for the
    #: pod, printed nowhere. Only the per-line bearing fields take it, because
    #: the angle is drawn toward one compass direction.
    from_top_degrees: float | None = None
    #: The floor the same sentence states -- "but not less than 10 ft." Stated
    #: separately because it is a second printed number, and because a ratio
    #: without one is a real rule too: below the floor the ratio governs, above
    #: it the floor does, and which of the two binds for this building is
    #: arithmetic the file should not have to do.
    floor_ft: float | None = None
    #: Another standard this one is stated as EQUAL TO, where the code defines
    #: it by reference instead of by number. Happy Valley LDC 16.43.030.E.4:
    #: "Parking areas shall be set back from a lot line adjoining a street the
    #: same distance as the required building setbacks. Regardless of other
    #: provisions, a minimum setback of ten feet shall be provided along the
    #: property fronting on a public street." Ten is the only figure on the
    #: page and it is the LOOSE limb -- the standard is twenty-two feet in six
    #: of that city's districts, and a file holding the ten alone would be
    #: wrong in the permissive direction, which is the one direction this
    #: corpus does not go.
    #:
    #: So this carries the field the sentence points at, `floor_ft` carries the
    #: printed floor, and the loader resolves the pair against the number the
    #: SAME block already holds with its own citation. Same bargain as
    #: `per_height_ft`: the file states only what the code prints, and `value`
    #: carries what that comes to, because a lot is checked against a distance.
    #:
    #: The operand must be stated in the same zone (or the same `defaults:`),
    #: not inherited from a parent layer, and that is deliberate rather than an
    #: implementation limit. A borrowed standard is only as readable as the row
    #: it borrows from: a reviewer holding one screen should see both numbers
    #: and both citations without walking the hierarchy. There is no allowlist
    #: of fields that may use it -- what makes a borrowing sound is that the
    #: two standards are measured in the same unit and bind in the same
    #: direction, and both are checked.
    same_as: str | None = None
    #: The height a second rule allows AT the setback line, where one limits
    #: how tall a building may be near the lot line. Gresham 7.0420(G)(1)
    #: states 21 feet at the rear setback line in six of its residential
    #: districts, rising one foot for every foot further back; a 26 ft box
    #: therefore stands five feet further off the rear property line than
    #: Table 4.0130 prints. `value` carries the sum, because a lot is checked
    #: against one distance.
    #:
    #: Unlike every other derived form here, this one does not replace the
    #: district's own figure -- it adds to it -- so a value carrying a
    #: step-back states two numbers from two sentences, and carries a second
    #: citation for the second one. Same arrangement `measured_on` uses, and
    #: for the same reason: the other half of a rule is still a rule, and a
    #: citation nothing checks is a hole.
    step_back_at_ft: float | None = None
    #: Feet of height gained per foot of additional distance -- the "one foot
    #: in height for every one foot of distance" half of the same sentence.
    #: Stated rather than assumed because a 1:1 plane and a 1:2 plane are
    #: different rules and both are written.
    step_back_rise: float | None = None
    #: The angle, where the code prints one instead of a rate. Milwaukie states
    #: its side yard height plane as "Slope of plane (degrees) 45"; Gresham
    #: states the same 1:1 plane as "one foot in height for every one foot of
    #: distance". Both are kept, and `step_back_rise` is computed from this
    #: when it is set, so no rule file ever types a number the code does not
    #: print. Writing `rise_per_ft: 1` against a cell that prints 45 would be
    #: an invented figure -- exact, trivially derivable, and still not the one
    #: a reviewer would find on the page.
    step_back_degrees: float | None = None
    step_back_cite: str | None = None
    step_back_quote: str | None = None
    #: The district's own printed setback, before the step-back was added.
    #: Kept so the citation check compares the figure a reader finds in the
    #: district table against the district table's own quote -- the same job
    #: `acres` does for a lot size.
    before_step_back: float | None = None
    #: The quantity a rate is measured against, where the code names one this
    #: screen does not hold. A density per *net acre* is computed on the lot
    #: less rights-of-way, floodplain, steep slopes and Goal 5 resources, and
    #: nothing here surveys those. Deliberately not a lever: a lever says the
    #: number could move, and this says the comparison rests on a quantity
    #: nobody measured. The lot's own area is a bound on it, which settles the
    #: check in one direction and leaves it open in the other -- see
    #: :func:`flats.score.screen._checks`.
    measured_on: str | None = None
    #: Where *this* jurisdiction defines that quantity, and the line it is
    #: written on. One fact name is shared by every city that states a density
    #: per net acre, and the seven codes read so far subtract seven different
    #: things to get there. Fairview takes out street right-of-way and nothing
    #: else; Milwaukie takes out right-of-way, floodplain, protected water
    #: features and their corridors, Goal 5 resources, slopes over 25 percent
    #: and public open space. Those are not the same acre, and a screen that
    #: computed one denominator for both would be wrong by the difference.
    #:
    #: Gresham is why this is per value rather than per jurisdiction: 3.0100
    #: prints one subtraction list for minimum density and a shorter one for
    #: maximum, so inside a single city the floor and the ceiling are measured
    #: on different acres and each cites its own sentence.
    measured_on_cite: str | None = None
    measured_on_quote: str | None = None
    #: What this city's list takes off the lot, as far as anything here
    #: measures it (:mod:`flats.rules.net_area`, Steph's option A of
    #: 2026-10-02). None where the list has not been taught yet: the screen
    #: then keeps to the gross-area bound described above.
    net_area: NetArea | None = None
    #: The size of the acre the rate is printed per, where the code defines
    #: one that is not 43,560 square feet. Cornelius 18.20.050 (A): "A net
    #: acre is equal to 32,670 square feet". The screen measures density per
    #: 43,560 sq ft of lot, so `value` carries the rate restated per that acre
    #: and `before_acre` the rate the code prints; read unconverted, a floor
    #: of four per net acre would pass a lot a third again as large as the
    #: code allows. Carried with `measured_on` because the sentence that sizes
    #: the acre is the sentence that defines it, and cited by its quote.
    acre_sqft: float | None = None
    before_acre: float | None = None
    #: A yard the code prints for a single-story building and grows per story
    #: above it. Cornelius 18.35.050 (D)(2): "No rear yard shall be less than
    #: 10 feet in depth for a single-story structure, plus five feet per
    #: additional story". `before_story` keeps the printed 10, this the
    #: printed five, and `value` the yard owed by a building of
    #: :data:`~flats.rules.fields.DESIGN_STORIES` stories -- 15, which no
    #: sentence prints. Same bargain as `per_height_ft`, counted in stories
    #: rather than feet because that is what the code counts.
    plus_per_story_ft: float | None = None
    before_story: float | None = None
    #: A distance the code prints as so many feet PAST another standard's
    #: line rather than as a number of its own. Milwaukie 19.505.3.D.5.c: the
    #: building share counts buildings "located no further than 10 ft from the
    #: required setback line" -- the page prints 10 and never the 30 a 20 ft
    #: front setback comes to. `offset_from` names the standard whose line it
    #: is measured from (a setback, held in the same block, as `same_as`
    #: requires), `plus_ft` the printed feet, and `value` the sum the loader
    #: derives (Steph 2026-10-22, store as printed). A reader that measures
    #: each street line against its own required setback reads both off
    #: :attr:`flats.rules.resolver.Resolved.offset_from`.
    offset_from: str | None = None
    plus_ft: float | None = None
    #: A height stated in STORIES, where the code elsewhere fixes how tall a
    #: story may be. Hillsboro's residential tables print "2 1/2 stories or 35
    #: feet, whichever is less", and 12.50.140 B.6 says "a residential 'story'
    #: is considered to be not more than 10 feet" -- so the limit is 25 feet,
    #: and 25 is printed nowhere (Steph 2026-09-29: "Yes, that math holds").
    #: Same bargain as `per_height_ft`: the file states only what the code
    #: prints -- the story count against the table, the feet a story against
    #: the sentence that sets them, each with its own citation -- and `value`
    #: carries the product, because a building is checked against feet.
    stories: float | None = None
    story_ft: float | None = None
    story_ft_cite: str | None = None
    story_ft_quote: str | None = None
    #: A rule elsewhere in the code that changes this standard, turning on a
    #: fact nothing here measures. Fairview's Table 19.30.030.A prints 35 ft
    #: for a building height and 19.30.030(E) makes that conditional: a
    #: building within 20 ft of an existing single-storey building of 20 ft or
    #: less must step down to it. The trigger is the neighbour's building, and
    #: no layer held records one.
    #:
    #: Distinct from a variant, which states what the standard BECOMES; this
    #: says only that it moves. The distinction is not a convenience -- writing
    #: a number here would be inventing one, and leaving the qualifier out
    #: entirely would let the unqualified 35 certify a lot the code would not.
    #: So it is carried as a lever on a fact registered with no assumption,
    #: which is the existing machinery for "read, and waiting on data": the
    #: standard cannot be certified and the fact is named in the verdict.
    #:
    #: Distinct from ``measured_on`` for the opposite reason -- a denominator
    #: says the comparison rests on a quantity nobody surveyed, and this says
    #: the standard itself is not the whole rule.
    qualified_by: str | None = None
    #: Where the qualifying rule is printed. Required, and for the reason
    #: ``step_back`` requires the same: it is a second rule in a second place,
    #: and a claim that one exists is worth nothing without the sentence.
    qualified_cite: str | None = None
    qualified_quote: str | None = None
    #: Conditions under which this layer says nothing at all. Not an exemption
    #: -- an exemption is the answer "no such standard", and this is the
    #: absence of an answer, which lets a more specific layer supply one. OAR
    #: 660-046-0220 is why it exists: (2)(b) bars a Large City from applying a
    #: density maximum to a quadplex, and (3)(c) leaves the city a townhouse
    #: ceiling. One rule, two buildings, and the pod is both depending on how
    #: it is platted -- so the state value has to stand down on the split-plat
    #: path rather than cancel a standard that survives there.
    unless: tuple[str, ...] = ()
    #: The other side of ``unless``: conditions without which this layer says
    #: nothing at all. A standard a plan lays over part of a district -- East
    #: Hillsboro's Reedville subarea takes the city of Hillsboro's development
    #: standards on top of the county's (FOLLOWUPS 138) -- exists only inside
    #: the area, and the county district states no figure for the rest. That
    #: is silence outside, not an exemption: the county may simply not have
    #: been read for it, and an `exempt: true` base would claim it had.
    #: Several names are ANY one of them, not all: one sentence printed in
    #: two districts that never meet (Hillsboro 12.65.520.G and 12.68.520.E,
    #: South Hillsboro and Witch Hazel Village South) is one value inside
    #: either, each district's own citation carried by a variant.
    only_when: tuple[str, ...] = ()
    #: True where the zone was read and states no such standard at all --
    #: Portland's RX prints a front lot line and no lot area, and its parking
    #: chapter prints maximums and no minimum. Distinct from a zone that is
    #: silent because nobody has read it yet, which is a missing field, and
    #: from a standard of zero, which is a test every lot passes for a reason
    #: the code did not give. ``value`` is None and there is nothing to
    #: compare a lot against.
    exempt: bool = False

    @field_validator("preempts", mode="before")
    @classmethod
    def _read_preempts(cls, raw: object) -> Preempt:
        # `True` is what every rule file and every caller wrote before
        # preemption had a direction, and it still means "wins outright".
        # Accepted here rather than only in the loader so the model is the one
        # place that decides, whoever is constructing the value.
        return Preempt.read(raw)

    @property
    def trusted(self) -> bool:
        return self.status.trusted

    @property
    def definition(self) -> FieldDef:
        return field(self.name)

    @model_validator(mode="after")
    def _verified_needs_a_reviewer(self) -> Value:
        # A `verified` value with nobody's name on it is indistinguishable from
        # an unreviewed one, which defeats the whole lifecycle.
        if self.status is Status.verified and not (self.reviewer and self.reviewed):
            raise ValueError(
                f"{self.name}: status 'verified' requires both 'reviewer' and 'reviewed'"
            )
        return self

    @model_validator(mode="after")
    def _a_drawn_number_names_who_read_it(self) -> Value:
        # `drawn` is the one evidence form in this corpus a later reader cannot
        # check for themselves, so the two things it must carry are whose
        # reading it was and when. Without them it is an unsourced number with
        # a flag on it, which is worse than an unsourced number, because the
        # flag tells the readiness ledger to stop asking.
        _check_drawn(self.prov, self.name)
        return self

    @model_validator(mode="after")
    def _value_matches_kind(self) -> Value:
        if not self.exempt:
            check_kind(self.name, self.value)
        for variant in self.variants:
            if not variant.exempt:
                check_kind(self.name, variant.value)
        return self

    @model_validator(mode="after")
    def _per_dwelling_is_a_positive_area(self) -> Value:
        if self.per_dwelling is None:
            return self
        if self.name not in PER_DWELLING_FIELDS:
            raise ValueError(
                f"{self.name}: 'per_dwelling' applies to "
                f"{', '.join(sorted(PER_DWELLING_FIELDS))} — an area scales with "
                f"the number of dwellings and a width does not"
            )
        if self.per_dwelling <= 0:
            raise ValueError(f"{self.name}: per_dwelling {self.per_dwelling} is not an area")
        return self

    @model_validator(mode="after")
    def _sqft_per_unit_is_a_positive_area(self) -> Value:
        if self.sqft_per_unit is None:
            return self
        if self.name not in PER_UNIT_AREA_FIELDS:
            raise ValueError(
                f"{self.name}: 'sqft_per_unit' states a density as an area per "
                f"dwelling, and applies to {', '.join(sorted(PER_UNIT_AREA_FIELDS))}"
            )
        if self.sqft_per_unit <= 0:
            raise ValueError(f"{self.name}: sqft_per_unit {self.sqft_per_unit} is not an area")
        return self

    @model_validator(mode="after")
    def _spaces_total_is_a_count_of_spaces(self) -> Value:
        if self.spaces_total is None:
            return self
        if self.name not in PARKING_TOTAL_FIELDS:
            raise ValueError(
                f"{self.name}: 'spaces_total' states parking as a count for the "
                f"whole building, and applies to "
                f"{', '.join(sorted(PARKING_TOTAL_FIELDS))}"
            )
        if self.spaces_total <= 0:
            raise ValueError(
                f"{self.name}: spaces_total {self.spaces_total} is not a count "
                f"of spaces — a code that asks for none states 'exempt: true'"
            )
        return self

    @model_validator(mode="after")
    def _acres_is_a_positive_area(self) -> Value:
        if self.acres is None:
            return self
        if self.name not in ACRE_STATED_FIELDS:
            raise ValueError(
                f"{self.name}: 'acres' states an area in the unit rural codes "
                f"use, and applies to {', '.join(sorted(ACRE_STATED_FIELDS))}"
            )
        if self.acres <= 0:
            raise ValueError(f"{self.name}: acres {self.acres} is not an area")
        return self

    @model_validator(mode="after")
    def _metres_is_a_positive_length(self) -> Value:
        if self.metres is None:
            return self
        if field(self.name).kind != "length_ft":
            raise ValueError(
                f"{self.name}: 'metres' states a length in the unit the code "
                f"prints it in, and applies to length fields only"
            )
        if self.metres <= 0:
            raise ValueError(f"{self.name}: metres {self.metres} is not a length")
        return self

    @model_validator(mode="after")
    def _acres_per_dwelling_is_a_positive_area(self) -> Value:
        if self.acres_per_dwelling is None:
            return self
        if self.acres is not None:
            raise ValueError(
                f"{self.name}: an area is stated in acres or in acres per "
                f"dwelling unit, not both"
            )
        if self.name not in ACRE_PER_DWELLING_FIELDS:
            raise ValueError(
                f"{self.name}: 'acres_per_dwelling' states an area per dwelling "
                f"unit, and applies to "
                f"{', '.join(sorted(ACRE_PER_DWELLING_FIELDS))}"
            )
        if self.acres_per_dwelling <= 0:
            raise ValueError(
                f"{self.name}: acres_per_dwelling {self.acres_per_dwelling} "
                f"is not an area"
            )
        return self

    @model_validator(mode="after")
    def _a_story_count_says_how_tall_a_story_is(self) -> Value:
        if self.stories is None and self.story_ft is None:
            return self
        if self.name != "max_height_ft":
            raise ValueError(
                f"{self.name}: 'stories' states a height as a count of stories, "
                f"and applies to max_height_ft"
            )
        if self.stories is None or self.story_ft is None:
            raise ValueError(
                f"{self.name}: a height in stories needs both the count and the "
                f"feet a story may be"
            )
        if self.stories <= 0 or self.story_ft <= 0:
            raise ValueError(f"{self.name}: stories and story_ft must be positive")
        if not (self.story_ft_cite and self.story_ft_quote):
            raise ValueError(
                f"{self.name}: the feet a story may be is a rule somebody read; "
                f"cite and quote it"
            )
        return self

    @model_validator(mode="after")
    def _an_angle_off_the_top_faces_a_bearing(self) -> Value:
        if self.from_top_degrees is None:
            return self
        if self.name not in BEARING_FIELDS:
            raise ValueError(
                f"{self.name}: 'from_top_degrees' draws a line toward one "
                f"compass direction, and applies to "
                f"{', '.join(sorted(BEARING_FIELDS))}"
            )
        if not 0 < self.from_top_degrees < 90:
            raise ValueError(
                f"{self.name}: from_top_degrees {self.from_top_degrees} is not "
                f"an angle off the vertical"
            )
        return self

    @model_validator(mode="after")
    def _a_height_ratio_is_a_positive_divisor(self) -> Value:
        if self.per_height_ft is None:
            if self.floor_ft is None or self.same_as is not None:
                # A borrowing floors the same way and shares the field: "the
                # same distance as the required building setbacks... not less
                # than ten feet" is one sentence with a ratio's shape and a
                # field where the ratio would be.
                return self
            raise ValueError(
                f"{self.name}: 'floor_ft' is the least a height-proportional "
                f"or borrowed standard may come to, and there is neither a "
                f"ratio nor a 'same_as' here for it to floor"
            )
        if self.name not in HEIGHT_RATIO_FIELDS:
            raise ValueError(
                f"{self.name}: 'per_height_ft' states a standard as a ratio of "
                f"building height, and applies to "
                f"{', '.join(sorted(HEIGHT_RATIO_FIELDS))}"
            )
        if self.per_height_ft <= 0:
            raise ValueError(
                f"{self.name}: per_height_ft {self.per_height_ft} is not a ratio"
            )
        if self.floor_ft is not None and self.floor_ft < 0:
            raise ValueError(f"{self.name}: floor_ft {self.floor_ft} is not a distance")
        return self

    @model_validator(mode="after")
    def _a_step_back_states_both_halves_and_cites_them(self) -> Value:
        if self.name not in STEP_BACK_FIELDS and any(
            v.step_back_at_ft is not None for v in self.variants
        ):
            raise ValueError(
                f"{self.name}: 'step_back' states a height limit near a lot "
                f"line, and applies to {', '.join(sorted(STEP_BACK_FIELDS))}"
            )
        if self.step_back_at_ft is None:
            if self.step_back_rise is None and not (
                self.step_back_cite or self.step_back_quote
            ):
                return self
            raise ValueError(
                f"{self.name}: a step-back's rate and citation with no height "
                f"at the setback line for them to belong to"
            )
        if self.name not in STEP_BACK_FIELDS:
            raise ValueError(
                f"{self.name}: 'step_back' states a height limit near a lot "
                f"line, and applies to {', '.join(sorted(STEP_BACK_FIELDS))}"
            )
        if self.step_back_at_ft < 0:
            raise ValueError(
                f"{self.name}: step_back height {self.step_back_at_ft} is not a "
                f"distance"
            )
        if self.step_back_rise is None or self.step_back_rise <= 0:
            raise ValueError(
                f"{self.name}: a step-back rises at a rate the code prints — "
                f"state it as 'rise_per_ft'"
            )
        if not (self.step_back_cite and self.step_back_quote):
            # The district table and the step-back are two sentences, usually
            # in two chapters, and the value is neither of them on its own. A
            # reader handed only the table's citation would find the number the
            # file does not hold.
            raise ValueError(
                f"{self.name}: a step-back is a second rule in a second "
                f"section — cite and quote where it is printed, or half the "
                f"number has no provenance"
            )
        return self

    @model_validator(mode="after")
    def _a_borrowed_standard_is_measured_and_bound_the_same_way(self) -> Value:
        """What keeps `same_as` from becoming a pointer to anything.

        A standard stated by reference is still a standard, and the reference
        is sound only if the thing pointed at answers the same question. Two
        conditions do that work: the same unit, so the number means the same
        thing, and the same direction, so a floor floors it rather than
        capping it. A minimum parking setback borrowing a minimum building
        setback passes both; borrowing a maximum lot coverage passes neither,
        and would resolve to a percentage a lot is compared against in feet.
        """
        if self.same_as is None:
            return self
        if self.exempt or self.value is None:
            raise ValueError(
                f"{self.name}: 'same_as' states what this standard comes to, "
                f"and there is nothing here for it to have come to"
            )
        if self.same_as == self.name:
            raise ValueError(f"{self.name}: 'same_as' points at itself")
        try:
            lent = field(self.same_as)
        except KeyError as exc:
            raise ValueError(f"{self.name}: {exc.args[0]}") from exc
        mine = self.definition
        if lent.kind != mine.kind:
            raise ValueError(
                f"{self.name}: 'same_as' borrows {self.same_as}, which is a "
                f"{lent.kind} where this is a {mine.kind} -- a standard "
                f"stated as equal to another is measured in its unit"
            )
        if lent.is_maximum != mine.is_maximum:
            raise ValueError(
                f"{self.name}: 'same_as' borrows {self.same_as}, which binds "
                f"in the other direction -- a minimum equal to a maximum is "
                f"two rules, not one"
            )
        return self

    @model_validator(mode="after")
    def _a_qualifier_names_a_fact_nobody_can_answer_and_cites_it(self) -> Value:
        """The three things that keep this from becoming an escape hatch.

        A qualifier says the standard is not the whole rule and stops short of
        saying what the rule is. That is honest exactly once: when the trigger
        is a fact nothing measures. Where the fact IS answerable the rule can
        be encoded as a variant, and accepting a qualifier there would let a
        number that could have been written be left out with a citation
        attached -- provenance theatre over an unencoded standard.
        """
        if self.qualified_by is None:
            if self.qualified_cite or self.qualified_quote:
                raise ValueError(
                    f"{self.name}: a citation for a qualifying rule with no "
                    f"'qualified_by' fact for it to turn on"
                )
            return self

        try:
            fact = condition(self.qualified_by)
        except KeyError as exc:
            raise ValueError(exc.args[0]) from None
        if fact.kind != "site_fact" or fact.assume is not None:
            raise ValueError(
                f"{self.name}: 'qualified_by' is for a rule whose trigger "
                f"nothing measures, and {self.qualified_by} is a "
                f"{fact.kind} the registry answers — encode the rule as a "
                f"variant instead of citing it as unanswerable"
            )
        if self.qualified_by in {c for v in self.variants for c in v.when}:
            raise ValueError(
                f"{self.name}: states a variant for {self.qualified_by} and "
                f"also calls it unanswerable"
            )
        if not (self.qualified_cite and self.qualified_quote):
            raise ValueError(
                f"{self.name}: a qualifying rule is a second rule in a second "
                f"section — cite and quote where it is printed, or the claim "
                f"that the standard moves has no provenance"
            )
        return self

    @model_validator(mode="after")
    def _unless_names_registered_conditions(self) -> Value:
        for name in (*self.unless, *self.only_when):
            try:
                condition(name)
            except KeyError as exc:
                raise ValueError(exc.args[0]) from None
        overlap = set(self.unless) & {c for v in self.variants for c in v.when}
        if overlap:
            # A variant stating the number under a condition the value stands
            # down on is two answers to one question, and nothing downstream
            # could say which was meant.
            raise ValueError(
                f"{self.name}: stands down under {sorted(overlap)} and also states "
                f"a variant for it"
            )
        return self

    @model_validator(mode="after")
    def _an_exemption_caps_nothing(self) -> Value:
        # `cap` states the strictest a local layer may be, which is a sentence
        # about a number. An exemption has none: what it says is that the
        # standard is not there. Written together they would ask the resolver
        # to clip a local value back to an absence.
        if self.exempt and self.preempts is Preempt.cap:
            raise ValueError(
                f"{self.name}: an exempt value states no number, so it caps "
                f"nothing — use 'preempts: always' to bar a local layer from "
                f"reinstating the standard"
            )
        return self

    @model_validator(mode="after")
    def _measured_on_names_a_registered_fact(self) -> Value:
        if self.measured_on is None:
            return self
        if self.name not in MEASURED_ON_FIELDS:
            raise ValueError(
                f"{self.name}: 'measured_on' names the quantity a rate is "
                f"computed on, and applies to {', '.join(sorted(MEASURED_ON_FIELDS))}"
            )
        try:
            fact = condition(self.measured_on)
        except KeyError as exc:
            raise ValueError(exc.args[0]) from None
        if fact.assume is not None:
            # A denominator with an assumption behind it would let a lot come
            # back GREEN on arithmetic nobody did. The point of naming it is
            # that it is unknown.
            raise ValueError(
                f"{self.name}: {self.measured_on!r} is assumed {fact.assume}, so "
                f"naming it here would certify a rate nothing measured"
            )
        if not (self.measured_on_cite and self.measured_on_quote):
            # The denominator is the other half of the number. A rate whose
            # acre nobody defined is a rate nobody can check, and "net acre"
            # is not one meaning -- it is whatever this code subtracts, which
            # differs city to city and, in Gresham, between the floor and the
            # ceiling of the same zone.
            raise ValueError(
                f"{self.name}: 'measured_on' names a quantity this code defines "
                f"for itself — cite and quote where {self.measured_on!r} is "
                f"defined, or the rate has no denominator anyone can read"
            )
        return self

    @model_validator(mode="after")
    def _a_subtraction_list_belongs_to_a_net_area(self) -> Value:
        if self.net_area is not None and self.measured_on != "net_developable_area":
            raise ValueError(
                f"{self.name}: 'less' lists what a net area subtracts, and this "
                f"value is measured on {self.measured_on!r}"
            )
        return self

    @model_validator(mode="after")
    def _an_offset_is_feet_past_a_setback_line(self) -> Value:
        """`offset_from` and `plus_ft` come together, add feet to a setback's
        feet, and state the sum they come to."""
        if self.offset_from is None and self.plus_ft is None:
            return self
        if self.offset_from is None or self.plus_ft is None:
            raise ValueError(
                f"{self.name}: a distance past another standard's line needs "
                f"both the standard ('offset_from') and the feet ('plus_ft')"
            )
        if self.exempt or self.value is None:
            raise ValueError(
                f"{self.name}: 'offset_from' states what this standard comes "
                f"to, and there is nothing here for it to have come to"
            )
        if self.offset_from == self.name:
            raise ValueError(f"{self.name}: 'offset_from' points at itself")
        try:
            lent = field(self.offset_from)
        except KeyError as exc:
            raise ValueError(f"{self.name}: {exc.args[0]}") from exc
        if (
            self.definition.kind != "length_ft"
            or lent.kind != "length_ft"
            or not self.offset_from.startswith("setback_")
        ):
            raise ValueError(
                f"{self.name}: 'offset_from' measures feet past a required "
                f"setback line, and {self.offset_from} is not a setback in feet"
            )
        if isinstance(self.plus_ft, bool) or self.plus_ft <= 0:
            raise ValueError(f"{self.name}: plus_ft {self.plus_ft} is not a distance")
        return self

    @model_validator(mode="after")
    def _a_yard_per_story_is_a_yard(self) -> Value:
        if self.plus_per_story_ft is None and self.before_story is None:
            return self
        if self.plus_per_story_ft is None or self.before_story is None:
            raise ValueError(
                f"{self.name}: a yard grown per story needs both the "
                f"single-story figure and the growth per story"
            )
        if self.name not in HEIGHT_RATIO_FIELDS:
            raise ValueError(
                f"{self.name}: 'plus_per_story_ft' grows a yard with the "
                f"building, and applies to "
                f"{', '.join(sorted(HEIGHT_RATIO_FIELDS))}"
            )
        if self.plus_per_story_ft <= 0:
            raise ValueError(
                f"{self.name}: plus_per_story_ft {self.plus_per_story_ft} is "
                f"not a distance"
            )
        return self

    @model_validator(mode="after")
    def _an_acre_of_its_own_is_a_denominator(self) -> Value:
        if self.acre_sqft is None and self.before_acre is None:
            return self
        if self.measured_on is None:
            raise ValueError(
                f"{self.name}: 'acre_sqft' sizes the acre a rate is measured "
                f"on, and there is no 'measured_on' naming that acre"
            )
        if self.acre_sqft is None or self.before_acre is None:
            raise ValueError(
                f"{self.name}: a rate per a city's own acre needs both the "
                f"printed rate and the size of the acre"
            )
        if self.acre_sqft <= 0:
            raise ValueError(f"{self.name}: acre_sqft {self.acre_sqft} is not an area")
        return self

    @model_validator(mode="after")
    def _denominator_citation_needs_a_denominator(self) -> Value:
        if (self.measured_on_cite or self.measured_on_quote) and self.measured_on is None:
            raise ValueError(
                f"{self.name}: a definition of the quantity a rate is measured "
                f"on, with no 'measured_on' saying the rate is measured on it"
            )
        return self

    @model_validator(mode="after")
    def _exempt_carries_no_number(self) -> Value:
        # A value that said both "the code states no such standard" and "5"
        # would leave every reader of the file guessing which half to believe.
        if self.exempt and self.value is not None:
            raise ValueError(
                f"{self.name}: an exempt value states no number — the standard does not apply"
            )
        return self

    @model_validator(mode="after")
    def _variants_are_distinguishable(self) -> Value:
        seen: set[tuple[str, ...]] = set()
        for variant in self.variants:
            if not variant.when and not variant.bands:
                # A variant with nothing selecting it is the base value written
                # twice, and nothing downstream could say which one applies.
                raise ValueError(
                    f"{self.name}: a variant must state the condition(s) or the "
                    f"lot band it applies under"
                )
            key = variant.key
            if key in seen:
                raise ValueError(
                    f"{self.name}: two variants apply under the same conditions "
                    f"{sorted(key)} — one of them is wrong"
                )
            seen.add(key)
        return self

    @model_validator(mode="after")
    def _bands_do_not_overlap(self) -> Value:
        """Two columns of a banded table may not both claim the same lot.

        The bands are read off a table row by row, and a transcription that
        types 4,999 as 4,099 leaves a hole, while one that types 5,999 leaves
        an overlap. The hole is visible — a lot in it falls through to the
        base. The overlap is not: whichever variant sorted first would win,
        silently and differently per field.
        """
        banded = [v for v in self.variants if v.bands]
        for i, a in enumerate(banded):
            for b in banded[i + 1 :]:
                if frozenset(a.when) != frozenset(b.when):
                    continue
                by_a = {x.measure: x for x in a.bands}
                by_b = {x.measure: x for x in b.bands}
                if set(by_a) != set(by_b):
                    # Different measures are a narrowing, not two columns of
                    # one table: "over 10,000 sq ft" against "over 10,000 sq
                    # ft and under 100 ft wide" is the pair 4.113(.02)A.2
                    # writes, and the deeper one wins at resolution.
                    continue
                if all(_bands_overlap(by_a[m], by_b[m]) for m in by_a):
                    raise ValueError(
                        f"{self.name}: lot bands {'+'.join(x.token for x in a.bands)} "
                        f"and {'+'.join(x.token for x in b.bands)} overlap — a lot "
                        f"in both would take whichever sorted first"
                    )
        return self

    # -- reading a value under a configuration -------------------------

    @property
    def levers(self) -> frozenset[str]:
        """Conditions that change this standard.

        What makes the batch view possible: a lever is worth offering only when
        flipping it moves a number some lot in the selection is bound by.
        """
        held = frozenset(
            c for variant in self.variants for c in (*variant.when, *variant.unless)
        )
        return held | ({self.qualified_by} if self.qualified_by else frozenset())

    @property
    def waivers(self) -> frozenset[str]:
        """Conditions under which some variant says the standard does not
        exist here (an ``exempt: true`` variant). A lot that misses the
        number while one of these went unanswered has not missed a standard
        that certainly applies to it (PCC 33.120.206.C.2.b, FOLLOWUPS 68)."""
        return frozenset(c for v in self.variants if v.exempt for c in v.when)



    @property
    def banded(self) -> bool:
        """True when the code states this standard per lot-size column.

        Load-bearing at the call site: the base of a banded standard is the
        residual column, not a safe default, so a screen that cannot measure
        the lot must not quietly use it.
        """
        return any(v.bands for v in self.variants)

    def under(
        self,
        active: Collection[str] = (),
        lot: Mapping[str, float] | None = None,
    ) -> Effective:
        """The value that applies when these conditions hold, on this lot.

        A variant applies when every condition it names is active and every
        band it carries contains the lot. The most specific match wins —
        "affordable and corner" beats "affordable" — because a code that states
        both meant the pair to be different from either alone. A band counts
        toward specificity for the same reason a condition does, and so does
        each further band.

        A winner stated as a share of the lot's width is turned into feet
        here, from the lot's measured width; a lot whose width is unmeasured
        is refused the same way an unmeasured lot is refused against a band.

        Two equally-specific matches are not resolved. Picking one would mean
        guessing which of two encoded rules the drafters meant, and that guess
        would be invisible in the output. The ambiguity is reported instead and
        the screen routes the lot to UNKNOWN, which is what not knowing is.

        An unmeasured lot against a banded standard is that same refusal. The
        base is the table's last column, so falling through to it would hand a
        2,000 sq ft lot the setbacks written for 7,000 sq ft ones and call the
        answer known.
        """
        if not self.variants:
            return Effective(
                self.value,
                self.prov,
                self.status,
                self.reviewer,
                self.reviewed,
                exempt=self.exempt,
            )
        held = set(active)
        matches = []
        unmeasured: list[Variant] = []
        for v in self.variants:
            if not set(v.when) <= held:
                continue
            if not set(v.unless).isdisjoint(held):
                continue
            verdicts = [(b, b.holds(lot)) for b in v.bands]
            if any(h is False for _, h in verdicts):
                # Outside one of its bands, so not this variant -- whatever
                # the other bands could or could not tell. A 9,000 sq ft lot
                # with no measured width is not in a column written for lots
                # over 10,000, and refusing it for the width it lacks would
                # route it to UNKNOWN over a number it cannot owe.
                continue
            if any(h is None for _, h in verdicts):
                unmeasured.extend(b for b, h in verdicts if h is None)
                continue
            matches.append(v)
        if unmeasured:
            return Effective(
                self.value,
                self.prov,
                self.status,
                self.reviewer,
                self.reviewed,
                ambiguous=tuple(sorted({b.token for b in unmeasured})),
                exempt=self.exempt,
            )
        if not matches:
            return Effective(
                self.value,
                self.prov,
                self.status,
                self.reviewer,
                self.reviewed,
                exempt=self.exempt,
            )
        deepest = max(_depth(v) for v in matches)
        best = [v for v in matches if _depth(v) == deepest]
        # Two equally specific readings that print the same answer are not a
        # question (2026-12-05, lane holds-reading): Oregon City's historic
        # overlay and (until 2026-12-12) its greenway each closed the quadplex, Wilsonville RN's
        # corner and its over-10,000 sq ft band each ask 10 ft of side yard.
        # The first in the code's order carries the citation.
        if len(best) > 1 and not _agree(best):
            return Effective(
                self.value,
                self.prov,
                self.status,
                self.reviewer,
                self.reviewed,
                ambiguous=tuple(sorted("+".join(v.key) for v in best)),
                exempt=self.exempt,
            )
        winner = best[0]
        if isinstance(winner.value, LotWidthShare):
            measure = winner.value.of
            width = None if lot is None else lot.get(measure)
            if width is None:
                # The sentence selected this lot and the number it states is
                # a share of a width nobody measured. Same refusal as an
                # unmeasured lot against a band: the base is the wrong
                # column, and handing it over would call the answer known.
                return Effective(
                    self.value,
                    self.prov,
                    self.status,
                    self.reviewer,
                    self.reviewed,
                    ambiguous=(f"{measure}:unmeasured",),
                    exempt=self.exempt,
                )
            return Effective(
                winner.value.feet(width),
                winner.prov,
                winner.status,
                winner.reviewer,
                winner.reviewed,
                when=winner.key,
                lot_width_share=winner.value,
            )
        return Effective(
            winner.value,
            winner.prov,
            winner.status,
            winner.reviewer,
            winner.reviewed,
            whole_project=(
                winner.per_dwelling is not None
                or winner.acres_per_dwelling is not None
            ),
            when=winner.key,
            exempt=winner.exempt,
            reduce_pct=winner.reduce_pct,
            measured_on=winner.measured_on,
            net_area=winner.net_area,
        )


def _bands_overlap(a: Band, b: Band) -> bool:
    """Whether two bands on one measure share a lot.

    Touching at a single point is an overlap only when the lower bound
    includes that point: "over 10,000" and "up to 10,000" meet at 10,000 and
    share no lot.
    """
    (lo_a, closed_a), (lo_b, closed_b) = a.lower, b.lower
    if lo_a == lo_b:
        low, closed = lo_a, closed_a and closed_b
    elif lo_a > lo_b:
        low, closed = lo_a, closed_a
    else:
        low, closed = lo_b, closed_b
    high = min(a.upper, b.upper)
    high_closed = (a.upper_closed or a.upper > high) and (b.upper_closed or b.upper > high)
    return low < high or (low == high and closed and high_closed)


def _agree(variants: Sequence[Variant]) -> bool:
    """Whether every variant gives the same answer: the same value, both
    exempt or neither, and the same printed figure behind a step-back."""
    first = variants[0]
    key = (first.value, first.exempt, first.before_step_back)
    return all((v.value, v.exempt, v.before_step_back) == key for v in variants[1:])


def _depth(v: Variant) -> int:
    """How specific a variant is — every thing that had to be true to pick it."""
    return len(v.when) + len(v.bands) + len(v.unless)


def check_kind(name: str, v: Any) -> None:
    """Whatever this field is declared to hold, is this that?

    Shared by a value and by every variant of it. A variant is a different
    number under a different condition, not a different kind of thing, so
    "10 ft. when affordable" is checked exactly as the base 5 ft. was.
    """
    fd = field(name)
    kind = fd.kind
    if v is None:
        raise ValueError(f"{name}: value may not be null — omit the field instead")
    if isinstance(v, LotWidthShare):
        # A share of the lot's width comes to feet, so it is a length and
        # nothing else: a lot area or a count stated as a share of a width
        # would be a sentence no code writes.
        if kind != "length_ft":
            raise ValueError(
                f"{name}: a share of the lot width is a length, and this field holds a {kind}"
            )
        return
    if kind == "bool":
        if not isinstance(v, bool):
            raise ValueError(f"{name}: expected a boolean, got {type(v).__name__}")
    elif kind == "count":
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError(f"{name}: expected a non-negative integer, got {v!r}")
    elif kind in ("length_ft", "area_sqft", "ratio", "percent"):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise ValueError(f"{name}: expected a non-negative number, got {v!r}")
        if kind == "percent" and v > 100:
            raise ValueError(f"{name}: percent value {v} exceeds 100")
    elif kind == "curve":
        _validate_curve(name, v)
    elif kind == "street_table":
        _validate_street_table(name, v)
    elif kind == "enum":
        if v not in fd.choices:
            raise ValueError(f"{name}: {v!r} not one of {list(fd.choices)}")


def _validate_street_table(name: str, v: Any) -> None:
    """A street table is [[street as the code prints it, feet], ...].

    ``feet`` may be null where the code names the street and prints no figure
    for it -- King City 16.80.060 A.2.a, Pacific Highway "as determined by the
    Oregon Department of Transportation". The row says the street is listed;
    it is read as a street the screen cannot name (flats/geom/dedication.py),
    never as zero and never as a figure borrowed from another code.
    """
    if not isinstance(v, list) or not v:
        raise ValueError(f"{name}: expected a non-empty list of [street, feet] rows")
    if all(isinstance(row, (list, tuple)) and len(row) == 2 and row[1] is None for row in v):
        raise ValueError(f"{name}: every row is without a figure; a table must print at least one")
    for i, row in enumerate(v):
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ValueError(f"{name}: row {i} must be [street, feet]")
        street, ft = row
        if not isinstance(street, str) or not street.strip():
            raise ValueError(f"{name}: row {i} street must be a non-empty string, got {street!r}")
        if ft is None:
            continue
        if isinstance(ft, bool) or not isinstance(ft, (int, float)) or ft < 0:
            raise ValueError(f"{name}: row {i} feet must be a non-negative number, got {ft!r}")


def _validate_curve(name: str, v: Any) -> None:
    """A coverage curve is an ascending table of [lot_floor, base_sqft, pct_over]."""
    if not isinstance(v, list) or not v:
        raise ValueError(f"{name}: expected a non-empty list of tiers")
    last_floor = -1.0
    for i, tier in enumerate(v):
        if not isinstance(tier, (list, tuple)) or len(tier) != 3:
            raise ValueError(f"{name}: tier {i} must be [lot_sqft_floor, base_sqft, pct_over_floor]")
        floor, base, pct = tier
        for label, n in (("floor", floor), ("base", base), ("pct", pct)):
            if isinstance(n, bool) or not isinstance(n, (int, float)) or n < 0:
                raise ValueError(f"{name}: tier {i} {label} must be a non-negative number, got {n!r}")
        if floor <= last_floor:
            raise ValueError(f"{name}: tier {i} floor {floor} must exceed the previous tier's {last_floor}")
        last_floor = float(floor)


#: The pseudo-field an incorporation clause is signed under. It shares the
#: verification key space with real standards, because it is the same kind of
#: claim: somebody read a sentence and says this is what it means.
LIKE = "like"


class Incorporation(BaseModel):
    """This zone's standards are another zone's, by reference.

    Fairview's VSF zone states no dimensional standards at all. It says the R-6
    standards apply — in a different chapter — and carries a conflict clause
    naming which text governs where the two disagree. That is a common shape and
    it cannot be encoded by copying R-6's numbers across: the copies would stop
    tracking their source the first time R-6 is amended, silently, and no
    reviewer looking at VSF would have any way to notice.

    So the reference is the encoding. VSF holds a pointer and whatever it states
    for itself; resolution reads R-6 through it and every resolved value still
    cites the R-6 section it was actually read from.
    """

    model_config = ConfigDict(frozen=True)

    #: The zone code adopted. Looked up in this layer, then up the hierarchy —
    #: a city adopting a county zone is the same shape as adopting its own.
    zone: str = Field(min_length=1)
    #: Which text governs where both state the same standard. Codes write it
    #: both ways, so it is read from the conflict clause rather than assumed.
    wins: str = Field(default="local", pattern="^(local|referenced)$")
    prov: Provenance
    status: Status = Status.draft
    reviewer: str | None = None
    reviewed: date | None = None

    @property
    def trusted(self) -> bool:
        return self.status.trusted

    @model_validator(mode="after")
    def _verified_needs_a_reviewer(self) -> Incorporation:
        if self.status is Status.verified and not (self.reviewer and self.reviewed):
            raise ValueError("a verified incorporation requires both 'reviewer' and 'reviewed'")
        return self


class Wanted(BaseModel):
    """A standard somebody believed, that no stored passage says.

    It is not a rule. A number with a citation but no quote has never been read
    against the code — the citation names a chapter, and nothing in the store
    proves the chapter says it. FLATS will not screen on it and will not print
    it: a value that cannot be shown to a planner is a value that cannot be
    defended, and one that quietly decides a lot is buildable is worse than a
    gap, because a gap is visible.

    So it is loaded here instead of into the zone, and becomes work: find the
    passage, quote it, and the number turns back into a rule. What it was
    believed to be is kept, because a searcher who knows the answer is probably
    "10 feet" finds it faster than one starting from nothing.
    """

    model_config = ConfigDict(frozen=True)

    zone: str
    field: str
    #: The rule it would have been, kept whole: the number somebody believed,
    #: the chapter they cited, the exceptions they wrote. A searcher who knows
    #: the answer is probably "10 feet" in PCC 33.110.220 finds the passage far
    #: faster than one starting from nothing, and every encoding tool that
    #: hunts quotes already knows how to read a Value.
    value: Value

    @property
    def cite(self) -> str:
        return self.value.prov.cite

    @property
    def url(self) -> str:
        return self.value.prov.url


class Zone(BaseModel):
    """One base zone within one jurisdiction layer."""

    model_config = ConfigDict(frozen=True)

    zone: str
    values: dict[str, Value] = Field(default_factory=dict)
    notes: str | None = None
    #: Clause-ledger ids asserted to cover this zone's code section. Populated
    #: by the RASE extraction pass; completeness is checked in `ledger.py`.
    clauses: tuple[str, ...] = ()
    #: Another zone whose standards this one adopts. See :class:`Incorporation`.
    like: Incorporation | None = None
    #: False where the zone is not "Zoned for Residential Use" -- from
    #: 2027-01-01 the meaning of ORS 197A.420(1)(j) (OAR 660-046-0020(20),
    #: or/660/660-046-0020.txt#L134): residential base zoning that "Allows the
    #: development of a detached single-unit dwelling" and "Is not zoned
    #: primarily for commercial, industrial, agricultural or public uses"
    #: (or/clackamas/johnson-city/ors.197a.420.txt#L84-L99) -- so the
    #: middle-housing reliefs that 660-046-0010(2) scopes out
    #: (or/660/660-046-0010.txt#L8) do not reach it. That covers both 2026
    #: limbs: a commercial zone, and a residential zone that allows no new
    #: detached house. Markers that cite "660-046-0010(2)(a)" or "(b)" name
    #: the 2026 limbs; the test is the same one.
    #: None is unclassified and keeps the hierarchy as it was. Marking a zone
    #: False only ever takes state relief away, never adds it.
    residential_use: bool | None = None
    #: Code section numbers whose text states this zone's standards — "4.122",
    #: "19.115". Declared rather than inferred: most codes state standards in
    #: prose under a per-zone heading, and a paragraph is bound to a zone only
    #: by the section enclosing it. Guessing which heading means which zone
    #: would attribute one zone's setback to another, so an encoder says it
    #: once and a reviewer can check the claim in one glance.
    section: tuple[str, ...] = ()
    #: Adopted changes to this zone that take effect on a date. Every one is
    #: kept whatever the date, so a page can say what is coming and what has
    #: arrived. See :class:`Amendment`.
    amended: tuple[Amendment, ...] = ()
    #: The id of the amendment whose text this block *is*, when the corpus
    #: was loaded for a date on or after it took effect; None for the text as
    #: the codified chapter prints it.
    in_force: str | None = None

    def pending(self, on: date) -> tuple[Amendment, ...]:
        """The adopted changes not yet in force on ``on``."""
        return tuple(a for a in self.amended if not a.in_force(on))

    @property
    def trusted(self) -> bool:
        """A zone is trusted only when every value it carries is verified.

        One draft or stale value poisons the zone: the screen cannot tell which
        answer the untrusted number changed, so the whole zone routes to REVIEW.

        A zone that borrows is judged on what it holds locally; whether the
        borrowed half is trusted is a question about the zone it borrowed from,
        and the resolver answers it there. What is required here is that the
        *claim* to borrow has been read — an unverified reference could be
        pointing at the wrong zone entirely.
        """
        if self.like is not None:
            return self.like.trusted and all(v.trusted for v in self.values.values())
        return bool(self.values) and all(v.trusted for v in self.values.values())

    def untrusted_fields(self) -> tuple[str, ...]:
        out = sorted(n for n, v in self.values.items() if not v.trusted)
        if self.like is not None and not self.like.trusted:
            out.append(LIKE)
        return tuple(out)


class Amendment(BaseModel):
    """An adopted change to a zone that takes effect on a later date.

    A council adopts an ordinance on one day and names the day it takes
    effect, and the codified chapter catches up some time after that. The
    ordinance governs from its effective date whether or not the chapter has
    been reprinted, so the law in force on a run date is not the chapter we
    hold. Portland's RICAP 11 is the case this was written for: adopted
    2026-08-06, in force 2026-11-01, opening CI1 to Household Living under
    the RM1 standards, with Title 33 still printing the N.

    The encoding is the zone as it will read: a whole replacement block,
    parsed and checked like any other zone the day it is written, which the
    loader puts in place of the codified block when the corpus is loaded for
    a date on or after ``effective`` (:func:`flats.rules.loader.load_rules`).
    Nothing expires and nothing is edited on the day; the date does it. When
    the chapter is reprinted with the change in it, the codified block is
    re-read and the amendment comes off.
    """

    model_config = ConfigDict(frozen=True)

    #: Short and stable: it names the amendment in run keys and run records.
    id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    #: How a person would name it -- "RICAP 11 (Ordinance 192213)".
    label: str = Field(min_length=3)
    adopted: date
    effective: date
    #: The adopting text: the exhibit, the page, and the lines that say it.
    prov: Provenance
    #: What it does to this zone, in words, for the lot page.
    effect: str = Field(min_length=3)
    #: The zone as it reads once in force.
    zone: Zone

    def in_force(self, on: date) -> bool:
        return on >= self.effective

    @model_validator(mode="after")
    def _effective_follows_adoption(self) -> Amendment:
        if self.effective < self.adopted:
            raise ValueError("an amendment cannot take effect before it was adopted")
        if self.zone.amended:
            raise ValueError("an amendment's zone block cannot carry amendments of its own")
        return self


Zone.model_rebuild()


class CodeDocument(BaseModel):
    """One document that holds part of a jurisdiction's code.

    Which URL serves the actual ordinance text — as opposed to a landing page,
    a table of contents, or a JavaScript shell — is per-jurisdiction knowledge
    that somebody worked out once, usually by trying four of them. Leaving it
    in the shell history of whoever was encoding that week is how a coverage
    gap becomes permanent, and it is why nothing could re-fetch the corpus to
    watch it for amendments.

    So it is declared beside the rules it backs, and re-fetching a jurisdiction
    is one command that needs no arguments.
    """

    model_config = ConfigDict(frozen=True)

    #: Chapter or section number, e.g. "33.110". Becomes the stored filename,
    #: so it is what every quote in this jurisdiction points into.
    id: str = Field(min_length=1)
    url: str = Field(min_length=5)
    title: str = ""
    #: Literal marker where the stored slice begins. Codifier boilerplate churns
    #: constantly and the ordinance rarely does, so storing the chapter rather
    #: than the page is what keeps drift detection meaningful.
    start: str = ""
    end: str = ""
    #: Which occurrence of ``start`` opens the slice. A chapter PDF lists every
    #: section in its contents before printing any of them, so this is often 2.
    nth: int = Field(default=1, ge=1)
    #: How a PDF's text is pulled out. ``layout`` keeps horizontal geometry,
    #: which is what lets a table cell stay under its zone's column — the
    #: default because losing that silently mis-attributes numbers. ``plain``
    #: is for the PDFs where layout mode fuses words together
    #: ("areasintheCity..."), which blinds every subject phrase; declared by
    #: whoever measured the document, like everything else in this block.
    #: ``layout-scaled`` is layout for a PDF whose pages set the font at size 1
    #: and scale it in the text matrix (Acrobat-edited pages do): plain layout
    #: counts every gap many times over and splits words (see ``pdf_hold``).
    extraction: str = Field(default="layout", pattern="^(layout|layout-scaled|plain)$")
    #: True where this document's text layer is letter-spaced — kerning pairs
    #: come out as spaces, so "10,000 square feet" arrives as "1 0 , 000 squ
    #: are f eet" and no reader can key on it. Declared, never guessed: the
    #: repair joins digits across a single space, and in a table whose cells
    #: are single digits that is two cells, not one number. Somebody looks at
    #: the stored text and says so.
    spaced: bool = False
    #: True where this document's tables print footnote markers hard against
    #: the numbers they mark -- Milwaukie's "Street side yard 154" is fifteen
    #: feet with note 4, not a hundred and fifty-four. Declared, never
    #: guessed: in a table that really does state 154, guessing would let the
    #: corroboration check bless an encoding of 15.
    glued_markers: bool = False
    #: Set only for a genuinely short section, and only by somebody who has read
    #: it. Never to silence a URL that is serving the wrong thing.
    allow_thin: bool = False
    #: The line span, "L834-L4015", where this document holds the
    #: jurisdiction's definitions -- for codes that print their glossary inside
    #: a chapter rather than as one. Oregon City's Title 17 defines 334 terms
    #: in Chapter 17.04 and publishes no separate definitions document, so
    #: matching on a document's name found nothing and the whole city read as a
    #: code that defines no words. It defines more of them than most.
    #:
    #: A span rather than a second fetch: the text is already stored, the
    #: quotes already point into it, and re-slicing the same PDF under a second
    #: id would give one sentence two citations.
    definitions_at: str = ""

    #:
    #: Several ranges, comma-separated, where a chapter prints more than one
    #: glossary and they do not read as one alphabet: King City's 16.24.020
    #: (the alphabet) and 16.24.030 (land use types, sorted by category), whose
    #: "single-family attached ... Also referred to as a townhome or townhouse"
    #: sat outside the one range a span could hold (FOLLOWUPS 232). Each range
    #: is read as a glossary of its own. A range followed by "by category" is
    #: a list the codifier sorted by kind rather than by letter, so it is not
    #: judged by the alphabet: "L20-L1117, L1119-L1512 by category".

    @field_validator("definitions_at")
    @classmethod
    def _span_is_a_line_range(cls, raw: str) -> str:
        if not raw:
            return raw
        last_end = 0
        for part in raw.split(","):
            match = re.fullmatch(r"L(\d+)-L(\d+)(?:\s+by category)?", part.strip())
            if match is None:
                raise ValueError(
                    f"definitions_at {raw!r}: expected a line range like 'L834-L4015'"
                )
            first, last = int(match.group(1)), int(match.group(2))
            if first < 1 or last < first or first <= last_end:
                raise ValueError(f"definitions_at {raw!r}: not a range")
            last_end = last
        return ", ".join(part.strip() for part in raw.split(","))

    @property
    def definition_spans(self) -> tuple[tuple[int, int], ...]:
        """``definitions_at`` as 1-based inclusive (first, last) line pairs."""
        out: list[tuple[int, int]] = []
        for part in self.definitions_at.split(",") if self.definitions_at else ():
            first, _, last = part.strip().split()[0].partition("-")
            out.append((int(first.lstrip("L")), int(last.lstrip("L"))))
        return tuple(out)

    @property
    def spans_by_category(self) -> frozenset[tuple[int, int]]:
        """The ranges marked "by category": sorted by kind, not by letter."""
        parts = self.definitions_at.split(",") if self.definitions_at else []
        return frozenset(
            span
            for span, part in zip(self.definition_spans, parts)
            if part.strip().endswith("by category")
        )

    @model_validator(mode="after")
    def _id_is_a_filename(self) -> CodeDocument:
        if "/" in self.id or "\\" in self.id:
            raise ValueError(f"document id {self.id!r} may not contain a path separator")
        return self


class Layer(BaseModel):
    """One node of the state → county → city hierarchy.

    ``defaults`` are values that apply to every zone in the layer unless a more
    specific layer or the zone itself overrides them. State preemption
    (OAR 660-046 parking caps, for instance) lives here.
    """

    model_config = ConfigDict(frozen=True)

    layer: str = Field(description="Hierarchy path, e.g. 'or/41051-multnomah/4159000-portland'.")
    kind: str = Field(description="state | county | city | unincorporated")
    label: str
    eligible: bool = True
    #: Explicit Large City status for jurisdiction-scoped state standards.
    #: None preserves existing inheritance until a layer is classified.
    large_city: bool | None = None
    defaults: dict[str, Value] = Field(default_factory=dict)
    zones: dict[str, Zone] = Field(default_factory=dict)
    notes: str | None = None
    #: Standards this layer claimed but cannot show — see :class:`Wanted`. Held
    #: on the layer rather than dropped silently, so "we do not know" is a thing
    #: the system can say out loud rather than an absence somebody has to notice.
    wanted: tuple[Wanted, ...] = ()
    #: Ingest hints — which GIS zoning layer and attribute carry this layer's
    #: zone codes. Not a zoning standard; kept beside them for locality.
    ingest: dict[str, Any] = Field(default_factory=dict)
    #: The documents this jurisdiction's rules are read from.
    code: tuple[CodeDocument, ...] = ()
    #: Sections this layer's documents point at, which somebody has read and
    #: ruled do not reach this building — keyed by the section number the
    #: cross-reference ledger prints, valued by why.
    #:
    #: The ledger can only see whether a chapter is in the store, so a
    #: reference correctly disposed of by reading it stays at the top of the
    #: queue forever. Gladstone's 17.62.070 was the loudest reference in the
    #: county at ten mentions, all ten beside a number this screen uses, and
    #: all ten the same sentence about manufactured homes in a mobile home
    #: park. A queue whose first row is permanently a settled question teaches
    #: the person working it to skip rows, which is the failure this whole
    #: ledger exists to prevent.
    #:
    #: Not a substitute for fetching. What it records is the one outcome a
    #: fetch cannot produce: the chapter is about somebody else's building.
    crossrefs: dict[str, Ruling] = Field(default_factory=dict)
    #: Sections of this layer's own documents that have been read and ruled out
    #: of the reading queues, keyed ``"<document>#<section>"``. The
    #: cross-reference ledger's twin, one step nearer home: ``crossrefs``
    #: records a chapter we cannot open, this records a chapter we opened and
    #: decided about.
    #:
    #: The value carries the queue that asked, the outcome, the note, and the
    #: fingerprint of the section as it read when the decision was made. That
    #: last one is what keeps the queue honest -- when a document is re-fetched
    #: and the section moves, the ruling stops matching and the card reopens
    #: rather than staying closed against words nobody has seen.
    readings: dict[str, "Reading"] = Field(default_factory=dict)
    #: What the words our standards are written in mean here, keyed by the word
    #: as :data:`flats.encode.words.GOVERNS` names it. The third ledger of the
    #: same shape, and the one that sits *underneath* the other two: a number
    #: read correctly out of a sentence is still wrong if the sentence measures
    #: it in a word this city defines its own way.
    #:
    #: Shares :class:`Reading` with the reading queues rather than inventing a
    #: near-identical model. ``queue`` holds the standing the card had when it
    #: was answered -- defined, silent or unread -- because the answer only
    #: makes sense against the question, and ``fingerprint`` holds the
    #: definition text as it read, so a re-extracted glossary reopens the card
    #: instead of leaving it closed against words that have since changed.
    words: dict[str, "Reading"] = Field(default_factory=dict)
    #: How this jurisdiction decides a term the rules hang variants on. Held
    #: per layer because four codes define "corner lot" four incompatible ways
    #: and a borrowed default is a wrong answer rather than a safe one. See
    #: :mod:`flats.rules.definitions`. Empty means unread, not "the usual one".
    definitions: dict[str, Any] = Field(default_factory=dict)

    #: Layer ids whose definitions this one adopts, most authoritative first.
    #: Written only where the code says it adopts them, with the adopting
    #: clause quoted in the layer's notes. It exists because the honest answer
    #: to "who does Milwaukie borrow from" is nobody, and the way to hold that
    #: answer is a field that stays empty rather than a chain walk that fills
    #: it in. An incorporated city's development code is self-contained; the
    #: county's governs unincorporated land. Silence is not adoption.
    definitions_from: list[str] = Field(default_factory=list)
    #: Zone codes the county map carries in this jurisdiction that are not
    #: zone blocks here, each read and ruled -- see :data:`ZONE_RULING_OUTCOMES`.
    #: A code in neither ``zones`` nor here is new: a district the city made
    #: or renamed since the map was last read, and the one thing the county
    #: refresh should ask a person about.
    zone_rulings: dict[str, ZoneRuling] = Field(default_factory=dict)
    #: Which of this layer's zone codes are which side of a lot line, per
    #: neighbour-zoning condition (see :class:`NeighbourRule`). Declared per
    #: layer and never inherited: the county's residential districts are not
    #: the city's. A layer with no entry for a condition leaves that fact
    #: unresolved on every lot, however the fabric reads -- which is also how
    #: a footnote capped on the fact (``caps.json``) keeps its cap until the
    #: footnote is encoded as a variant: an observed fact lifts a cap, so the
    #: list may only be declared once every value it would lift has its
    #: other number written down.
    neighbours: dict[str, "NeighbourRule"] = Field(default_factory=dict)
    #: Which ORCA unit types are a park here, per park condition (see
    #: :class:`ParkRule`). Declared per layer and never inherited, for the
    #: same reason as ``neighbours`` -- and under the same caps rule: a
    #: declared fact is observed, and an observed fact lifts a cap.
    parks: dict[str, "ParkRule"] = Field(default_factory=dict)
    #: Whether a private drive the lot abuts is a street here (see
    #: :class:`PrivateDriveRuling`); None where the code is silent.
    private_drives: PrivateDriveRuling | None = None
    #: Whether a freeway or its ramp is a street here (see
    #: :class:`FreewayRuling`); None where the code is silent.
    freeways: FreewayRuling | None = None
    #: The corner and driveway clear-vision areas (see :class:`ClearVision`);
    #: None where the layer declares none.
    clear_vision: ClearVision | None = None
    #: Areas the code draws inside a zone, traced here -- see
    #: :class:`DrawnArea`. Keyed by the area's name.
    drawn_areas: dict[str, DrawnArea] = Field(default_factory=dict)
    #: Tax lots (TLID) assigned a zone by hand from the city's own map -- see
    #: :class:`LotZone`. Beats the zoning layer's label for that lot only.
    lot_zones: dict[str, LotZone] = Field(default_factory=dict)
    #: Passages read and refused on purpose -- see :class:`SetAside`.
    set_aside: tuple[SetAside, ...] = ()
    #: State parity rules -- see :class:`Parity`.
    parity: tuple[Parity, ...] = ()

    @property
    def depth(self) -> int:
        return self.layer.count("/")

    def holds(self, code: str) -> str | None:
        """The zone block a map code screens under -- itself, or the code an
        alias ruling names -- or None when this layer has no block for it."""
        if code in self.zones:
            return code
        ruling = self.zone_rulings.get(code)
        if ruling is not None and ruling.outcome == "alias" and ruling.of in self.zones:
            return ruling.of
        return None

    def observed_by_code(self, code: str) -> tuple[str, ...]:
        """Site facts a lot holds because the map prints ``code`` on it --
        an alias ruling's ``observes`` -- and nothing for any other code."""
        ruling = self.zone_rulings.get(code)
        if ruling is None or ruling.outcome != "alias":
            return ()
        return ruling.observes

    @property
    def doc_root(self) -> str:
        """Where this layer's documents live in the provenance store.

        Directory names carry a Census GEOID prefix so two Springfields can sit
        side by side; the store drops it, because a quote is a thing a person
        reads in a review queue and ``or/multnomah/portland/33.110.txt#L441``
        is legible in a way the GEOID form is not.
        """
        return "/".join(part.split("-", 1)[-1] if _GEOID.match(part) else part
                        for part in self.layer.split("/"))

    def document_path(self, doc_id: str) -> str:
        """Store path for one of this layer's documents."""
        return f"{self.doc_root}/{doc_id}.txt"

    def unread(self) -> dict[tuple[str, str], Value]:
        """The queue, keyed the way every encoding tool addresses a value.

        ``(zone, field) -> the Value it would have been``. Corroboration, quote
        attachment and the gaps ladder all work on these and only these: a zone
        holds what has been read, and this holds what has not.
        """
        return {(w.zone, w.field): w.value for w in self.wanted}

    def documents(self) -> dict[str, CodeDocument]:
        """Declared documents keyed by the store path each lands at."""
        return {self.document_path(d.id): d for d in self.code}

    def ancestors(self) -> list[str]:
        """Hierarchy paths from this layer up to the state root, most specific first."""
        parts = self.layer.split("/")
        return ["/".join(parts[: i + 1]) for i in range(len(parts) - 1, -1, -1)]
