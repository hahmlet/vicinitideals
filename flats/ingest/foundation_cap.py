"""The six-step cap at the doors, inside the screen pass (FD8; FOLLOWUPS 213).

Steph 2026-11-20 (rulings.yaml):

* ``2026-11-20-foundation-six-step-cap-red`` -- a foundation method with any
  door over six precast unit risers is not used on the lot; the lot is RED
  only when every method open to it fails
  (:data:`FOUNDATION_STEPS_CAP`, a bind on :data:`CHECK`).
* ``2026-11-20-foundation-near-cap-yellow`` -- the best method's worst door
  over the cap by 2 in or less: YELLOW with :data:`NEAR_FLAG` naming the door;
  never GREEN, not RED.
* ``2026-11-20-front-doors-face-parking`` -- which long face takes the front
  doors (:mod:`flats.foundation.doors`).

The cap is worked where the screen stands the building: the drawing the lot
page shows (``Screened.drawing``), framed against the lot's street lines, read
off the same elevation models the slope check reads (the bridge's ``--dem``),
by the foundation package's own measure (:func:`flats.foundation.place.place`)
-- so the record the lot page prices and the colour agree.

Conservative where unread, never a pass:

* a drawn lot with no ground under the whole grid: YELLOW
  (:data:`UNMEASURED_FLAG`);
* (withdrawn 2026-12-04, rulings.yaml ``2026-12-04-unread-soil-green-with-flag``:
  a lot whose ground class is not read or not sorted, with A under the cap and
  B over it, was YELLOW on :data:`CLASS_UNREAD_FLAG` because piles ground
  would leave only B on piles; piles no longer fail a lot, so it is judged as
  ordinary ground with :data:`PILES_UNREAD_FLAG`. The flag stays registered
  for rows written before.)

Notes, no colour (below the yellow line): within 2 in under the cap
(:data:`CLOSE_FLAG`); ground that needs piles (:data:`PILES_FLAG`) or whose
class is not read and may need them (:data:`PILES_UNREAD_FLAG`). Steph
2026-12-04 (rulings.yaml ``2026-12-04-pile-ground-green-with-flag``): needing
piles is a foundation cost, not a screen failure, so soft or swelling ground
is judged on the cap and the steps' room as ordinary ground, on A or B door
heights (:data:`flats.foundation.cap.JUDGED_AS`), and the note gives the B+P
floor (doors about 25 in higher) so the steps can be confirmed.

Room for the steps (Steph 2026-11-20, rulings.yaml
``2026-11-20-stair-room-reserved`` and ``2026-11-20-stair-no-room-red-flag``):
each door's precast unit, 4 ft wide and as deep as its risers need, is laid
straight out from the wall where the building is drawn, and read against the
drawn court's stalls (past the standoff off the wall), the drawn lane, the
lot line and a required yard further than the code lets steps project into it
(FOLLOWUPS 214; :mod:`flats.rules.step_projections`) (:func:`stair_room_of`).
Where one lands on any of them,
:func:`flats.ingest.quadfit.foundation_checked` stands the plan again with that much
room kept (:class:`flats.designs.model.StairRoom`) and the whole screen runs
on the new placement; where it still has no room after
:data:`STAIR_PASSES` placements, or the plan with room kept is red, the lot
is RED with :data:`STAIR_ROOM_FLAG` naming the door, what it lands on and by
how much (:func:`no_room`), the facts kept in the row's ``foundation_cap``.

The floor set lower into the slope (FOLLOWUPS 528; Steph 2026-12-24,
rulings.yaml ``2026-12-24-lower-floor-green-with-flags``): while
:data:`flats.foundation.lowered.ACTIVE` is above 0 -- only inside
:mod:`flats.ingest.lower_floor`'s screens of a lot RED on its steps alone -- the
slab is read that much lower, on the dug ground; the low wall and the steps up
are read for room as the steps are (:mod:`flats.ingest.low_wall`), and the lot
carries :data:`LOWER_FLAG` with the numbers.

Only a drawn lot (a fit and a building ring) is read, and only a colour that
is not RED already moves; nothing here makes a lot GREEN. It is the last step
of a lot's screen, worked once on the answer every search between readings
kept (:func:`flats.ingest.quadfit.screen_lot`), never inside one, applied to
``screening`` and ``signed`` alike, and adds nothing twice.

The check is on wherever the run has elevation models (``terrain``); a run
without them (the unit tests' screens) is unchanged.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from flats.designs.model import Orientation, StairRoom
from flats.fit.searches import Itself
from flats.foundation import cap as caps
from flats.foundation import doors as door_face
from flats.foundation import lowered, measure, model, place, support
from flats.foundation import settings as foundation_settings
from flats.ingest import end_door, entrance_grade, front_walk
from flats.ingest import foundation_exposure as exposure_rules
from flats.ingest import low_wall
from flats.score import flags as flag_plan
from flats.score.paper import side_court
from flats.score.turns import Fix

CHECK = "foundation_steps_cap"
#: RED: every method open to the lot needs more than six steps at a door.
FOUNDATION_STEPS_CAP = "FOUNDATION_STEPS_CAP"
NEAR_REASON = "FOUNDATION_NEAR_CAP"
NEAR_FLAG = "FOUNDATION-NEAR-CAP"
CLASS_UNREAD_REASON = "FOUNDATION_CLASS_UNREAD"
CLASS_UNREAD_FLAG = "FOUNDATION-CLASS-UNREAD"
UNMEASURED_REASON = "FOUNDATION_UNMEASURED"
UNMEASURED_FLAG = "FOUNDATION-UNMEASURED"
CLOSE_REASON = "FOUNDATION_CAP_CLOSE"
CLOSE_FLAG = "FOUNDATION-CAP-CLOSE"
#: Notes (Steph 2026-12-04): the ground needs piles, or its class is not read
#: and it may; the colour does not move.
PILES_REASON = "FOUNDATION_PILES"
PILES_FLAG = "FOUNDATION-PILES"
PILES_UNREAD_REASON = "FOUNDATION_PILES_UNREAD"
PILES_UNREAD_FLAG = "FOUNDATION-PILES-UNREAD"
PILES_RULING = "Steph 2026-12-04, rulings.yaml 2026-12-04-pile-ground-green-with-flag"
#: RED: no placement found leaves the steps at a door room (a bind on
#: :data:`STAIR_CHECK`, with :data:`STAIR_ROOM_FLAG` to find the lot again).
STAIR_CHECK = "foundation_stair_room"
STAIR_ROOM = "FOUNDATION_STAIR_ROOM"
STAIR_ROOM_FLAG = "FOUNDATION-STAIR-ROOM"
#: A note below the yellow line, as FIT-TIGHT is: a door's steps land within
#: :data:`STAIR_TIGHT_FT` of clear; the survey decides it.
STAIR_TIGHT = "FOUNDATION_STAIR_TIGHT"
STAIR_TIGHT_FLAG = "FOUNDATION-STAIR-TIGHT"
#: The plan stood again with room for the steps reads another colour than the
#: first placement did: better, held at the first one's colour (YELLOW); worse,
#: the new colour with this flag naming why.
STAIR_MOVED = "FOUNDATION_STAIR_MOVED"
STAIR_MOVED_FLAG = "FOUNDATION-STAIR-MOVED"
#: The steps land on the parking court, its lane or the drive within their own
#: half foot, and the fit already misses by some of the same half foot (:func:`shared_only`):
#: held YELLOW, never RED, where no other placement does better (coordinator
#: 2026-12-15 and 2026-12-16; :data:`SHARED_RULING`).
STAIR_SHARED = "FOUNDATION_STAIR_SHARED"
STAIR_SHARED_FLAG = "FOUNDATION-STAIR-SHARED"
SHARED_RULING = ("coordinator 2026-12-15, rulings.yaml 2026-12-15-steps-and-fit-share-the-half-foot"
                 " and 2026-12-18-steps-on-the-drive-share-the-fits-half-foot")
#: The main entrance more than 4 ft from grade (PCC 33.110.230.D,
#: 33.120.231.D; :mod:`flats.ingest.entrance_grade`, fg5 F3): RED past the
#: ground model's error with every exemption ruled out, else held YELLOW.
ENTRANCE_CHECK = "entrance_grade"
ENTRANCE_GRADE = "ENTRANCE_GRADE"
ENTRANCE_HELD = "ENTRANCE_GRADE_HELD"
ENTRANCE_HELD_FLAG = "ENTRANCE-GRADE-HELD"
ENTRANCE_RULING = "coordinator 2026-11-28, FOLLOWUPS 64 round 5 (fg5 F3)"
#: Foundation showing above grade (Gladstone 17.10.060(5), 17.12.060(5);
#: :mod:`flats.ingest.foundation_exposure`, fg6 leftovers): a cut under 4 ft
#: is a note, a deeper one held YELLOW.
EXPOSED_CUT_FLAG = exposure_rules.CUT_FLAG
EXPOSED_HELD = exposure_rules.HELD_REASON
EXPOSED_HELD_FLAG = exposure_rules.HELD_FLAG
#: The steps have room only by a step row that turns on a judgement the code
#: leaves to the city (Sherwood 16.60.030.A, open stairways "when so placed as
#: not to obstruct light and ventilation"): the doors that do, under this key
#: of the stair room, and CLEAR-OBJECTIVE on the lot, severity 2 -- GREEN with
#: the flag (coordinator call, by analogy to Steph 2026-10-15).
JUDGED = "judged"
JUDGED_FLAG = "CLEAR-OBJECTIVE"
JUDGED_FACT = "steps_judgement"
JUDGED_RULING = ("coordinator call, rulings.yaml 2026-12-13-steps-judgement-clear-objective, by analogy to "
                 "Steph 2026-10-15-clear-objective-green-flag")
#: The stair room's list of the doors whose unit stands in a street setback
#: only as a stair leading to one entrance on a street-facing facade
#: (Portland 33.110.220.C.3.e; Steph 2026-12-14, rulings.yaml
#: 2026-12-14-pdx-stairs-each-entrance). A record, not a flag.
STREET_ENTRANCE = "street_entrance"
#: The floor set lower into the slope (FOLLOWUPS 528): a note with the dig, the
#: wall, the doors with steps up and the cost; the hold where the place's rule
#: on a wall in a yard is not read; and the hold where the wall is dug on a
#: public pipe's ground, which keeps a building off it (FOLLOWUPS 514, 533).
LOWER = "lowered"
LOWER_REASON = "FOUNDATION_LOWER_FLOOR"
LOWER_FLAG = "FOUNDATION-LOWER-FLOOR"
LOWER_UNREAD_REASON = "FOUNDATION_LOWER_WALL_UNREAD"
LOWER_UNREAD_FLAG = "FOUNDATION-LOWER-WALL-UNREAD"
LOWER_PIPE_REASON = "FOUNDATION_LOWER_WALL_PIPE"
LOWER_PIPE_FLAG = "FOUNDATION-LOWER-WALL-PIPE"
LOWER_PIPE_RULING = "rulings.yaml 2026-12-25-low-wall-clear-of-pipes-coordinator-call"
LOWER_RULING = ("Steph 2026-12-24, rulings.yaml 2026-12-24-lower-floor-green-with-flags and "
                "2026-12-24-lower-floor-24-inches")
REASONS: tuple[str, ...] = (
    FOUNDATION_STEPS_CAP, NEAR_REASON, CLASS_UNREAD_REASON, UNMEASURED_REASON, CLOSE_REASON, STAIR_ROOM,
    STAIR_MOVED, STAIR_SHARED, ENTRANCE_GRADE, ENTRANCE_HELD, PILES_REASON, PILES_UNREAD_REASON, STAIR_TIGHT,
    LOWER_REASON, LOWER_UNREAD_REASON, LOWER_PIPE_REASON, *exposure_rules.REASONS,
)
#: The flags that hold a GREEN lot YELLOW, and the notes that do not.
YELLOW_FLAGS = (NEAR_FLAG, CLASS_UNREAD_FLAG, UNMEASURED_FLAG, STAIR_MOVED_FLAG, STAIR_SHARED_FLAG,
                ENTRANCE_HELD_FLAG, EXPOSED_HELD_FLAG, LOWER_UNREAD_FLAG, LOWER_PIPE_FLAG)
NOTE_FLAGS = (CLOSE_FLAG, PILES_FLAG, PILES_UNREAD_FLAG, STAIR_TIGHT_FLAG, EXPOSED_CUT_FLAG, LOWER_FLAG)
#: Rides with the stair-room bind on a red lot.
RED_FLAGS = (STAIR_ROOM_FLAG,)

RULING = "Steph 2026-11-20, rulings.yaml 2026-11-20-foundation-six-step-cap-red"
NEAR_RULING = "Steph 2026-11-20, rulings.yaml 2026-11-20-foundation-near-cap-yellow"
ROOM_RULING = ("Steph 2026-11-20, rulings.yaml 2026-11-20-stair-room-reserved and "
               "2026-11-20-stair-no-room-red-flag")

#: Placements tried with room kept for the steps, after the first.
STAIR_PASSES = 3
#: Feet a stair may touch the paving or cross the lot line by and still count
#: as clear: the drawing's coordinates are stored to a tenth of a foot.
STAIR_TOL_FT = 0.05
#: Feet a stair may land on the paving, past the lot line or in a yard by
#: and still pass, noted: the fit's own tolerance either way
#: (flats/config/slack.yaml ``fit_ft`` 0.5; rulings.yaml 2026-09-25-tight-fit-green).
#: Steph 2026-12-14 (rulings.yaml 2026-12-14-steps-inch-not-a-failure): "no,
#: missing by about an inch is not a failure" -- the steps get the
#: building's half foot, with :data:`STAIR_TIGHT_FLAG`, never a silent pass.
STAIR_TIGHT_FT = 0.5
TIGHT_RULING = "Steph 2026-12-14, rulings.yaml 2026-12-14-steps-inch-not-a-failure"
#: Every precast unit on the price list is 4 ft wide (flats/config/
#: foundation.yaml#L465, "a precast unit of 1 riser, 4 ft wide, 42 in
#: platform", and every row after it).
UNIT_WIDTH_FT = 4.0
#: What a stair lands on, as the flag says it, and the room kept for it.
COURT, LANE, LOT_LINE, YARD = "court", "lane", "lot line", "yard"
#: The drive from the parking to the street, outside the drawn court and lane
#: (drive-strip-firsttry, 2026-12-12: a drive routed past a door face).
DRIVE = "drive"
#: A yard is kept as the lot line is: the long faces stand that far inside the
#: ground the steps may use (:func:`flats.ingest.quadfit.stair_lot_of`). A
#: drive past a door face is kept the same way, by the unit's run and the
#: drive's width: the face stands that far inside the lot, so the drive has
#: room beyond the steps.
_KEEP = {COURT: "court_ft", LANE: "flank_ft", LOT_LINE: "lot_ft", YARD: "lot_ft", DRIVE: "lot_ft"}
#: What a landing on the plan's paving lands on: the ground the planted strip
#: squeezes from the other side (:func:`paved_miss_of`).
PAVED = (COURT, LANE, DRIVE)
#: The drawing's key for what the kept plan's paving misses its planted strip
#: by, inside the fit's half foot (:func:`flats.ingest.quadfit.
#: strip_drive_checked`, PARKING-STRIP-TIGHT; lost-green-fix 2026-12-17).
STRIP_SHORT_KEY = "strip_short_ft"
#: The room's key for the drive to show instead of one drawn over the steps
#: (:func:`flats.ingest.quadfit.steps_drive_of`); taken out again once drawn
#: (:func:`flats.ingest.quadfit._steps_route_shown`; FOLLOWUPS 319).
DRIVE_RING = "drive_ring"
#: A :data:`YARD` hit's mark: what it lands on is somebody else's road or only
#: driveway across the lot (:mod:`flats.geom.others_way`; FOLLOWUPS 578).
OTHERS = "others_way"
#: The room's other key: the most risers of a unit that landed in a yard, so
#: the next placement keeps the yards a unit that tall needs.
YARD_RISERS = "yard_risers"

#: The bridge row's column: this lot x design's cap facts, JSON.
ROW_COLUMN = "foundation_cap"
#: The ground classes the bridge pre-pass sets on a lot row (:func:`with_classes`).
ROW_CLASS = "foundation_ground_class"
ROW_ALT_CLASS = "foundation_alt_ground_class"
UNMEASURED = "unmeasured"
#: Said of a GREEN whose drawing gave the foundation nothing to read.
UNREAD_WORDS = "foundation: not measured (no building drawn to read the doors of)"

#: This lot's facts by everything :func:`facts_for` reads. One lot's only
#: (:func:`forget`), and an entry must never answer for another reading of the
#: ground: 1N128CD08400 read YELLOW or RED by how many lots its worker had
#: screened before it (FOLLOWUPS 310).
_CACHE: dict[Any, dict[str, Any]] = {}
_CACHE_MAX = 4096
_DEMS: dict[int, tuple[Any, Any]] = {}
#: The ground along this lot's street lines (:func:`_street_ground`); one lot's
#: only, as :data:`_CACHE`.
_STREETS: dict[Any, list[tuple[float, float, float]]] = {}
#: This lot's buildings measured where they stand (:func:`_placed`); one lot's
#: only, as :data:`_CACHE`.
_PLACED: dict[Any, place.Placed] = {}


# --- the ground classes -------------------------------------------------------


def with_classes(rows: Iterable[dict[str, Any]], path: Path | None) -> int:
    """Set each row's ground classes from ``path`` (parquet or CSV: ``tlid`` or
    ``TLID``, ``ground_class``, ``alt_ground_class``; the foundation measure
    run's ``status.parquet`` serves). TLIDs are matched whole, spaces kept. A
    row the file does not hold keeps no class: unread, the conservative case.
    Returns how many rows were classed."""
    if path is None:
        return 0
    import pandas as pd

    p = Path(path)
    frame = pd.read_csv(p, dtype=str) if p.suffix.lower() == ".csv" else pd.read_parquet(p)
    tl = "tlid" if "tlid" in frame.columns else "TLID"
    alt = frame["alt_ground_class"] if "alt_ground_class" in frame.columns else [None] * len(frame)
    got = {str(t): (g, a) for t, g, a in zip(frame[tl], frame["ground_class"], alt, strict=True)}
    n = 0
    for row in rows:
        hit = got.get(str(row.get("TLID")))
        if hit is None:
            continue
        row[ROW_CLASS], row[ROW_ALT_CLASS] = (_clean(v) for v in hit)
        n += 1
    return n


def _clean(v: Any) -> str | None:
    if v is None:
        return None
    text = str(v).strip()
    return None if not text or text.lower() in ("nan", "none") else text


def classes_of(row: Mapping[str, Any]) -> tuple[str | None, str | None] | None:
    """A lot row's ground classes, or None where the pre-pass gave none."""
    if row.get(ROW_CLASS) is None and row.get(ROW_ALT_CLASS) is None:
        return None
    return _clean(row.get(ROW_CLASS)), _clean(row.get(ROW_ALT_CLASS))


