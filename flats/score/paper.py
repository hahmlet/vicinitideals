"""What a design needs from a lot, before any lot is looked at.

The screen answers "does this pod fit *here*". This answers the question that
comes before it: **what would a lot have to be** for this pod to be legal in
this zone at all. Nothing here touches parcel data — it is the design and the
zone's numbers, and it is arithmetic.

Two things make it worth its own module.

It is the design catalog's product surface. A pod is 80 ft wide or it is 56;
one of those clears a zone requiring 10 ft side setbacks on a 55 ft lot and one
does not, and that is decided by the rule set and the footprint alone. Laid out
per zone, this says which markets a design can play in before a single parcel
is screened — and, run across designs, which design opens the most zones.

And it is where the plat path stops being a decision buried in a rule file. A
four-unit attached building can be permitted as a quadplex on one lot or as
four townhouse lots, and cities state different standards for each. That is a
property of the *building* — of how it is being brought to market — so it lives
on the design, and the two paths are two designs producing two answers side by
side rather than one answer somebody had to choose.

What this deliberately does not do: decide GREEN or RED. A lot that clears
every number here can still fail on slope, sewer, access, or the site plan.
Paper fit is necessary, never sufficient — and every answer carries which of
the standards behind it a reviewer has actually signed, so a planning view
built on draft encoding is legible as one rather than mistaken for a verdict.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import math
from collections.abc import Iterator, Sequence
import dataclasses
from dataclasses import dataclass, field as _dc_field
from pathlib import Path
from typing import TYPE_CHECKING

from flats.designs.model import Design, Orientation, ParkingConfig, Plat
from flats.fit.drive_court import DriveCourt
from flats.geom.edges import bearing_delta
from flats.score.turns import AS_DRAWN, UNSEARCHED, Fix, Shape, Unsearched, fixes
from flats.score import drive_mouth, drive_parking, two_rows as _two_rows

if TYPE_CHECKING:  # pragma: no cover - typing only
    from flats.fit.rectangle import Fit
    from flats.rules.resolver import ZoneResolution

#: What sets the area floor. Named rather than inferred so the page can say
#: which standard is the one to argue with.
BY_MIN_LOT = "min_lot_sqft"
BY_COVERAGE = "max_coverage_pct"
BY_ENVELOPE = "envelope"
#: The lot the building, its pavement and the open space or landscaping the
#: code asks to be left over add up to (FOLLOWUPS 7): the screen's
#: ``landscaped_pct`` / ``open_space_pct`` / ``open_space_sqft`` checks read
#: backwards into an area.
BY_LEFTOVER = "leftover"

#: The leftover standards the paper lot is charged for, as (field, share):
#: a share is a percent of the whole lot, an area is square feet.
_LEFTOVER_FIELDS: tuple[tuple[str, bool], ...] = (
    ("min_landscaped_pct", True),
    ("open_space_min_pct", True),
    ("open_space_min_sqft", False),
)

#: What sets the width, for the same reason. The building with the lane
#: beside it, the row of stalls behind it, or a lot-width standard above both.
ACROSS_BUILDING = "building"
ACROSS_COURT = "parking_court"
ACROSS_MIN_WIDTH = "min_lot_width_ft"


@dataclass(frozen=True, slots=True)
class PaperFit:
    """The smallest lot this design could be legal on in this zone."""

    design: str
    jurisdiction: str
    zone: str
    #: Frontage the envelope plus its side setbacks consumes. The envelope
    #: across is the footprint with the drive lane beside it, or the row of
    #: stalls behind it, whichever is wider; a lot-width standard can then
    #: raise the whole.
    min_width_ft: float | None = None
    #: Front lot line to rear: footprint, front setback, and whichever is
    #: deeper of the rear setback and the parking court behind the building.
    min_depth_ft: float | None = None
    #: What the parking asks of the lot behind the building — the standoff
    #: off the rear wall, a row of stalls and the aisle serving them, the
    #: design's own geometry raised by any figure the zone states. 0.0 where
    #: the design parks nowhere the lot has to give depth for.
    parking_depth_ft: float = 0.0
    #: What that row of stalls asks across the lot: the design's floor,
    #: raised to the zone's legal minimum and cut to its cap, each at the
    #: zone's stated width or the design's where none is stated. 0.0 with no court.
    parking_width_ft: float = 0.0
    #: The drive lane beside the building that reaches the court, the design's
    #: figure raised by the zone's two-way driveway minimum. 0.0 with no court.
    lane_ft: float = 0.0
    #: How many stalls the court was drawn with, after the zone's floor and cap.
    stalls: int = 0
    #: Which of the three set ``min_width_ft`` in the reported orientation.
    width_binding: str = ""
    #: The binding area floor across every standard that states one.
    min_area_sqft: float | None = None
    #: Which standard set that floor.
    binding: str = ""
    #: None where the zone states no height standard we hold. False where it
    #: states one the design misses -- a ceiling it exceeds, or a floor it
    #: does not reach. A mixed-use district that writes a minimum is keeping a
    #: single-storey box off a main street, and that is a standard about this
    #: building, so the two bounds answer one question rather than two.
    height_ok: bool | None = None
    #: Which orientation these numbers are for — the less demanding one.
    orientation: str = ""
    #: Which plat path was costed. The same building on the same zone answers
    #: differently under the two, which is the point of asking.
    plat: str = ""
    #: Standards this calculation needed and cannot get for this plat path —
    #: either the zone does not state them, or it states them for the other
    #: path and the number on file is about a different thing. A number
    #: computed without one is a lower bound: the real requirement can only be
    #: larger.
    unknown: tuple[str, ...] = ()
    #: Standards used here that no reviewer has signed. Separate from
    #: ``unknown`` on purpose. A screening verdict may not rest on these — that
    #: is what the signature exists for — but a planning question ("which
    #: markets could this pod play in") is worth answering from the encoding we
    #: have, as long as the answer says what it rests on. Refusing to compute
    #: would not be caution; it would be a blank page describing a corpus of
    #: 650 encoded standards as though it held none.
    unsigned: tuple[str, ...] = ()
    #: Standards left out on purpose, with why. A street-side setback binds
    #: corner lots only, and applying it to every lot would overstate the
    #: frontage this design needs everywhere.
    excluded: tuple[str, ...] = _dc_field(default_factory=tuple)

    @property
    def complete(self) -> bool:
        """Whether every standard this needs was there to read."""
        return not self.unknown

    @property
    def signed(self) -> bool:
        """Whether every standard behind this has been through review."""
        return not self.unsigned

    @property
    def certain(self) -> bool:
        """Complete and signed — the only state a decision may rest on."""
        return self.complete and self.signed

    @property
    def fits_height(self) -> bool:
        """False only where a height standard is held and the design misses it.

        Missing one is now two things, not one: over the ceiling, or under the
        floor. A zone stating no height standard at all still reads True here
        -- unasked is not the same as failed, and ``height_ok is None`` is
        where that distinction is kept.
        """
        return self.height_ok is not False


def _height_ok(
    design,
    ceiling: float | None,
    floor: float | None,
    storeys: float | None,
    ground: float | None = None,
) -> bool | None:
    """Whether the design clears every height standard the zone states.

    ``None`` where it states none of the four, which is not the same as
    passing: a zone with no height on file has not been asked the question.
    The ground storey's floor is cleared only by a design that states its
    ground storey; one that states none has not met it.
    """
    stated = getattr(design, "ground_story_ft", None)
    # The floor on the height the building measures where the design states
    # it (rulings.yaml 2026-11-12-pod-height-19ft-1in-no-parapet); the
    # ceiling on the overall height, the cautious side.
    measured = getattr(design, "measured_height_ft", None)
    floor_on = measured if measured is not None else design.height_ft
    bounds = [
        ceiling is None or design.height_ft <= ceiling,
        floor is None or floor_on >= floor,
        storeys is None or float(design.stories) >= storeys,
        ground is None or (stated is not None and stated >= ground),
    ]
    if ceiling is None and floor is None and storeys is None and ground is None:
        return None
    return all(bounds)


def _number(rules: "ZoneResolution", name: str) -> float | None:
    """A standard's number, or None where the zone does not state one."""
    got = rules.get(name)
    return float(got) if isinstance(got, (int, float)) else None


def larger_side_yard_ft(rules: "ZoneResolution") -> float | None:
    """The larger of two unequal side yards as a building is held to it
    (``setback_side_larger_ft``), or None where the code states one side
    yard or the larger is no more than the side yard itself.

    The printed figure, plus what a side yard height plane adds to the side
    yard at this design's height: the plane starts at the REQUIRED yard on
    each side (Milwaukie 19.200, "Side yard height plane"), so what it adds
    to the smaller yard it adds to the larger, once."""
    larger = _number(rules, "setback_side_larger_ft")
    if larger is None:
        return None
    side = _number(rules, "setback_side_ft") or 0.0
    printed = getattr(rules.values.get("setback_side_ft"), "before_step_back", None)
    plane = max(0.0, side - float(printed)) if printed is not None else 0.0
    out = larger + plane
    return out if out > side else None


def _pair(side: float | None, total: float | None) -> float | None:
    """What both side yards take off the width, from whichever the code states.

    Neither stated is None -- an unknown requirement, not a free one. Both
    stated is the larger, because a combined minimum and a per-side floor are
    two standards and a lot has to meet both.
    """
    doubled = None if side is None else 2 * side
    if total is None:
        return doubled
    return total if doubled is None else max(total, doubled)


#: How a standard stated for ONE unit lot reads on the parent, where the
#: four unit lots stand side by side along the street, each running from the
#: front lot line to the rear: four of the area, the width and the frontage;
#: the depth once, since every unit lot is as deep as the parent; and a
#: depth-to-width ceiling a quarter as high, since each unit lot is a quarter
#: as wide for the same depth. Anything not named here is not a lot standard
#: and does not reach this helper.
_ON_THE_PARENT: dict[str, str] = {
    "min_lot_sqft": "times",
    "min_lot_width_ft": "times",
    "min_average_lot_width_ft": "times",
    "min_frontage_ft": "times",
    "min_lot_depth_ft": "same",
    "max_lot_depth_ratio": "divided",
}


def _on_the_parent(name: str, value: float, lots: int) -> float:
    how = _ON_THE_PARENT.get(name, "times")
    if how == "same":
        return value
    if how == "divided":
        return value / lots
    return value * lots


def townhouse_only(rules: "ZoneResolution") -> bool:
    """Whether this zone takes the pod only as townhouses, each home on its
    own lot: the permission itself rests on ``unit_lots`` -- a variant that
    opens ``quadplex_allowed`` on that fact (Tualatin RH, Sandy R-1), or a
    relief path that names it (Fairview VMU's conditional use, 19.135.010
    row c).

    Steph 2026-10-15: "'Townhomes' will have separate lots." Where the
    building is permitted only as townhouses, the lot being divided does not
    hold middle housing on one parcel to begin with, so ORS 92.031's
    parent-lot reading is not the path, and the zone's own lot standards are
    the standards of each unit lot.
    """
    got = rules.values.get("quadplex_allowed")
    if got is None:
        return False
    if got.value is True and "unit_lots" in tuple(getattr(got, "when", ()) or ()):
        return True
    return got.value is not True and any(
        "unit_lots" in when for when, value, _ in getattr(got, "relief", ()) if value is True
    )


def lot_standard(
    rules: "ZoneResolution", name: str, *, per_unit: bool, lots: int
) -> tuple[float | None, bool]:
    """A lot standard for this plat path, and whether the encoding answers.

    ``min_lot_sqft`` is defined as the minimum lot area *for a fourplex*, so on
    the split path there are three things it could mean, and only one of them
    is right.

    It is not four of them. Multiplying a 7,000 sq ft minimum by four invents a
    28,000 sq ft requirement out of a standard that says nothing of the kind.

    It is not a per-child-lot number either, in Oregon. A middle housing land
    division is judged against the land use regulations "applicable to the
    original lot or parcel" (ORS 92.031(2)(b)), and a city may not add approval
    criteria of its own for the resulting lots (92.031(4)(c)). The parent lot
    meets the zone; the children inherit no standards to meet. So where a layer
    encodes ``land_division_parent_standards``, the split path reads the same
    number as the one-lot path — which is what the statute says, and why 76 of
    86 fourplex zones were reporting a hole that was never in the code.

    Where a jurisdiction is outside that regime, or states its own townhouse
    lot standards for a conventional subdivision, it encodes them by carrying
    the ``unit_lots`` condition on a variant, and those *are* per-lot: four of
    them side by side (:data:`_ON_THE_PARENT` says what "side by side" does to
    each standard). Where neither is true this returns nothing and reports
    the standard as one we do not have, which is honest and is an encoding task.

    And where the zone takes the building ONLY as townhouses
    (:func:`townhouse_only`, Steph 2026-10-15), the parent-lot reading is not
    the path: the zone's own number is every unit lot's, side by side. The
    conservative reading -- a city that meant the figure for the whole
    project is asked four times it, never a quarter.
    """
    got = rules.values.get(name)
    value = getattr(got, "value", None)
    if not isinstance(value, (int, float)):
        return None, True
    if not per_unit:
        return float(value), True
    each = home_lot_standard(rules, name, lots=lots)
    if each is not None:
        return _on_the_parent(name, each, lots), True
    if rules.get("land_division_parent_standards") is True:
        return float(value), True
    return None, False


def _per_home_lot(name: str, value: float, lots: int) -> float:
    """The inverse of :func:`_on_the_parent`: a whole project's figure, as one
    of its ``lots`` home lots holds it."""
    how = _ON_THE_PARENT.get(name, "times")
    if how == "same":
        return value
    if how == "divided":
        return value * lots
    return value / lots


def home_lot_standard(rules: "ZoneResolution", name: str, *, lots: int) -> float | None:
    """A lot standard as ONE home lot of the townhouse form must meet it, where
    the zone states it for townhouse lots; None where it does not -- no number,
    or a number the parent lot meets on the four lots' behalf (ORS 92.031's
    reading, :func:`lot_standard`).

    It is stated for townhouse lots in two ways: on a ``unit_lots`` variant
    (the zone's townhouse row), or as the zone's own number where the zone
    takes the building only as townhouses (:func:`townhouse_only`). A variant
    the loader multiplied out to the building (``whole_project``: "1,500 sq ft
    per dwelling") is divided back to one lot.
    """
    got = rules.values.get(name)
    value = getattr(got, "value", None)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    if "unit_lots" in tuple(getattr(got, "when", ()) or ()):
        if getattr(got, "whole_project", False):
            return _per_home_lot(name, float(value), lots)
        return float(value)
    if townhouse_only(rules):
        return float(value)
    return None


