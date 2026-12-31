"""The design catalog.

A screen that answers for one building has a one-building shelf life. The
catalog is a first-class entity: results are keyed ``(lot, design, run)`` from
the start, so adding design #11 is a re-run of two stages rather than a schema
migration.

**The cost asymmetry is what makes this affordable.** Design-*independent* facts
— buildable envelope, the max-depth-per-width fit frontier, slope, sewer,
frontage class, acquisition economics — are computed once per lot and shared
across every design. Because the frontier stores the deepest rectangle that fits
at each width, asking whether a new W x D pod fits is a table lookup, not a
re-run. Only the site plan and set-access stages genuinely fan out.

**Designs are immutable once run.** A design is identified by ``(id, version)``,
and changing dimensions means bumping the version, never editing in place. Two
runs of the same design id at the same version must be comparable; if the
footprint could drift underneath, they would not be. ``archived`` designs stay
loadable so historical results remain interpretable.

Nothing here decides GREEN/REVIEW/RED. This module describes buildings; the fit
and site-plan stages decide whether one lands on a lot.
"""

from __future__ import annotations

import enum
import math
from pathlib import Path
from typing import Any, Iterable, Iterator, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from flats.rules.conditions import condition

CATALOG_ROOT = Path(__file__).resolve().parents[1] / "config" / "pods"


class Typology(str, enum.Enum):
    """Which site-plan generator lays this design out.

    A typology is not decoration — it selects real geometry code. Adding one
    means writing that generator, so the enum is closed and an unknown value
    fails at load rather than producing an unlaid-out plan.
    """

    #: Attached townhomes at the front, one side driveway to a rear parking
    #: court, forward in-and-out. Gresham 7.0431 governs.
    townhome_rear_court = "townhome_rear_court"


class ParkingConfig(str, enum.Enum):
    rear_court = "rear_court"
    side_drive = "side_drive"
    tuck_under = "tuck_under"
    #: No off-street parking provided — legal where the minimum is zero.
    street_only = "street_only"


class Delivery(str, enum.Enum):
    panelized = "panelized"
    modular = "modular"
    site_built = "site_built"


class Plat(str, enum.Enum):
    """How the four units reach the market on paper.

    A four-unit attached building can be permitted as a quadplex on one lot or
    as four townhouse lots each on its own. Cities state different standards
    for the two — Gresham's townhouse lot width is 16 ft where the quadplex row
    says 35 — so this is not a filing detail, it decides which numbers govern.

    It lives on the design because it is a property of the product rather than
    of the parcel, and because two plat paths are then two catalog entries with
    two comparable answers, instead of one answer somebody had to choose once
    inside a rule file and could not revisit per market.
    """

    #: All four units on the parcel being screened. What the rule files model
    #: today, and what min_lot_sqft ("minimum lot area for a fourplex") means.
    one_lot = "one_lot"
    #: Each unit on its own lot after platting. Lot-size and lot-width
    #: standards then read per unit, not per building.
    unit_lots = "unit_lots"


class DesignStatus(str, enum.Enum):
    #: Evaluated by new runs.
    active = "active"
    #: Not evaluated by new runs, but still loadable so old results read.
    archived = "archived"


class Orientation(str, enum.Enum):
    """How the footprint sits relative to the front lot line."""

    #: Long dimension parallel to the street.
    width_facing = "width_facing"
    #: Long dimension perpendicular to the street.
    depth_facing = "depth_facing"


class Footprint(BaseModel):
    model_config = ConfigDict(frozen=True)

    #: Dimension parallel to the front lot line before any rotation.
    width_ft: float = Field(gt=0)
    depth_ft: float = Field(gt=0)

    @property
    def area_sqft(self) -> float:
        return self.width_ft * self.depth_ft