# --- the measure ----------------------------------------------------------------


def dem_of(terrain: Any) -> Any:
    """A foundation :class:`~flats.foundation.terrain.Dem` sharing the slope
    check's open elevation models (one set of file handles a process)."""
    from flats.foundation.terrain import Dem

    if terrain is None:
        return None
    # The terrain is kept with its reader: let go, its id could be handed to
    # the next one, which would then be read on this one's ground.
    got = _DEMS.get(id(terrain))
    if got is None:
        got = _DEMS[id(terrain)] = (terrain, Dem.sharing(terrain))
    return got[1]


def _ring_of(drawing: Mapping[str, Any] | None) -> list[list[float]] | None:
    ring = (drawing or {}).get("building")
    return ring if ring and len(ring) >= 4 else None


def _poly(ring: Any) -> Any:
    import shapely

    if not ring or len(ring) < 4:
        return None
    got = shapely.Polygon(ring)
    return got if got.is_valid and not got.is_empty else got.buffer(0)


def room_wanted(kind: str, run_ft: float, *, beside: bool, standoff_ft: float) -> tuple[str, float]:
    """Which strip the next placement keeps for a unit ``run_ft`` deep that
    lands on ``kind``, and how wide. A court ``beside`` the building is kept
    off it by a strip outside the court's band, as the lane is, and the band
    opens with ``standoff_ft`` of clear ground, so the strip is only the rest
    of the run: the whole run asked the lot for that ground twice (FOLLOWUPS
    333)."""
    if beside and kind == COURT:
        return _KEEP[LANE], max(0.0, run_ft - standoff_ft)
    return _KEEP.get(kind, "lot_ft"), run_ft