def townhouse_lots(rules: "ZoneResolution") -> bool:
    """Whether the townhouse form's lots are conventional townhouse lots --
    the zone states its own standards for them, on a ``unit_lots`` variant of
    a lot standard (a number or an exemption), or takes the building only as
    townhouses (:func:`townhouse_only`) -- rather than the children of a
    middle housing land division, which inherit no standards and reach the
    street by easement (ORS 92.031(3)(c)(B), "Pedestrian access from each
    dwelling unit to a private or public road").

    A townhouse lot fronts a street: every lot standard such a row prints --
    a frontage, a width at the front lot line -- is measured along one. So
    each home lot runs from the street back, side by side with the next, and
    the row of homes faces the street (:func:`faces_the_street`).
    """
    if townhouse_only(rules):
        return True
    return any(
        "unit_lots" in tuple(getattr(rules.values.get(name), "when", ()) or ())
        for name in _ON_THE_PARENT
    )


def faces_the_street(rules: "ZoneResolution", design: Design) -> bool:
    """Whether the building must keep its long side to the street: the code
    says so (``orientation_constraint: axis_required``), or the design is
    platted as townhouse lots (:func:`townhouse_lots`), each of which has to
    front the street with its own width. Turned end-on, three of the four
    homes would sit on lots behind the first with no street line at all.

    Steph 2026-10-15, "'Townhomes' will have separate lots"; the bound of
    b1bd20ff found 78 lots GREEN as townhouses only end-on.
    """
    if rules.get("orientation_constraint") == "axis_required":
        return True
    return design.plat is Plat.unit_lots and townhouse_lots(rules)


#: The field holding the angle a zone's main-entrance standard lets the
#: doors stand off the street (``entrance_angle_max_deg``).
ENTRANCE_ANGLE_FIELD = "entrance_angle_max_deg"


def door_limit(rules: "ZoneResolution", design: Design) -> float | None:
    """How far, in degrees, the face carrying ``design``'s doors may stand
    off a street the lot abuts, where the zone's main-entrance standard
    makes the doors face the street (``entrance_faces_street`` ``required``
    or ``required_named``; FOLLOWUPS 153, rulings.yaml
    ``2026-11-08-no-porch-end-door``); ``None`` where no such standard
    binds, or the building is already made to face the street
    (:func:`faces_the_street`).

    The doors face A street: any street the lot abuts -- its front, or a
    corner's side street (``entrance_faces_street``'s "facing either street
    counts"; Portland 33.110.230.B.3 lets the applicant choose the
    frontage) -- so the fit may stand the building end-on to the front with
    its doors to the side street (rel4 move-read finding 2, 1N2E22BD
    -06800). The angle is the one the code prints
    (``entrance_angle_max_deg``: "be at an angle of up to 45 degrees from
    the street"); unread, nought -- the doors parallel to a street line.

    ``None`` too inside :func:`doors_to_the_side`: the second search for a
    lot that fits only with its doors to a side yard (rulings.yaml
    ``2026-11-10-side-door-fit-yellow``); :func:`door_rule` says whether
    the standard binds whatever that search.
    """
    if _DOORS_TO_THE_SIDE.get():
        return None
    return door_rule(rules, design)


#: The ``entrance_faces_street`` values that make the doors face a street.
ENTRANCE_REQUIRED = ("required", "required_named", "required_transit")


def door_rule(rules: "ZoneResolution", design: Design) -> float | None:
    """:func:`door_limit` as the code states it, whether or not the search
    for a side-door fit (:func:`doors_to_the_side`) is under way."""
    if design.door_face != "width" or faces_the_street(rules, design):
        return None
    if rules.get("entrance_faces_street") not in ENTRANCE_REQUIRED:
        return None
    got = rules.get(ENTRANCE_ANGLE_FIELD)
    return float(got) if isinstance(got, (int, float)) and got > 0 else 0.0


def drawn_door_limit(rules: "ZoneResolution", design: Design) -> float | None:
    """:func:`door_limit` for the plan as drawn: the same angle too where the
    building already keeps its long side to the front
    (:func:`faces_the_street`: townhouse lots, or an axis the code fixes).
    That front may be a line the code gives the doors no credit for -- a
    private drive (FOLLOWUPS 386: 1S224CA01500, GREEN as townhouses facing
    only the drive) -- so on a lot with such a line the drawing is read
    (:func:`flats.ingest.quadfit.drawn_door_turned`)."""
    got = door_limit(rules, design)
    if got is not None:
        return got
    if _DOORS_TO_THE_SIDE.get() or design.door_face != "width" or not faces_the_street(rules, design):
        return None
    if rules.get("entrance_faces_street") not in ENTRANCE_REQUIRED:
        return None
    angle = rules.get(ENTRANCE_ANGLE_FIELD)
    return float(angle) if isinstance(angle, (int, float)) and angle > 0 else 0.0


#: Set while a lot is searched with its doors free to face a side yard
#: (:func:`doors_to_the_side`); read only by :func:`door_limit`.
_DOORS_TO_THE_SIDE: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "doors_to_the_side", default=False
)


@contextlib.contextmanager
def doors_to_the_side() -> Iterator[None]:
    """Search the pod with its door face free to stand to a side yard, as
    though no entrance standard bound it (:func:`door_limit` returns
    ``None``), for the duration of the block.

    Steph 2026-11-10 (rulings.yaml ``2026-11-10-side-door-fit-yellow``,
    FOLLOWUPS 177): the 2026-11-08 ruling stands for the design -- no
    street-facing door on the end home -- but where a code makes the doors
    face the street and the pod fits only turned sideways, the lot is
    YELLOW ("fits only with doors facing the side; needs a street-facing
    end door (design change)"), never GREEN and not RED on that ground
    alone. The caller (:func:`flats.ingest.quadfit.side_door_checked`)
    marks the lot so every screen in the block holds it out of GREEN
    (:attr:`flats.score.screen.LotFacts.entrance_side_fit`)."""
    token = _DOORS_TO_THE_SIDE.set(True)
    try:
        yield
    finally:
        _DOORS_TO_THE_SIDE.reset(token)


#: How far the door face may turn from a street before the doors no longer
#: face it, where a zone's entrance standard is unread or unsettled
#: (``entrance_faces_street`` absent or ``unclear``). Forty-five degrees is
#: the angle the Large Cities Model Code (OAR 660-046 Exhibit B,
#: C.2.b.ii, "Be at an angle of up to 45 degrees from the street") and the
#: codes copied from it print; a judgement for a zone that prints none, and
#: one that only decides which fits are held out of GREEN, never failed.
ENTRANCE_TURN_DEG = 45.0


def entrance_unsettled(rules: "ZoneResolution", design: Design) -> bool:
    """Whether a turned fit of ``design`` here waits on an entrance standard
    nobody has settled: the design's doors are all on one face, the building
    is not already made to face the street, and the zone's
    ``entrance_faces_street`` is ``unclear`` or was never read (FOLLOWUPS
    153). ``alternative`` and ``not_required`` let the turned fit stand;
    ``required`` searches only fits whose doors face a street
    (:func:`door_limit`)."""
    if design.door_face is None or faces_the_street(rules, design):
        return False
    return rules.get("entrance_faces_street") in (None, "unclear")


def entrance_street_named(rules: "ZoneResolution", design: Design) -> bool:
    """Whether the zone makes the doors of ``design`` face the street and,
    on a lot with more than one, names which street
    (``entrance_faces_street: required_named``, FOLLOWUPS 153 round 2):
    Wood Village's official address, downtown Estacada's busiest street or
    Broadway, Hayden Island's Core Access Street. Nothing the screen reads
    says which street that is, so a fit on such a lot cannot be shown to
    face the right one."""
    return design.door_face is not None and (
        rules.get("entrance_faces_street") == "required_named"
    )


def entrance_street_transit(rules: "ZoneResolution", design: Design) -> bool:
    """Whether the zone makes the doors of ``design`` face the lot's transit
    street of the highest class where it has more than one street
    (``entrance_faces_street: required_transit``, PCC 33.120.231.B.3;
    :mod:`flats.ingest.door_transit` reads which street that is)."""
    return design.door_face is not None and rules.get("entrance_faces_street") == "required_transit"


def turns_on_the_street(rules: "ZoneResolution", design: Design) -> bool:
    """Whether a fit of ``design`` here is right or wrong by the way it stands
    to the street: the building must keep its long side to it
    (:func:`faces_the_street`), its doors must face one (:func:`door_rule`,
    the standard as stated, whether or not the side-door search is under
    way), or a turned fit waits on an entrance standard nobody has settled
    (:func:`entrance_unsettled`). On a lot whose street direction nobody
    measured, no such fit can be shown right (FOLLOWUPS 164)."""
    return (
        faces_the_street(rules, design)
        or door_rule(rules, design) is not None
        or entrance_unsettled(rules, design)
    )


def door_turn_deg(fit: "Fit", bearings: "tuple[float, ...]") -> float | None:
    """How far the face carrying the doors stands from the nearest street
    direction, 0 to 90 degrees, for a design whose doors are on its
    ``width`` face: the fit's grid angle is the direction its across side
    runs, which is the width face standing ``width_facing`` and the depth
    face standing ``depth_facing``. ``None`` where the fit or the lot names
    no direction."""
    if fit.angle_deg is None or fit.orientation is None or not bearings:
        return None
    face = fit.angle_deg + (0.0 if fit.orientation is Orientation.width_facing else 90.0)
    return min(bearing_delta(face, b) for b in bearings)


def door_turned(design: Design, fit: "Fit", bearings: "tuple[float, ...]") -> bool:
    """Whether ``fit`` stands ``design`` with its doors turned away from
    every street (more than :data:`ENTRANCE_TURN_DEG`). A fit that names no
    angle is read by its orientation alone: end-on is turned."""
    if design.door_face is None or not fit.fits:
        return False
    turn = door_turn_deg(fit, bearings)
    if turn is None:
        return fit.orientation is Orientation.depth_facing
    return turn > ENTRANCE_TURN_DEG




#: Parking configurations that put a row of stalls and its drive aisle behind
#: the building. ``tuck_under`` is inside the footprint and ``street_only``
#: provides none, so neither asks the lot for depth or width the footprint
#: does not already show. ``side_drive`` costs width and no depth; no catalog
#: design uses it, and charging it is a separate piece of work.
_COURT_CONFIGS = frozenset({ParkingConfig.rear_court})


@dataclass(frozen=True, slots=True)
class Alley:
    """An alley along the lot, as quadfit's s4 measured it, and which line it is.

    Handed to :func:`court_depth` and :func:`court_across` only for a lot
    with an alley edge (``alley_at_rear`` / ``alley_at_side``); the paper
    lot, which has no lot, never passes one.
    """

    #: The alley's width in feet -- s4's gap in the taxlot fabric from this
    #: lot to the first private lot across the alley, the narrowest where
    #: the lot has two. ``None`` where nothing is on record, which counts as
    #: no width at all: the strict reading, the one s6s draws.
    width_ft: float | None = None
    #: The alley runs along the rear lot line, behind the court.
    at_rear: bool = True
    #: The alley runs along a side lot line, beside the court.
    at_side: bool = False
    #: The rear alley runs the WHOLE rear lot line (s4's cover, FOLLOWUPS
    #: 3(d)), so the row of stalls along it may back straight out into it
    #: wherever along the line the court stands. ``at_rear`` alone -- s4's
    #: three rays of five -- reaches the court (:func:`alley_fed`), and the
    #: court keeps its own aisle. False unless a caller says so: an alley
    #: stub may leave the court backing into the neighbour's yard.
    rear_whole: bool = False
    #: Where the rear alley runs only PART of the rear line: the longest
    #: stretch it covers with the envelope standing right behind it, in feet
    #: (:func:`flats.geom.alley.usable_run_ft`). Steph, 2026-09-28: *"we can
    #: use the portion the alley abuts for our travel lane only if the lane
    #: is actually long enough to accommodate"* -- a row of stalls no wider
    #: than this may back out into it (:meth:`rear_aisle_for`). ``None``
    #: where nothing measured it: no stretch, no aisle. Where it is named it
    #: governs a WHOLE line too: 0.0 is the bridge's word that this plan's
    #: court does not back onto the alley, whole or part, and keeps its own
    #: aisle (:func:`flats.ingest.quadfit._screen_on`; fg7 read W1).
    rear_run_ft: float | None = None
    #: This PLAN stands its building endwise to the rear alley -- on a corner
    #: lot, facing the side street -- so the alley lies at its flank and the
    #: stalls may stand in a column along it (:func:`side_column`), nose in
    #: and backing straight out, exactly as along a side alley (rel19-fix
    #: second read, 2026-12-16: 85 Portland corner lots). The bridge sets it
    #: for that try alone (:func:`flats.ingest.quadfit._screen_on`) and reads
    #: the column it draws against the stretch the alley covers.
    endwise: bool = False

    def rear_aisle_for(self, row_ft: float) -> bool:
        """Whether a row of stalls ``row_ft`` wide may back out into the rear
        alley: the alley runs the whole rear line, or the stretch it runs
        behind the envelope is at least as long as the row. Length alone:
        whether the court faces the alley at all is the plan's, not the
        lot's, and the bridge answers it with a run of 0.0 where it does
        not."""
        if not self.at_rear:
            return False
        if self.rear_run_ft is not None:
            return self.rear_run_ft >= row_ft
        return self.rear_whole


def alley_fed(rules: "ZoneResolution", alley: Alley | None) -> bool:
    """Whether this lot's parking is reached from its alley.

    Only where the code sends the driveway there
    (``parking_alley_access_required``), from an alley at the rear or at a
    side. The court spans the lot behind the building, so an alley along
    either line meets it: from the rear the stalls face it, from a side the
    court's own aisle runs out into it at its end. Neither needs a lane down
    the building's flank from the street -- which the code forbids besides.
    Steph, 2026-09-25: *"Alleys along side yards is important."* Until then
    a side alley was not read and the lot kept its street lane.
    """
    return (
        alley is not None
        and (alley.at_rear or alley.at_side)
        and rules.get("parking_alley_access_required") is True
    )


#: ``corner_access_street`` values that let a corner lot's driveway come in
#: from the side street: ``any`` names no street, ``side`` names that one.
#: ``lowest_class`` asks for the street of the lowest functional class, which
#: nothing measures; it is read as the side street. Steph, 2026-10-02: "when
#: there are multiple street, it's the side line, not the front. Cities
#: typically require the housing to face the busier street, so they want the
#: parking entrance on another side." Until then the lane stayed beside the
#: building, off the front street the code is likeliest to keep it off.
#: Where both streets' classes are measured and the named front is the
#: quieter one, the lowest-class street IS the front: the screen reads
#: ``front`` (:func:`flats.geom.street_class.measured_access`, Steph
#: 2026-10-05), which is not in this set.
SIDE_STREET_ACCESS = frozenset({"any", "side", "lowest_class"})
#: And the value read where the drive comes in off the named front
#: (:data:`flats.geom.street_class.FRONT_ACCESS`).
CORNER_FRONT_ACCESS = "front"


def front_lot_line_rule(rules: "ZoneResolution") -> str | None:
    """How this code names a corner lot's front (``front_lot_line_corner``).

    ``shortest``, ``owner``, ``entrance``, ``both``, ``depth`` or ``worse``
    (both streets tried, the worse kept; FOLLOWUPS 232); None where unread.
    :func:`flats.geom.corner.front_bearings` turns it into the streets a
    corner lot is screened as fronting.
    """
    got = rules.get("front_lot_line_corner")
    return got if isinstance(got, str) else None


