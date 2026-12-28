"""A drive let into the side yard its code is silent on, at a set distance off
the line (FOLLOWUPS 351; Steph 2026-12-27, unincorporated Clackamas County),
and in every other silent code a plan clear of that yard (FOLLOWUPS 564).

The county's zoning code says neither yes nor no to a driveway in a side
setback, so a plan that needs one was YELLOW. Steph said yes to the drive. How
near the line it may come is the county's own printed figure for a driveway,
2 ft (``flats/config/driveway_lot_line.yaml``), and the plan takes the widest
of the distances in ``flats/config/side_yard_silent.yaml`` it can: clear of the
side yard, then 3 ft, then 2 ft.

The yes is the drive's alone. The parking stalls and the ground cars turn on
stay out of the side yard, so the row begins at the setback line with the drive
standing outside it, and the car is asked that turn
(:attr:`flats.score.turns.Shape.inset_ft`), not the one of a court flush with
its drive.

The lot is screened as it always was, and only its answer is asked: a lot held
for the silence, or for a drive drawn too near the line, is screened again the
whole way with its drive kept each distance off (:class:`LaneAt`), and takes
the first that is GREEN. A GREEN drawn in the side yard is asked the same, for
the plan furthest off the line. A lot none of them opens keeps its colour: a
yes to the drive says nothing of a plan whose parking needs the yard as well. A
plan RED at a distance is no reason to turn a lot RED, for it narrows what the
screen already let the lot have.

Not asked in the county: a corner lot (no drive is let into its side yard), and
a zone whose code prints a planted strip along the lot line, which the drive
must keep already. Nor anywhere a lot already RED, for keeping the drive further
off gives it no room it did not have.

**Everywhere else a code is silent** (FOLLOWUPS 564) nobody has said yes, and a
lot that fits only with its drive or parking in the side yard stays YELLOW. That
is asked early, of one fit: a lot held then is never tried with the building
turned, its street door at the end, or stood elsewhere, which may keep out of
the yard. So a lot held for the silence is screened again the whole way with the
drive and the parking both kept out of the side yard -- the first of the
county's distances and no other -- and takes that plan where it is GREEN, or
where the silence was all it answers. The drive is measured as drawn, all the way to
the street (:func:`drive_clear`), so it leans on nothing the code does not say.

Every plan left standing its drive in the side yard says how far off the line
it is, for the county to confirm at permit (:data:`FLAG`; the colour does not
move)."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.fit.searches import Work
from flats.ingest import held_plan
from flats.score import flags as flag_plan
from flats.score.paper import lot_line_buffer_ft, side_yard_gaps, side_yard_mode

FLAG = "DRIVE-IN-SIDE-YARD"
#: What a lot that fits only by the side yard its code is silent on is held for.
SILENT = "SIDE-YARD-PARKING-SILENT"
#: What asks for the drive to be stood further off.
ASKED = frozenset({SILENT, "ACCESS-DRIVEWAY-LOT-LINE"})
#: How far a drawn court may come inside the setback line, feet: the drawing's
#: own rounding.
TOL_FT = 0.1


def _side_ft(rules: Any) -> float | None:
    """The side setback, where one figure is stated for each side."""
    side = rules.get("setback_side_ft")
    if isinstance(side, bool) or not isinstance(side, (int, float)) or rules.get("setback_side_total_ft") is not None:
        return None
    return float(side)


class LaneAt:
    """``rules`` with the drive kept ``gap_ft`` off the side lines where the
    code is silent on a drive in the side yard, and the parking out of that yard:
    every resolution the screen asks for on the way comes back with it. At the
    side setback or past it, the drive is out of the yard too."""

    def __init__(self, rules: Any, gap_ft: float) -> None:
        self._rules = rules
        self._gap_ft = gap_ft

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        from flats.score import screen

        got = self._rules.resolve(*args, **kwargs)
        side = _side_ft(got)
        if side is None:
            return got
        if str(got.jurisdiction) not in side_yard_gaps():
            # Nobody's yes: out of the yard, or as the code is read.
            return screen._with_side_yard_mode(got, "none") if self._gap_ft >= side else got
        clear = self._gap_ft >= side or side_yard_mode(got) == "none" or lot_line_buffer_ft(got) > 0
        got = screen._with_side_yard_mode(got, "none" if clear else "lane")
        return dataclasses.replace(got, lane_gap_ft=min(self._gap_ft, side))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def _again(lot: Any, gap_ft: float) -> Any:
    """``lot``, in each of its readings, with nothing held from the screen
    before and a share of the searching of its own."""
    work = Work()

    def one(x: Any) -> Any:
        return dataclasses.replace(x, searches=x.searches.afresh("lane at", gap_ft, work=work))

    return dataclasses.replace(one(lot), second=lot.second and one(lot.second))


def _holds(s: Any) -> frozenset[str]:
    """What holds ``s`` at YELLOW."""
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    return frozenset(
        f.code for x in (s.screening, s.signed) for f in x.flags if flag_plan.severity_of(f, reg) >= at
    )


def _side_lines(s: Any) -> list[Any]:
    from shapely.geometry import LineString

    from flats.geom.edges import EdgeClass

    edges = getattr(s.lot, "edges", None)
    return [
        LineString(((e.x1, e.y1), (e.x2, e.y2)))
        for e in (edges.edges if edges is not None else ())
        if e.cls is EdgeClass.side and not e.alley
    ]


def _off_ft(shape: Any, lines: Sequence[Any]) -> float | None:
    return min((shape.distance(line) for line in lines), default=None)


def drawn_off_ft(s: Any) -> float | None:
    """How near a side line the drive ``s`` draws comes, all the way to the
    street, by the best way it could run; None where nothing drawn measures
    it."""
    from flats.ingest import quadfit as q

    plan, lines = s.drawing or {}, _side_lines(s)
    if not plan.get("fits") or not lines:
        return None
    lane = q._ring_poly(plan.get("lane"))
    outs = [off for run in q._run_out(s, plan, route=True) if (off := _off_ft(run, lines)) is not None]
    offs = [*([_off_ft(lane, lines)] if lane is not None else []), *([max(outs)] if outs else [])]
    return min(offs) if offs and outs else None


def court_clear(s: Any) -> bool:
    """Whether the parking ``s`` draws stands out of the side yard."""
    from flats.ingest import quadfit as q

    side, court = _side_ft(s.rules), q._ring_poly((s.drawing or {}).get("court"))
    off = None if court is None else _off_ft(court, _side_lines(s))
    return side is not None and off is not None and off + TOL_FT >= side


def drive_clear(s: Any) -> bool:
    """Whether the drive ``s`` draws stands out of the side yard all the way to
    the street; no where nothing drawn measures it."""
    side, off = _side_ft(s.rules), drawn_off_ft(s)
    return side is not None and off is not None and off + TOL_FT >= side


def noted(s: Any) -> Any:
    """``s`` with a note of how far off the side line its drive stands, where
    that is inside the side yard. The colour does not move."""
    from flats.score.screen import DRIVE_IN_SIDE_YARD

    side, off = _side_ft(s.rules), drawn_off_ft(s)
    if side is None or off is None or off + TOL_FT >= side:
        return s
    ruling = side_yard_gaps()[str(s.rules.jurisdiction)][1]
    flag = flag_plan.Flag(
        FLAG, flag_plan.LOT, DRIVE_IN_SIDE_YARD,
        source=(
            f"the driveway stands {off:.1f} ft off the side lot line, inside the {side:g} ft side yard; the county's code "
            f"does not say whether it may, so confirm it with the county at permit -- {ruling}"
        ),
    )

    def add(x: Any) -> Any:
        return x if any(f.code == FLAG for f in x.flags) else dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def _answered(s: Any) -> bool:
    """Whether a ruling lets the drive into the side yard of ``s``'s place."""
    return str(getattr(s.rules, "jurisdiction", "")) in side_yard_gaps()