def stair_room_of(
    fr: Any, r: model.MethodResult, s: Any, *, lot: Any, court: Any, lane: Any, standoff_ft: float, beside: bool,
    yards: Mapping[int, Any] | None = None, drive: Callable[[Any], Any] | None = None,
    strict_yards: Mapping[int, Any] | None = None,
    street_yards: Mapping[int, Any] | None = None,
    street_lines: Sequence[tuple[float, float, float, float]] = (),
    fit_miss_ft: float = 0.0,
    paved_miss_ft: float = 0.0,
    low: low_wall.Low | None = None,
    others: Any = None,
    walk_ft: float = 0.0,
) -> dict[str, Any]:
    """Where each door's precast unit lands on the drawing (FOLLOWUPS 213).

    The unit is a box :data:`UNIT_WIDTH_FT` wide centred on the door, run
    straight out from the wall as far as its risers need
    (:func:`flats.foundation.model.unit_run_in`). It has no room where it
    runs further into the drawn court than the standoff off the wall
    (``standoff_ft``: a court beside the building opens with one too, the
    clear strip between the wall and its aisle; FOLLOWUPS 333), onto the
    drawn lane, or past the lot line. ``need`` is the room to keep on the
    next placement, the worst unit's run for each kind it lands on; for a
    court ``beside`` the building, what the run asks past the standoff the
    court's own band already keeps (:func:`room_wanted`).

    ``yards`` is the ground a unit of each riser count may stand on: the lot
    cut by the setbacks its steps keep (FOLLOWUPS 214;
    :func:`flats.ingest.quadfit.stair_yards_of`); key 0 is the ground with no
    projection at all, read for a count the map does not hold. A unit on the
    lot but off its ground lands in a yard (:data:`YARD`). None reads no
    yard.

    ``drive`` (:func:`flats.ingest.quadfit.steps_drive_of`), given every
    unit as one shape, answers the drive the plan paves to the street outside
    its court and lane and its width: a route clear of the units where one
    is found. A unit landing on it lands on the drive (:data:`DRIVE`;
    drive-strip-firsttry, 2026-12-12), and the next placement keeps the face
    the unit's run and the drive's width inside the lot. None reads no
    drive.

    ``strict_yards`` is that ground with no row that turns on a judgement
    (:attr:`flats.ingest.quadfit.StairYards.strict`): a unit with room on
    ``yards`` (within :data:`STAIR_TIGHT_FT`) but off this ground has room
    only by the judgement, and is listed under ``judged`` (CLEAR-OBJECTIVE,
    :func:`checked`), also where every landing is within the half foot.

    ``street_yards`` is that ground for a unit leading to one entrance on a
    street-facing facade (:attr:`flats.ingest.quadfit.StairYards.street`;
    Portland 33.110.220.C.3.e, Steph 2026-12-14): read for a unit whose
    wall faces one of ``street_lines``, the lot's street lot lines
    (:func:`flats.rules.step_projections.faces_a_street`). Each door has its
    own unit, so each leads to one entrance. A unit with room (within the
    half foot) only on it is listed under :data:`STREET_ENTRANCE` and its
    landing measured off it. No judgement row is read for it.

    A door level with the ground takes no unit: its landing, 36 in out (ORSC
    R311.3), is read against the lot line and ``others`` alone (FOLLOWUPS 562:
    four GREENs whose street-end door opened over the sidewalk).

    ``others`` is the lot's ground that is somebody else's road or only
    driveway, where the lot keeps its line (:func:`flats.geom.others_way.
    own_ground`): no step and no landing stands on it, whatever the yard lets
    steps do (FOLLOWUPS 578: five GREENs with steps 2 to 3.4 ft out on one).
    A yard the code runs from its edge is ``yards``' to keep (FOLLOWUPS 585).
    A hit on it is a :data:`YARD` one marked :data:`OTHERS`.

    Where every landing is within :data:`STAIR_TIGHT_FT` of clear there is
    no hit: the landings are listed under ``tight`` and noted. A unit that
    close to the lot line is still read against its yard: the half foot is
    past the line, not through a setback the code keeps whole.

    ``fit_miss_ft`` is what the fit already misses by inside its own half
    foot (:func:`fit_miss_of`). A landing on the court, the lane or the
    drive uses the same ground up a second time, so it passes only where the
    two together are within :data:`STAIR_TIGHT_FT` (coordinator 2026-12-15,
    rulings.yaml 2026-12-15-steps-and-fit-share-the-half-foot; the lane and
    the drive by 2026-12-18-steps-on-the-drive-share-the-fits-half-foot).

    ``paved_miss_ft`` is what the plan's paving already misses its planted
    strip by inside that half foot (:func:`paved_miss_of`). A landing on the
    court, the lane or the drive squeezes the same paving from the other
    side, so it shares the half foot the same way (the same call, read for
    the strip; lost-green-fix 2026-12-17).

    ``low`` is the floor set lower into the slope (FOLLOWUPS 528): the steps
    up from the dug ground at a door facing it are read as one more unit, as
    deep as its landing and risers need, and the low wall as :func:`flats.
    ingest.low_wall.landings` lays it. The drive to the street keeps off both.
    A wall past the lot line is outside the half foot, always.

    ``walk_ft`` is how wide the one raised walk along the drive side is
    (:attr:`flats.designs.model.ParkingConfig`'s ``drive_walk``), 0 for none:
    a door on a long wall :data:`WALK_RISERS` up or fewer then reaches that far
    toward the paving and no further. One higher keeps its own steps."""
    import shapely

    from flats.rules.step_projections import faces_a_street

    paving = [(COURT, _poly(court), standoff_ft), (LANE, _poly(lane), 0.0)]
    grown = lot.buffer(STAIR_TOL_FT) if lot is not None and not lot.is_empty else None
    hits: list[dict[str, Any]] = []
    need = {k: 0.0 for k in _KEEP.values()}
    yard_risers = 0
    judged: list[dict[str, Any]] = []
    street_entrance: list[dict[str, Any]] = []
    grown_yards: dict[int, Any] = {}

    def off_ground(ground: Any, box: Any, corners: Sequence[Any], run_ft: float) -> float:
        """How far the unit's furthest corner stands off ``ground``; 0.0 on it."""
        if id(ground) not in grown_yards:
            grown_yards[id(ground)] = ground if ground.is_empty else ground.buffer(STAIR_TOL_FT)
        if grown_yards[id(ground)].covers(box):
            return 0.0
        off = run_ft if ground.is_empty else max(float(shapely.Point(tuple(p)).distance(ground)) for p in corners)
        return max(off, STAIR_TOL_FT)

    units = _units(fr, r, s, low)
    ends = {model.door_name(d, r.doors) for d in r.doors if d.face == measure.STREET_END}
    dug = low_wall.strip_of(fr, low, s) if low is not None else None
    drive_wide = 0.0
    drive_ring: Any = None
    stepped = [u[6] for u in units if u[1]]
    if drive is not None and (stepped or dug is not None):
        got_drive = drive(shapely.union_all([*stepped, *(() if dug is None else (dug,))]))
        if got_drive is not None:
            shape, drive_wide, *rest = got_drive
            drive_ring = rest[0] if rest else None
            paving.append((DRIVE, shape if shape is not None and not shape.is_empty else None, 0.0))
    for name, risers, up, run_ft, wall, foot, box, lines in units:
        level = not risers
        got: list[tuple[str, float]] = []
        facing = street_yards is not None and faces_a_street(
            (*map(float, wall[0]), *map(float, wall[1])), tuple(map(float, foot[2] - wall[2])), street_lines)
        toward, out_lines = box, lines
        if 0.0 < walk_ft < run_ft and not up and risers <= WALK_RISERS and name not in ends:
            ends_at = [w + (f - w) * (walk_ft / run_ft) for w, f in zip(wall, foot)]
            toward = shapely.Polygon([tuple(wall[0]), tuple(wall[1]), tuple(ends_at[1]), tuple(ends_at[0])])
            out_lines = [shapely.LineString([tuple(w), tuple(e)]) for w, e in zip(wall, ends_at)]
        for kind, shape, allowed in paving:
            if level or shape is None or not toward.intersects(shape):
                continue
            into = max(float(line.intersection(shape).length) for line in out_lines)
            if into - allowed > STAIR_TOL_FT:
                got.append((kind, into - allowed))
                kept, wanted = room_wanted(kind, run_ft, beside=beside, standoff_ft=standoff_ft)
                need[kept] = max(need[kept], wanted + (drive_wide if kind == DRIVE else 0.0))
        past = 0.0
        if grown is not None and not grown.covers(box):
            past = max(max(float(shapely.Point(tuple(p)).distance(lot)) for p in foot), STAIR_TOL_FT)
            got.append((LOT_LINE, past))
            need["lot_ft"] = max(need["lot_ft"], run_ft)
        on_way = 0.0
        if others is not None and past <= STAIR_TIGHT_FT and box.intersects(others):
            on_way = max(float(line.intersection(others).length) for line in lines)
            on_way = on_way if on_way > STAIR_TOL_FT else 0.0
        ground = None if yards is None or level or past > STAIR_TIGHT_FT else yards.get(risers, yards.get(0))
        if ground is not None:
            seen = {"door": name, "risers": risers, "run_ft": round(run_ft, 2)}
            corners = (*wall, *foot)
            off = off_ground(ground, box, corners, run_ft)
            wide = street_yards.get(risers, street_yards.get(0)) if facing else None
            by_street = False
            if off > 0 and wide is not None and wide is not ground:
                # Clear on the street entrance's ground, or within the half
                # foot of it where the ordinary ground is not.
                off_wide = off_ground(wide, box, corners, run_ft)
                if off_wide == 0.0 or off_wide <= STAIR_TIGHT_FT < off:
                    street_entrance.append(seen)
                    off, by_street = off_wide, True
            # Across a narrow way the far side is not nearer ground.
            off = max(off, on_way)
            if off > 0 and (past == 0.0 or off > STAIR_TIGHT_FT):
                # (Within the half foot past the lot line, the same inch is
                # already listed as past the line.)
                got.append((YARD, off))
                need["lot_ft"] = max(need["lot_ft"], run_ft)
                yard_risers = max(yard_risers, risers)
            if strict_yards is not None and not by_street and off <= STAIR_TIGHT_FT:
                strict = strict_yards.get(risers, strict_yards.get(0))
                if strict is not None and strict is not ground and (
                    off_ground(strict, box, corners, run_ft) > (STAIR_TIGHT_FT if off > 0 else 0.0)
                ):
                    judged.append(seen)
        elif on_way > 0:
            got.append((YARD, on_way))
            need["lot_ft"] = max(need["lot_ft"], run_ft)
            yard_risers = max(yard_risers, risers)
        for kind, by in got:
            hits.append({"door": name, "risers": risers, "run_ft": round(run_ft, 2), "hits": kind,
                         "by_ft": round(by, 2), **({"up": True} if up else {}),
                         **({OTHERS: True} if kind == YARD and on_way > 0 else {})})
    for h in () if low is None else low_wall.landings(
        fr, low, s, lot=lot, paving=paving, tol_ft=STAIR_TOL_FT, lot_line=LOT_LINE, yard=YARD,
    ):
        kept, wanted = room_wanted(h["hits"], h["run_ft"], beside=beside, standoff_ft=standoff_ft)
        need[kept] = max(need[kept], wanted + (drive_wide if h["hits"] == DRIVE else 0.0))
        if h["hits"] == YARD:
            # No yard lets a wall in as it lets steps: kept off as far as one
            # riser is.
            yard_risers = max(yard_risers, 1)
        hits.append(h)
    out: dict[str, Any] = {k: round(v, 2) for k, v in need.items()}
    if yard_risers:
        out[YARD_RISERS] = yard_risers
    room: dict[str, Any] = {"hits": hits, "need": out, "standoff_ft": standoff_ft}
    def leaned(h: Mapping[str, Any]) -> float:
        # The fit's miss is shared by a landing on any paving -- court, lane
        # or drive -- as the strip's is (coordinator 2026-12-18, rel21b read
        # finding 1: 1S112BC01600, fit 0.5 ft short, steps 0.4 ft on the lane).
        # A wall past the lot line is dug into the neighbour's: no half foot.
        if h.get("wall") and h["hits"] == LOT_LINE:
            return 2 * STAIR_TIGHT_FT
        return (fit_miss_ft + paved_miss_ft) if h["hits"] in PAVED else 0.0

    tight = [h for h in hits if h["by_ft"] + leaned(h) <= STAIR_TIGHT_FT + 1e-9]
    if tight and len(tight) == len(hits):
        # Every landing within the building's half foot (Steph 2026-12-14):
        # no hit, so no room is kept and no RED; the landings are kept to
        # be noted (:data:`STAIR_TIGHT_FLAG`). What else the room rests on
        # (a judgement, a street entrance) still rides with it.
        room = {"hits": [], "tight": tight, "need": {k: 0.0 for k in out if k != YARD_RISERS},
                "standoff_ft": standoff_ft}
    elif hits and (fit_miss_ft > 0 or paved_miss_ft > 0) and all(
        h["by_ft"] <= STAIR_TIGHT_FT + 1e-9 and not (h.get("wall") and h["hits"] == LOT_LINE) for h in hits
    ):
        # Each landing is inside its own half foot; only what the fit (or
        # the paving, against its strip) misses by on the same ground takes
        # it past (:func:`shared_only`).
        room["shared_ft"] = round(fit_miss_ft + paved_miss_ft, 2)
    if judged:
        room[JUDGED] = judged
    if street_entrance:
        room[STREET_ENTRANCE] = street_entrance
    if drive_ring:
        room[DRIVE_RING] = [list(p) for p in drive_ring]
    if low is not None:
        room[LOWER] = low_wall.facts_of(fr, low, r, s, paving=paving)
    return room


def _units(
    fr: Any, r: model.MethodResult, s: Any, low: low_wall.Low | None,
) -> list[tuple[str, int, bool, float, Any, Any, Any, Any]]:
    """Each door's step unit where it stands on the ground: the door's name,
    its risers, whether it goes up from dug ground, how far it runs out, its
    two corners and its middle at the wall, the same at its foot, the unit's
    outline and the three lines out."""
    import shapely

    half = UNIT_WIDTH_FT / 2
    units: list[tuple[str, int, bool, float, Any, Any, Any, Any]] = []
    asked = [(d.face, d.x_ft, model.door_name(d, r.doors), int(d.units), model.unit_run_in(d.units, s) / 12.0, False)
             for d in r.doors if d.units]
    # A door level with the ground outside takes no unit, and still a landing
    # 36 in deep (ORSC R311.3): paving, so only another's ground stops it --
    # past the lot line, or somebody else's road or only driveway inside it.
    asked += [(d.face, d.x_ft, model.door_name(d, r.doors), 0, s.lower_landing_in / 12.0, False)
              for d in r.doors if d.units == 0]
    asked += [(u.face, u.x_ft, model.up_door_name(u, r.doors), int(u.risers), u.run_in / 12.0, True)
              for u in (low.low.doors if low is not None else ())]
    for face, x_ft, name, risers, run_ft, up in asked:
        (x0, y0), (ox, oy) = measure.door_at(face, x_ft, s), measure.door_out(face)
        across = (-half, half, 0.0)
        at = [(x0 + abs(oy) * k + ox * run, y0 + abs(ox) * k + oy * run) for run in (0.0, run_ft) for k in across]
        pts = fr.world([p[0] for p in at], [p[1] for p in at], s.length_ft, s.width_ft, s.box_ft)
        wall, foot = pts[:3], pts[3:]
        # The frame stretches the pod's plan onto the drawn ring; the unit
        # runs its own length out of the wall, in feet on the ground.
        foot = [w + (f - w) * (run_ft / max(float(((f - w) ** 2).sum()) ** 0.5, 1e-9)) for w, f in zip(wall, foot)]
        box = shapely.Polygon([tuple(wall[0]), tuple(wall[1]), tuple(foot[1]), tuple(foot[0])])
        units.append((name, risers, up, run_ft, wall, foot, box,
                      [shapely.LineString([tuple(wall[i]), tuple(foot[i])]) for i in range(3)]))
    return units


