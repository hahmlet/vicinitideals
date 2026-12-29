"""Where a drive narrower than the aisle may meet the end of a court, and how
it must widen there (FOLLOWUPS 385).

A court reached straight off a street -- a corner's side street, or any the
court opens on where its lane reaches none -- has no lane to turn out of: its
aisle runs out of the court's end, and the turning ledger that says a car can use every stall
(:mod:`flats.score.turns`) took it aisle-wide for
:data:`flats.fit.turning.END_RUN_FT` past the row. The drive drawn there is
the code's drive, 12 ft in most places. Where the court is drawn no longer
than its row, the first stall stands at the drive's own mouth, and the car
that used it on the wide run cannot always use it off the narrow one.

:func:`needs` reads what the plan's court asks, and :meth:`Needs.openings`
answers for a drawn court the places its drive may stand: those
:mod:`flats.score.drive_mouth` found every stall usable from, each with how
far it widens to the aisle's whole width as it meets the court. Every fix of
the court the drawing holds is asked about, and the stalls on either side of
the aisle.

The widening is paving on the lot, so it is held to what the code says of
paving there (:meth:`Needs.paves`): the share of the yard it crosses, the
drive's share of the frontage, and what the plan has to spare of the lot's
open space, landscaping and impervious cover. And it is parking ground where
it stands (:class:`KeptOff`): out of the strip the code keeps parking off a
street by, and no nearer any other lot line than the court or the yard there.
At the street the drive is no wider than it was.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from typing import Any

from shapely.geometry import LineString

from flats.fit import end_bend
from flats.fit.turning import END_RUN_FT
from flats.geom import lot_line_buffer
from flats.geom.edges import EdgeClass
from flats.score import drive_mouth
from flats.score.paper import court_across, lot_line_buffer_ft, side_court
from flats.score.turns import Fix, Shape, Unsearched, fixes

Line = tuple[float, float, float, float]

#: A drawn court is rounded to a tenth of a foot and found on a half-foot grid.
TOL_FT = 0.6
#: And its rings to a tenth.
DRAWN_FT = 0.1
#: The shares of a street's yard a drive may pave, and the drive's share of
#: the street's own length.
SIDE_YARD, FRONT_YARD = "parking_side_street_yard_max_pct", "parking_front_yard_max_pct"
FRONTAGE = "driveway_max_frontage_pct"
#: The checks more paving uses up: those read as a share of the lot, and the one in square feet.
SHARES = frozenset({"landscaped_pct", "open_space_pct", "impervious_pct"})
AREA = "open_space_sqft"


@dataclasses.dataclass(frozen=True, slots=True)
class Opening:
    """One place a drive may meet the court, in feet across the court's
    depth from its edge by the building: the aisle ``lo .. hi``, the drive's
    near edge at ``start``, and the last ``flare_ft`` of the drive widening
    from its own width to the aisle's."""

    lo: float
    hi: float
    start: float
    flare_ft: float


