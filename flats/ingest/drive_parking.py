"""The screen's last try: an end-on building with its cars along or at the end
of the drive (FOLLOWUPS 660).

Asked only of a plan RED for want of room, after every other plan has been
tried, so a lot any other plan passes keeps it and no GREEN or YELLOW moves;
and only where the place's parking text was read for them
(``flats/config/drive_parking_places.yaml``, FOLLOWUPS 665).
The lot is screened again whole with each car park (:mod:`flats.score.
drive_parking`), every check any plan answers, and the best answer not RED is
taken. A plan is kept only as drawn: fitting, its whole paving on the lot.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any, Callable

from flats.fit import drive_court
from flats.score import drive_parking
from flats.score import flags as flag_plan
from flats.score.screen import CARS_ALONG_DRIVE, CARS_AT_DRIVE_END, RAISED_WALK_DRIVE

ON = True
KEY = "court_kind"
#: The note that the doors on the drive side share one raised walk.
WALK = "walk"
#: By which car park: its flag, its reason, the word the drawing carries.
NOTES: dict[str, tuple[str, str, str | None]] = {
    drive_court.ALONG: ("PARKING-DRIVE-ALONG", CARS_ALONG_DRIVE, "drive_along"),
    WALK: ("RAISED-WALK-DRIVE", RAISED_WALK_DRIVE, None),
    drive_court.END: ("PARKING-DRIVE-END", CARS_AT_DRIVE_END, "drive_end"),
}
SOURCES = {WALK: "one raised walk 3 ft wide along the drive-side wall, a landing at each door, its steps down at the end"}
#: Paving off the lot this small is the line's own error, as the fit's half foot.
OFF_FT = 0.5
#: How far the drive may be drawn off the building's street end.
STARTS_FT = 1.0
#: A side line shorter than this says nothing about the way the lot runs.
SIDE_FT = 20.0

#: What a lot is RED for whichever plan stands on it: more parking is no help,
#: and it is not screened again to find that out (Portland's are, as released).
LOT_ALONE = frozenset({
    "min_lot_area_sqft", "min_lot_width_ft", "min_average_lot_width_ft", "min_frontage_ft", "density_du_per_acre",
    "use", "mapped_open_space", "historic_listed", "public_sewer_service",
})

_RANK = {flag_plan.Colour.green: 2, flag_plan.Colour.yellow: 1}


def _rank(s: Any) -> int:
    return _RANK.get(s.signed.colour, 0)


def asks(lot: Any, s: Any) -> bool:
    """Whether ``s`` is RED for want of room in a place read for these."""
    checks = {b.check for b in s.signed.binds}
    return (
        s.signed.colour is flag_plan.Colour.red
        and s.design.parking.drive_court is None
        and s.rules is not None
        and drive_parking.read_for(s.rules) is not None
        and not checks.isdisjoint(("fit_ft", "fit_across_ft"))
        and (checks.isdisjoint(LOT_ALONE) or s.rules.jurisdiction == drive_parking.PORTLAND)
        and not lot.facts.corner
        and not lot.facts.landlocked
    )


def square_deg(edges: Any, design: Any) -> tuple[float, ...]:
    """The bearings square to the lot's side lines, longest first, for a plan
    of these: its strip runs the whole depth, so a lot leaning off its street
    holds it square to its sides or not at all."""
    from flats.geom.edges import EdgeClass

    if edges is None or design.parking.drive_court is None:
        return ()
    sides = sorted((e for e in edges.of_class(EdgeClass.side) if e.length_ft >= SIDE_FT), key=lambda e: -e.length_ft)
    return tuple(dict.fromkeys((e.bearing_deg + 90.0) % 180.0 for e in sides))


def from_street(drawing: Any, edges: Any) -> bool:
    """Whether the drawn drive starts at the building's street end and the
    court lies in from it: the plan the car was searched in. Laid the other
    way round the drive would come in from the lot behind."""
    from shapely.geometry import LineString, Point, Polygon

    from flats.geom.edges import EdgeClass

    fronts = [LineString([(e.x1, e.y1), (e.x2, e.y2)]) for e in edges.of_class(EdgeClass.front)] if edges else []
    if not fronts or not drawing.get("lane"):
        return False
    ring = list(Polygon(drawing["building"]).exterior.coords)[:4]
    ends = sorted(((ring[i], ring[(i + 1) % 4]) for i in range(4)), key=lambda e: math.dist(*e))[:2]
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in ends]
    street, back = sorted(mids, key=lambda m: min(Point(m).distance(f) for f in fronts))
    long = math.dist(street, back)

    def starts(name: str) -> float:
        return min(sum((p[i] - street[i]) * (back[i] - street[i]) for i in (0, 1)) / long for p in drawing[name])

    return abs(starts("lane")) <= STARTS_FT and starts("court") >= -STARTS_FT


def stands(s: Any) -> bool:
    """Whether ``s`` draws one of these car parks, fitting, its building, its
    paving and its drive all on the lot, the drive in from the street."""
    from shapely.geometry import Polygon

    d = s.drawing or {}
    if s.fit is None or not s.fit.beside or not d.get("fits") or not d.get("court"):
        return False
    lot = s.lot.lot_geom
    if lot is None:
        return False
    if not from_street(d, s.lot.edges):
        return False
    around = lot.buffer(OFF_FT, join_style="mitre")
    return all(around.contains(Polygon(d[k]).buffer(-0.05)) for k in ("building", "court", "lane") if d.get(k))


def checked(s: Any, lot: Any, design: Any, *, again: Callable[[Any, Any], Any | None]) -> Any:
    """``s``, the lot's finished answer, or where :func:`asks` the best answer
    not RED that ``again(lot, design)``, every search there is, finds with one
    of these car parks."""
    if not ON or not asks(lot, s):
        return s
    best = s
    around = drive_parking.yards(s.rules)
    read_665 = s.rules.jurisdiction != drive_parking.PORTLAND
    # Between two streets the turning space behind stands in a front yard, which
    # these places keep parking out of or cap.
    between = lot.facts.through_lot and read_665
    depth, across = lot.facts.lot_depth_ft, lot.facts.lot_width_ft or lot.facts.frontage_ft
    if read_665 and depth is None and across:
        depth = lot.facts.lot_sqft / across  # the code gave nobody a reason to measure it
    for asked, court in drive_parking.asked(design, s.rules, lot.facts.cap_frontage_ft):
        if (between and court.kind == drive_court.ALONG) or not drive_parking.worth(
                court, lot.facts.lot_width_ft, depth, around, lot.facts.frontage_ft if read_665 else None
        ):
            continue
        alt = again(lot, asked)
        if alt is None or _rank(alt) <= _rank(best) or not stands(alt):
            continue
        best = _noted(alt, court.kind)
        if asked.parking.drive_walk:
            best = _noted(best, WALK)
        if _rank(best) == 2:
            break
    return best


def _noted(s: Any, kind: str) -> Any:
    """``s`` with its note, below the yellow line: the colour does not move."""
    code, reason, word = NOTES[kind]
    flag = flag_plan.Flag(code, flag_plan.LOT, reason, source=SOURCES.get(kind, "every car searched in and out, every other stall taken"))

    def ask(x: Any) -> Any:
        return dataclasses.replace(
            x,
            reasons=x.reasons if reason in x.reasons else (*x.reasons, reason),
            flags=x.flags if any(f.code == code for f in x.flags) else (*x.flags, flag),
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed), drawing={**s.drawing, KEY: word} if word else s.drawing)


__all__ = ["KEY", "NOTES", "ON", "asks", "checked", "stands"]