def front_lot_line_through_rule(rules: "ZoneResolution") -> str | None:
    """How this code names a through lot's front (``front_lot_line_through``).

    ``both``, ``both_unless_no_access`` or ``owner``; None where unread.
    :func:`flats.geom.corner.through_plans` turns it into the readings of
    the far street line a through lot is screened under.
    """
    got = rules.get("front_lot_line_through")
    return got if isinstance(got, str) else None


def front_min_depth_ft(rules: "ZoneResolution", design: Design) -> float | None:
    """The minimum lot depth a corner lot's front is chosen to make, under
    ``front_lot_line_corner: depth`` (Gresham 3.0100; Steph 2026-10-20): the
    figure the screen's own ``min_lot_depth_ft`` check holds this design to
    (:func:`lot_standard`, on the design's plat path). None where the zone
    states none, and then every street is offered."""
    depth, _ = lot_standard(
        rules, "min_lot_depth_ft", per_unit=design.plat is Plat.unit_lots, lots=design.units
    )
    return depth


def side_street_fed(rules: "ZoneResolution", alley: Alley | None, corner: bool) -> bool:
    """Whether this corner lot's court is reached straight off the side street.

    The court spans the lot behind the building and its end meets the second
    street, as a side alley's does (:func:`alley_fed`): a curb cut there and
    a short drive across the street-side yard reach it, and no lane runs
    down the building's flank. Quadfit's s6s draws that plan
    (``townhome_rear_court_side_street``, 9522942d) on 14,778 corner lots.
    Only on a real corner (:func:`flats.geom.corner.is_corner`), only where
    the code lets the driveway use that street, and never where it sends the
    driveway to the alley instead -- the alley answer comes first.
    """
    return (
        corner
        and not alley_fed(rules, alley)
        and rules.get("corner_access_street") in SIDE_STREET_ACCESS
    )


def yards_kept_clear(rules: "ZoneResolution") -> bool:
    """Whether the code keeps required parking out of every required yard
    (``parking_required_yard_prohibited``, Cornelius 18.145.010 (B)).

    Only a stated True. Unread is the old bargain, the court sharing the
    rear yard -- the field is optional, and a code nobody has read for it is
    a code that has not been found to ban it.
    """
    return rules.get("parking_required_yard_prohibited") is True


def kept_rear_yard_ft(rear_ft: float, rules: "ZoneResolution") -> float:
    """The rear yard parking is kept out of, where :func:`yards_kept_clear`.

    The yard the code prints, not the wall's distance. Gresham Table 4.0131
    prints 15 ft in LDR-5 (4/4.0130.txt#L155) and 7.0420(G)(1)'s roof plane
    moves a 26 ft building to 20 (7/7.0420.txt#L132-L134); the plane limits the
    roof, and 7.0420(B)(5)(c) keeps parking out of "the rear yard setback"
    (7/7.0420.txt#L56), which stays 15 (FOLLOWUPS 150 round 5).
    """
    held = rules.values.get("setback_rear_ft")
    printed = getattr(held, "before_step_back", None)
    return rear_ft if printed is None else min(rear_ft, float(printed))


def lot_line_buffer_ft(rules: "ZoneResolution") -> float:
    """The strip the code keeps between parking and the lot lines that are
    not streets (``parking_lot_line_buffer_ft``); 0 where none is stated."""
    return _number(rules, "parking_lot_line_buffer_ft") or 0.0


def lot_line_buffer_doubt_ft(rules: "ZoneResolution") -> float:
    """A stricter, unresolved keep-off distance, or 0 where none is stated."""
    return _number(rules, "parking_lot_line_buffer_doubt_ft") or 0.0


def side_yard_mode(rules: "ZoneResolution") -> str:
    """The side-yard parking permission, with prohibitions taking precedence."""
    mode = rules.get("parking_side_yard_allowed")
    if mode not in ("lane", "lane_and_court"):
        return "none"
    if rules.get("parking_side_prohibited") is True or yards_kept_clear(rules):
        return "none"
    return mode


_SIDE_YARD_REACH = ("none", "lane", "lane_and_court")
#: The places somebody answered for where the code is silent.
SIDE_YARD_SILENT = Path(__file__).resolve().parents[1] / "config" / "side_yard_silent.yaml"


@functools.lru_cache(maxsize=1)
def side_yard_answers() -> dict[str, str]:
    """Layer id to the reach a ruling lets a silent code's side yard have
    (:data:`SIDE_YARD_SILENT`); a place not named keeps the silence."""
    import yaml

    out: dict[str, str] = {}
    for place, body in (yaml.safe_load(SIDE_YARD_SILENT.read_text("utf-8")).get("places") or {}).items():
        if set(body) - {"gaps_ft", "cite", "quote"} != {"reach", "ruling"} or body["reach"] not in _SIDE_YARD_REACH[1:]:
            raise ValueError(f"{SIDE_YARD_SILENT.name}: {place}: a reach (lane, lane_and_court) and its ruling")
        if "gaps_ft" in body:
            continue  # answered at a distance off the line: :func:`side_yard_gaps`
        out[str(place)] = str(body["reach"])
    return out


@functools.lru_cache(maxsize=1)
def side_yard_gaps() -> dict[str, tuple[tuple[float, ...], str]]:
    """Layer id to how far off the side line a ruling lets the drive stand in a
    silent code's side yard, the widest first, and that ruling's id
    (:data:`SIDE_YARD_SILENT`, ``gaps_ft``; FOLLOWUPS 351). The silence itself
    is not settled there: only a plan drawn that far off, with its parking out
    of the side yard, is (:mod:`flats.ingest.silent_drive`)."""
    import yaml

    out: dict[str, tuple[tuple[float, ...], str]] = {}
    for place, body in (yaml.safe_load(SIDE_YARD_SILENT.read_text("utf-8")).get("places") or {}).items():
        if "gaps_ft" not in body:
            continue
        gaps = tuple(sorted((float(g) for g in body["gaps_ft"]), reverse=True))
        if body["reach"] != "lane" or not gaps or gaps[-1] <= 0 or not body.get("quote"):
            raise ValueError(f"{SIDE_YARD_SILENT.name}: {place}: gaps_ft is the lane's alone, over 0, with its quote")
        out[str(place)] = (gaps, str(body["ruling"]))
    return out


def side_yard_stated_mode(rules: "ZoneResolution") -> str:
    """The allowed reach that needs no doubt: what the code states (absent
    means silence), or what a ruling answered for the place."""
    allowed = side_yard_mode(rules)
    if allowed == "none" or getattr(rules, "lane_gap_ft", None) is not None:
        return allowed  # nothing past the drive's own answered distance is let in
    stated = rules.get("parking_side_yard_stated")
    rank = _SIDE_YARD_REACH.index
    settled = max(
        stated if stated in _SIDE_YARD_REACH else "none",
        side_yard_answers().get(str(getattr(rules, "jurisdiction", "")), "none"),
        key=rank,
    )
    return min((allowed, settled), key=rank)


def _side_yard_clearance_ft(rules: "ZoneResolution", *, lane: bool = False) -> float:
    """The side setback available to parking after the lot-line strip; for
    the drive ``lane``, the whole setback where the strip names the parking
    spaces only (:func:`strip_reaches_lane`), and no further past the court's
    than :attr:`ZoneResolution.lane_past_court_ft` where that is set."""
    if lane and (past := getattr(rules, "lane_past_court_ft", None)) is not None:
        court = _side_yard_clearance_ft(rules) if side_yard_mode(rules) == "lane_and_court" else 0.0
        return min(court + past, _side_yard_clearance_ft(dataclasses.replace(rules, lane_past_court_ft=None), lane=True))
    side = _number(rules, "setback_side_ft")
    total = _number(rules, "setback_side_total_ft")
    if total is not None:
        side = max(side or 0.0, total / 2)
    if side is None:
        return 0.0
    kept = 0.0 if lane and not strip_reaches_lane(rules) else lot_line_buffer_ft(rules)
    if lane:
        kept = max(kept, getattr(rules, "lane_gap_ft", None) or 0.0)
    return max(0.0, side - kept)


def strip_reaches_lane(rules: "ZoneResolution") -> bool:
    """Whether the planted strip (:func:`lot_line_buffer_ft`) keeps the drive
    lane off the lot line as well as the court: True unless the code names
    the parking spaces only (``parking_lot_line_buffer_lane`` False,
    Gladstone 17.48.040(2)(e); rulings.yaml
    2026-12-05-planted-strip-designed-in-gladstone)."""
    return rules.get("parking_lot_line_buffer_lane") is not False


def side_yard_lane_overlap_ft(
    rules: "ZoneResolution", lane_ft: float, *, corner: bool = False
) -> float:
    """How much of the lane may overlap one side setback."""
    if corner or side_yard_mode(rules) == "none":
        return 0.0
    return min(max(0.0, lane_ft), _side_yard_clearance_ft(rules, lane=True))


def side_yard_court_overlap_ft(
    rules: "ZoneResolution",
    court_ft: float,
    *,
    lane_ft: float | None = None,
    corner: bool = False,
) -> float:
    """How much of the court may overlap the lane's side setback."""
    if corner or side_yard_mode(rules) != "lane_and_court" or lane_ft == 0:
        return 0.0
    return min(max(0.0, court_ft), _side_yard_clearance_ft(rules))


def beside_overlap_ft(design: Design, rules: "ZoneResolution", band_ft: float, *, corner: bool = False) -> float:
    """:func:`side_yard_court_overlap_ft` of a court beside the building. On a
    corner nothing says which flank a court takes, and one is the side street's
    yard, so it is let into neither -- but for the one asked for on the other
    flank (:attr:`flats.designs.model.Parking.corner_front`), whose drawing
    stands it nowhere else."""
    return side_yard_court_overlap_ft(rules, band_ft, corner=corner and not design.parking.corner_front)


def lane_inset_ft(rules: "ZoneResolution", lane_ft: float, *, corner: bool = False) -> float:
    """How far the lane's outer edge stands outside the near end of the court
    it feeds: what the code lets the lane into the side yard past what it lets
    the parking. 0 where it lets both in as far, or neither: a court flush with
    its lane.

    A code that lets the drive alone into the side yard (Hillsboro's townhouse
    lots, CDC 12.50.350.C.1), or that keeps the parking spaces and not the drive
    off the lot line (Beaverton EDM 210.21.N.4, Gladstone 17.48.040(2)(e),
    Estacada 16.76.010 (9)), draws such a court. The most it can be: a court
    wider than the building and its lane is drawn past the setback line less,
    or not at all."""
    if not lane_ft:
        return 0.0
    return max(
        0.0,
        side_yard_lane_overlap_ft(rules, lane_ft, corner=corner)
        - side_yard_court_overlap_ft(rules, math.inf, lane_ft=lane_ft, corner=corner),
    )


def rear_kept_clear_ft(
    rear_ft: float,
    rules: "ZoneResolution",
    *,
    court_width_ft: float | None = None,
    lot_width_ft: float | None = None,
    crossing_ft: float = 0.0,
) -> float:
    """The part of the required rear yard parking may not use, where the code
    caps the vehicle share of it (``parking_rear_yard_max_pct``, PCC
    33.120.220.B.2.a: "No more than 50 percent of the Eastern Pattern Area
    rear setback can be vehicle area"); 0 where none is stated.

    Where both widths are known, the court may overlap the setback strip by
    the lesser of its full depth and the area cap expressed as depth:
    ``share * lot_width / court_width * rear_ft``. Without both widths, use
    the whole-lot-width case, the conservative bound.

    ``crossing_ft`` is the width of the drive a court fed from the REAR
    alley runs across what is left of the strip to reach it
    (:func:`alley_drive_ft`): vehicle area too ("All the area on a site where
    vehicles may circulate or park", PCC 33.910.030), so it comes out of the
    same share.
    """
    share = _number(rules, "parking_rear_yard_max_pct")
    if share is None or rear_ft <= 0:
        return 0.0
    if court_width_ft is None or lot_width_ft is None:
        return rear_ft * max(0.0, 100.0 - float(share)) / 100.0
    if court_width_ft <= 0 or lot_width_ft <= 0:
        return 0.0
    overlap_depth = min(
        rear_ft,
        _open_share_ft(rear_ft, float(share), lot_width_ft, court_width_ft, crossing_ft),
    )
    return max(0.0, rear_ft - overlap_depth)


def _open_share_ft(
    rear_ft: float, share: float, lot_width_ft: float, court_width_ft: float, crossing_ft: float
) -> float:
    """How deep into the rear yard a court may stand before it and the
    drive crossing the rest of the yard take the vehicle share of it."""
    allowed = share / 100.0 * lot_width_ft - crossing_ft
    if court_width_ft <= crossing_ft:
        # As wide as its own way out: all of the yard or none of it.
        return rear_ft if allowed >= 0 else 0.0
    return max(0.0, rear_ft * allowed / (court_width_ft - crossing_ft))


def alley_drive_ft(
    design: Design, rules: "ZoneResolution", alley: Alley | None, court_from_code: Sequence[str]
) -> float:
    """The drive between a rear court with an aisle of its own and the rear
    alley that feeds it. 0 where the cars do not come in that way: a lane
    from the street, a side alley (the aisle runs out into it at its end),
    or a row backing straight out (:func:`backs_out_within_share`)."""
    if alley is None or not alley.at_rear or alley.at_side or not alley_fed(rules, alley):
        return 0.0
    if "parking_alley_backout_ft" in court_from_code:
        return 0.0
    return drive_width(rules, design.parking.lane_ft)


def backs_out_within_share(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None,
    rear_ft: float,
    lot_width_ft: float | None,
) -> bool:
    """Whether a row of stalls may back out into the rear alley without the
    cars' ground taking more of the rear yard than the code gives vehicles
    (``parking_rear_yard_max_pct``, PCC 33.120.220.B.2.a). True where no
    share is stated.

    The row stands closest to the alley in the best case, so what it must
    take of the yard is its width by one stall and the back-out room the
    alley leaves short, or by the whole yard where that is shallower.
    Wherever else it stands the cars back across the rest. A narrow lot on a
    narrow alley can be over the share with depth to spare (red-leftovers
    2026-12-16: 36 ft of stalls, 28 ft deep beside a 10 ft alley, is 1,008 sq
    ft of a 50 x 35 yard that gives 875)."""
    share = _number(rules, "parking_rear_yard_max_pct")
    shortfall = _backout_shortfall(rules, alley)
    if share is None or shortfall is None or rear_ft <= 0:
        return True
    stall = design.parking.stall_depth_ft
    if (stated := _number(rules, "parking_stall_depth_ft")) is not None:
        stall = max(stall, stated)
    width = _row_ft(design, rules, alley, None)
    wide = width if lot_width_ft is None else lot_width_ft
    return width * min(stall + shortfall, rear_ft) <= float(share) / 100.0 * rear_ft * wide + 1e-6