#: One raised walk along a long wall, a landing at each door and its steps down
#: at its end, takes the place of the steps of doors this many risers up or
#: fewer (22 in: under the 30 in a railing is asked at, ORSC R312.1.1).
WALK_RISERS = 3


#: The fact that holds each door's steps where they stand (:func:`steps_of`).
STEPS = "steps"


def steps_of(fr: Any, r: model.MethodResult, s: Any, low: low_wall.Low | None) -> list[dict[str, Any]]:
    """Each door's step unit as plain facts, for a walk laid from its foot
    (:mod:`flats.ingest.front_walk`): two corners at the wall, then the two at
    the foot, a hundredth of a foot."""
    return [
        {"door": name, "risers": risers, "run_ft": round(run_ft, 2), **({"up": True} if up else {}),
         "ring": [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in (wall[0], wall[1], foot[1], foot[0])]}
        for name, risers, up, run_ft, wall, foot, _box, _lines in _units(fr, r, s, low)
    ]


def _terrain_key(terrain: Any) -> Any:
    """Which elevation models ``terrain`` reads, for the cache key: the same
    lot and drawing on other ground is another answer. One that names none is
    known by itself, held by the key (:class:`flats.fit.searches.Itself`): its
    bare ``id`` is the next one's once it is gone, and flat ground's GREEN
    answered for a steep one so (FOLLOWUPS 530's test, on the full run)."""
    held = (*(getattr(terrain, "tiles", None) or ()), *(getattr(terrain, "state", None) or ()))
    tiles = tuple(getattr(x, "name", str(x)) for x in held)
    coarse = getattr(getattr(terrain, "coarse", None), "name", None)
    return (tiles, coarse) if tiles or coarse is not None else Itself(terrain)


def _make_room(held: dict[Any, Any]) -> None:
    """Drop the oldest of ``held`` where it is full. Emptying it whole lost
    what a slow lot asks again: 32E05D 00209 measured half its plans twice."""
    while len(held) >= _CACHE_MAX:
        held.pop(next(iter(held)))


def forget() -> None:
    """Empty the facts kept so far: called before each lot, so nothing a lot
    reads can turn on which lots its worker screened first (FOLLOWUPS 310).
    The key holds the lot, so no answer was ever shared between lots."""
    _CACHE.clear()
    _STREETS.clear()
    _PLACED.clear()


def _street_ground(terrain: Any, lot: Any, lines: Sequence[tuple[float, float, float, float]]) -> list[
        tuple[float, float, float]]:
    """The ground along the lot's street lines, read once a lot."""
    key = (None if lot is None else lot.wkb, tuple(lines), _terrain_key(terrain))
    if key not in _STREETS:
        dem = dem_of(terrain)
        z_of = None
        if dem is not None and lot is not None and not lot.is_empty and lines:
            z_of, *_ = dem.z_reader(list(lot.minimum_rotated_rectangle.exterior.coords))
        _STREETS[key] = low_wall.street_ground(z_of, lines)
    return _STREETS[key]


def _placed(
    ring: Any, streets: Sequence[tuple[float, float, float, float]], terrain: Any, s: Any, *, court: Any, lane: Any,
    lot: Any, lower_in: float, **asked: Any,
) -> place.Placed:
    """:func:`flats.foundation.place.place` of exactly these, once a lot: the
    facts of one building are asked for many yards and drives, and the ground
    under it is the same for all of them."""
    key = (json.dumps((ring, court, lane)), tuple(streets), _terrain_key(terrain), Itself(s),
           None if lot is None else lot.wkb, lower_in, tuple(sorted(asked.items())))
    if (got := _PLACED.get(key)) is None:
        _make_room(_PLACED)
        got = _PLACED[key] = place.place(
            ring, streets, dem_of(terrain), s, court=court, lane=lane, lot=lot, lower_in=lower_in, **asked)
    return got


def facts_for(
    drawing: Mapping[str, Any] | None,
    *,
    terrain: Any,
    streets: Sequence[tuple[float, float, float, float]],
    lot: Any,
    required: bool,
    classes: tuple[str | None, str | None] | None,
    tlid: str | None = None,
    county: str | None = None,
    standoff_ft: float = 0.0,
    beside: bool = False,
    yards: Mapping[int, Any] | None = None,
    yards_key: Any = None,
    yard_rule: str | None = None,
    entrance: tuple[entrance_grade.Rule, str | None, bool] | None = None,
    drive: Callable[[Any], Any] | None = None,
    drive_key: Any = None,
    exposure: exposure_rules.Rule | None = None,
    strict_yards: Mapping[int, Any] | None = None,
    street_yards: Mapping[int, Any] | None = None,
    street_lines: Sequence[tuple[float, float, float, float]] = (),
    fit_miss_ft: float = 0.0,
    paved_miss_ft: float = 0.0,
    wall_ground: low_wall.WallGround | None = None,
    end: tuple[float, float] | None = None,
    steps: bool = False,
    others: Any = None,
    court_used: Any = None,
    walk_ft: float = 0.0,
) -> dict[str, Any] | None:
    """The cap on one drawn building, as plain facts; None where nothing is drawn.
    ``standoff_ft`` is the clear ground the drawn court keeps off the
    wall (:func:`standoff_of`) and ``beside`` a court drawn beside the building; ``yards`` the
    ground the steps may use by riser count, ``yards_key`` the grounds
    themselves and what they were cut with (the cache key) and ``yard_rule``
    the rows read, for the facts (:func:`stair_room_of`), ``strict_yards`` that ground with no row that
    turns on a judgement, ``street_yards`` and ``street_lines`` its ground
    for a unit at a door on a street-facing facade and the street lot lines
    that decides on. ``entrance`` -- the zone's grade rule, the
    lot's flag-lot and flood exemption (:func:`entrance_grade.exemption`)
    and whether each home is its own structure (:func:`entrance_for`) --
    measures the main entrance's distance from grade on the same floor
    (``facts["entrance"]``, :func:`entrance_of`). ``drive`` is
    :func:`stair_room_of`'s, ``drive_key`` what it reads (the cache key).
    ``exposure`` -- the place's limit on foundation showing above grade
    (:func:`exposure_for`) -- is read on the method the cap stands the
    building on (``facts["exposure"]``). ``fit_miss_ft`` is
    :func:`stair_room_of`'s, and ``paved_miss_ft``. ``wall_ground`` is where
    the place lets a low wall stand, read only while the floor is set lower
    (:data:`flats.foundation.lowered.ACTIVE`). ``end`` is the way the
    building's street end looks where home 1's front door stands on it
    (:func:`flats.ingest.end_door.looks`): its steps, and the main entrance's
    height, are then read at that wall. ``steps`` keeps where each door's
    unit stands (:data:`STEPS`). ``others`` is :func:`stair_room_of`'s.
    ``court_used`` is the part of the drawn court its cars use, where that is
    not all of it (:func:`flats.ingest.side_drive.used_court`): the steps keep
    off that, and the building is framed against the whole court. ``walk_ft``
    is :func:`stair_room_of`'s."""
    ring = _ring_of(drawing)
    if ring is None or terrain is None:
        return None
    court, lane = (drawing or {}).get("court"), (drawing or {}).get("lane")
    key = (tlid, json.dumps(ring), required, json.dumps(court), json.dumps(lane), classes, tuple(streets),
           round(standoff_ft, 3), beside, None if lot is None else lot.wkb, _terrain_key(terrain), yards_key,
           yard_rule, county, entrance,
           None if drive is None else ("drive", drive_key),
           exposure,
           None if street_yards is None else tuple(street_lines),
           round(fit_miss_ft, 3), round(paved_miss_ft, 3),
           lower_in := lowered.ACTIVE.get(), None if wall_ground is None or not lower_in else wall_ground.key,
           end, steps, None if others is None else others.wkb, json.dumps(court_used), walk_ft)
    if key in _CACHE:
        return _CACHE[key]
    s = foundation_settings.load() if end is None else foundation_settings.end_door()
    placed = _placed(ring, streets, terrain, s, required=required, court=court, lane=lane, lot=lot,
                     tlid=tlid, county=county, lower_in=lower_in, end=end)
    gc, alt = classes if classes is not None else (None, None)
    rule = placed.rule
    base = {"door_face": door_face.AWAY if placed.turned else door_face.STREET, "door_face_rule": rule,
            "ground_class": gc, "alt_ground_class": alt, "steps_rule": s.steps_rule}
    if placed.measured is None:
        facts = {**base, "state": UNMEASURED, "words": f"foundation: not measured ({placed.error})"}
    else:
        m = measure.with_inputs(placed.measured, {"ground_class": gc, "alt_ground_class": alt})
        group = support.group_of_class(support.effective_class_of(gc, alt), s)
        # Pile ground, and ground not read or not sorted, is judged as ordinary
        # ground (Steph 2026-12-04 and the coordinator call under it): the B+P
        # floor is a foundation cost, noted, never a colour.
        as_group = caps.judged(group)
        methods: dict[str, model.MethodResult] = {}
        # Set lower into the slope the building is the slab's only.
        open_methods = caps.CAP_OPEN[as_group] if m.lowered is None else caps.LOWERED_OPEN
        for name in open_methods:
            methods[name] = model.slab(m, s) if name.startswith("A") else model.raised(m, s, piles=name == "B+P")
        c = caps.cap_of(methods, as_group, s, open_methods=open_methods)
        low = None
        if m.lowered is not None:
            street = _street_ground(terrain, lot, street_lines)
            low = low_wall.Low(
                m.lowered, placed.wall, wall_ground, ring=ring, street=street,
                slab_z=m.lowered.level_z + s.slab_top_in / 12.0,
                below_street=bool(street) and min(z for _, _, z in street) >= m.lowered.natural_high_z)
        if as_group != group:
            c = dataclasses.replace(c, group=group)
        room = stair_room_of(placed.frame, methods[c.best], s, lot=lot, court=court_used or court, lane=lane,
                             standoff_ft=standoff_ft, beside=beside, yards=yards, drive=drive, strict_yards=strict_yards,
                             street_yards=street_yards, street_lines=street_lines, fit_miss_ft=fit_miss_ft,
                             paved_miss_ft=paved_miss_ft, low=low, others=others, walk_ft=walk_ft)
        if yards is not None:
            room["yard_rule"] = yard_rule or "none"
        facts = {**base, **c.facts(), "stair_room": room}
        if steps:
            facts[STEPS] = steps_of(placed.frame, methods[c.best], s, low)
        if as_group != group:
            facts["piles"] = piles_of(m, c, group, as_group, s)
        if low is not None:
            facts[LOWER] = room.pop(LOWER)
        if entrance is not None:
            grounds = [placed]
            if low is not None and placed.ground is not None:
                # The entrance is within the limit of the ground as it lies and
                # as it is dug: whether "grade" is the one or the other is not said.
                grounds.append(dataclasses.replace(placed, ground=lowered.Dug(placed.ground, low.low.level_z)))
            read = [entrance_of(p, m, methods, c, group, s, entrance, terrain=terrain, lot=lot) for p in grounds]
            facts["entrance"] = max(
                read, key=lambda e: (_ENTRANCE_WORST.get((e or {}).get("state"), 0), (e or {}).get("height_in") or 0.0))
        if exposure is not None:
            facts["exposure"] = exposure_rules.exposure_facts(methods[c.best], exposure)
    _make_room(_CACHE)
    _CACHE[key] = facts
    return facts


