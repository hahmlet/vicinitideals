"""Whether a plan drawn with the standard building could be the side-door one, as it
stands (FOLLOWUPS 187).

The two cover the same ground, so a plan short of window on home 1's end may be
answered by the building with a front door and three windows there (Steph,
2026-12-27: "Side door entrance is approved."). But the screen tried that building
only on lots with no GREEN without it, so nobody has measured the steps at that door
on any other. A lot kept GREEN by it rests on them, so they are read here, at the
assign step, off the drawing and the ground, by the checks the screen itself uses
(:func:`flats.ingest.foundation_cap.facts_for`): within six steps, on the lot, clear
of the parking, the lane and the drawn drive, and only where the place lets steps
stand in a street yard (``flats/config/step_projections.yaml``). Every door that is
left stays where it was measured. What cannot be read is not shown.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from flats.foundation.frame import Frame
from flats.geom import others_way

#: Reads one plan: its frame, assign row, the lot's ring of lines (``edges_json``)
#: and its street lines in; "" where the end door is shown to work, else why not.
Swap = Callable[[Frame, Mapping[str, Any], Sequence[Sequence[Any]], Sequence[tuple[float, float, float, float]]], str]

UNREAD = "the ground at that door was not read"
#: A setback no yard comes near, ft: what a rule leaves of it says how it is cut.
DEEP_FT = 1000.0


def _poly(ring: Any) -> Any:
    from shapely.geometry import Polygon

    return Polygon(ring).buffer(0) if ring else None


def kept_ft(row: Mapping[str, Any], risers: int) -> float | None:
    """Ft the steps of a door on a street end keep off the street line: the assumed
    utility easement, the sidewalk's, or what the place prints; None where the place
    does not let them through the whole of a front and a street side yard."""
    from flats.foundation import settings
    from flats.rules import step_projections

    s = settings.load()
    seen = json.loads(row.get("observed") or "{}") or {}
    got = step_projections.kept(
        row.get("layer_id"), row.get("zone"), [risers], riser_in=s.riser_in, handrail_risers=s.handrail_risers,
        observed=seen, street_facing=True,
    )
    left = max(got.yard_ft(yard, DEEP_FT) for yard in step_projections.STREET_YARDS)
    if left > DEEP_FT / 10:
        return None
    flags = json.loads(row.get("flags") or "[]") or []
    held = [max(f.get("bounds") or [0.0]) for f in flags if f.get("code") == "UTILITY-EASEMENT-ASSUMED"]
    return max([left, float(row.get("sidewalk_easement_ft") or 0.0), *held])


def yards(
    row: Mapping[str, Any], fr: Frame, edges: Sequence[Sequence[Any]],
    streets: Sequence[tuple[float, float, float, float]], most: int,
) -> dict[int, Any]:
    """The ground steps of each count up to ``most`` may stand on: where the building
    itself may, and, where the place lets steps into a street yard, the lot to the
    street line, no nearer any other line than the building already is."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union

    drawing = json.loads(row.get("drawing") or "{}") or {}
    lot = _poly([(e[0], e[1]) for e in edges])
    own = unary_union([_poly(p) for p in drawing.get("envelope") or ()])
    building = Polygon([fr.fl, fr.fr, fr.br, fr.bl])
    line = {tuple(s) for s in streets}
    others = [LineString([e[:2], e[2:4]]) for e in edges if tuple(e[:4]) not in line]
    kept = [o.buffer(d) for o in others if (d := building.distance(o) - 0.05) > 0]
    open_yard = lot.difference(unary_union(kept)) if kept else lot
    # Nothing stands on somebody else's road or only driveway (FOLLOWUPS 578).
    way = others_way.own_ground(row.get("TLID"), lot)
    if way is not None:
        open_yard, own = open_yard.difference(way), own.difference(way)
    out = {0: own}
    for risers in range(1, most + 1):
        off = kept_ft(row, risers)
        if off is None:
            out[risers] = own
            continue
        ground = open_yard
        if off > 0:
            ground = ground.difference(unary_union([LineString([s[:2], s[2:]]).buffer(off) for s in streets]))
        out[risers] = unary_union([own, ground])
    return out


def reader(terrain: Any) -> Swap:
    """:data:`Swap` off the bridge run's elevation models."""
    from flats.foundation import cap as caps
    from flats.foundation import settings
    from flats.ingest import foundation_cap

    s = settings.end_door()

    def read(
        fr: Frame, row: Mapping[str, Any], edges: Sequence[Sequence[Any]],
        streets: Sequence[tuple[float, float, float, float]],
    ) -> str:
        cap = json.loads(row.get("foundation_cap") or "{}") or {}
        if cap.get("lowered"):
            return "its floor is set lower into the slope, and that door was not measured there"
        drawing = json.loads(row.get("drawing") or "{}") or {}
        lot = _poly([(e[0], e[1]) for e in edges])
        size = math.dist(fr.fl, fr.fr)
        end = (fr.fl[0] - fr.fr[0]) / size, (fr.fl[1] - fr.fr[1]) / size
        drive = _poly(drawing.get("drive"))
        ground = yards(row, fr, edges, streets, s.cap_risers)
        facts = foundation_cap.facts_for(
            drawing, terrain=terrain, streets=tuple(streets), lot=lot, required=True,
            classes=(cap.get("ground_class"), cap.get("alt_ground_class")), end=end,
            standoff_ft=float((cap.get("stair_room") or {}).get("standoff_ft") or 0.0),
            yards=ground, yards_key=("swap", *(shape.wkb for shape in ground.values())),
            yard_rule="swap", others=others_way.own_ground(row.get("TLID"), lot),
            drive=None if drive is None else lambda _steps: (drive, 0.0),
            drive_key=json.dumps(drawing.get("drive")),
        )
        if facts is None or facts["state"] == foundation_cap.UNMEASURED:
            return UNREAD
        if facts["state"] not in (caps.FITS, caps.CLOSE):
            return "a door would stand more than six steps up"
        if str(facts.get("best"))[:1] != str(cap.get("best"))[:1]:
            return "the building would need another floor height"
        room = facts["stair_room"]
        here = [h for h in (*room["hits"], *room.get("tight", ())) if "street end" in h["door"]]
        if here:
            hit = max(here, key=lambda h: h["by_ft"])
            steps = "one step runs" if hit["risers"] == 1 else f"{hit['risers']} steps run"
            if hit.get(foundation_cap.OTHERS):
                return f"that door's {steps} {hit['by_ft']:g} ft out on somebody else's road or driveway"
            return f"that door's {steps} {hit['by_ft']:g} ft into the {hit['hits']}"
        return ""

    return read


__all__ = ["Swap", "UNREAD", "kept_ft", "reader", "yards"]