class StallBands(BaseModel):
    """Stalls per unit in the three bands the county map has reported since
    2026-07-28, and the screen since 2026-09-18.

    **The floor is what the colour charges.** One stall per home is the least
    this product is built with, so it is the row the lot has to be wide and
    deep enough for; a lot that seats the floor is green on parking, and how
    many more it seats is reported beside the colour, never inside it.
    Steph, 2026-09-18, on the screen's six-stall court: *"same as the county
    map. 4 is enough to sell."* The target is what sells (one and a half per
    home); the preferred is the most anyone would draw, and where the count
    stops. quadfit's ``parking_per_unit_min`` / ``_target`` / ``_preferred``
    and its ``parking_tier`` of ``minimum`` / ``target`` / ``preferred`` are
    the same three numbers and the same three names.

    A bare number in a catalog file is one band -- a design that parks
    exactly that many and reports no more -- which is what every entry meant
    before the bands existed.
    """

    model_config = ConfigDict(frozen=True)

    #: The least the design is built with. What the screen charges.
    floor: float = Field(ge=0)
    #: What sells. A lot seating this many or more is in the target band.
    target: float = Field(ge=0)
    #: The most drawn. The seat count stops here whatever the lot holds.
    preferred: float = Field(ge=0)

    @model_validator(mode="after")
    def _bands_ascend(self) -> StallBands:
        if not (self.floor <= self.target <= self.preferred):
            raise ValueError(
                f"stalls_per_unit bands must ascend: floor {self.floor} <= target "
                f"{self.target} <= preferred {self.preferred}"
            )
        return self

    @classmethod
    def one(cls, per_unit: float) -> StallBands:
        """One band: the design parks this many, no more and no less."""
        return cls(floor=per_unit, target=per_unit, preferred=per_unit)

    def band(self, stalls: float, units: int) -> str:
        """Which band a count of stalls on a building of ``units`` lands in.

        ``minimum`` from the floor up to the target, ``target`` from there to
        the preferred, ``preferred`` at or above it -- quadfit's
        ``parking_tier`` names, so the two products' bands read the same. A
        count below the floor has no band: the colour already says so.
        """
        if stalls < self.floor * units - 1e-9:
            raise ValueError(f"{stalls} stalls is below the floor of {self.floor * units}")
        if stalls >= self.preferred * units - 1e-9:
            return "preferred"
        if stalls >= self.target * units - 1e-9:
            return "target"
        return "minimum"