#: The entrance's worse reading of two, off the lowered floor.
_ENTRANCE_WORST = {entrance_grade.OVER: 3, entrance_grade.HELD: 2, entrance_grade.EXEMPT: 1}


def piles_of(m: Any, c: caps.Cap, group: str, as_group: str, s: Any) -> dict[str, Any]:
    """The B+P floor on ground that needs piles, or whose class is not read and
    may: the note's facts (Steph 2026-12-04). Never a colour."""
    pm = model.raised(m, s, piles=True)
    door, h = caps.worst(pm)
    rise = h - c.height_in
    on = (f"on piles (B+P) {door} is {h:.1f} in above the ground, {rise:.0f} in higher than "
          f"{caps.SHORT.get(c.best, c.best)}'s worst door, "
          + (f"{h - s.cap_in:.1f} in over" if pm.over_cap else f"{s.cap_in - h:.1f} in under")
          + f" the {s.cap_in:g} in cap" + ("" if m.lowered is None else
                                            f", the floor set {m.lowered.lower_in:g} in lower with the slab's"))
    if group == support.NOT_SORTED:
        words = (f"foundation: the ground class is not read and the ground may need piles; {on}; the cap and the "
                 "steps' room are judged on A or B door heights, confirm the steps once the soil is read")
    else:
        words = (f"foundation: soft or swelling ground, screw piles needed; {on}; the cap and the steps' room are "
                 "judged on A or B door heights as on ordinary ground, confirm the steps")
    return {"group": group, "judged_as": as_group, "door": door, "height_in": round(h, 1),
            "rise_in": round(rise, 1), "over_cap": bool(pm.over_cap), "words": words}


def entrance_of(
    placed: place.Placed,
    m: Any,
    methods: Mapping[str, model.MethodResult],
    c: caps.Cap,
    group: str,
    s: Any,
    entrance: tuple[entrance_grade.Rule, str | None, bool],
    *,
    terrain: Any,
    lot: Any,
) -> dict[str, Any] | None:
    """The main entrance's distance from grade on the drawn building
    (:func:`entrance_grade.entrance_facts`), on the floor of the lowest
    method that clears the cap (of any open method where none does) -- and, where the
    ground class is unread (:data:`support.NOT_SORTED`), on the other open
    methods' floors too: ground that may need them."""
    if placed.ground is None:
        return None
    rule, exempt, per_home = entrance
    top = m.high_z + m.lump_ft
    # Where nothing clears the cap, the lowest floor any open method gives:
    # the entrance is never read off a floor the lot need not have.
    pool = c.clear or tuple(c.open_methods) or (c.best,)
    low = min(pool, key=lambda name: methods[name].floor_above_high_in)
    floors = [(caps.SHORT.get(low, low), top + methods[low].floor_above_high_in / 12.0)]
    if group == support.NOT_SORTED:
        floors += [(caps.SHORT.get(name, name), top + methods[name].floor_above_high_in / 12.0)
                   for name in c.open_methods if name != low]
    sf = placed.street_frame
    toward = (sf.bl[0] - sf.fl[0], sf.bl[1] - sf.fl[1])
    if s.street_end_door:
        # The street-facing wall is the end wall, x = 0: the building is one
        # structure (townhouses never stand this way), its grade the average at
        # that wall's two corners.
        ground, fr = placed.ground, placed.frame
        return entrance_grade.entrance_facts(
            lambda along, _y: ground(0.0, along), length_ft=s.width_ft, homes=1, per_home=False, facade_y=0.0,
            floors=floors, rule=rule, near_in=s.near_cap_in + s.tolerance_in, exempt=exempt,
            slope_of=lambda: entrance_grade.lot_slope_pct(
                dem_of(terrain), lot, (fr.fr[0] - fr.fl[0], fr.fr[1] - fr.fl[1])),
        )
    return entrance_grade.entrance_facts(
        placed.ground, length_ft=s.length_ft, homes=s.homes, per_home=per_home,
        facade_y=s.width_ft if placed.turned else 0.0, floors=floors, rule=rule,
        near_in=s.near_cap_in + s.tolerance_in, exempt=exempt,
        slope_of=lambda: entrance_grade.lot_slope_pct(dem_of(terrain), lot, toward),
    )


# --- the colour -------------------------------------------------------------------


def _flag(code: str, by: str, source: str) -> flag_plan.Flag:
    return flag_plan.Flag(code, flag_plan.LOT, by, source=source)


def _apply(x: Any, facts: Mapping[str, Any], judged: flag_plan.Flag | None = None) -> Any:
    x = _apply_entrance(_apply_cap(x, facts), facts.get("entrance"))
    return _apply_judged(_apply_exposure(x, facts.get("exposure")), judged)


def _apply_exposure(x: Any, got: Mapping[str, Any] | None) -> Any:
    """Foundation showing above grade on the view (fg6 leftovers): a cut under
    4 ft is a note (a flag, no reason, the colour unmoved); a deeper one is
    held YELLOW on :data:`EXPOSED_HELD_FLAG`. Never RED; a RED view is left."""
    from flats.score.screen import Triage

    said = exposure_rules.exposure_flag(got)
    if said is None or x.triage is Triage.red:
        return x
    code, reason, holds = said
    if any(f.code == code for f in x.flags):
        return x
    flag = _flag(code, reason, f"{got['words']} -- {exposure_rules.RULING}")
    if not holds:
        return dataclasses.replace(x, flags=(*x.flags, flag))
    reasons = x.reasons if reason in x.reasons else (*x.reasons, reason)
    triage = Triage.yellow if x.triage is Triage.green else x.triage
    return dataclasses.replace(x, triage=triage, flags=(*x.flags, flag), reasons=tuple(reasons))


def _judged_flag(s: Any, facts: Mapping[str, Any]) -> flag_plan.Flag | None:
    """CLEAR-OBJECTIVE for steps that have room only by a step row turning on
    a judgement (:data:`JUDGED`), or None. The rows are read only where ORS
    197A.400 reaches the lot (:func:`flats.ingest.quadfit.stair_judged`)."""
    from flats.score.screen import CLEAR_OBJECTIVE

    got = ((facts.get("stair_room") or {}).get(JUDGED)) or ()
    if not got:
        return None
    design = getattr(getattr(s, "design", None), "key", None) or "?"
    doors = "; ".join(f"{h['door']}'s {h['risers']}-riser unit" for h in got)
    rule = (facts.get("stair_room") or {}).get("yard_rule") or "the step rows read"
    source = (f"foundation: {doors} stands in a required yard only as {rule} allows on a judgement the code "
              f"leaves to the city -- {JUDGED_RULING}")
    return flag_plan.make(JUDGED_FLAG, CLEAR_OBJECTIVE, {"lot": flag_plan.LOT, "design": design, "fact": JUDGED_FACT},
                          source=source)


def _apply_judged(x: Any, flag: flag_plan.Flag | None) -> Any:
    """``x`` with the steps' CLEAR-OBJECTIVE, a note below the yellow line;
    a view already red is left alone."""
    from flats.score.screen import Triage

    if flag is None or x.triage is Triage.red or any(f.code == flag.code and f.key == flag.key for f in x.flags):
        return x
    return dataclasses.replace(x, flags=(*x.flags, flag))


def _apply_entrance(x: Any, ent: Mapping[str, Any] | None) -> Any:
    """The main entrance's distance from grade on the view: RED on
    :data:`ENTRANCE_GRADE` with its bind, or held YELLOW on
    :data:`ENTRANCE_HELD_FLAG`."""
    from flats.score.screen import Triage

    if not ent or x.triage is Triage.red:
        return x
    source = f"{ent['words']} -- {ent['quote']}, {ENTRANCE_RULING}"
    if ent.get("state") == entrance_grade.OVER:
        if any(b.check == ENTRANCE_CHECK for b in x.binds):
            return x
        bind = flag_plan.Bind(ENTRANCE_CHECK, ent["height_in"], ent["limit_in"], ent["over_by_in"], source=source)
        reasons = x.reasons if ENTRANCE_GRADE in x.reasons else (*x.reasons, ENTRANCE_GRADE)
        return dataclasses.replace(x, triage=Triage.red, binds=(*x.binds, bind), reasons=tuple(reasons))
    if ent.get("state") == entrance_grade.HELD and not any(f.code == ENTRANCE_HELD_FLAG for f in x.flags):
        reasons = x.reasons if ENTRANCE_HELD in x.reasons else (*x.reasons, ENTRANCE_HELD)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=tuple(reasons),
                                   flags=(*x.flags, _flag(ENTRANCE_HELD_FLAG, ENTRANCE_HELD, source)))
    return x


def _apply_cap(x: Any, facts: Mapping[str, Any]) -> Any:
    from flats.score.screen import Triage

    if x.triage is Triage.red:
        return x  # already red: nothing to add, nothing to attribute
    state = facts.get("state")
    if state == caps.RED:
        if any(b.check == CHECK for b in x.binds):
            return x
        bind = flag_plan.Bind(
            CHECK, facts["height_in"], facts["cap_in"], facts["over_by_in"],
            source=f"{facts['words']} -- {RULING}",
        )
        reasons = x.reasons if FOUNDATION_STEPS_CAP in x.reasons else (*x.reasons, FOUNDATION_STEPS_CAP)
        return dataclasses.replace(x, triage=Triage.red, binds=(*x.binds, bind), reasons=tuple(reasons))
    held = {
        caps.NEAR: (NEAR_FLAG, NEAR_REASON, f"{facts.get('words')} -- {NEAR_RULING}"),
        caps.CLASS_UNREAD: (CLASS_UNREAD_FLAG, CLASS_UNREAD_REASON, f"{facts.get('words')} -- {RULING}"),
        UNMEASURED: (UNMEASURED_FLAG, UNMEASURED_REASON, str(facts.get("words"))),
    }.get(state)
    out = x
    if held is not None:
        code, reason, source = held
        if not any(f.code == code for f in out.flags):
            reasons = out.reasons if reason in out.reasons else (*out.reasons, reason)
            triage = Triage.yellow if out.triage is Triage.green else out.triage
            out = dataclasses.replace(out, triage=triage, flags=(*out.flags, _flag(code, reason, source)),
                                      reasons=tuple(reasons))
    notes = []
    tight = ((facts.get("stair_room") or {}).get("tight")) or ()
    if tight:
        notes.append((STAIR_TIGHT_FLAG, STAIR_TIGHT,
                      "foundation: steps within half a foot of clear -- " + _hit_words(tight) + f" -- {TIGHT_RULING}"))
    if state == caps.CLOSE:
        notes.append((CLOSE_FLAG, CLOSE_REASON, str(facts.get("words"))))
    piles = facts.get("piles")
    if piles:
        unread = piles.get("group") == support.NOT_SORTED
        notes.append((PILES_UNREAD_FLAG if unread else PILES_FLAG, PILES_UNREAD_REASON if unread else PILES_REASON,
                      f"{piles.get('words')} -- {PILES_RULING}"))
    low = facts.get(LOWER)
    if low:
        # The place's own lines on walls, where a wall is needed.
        cited = ["; ".join(low["cite"])] if low.get("wall_ft") and low.get("cite") else []
        notes.append((LOWER_FLAG, LOWER_REASON, " -- ".join([str(low.get("words")), *cited, LOWER_RULING])))
    for code, reason, source in notes:
        if not any(f.code == code for f in out.flags):
            out = dataclasses.replace(out, flags=(*out.flags, _flag(code, reason, source)))
    holds = []
    if low and low.get("unread"):
        holds.append((LOWER_UNREAD_FLAG, LOWER_UNREAD_REASON,
                      f"foundation: the floor set {low['lower_in']:g} in lower needs a low wall, and whether the place lets one "
                      f"stand in a yard is not read: {low['unread']} -- held YELLOW, never GREEN ({LOWER_RULING})"))
    if low and low.get("pipes"):
        holds.append((LOWER_PIPE_FLAG, LOWER_PIPE_REASON,
                      f"foundation: the floor set {low['lower_in']:g} in lower needs a low wall, dug on the ground kept clear "
                      f"for {' and '.join(low['pipes'])} -- held YELLOW, never GREEN ({LOWER_PIPE_RULING})"))
    for code, reason, source in holds:
        if not any(f.code == code for f in out.flags):
            reasons = out.reasons if reason in out.reasons else (*out.reasons, reason)
            triage = Triage.yellow if out.triage is Triage.green else out.triage
            out = dataclasses.replace(out, triage=triage, reasons=tuple(reasons), flags=(*out.flags, _flag(code, reason, source)))
    return out