def behind_wall_ft(
    parked_ft: float,
    rear_ft: float,
    rules: "ZoneResolution",
    *,
    lot_line_buffer_override_ft: float | None = None,
    court_width_ft: float | None = None,
    lot_width_ft: float | None = None,
    crossing_ft: float = 0.0,
) -> float:
    """The ground a lot must give behind the building's rear wall.

    ``parked_ft`` is how far the parking reaches past the wall -- the rear
    court's whole depth (:func:`court_depth`, :func:`side_column`), or what
    a court beside the building runs past it (:meth:`Beside.overhang_ft`) --
    and ``rear_ft`` the required rear yard. The building must stand the yard
    off the line whatever parks behind it.

    Everywhere until 2026-10-01 the two SHARED the yard: a required rear
    yard is ground you may drive and park on in every Oregon code read for
    it, so the court sat in it and the lot gave the deeper of the two. Where
    the code keeps parking out of required yards (:func:`yards_kept_clear`)
    they STACK: the court stands in front of the yard, and the lot gives
    both. Steph, 2026-10-01, on Cornelius 18.145.010 (B): *"Yes, charge
    them."*

    The one place the yard is kept clear of parking. A code that asks a
    planted strip between parking and the lot line (Tigard's 5 ft in its
    lowest-density zones) is the same shape with its own width
    (:func:`lot_line_buffer_ft`), and raises the keep-off distance here; its
    lateral half -- a strip wider than the side setback -- is not this
    function's, because the side yards are already outside the envelope the
    court is searched in. Side-yard parking permissions change only the
    width searched; they do not let the court share the rear yard
    differently.

    The building still stands the whole of ``rear_ft``; what the court stays
    out of is the printed yard (:func:`kept_rear_yard_ft`).
    """
    keep = (
        kept_rear_yard_ft(rear_ft, rules)
        if yards_kept_clear(rules)
        else rear_kept_clear_ft(
            rear_ft,
            rules,
            court_width_ft=court_width_ft,
            lot_width_ft=lot_width_ft,
            crossing_ft=crossing_ft,
        )
    )
    keep = max(keep, lot_line_buffer_ft(rules), lot_line_buffer_override_ft or 0.0)
    return max(rear_ft, parked_ft + keep)


def _backout_shortfall(rules: "ZoneResolution", alley: Alley | None) -> float | None:
    """What the alley leaves short of the room a car needs to back out.

    ``None`` where the alley is not the aisle here: no alley, a code that
    does not send the driveway to it, one that states no back-out room
    (``parking_alley_backout_ft`` -- Portland by Steph's ruling, Gresham by
    Figure 9.0825A), or one that keeps parking out of required yards
    (:func:`yards_kept_clear`). Paved on the lot, between the stall and the
    alley line.
    """
    backout = _number(rules, "parking_alley_backout_ft")
    if backout is None or not alley_fed(rules, alley):
        return None
    if yards_kept_clear(rules):
        # A stall that backs out into the alley stands at the alley line, in
        # the yard along it, or backs across that yard to reach it: either
        # way parking in a required yard, which the code bans. The court
        # keeps its own aisle (conservative; no layer states both today).
        return None
    if lot_line_buffer_ft(rules) > 0:
        # Same shape with a planted strip along the alley line: the stall
        # cannot back across it.
        return None
    assert alley is not None
    return max(0.0, backout - (alley.width_ft or 0.0))


def side_column(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None,
    stalls: int | None = None,
) -> tuple[float, tuple[str, ...]] | None:
    """The court's depth when its stalls stand in a column along a side alley.

    THE ALLEY IS THE AISLE, from the side (Steph 2026-09-25). A row of stalls
    behind the building needs its own aisle; beside a side alley the stalls
    can instead stand nose-in to the building's side of the court, one behind
    another along the alley line, and back straight out into the alley --
    s6s's ``townhome_rear_court_alley_aisle`` turns its boxes the same way on
    a side alley. The column is the stalls' WIDTHS deep (four at 9 ft are
    36), plus the gap off the rear wall; across the lot it is one stall's
    depth plus the back-out room the alley leaves short.

    Returned only where that crossing fits inside the building's NARROWER
    side, so it stands inside the fit rectangle in either orientation
    without the rectangle being searched wider; a narrow alley whose
    shortfall pushes the column wider than that is not offered it -- the
    conservative side. A building stood endwise to a REAR alley
    (:attr:`Alley.endwise`) has its whole doors side for the crossing to run
    along, and is searched only that way round where the crossing needs it
    (:func:`endwise_turned_only`). ``None`` where the alley is not at a side,
    is not the aisle here, or the design has no court.

    ``stalls`` is the count to stand in the column; the charged floor
    (:func:`court_across`) when omitted.
    """
    frame = _column_frame(design, rules, alley)
    if frame is None:
        return None
    gap, _, used = frame
    # Not driven (:func:`court_across`): the stalls back straight out into
    # the alley, so the column is the stalls as drawn.
    across = court_across(design, rules, alley, turning=False)
    count = across.stalls if stalls is None else stalls
    if not count:
        return None
    return gap + count * across.stall_ft, tuple(used + list(across.from_code))


def side_column_across(
    design: Design, rules: "ZoneResolution", alley: Alley | None
) -> float | None:
    """How far across the lot a side alley's column of stalls stands
    (:func:`side_column`): one stall's depth plus the back-out room the alley
    leaves short, measured in from the alley's side of the plan. ``None``
    where :func:`side_column` offers no column. What the drawing stands the
    column in (FOLLOWUPS 5): the strip of the court along the alley, not the
    room's whole width."""
    frame = _column_frame(design, rules, alley)
    return None if frame is None else frame[1]


def _column_frame(
    design: Design, rules: "ZoneResolution", alley: Alley | None
) -> tuple[float, float, list[str]] | None:
    """:func:`side_column`'s standoff off the rear wall, its crossing (one
    stall's depth plus the back-out shortfall) and the fields read for them;
    ``None`` where the alley offers no column."""
    if (
        alley is None
        or not (alley.at_side or (alley.endwise and alley.at_rear))
        or not design.parking.court_depth_ft
        or design.parking.config not in _COURT_CONFIGS
    ):
        return None
    shortfall = _backout_shortfall(rules, alley)
    if shortfall is None:
        return None
    if alley.endwise and _number(rules, "parking_rear_yard_max_pct") is not None:
        # The column and its way out cross the rear yard, of which the code
        # caps the vehicle share (PCC 33.120.220.B.2.a); the plan is charged
        # behind the building, not there, so it is not offered.
        return None
    used = ["parking_alley_access_required", "parking_alley_backout_ft"]
    gap = design.parking.building_gap_ft
    stall = design.parking.stall_depth_ft
    if (stated := _number(rules, "parking_building_buffer_ft")) is not None:
        used.append("parking_building_buffer_ft")
        gap = max(gap, stated)
    if (stated := _number(rules, "parking_stall_depth_ft")) is not None:
        used.append("parking_stall_depth_ft")
        stall = max(stall, stated)
    crossing = stall + shortfall
    if crossing > (
        # Endwise, the crossing runs back along the building's doors side, and
        # where it is longer than the short side only that way round is
        # searched (:func:`endwise_turned_only`).
        design.footprint.width_ft if alley.endwise else _narrow_ft(design)
    ):
        return None
    return gap, crossing, used


def _narrow_ft(design: Design) -> float:
    """The building's shorter side."""
    return min(design.footprint.width_ft, design.footprint.depth_ft)


def endwise_turned_only(design: Design, rules: "ZoneResolution", alley: Alley | None) -> bool:
    """Whether an endwise plan's column (:func:`side_column`) stands inside
    the fit rectangle only with the building the way round it is drawn, doors
    side along the front: where a narrow alley's back-out makes the crossing
    (18 ft of stall and 10 of own ground on a 10 ft alley) longer than the
    building's short side."""
    if alley is None or not alley.endwise:
        return False
    frame = _column_frame(design, rules, alley)
    return frame is not None and frame[1] > _narrow_ft(design)


def endwise_yard_ft(rules: "ZoneResolution", alley: Alley | None) -> float | None:
    """The side yard an endwise plan's court may stand in (:attr:`Alley.
    endwise`), or None for any other plan. Behind a building turned endwise
    to the rear alley lies a SIDE lot line, not the rear one, so the strip
    the envelope lost there is the side setback, and the court shares it only
    where the code lets parking and its court into a side yard
    (``parking_side_yard_allowed`` ``lane_and_court``, Portland
    33.266.120.C.1.a(1)); 0 anywhere else."""
    if alley is None or not alley.endwise:
        return None
    if side_yard_mode(rules) != "lane_and_court":
        return 0.0
    return _side_yard_clearance_ft(rules)


def _row_ft(
    design: Design, rules: "ZoneResolution", alley: Alley | None, stalls: int | None
) -> float:
    """How long a stretch of alley the row of ``stalls`` backs out into:
    the stalls side by side at this zone's width, the charged floor where
    ``stalls`` is None. The court charges no end clearance across
    (:func:`court_across`), so none is added. A row the alley serves as the
    aisle backs straight out into it: the stalls as drawn, not driven."""
    across = court_across(design, rules, alley, turning=False)
    count = across.stalls if stalls is None else stalls
    return count * across.stall_ft


def court_depth(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    stalls: int | None = None,
    *,
    corner: bool = False,
    fix: Fix | None = None,
) -> tuple[float, tuple[str, ...]]:
    """How much depth this design's own parking needs behind the building.

    A rear court is a row of stalls plus the aisle that serves them, and until
    2026-09-08 nothing here charged a lot for either: ``min_depth_ft`` was the
    footprint plus its two setbacks, as though six cars parked nowhere. In most
    of Oregon that court is about 42 ft — deeper than the building itself — so
    leaving it out was the largest single overstatement of what a lot can hold.
    The strip between the rear wall and the first stall is charged too, since
    2026-09-17: the county drawing has always stood the court 5 ft off the
    building (``SiteplanSpec.building_parking_gap_ft``), and a court that
    starts at the wall is 5 ft shallower than any site plan we would draw.
    Fairview is the one city that states its own buffer, and its 4 ft does
    not raise the design's 5.

    **A missing aisle width is not a missing standard.** Portland, Milwaukie and
    Wilsonville each dimension a parking space for this building and state no
    aisle, every one of them on the record with the exclusion sentence quoted,
    and refusing to answer for them would be the wrong kind of caution: the pod
    still needs somewhere to turn round. So the design carries its own court
    geometry and a code that states more raises it. Where the code states
    nothing, the answer rests on the design's assumption and says so.

    The aisle read is the **two-way** figure, because ``townhome_rear_court``
    enters and leaves the court forward. A one-way court is a different site
    plan and would be a different typology, so the narrower number is never
    substituted for it.

    This is the court's *depth* only. What it asks across the lot — the row
    of stalls side by side, and the lane down the building's flank that
    reaches them — is :func:`court_across`, and the two are charged on the two
    axes they occupy.

    Returns ``(depth, from_code)``, where ``from_code`` names the standards the
    zone actually supplied. An empty tuple against a non-zero depth means the
    number is the design's assumption and nothing in the code raised it.

    ``stalls`` is the row the alley has to be long enough for, where the
    alley runs only part of the rear line (:meth:`Alley.rear_aisle_for`);
    the charged floor (:func:`court_across`) when omitted.

    The aisle is deepened by the court's room to turn where that is the fix
    (:attr:`Across.fix`): ``fix`` as the fit took it, or, omitted, the one
    :func:`court_across` takes for this lot (``corner`` as there). Not where
    the alley is the aisle: a car backs straight out into the alley.
    """
    court = design.parking.court_depth_ft
    if not court or design.parking.config not in _COURT_CONFIGS:
        return 0.0, ()
    used: list[str] = []
    gap = design.parking.building_gap_ft
    stall = design.parking.stall_depth_ft
    aisle = design.parking.aisle_ft
    if (stated := _number(rules, "parking_building_buffer_ft")) is not None:
        used.append("parking_building_buffer_ft")
        gap = max(gap, stated)
    if (stated := _number(rules, "parking_stall_depth_ft")) is not None:
        used.append("parking_stall_depth_ft")
        stall = max(stall, stated)
    if (stated := _number(rules, "parking_aisle_two_way_ft")) is not None:
        # The city's aisle governs, narrower than the design's assumed
        # floor or wider (Steph 2026-09-29: a stated number governs); the
        # design's figure stands in only where the code states none.
        used.append("parking_aisle_two_way_ft")
        aisle = stated
    if fix is None:
        fix = court_across(design, rules, alley, corner=corner).fix
    if design.parking.rows == 2:
        # TWO FACING ROWS (:mod:`flats.score.two_rows`): the near row's
        # stall stands between the standoff and the aisle too. Never the
        # alley as the aisle: the two rows face each other across their own.
        return gap + 2 * stall + aisle + fix.aisle_ft, tuple(used)
    # THE ALLEY AS THE AISLE (FOLLOWUPS 4(b)). On a lot the code sends to its
    # rear alley, where the code also lets the alley serve as the aisle
    # (``parking_alley_backout_ft``), the row of stalls along the alley backs
    # straight out into it: the court is the stall plus whatever the alley's
    # measured width leaves short of the room a car needs, paved on the lot.
    # Taken only where it is shallower, as s6s takes it only where it buys a
    # stall -- a lot deep enough for the court's own aisle keeps it.
    # Only where the alley runs the WHOLE rear line (``Alley.rear_whole``,
    # FOLLOWUPS 3(d)), or a stretch of it with the envelope behind that is
    # at least as long as the row of stalls (Steph's ruling 2026-09-28,
    # :meth:`Alley.rear_aisle_for`): a stub shorter than the row would back
    # the end stalls out into the neighbour's yard. The alley at a side is
    # not this: its column is :func:`side_column`, charged on its own fit.
    shortfall = (
        _backout_shortfall(rules, alley)
        if alley is not None and alley.rear_aisle_for(_row_ft(design, rules, alley, stalls))
        else None
    )
    if shortfall is not None:
        if gap + stall + shortfall < gap + stall + aisle:
            used += ["parking_alley_access_required", "parking_alley_backout_ft"]
            return gap + stall + shortfall, tuple(used)
    return gap + stall + aisle + fix.aisle_ft, tuple(used)


def drive_width(rules: "ZoneResolution", base: float, used: list[str] | None = None) -> float:
    """Width of the drive from the street to the rear court, from a ``base``.

    Where a ruling lets ONE lane serve the court, cars taking turns
    (``driveway_one_lane_ft``), that width governs outright, narrower than
    the design's lane or not, and the two-way minimum is not read: a
    one-lane drive is not a two-way one. Tigard TMU is the case --
    18.660.070.G.2 holds rowhouse driveways to "10 feet or less in width",
    and Steph ruled 2026-10-01 that a 10 ft one-lane drive works; the pod's
    own 12 ft lane would breach the cap. Otherwise ``base`` (the design's
    lane), raised by the code's two-way minimum where it states one. What
    was read is appended to ``used``.
    """
    if (one := _number(rules, "driveway_one_lane_ft")) is not None:
        if used is not None:
            used.append("driveway_one_lane_ft")
        return one
    if (stated := _number(rules, "driveway_min_width_two_way_ft")) is not None:
        if used is not None:
            used.append("driveway_min_width_two_way_ft")
        return max(base, stated)
    return base