class Parking(BaseModel):
    """How many cars this design parks, and the ground that takes to do.

    The count and the geometry are different kinds of fact and are sourced
    differently. The *count* is three bands -- the floor the colour charges,
    the target that sells, the preferred the drawing stops at
    (:class:`StallBands`) -- and the code states a separate legal minimum
    and, in three cities, a cap. The *geometry* is the design's own: a court has to
    be wide enough to back out of whether or not the city ever wrote a number
    down, and three of our cities deliberately never did — Portland, Milwaukie
    and Wilsonville each state parking dimensions for this building and no
    aisle at all, on the record and for a quoted reason. ORS 197A.400 lets a
    city apply only clear and objective standards to housing, so a width nobody
    published is not a standard a court can fail against.

    The design supplies dimensions where the code states none; a stated stall
    width is drawn as given. The default aisle is the assumption quadfit's
    site-plan generator already draws to: 24 ft of two-way aisle at 90 degrees,
    from ULI / National Parking Association via Iowa SUDAS 8B-1 Table 8B-1.02,
    at the 85th-percentile design vehicle.
    """

    model_config = ConfigDict(frozen=True)

    #: The three bands. The floor is what the screen charges the lot for and
    #: is the product's own least, not the law's: Gresham LDR-5 requires zero
    #: and the pod is still built with four. The zone's legal minimum raises
    #: the charged count where it is higher, its cap cuts it.
    stalls_per_unit: StallBands
    config: ParkingConfig
    #: Depth of one stall in the court. Raised by a code that asks for more.
    stall_depth_ft: float = Field(default=18.0, gt=0)
    #: Width of one stall, from the same SUDAS table at 90 degrees. The zone's
    #: stated width replaces this for its court; otherwise this is used.
    stall_width_ft: float = Field(default=9.0, gt=0)
    #: Width of the drive aisle serving the court, two-way. Raised by a code
    #: that asks for more.
    aisle_ft: float = Field(default=24.0, gt=0)
    #: Width of the lane running beside the building from the street to the
    #: rear court, two-way. The figure quadfit's site-plan generator draws
    #: (``SiteplanSpec.driveway_lane_design_ft``); a city's two-way driveway
    #: minimum raises it.
    lane_ft: float = Field(default=12.0, gt=0)
    #: Clear ground between the building's rear wall and the first stall. A
    #: car does not park against a wall: there is a walk, a downspout, a door
    #: that has to open, and quadfit's site-plan generator has always stood
    #: the court this far off the building whatever the code says
    #: (``SiteplanSpec.building_parking_gap_ft``). A city's own buffer raises
    #: it; Fairview's 4 ft does not.
    building_gap_ft: float = Field(default=5.0, ge=0)
    #: Rows of stalls in a rear court. One: the row behind the aisle, as
    #: every catalog design draws it. Two: TWO FACING ROWS sharing one aisle
    #: (FOLLOWUPS 282, :mod:`flats.score.two_rows`) -- the far row behind the
    #: aisle, the near row between the aisle and the building beside the
    #: lane -- tried only as the screen's last try, never in the catalog.
    rows: int = Field(default=1, ge=1, le=2)
    #: Which of the two car parks along the drive of an end-on building is
    #: asked (FOLLOWUPS 660, :mod:`flats.fit.drive_court`): the screen's last
    #: try sets it, never the catalog.
    drive_court: Literal["along", "end"] | None = None
    #: The doors on the drive side open onto one raised walk along the wall,
    #: as wide as :attr:`building_gap_ft`, in place of steps of their own
    #: (FOLLOWUPS 660, rulings.yaml ``2026-12-31-parking-along-the-drive``).
    drive_walk: bool = False
    #: A corner lot's car park beside an end-on building, on the flank away from
    #: the side street and in off the front one (FOLLOWUPS 664): the screen's
    #: last try sets it, never the catalog.
    corner_front: bool = False

    @field_validator("stalls_per_unit", mode="before")
    @classmethod
    def _a_number_is_one_band(cls, raw: object) -> object:
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)):
            return StallBands.one(float(raw))
        return raw

    @property
    def parks(self) -> bool:
        """Whether the design puts any car on the lot by its own floor.

        A design whose floor is zero would be built without parking where
        the lot has no room, so nothing is charged for it -- not the court's
        depth, not its row, not the lane -- whatever its target says.
        """
        return self.stalls_per_unit.floor > 0

    @property
    def court_depth_ft(self) -> float:
        """Depth this parking asks of the lot behind the building.

        A rear court is the standoff off the rear wall, one row of stalls, and
        the aisle serving them -- 5 + 18 + 24 = 47 ft as drawn. Nothing is
        charged where the design parks under the building, on the street, or
        not at all. What the court asks *across* the lot is a separate question
        answered by :meth:`court_width_ft` and :attr:`lane_width_ft`.
        """
        if self.config is not ParkingConfig.rear_court or not self.parks:
            return 0.0
        # Two facing rows (:attr:`rows`) stand a second stall's depth
        # between the standoff and the aisle.
        return self.building_gap_ft + self.rows * self.stall_depth_ft + self.aisle_ft

    @property
    def lane_width_ft(self) -> float:
        """Width the drive to a rear court takes beside the building.

        The court is behind the building and the street is in front of it, so
        a lane has to pass down one side, and the lot is that much wider than
        the footprint. 0.0 for every other configuration: a street-only design
        drives nowhere, and a tuck-under's drive is inside the footprint. A
        ``side_drive`` design would charge width here too, and no catalog
        design uses one.
        """
        if self.config is not ParkingConfig.rear_court or not self.parks:
            return 0.0
        return self.lane_ft

    def court_width_ft(self, stalls: float) -> float:
        """Width a rear court of this many stalls takes across the lot.

        One row, side by side, each the stall width: four stalls at 9 ft is
        36 ft, the width of the pod's end, and six is 54 ft, wider than it. A
        fractional count is a stall — half a car still needs a whole cell.
        0.0 where the design has no rear court to put them in.
        """
        if self.config is not ParkingConfig.rear_court or not self.parks:
            return 0.0
        return math.ceil(stalls) * self.stall_width_ft