@dataclasses.dataclass(frozen=True, slots=True)
class Needs:
    """What a plan's end-fed court asks of its drive, and what the lot has to
    spare for it (module docstring)."""

    shape: Shape
    #: Each stall along the row, any planting between stalls counted, and the
    #: row's planted ends, both together.
    pitch_ft: float
    ends_ft: float
    fixes: tuple[Fix, ...]
    gap_ft: float
    #: (:data:`SIDE_YARD`, :data:`FRONT_YARD`, :data:`FRONTAGE`), None unstated.
    caps_pct: tuple[float | None, float | None, float | None]
    side_lines: frozenset[Line]
    #: Paving the plan may still add, square feet.
    spare_sqft: float
    #: Whether the plan stands its stalls against the building, for its steps
    #: (:func:`by_wall`): the one arrangement then asked about.
    by_wall: bool = False

    def openings(self, length_ft: float, depth_ft: float, width_ft: float) -> tuple[Opening, ...] | None:
        """The places a drive ``width_ft`` wide may meet a court drawn
        ``length_ft`` along its row and ``depth_ft`` deep, the least widened
        first; None where the drive is as wide as the aisle and any place
        serves. Aisle-wide ground past the row is room already widened: a
        court long enough asks only that the drive stand where it was found
        to serve."""
        found: list[Opening] = []
        deep = self.shape.stall_d_ft
        for fix in self.fixes:
            aisle = self.shape.aisle_ft + fix.aisle_ft
            row = self.shape.stalls * (self.pitch_ft + fix.stall_ft) + fix.dead_end_ft + self.ends_ft
            if row > length_ft + TOL_FT or self.gap_ft + deep + aisle > depth_ft + TOL_FT:
                continue
            if width_ft >= aisle:
                # (Any place would do, but not the one arrangement asked for.)
                return () if self.by_wall else None
            # The aisle runs past the planted end nearest the street too.
            room = max(0.0, length_ft - row) + self.ends_ft / 2
            key = (float(self.shape.stalls), self.shape.stall_w_ft + fix.stall_ft, deep, aisle, fix.dead_end_ft)
            # The stalls past the aisle, or between it and the building.
            past, by = depth_ft - deep - aisle, min(self.gap_ft + deep, depth_ft - aisle)
            for drive in drive_mouth.passing(key):
                if drive.drive_ft > width_ft:
                    continue
                # A wider drive that holds the one asked about.
                off = drive.offset_ft + (drive.drive_ft - width_ft) / 2
                off = min(max(off, 0.0), aisle - width_ft)
                flare = max(0.0, drive.flare_ft - room)
                if not self.by_wall:
                    found.append(Opening(past, past + aisle, past + off, flare))
                found.append(Opening(by, by + aisle, by + aisle - off - width_ft, flare))
        return tuple(sorted(dict.fromkeys(found), key=lambda o: o.flare_ft))

    def rows(self, length_ft: float, depth_ft: float) -> tuple[end_bend.Row, ...]:
        """Each way a court drawn ``length_ft`` along its row and ``depth_ft``
        deep may hold its cars, as :meth:`openings` reads it, the row against
        the court's far end."""
        found = []
        deep = self.shape.stall_d_ft
        for fix in self.fixes:
            aisle, pitch = self.shape.aisle_ft + fix.aisle_ft, self.pitch_ft + fix.stall_ft
            row = self.shape.stalls * pitch + fix.dead_end_ft + self.ends_ft
            if row > length_ft + TOL_FT or self.gap_ft + deep + aisle > depth_ft + TOL_FT:
                continue
            start = max(0.0, length_ft - row) + self.ends_ft / 2
            past, by = depth_ft - deep - aisle, min(self.gap_ft + deep, depth_ft - aisle)
            for lo, over in ((by, False),) if self.by_wall else ((past, True), (by, False)):
                found.append(
                    end_bend.Row(lo, lo + aisle, over, start, pitch, self.shape.stalls, self.shape.stall_w_ft + fix.stall_ft, deep)
                )
        return tuple(found)

    def runs_on(self, length_ft: float, depth_ft: float) -> bool:
        """Whether a court ``length_ft`` along its row and ``depth_ft`` deep
        runs on past the row as far as the turning ledger's own court does,
        given room to turn it is deep enough for. Never said of a court asked
        for with its stalls against the building: no drive says which side of
        it the aisle meets the street on."""
        return not self.by_wall and any(
            self.gap_ft + self.shape.stall_d_ft + self.shape.aisle_ft + fix.aisle_ft <= depth_ft + TOL_FT
            and length_ft - self.shape.stalls * (self.pitch_ft + fix.stall_ft) - fix.dead_end_ft - self.ends_ft / 2 >= END_RUN_FT
            for fix in self.fixes
        )

    def paves(self, opening: Opening, width_ft: float, length_ft: float, street: Sequence[Line]) -> bool:
        """Whether the code lets the drive widen as ``opening`` asks, over a
        run of ``length_ft`` to ``street`` (module docstring)."""
        if not opening.flare_ft:
            return True
        aisle = opening.hi - opening.lo
        extra = (aisle - width_ft) / 2 * opening.flare_ft
        run = sum(math.hypot(x2 - x1, y2 - y1) for x1, y1, x2, y2 in street)
        side, front, share = self.caps_pct
        yard = side if any(line in self.side_lines for line in street) else front
        if yard is not None and width_ft + extra / max(length_ft, opening.flare_ft) > yard / 100.0 * run:
            return False
        if share is not None and aisle > share / 100.0 * run:
            return False
        return extra <= self.spare_sqft


@dataclasses.dataclass(frozen=True, slots=True)
class KeptOff:
    """Where no drive may widen on a lot: what the ground past the drive's own
    width is measured to."""

    #: Each reading of which street is the front: the street lines parking
    #: stands back from and how far (:func:`flats.ingest.quadfit.
    #: street_setback_readings`), as the court is held, but for a street whose
    #: yard the code states a share of for vehicles: there the share governs.
    streets: tuple[tuple[tuple[float, float, float, float, float], ...], ...]
    #: Every lot line no car comes in from, and the widest yard, strip or
    #: buffer the lot owes along any.
    lines: tuple[Line, ...]
    yard_ft: float

    def clear(self, widening: Any, court: Any) -> bool:
        """Whether ``widening``, the paving either side of the drive, may
        stand where it does beside ``court``."""
        if self.streets and all(
            any(widening.distance(LineString((r[:2], r[2:4]))) < r[4] - DRAWN_FT for r in lines) for lines in self.streets
        ):
            return False
        return all(
            widening.distance(at) >= min(court.distance(at), self.yard_ft) - DRAWN_FT
            for at in (LineString((line[:2], line[2:])) for line in self.lines)
        )