def standoff_of(s: Any) -> float:
    """The clear ground the drawing keeps between the wall and the court's
    stalls: the design's (raised by any room kept for the steps) or the
    city's stated buffer, the wider, as :func:`flats.ingest.quadfit` draws
    it. For a court beside the building, the strip its band opens with less
    the walk the code asks beside the drive, which stands on the same strip
    (:attr:`flats.score.paper.Beside.steps_ft`); 0 where the court is not
    one the rules offer."""
    if getattr(s.fit, "beside", False):
        lot = s.lot.facts
        fix = None if s.fit.court_fix is None else Fix(*s.fit.court_fix)
        court = side_court(
            s.design, s.rules, lot.alley, corner=lot.corner, frontage_ft=lot.cap_frontage_ft, fix=fix
        )
        return 0.0 if court is None else court.steps_ft
    gap = float(s.design.parking.building_gap_ft)
    stated = s.rules.get("parking_building_buffer_ft") if s.rules is not None else None
    if isinstance(stated, (int, float)) and not isinstance(stated, bool):
        gap = max(gap, float(stated))
    return gap


def exposure_for(s: Any) -> exposure_rules.Rule | None:
    """The limit on foundation showing above grade reaching ``s``'s lot
    (:func:`flats.ingest.foundation_exposure.rule_for`), or None."""
    lot = getattr(s, "lot", None)
    return exposure_rules.rule_for(getattr(lot, "layer_id", None), getattr(lot, "zone", None))


def _fit_checks(s: Any, names: Sequence[str]) -> list[Any]:
    """``s``'s fit checks by name, off both readings."""
    return [c for x in (s.screening, s.signed) for c in (getattr(x, "checks", None) or ()) if c.check in names]


def fit_miss_of(s: Any) -> float:
    """Feet the fit the court stands on already misses by inside its own
    half foot: the depth (``fit_ft``), and the width too (``fit_across_ft``)
    for a court beside the building. 0 where it clears, and where it misses
    by more: that plan is not GREEN whatever its steps do."""
    names = ("fit_ft", "fit_across_ft") if getattr(s.fit, "beside", False) else ("fit_ft",)
    miss = max((0.0, *(-float(c.slack) for c in _fit_checks(s, names) if c.slack is not None)))
    return miss if miss <= STAIR_TIGHT_FT else 0.0


def paved_miss_of(s: Any) -> float:
    """Feet ``s``'s drawn paving already misses its planted strip by inside
    the fit's half foot (:data:`STRIP_SHORT_KEY`, left on the drawing by
    :func:`flats.ingest.quadfit.strip_drive_checked` with its note). 0 where
    it clears, where no strip is designed in, and where it misses by more:
    that plan is not GREEN whatever its steps do."""
    got = (getattr(s, "drawing", None) or {}).get(STRIP_SHORT_KEY)
    if not isinstance(got, (int, float)) or isinstance(got, bool):
        return 0.0
    return float(got) if 0.0 < got <= STAIR_TIGHT_FT else 0.0


def entrance_for(s: Any) -> tuple[entrance_grade.Rule, str | None, bool] | None:
    """What :func:`facts_for` needs to measure the main entrance's distance
    from grade on ``s``, or None where the zone's entrance rule carries no
    grade limit (:func:`entrance_grade.rule_for`): the rule, the flag-lot
    and flood exemption read off the lot, and whether each home is its own
    structure -- the townhouse form (a unit-lot design, or a zone that takes
    the pod only as townhouses), each house with its own main entrance."""
    from flats.designs.model import Plat
    from flats.score.paper import townhouse_only

    rules = getattr(s, "rules", None)
    rule = entrance_grade.rule_for(rules) if rules is not None else None
    if rule is None:
        return None
    observed = getattr(getattr(s, "lot", None), "observed", None) or {}
    facts = getattr(s, "facts", None)
    permits = tuple(getattr(facts, "resource_permits", ()) or ()) if facts is not None else ()
    per_home = getattr(getattr(s, "design", None), "plat", None) is Plat.unit_lots or townhouse_only(rules)
    return rule, entrance_grade.exemption(observed, permits), bool(per_home)


def checked(
    s: Any,
    *,
    terrain: Any,
    streets: Callable[[], Sequence[tuple[float, float, float, float]]],
    lot_geom: Any,
    classes: tuple[str | None, str | None] | None,
    tlid: str | None = None,
    county: str | None = None,
    yards: Mapping[int, Any] | None = None,
    yards_key: Any = None,
    yard_rule: str | None = None,
    drive: Callable[[Any], Any] | None = None,
    drive_key: Any = None,
    strict_yards: Mapping[int, Any] | None = None,
    street_yards: Mapping[int, Any] | None = None,
    street_lines: Sequence[tuple[float, float, float, float]] = (),
    wall_ground: low_wall.WallGround | None = None,
    others: Any = None,
) -> Any:
    """``s`` with the six-step cap applied and its steps' room read (see the
    module docstring); the room is acted on by
    :func:`flats.ingest.quadfit.foundation_checked`. ``yards`` and the two
    after it, ``strict_yards``, ``street_yards``, ``street_lines``,
    ``drive``, ``drive_key``, ``wall_ground`` and ``others`` are :func:`facts_for`'s."""
    facts = facts_of(
        s, terrain=terrain, streets=streets, lot_geom=lot_geom, classes=classes, tlid=tlid, county=county,
        yards=yards, yards_key=yards_key, yard_rule=yard_rule, drive=drive, drive_key=drive_key,
        strict_yards=strict_yards, street_yards=street_yards, street_lines=street_lines, wall_ground=wall_ground,
        others=others,
    )
    if facts is None:
        if terrain is None or flag_plan.Colour.green not in (s.screening.colour, s.signed.colour):
            return s
        # No GREEN stands on doors nobody read (FOLLOWUPS 530).
        facts = {"state": UNMEASURED, "words": UNREAD_WORDS}
    judged = _judged_flag(s, facts)
    return dataclasses.replace(s, foundation=facts, screening=_apply(s.screening, facts, judged),
                               signed=_apply(s.signed, facts, judged))


def facts_of(
    s: Any,
    *,
    terrain: Any,
    streets: Callable[[], Sequence[tuple[float, float, float, float]]],
    lot_geom: Any,
    classes: tuple[str | None, str | None] | None,
    tlid: str | None = None,
    county: str | None = None,
    yards: Mapping[int, Any] | None = None,
    yards_key: Any = None,
    yard_rule: str | None = None,
    drive: Callable[[Any], Any] | None = None,
    drive_key: Any = None,
    strict_yards: Mapping[int, Any] | None = None,
    street_yards: Mapping[int, Any] | None = None,
    street_lines: Sequence[tuple[float, float, float, float]] = (),
    wall_ground: low_wall.WallGround | None = None,
    others: Any = None,
) -> dict[str, Any] | None:
    """The cap's facts on ``s``'s drawing, as :func:`checked` reads them,
    with no colour applied; None where nothing is drawn or nothing read. A
    plan drawn on the half foot a tight fit is allowed is drawn, and read
    (FOLLOWUPS 530)."""
    from flats.ingest import quadfit, side_drive

    if terrain is None or not s.drawing or _ring_of(s.drawing) is None:
        return None
    if not getattr(s.fit, "fits", False) and not s.drawing.get("fits"):
        return None
    side = getattr(s.facts, "entrance_side_fit", None) if s.facts is not None else None
    return facts_for(
        s.drawing, terrain=terrain, streets=tuple(dict.fromkeys(streets())), lot=lot_geom,
        required=door_face.entrance_required(s.rules, side), classes=classes, tlid=tlid, county=county,
        standoff_ft=standoff_of(s), beside=bool(getattr(s.fit, "beside", False)),
        yards=yards, yards_key=yards_key, yard_rule=yard_rule, entrance=entrance_for(s),
        drive=drive, drive_key=drive_key,
        exposure=exposure_for(s),
        strict_yards=strict_yards, street_yards=street_yards, street_lines=tuple(street_lines),
        fit_miss_ft=fit_miss_of(s),
        paved_miss_ft=paved_miss_of(s),
        wall_ground=wall_ground,
        end=end_door.looks(s),
        steps=front_walk.asked(s),
        others=others,
        court_used=side_drive.used_court(s, s.drawing, quadfit._route_held(s.drawing)),
        walk_ft=float(s.design.parking.building_gap_ft) if s.design.parking.drive_walk else 0.0,
    )


def clear_of(facts: Mapping[str, Any] | None) -> bool:
    """Whether the cap's facts on a drawing hold nothing against it: every
    door clear of the cap (a note within 2 in under it is clear), the
    steps' room kept, the main entrance clear of its grade limit or exempt
    (:mod:`flats.ingest.passing_plan`). Unmeasured is not clear."""
    if not facts or facts.get("state") not in (caps.FITS, caps.CLOSE):
        return False
    if stair_hits(SimpleNamespace(foundation=facts)):
        return False
    ent = facts.get("entrance")
    return not ent or ent.get("state") in (entrance_grade.FITS, entrance_grade.EXEMPT)


def fails_of(facts: Mapping[str, Any] | None) -> bool:
    """Whether the cap's facts on a drawing fail it outright: a door over the
    cap, steps with no room, the main entrance over its grade limit. A
    question is not a fail, and neither is a drawing not read."""
    if not facts:
        return False
    ent = facts.get("entrance") or {}
    return (
        facts.get("state") == caps.RED or ent.get("state") == entrance_grade.OVER
        or bool(stair_hits(SimpleNamespace(foundation=facts)))
    )


# --- room for the steps -------------------------------------------------------------


def stair_hits(s: Any) -> list[dict[str, Any]]:
    """Where ``s``'s drawn steps have no room (:func:`stair_room_of`)."""
    return list(((getattr(s, "foundation", None) or {}).get("stair_room") or {}).get("hits") or ())


def _red(x: Any) -> bool:
    """Whether a view reads RED: on its triage, or on its colour -- a bind
    with a discretionary path round it (a ``fit_ft`` miss open to a variance)
    leaves the triage yellow and the colour red (fd8 bound: 47 NEAR-CAP and 2
    CLASS-UNREAD lots went red on a kept-room plan's variance miss, the triage
    read yellow, and :func:`reconciled` passed the red with no flag)."""
    from flats.score.screen import Triage

    return x.triage is Triage.red or x.colour is flag_plan.Colour.red


def red_anew(alt: Any, first: Any) -> bool:
    """Whether ``alt`` -- ``first``'s plan stood again keeping room for the
    steps -- reads RED in a view (:func:`_red`) where ``first`` did not, or on
    a bind ``first``'s view was not already red on.

    A red the first placement carries in the same view on the same checks is
    not the re-placement's: a check that fails at every spot (Tigard's 48 sq
    ft porch the pod does not have, 18.280.040.I, rulings.yaml
    2026-11-30-tigard-rowhouse-porch-red; ``POD_PORCH_SQFT`` is none) failed
    the kept-room plan too, and 276 Tigard lots read RED on their steps'
    room for it (stair-churn rel16, 1S125DA00200) though the steps had room.
    That view stays as it read on the first placement (:func:`reconciled`
    keeps a red first view), so nothing turns less red; only the other view
    is read on the plan that leaves the steps room."""
    for a, b in ((alt.signed, first.signed), (alt.screening, first.screening)):
        if not _red(a):
            continue
        if not _red(b) or not {x.check for x in a.binds} <= {x.check for x in b.binds}:
            return True
    return False