def narrow_lane_rules(design: Design, rules: "ZoneResolution") -> "ZoneResolution | None":
    """``rules`` with the drive drawn at the narrowest lane a ruling lets
    the pod use (``driveway_lane_narrow_ft``), held as the one lane that
    governs (``driveway_one_lane_ft``, :func:`drive_width`); None where no
    narrower lane is open to this design here.

    Steph 2026-11-10 (rulings.yaml ``2026-11-10-portland-driveway-9ft``,
    "9ft in Portland"): the lane may be as narrow as Portland's printed
    minimum, 33.266.120.D.2's 9 ft, wherever the code allows it for this
    building. The car decides how narrow is drivable: at the stated width,
    or failing that the narrowest whole foot above it short of the pod's own
    lane, from which the turning ledger (:mod:`flats.score.turns`) finds
    some fix that lets a car use every stall. A width the ledger never
    searched is taken as it stands -- the court is then undriven and the lot
    cannot be green on it. None where every width short of the pod's lane
    leaves the court unusable, on the unit-lot form (a parking tract goes to
    33.266.130, which prints no driveway width), and where a one-lane ruling
    already sets the lane."""
    for trial in narrow_lane_rungs(design, rules):
        shape = court_shape(design, trial)
        found = None if shape is None else fixes(shape)
        if shape is None or isinstance(found, Unsearched) or found:
            return trial
    return None


def narrow_lane_rungs(design: Design, rules: "ZoneResolution") -> list["ZoneResolution"]:
    """Every reading :func:`narrow_lane_rules` may try, narrowest first: the
    drive at ``driveway_lane_narrow_ft`` and at each whole foot above it
    short of the pod's own lane. Empty where no narrower lane is open --
    the unit-lot form, a one-lane ruling, no narrow drive stated. The
    turning ledger holds the court of every one (``flats.score.turns.
    corpus_shapes``)."""
    if design.plat is Plat.unit_lots or "unit_lots" in rules.conditions:
        return []
    if _number(rules, "driveway_one_lane_ft") is not None:
        return []
    narrow = _number(rules, "driveway_lane_narrow_ft")
    held = rules.values.get("driveway_lane_narrow_ft")
    if narrow is None or held is None:
        return []
    wide = drive_width(rules, design.parking.lane_width_ft)
    out: list[ZoneResolution] = []
    width = narrow
    while width < wide:
        out.append(
            dataclasses.replace(
                rules,
                values={
                    **rules.values,
                    "driveway_one_lane_ft": dataclasses.replace(
                        held, name="driveway_one_lane_ft", value=width
                    ),
                },
            )
        )
        width += 1.0
    return out


@dataclass(frozen=True, slots=True)
class Across:
    """What a rear court asks of the lot's width, and where the figures came from."""

    #: Stalls the court is charged at: the design's floor, raised to the
    #: zone's legal minimum, cut to its cap.
    stalls: int = 0
    #: Those stalls side by side at the zone's stated width or the design's.
    width_ft: float = 0.0
    #: The two-way lane beside the building from the street to the court --
    #: or the one lane a ruling lets serve it (:func:`drive_width`).
    lane_ft: float = 0.0
    #: One stall's width in this zone -- what one more seat costs across.
    stall_ft: float = 0.0
    #: Planted islands at the row's ends (``parking_row_end_island_ft``),
    #: already inside ``width_ft``; a court beside the building adds them to
    #: its length.
    island_ends_ft: float = 0.0
    #: The most stalls this zone lets the design draw: its preferred count,
    #: cut to the cap. Where the seat count reported beside the colour
    #: stops; never what a lot is charged for.
    most: int = 0
    #: Standards the zone actually supplied. Empty against non-zero figures
    #: means the numbers are the design's own.
    from_code: tuple[str, ...] = ()
    #: What the court is given so a car can use every stall
    #: (:class:`flats.score.turns.Fix`): the aisle deeper, each stall wider
    #: or the aisle run past the row's far end -- the last two already inside
    #: ``width_ft`` and ``stall_ft``, the first charged as depth by
    #: :func:`court_depth`. :data:`~flats.score.turns.AS_DRAWN` where nothing
    #: is needed or the court is not reached by a lane.
    fix: Fix = AS_DRAWN
    #: Every fix that works, least paving first: the ones the fit may try
    #: (:func:`flats.score.screen.fit_for`). Empty where the court needs none.
    fixes: tuple[Fix, ...] = ()
    #: The lane-fed court as the car sees it; None where there is no lane.
    #: A :class:`flats.score.two_rows.TwoShape` where it stands in two rows.
    turn_shape: "Shape | _two_rows.TwoShape | None" = None
    #: False where no fix lets a car use every stall: the court is drawn but
    #: cannot be used. None where the ledger does not hold the shape
    #: (:data:`flats.score.turns.UNSEARCHED`): the car was not asked, so
    #: nothing is charged and nothing is passed.
    turns: bool | None = True
    #: Rows of stalls: two where the court is TWO FACING ROWS on one aisle
    #: (:mod:`flats.score.two_rows`, the screen's last try), else one.
    rows: int = 1
    #: Of ``stalls``, how many stand in the near row (two rows only).
    near: int = 0

    @property
    def dead_end_ft(self) -> float:
        """How far the aisle runs past the row's far end, inside ``width_ft``."""
        return self.fix.dead_end_ft

    def width_for(self, stalls: int) -> float:
        """How wide a court of ``stalls`` stands across, this court's stall
        width, rows and fix: the row side by side, or two facing rows split
        the narrowest way (:func:`flats.score.two_rows.split`). Planted row
        ends are not counted (the seat count never charged them)."""
        if self.rows == 2:
            far, near = _two_rows.split(stalls, self.stall_ft, self.lane_ft)
            return _two_rows.width(far, near, self.stall_ft, self.lane_ft) + self.dead_end_ft
        return stalls * self.stall_ft


def two_rows_narrower(
    design: Design, rules: "ZoneResolution", alley: Alley | None = None, *, corner: bool = False
) -> bool:
    """Whether TWO FACING ROWS (:mod:`flats.score.two_rows`) would stand
    narrower across the lot than this design's one row here, and the one row
    is wider than the building's narrow end and its lane -- the only lots
    the last try could open. Only a lane-fed court of one row, as drawn
    (before any room to turn): an alley's court, one fed at its end, a court
    of no stalls, or a design already two-row, never."""
    if design.parking.rows != 1:
        return False
    one = court_across(design, rules, alley, corner=corner, turning=False)
    if not one.stalls or not one.lane_ft or one.turn_shape is None:
        return False
    far, near = _two_rows.split(one.stalls, one.stall_ft, one.lane_ft)
    if not near:
        return False
    row = one.stalls * one.stall_ft
    end = min(design.footprint.width_ft, design.footprint.depth_ft)
    return _two_rows.width(far, near, one.stall_ft, one.lane_ft) < row and row > end + one.lane_ft


def court_shape(design: Design, rules: "ZoneResolution") -> "Shape | None":
    """The lane-fed court this design draws in this zone, as the car sees it
    (:class:`flats.score.turns.Shape`); None where it draws none."""
    return court_across(design, rules, turning=False).turn_shape


#: The courts :func:`court_across` answered for the lot being screened, by the
#: very design and rules asked of (each held, so its id stays its own); None
#: outside :func:`asked_once`.
_COURTS: contextvars.ContextVar[dict[tuple, tuple] | None] = contextvars.ContextVar("courts_asked", default=None)


@contextlib.contextmanager
def asked_once() -> Iterator[None]:
    """One lot's screen, which asks :func:`court_across` the same thing some
    hundred times over: it is worked out once. Nothing screened changes a
    design or a zone's rules once made."""
    token = _COURTS.set({})
    try:
        yield
    finally:
        _COURTS.reset(token)


def court_across(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    turning: bool = True,
    fix: Fix | None = None,
) -> Across:
    """:func:`_court_across`, once for the same question inside :func:`asked_once`."""
    held = _COURTS.get()
    if held is None:
        return _court_across(design, rules, alley, corner=corner, turning=turning, fix=fix)
    key = (id(design), id(rules), alley, corner, turning, fix)
    got = held.get(key)
    if got is None:
        got = held[key] = (
            _court_across(design, rules, alley, corner=corner, turning=turning, fix=fix), design, rules
        )
        if len(held) > COURTS_KEPT:
            del held[next(iter(held))]
    return got[0]


#: Courts one lot keeps (:func:`asked_once`).
COURTS_KEPT = 4096