class StairRoom(BaseModel):
    """Room the screen keeps for the precast steps at the doors (FOLLOWUPS 213).

    Steph 2026-11-20 (rulings.yaml ``2026-11-20-stair-room-reserved``):
    placement keeps a strip between each door face and the drawn court or
    lane as deep as that face's precast steps need, and keeps every stair
    inside the lot. Never in a catalog: the screen's stair-room pass
    (:func:`flats.ingest.quadfit.foundation_checked`) sets it on a lot whose first
    placement left the steps no room and stands the plan again with it, so
    the fit, the drawing and every check after them see the strip. One depth
    per kind, the worst door's run (uniform, not per door: the cautious side).
    """

    model_config = ConfigDict(frozen=True)

    #: The standoff behind the rear wall is kept at least this deep
    #: (:attr:`Parking.building_gap_ft` is raised to it).
    court_ft: float = Field(default=0.0, ge=0)
    #: A clear strip this wide between the building's side and the lane (or
    #: a court beside the building): the room is that much wider.
    flank_ft: float = Field(default=0.0, ge=0)
    #: Each long face stands at least this far inside the lot, where a window
    #: allows (:func:`flats.fit.draw.draw` ``stair_lot``).
    lot_ft: float = Field(default=0.0, ge=0)
    #: The most risers of a unit that landed in a required yard (FOLLOWUPS
    #: 214): the long faces' ``lot_ft`` is then kept inside the ground the
    #: setbacks leave steps that tall (:func:`flats.ingest.quadfit.stair_lot_of`),
    #: not the lot line. 0 keeps the lot line only.
    yard_risers: int = Field(default=0, ge=0)
    #: Placements tried with room kept, the first included.
    passes: int = Field(default=0, ge=0)
    #: Feet of the steps' own allowance this room leaves out of every strip it
    #: keeps (:data:`flats.ingest.foundation_cap.STAIR_TIGHT_FT`): the last
    #: placement tried before a lot is RED for want of room
    #: (:func:`flats.ingest.foundation_cap.near_room`). 0 keeps the whole run.
    short_ft: float = Field(default=0.0, ge=0)
    #: The building's ring (EPSG:2913 ft) at a spot whose steps were read
    #: door by door and have room (:mod:`flats.ingest.stair_slide`): the plan
    #: is to stand there, in place of ``lot_ft``'s strips. Empty keeps them.
    spot: tuple[tuple[float, float], ...] = ()
    #: ``spot`` is another reading's plan, whose building may stand at an
    #: angle this reading's fit did not choose (:mod:`flats.ingest.
    #: each_reading`): the drawing is made there too
    #: (:func:`flats.ingest.stair_slide.on_spot`). Never in a row's facts,
    #: where the kept room is stored: it says how a spot is looked for.
    spot_any_angle: bool = Field(default=False, exclude=True)
    #: Court turn fixes (:class:`flats.score.turns.Fix` as aisle, stall,
    #: dead end) this placement does not offer: ones an earlier stair-room
    #: pass took and still left the steps no room (FOLLOWUPS 225). The court
    #: is given the next fix the ledger offers, in its order (Steph
    #: 2026-10-03, rulings.yaml ``2026-10-03-dead-end-last-resort``); none
    #: left, the court reads unusable (:func:`flats.score.paper.court_across`).
    fixes_tried: tuple[tuple[float, float, float], ...] = ()
    #: A court beside the building whose aisle runs on past its row (a dead
    #: end) is asked for with its stalls against the building and the aisle
    #: outside them. No car uses the ground past the row on the building's
    #: side then, and steps may stand there (FOLLOWUPS 585). The drive and the
    #: car's turn are asked of that arrangement alone
    #: (:func:`flats.ingest.court_mouth.needs`).
    by_wall: bool = False
    #: A strip this wide kept on the building's OTHER side, away from its lane,
    #: inside the ground the setbacks leave: the building and its lane stand that
    #: far over from the side they would hug, and the court behind them stays
    #: where it is, for an outdoor area to have the ground (FOLLOWUPS 617,
    #: :func:`flats.ingest.end_spot.slid`). 0 on every other plan.
    yard_ft: float = Field(default=0.0, ge=0)


class DeliverySpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    method: Delivery
    #: Widest single module that must reach the site. Drives the set-access
    #: stage: street width, turning radius, overhead clearance.
    module_max_width_ft: float | None = Field(default=None, gt=0)
    crane_required: bool = False
    #: Reach needed from the nearest placeable crane position.
    crane_reach_ft: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _crane_reach_needs_a_crane(self) -> DeliverySpec:
        if self.crane_reach_ft is not None and not self.crane_required:
            raise ValueError("crane_reach_ft set but crane_required is false")
        return self


class Design(BaseModel):
    """One building the screen can try to place."""

    model_config = ConfigDict(frozen=True)

    id: str
    #: Bumped on any dimensional change. Editing in place breaks run comparison.
    version: int = Field(ge=1)
    label: str
    typology: Typology
    footprint: Footprint
    units: int = Field(gt=0)
    stories: int = Field(gt=0)
    height_ft: float = Field(gt=0)
    #: The ground storey, floor to the floor above, where the product states
    #: one. Read only by a code that sets a floor under the ground storey
    #: alone (Tigard TMU, "First story 12 feet (min.)"). ``None`` is "not
    #: stated", and a screen asking it leaves the check unrun. Adding it
    #: stated a fact about an unchanged building, so no version moved.
    #: Floor to floor: a code that states its ground floor floor to CEILING
    #: (clear height) asks more of the building than this figure, so this
    #: field may hold such a minimum only where the figure misses anyway
    #: (pod80x25@3: 9 ft 2 in floor to floor, about 8 ft clear).
    ground_story_ft: float | None = Field(default=None, gt=0)
    #: The building's structure alone, top of slab to top of the top
    #: storey's framing, where the product states it: the least the building
    #: can measure above adjoining grade under any city's definition of
    #: height, flat ground and no parapet. ``height_ft`` is the overall
    #: figure; between the two sit the slab's rise above the ground, the
    #: roofing and any parapet, which each city's definition counts or does
    #: not (Steph 2026-11-12, rulings.yaml 2026-11-12-height-measured-per-
    #: city: "Different cities measure height differently. Our 8' walls will
    #: be secured to the slab and flooring will start on the slab"). Read
    #: only by a code that sets a MINIMUM building height: a floor above this
    #: figure is not shown as met by the overall one
    #: (:func:`flats.score.screen.height_floor_unshown`). ``None`` is "not
    #: stated", and every floor the overall figure clears is then unshown.
    #: Adding it stated a fact about an unchanged building, so no version
    #: moved.
    structure_height_ft: float | None = Field(default=None, gt=0)
    #: What lies between the structure and the ground and above it, as the
    #: product states them, in inches (stored as printed): the top of the
    #: slab's rise above the adjoining ground, the roofing above the truss
    #: cassette, and any parapet. Steph 2026-11-12 (rulings.yaml
    #: 2026-11-12-pod-height-19ft-1in-no-parapet): "Slab 8" above ground
    #: level"; "Roof is ~1" thick after the decking which is already
    #: accounted for in the roof truss cassette"; "no parapet for now".
    #: Recorded so :attr:`measured_height_ft` can be checked against its
    #: parts; ``None`` is "not stated".
    slab_rise_in: float | None = Field(default=None, ge=0)
    roofing_in: float | None = Field(default=None, ge=0)
    parapet_in: float | None = Field(default=None, ge=0)
    #: The building as a city measures it on flat ground, adjoining grade to
    #: the top of the roof or parapet: slab rise + structure + roofing +
    #: parapet (pod80x25@3: 8 in + 18 ft 4 in + 1 in + 0 = 19 ft 1 in, Steph
    #: 2026-11-12, rulings.yaml 2026-11-12-pod-height-19ft-1in-no-parapet).
    #: Read only by a code that sets a MINIMUM building height: the floor is
    #: tested against this figure where it is stated, so a minimum above it
    #: is a miss (the same as a 25 ft minimum) and one at or below it is met.
    #: Everything that grows with height -- maxima, planes, step-backs,
    #: height-scaled setbacks -- keeps testing ``height_ft`` (the taller, so
    #: the cautious side, which also covers a city measuring from the low
    #: side of a sloped lot). ``None`` is "not stated", and a floor is then
    #: tested on ``height_ft`` and held by ``structure_height_ft``
    #: (:func:`flats.score.screen.height_floor_unshown`). Adding it stated a
    #: fact about an unchanged building, so no version moved.
    measured_height_ft: float | None = Field(default=None, gt=0)
    #: The primary roof's pitch as rise in twelve of run; 0 is a flat roof.
    #: Read only by a code that sets a floor under it (Fairview 19.145.040
    #: "no less than 4:12", Clackamas ZDO Table 315-3 "Flat roofs are
    #: prohibited"). ``None`` is "not stated", and the check is left unrun.
    #: Adding it stated a fact about an unchanged building, so no version
    #: moved.
    roof_pitch_in_12: float | None = Field(default=None, ge=0)
    #: Which face carries every front door: ``width`` is the face parallel
    #: to the front lot line before any rotation (pod80x25@3, as pod80x30
    #: before it: each home's door on its 20 ft wall, all four along the 80 ft
    #: face; Steph 2026-11-08).
    #: Read only by a code's main-entrance standard
    #: (``entrance_faces_street``, FOLLOWUPS 153), which may bar the
    #: building turned with its doors to a side yard. ``None`` is "not
    #: stated", and the standard is left unread for the design. Adding it
    #: stated a fact about an unchanged building, so no version moved.
    door_face: Literal["width"] | None = None
    parking: Parking
    delivery: DeliverySpec
    #: Room kept for the steps at the doors, set only by the screen's
    #: stair-room pass (:class:`StairRoom`); ``None`` in every catalog entry.
    stairs: StairRoom | None = None
    #: Which plat path this entry is costed for. Defaults to the path the rule
    #: files already model, so an entry that says nothing keeps its meaning.
    plat: Plat = Plat.one_lot
    status: DesignStatus = DesignStatus.active
    notes: str = ""
    #: The yard along a corner's side street read as the side yard its code calls
    #: it (FOLLOWUPS 664, :mod:`flats.score.corner_yard`): the screen's last try
    #: sets it, never the catalog.
    corner_yard: bool = False
    #: Values taken as product intent rather than from a drawing set. Surfaced
    #: so a result is never read as more precise than its inputs.
    assumptions: tuple[str, ...] = ()

    @field_validator("id")
    @classmethod
    def _id_is_a_slug(cls, v: str) -> str:
        if not v or not all(c.isalnum() or c in "-_" for c in v):
            raise ValueError(f"design id {v!r} must be alphanumeric with - or _")
        return v

    @model_validator(mode="after")
    def _ground_story_fits_under_the_roof(self) -> Design:
        if self.ground_story_ft is not None and self.ground_story_ft > self.height_ft:
            raise ValueError(
                f"ground_story_ft {self.ground_story_ft} is taller than the "
                f"building ({self.height_ft} ft)"
            )
        if self.structure_height_ft is not None and self.structure_height_ft > self.height_ft:
            raise ValueError(
                f"structure_height_ft {self.structure_height_ft} is taller than the "
                f"building ({self.height_ft} ft)"
            )
        if self.measured_height_ft is not None:
            if self.measured_height_ft > self.height_ft:
                raise ValueError(
                    f"measured_height_ft {self.measured_height_ft} is taller than the "
                    f"building ({self.height_ft} ft)"
                )
            parts = (self.structure_height_ft, self.slab_rise_in, self.roofing_in, self.parapet_in)
            if all(p is not None for p in parts):
                total = self.structure_height_ft + (
                    self.slab_rise_in + self.roofing_in + self.parapet_in
                ) / 12
                if abs(total - self.measured_height_ft) > 1e-3:
                    raise ValueError(
                        f"measured_height_ft {self.measured_height_ft} is not its parts "
                        f"({total:.4f} ft: structure + slab rise + roofing + parapet)"
                    )
        return self

    @property
    def min_height_measure_ft(self) -> float:
        """The height a code MINIMUM building height is tested against: the
        measured height where stated, else the overall ``height_ft``."""
        if self.measured_height_ft is not None:
            return self.measured_height_ft
        return self.height_ft

    @property
    def key(self) -> str:
        """Stable identity for result rows: ``id@version``."""
        return f"{self.id}@{self.version}"

    @property
    def ground_sqft(self) -> float:
        return self.footprint.area_sqft

    @property
    def unit_ground_sqft(self) -> float:
        return self.footprint.area_sqft / self.units

    @property
    def conditions(self) -> frozenset[str]:
        """Registered condition names this building satisfies by its own shape.

        The one place a catalog entry becomes something the rule layer can
        read. A code that states a deeper setback for the second storey is
        asking about the building, and the answer is in the design, not on the
        parcel — so the screen hands these to
        :meth:`flats.rules.model.Value.under` beside the lot's site facts.

        Kept here rather than in the rule layer because it is a fact about
        buildings, and because a design gaining a fourth storey should change
        one file. Names are checked against the registry so a typo cannot
        become a condition no variant will ever match.
        """
        facts = {"multi_story"} if self.stories >= 2 else set()
        if self.plat is Plat.unit_lots:
            facts.add("unit_lots")
        for name in facts:
            condition(name)
        return frozenset(facts)

    @property
    def unit_width_ft(self) -> float:
        """One home's width along the street: the catalog's pods are a row of
        units side by side along the footprint's width ("Pod 56 x 36 -- 4 x
        14 ft units", "Pod 80 x 25 -- 4 x 20 ft units"), so a home lot of the
        townhouse form is this wide between its party walls."""
        return self.footprint.width_ft / self.units

    @property
    def stalls_required(self) -> float:
        """The least stalls this design is built with: the floor, on every unit.

        What the screen charges the lot for. The zone's legal minimum is
        separate and raises it; the target and the preferred count are
        :attr:`stalls_target` and :attr:`stalls_preferred`, and neither is
        asked of any lot.
        """
        return self.parking.stalls_per_unit.floor * self.units

    @property
    def stalls_target(self) -> float:
        """Stalls that sell: the target band's lower edge, on every unit."""
        return self.parking.stalls_per_unit.target * self.units

    @property
    def stalls_preferred(self) -> float:
        """The most stalls anyone would draw for this design."""
        return self.parking.stalls_per_unit.preferred * self.units

    def parking_band(self, stalls: float) -> str:
        """Which band a seat count on this design lands in -- see :meth:`StallBands.band`."""
        return self.parking.stalls_per_unit.band(stalls, self.units)

    @property
    def court_width_ft(self) -> float:
        """Width the design's own floor takes across a rear court."""
        return self.parking.court_width_ft(self.stalls_required)

    @property
    def flank_reserve_ft(self) -> float:
        """What is kept across the lot beside the building past its lane or
        beside court: the stair strip between them (:attr:`flank_gap_ft`) and
        the strip on its other side (:attr:`yard_strip_ft`); 0 for a catalog
        entry. What the lot is charged; the drawing asks for each."""
        return self.flank_gap_ft + self.yard_strip_ft

    @property
    def flank_gap_ft(self) -> float:
        """The stair strip kept between the building's side and its lane or
        beside court (:attr:`StairRoom.flank_ft`); 0 for a catalog entry."""
        return self.stairs.flank_ft if self.stairs is not None else 0.0

    @property
    def yard_strip_ft(self) -> float:
        """The strip kept on the building's side away from its lane
        (:attr:`StairRoom.yard_ft`); 0 for a catalog entry."""
        return self.stairs.yard_ft if self.stairs is not None else 0.0

    def reserving(self, room: StairRoom) -> Design:
        """This design with ``room`` kept for the steps: the rear standoff
        raised to ``room.court_ft`` and the room recorded for the fit and the
        drawing. The key is unchanged (the same building)."""
        gap = max(self.parking.building_gap_ft, room.court_ft)
        parking = self.parking.model_copy(update={"building_gap_ft": gap})
        return self.model_copy(update={"stairs": room, "parking": parking})

    def oriented(
        self, *, axis_required: bool = False
    ) -> tuple[tuple[Orientation, float, float], ...]:
        """(orientation, width, depth) triples the fit stage should try.

        A square footprint yields one entry: rotating it produces the same
        rectangle, and testing it twice would double-count a lot's fit.
        ``axis_required`` is the zoning case where the building must face the
        street, which halves the orientations rather than changing them.
        """
        w, d = self.footprint.width_ft, self.footprint.depth_ft
        first = (Orientation.width_facing, w, d)
        if axis_required or w == d:
            return (first,)
        return (first, (Orientation.depth_facing, d, w))


