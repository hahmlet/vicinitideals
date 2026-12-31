"""The screen's last try: an end-on building with its cars along or at the end
of the drive (FOLLOWUPS 660).

Asked only of a plan RED for want of room, after every other plan has been
tried, so a lot any other plan passes keeps it and no GREEN or YELLOW moves.
The lot is screened again whole with each car park (:mod:`flats.score.
drive_parking`), every check any plan answers, and the best answer not RED is
taken. A plan is kept only as drawn: fitting, its whole paving on the lot.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any, Callable, Sequence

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
#: A side line shorter than this says nothing about the way the lot runs.
SIDE_FT = 20.0

_RANK = {flag_plan.Colour.green: 2, flag_plan.Colour.yellow: 1}


def _rank(s: Any) -> int:
    return _RANK.get(s.signed.colour, 0)


def asks(lot: Any, s: Any) -> bool:
    """Whether ``s`` is RED for want of room in a place read for these."""
    return (
        s.signed.colour is flag_plan.Colour.red
        and s.design.parking.drive_court is None
        and s.rules is not None
        and s.rules.jurisdiction in drive_parking.PLACES
        and any(b.check in ("fit_ft", "fit_across_ft") for b in s.signed.binds)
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


def stands(s: Any) -> bool:
    """Whether ``s`` draws one of these car parks, fitting, its building, its
    paving and its drive all on the lot."""
    from shapely.geometry import Polygon

    d = s.drawing or {}
    if s.fit is None or not s.fit.beside or not d.get("fits") or not d.get("court"):
        return False
    lot = s.lot.lot_geom
    if lot is None:
        return False
    around = lot.buffer(OFF_FT, join_style="mitre")
    return all(around.contains(Polygon(d[k]).buffer(-0.05)) for k in ("building", "court", "lane") if d.get(k))


def checked(lot: Any, designs: Sequence[Any], got: Sequence[Any], *, again: Callable[[Any, Any], Any | None]) -> list[Any]:
    """``got``, each RED plan of :func:`asks` with its last try."""
    out = list(got)
    if not ON:
        return out
    for i, (design, s) in enumerate(zip(designs, out, strict=True)):
        if design.parking.drive_court is not None or not asks(lot, s):
            continue
        best = s
        for asked, court in drive_parking.asked(design):
            if not drive_parking.worth(court, lot.facts.lot_width_ft) or drive_parking.court_for(asked, s.rules) is None:
                continue
            alt = again(lot, asked)
            if alt is None or _rank(alt) <= _rank(best) or not stands(alt):
                continue
            best = _noted(alt, court.kind)
            if asked.parking.drive_walk:
                best = _noted(best, WALK)
            if _rank(best) == 2:
                break
        out[i] = best
    return out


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