def _court_across(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    turning: bool = True,
    fix: Fix | None = None,
) -> Across:
    """How much width this design's own parking needs, and where.

    A rear court is one row of stalls side by side behind the building, and a
    lane down one flank of the building to reach it. Until 2026-09-17 the
    paper lot charged the court's depth and not its width, and said so in its
    own docstring: six stalls at 9 ft are 54 ft across, wider than the 36 ft
    end of the pod in front of them, so every zone where the pod fit end-on
    was reading about 18 ft narrower than the county pipeline draws it.
    quadfit's s6s has always placed the stalls by width inside the envelope,
    so no county verdict rested on the gap; this is the paper answer catching
    up with the drawing.

    **How many stalls.** The design's floor (``stalls_required`` -- one per
    home, the least the pod is built with), raised to the zone's legal
    minimum where it states one, then cut to the zone's cap where it states
    one — a court the code will not permit is not a court the lot has to be
    wide enough for. Fractions round up: half a car still needs a whole cell.
    A cap below the legal minimum would be a code at war with itself and is
    not resolved here. Until 2026-09-18 the count charged was the design's
    1.5-per-home *target* -- six stalls, a 54 ft row wider than the pod's
    36 ft end -- and 4,977 of the county map's 20,125 greens seated four or
    five and could never have been green here whatever the drawing did.
    Steph's ruling that day, *"same as the county map. 4 is enough to
    sell"*, made the floor the charge and the rest a report: ``most`` is the
    preferred count cut to the same cap, and the screen counts how many of
    them the lot seats and says so beside the colour
    (:attr:`flats.score.screen.Screening.stalls_seated`).

    **How wide each.** The zone's stated stall width where it gives one;
    otherwise the design's. A narrower stated width draws a narrower cell,
    and a wider one draws a wider cell.

    A code that plants islands inside the court
    (``parking_island_sqft_per_space``) widens each cell by its share of
    them, spread one stall deep.

    **The lane.** The design's 12 ft, raised by the zone's two-way driveway
    minimum where it states one (Happy Valley 20, Tualatin 22, West Linn 24).
    The two-way figure, as with the aisle: the court is entered and left
    forward. The lane runs beside the building, so it is charged with the
    building's width, not with the court's — the court is behind both.

    On a corner lot whose code lets the driveway use the side street
    (:func:`side_street_fed`) there is no lane beside the building either:
    the court is reached from the street along its end.

    What this does not read, and why: ``parking_maneuvering_max_width_ft``,
    the 10 or 12 ft six cities state for townhouse lots. Until 2026-09-17 this
    docstring called it a ceiling on the lane and said a ceiling below the
    lane was a site plan nobody could draw. It is not a ceiling on this lane.
    In every one of the six codes the sentence is one of the conditions a
    townhouse project must meet **to be allowed a garage on the front facade,
    parking in the front yard or a driveway in front of a townhouse**
    (Milwaukie 19.505.5.F.1, Gresham 7.0431(B)(3)(a), Fairview 19.30.050(D)(1),
    Wilsonville 4.113(.14)E.5.b, Oregon City 17.16.040.A, Clackamas
    845.03(E)(1) -- the state model code's shape). A project that parks in a
    rear court off one consolidated side driveway is on the other branch
    (F.2 / (b) / (D)(2) / c. / B / (E)(2)), which asks exactly that of it and
    states no width. The cap never reaches this design, and reading it as one
    would have refused Milwaukie's townhouse plat for a plan its code
    describes. Declared in ``excluded``, bound to the catalog by
    ``test_the_townhouse_lane_ceiling_is_a_condition_of_a_branch_the_pod_does_not_take``.

    **Room to turn** (FOLLOWUPS 36(2), Steph 2026-10-02). A row reached by a
    lane ends blind at its far side, and the stalls' table widths were drawn
    for a long aisle. Where a car cannot use every stall within a
    three-point turn, the court is given the least room that lets it
    (:mod:`flats.score.turns`): a deeper aisle, wider stalls, or the aisle
    run on past the row's far end -- the dead end, Steph's last resort
    (2026-10-03). ``fix`` is the one the fit took for this lot
    (:attr:`flats.fit.rectangle.Fit.court_fix`); omitted, the least paving
    of those that work. ``turning=False`` skips the question -- for the
    ledger that answers it.

    A court fed at its END -- straight off the side street, or out into a
    side alley -- ends blind at its far side just the same, so it is asked
    too (the side-court-turn lane, 2026-11-30): until then only a lane's
    court was driven, and an end-on court exactly the row's width read
    GREEN with nobody having asked whether a car could leave its far stall.
    A rear alley the code sends the driveway to is not asked.
    """
    if not design.parking.court_depth_ft or design.parking.config not in _COURT_CONFIGS:
        return Across()
    used: list[str] = []
    units = design.units
    stalls = math.ceil(round(design.stalls_required, 6))
    most = math.ceil(round(design.stalls_preferred, 6))
    if (floor := _number(rules, "parking_min_per_unit")) is not None:
        used.append("parking_min_per_unit")
        stalls = max(stalls, math.ceil(round(floor * units, 6)))
    if (cap := _number(rules, "parking_max_per_unit")) is not None:
        used.append("parking_max_per_unit")
        stalls = min(stalls, math.floor(round(cap * units, 6)))
        most = min(most, math.floor(round(cap * units, 6)))
    most = max(most, stalls)
    bare = design.parking.stall_width_ft
    if (stated := _number(rules, "parking_stall_width_ft")) is not None:
        used.append("parking_stall_width_ft")
        bare = stated
    stall = bare
    if (island := _number(rules, "parking_island_sqft_per_space")) is not None and island > 0:
        # Planted islands inside the court, so much ground per stall
        # (Tualatin 73C.210(4), 25 sq ft at the aisle ends): charged as width
        # along the row, each stall's share standing one stall deep.
        used.append("parking_island_sqft_per_space")
        deep = design.parking.stall_depth_ft
        if (stated := _number(rules, "parking_stall_depth_ft")) is not None:
            deep = max(deep, stated)
        stall += island / deep
    lane = design.parking.lane_width_ft
    # Fed at its END (the side-court-turn lane, 2026-11-30): a court with no
    # lane whose aisle runs out across a side yard -- off the side street,
    # or into a side alley -- is driven by the car too. Only a rear alley
    # the code sends the driveway to is not: the row backs into it or the
    # court meets it along the row (FOLLOWUPS 3), neither a dead-end aisle.
    end_fed = False
    if alley_fed(rules, alley):
        # The court is reached from the alley behind it or beside it, and the
        # code forbids the street lane besides (Portland 33.266.120.C.3,
        # Gresham 7.0420(B)(1), Wilsonville, West Linn): no lane beside the
        # building.
        used.append("parking_alley_access_required")
        lane = 0.0
        end_fed = alley is not None and not alley.at_rear
    elif side_street_fed(rules, alley, corner):
        used.append("corner_access_street")
        lane = 0.0
        end_fed = True
    else:
        lane = drive_width(rules, lane, used)
    shape: Shape | _two_rows.TwoShape | None = None
    chosen: Fix = AS_DRAWN
    offered: tuple[Fix, ...] = ()
    turns: bool | None = True
    two = design.parking.rows == 2
    far, near = (stalls, 0)
    if two and not lane:
        # TWO FACING ROWS are fed only by a lane down the building's flank
        # (:mod:`flats.score.two_rows`): an alley's court or one fed at its
        # end is not drawn two-row, and is charged as one no car can use
        # -- the last try never keeps it.
        turns = False
    elif two and stalls > 0:
        far, near = _two_rows.split(stalls, stall, lane)
    if (lane or end_fed) and stalls > 0 and not (two and not lane):
        deep = design.parking.stall_depth_ft
        if (stated := _number(rules, "parking_stall_depth_ft")) is not None:
            deep = max(deep, stated)
        aisle = design.parking.aisle_ft
        if (stated := _number(rules, "parking_aisle_two_way_ft")) is not None:
            aisle = stated
        gap = design.parking.building_gap_ft
        if (stated := _number(rules, "parking_building_buffer_ft")) is not None:
            gap = max(gap, stated)
        # The car drives the lane less any walkway beside it, and turns only
        # in the drawn stalls: planted islands are not ground it may use.
        # Fed at its end, the standoff is no ground the car uses (no lane
        # crosses it): the shape is held at gap 0, lane 0
        # (:attr:`flats.fit.turning.Court.end_fed`).
        # A lane let further into the side yard than the parking stands outside
        # the row's near end (FOLLOWUPS 351, 563): the car is asked that court.
        # Whole feet, up (:func:`flats.score.turns.insets`).
        beside = lane + (_number(rules, "driveway_walkway_ft") or 0.0) if lane else 0.0
        inset = float(math.ceil(lane_inset_ft(rules, beside, corner=corner) - 1e-6))
        if getattr(rules, "turn_as_level", False):
            inset = 0.0  # read as if level, for a plan never GREEN (FOLLOWUPS 575)
        shape = Shape(stalls, bare, deep, aisle, lane, gap if lane else 0.0, inset)
        if two:
            shape = _two_rows.TwoShape(far, near, bare, deep, aisle, lane, gap)
        if turning:
            # Two rows beside a lane outside them were never asked of the car.
            found = fixes(shape) if not two else UNSEARCHED if inset else _two_rows.fixes(shape)
            if isinstance(found, Unsearched):
                turns = None
            elif not found:
                turns = False
            else:
                offered = tuple(f for f in found if f != AS_DRAWN)
                tried = design.stairs.fixes_tried if design.stairs is not None else ()
                if offered and tried:
                    # FOLLOWUPS 225: a stair-room pass that took these and
                    # still left the steps no room asks for the next fix, in
                    # the ledger's order. None left: no fix the car was seen
                    # to use remains, so the court cannot be used.
                    offered = tuple(f for f in offered if tuple(f) not in set(map(tuple, tried)))
                    turns = bool(offered)
                if offered:
                    chosen = fix if fix is not None and fix in offered else offered[0]
    ends_ft = 0.0
    if stalls > 0 and (island_end := _number(rules, "parking_row_end_island_ft")) is not None and island_end > 0:
        # Planted islands at each end of the row and one per 10 contiguous
        # spaces past the first ten (Beaverton 70.20.05.8.A S10, 6 ft wide):
        # charged as length along the row, so the court is that much longer.
        used.append("parking_row_end_island_ft")
        ends_ft = island_end * (2 + (stalls - 1) // 10)
    if lane and (walk := _number(rules, "driveway_walkway_ft")) is not None:
        # Durham 3.7.1.6: the access way carries "a pedestrian access on one
        # side at least an additional 5 feet wide", so the lane down the
        # building's flank is that much wider than the drive in it.
        used.append("driveway_walkway_ft")
        lane += walk
    stall += chosen.stall_ft
    row = stalls * stall
    if two and near:
        # The near row stands beside the lane: the lane as charged (its
        # walkway too) is part of the court's width.
        row = _two_rows.width(far, near, stall, lane)
    return Across(
        stalls=stalls,
        width_ft=row + chosen.dead_end_ft + ends_ft,
        lane_ft=lane,
        stall_ft=stall,
        island_ends_ft=ends_ft,
        most=most,
        from_code=tuple(used),
        fix=chosen,
        fixes=offered,
        turn_shape=shape,
        turns=turns,
        rows=2 if two else 1,
        near=near,
    )


@dataclass(frozen=True, slots=True)
class Beside:
    """A court BESIDE the building: what it asks of the lot, and why.

    One row of stalls at 90 degrees to the side lot line, each stall's width
    running along the lot, and the two-way aisle between them and the
    building's side wall, a gap off that wall. The aisle is also the way in:
    it runs straight back from the street along the wall, so there is no
    lane beside it (:func:`side_court`).
    """

    #: Across the lot beside the building: the gap off the side wall, the
    #: aisle and one stall's depth.
    band_ft: float = 0.0
    #: Along the lot: from the building's front line to the court's far
    #: end -- the stalls side by side at this zone's width, behind whatever
    #: a parking setback from the street asks past the building's.
    length_ft: float = 0.0
    #: The stalls it holds.
    stalls: int = 0
    #: The court may not run past the building's rear wall: a code that
    #: bans parking between the building and a street, where the far end
    #: of a through lot is a street nothing here can see.
    within_building: bool = False
    #: The two-way aisle, which is also the drive in from the street.
    aisle_ft: float = 0.0
    #: What the drive is paved across the front yard at.
    drive_ft: float = 0.0
    #: Stalls, each one cell of the row: depth by width.
    stall_depth_ft: float = 0.0
    stall_ft: float = 0.0
    #: The clear strip the band opens with, between the side wall and the aisle.
    gap_ft: float = 0.0
    #: What of that strip is the walk the code asks beside the drive
    #: (``driveway_walkway_ft``): nothing else may stand on it.
    walk_ft: float = 0.0
    #: Standards the zone actually supplied.
    from_code: tuple[str, ...] = ()
    #: The room to turn this court was given, in its sizes above, and every one
    #: that serves it, as :attr:`Across.fix` and :attr:`Across.fixes`.
    fix: Fix = AS_DRAWN
    fixes: tuple[Fix, ...] = ()
    #: The court as the car was asked it, and whether it can use every stall:
    #: False where no room serves, None where the car was never asked.
    turn_shape: Shape | None = None
    turns: bool | None = True
    #: Aisle run on past the row at the street end, for a drive narrower than
    #: the aisle to widen over where the front yard is too short for it.
    mouth_ft: float = 0.0
    #: One of the car parks of :mod:`flats.fit.drive_court`, whose shape this
    #: is; None for the row above.
    drive_court: DriveCourt | None = None

    @property
    def steps_ft(self) -> float:
        """How far off the side wall a door's steps may stand clear of the
        aisle and of the code's walk (FOLLOWUPS 333)."""
        return max(0.0, self.gap_ft - self.walk_ft)

    def overhang_ft(self, deep_ft: float) -> float:
        """How far past the building's rear wall the court runs, for a
        building ``deep_ft`` deep; ``inf`` where it may not run past it."""
        if self.drive_court is not None and deep_ft < self.drive_court.deep_ft - 1e-6:
            return math.inf  # laid out along the building's long side only
        past = max(0.0, self.length_ft - deep_ft)
        if past > 1e-9 and self.within_building:
            return math.inf
        return past


def _settled_false(rules: "ZoneResolution", name: str) -> bool:
    """A yes/no standard the zone answers NO to: waived, or stated False.
    Unread is not no."""
    return name in rules.exempted or rules.get(name) is False


def side_court(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    frontage_ft: float | None = None,
    stalls: int | None = None,
    fix: Fix | None = None,
) -> Beside | None:
    """The court BESIDE the building given ``fix`` (the room to turn the fit
    took, :attr:`flats.fit.rectangle.Fit.court_fix`), else the first of
    :func:`side_courts`; None where the code lets none stand there."""
    held = _COURTS.get()
    key = ("beside", id(design), id(rules), alley, corner, frontage_ft, stalls)
    if held is None or key not in held:
        got = side_courts(design, rules, alley, corner=corner, frontage_ft=frontage_ft, stalls=stalls)
        if held is not None:
            held[key] = (got, design, rules)
            if len(held) > COURTS_KEPT:
                del held[next(iter(held))]
    else:
        got = held[key][0]
    return next((court for court in got if court.fix == fix), got[0] if got else None)


def side_courts(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    frontage_ft: float | None = None,
    stalls: int | None = None,
) -> tuple[Beside, ...]:
    """The court BESIDE the building, where the code lets one stand there:
    once for each room to turn that serves it, in the order they are tried.

    FOLLOWUPS 4(a), the court's shape. :func:`court_depth` and
    :func:`court_across` charge one arrangement: a row of stalls ACROSS the
    lot behind the building, reached by a lane down the building's flank.
    Quadfit's s6s also draws ``townhome_side_court`` (2026-09-19): the stalls
    in a row ALONG the lot -- each at 90 degrees to the side lot line, their
    widths end to end from the building's front line back -- and the
    two-way aisle between them and the building's side wall, entered
    straight off the street. On a wide, shallow lot it is the plan that
    fits where the court behind does not: 375 of the 714 lots quadfit
    calls green and this screen yellow on the fit alone (the September
    tree, run of 2026-09-28) are drawn that way there.

    What it asks, per the zone, with the same ``max()`` rule as the court
    behind (a city asking less does not shrink the design): across, the gap
    off the side wall (``parking_building_buffer_ft``), the two-way aisle
    (``parking_aisle_two_way_ft``, never narrower than the drive it also is,
    ``driveway_min_width_two_way_ft``) and one stall's depth; along, the
    charged stalls at the zone's width (:func:`court_across`), standing
    back from the building's front line by whatever
    ``parking_street_setback_ft`` asks past ``setback_front_ft``. It may run
    past the building's rear wall (:meth:`Beside.overhang_ft`), and the
    screen charges that as depth.

    Offered ONLY where the words leave the side of the building open to a
    court, never assumed (``None`` otherwise):

    * ``parking_side_prohibited`` settled no -- the townhouse model-code
      sentence "no off-street parking ... in the front yard or side yard"
      that Gresham, Oregon City, Fairview, Troutdale, Wilsonville and
      Milwaukie hang on the unit-lot branch; unread is not no;
    * on a corner lot, ``parking_front_prohibited`` settled no too: the fit
      does not say which side the court stands on, and on a corner one side
      faces the side street, the ground Portland 33.266.120.C.1.a and
      Milwaukie 19.505.3.D.4.a keep parking off. Where that ban holds on an
      interior lot the court stops at the rear wall
      (:attr:`Beside.within_building`) -- a through lot's far end is a
      street the fit cannot see either. Which flank the court takes is the
      drawing's: it stands the court on the flank clear of the yards
      :func:`flats.ingest.quadfit.court_yard_lines` names (a side street
      the code makes a front, or any street where the ban holds), and a
      plan whose court still stands in one is held out of GREEN (Steph
      2026-11-08, no front-yard parking; COURT_FRONT_YARD);
    * not on a corner lot whose code sends the driveway to the side street
      (``corner_access_street: side``): the aisle is entered off the front;
    * not where the code sends the driveway to the alley
      (:func:`alley_fed`): the aisle would have to reach it;
    * within ``parking_area_max_width_ft`` and ``parking_area_max_frontage_pct``
      of ``frontage_ft`` where the zone states either: the court's aisle and
      stall face the street at the building line, and those caps measure the
      parking and manoeuvring area along the street. A share with no
      frontage measured is not offered.

    ``stalls`` is the count to stand in the row; the charged floor
    (:func:`court_across`) when omitted. More than the floor is a count
    reported beside the colour: the car is not asked about it, and the row
    takes the room the floor's does.

    **Room to turn** (FOLLOWUPS 573). The aisle runs in from the street and
    ends blind at the row's far end, so it is a court fed at its end like the
    side street's (:mod:`flats.score.turns`) and is given room the same ways:
    a wider aisle across the lot, wider stalls or the aisle run on along it.
    Until 2026-12-28 nobody asked, and 2,268 Portland GREENs stood four cars
    on a 20 ft aisle exactly their row's length. The least paving first, but
    of two that serve, one the drive was found to turn in to
    (:mod:`flats.score.drive_mouth`) before one it was not. Where that drive
    widens over more than the front yard is deep, the aisle is run on at the
    street end by the rest (:attr:`Beside.mouth_ft`). Where no room serves, or
    the car was never asked, the one court returned says so
    (:attr:`Beside.turns`) and no plan on it is GREEN.
    """
    parking = design.parking
    if not parking.court_depth_ft or parking.config not in _COURT_CONFIGS:
        return ()
    if alley_fed(rules, alley):
        return ()
    # Asked of a corner on the flank away from the side street, in off the
    # front (FOLLOWUPS 664): only where the drive may use the front, and where
    # the code was read for it.
    off_front = (
        corner
        and parking.corner_front
        and rules.jurisdiction == drive_parking.PORTLAND
        and rules.get("corner_access_street") == CORNER_FRONT_ACCESS
    )
    if corner and not off_front and (parking.drive_court is not None or parking.corner_front):
        return ()
    if _settled_false(rules, "parking_side_prohibited"):
        used = ["parking_side_prohibited"]
    elif parking.drive_court is not None and drive_parking.side_open(rules):
        used = []  # read for these two car parks alone (FOLLOWUPS 665)
    else:
        return ()
    ban = rules.get("parking_front_prohibited") is True
    if corner and not off_front:
        if not _settled_false(rules, "parking_front_prohibited"):
            return ()
        if rules.get("corner_access_street") == "side":
            return ()
        used += ["parking_front_prohibited", "corner_access_street"]
    elif ban:
        used.append("parking_front_prohibited")
    if off_front:
        used.append("corner_access_street")
    across = court_across(design, rules, alley, corner=corner, turning=False)
    count = across.stalls if stalls is None else stalls
    if not count:
        return ()
    if parking.drive_court is not None:
        got = drive_parking.court_for(design, rules, frontage_ft)
        if got is None or count > got.stalls:
            return ()
        aisle_ft = got.turn_ft if got.kind == drive_parking.END else got.strip_ft - got.stall_deep_ft
        return (
            Beside(
                band_ft=got.across_ft + drive_parking.edge_ft(rules, got.kind), length_ft=got.long_ft, stalls=got.stalls, aisle_ft=aisle_ft,
                drive_ft=got.drive_ft, stall_depth_ft=got.stall_deep_ft, stall_ft=got.stall_ft,
                gap_ft=got.gap_ft, walk_ft=_number(rules, "driveway_walkway_ft") or 0.0,
                from_code=tuple(used), turns=True, drive_court=got,
            ),
        )
    gap = parking.building_gap_ft
    stall = parking.stall_depth_ft
    aisle = parking.aisle_ft
    drive = parking.lane_width_ft
    if (stated := _number(rules, "parking_building_buffer_ft")) is not None:
        used.append("parking_building_buffer_ft")
        gap = max(gap, stated)
    if (stated := _number(rules, "parking_stall_depth_ft")) is not None:
        used.append("parking_stall_depth_ft")
        stall = max(stall, stated)
    if (stated := _number(rules, "parking_aisle_two_way_ft")) is not None:
        # The city's aisle governs, narrower than the design's assumed
        # floor or wider (Steph 2026-09-29: a stated number governs); the
        # design's figure stands in only where the code states none.
        used.append("parking_aisle_two_way_ft")
        aisle = stated
    if (stated := _number(rules, "driveway_min_width_two_way_ft")) is not None:
        used.append("driveway_min_width_two_way_ft")
        drive = max(drive, stated)
    aisle = max(aisle, drive)
    walk = _number(rules, "driveway_walkway_ft")
    if walk is not None:
        # The aisle is the way in, and the standoff between it and the wall
        # is already a walk (see `paved`): the code's walk beside the drive
        # widens it only where it asks for more than the standoff gives.
        used.append("driveway_walkway_ft")
        gap = max(gap, walk)
    # How far back from the building's front line the first stall stands: a
    # parking setback from the street past the building's own. Unread front
    # against a stated parking setback is a distance nobody can compute.
    back = 0.0
    if (street := _number(rules, "parking_street_setback_ft")) is not None:
        front = _yard(rules, "setback_front_ft")
        if front is None:
            return ()
        used.append("parking_street_setback_ft")
        back = max(0.0, street - front)
    width_cap = _number(rules, "parking_area_max_width_ft")
    if width_cap is not None:
        used.append("parking_area_max_width_ft")
    share_cap = _number(rules, "parking_area_max_frontage_pct")
    if share_cap is not None:
        used.append("parking_area_max_frontage_pct")
        if frontage_ft is None:
            return ()
    bare = parking.stall_width_ft
    if (stated := _number(rules, "parking_stall_width_ft")) is not None:
        bare = stated
    shape = Shape(across.stalls, bare, stall, aisle, 0.0, 0.0)
    found = fixes(shape)
    offered: tuple[Fix, ...] = () if isinstance(found, Unsearched) else found
    if offered and design.stairs is not None and design.stairs.fixes_tried:
        # FOLLOWUPS 225, as :func:`court_across` reads it.
        tried = set(map(tuple, design.stairs.fixes_tried))
        offered = tuple(f for f in offered if tuple(f) not in tried)
    if design.stairs is not None and design.stairs.by_wall:
        # Asked for its ground past the row: only a dead end leaves any
        # (FOLLOWUPS 585).
        offered = tuple(f for f in offered if f.dead_end_ft > 0)
    turns = None if isinstance(found, Unsearched) else bool(offered)
    lane = drive_width(rules, parking.lane_width_ft)
    ahead = back + (_yard(rules, "setback_front_ft") or 0.0)

    def widens(fix: Fix) -> float | None:
        """How far the drive widens to turn in to the court given ``fix``;
        None where no drive as narrow was found to."""
        if lane >= aisle + fix.aisle_ft:
            return 0.0
        key = (float(shape.stalls), bare + fix.stall_ft, stall, aisle + fix.aisle_ft, fix.dead_end_ft)
        return min((d.flare_ft for d in drive_mouth.passing(key) if d.drive_ft <= lane), default=None)

    out = []
    for fix in sorted(offered or (AS_DRAWN,), key=lambda f: widens(f) is None):
        wide = aisle + fix.aisle_ft
        if width_cap is not None and wide + stall > width_cap:
            continue
        if share_cap is not None and wide + stall > share_cap / 100.0 * (frontage_ft or 0.0):
            continue
        mouth = max(0.0, (widens(fix) or 0.0) - ahead)
        each = across.stall_ft + fix.stall_ft
        out.append(
            Beside(
                band_ft=gap + wide + stall,
                length_ft=back + mouth + count * each + across.island_ends_ft + fix.dead_end_ft,
                stalls=count,
                within_building=ban and (off_front or not corner),
                aisle_ft=wide,
                drive_ft=drive,
                stall_depth_ft=stall,
                stall_ft=each,
                gap_ft=gap,
                walk_ft=walk or 0.0,
                from_code=tuple(used) + tuple(n for n in across.from_code if n not in used),
                fix=fix,
                fixes=offered,
                turn_shape=shape,
                turns=turns,
                mouth_ft=mouth,
            )
        )
    return tuple(out)


def _yard(rules: "ZoneResolution", name: str) -> float | None:
    """A setback's depth in feet: 0 where the code waives it, None where unread."""
    if name in rules.exempted:
        return 0.0
    return _number(rules, name)


def paved(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    column: bool = False,
    beside: Beside | None = None,
    deep_ft: float,
    stalls: bool = True,
    fix: Fix | None = None,
) -> float | None:
    """Square feet this design's parking paves on the lot, or None if unknown.

    Every code that asks for open space or landscaping says the ground a car
    stands or drives on does not count towards it -- Portland 33.110.240's
    outdoor area may not be "vehicle area", Happy Valley 16.42.030(A)(8)
    names driveways and parking outright -- and until item 7(a) of the
    follow-up queue the screen measured both against the lot less the
    building alone, which credited the court and its lane as garden. This is
    what that leftover has to lose.

    It is the pavement of the plan the paper lot already charges the fit for,
    and it is counted the way quadfit's s6s counts it (``parking_area`` and
    ``driveway_area`` in ``offer``), so the two layers subtract the same
    ground:

    * **the court** -- the row of stalls at the charged count, each the
      zone's cell (:func:`court_across`, :func:`court_depth`), and the aisle
      serving them, paved across the row or across the lane that reaches
      it, whichever is wider. The standoff between the rear wall and the
      first stall is NOT pavement: it is the walk, the downspouts and the
      doors, and Fairview makes it a landscape strip in as many words. s6s
      leaves it in the leftover too.
    * **where the alley is the aisle**, the stalls and the back-out room the
      alley leaves short, paved between them and the alley line; no aisle of
      the lot's own. The same from a side alley, where the stalls stand in a
      column along it (:func:`side_column`).
    * **the way in** -- the lane beside the building from the street, the
      front setback plus the building's depth in the orientation that won
      (``deep_ft``) plus the standoff it runs past before it meets the aisle;
      or, where the code lets a corner lot's court be reached off the side
      street, a drive across the street-side yard; or, from a side alley that
      is not the aisle, the aisle carried on across the alley-side yard to the
      alley. From a rear alley the court meets the alley line and there is
      nothing to cross.
    * **a court beside the building** (``beside``, :func:`side_court`): the
      stalls, and the aisle along their whole length from the building's
      front line, which is also the drive; and the drive across the front
      yard to it. The gap off the side wall is not pavement, as behind.

    Every figure is the least a legal plan could pave, which is the right
    quantity: the question is whether ANY plan leaves the amount, and the
    plan that paves least leaves most. The one way the real figure is larger
    is a building that cannot stand at the front setback line -- the lane
    then runs further -- and the fit does not record where the building
    stood. That is a strip of lane at most, against leftovers the county map
    measures in thousands of square feet; recorded here rather than assumed
    away.

    ``fix`` is the court's room to turn as the fit took it
    (:attr:`flats.fit.rectangle.Fit.court_fix`; :func:`court_across`):
    the deeper aisle, the wider stalls, the dead end paved as aisle.

    ``stalls=False`` leaves the parking spaces out and counts the driveway
    alone -- the lane in from the street and the aisle the cars drive on --
    which is what Beaverton's and Cornelius's net acreage take off as a
    "common driveway" (Steph, 2026-10-02: undefined in either code, so the
    pod's own drive is one).

    None -- unknown, never zero -- for a design parked in a way nothing here
    draws (``side_drive``, ``tuck_under``: a tuck-under's driveway still
    crosses the front yard, and nobody has drawn it), and for a way in whose
    yard the code does not state as a number. The screen then refuses to
    certify on the leftover rather than guessing it. A design that parks
    nothing on the lot paves nothing: 0.0.
    """
    parking = design.parking
    if not parking.parks or parking.config is ParkingConfig.street_only:
        return 0.0
    if parking.config not in _COURT_CONFIGS:
        return None
    if beside is not None:
        front = _yard(rules, "setback_front_ft")
        if front is None:
            return None
        if beside.drive_court is not None:
            return drive_parking.paved_sqft(beside.drive_court, front, stalls=stalls)
        cells = beside.stalls * beside.stall_ft * beside.stall_depth_ft if stalls else 0.0
        return cells + beside.aisle_ft * beside.length_ft + beside.drive_ft * front
    across = court_across(design, rules, alley, corner=corner, fix=fix)
    if not across.stalls:
        # A cap of nothing: no row is drawn and nothing is paved for it. The
        # parking checks already say this design cannot be built here.
        return 0.0
    gap = parking.building_gap_ft
    if (stated := _number(rules, "parking_building_buffer_ft")) is not None:
        gap = max(gap, stated)
    stall = parking.stall_depth_ft
    if (stated := _number(rules, "parking_stall_depth_ft")) is not None:
        stall = max(stall, stated)
    aisle = parking.aisle_ft
    if (stated := _number(rules, "parking_aisle_two_way_ft")) is not None:
        aisle = stated
    row = across.width_ft
    if not stalls:
        stall = 0.0
    shortfall = _backout_shortfall(rules, alley)
    if column:
        # The column stands along the side alley: each stall one cell of the
        # row turned end-on, plus the back-out room paved beside it.
        assert shortfall is not None, "a column court was paved where no side alley offers one"
        way = 0.0
        if alley is not None and alley.endwise:
            # Along a REAR alley the building's end stands the rear yard off
            # the line, and the cars cross it: paved too.
            yard = _yard(rules, "setback_rear_ft")
            if yard is None:
                return None
            way = yard
        return row * (stall + shortfall + way)
    if (
        alley is not None
        and alley.rear_aisle_for(row)
        and shortfall is not None
        and shortfall < aisle
    ):
        # The same choice `court_depth` makes: the alley is the aisle.
        return row * (stall + shortfall)
    # The dead end past the row is aisle, not stalls.
    aisle += across.fix.aisle_ft
    court = (row - across.dead_end_ft) * stall + aisle * max(row, across.lane_ft)
    lane_past = 0.0
    if across.rows == 2:
        # TWO FACING ROWS (:mod:`flats.score.two_rows`): the stalls, the
        # aisle across both rows, and the lane run on beside the near row.
        court = across.stalls * across.stall_ft * stall + aisle * max(row, across.lane_ft)
        lane_past = max(parking.stall_depth_ft, stall)
    if across.lane_ft:
        front = _yard(rules, "setback_front_ft")
        if front is None:
            return None
        return court + across.lane_ft * (front + deep_ft + gap + lane_past)
    if alley_fed(rules, alley):
        assert alley is not None
        if alley.at_rear:
            return court
        # A side alley: the aisle runs on across the yard on that line. The
        # line's own setback where the code states one (Portland waives it);
        # otherwise the deeper of side and rear, the bridge's reading of a
        # city that calls the alley line a rear lot line.
        yard = _yard(rules, "setback_alley_side_ft")
        if yard is None:
            side, rear = _yard(rules, "setback_side_ft"), _yard(rules, "setback_rear_ft")
            if side is None or rear is None:
                return None
            yard = max(side, rear)
        return court + aisle * yard
    if side_street_fed(rules, alley, corner):
        yard = _yard(rules, "setback_street_side_ft")
        if yard is None:
            yard = _yard(rules, "setback_side_ft")
        if yard is None:
            return None
        return court + drive_width(rules, parking.lane_ft) * yard
    # A court with no lane and no alley or side street to reach it from:
    # not a plan anything here draws.
    return None


def paper_fit(design: Design, rules: "ZoneResolution") -> PaperFit:
    """The lot this design needs in this zone, on paper.

    Both orientations are costed and the less demanding one is reported: a pod
    that will not fit broadside may fit end-on, and a requirement stated for
    the worse orientation is a requirement nobody has to meet.
    """
    # Under unit lots the lot-size and lot-width standards read once per
    # dwelling, so the project needs that many of them side by side. Setbacks
    # do not scale: the walls between units are shared, and only the two ends
    # of the row see a side yard either way. Nor does the coverage cap — the
    # same building over the same ground is the same share of it however the
    # ground is divided.
    per_unit = design.plat is Plat.unit_lots
    lots = design.units

    # A setback the code waives (``exempt: true``) is zero feet, not an
    # unknown one: until 2026-11-08 the paper fit read it as unstated, so a
    # zone with no side or rear yard -- Fairview VA, 19.125.040(F) -- never
    # costed its envelope and reported the coverage floor alone, 3,102 sq ft
    # for a pod that needs a drive and a court behind it (FOLLOWUPS 7). The
    # combined side figure stays as stated: a waived total says nothing of
    # an unread per-side yard.
    front = _yard(rules, "setback_front_ft")
    rear = _yard(rules, "setback_rear_ft")
    side = _yard(rules, "setback_side_ft")
    side_total = _number(rules, "setback_side_total_ft")
    min_lot, lot_answered = lot_standard(rules, "min_lot_sqft", per_unit=per_unit, lots=lots)
    min_width, width_answered = lot_standard(
        rules, "min_lot_width_ft", per_unit=per_unit, lots=lots
    )
    # A code that states an average lot width beside the width at the front lot
    # line is stating two standards on one axis, and the screen measures them
    # on two different lines. The paper lot is a rectangle, where those two
    # lines are the same line, so here the two standards collapse into the
    # larger of them -- which is the honest answer for the question this
    # function asks: the smallest rectangle that satisfies everything written.
    min_avg, avg_answered = lot_standard(
        rules, "min_average_lot_width_ft", per_unit=per_unit, lots=lots
    )
    if min_avg is not None:
        min_width = min_avg if min_width is None else max(min_width, min_avg)
    coverage = _number(rules, "max_coverage_pct")
    height = _number(rules, "max_height_ft")
    min_height = _number(rules, "min_building_height_ft")
    min_stories = _number(rules, "min_building_height_stories")
    min_ground = _number(rules, "min_ground_story_ft")
    # A code that makes the building face the street has taken one of the
    # two orientations away, and the cheaper lot may have been that one. So
    # has an entrance standard on paper: the lot drawn here has one street.
    axis = faces_the_street(rules, design) or door_limit(rules, design) is not None

    # What the two side yards take off the width together. Where the code
    # states a combined figure it governs, and a per-side floor can only make
    # the pair wider -- 5 ft either side of a "total 15" cell is still 15, but
    # 8 ft either side of one would be 16.
    sides = _pair(side, side_total)
    # Two unequal side yards (Milwaukie 19.301.5.A): the smaller on one side
    # of the paper lot and the larger on the other.
    side_larger = larger_side_yard_ft(rules)
    if side_larger is not None and side is not None:
        sides = max(sides or 0.0, side + side_larger)
    court, court_from_code = court_depth(design, rules)
    across = court_across(design, rules)
    lane_overlap = side_yard_lane_overlap_ft(rules, across.lane_ft)
    court_overlap = side_yard_court_overlap_ft(
        rules, across.width_ft, lane_ft=across.lane_ft
    )
    needed = (
        ("setback_front_ft", front),
        ("setback_rear_ft", rear),
        ("setback_side_ft", sides),
    )
    unknown = tuple(name for name, got in needed if got is None) + tuple(
        name
        for name, answered in (
            ("min_lot_sqft", lot_answered),
            ("min_lot_width_ft", width_answered),
            ("min_average_lot_width_ft", avg_answered),
        )
        if not answered
    )
    used = [name for name, got in needed if got is not None]
    if side_total is not None:
        used.append("setback_side_total_ft")
    if side_larger is not None:
        used.append("setback_side_larger_ft")
    used += list(court_from_code)
    used += list(across.from_code)
    if court and yards_kept_clear(rules):
        used.append("parking_required_yard_prohibited")
    if court and lot_line_buffer_ft(rules) > 0:
        used.append("parking_lot_line_buffer_ft")
    if lane_overlap or court_overlap:
        used.append("parking_side_yard_allowed")
        if lot_line_buffer_ft(rules) > 0 and "parking_lot_line_buffer_ft" not in used:
            used.append("parking_lot_line_buffer_ft")
    if court and rear_kept_clear_ft(rear or 0.0, rules) > 0:
        used.append("parking_rear_yard_max_pct")
    used += [
        name
        for name, got in (
            ("min_lot_sqft", min_lot),
            ("min_lot_width_ft", min_width),
            ("min_average_lot_width_ft", min_avg),
            ("max_coverage_pct", coverage),
            ("max_height_ft", height),
            ("min_building_height_ft", min_height),
            ("min_building_height_stories", min_stories),
            ("min_ground_story_ft", min_ground),
        )
        if got is not None
    ]
    leftovers = [
        (name, float(got), share)
        for name, share in _LEFTOVER_FIELDS
        if isinstance(got := rules.get(name), (int, float)) and not isinstance(got, bool)
    ]
    used += [name for name, _, _ in leftovers]
    unsigned = tuple(name for name in used if name in rules.untrusted)

    best: PaperFit | None = None
    for orientation, width_ft, depth_ft in design.oriented(axis_required=axis):
        # Across the lot the envelope is the building with its lane beside it,
        # or the row of stalls behind it, whichever is wider -- the court sits
        # behind both, so the lane is never added to the court. This is the
        # rectangle quadfit's site plan draws inside the setbacks, and it is
        # why the pod end-on is not a 36 ft question: six stalls are 54.
        building = width_ft + across.lane_ft - lane_overlap + design.flank_reserve_ft
        court_width = across.width_ft - court_overlap
        if court_width > building:
            envelope_ft, width_binding = court_width, ACROSS_COURT
        else:
            envelope_ft, width_binding = building, ACROSS_BUILDING
        needed_width = envelope_ft + sides if sides is not None else None
        if needed_width is not None and min_width is not None and min_width > needed_width:
            needed_width, width_binding = min_width, ACROSS_MIN_WIDTH
        # The court sits between the building's rear wall and the rear lot
        # line, and a required rear yard is land you may drive and park on in
        # most Oregon codes -- so the two overlap rather than stack, and what
        # the lot must give is the deeper of them. Where the code keeps
        # parking out of required yards (Cornelius 18.145.010 (B)) they
        # stack (`behind_wall_ft`).
        needed_depth = (
            depth_ft
            + front
            + behind_wall_ft(
                court,
                rear,
                rules,
                court_width_ft=across.width_ft,
                lot_width_ft=needed_width,
            )
            if front is not None and rear is not None
            else None
        )

        floors: list[tuple[float, str]] = []
        if min_lot is not None:
            floors.append((min_lot, BY_MIN_LOT))
        if coverage:
            # A coverage cap states the lot indirectly: the footprint may be at
            # most this share of it, so the lot is at least the footprint over
            # that share. A zero or absent cap states nothing.
            floors.append((design.ground_sqft * 100.0 / coverage, BY_COVERAGE))
        if needed_width is not None and needed_depth is not None:
            floors.append((needed_width * needed_depth, BY_ENVELOPE))
        # What has to be left over (FOLLOWUPS 7): the lot less the building
        # and less the least pavement a legal plan lays (`paved`, the lane
        # running the front yard and this orientation's depth) must hold the
        # share or the area the code asks, the screen's own arithmetic read
        # backwards. Pavement nothing here draws leaves the building alone
        # -- a smaller lot than the truth -- and the standard is named among
        # the unknowns, as a lower bound.
        short: tuple[str, ...] = ()
        if leftovers:
            pavement = paved(design, rules, deep_ft=depth_ft)
            taken = design.ground_sqft + (pavement or 0.0)
            for name, value, share in leftovers:
                if share and value < 100.0:
                    floors.append((taken * 100.0 / (100.0 - value), BY_LEFTOVER))
                elif not share:
                    floors.append((taken + value, BY_LEFTOVER))
            if pavement is None:
                short = tuple(name for name, _, _ in leftovers)

        area, binding = max(floors, default=(None, ""))
        candidate = PaperFit(
            design=design.key,
            jurisdiction=rules.jurisdiction,
            zone=rules.zone,
            min_width_ft=needed_width,
            min_depth_ft=needed_depth,
            parking_depth_ft=court,
            parking_width_ft=across.width_ft,
            lane_ft=across.lane_ft,
            stalls=across.stalls,
            width_binding=width_binding if needed_width is not None else "",
            min_area_sqft=area,
            binding=binding,
            height_ok=_height_ok(design, height, min_height, min_stories, min_ground),
            orientation=orientation.value,
            plat=design.plat.value,
            unknown=unknown + short,
            unsigned=unsigned,
            excluded=(
                "setback_street_side_ft (corner lots only)",
                # The side setback on the one side line abutting an alley --
                # zero in Portland. The paper fit has no edges and asks both
                # side yards in full, which overstates the width an
                # alley-side lot needs by the waived yard: the conservative
                # direction. The envelope (`flats.geom.envelope`) applies it
                # to the alley edge alone.
                "setback_alley_side_ft (alley-side lots only; the paper fit has no edges)",
                # The street setback on a line off a Map 130-1 stretch --
                # zero in Portland's commercial zones, where the stretch's
                # line takes 10. The paper fit has no edges and so no line
                # to read off the corridor; it keeps the lot-level 10 on the
                # front, the conservative direction. The envelope applies it
                # to the street edge read off every stretch alone.
                "setback_street_off_corridor_ft (street lines off a mapped corridor; the paper fit has no edges)",
                # Portland's scenic corridor setback (33.480.040.B.2.a), a
                # minimum on the street line that abuts a scenic drive. The
                # paper fit has no line to read on the corridor; the envelope
                # applies it, and every lot the Scenic Resource overlay
                # touches is a closer look whatever the paper fit says
                # (resource_overlays pdx_scenic).
                "setback_scenic_corridor_ft (street lines on a scenic corridor; the paper fit has no edges)",
                # The plain street row on a line facing no residential zone
                # across the street -- zero in Portland's CM2/CM3/CE/CX, where
                # the zone's street number is the 5 ft across-the-street one.
                # The paper fit has no lines to read across; it keeps 5 on the
                # front, the conservative direction.
                "setback_street_across_nonresidential_ft (street lines facing no residential zone; the paper fit has no edges)",
                # Canby's smaller street side yard where the drive uses the
                # other street: read off the drawn plan's drive, which the
                # paper fit has none of; it keeps the larger, conservative.
                "setback_street_side_no_drive_ft (the drawn drive's street; the paper fit has no plan)",
                # Clackamas ZDO 1005.02(L): separations owed by the way each
                # lot line faces -- north, east and west -- and the street
                # credit toward the north one. The paper fit has no lines to
                # face anything; the district's side and rear are stated
                # equal to the north separation (`same_as`), so it asks 45 ft
                # of every side and rear, the conservative direction. The
                # envelope cuts each line by its bearing
                # (`flats.geom.bearing`).
                "setback_north_ft (by each lot line's bearing; the paper fit has no edges)",
                "setback_east_west_ft (by each lot line's bearing; the paper fit has no edges)",
                "setback_north_street_credit_ft (a street on the north line; the paper fit has no edges)",
                "min_frontage_ft (measured at the street, not the envelope)",
                # Ruled 2026-09-08: the pod parks in a rear court and has no
                # garage, so a garage-entrance setback cannot reach it. This is
                # a statement about the product, not about Oregon — it holds
                # only while every catalog design is rear_court or street_only,
                # and `test_no_catalog_design_has_a_garage` fails the day one is not.
                "setback_garage_entrance_ft (the pod has no garage)",
                # `townhome_rear_court` enters and leaves the court forward, so
                # the two-way figure is the one that governs. Substituting the
                # narrower one-way aisle would understate the court on the
                # strength of a site plan nobody has drawn.
                "parking_aisle_one_way_ft (the court is two-way)",
                # The same reasoning for the lane beside the building. Where
                # a ruling lets one lane serve the court it is held as
                # `driveway_one_lane_ft` (`drive_width`), not read off this.
                "driveway_min_width_one_way_ft (the lane is two-way)",
                # The 10 or 12 ft six cities state for townhouse lots is a
                # condition of the FRONT-parking option -- a garage on the
                # front facade, parking in the front yard, a driveway in
                # front of a townhouse -- and this design takes the other
                # branch: a rear court off one consolidated side driveway,
                # which is what that branch requires and which it caps at
                # nothing. See `court_across`. Holds only while every catalog
                # design parks behind or on the street; a tuck_under or
                # side_drive design would be on the front branch, and the
                # test named in `court_across` fails the day one lands.
                "parking_maneuvering_max_width_ft (a condition of the front-parking option; the pod parks behind)",
                # The approach is the curb cut and apron in the street right
                # of way, not ground on the lot: its minimum flares there and
                # takes nothing the fit searches. Its maximum caps the cut,
                # and every one encoded admits a car (the smallest is 10 ft,
                # Gresham and Tigard), so a single approach can always serve
                # the pod's one drive; the drive on the lot is held to its
                # own widths (`drive_width`). Spacing between approaches and
                # a second approach are FOLLOWUPS 25; the count the code asks
                # is `driveway_units_per_approach`, read by `screen`
                # (DRIVEWAY-SECOND-APPROACH). Bound by
                # `test_every_approach_maximum_admits_one_car`.
                "driveway_approach_min_width_ft (in the right of way, not on the lot)",
                "driveway_approach_max_width_ft (in the right of way; every maximum admits one car)",
                # The strip a lot gives up, or the extra yard it keeps, to reach a
                # distance from the street's centre line (Washington County CDC
                # 302-2.14 C(1), Sherwood 16.106.030 D, King City 16.80.060 A,
                # Oregon City Table 16.12.016, Milwaukie Table 19.501.2.A). It
                # turns on the street's class or name and on the measured
                # half-width of THAT street, all facts about a lot line; the paper
                # fit has no edges. The envelope (`flats.geom.dedication`, applied
                # in `flats.ingest.quadfit`) cuts it.
                "row_to_centerline_local_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_neighborhood_route_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_collector_ft (right-of-way to centre line; the paper fit has no street lines)",
                # rel15 pack (2026-11-29): mult-docs-232 encoded Multnomah's two
                # collector rows (flats.geom.dedication.CLASS_FIELDS) undeclared.
                "row_to_centerline_neighborhood_collector_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_major_collector_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_arterial_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_minor_arterial_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_major_arterial_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_principal_arterial_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_named_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_named_width_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_other_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_every_street_width_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_every_street_width_by_class (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_county_facility_width_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_every_street_widened_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_every_street_widened_curb_ft (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_class_by (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_stated_as_width (right-of-way to centre line; the paper fit has no street lines)",
                "row_to_centerline_by_designation (right-of-way to centre line; the paper fit has no street lines)",
                "arterial_setback_from_centerline_ft (arterial special setback; the paper fit has no street lines)",
                "arterial_setback_from_row_ft (arterial special setback; the paper fit has no street lines)",
            ),
        )
        if best is None or _worse(best, candidate):
            best = candidate
    assert best is not None  # oriented() never returns empty
    return best


def _worse(current: PaperFit, other: PaperFit) -> bool:
    """Whether ``other`` asks less of a lot than ``current``.

    An orientation whose envelope could not be costed never wins: an unknown
    requirement is not a smaller one.
    """
    if other.min_area_sqft is None:
        return False
    if current.min_area_sqft is None:
        return True
    return other.min_area_sqft < current.min_area_sqft


def drive_at_street(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    beside: "Beside | None" = None,
) -> float | None:
    """Width of the pod's driveway where it meets a street, in feet.

    What a cap on the driveways' share of the frontage (Sherwood 16.14.030
    A.2) is measured against: the lane beside the building, the aisle of a
    court beside it (which is its own way in), or the drive across the
    street-side yard to a court fed off the side street -- the drive itself,
    not the walk beside it, which is not a driveway. 0.0 where the car comes
    in off the alley, or the design drives nowhere. ``None`` never: a lane
    this design would draw always has a width.
    """
    if beside is not None:
        return beside.aisle_ft if beside.drive_court is None else beside.drive_ft
    parking = design.parking
    if not parking.court_depth_ft or parking.config not in _COURT_CONFIGS:
        return 0.0
    if alley_fed(rules, alley):
        return 0.0
    return drive_width(rules, parking.lane_ft)


def drive_in_side_street_yard(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    beside: "Beside | None" = None,
) -> float:
    """Width of the pod's driveway across a corner lot's STREET-SIDE yard, in
    feet: what a cap on that yard's share in vehicle area
    (``parking_side_street_yard_max_pct``, Portland 33.266.120.C.1.b) is
    measured against. The drive a corner lot takes off the side street
    (:func:`side_street_fed`) crosses it; a drive off the front runs down
    the building's flank inside the envelope, since a corner lot lends no
    side yard to the lane or the court (:func:`side_yard_lane_overlap_ft`),
    and leaves the street-side yard unpaved. 0.0 off a corner lot."""
    if not corner or beside is not None or not side_street_fed(rules, alley, corner):
        return 0.0
    return drive_at_street(design, rules, alley, corner=corner, beside=beside) or 0.0


def drive_in_front_yard(
    design: Design,
    rules: "ZoneResolution",
    alley: Alley | None = None,
    *,
    corner: bool = False,
    beside: "Beside | None" = None,
) -> float:
    """Width of the pod's driveway across the FRONT yard, in feet: what a cap
    on the front yard's share in vehicle area (``parking_front_yard_max_pct``)
    is measured against. :func:`drive_at_street`, less the drive a corner
    lot takes off the side street (:func:`side_street_fed`), which crosses
    the street-side yard and leaves the front yard unpaved."""
    if beside is None and side_street_fed(rules, alley, corner):
        return 0.0
    return drive_at_street(design, rules, alley, corner=corner, beside=beside) or 0.0
