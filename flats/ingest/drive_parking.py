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

ON = True
FLAG = "PARKING-ALONG-DRIVE"
KEY = "court_kind"
#: Paving off the lot this small is the line's own error, as the fit's half foot.
OFF_FT = 0.5
#: A side line shorter than this says nothing about the way the lot runs.
SIDE_FT = 20.0
#: No lot narrower than this on average is tried: the building's end and the
#: narrowest strip any of these asks, with some to spare for a bent lot.
NARROWEST_FT = 25.0 + 32.0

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
        and (lot.facts.lot_width_ft or math.inf) >= NARROWEST_FT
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
        for kind in drive_parking.KINDS:
            asked = design.model_copy(update={"parking": design.parking.model_copy(update={"drive_court": kind})})
            if drive_parking.court_for(asked, s.rules) is None:
                continue
            alt = again(lot, asked)
            if alt is None or _rank(alt) <= _rank(best) or not stands(alt):
                continue
            best = _noted(alt, kind)
            if _rank(best) == 2:
                break
        out[i] = best
    return out


def _noted(s: Any, kind: str) -> Any:
    drawing = {**s.drawing, KEY: "drive_along" if kind == drive_court.ALONG else "drive_end"}
    return dataclasses.replace(s, drawing=drawing)


__all__ = ["FLAG", "KEY", "ON", "asks", "checked", "stands"]