class CatalogError(Exception):
    """One or more designs failed to load. Reports every problem at once."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("\n".join(f"- {p}" for p in problems))


class DesignCatalog:
    """Loaded designs, keyed ``id@version``."""

    def __init__(self, designs: Iterable[Design]) -> None:
        self._by_key: dict[str, Design] = {}
        for d in designs:
            if d.key in self._by_key:
                raise CatalogError([f"duplicate design {d.key} — bump version instead of editing"])
            self._by_key[d.key] = d

    def __len__(self) -> int:
        return len(self._by_key)

    def __iter__(self) -> Iterator[Design]:
        return iter(sorted(self._by_key.values(), key=lambda d: (d.id, d.version)))

    def __contains__(self, key: object) -> bool:
        return key in self._by_key

    def get(self, key: str) -> Design:
        """Look up by ``id@version``, failing loudly.

        A result row naming a design the catalog cannot produce is unreadable,
        so a miss is an error rather than None.
        """
        try:
            return self._by_key[key]
        except KeyError:
            raise KeyError(
                f"unknown design {key!r} — expected id@version, one of {sorted(self._by_key)}"
            ) from None

    def latest(self, design_id: str) -> Design:
        """Highest version of one design id."""
        matches = [d for d in self._by_key.values() if d.id == design_id]
        if not matches:
            raise KeyError(f"no design with id {design_id!r}")
        return max(matches, key=lambda d: d.version)

    def active(self) -> list[Design]:
        """Designs new runs evaluate. Archived ones stay loadable, not run."""
        return [d for d in self if d.status is DesignStatus.active]


def load_catalog(root: Path | None = None, *, strict: bool = True) -> DesignCatalog:
    """Load every ``*.yaml`` under the pods directory.

    Accumulates problems rather than failing on the first one — a rejected
    catalog should report all of its errors in a single pass.
    """
    root = root or CATALOG_ROOT
    problems: list[str] = []
    designs: list[Design] = []

    for path in sorted(root.rglob("*.yaml")):
        try:
            raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            problems.append(f"{path.name}: invalid YAML — {exc}")
            continue
        if not isinstance(raw, dict):
            problems.append(f"{path.name}: expected a mapping, got {type(raw).__name__}")
            continue
        raw.setdefault("id", path.stem)
        try:
            designs.append(Design(**raw))
        except Exception as exc:  # pydantic ValidationError and friends
            problems.append(f"{path.name}: {exc}")

    seen: set[str] = set()
    for d in designs:
        if d.key in seen:
            problems.append(f"duplicate design {d.key} — bump version instead of editing")
        seen.add(d.key)

    if problems and strict:
        raise CatalogError(problems)

    # Non-strict keeps the first of a duplicate pair so a partial catalog still
    # loads for inspection; strict mode has already refused it above.
    unique: dict[str, Design] = {}
    for d in designs:
        unique.setdefault(d.key, d)
    return DesignCatalog(unique.values())