def next_room(s: Any) -> StairRoom | None:
    """The room to keep for the steps on ``s``'s next placement: what is
    kept now, widened to the worst unit's run on each kind its steps land on.
    None where it keeps no more than now, or :data:`STAIR_PASSES` placements
    have been tried: another would not find more."""
    hits = stair_hits(s)
    if not hits:
        return None
    cur = s.design.stairs or StairRoom()
    if cur.passes >= STAIR_PASSES:
        return None
    need = s.foundation["stair_room"]["need"]
    widened = {k: max(getattr(cur, k), float(need.get(k) or 0.0)) for k in dict.fromkeys(_KEEP.values())}
    risers = max(cur.yard_risers, int(need.get(YARD_RISERS) or 0))
    if all(widened[k] <= getattr(cur, k) + STAIR_TOL_FT for k in widened) and risers <= cur.yard_risers:
        return None
    # The court fixes withheld (FOLLOWUPS 225) stay withheld on every pass
    # after the first: dropped, the second pass took the withheld fix again
    # and the other-fixes search re-ran one fix six times (1S124CC07300).
    return StairRoom(**widened, yard_risers=risers, passes=cur.passes + 1, fixes_tried=cur.fixes_tried,
                     by_wall=cur.by_wall, yard_ft=cur.yard_ft)


def near_room(s: Any) -> StairRoom | None:
    """The last room to try before a lot is RED for want of it: what ``s``'s
    placement kept and still wants, every strip :data:`STAIR_TIGHT_FT` less,
    for one more placement.

    A strip is kept whole or not at all -- where no spot holds it the plan
    is drawn where it stood before -- and it was asked for at the steps' full
    run, though steps within that half foot of clear pass (Steph 2026-12-14,
    an inch is not a failure). So a plan free to move all but a few inches
    of what its steps want was never moved, and read RED by the whole
    distance (red-leftovers 2026-12-16: 1N1E13CD17500, a step 0.64 ft past
    the lot line with 5.5 ft to spare). The steps are read again where the
    plan then stands, as anywhere: this only chooses the spot.

    None where nothing was kept, where the plan with room kept is RED on
    more than its depth or width, or where a landing is further out than the
    plan's whole depth to spare could move it."""
    cur = s.design.stairs
    if cur is None or cur.short_ft > 0:
        return None
    hits = stair_hits(s)
    if not hits and not {b.check for x in (s.signed, s.screening) for b in x.binds} <= {"fit_ft", "fit_across_ft"}:
        return None
    spare = s.screening.fit_slack_ft
    if spare is not None and s.fit is not None and s.fit.orientation is Orientation.width_facing and any(
        float(h["by_ft"]) > max(spare, 0.0) + 2 * STAIR_TIGHT_FT for h in hits if h["hits"] in (COURT, LOT_LINE, YARD)
    ):
        return None
    need = s.foundation["stair_room"]["need"] if hits else {}
    kept = {k: max(getattr(cur, k), float(need.get(k) or 0.0)) for k in dict.fromkeys(_KEEP.values())}
    return StairRoom(**{k: max(v - STAIR_TIGHT_FT, 0.0) for k, v in kept.items()},
                     yard_risers=max(cur.yard_risers, int(need.get(YARD_RISERS) or 0)),
                     passes=STAIR_PASSES, short_ft=STAIR_TIGHT_FT, by_wall=cur.by_wall,
                     yard_ft=cur.yard_ft)


def unforgiven(s: Any) -> Any | None:
    """``s`` with the landings its half foot let pass (``tight``,
    :data:`STAIR_TIGHT_FT`) read as landings, and the room they ask for, so
    the plan can be stood again keeping it; None where it has none."""
    room = (getattr(s, "foundation", None) or {}).get("stair_room") or {}
    tight = list(room.get("tight") or ())
    if not tight or room.get("hits"):
        return None
    beside = bool(getattr(s.fit, "beside", False))
    need = {k: 0.0 for k in _KEEP.values()}
    for h in tight:
        kept, wanted = room_wanted(h["hits"], float(h["run_ft"]), beside=beside,
                                   standoff_ft=float(room.get("standoff_ft") or 0.0))
        need[kept] = max(need[kept], wanted)
    risers = max((int(h["risers"]) for h in tight if h["hits"] == YARD), default=0)
    if risers:
        need[YARD_RISERS] = risers
    kept_room = {k: v for k, v in room.items() if k != "tight"}
    return dataclasses.replace(s, foundation={**s.foundation, "stair_room": {**kept_room, "hits": tight, "need": need}})


def worth_moving(s: Any) -> bool:
    """Whether a plan standing on its steps' half foot is worth standing
    again with room for them: it is not GREEN, or the steps are drawn past
    the lot line."""
    room = (getattr(s, "foundation", None) or {}).get("stair_room") or {}
    tight = room.get("tight") or ()
    return bool(tight) and not _red(s.signed) and (
        s.signed.colour is not flag_plan.Colour.green or any(h["hits"] == LOT_LINE for h in tight))


def moved_reads_better(first: Any, moved: Any) -> bool:
    """Whether ``moved`` -- the plan stood again with room for the steps --
    is kept over ``first``, whose steps only pass on their half foot
    (rel19-fix move read, finding 4: 1N2E19BC10600, 1N2E25CD04200,
    22E09BC02200 held YELLOW on the first spot with a clean GREEN beside
    it): no view worse, and the map colour better, or GREEN either way with
    the steps off the lot line (finding 6: 1S1E29AA01100)."""
    if any(_rank(a) > _rank(b) for a, b in ((moved.signed, first.signed), (moved.screening, first.screening))):
        return False
    if _rank(moved.signed) < _rank(first.signed):
        return True
    past = ((getattr(moved, "foundation", None) or {}).get("stair_room") or {}).get("tight") or ()
    return moved.signed.colour is flag_plan.Colour.green and not any(h["hits"] == LOT_LINE for h in past)


def _hit_words(hits: Sequence[Mapping[str, Any]]) -> str:
    said = []
    for h in hits:
        where = {COURT: "onto the drawn parking court's stalls", LANE: "onto the drawn drive lane",
                 DRIVE: "onto the drive to the street, with no route round it",
                 LOT_LINE: "past the lot line",
                 YARD: "in a required yard, past what the code lets steps project"}[h["hits"]]
        if h.get(OTHERS):
            where = "out on somebody else's road or only driveway across the lot"
        if h.get("wall"):
            where = "in a yard where the place lets no such wall stand" if h["hits"] == YARD else where
            said.append(f"{h['door']}, holding {h['held_in']:.0f} in of ground, stands {h['run_ft']:.0f} ft out and lands "
                        f"{h['by_ft']:.1f} ft {where}")
            continue
        if h.get("up"):
            said.append(f"{h['door']}'s {h['risers']} steps up from the dug ground run {h['run_ft']:.1f} ft out and land "
                        f"{h['by_ft']:.1f} ft {where}")
            continue
        if _level(h):
            said.append(f"{h['door']} needs no step, and its {h['run_ft']:.0f} ft landing lies {h['by_ft']:.1f} ft {where}")
            continue
        said.append(f"{h['door']}'s {h['risers']}-riser unit runs {h['run_ft']:.1f} ft out and lands "
                    f"{h['by_ft']:.1f} ft {where}")
    return "; ".join(said)


def shared_only(s: Any) -> bool:
    """Whether ``s``'s steps have no room only because the fit already misses
    by part of the half foot both are allowed on the parking court
    (:func:`stair_room_of` ``shared_ft``): every landing alone would pass.
    Whether a plan may use both allowances on one strip is Steph's to answer
    (:data:`SHARED_RULING`), and an unanswered question holds a lot YELLOW,
    never RED (1S110AA03700, 1S2E06AD04200, 1S212AA03800)."""
    room = (getattr(s, "foundation", None) or {}).get("stair_room") or {}
    return bool(room.get("hits")) and bool(room.get("shared_ft"))


def level_only(s: Any) -> bool:
    """Whether ``s``'s landings have no room only at doors level with the
    ground (:func:`stair_room_of`): any other hit is within the half foot its
    steps are allowed. Such a door opens onto paving, and a sidewalk may be
    that paving, so the plan is held and never RED (FOLLOWUPS 562)."""
    room = (getattr(s, "foundation", None) or {}).get("stair_room") or {}
    hits = room.get("hits") or ()
    return any(_level(h) for h in hits) and all(
        _level(h) or (not h.get("wall") and not room.get("shared_ft") and h["by_ft"] <= STAIR_TIGHT_FT + 1e-9)
        for h in hits
    )


def blocked(s: Any) -> bool:
    """Whether ``s``'s steps have no room, but for a level door's landing
    alone (:func:`level_only`): such a plan is held YELLOW, so it may still
    stand in for a RED, and never for a GREEN."""
    return bool(stair_hits(s)) and not level_only(s)


def _level(h: Mapping[str, Any]) -> bool:
    """Whether a hit is the landing of a door that takes no step."""
    return h.get("risers") == 0 and not h.get("wall")


def no_room(s: Any, *, tried: str | None = None) -> Any:
    """``s`` RED on its steps' room: a bind on :data:`STAIR_CHECK` and
    :data:`STAIR_ROOM_FLAG` naming each door, what it lands on and by how
    much (Steph 2026-11-20, rulings.yaml 2026-11-20-stair-no-room-red-flag).
    Held YELLOW, with no bind, where the steps would pass alone
    (:func:`shared_only`), where the yard they land in is unsettled
    (:func:`yard_unsettled`), and where the one landing without room is at a
    door level with the ground (:func:`level_only`). A colour already red is
    left alone, so it is not attributed."""
    hits = stair_hits(s)
    if not hits:
        return s
    kept = s.design.stairs
    words = "foundation: no room for the steps -- " + _hit_words(hits)
    if kept is not None:
        words += (f" (placed {kept.passes + 1} times keeping up to {kept.court_ft:.1f} ft behind, "
                  f"{kept.flank_ft:.1f} ft beside and {kept.lot_ft:.1f} ft inside the lot"
                  + (" and its yards" if kept.yard_risers else "") + ")")
    if tried:
        words += f"; {tried}"
    worst = max(float(h["by_ft"]) for h in hits)
    unsettled = yard_unsettled(s, hits)
    if unsettled:
        words += (f"; held YELLOW, not RED: the yard the steps land in rests on a figure the code leaves "
                  f"open here ({', '.join(unsettled)}: two readings tied), and an unanswered rule binds "
                  f"nothing (rel19-fix, Wilsonville 31W24DB00800)")
    level = level_only(s)
    if level:
        words += "; held YELLOW, not RED: the door needs no step, and paving next door may serve as its landing"
    reason, flag = STAIR_ROOM, STAIR_ROOM_FLAG
    shared = not unsettled and shared_only(s)
    if shared:
        reason, flag = STAIR_SHARED, STAIR_SHARED_FLAG
        words += (f"; held YELLOW, not RED: each landing is inside the steps' own half foot, and only the "
                  f"{float(s.foundation['stair_room']['shared_ft']):.1f} ft the fit already misses by on the same "
                  f"ground takes them past it ({SHARED_RULING})")

    def one(x: Any) -> Any:
        from flats.score.screen import Triage

        if _red(x) or any(b.check == STAIR_CHECK for b in x.binds):
            return x
        if unsettled or shared or level:
            reasons = x.reasons if reason in x.reasons else (*x.reasons, reason)
            flags = x.flags if any(f.code == flag for f in x.flags) else (*x.flags, _flag(flag, reason, words))
            triage = Triage.yellow if x.triage is Triage.green else x.triage
            return dataclasses.replace(x, triage=triage, flags=flags, reasons=tuple(reasons))
        bind = flag_plan.Bind(STAIR_CHECK, worst, 0.0, worst, source=f"{words} -- {ROOM_RULING}")
        reasons = x.reasons if STAIR_ROOM in x.reasons else (*x.reasons, STAIR_ROOM)
        flags = x.flags if any(f.code == STAIR_ROOM_FLAG for f in x.flags) else (
            *x.flags, _flag(STAIR_ROOM_FLAG, STAIR_ROOM, words))
        return dataclasses.replace(x, triage=Triage.red, binds=(*x.binds, bind), flags=flags, reasons=tuple(reasons))

    room = {**s.foundation["stair_room"], "state": "no_room", "words": words}
    return dataclasses.replace(s, foundation={**s.foundation, "stair_room": room},
                               screening=one(s.screening), signed=one(s.signed))


