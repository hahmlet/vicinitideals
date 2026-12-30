"""The stalls that back into an alley stood at the alley, not off it
(FOLLOWUPS 597).

Where the alley is the parking's aisle (rulings.yaml
``2026-09-13-portland-alley-is-aisle``) the screen stands the stalls 5 ft
behind the building, wherever the building stands, and paves the ground
behind the whole row on to the alley (:mod:`flats.ingest.alley_apron`): 108 ft
of it on one GREEN of rel39, and more than 28 ft on 180. Nobody would build
that. The same four stalls at the alley's line need none of it.

So the row is moved straight back over the paving already drawn until its far
edge meets the alley's line. **No car is asked anything new:** each still backs
straight out of its stall with the same 20 ft from the stall's end to the far
side of the alley (``portland/33.266/33.266.130.txt#L99-L101``), over the same
ground. All the moved plan paves, the old one paved too, so nothing the paving
took from the outdoor area, the planted ground, a yard or a door's steps can
grow; where the line runs at a slant the wedge left is still paved.

Portland alone, whose text was read for it: no yard of a one to four home site
is barred to parking but those along its streets
(``portland/33.266/33.266.120.txt#L13-L34``), and no setback is owed from an
alley's line (``portland/33.110/33.110.220.txt#L88``). A zone that keeps a strip
between parking and the lot's lines is left alone.

What the ground under the stalls changes is asked again: how much it falls,
under the building and them together and under them alone, the ground too steep
or taken by an overlay, and every reading of where parking and a drive may
stand. A plan that is worse on any of them stays where it was.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable
from typing import Any

from shapely.geometry import Polygon

from flats.fit import kept_plan
from flats.fit.slope import load_rules as slope_rules
from flats.ingest import alley_apron, ground_barred, side_drive
from flats.ingest.place_read import STRIP_ROUTE_KEY
from flats.score.paper import lot_line_buffer_ft

LAYER = "or/multnomah/portland"
#: Marks a drawing whose row was moved, with how far, feet.
KEY = "row_at_alley_ft"


def _deep_ft(s: Any) -> float | None:
    """How deep the ground four stalls and what their cars lack of the alley
    take is: the charged court without its clear strip off the building."""
    from flats.ingest import quadfit as q
    from flats.score import paper

    alley = s.lot.facts.alley
    if s.fit.column:
        return paper.side_column_across(s.design, s.rules, alley)
    depth, _ = paper.court_depth(s.design, s.rules, alley, corner=s.lot.facts.corner, fix=q._fix(s.fit))
    return depth - side_drive._aisle_reads(s)[0]


def stands(s: Any, lot: Any) -> list[dict[str, Any]]:
    """``s``'s drawing with its row at the alley's line, for each place the row
    may stand along its court (:func:`flats.ingest.alley_apron.places`)."""
    drawing = s.drawing or {}
    rings = alley_apron.places(s, lot)
    deep = _deep_ft(s) if rings else None
    court = kept_plan.polygon(drawing.get("court"))
    if not deep or court is None or lot_line_buffer_ft(s.rules):
        return []
    out = []
    for ring in rings:
        (ax, ay), (bx, by) = ring[0], ring[-2]
        wide = math.dist((ax, ay), (bx, by))
        ux, uy = (bx - ax) / wide, (by - ay) / wide
        nx, ny = -uy, ux
        far = [(x - ax) * nx + (y - ay) * ny for x, y in ring[1:-2]]
        if sum(far) < 0:
            nx, ny, far = -nx, -ny, [-f for f in far]
        by_ft = min(far)
        if by_ft <= alley_apron.ON_LINE_FT:
            continue

        def at(across: float, up: float) -> list[float]:
            return [round(ax + ux * across + nx * up, 1), round(ay + uy * across + ny * up, 1)]

        near = by_ft - deep
        row = [at(0.0, near), at(wide, near), at(wide, by_ft), at(0.0, by_ft), at(0.0, near)]
        # Nothing but what the plan paves already: its court, and the way out.
        if Polygon(row).difference(court.union(Polygon(ring)).buffer(0.2)).area > side_drive.GRAZE_SQFT:
            continue
        # Its cars come in by no other ground than what was behind them.
        kept = {k: v for k, v in drawing.items() if k not in (side_drive.KEY, STRIP_ROUTE_KEY)}
        out.append({**kept, "court": row, KEY: round(by_ft, 1)})
    return out


def _falls(s: Any, drawing: dict[str, Any], terrain: Any) -> dict[str, Any] | None:
    """The fall across the building and the moved row, as ``s``'s facts hold
    it; None where it, or the row's own, is over what a GREEN lets."""
    ruled, (building, row) = slope_rules(), (kept_plan.polygon(drawing[k]) for k in ("building", "court"))
    both, own = terrain.grade([building, row]), terrain.grade([row])
    if any(g is None or ruled.band(float(g.pct), g.source) != "green" for g in (both, own)):
        return None
    return {"site_grade_pct": float(both.pct), "site_grade_source": both.source}


def moved(
    s: Any, lot: Any, terrain: Any, *, clear: Callable[[Any, Any], bool], reads: Callable[[Any], Any]
) -> Any:
    """``s`` with its row at the alley's line, or as it came where it stands
    there, is RED, or no place there reads as well (module docstring).
    ``clear``: whether a plan clears what is read off its drawing alone;
    ``reads``: the later checks on where its drive and parking stand."""
    from flats.ingest import quadfit as q

    here = s.screened_on or lot
    facts = s.facts
    if lot.layer_id != LAYER or s.signed.binds or facts is None or (s.drawing or {}).get("court_shape") == "L":
        return s
    if ((s.drawing or {}).get(STRIP_ROUTE_KEY) or {}).get(alley_apron.COUNTED):
        return s  # its figures already give this paving: moved, they would be wrong
    measured = facts.site_grade_tried and terrain is not None
    if measured and (
        facts.site_grade_pct is None or slope_rules().band(facts.site_grade_pct, facts.site_grade_source or "") != "green"
    ):
        return s  # already asked about its slope: not moved to another ground
    ways = stands(s, here)
    if not ways:
        return s
    was, stood, asked = q._shown_green(s), clear(s, here), None
    for drawing in ways:
        at = dataclasses.replace(s, drawing=drawing)
        under = _falls(s, drawing, terrain) if measured else {}
        if under is None or ground_barred.over(at, here) or q.court_off_stretch(at):
            continue
        at = dataclasses.replace(at, facts=dataclasses.replace(facts, **under))
        at = alley_apron.drawn(at, here, lambda way: not alley_apron.ground_kept(way, here)) or at
        if alley_apron.ground_kept(at, here) and alley_apron.places(at, here) is not None:
            continue
        if stood and not clear(at, here):
            continue
        if asked is None:
            asked = _asked(reads(s))
        got = reads(at)
        if _asked(got) <= asked and (not was or q._shown_green(got)):
            return at
    return s


def _asked(s: Any) -> frozenset[Any]:
    """What a plan is held on or misses."""
    return frozenset((*s.signed.reasons, *s.screening.reasons, *(b.check for b in s.signed.binds)))


__all__ = ["KEY", "LAYER", "moved", "stands"]