def kept_off(s: Any) -> KeptOff:
    """:class:`KeptOff` of ``s``'s lot."""
    from flats.ingest import quadfit as q

    edges = s.lot.edges.edges if s.lot.edges is not None else ()
    side, front, _ = _caps(s)
    sides = {_line(e) for e in edges if e.cls is EdgeClass.street_side}
    place = lot_line_buffer.places().get(s.lot.layer_id or "")
    if place is not None and place.zones and s.lot.zone not in place.zones:
        place = None
    yards = [_number(s.rules.get(k)) or 0.0 for k in ("setback_side_ft", "setback_rear_ft")]
    return KeptOff(
        streets=tuple(
            tuple(r for r in lines if (side if r[:4] in sides else front) is None)
            for lines in q.street_setback_readings(s)
        ),
        lines=tuple(_line(e) for e in edges if e.cls in (EdgeClass.side, EdgeClass.rear) and not e.alley),
        yard_ft=max(*yards, lot_line_buffer_ft(s.rules), 0.0 if place is None else place.width_ft),
    )


def _line(e: Any) -> Line:
    return (e.x1, e.y1, e.x2, e.y2)


def _caps(s: Any) -> tuple[float | None, float | None, float | None]:
    side, front, share = (
        None if k in s.rules.exempted else _number(s.rules.get(k)) for k in (SIDE_YARD, FRONT_YARD, FRONTAGE)
    )
    return side, front, share


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def by_wall(s: Any) -> bool:
    """Whether ``s``'s court beside the building is asked for with its stalls
    against the building (:attr:`flats.designs.model.StairRoom.by_wall`)."""
    room = getattr(s.design, "stairs", None)
    return room is not None and room.by_wall and s.fit is not None and bool(s.fit.beside)


def needs(s: Any, gap_ft: float) -> Needs | None:
    """What ``s``'s court asks of a drive to its end; None where it is not the
    one row behind the building, or beside it (FOLLOWUPS 573: its aisle is fed
    at the end nearest the street). A lane beside the building is no part of the
    court as this drive meets it, and is left out. A court the car was never
    asked about, or cannot use, has no fix and so no place for a drive."""
    facts = s.lot.facts
    if s.lot.edges is None or s.fit is None or s.fit.column or not s.design.parking.parks:
        return None
    if s.fit.beside:
        fix = None if s.fit.court_fix is None else Fix(*s.fit.court_fix)
        court = side_court(
            s.design, s.rules, facts.alley, corner=facts.corner, frontage_ft=facts.cap_frontage_ft, fix=fix
        )
        if court is None or court.turn_shape is None:
            return None
        ends_ft = court_across(s.design, s.rules, facts.alley, corner=facts.corner, turning=False).island_ends_ft
        return Needs(
            shape=court.turn_shape, pitch_ft=court.stall_ft - court.fix.stall_ft, ends_ft=ends_ft,
            # Where the row stands says which ground its cars leave free: the
            # court taken, and no other the drawing would hold.
            fixes=(court.fix,) if by_wall(s) else court.fixes, gap_ft=court.gap_ft, caps_pct=_caps(s),
            side_lines=frozenset(_line(e) for e in s.lot.edges.of_class(EdgeClass.street_side) if not e.alley),
            spare_sqft=_spare_sqft(s), by_wall=by_wall(s),
        )
    across = court_across(s.design, s.rules, facts.alley, corner=facts.corner)
    if not across.stalls or not isinstance(across.turn_shape, Shape):
        return None
    shape = across.turn_shape._replace(lane_ft=0.0, gap_ft=0.0, inset_ft=0.0)
    works = fixes(shape)
    return Needs(
        shape=shape, pitch_ft=across.stall_ft - across.fix.stall_ft, ends_ft=across.island_ends_ft,
        fixes=() if isinstance(works, Unsearched) else tuple(works), gap_ft=gap_ft, caps_pct=_caps(s),
        side_lines=frozenset(_line(e) for e in s.lot.edges.of_class(EdgeClass.street_side) if not e.alley),
        spare_sqft=_spare_sqft(s),
    )


def _spare_sqft(s: Any) -> float:
    """How much more the plan could pave and still pass what it passes."""
    lot = (s.facts or s.lot.facts).lot_sqft
    spare = [
        check.slack * lot / 100.0 if check.check in SHARES else check.slack
        for check in (s.signed.checks if s.signed is not None else ())
        if check.check in SHARES or check.check == AREA
    ]
    return float(math.floor(min(spare, default=math.inf))) if spare else math.inf


__all__ = ["KeptOff", "Needs", "Opening", "by_wall", "kept_off", "needs"]