def yard_unsettled(s: Any, hits: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    """The setback standards ``s``'s zone leaves tied -- two readings the
    lot's facts cannot choose between (``ambiguous``, RULE-AMBIGUOUS) --
    where every door's steps land only in a required yard (:data:`YARD`):
    that yard's figure is the rule's, and a rule nobody can answer binds
    nothing (the flag plan, 2026-10-02). Merely unsigned figures
    (``untrusted``, the corpus's ordinary state) still bind. Wilsonville
    PDR3 31W24DB00800 (rel19 move read, finding 5): the street-side yard is
    20% of a lot width nobody measured, RULE-AMBIGUOUS, and the steps sat
    clear of the narrower figure. Empty where a hit lands on the court, the
    lane or past the lot line, or every setback is signed."""
    if not hits or any(h["hits"] != YARD for h in hits):
        return ()
    # An unanswered yard is charged at the column's printed figure, which the
    # unread one only widens (Wilsonville: a ten-foot floor under 20% of the
    # width), and the fit's miss on it binds nothing. A building that misses
    # even so has no smaller yard to be saved by: the steps' RED stands
    # (rel19-fix move read, finding 5: 31W24DB00900, short 22.5 ft).
    if any(c.slack is not None and c.slack < -(c.tolerance or 0.0) for c in _fit_checks(s, ("fit_ft", "fit_across_ft"))):
        return ()
    rules = getattr(s, "rules", None)
    if rules is None:
        return ()
    names = getattr(rules, "ambiguous", ()) or ()
    return tuple(dict.fromkeys(n for n in names if "setback" in n or "yard" in n))


_RANK = {"green": 0, "yellow": 1, "red": 2}

#: What a first placement may be held on that is its own doors' foundation
#: reading -- the steps' heights, the ground class they need, whether they
#: were measured at all -- and so is measured again, at the new doors, on the
#: placement that keeps the steps' room (FOLLOWUPS 221 F-B). Its drive drawn
#: too near a lot line is the same: the gap is read again on the drive the new
#: placement draws, and holds that one if it is short (FOLLOWUPS 340,
#: 1S123BC03703: a drive 27 ft off held YELLOW for the first spot's 0 ft).
PLACEMENT_HELD = frozenset({
    "CLOSER_LOOK_DRIVEWAY_LOT_LINE", "ACCESS-DRIVEWAY-LOT-LINE",
    NEAR_REASON, NEAR_FLAG, CLASS_UNREAD_REASON, CLASS_UNREAD_FLAG, UNMEASURED_REASON, UNMEASURED_FLAG,
    CLOSE_REASON, CLOSE_FLAG, PILES_REASON, PILES_FLAG, PILES_UNREAD_REASON, PILES_UNREAD_FLAG,
})


def _rank(x: Any) -> int:
    return _RANK[x.colour.value]


def _held_on(x: Any) -> frozenset[str]:
    """What a view is held on: its reasons and the codes of its flags at
    yellow or above, the steps' own move left out, and a reason that colours
    nothing (:func:`flats.score.flags.quiet_reasons`) with it."""
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    codes = {f.code for f in x.flags if flag_plan.severity_of(f, reg) >= at}
    return frozenset({*x.reasons, *codes} - {STAIR_MOVED, STAIR_MOVED_FLAG} - flag_plan.quiet_reasons(x))


def _clean_green(x: Any) -> bool:
    """Whether a view passes every check outright: GREEN on its triage (the
    screen's own every-standard-cleared answer, :func:`flats.score.screen`)
    and on its colour, with no bind, no reason and no flag at yellow or
    above. The screen's GREEN is the bar, unlowered: the same view would
    stand as it reads behind a GREEN first placement. A triage short of
    green only for reasons that colour nothing (:func:`flats.score.flags.
    quiet_reasons`: a minimum density missed on a big lot) passes too
    (FOLLOWUPS 348); short of green with no reason to say why, it does not."""
    from flats.score.screen import Triage

    return (
        (x.triage is Triage.green or (x.triage is not Triage.red and bool(x.reasons)))
        and x.colour is flag_plan.Colour.green
        and not x.binds
        and set(x.reasons) <= flag_plan.quiet_reasons(x)
    )


def _cleared_by_move(x: Any, before: Any) -> bool:
    """Whether the first placement's YELLOW is left behind with the
    placement the steps had no room at (FOLLOWUPS 221, fd8c F-B:
    1S2E04BA  -15800, 1S2E09BA  -08500, 1N1E35DC  -04200, 1S1E12CA  -03600).

    The first placement is not a plan that can be built -- its steps land on
    the court, the lane or past the lot line -- so its colour is a reading of
    a spot the plan does not stand on. Where the re-placed plan, screened the
    whole way, passes every check outright (:func:`_clean_green`) and none of
    what the first was held on (:func:`_held_on`) is still held at the new
    spot, that YELLOW was the stair-blocked spot's alone and the new GREEN
    stands. Anything less -- the new view yellow or red, any bind or
    reason on it, a first view held on something the new one still
    names, a first view RED -- keeps the hold, so the move never makes a
    GREEN that the new plan does not earn by itself."""
    if _red(before) or _rank(before) == 0 or not _clean_green(x):
        return False
    return not (_held_on(before) & _held_on(x))


def reconciled(first: Any, alt: Any) -> Any:
    """The answer once ``alt`` -- ``first``'s plan stood again with room kept
    for the steps, through the whole screen -- is back.

    * ``alt`` red, and ``first``'s steps short only by what its fit misses by
      on the same ground (:func:`shared_only`), or only at a door that needs no
      step (:func:`level_only`): ``first``, held YELLOW.
    * ``alt`` red on its own steps' room: it, with its own flag.
    * ``alt`` red for anything else: ``first`` RED on its steps' room (the plan
      that leaves them room does not pass), the other reasons named -- unless
      every red view of ``alt`` is one ``first`` already read red on the same
      checks (:func:`red_anew`): that red is the lot's, not the steps'.
    * Otherwise ``alt`` (its steps have room, or it would be red), and every
      view whose colour differs from ``first``'s carries
      :data:`STAIR_MOVED_FLAG` so the move is attributable: a better colour
      is held at ``first``'s, so nothing becomes GREEN that was not; a worse
      one reads as it is, the flag naming why (fd8 bound: 1,326 green ->
      yellow re-placements named nothing). A view of the same colour held on
      something else (:func:`_held_on`) carries it too, unless GREEN (fd8b
      move read F2). A view red on the first placement stays as it read.
      A GREEN whose first placement was held only on that placement's own
      reading (:data:`PLACEMENT_HELD`: its doors near the cap, their ground
      class unread, or unmeasured; its drive too near a lot line) reads GREEN
      unflagged: the cap was worked again at the new doors and they are
      clear, and the drive measured again where it now runs, so nothing
      the first colour stood on is left (FOLLOWUPS 221 F-B: 1S2E04BA  -15800
      and three more first YELLOW on FOUNDATION-NEAR-CAP or -CLASS-UNREAD).
      A YELLOW first view whose re-placed view passes every check outright
      is not held (:func:`_cleared_by_move`, FOLLOWUPS 221 F-B): its colour
      was the stair-blocked spot's.

    ``first`` is the answer every search kept, capped once
    (:func:`flats.ingest.quadfit.foundation_checked`); ``alt`` is the whole
    screen again with room kept, capped once -- never an answer some outer
    search chose between after the cap had moved it (fd8 bound: a re-placed
    reading red on the steps sent 11E25AA02800 to the narrow-lane search,
    whose GREEN then stood).
    """
    if red_anew(alt, first):
        if not (shared_only(first) or level_only(first)) and (
            STAIR_ROOM in alt.signed.reasons or STAIR_ROOM in alt.screening.reasons
        ):
            return alt
        why = ", ".join(dict.fromkeys(b.check for b in (*alt.signed.binds, *alt.screening.binds))) or "red"
        return no_room(first, tried=f"with room kept for them the plan is red ({why})")

    def held(x: Any, before: Any) -> Any:
        from flats.score.screen import Triage

        # A view already red on the first placement stays as it read: a
        # second placement never takes a red lot out of red.
        if _red(before):
            return before
        if any(f.code == STAIR_MOVED_FLAG for f in x.flags):
            return x
        if _cleared_by_move(x, before):
            return x
        same = _rank(x) == _rank(before)
        # Same colour on what it is held on: nothing to attribute. A GREEN on
        # GREEN is never flagged (the flag would turn it yellow).
        if same and (x.colour is flag_plan.Colour.green or _held_on(x) == _held_on(before)):
            return x
        better = _rank(x) < _rank(before)
        if better and x.colour is flag_plan.Colour.green and _held_on(before) - _held_on(x) <= PLACEMENT_HELD:
            return x
        if same:
            # fd8b move read F2: 8 lots first yellow on the cap (NEAR-CAP,
            # CLASS-UNREAD) read yellow after the move on something else
            # (MEASURE-COURT-TURNS ...) and nothing said the plan had moved.
            words = (f"foundation: the plan was stood again to leave the steps room and reads {x.colour.value} "
                     f"there on {', '.join(sorted(_held_on(x))) or 'nothing named'}; the first placement read "
                     f"{before.colour.value} on {', '.join(sorted(_held_on(before))) or 'nothing named'}")
        else:
            words = (f"foundation: the plan was stood again to leave the steps room and reads {x.colour.value} "
                     f"there; the first placement read {before.colour.value}"
                     + (", so it is held" if better else ", so the new placement's colour stands"))
        triage = Triage.yellow if better and x.triage is Triage.green else x.triage
        reasons = x.reasons if STAIR_MOVED in x.reasons else (*x.reasons, STAIR_MOVED)
        return dataclasses.replace(x, triage=triage, flags=(*x.flags, _flag(STAIR_MOVED_FLAG, STAIR_MOVED, words)),
                                   reasons=tuple(reasons))

    facts = dict(alt.foundation or {})
    if facts.get("stair_room") is not None:
        kept = alt.design.stairs
        facts["stair_room"] = {**facts["stair_room"], "state": "moved",
                               "kept": None if kept is None else kept.model_dump(exclude=None if kept.yard_ft else {"yard_ft"}),
                               "first_hits": stair_hits(first),
                               # What the stair-blocked spot read, kept where its
                               # colour is left behind (FOLLOWUPS 221 F-B).
                               "first_colour": first.signed.colour.value}
    return dataclasses.replace(alt, foundation=facts, screening=held(alt.screening, first.screening),
                               signed=held(alt.signed, first.signed))


__all__ = [
    "CHECK",
    "PILES_FLAG",
    "PILES_REASON",
    "PILES_UNREAD_FLAG",
    "PILES_UNREAD_REASON",
    "CLASS_UNREAD_FLAG",
    "CLOSE_FLAG",
    "ENTRANCE_CHECK",
    "ENTRANCE_GRADE",
    "ENTRANCE_HELD",
    "ENTRANCE_HELD_FLAG",
    "FOUNDATION_STEPS_CAP",
    "LOWER",
    "LOWER_FLAG",
    "LOWER_REASON",
    "LOWER_PIPE_FLAG",
    "LOWER_PIPE_REASON",
    "LOWER_UNREAD_FLAG",
    "LOWER_UNREAD_REASON",
    "NEAR_FLAG",
    "REASONS",
    "ROW_COLUMN",
    "STAIR_CHECK",
    "STAIR_MOVED_FLAG",
    "STAIR_ROOM",
    "STAIR_ROOM_FLAG",
    "STAIR_SHARED",
    "STAIR_SHARED_FLAG",
    "UNMEASURED_FLAG",
    "checked",
    "classes_of",
    "clear_of",
    "dem_of",
    "entrance_for",
    "entrance_of",
    "facts_for",
    "facts_of",
    "near_room",
    "next_room",
    "red_anew",
    "blocked",
    "level_only",
    "no_room",
    "reconciled",
    "shared_only",
    "fit_miss_of",
    "paved_miss_of",
    "moved_reads_better",
    "stair_hits",
    "stair_room_of",
    "unforgiven",
    "worth_moving",
    "yard_unsettled",
    "standoff_of",
    "with_classes",
]