def _asks(s: Any, in_yard: Callable[[Any], bool]) -> bool:
    """Whether ``s`` is an answer another distance may better."""
    if not held_plan.rank(s) or _side_ft(s.rules) is None:
        return False
    if not _answered(s):
        return held_plan.rank(s) != held_plan.GREEN and SILENT in _holds(s)
    if s.lot.facts.corner or lot_line_buffer_ft(s.rules) > 0:
        return False
    if held_plan.rank(s) == held_plan.GREEN:
        return in_yard(s)
    return bool(ASKED & {f.code for x in (s.screening, s.signed) for f in x.flags})


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any, float], Any | None],
    in_yard: Callable[[Any], bool],
) -> list[Any]:
    """``got``, the lot's finished answers, each with its drive as far off the
    side line as a plan that passes stands it (module docstring). ``again``
    screens one design the whole way with the drive that far off
    (:class:`LaneAt`); ``in_yard``: whether a GREEN's plan may stand in the
    side yard."""

    def one(s: Any) -> Any:
        if not _asks(s, in_yard):
            return s
        green, answered = held_plan.rank(s) == held_plan.GREEN, _answered(s)
        design = next((d for d in designs if d.key == s.design.key), s.design)
        side = _side_ft(s.rules)
        kept, holds = None, _holds(s)
        gaps = side_yard_gaps()[str(s.rules.jurisdiction)][0] if answered else ()
        for gap in (side, *(g for g in gaps if g < side)):
            found = again(_again(lot, gap), design, gap)
            if found is None or not held_plan.rank(found) or not court_clear(found):
                continue
            if not answered and not drive_clear(found):
                continue
            if held_plan.rank(found) == held_plan.GREEN:
                return noted(found) if answered else found
            # Held for something else alone: the silence is answered.
            asked = ASKED if answered else {SILENT}
            if not green and kept is None and _holds(found) < holds and not asked & _holds(found):
                kept = found
        if kept is not None:
            return noted(kept) if answered else kept
        return noted(s) if green else s

    return [one(s) for s in got]


__all__ = ["ASKED", "FLAG", "LaneAt", "checked", "court_clear", "drawn_off_ft", "drive_clear", "noted"]
