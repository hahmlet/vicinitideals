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
open space, landscaping and impervious cover. At the street the drive is no
wider than it was.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from typing import Any

from flats.fit.turning import END_RUN_FT
from flats.geom.edges import EdgeClass
from flats.score import drive_mouth
from flats.score.paper import court_across
from flats.score.turns import Fix, Shape, Unsearched, fixes

Line = tuple[float, float, float, float]

#: A drawn court is rounded to a tenth of a foot and found on a half-foot grid.
TOL_FT = 0.6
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

    def openings(self, length_ft: float, depth_ft: float, width_ft: float) -> tuple[Opening, ...] | None:
        """The places a drive ``width_ft`` wide may meet a court drawn
        ``length_ft`` along its row and ``depth_ft`` deep, the least widened
        first; None where any place along the aisle serves: the drive is as
        wide as the aisle, or the court runs far enough past its row for the
        ledger's own answer to stand."""
        found: list[Opening] = []
        deep = self.shape.stall_d_ft
        for fix in self.fixes:
            aisle = self.shape.aisle_ft + fix.aisle_ft
            row = self.shape.stalls * (self.pitch_ft + fix.stall_ft) + fix.dead_end_ft + self.ends_ft
            if row > length_ft + TOL_FT or self.gap_ft + deep + aisle > depth_ft + TOL_FT:
                continue
            # The aisle runs past the planted end nearest the street too.
            room = max(0.0, length_ft - row) + self.ends_ft / 2
            if width_ft >= aisle or room >= END_RUN_FT:
                return None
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
                found.append(Opening(past, past + aisle, past + off, flare))
                found.append(Opening(by, by + aisle, by + aisle - off - width_ft, flare))
        return tuple(sorted(dict.fromkeys(found), key=lambda o: o.flare_ft))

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


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def needs(s: Any, gap_ft: float) -> Needs | None:
    """What ``s``'s court asks of a drive to its end; None where it is not the
    one row behind the building. A lane beside the building is no part of the
    court as this drive meets it, and is left out. A court the car was never
    asked about, or cannot use, has no fix and so no place for a drive."""
    facts = s.lot.facts
    if s.lot.edges is None or s.fit is None or s.fit.beside or s.fit.column or not s.design.parking.parks:
        return None
    across = court_across(s.design, s.rules, facts.alley, corner=facts.corner)
    if not across.stalls or not isinstance(across.turn_shape, Shape):
        return None
    shape = across.turn_shape._replace(lane_ft=0.0, gap_ft=0.0)
    works = fixes(shape)
    caps = tuple(None if k in s.rules.exempted else _number(s.rules.get(k)) for k in (SIDE_YARD, FRONT_YARD, FRONTAGE))
    return Needs(
        shape=shape, pitch_ft=across.stall_ft - across.fix.stall_ft, ends_ft=across.island_ends_ft,
        fixes=() if isinstance(works, Unsearched) else tuple(works), gap_ft=gap_ft, caps_pct=caps,  # type: ignore[arg-type]
        side_lines=frozenset(
            (e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.of_class(EdgeClass.street_side) if not e.alley
        ),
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


__all__ = ["Needs", "Opening", "needs"]
