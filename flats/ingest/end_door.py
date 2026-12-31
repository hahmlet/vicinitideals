"""The front door on the building's street end, as a plan is drawn (FOLLOWUPS
179; rulings.yaml ``2026-12-27-street-end-front-door``, Steph: "Side door
entrance is approved.").

Where a lot's code makes the main entrance face the street and the building
fits only end-on, home 1's front door stands on the 25 ft end wall toward that
street, and the other three front doors keep the long side. Home 1 is the first
from the left along the front, so the building is handed: seen from the street
the other three doors face right, and it is never mirrored
(:mod:`flats.foundation.doors`). Its place on the wall, near the building's
back corner, is ``flats/config/foundation.yaml``'s.

:func:`wall_of` finds the end wall that faces the street on a drawing;
:func:`looks` says which way it looks, for the doors' steps
(:mod:`flats.ingest.foundation_cap`) and the distance from its openings to a
lot line (:mod:`flats.ingest.wall_openings`). Where a place's list of design
features is met only by a home standing near its front yard setback (Oregon
City, FOLLOWUPS 606), a plan too far back has no such wall (:func:`near_front`):
the search then slides it forward (:func:`flats.ingest.door_spot.doors_placed`),
or it is held. :func:`checked` is the screen's
last look at a lot held on its doors: the whole screen once more with that door
on the building, taken where it is GREEN, or, held there by a yard check alone,
stood where the yard is left (:mod:`flats.ingest.end_spot`). Whether the place's text takes one
such door is :func:`flats.rules.end_door.read`'s alone.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from flats.foundation import doors
from flats.foundation import settings as foundation_settings
from flats.ingest import end_spot, known_plan
from flats.ingest.finished_forms import APARTMENT, TOWNHOMES
from flats.rules import end_door, street_features
from flats.score import flags as flag_plan
from flats.score.paper import doors_to_the_side

#: How far a drawn end wall's length may stand off the design's ``depth`` (ft).
END_TOL_FT = 1.0
#: The drawing's key for the street end shown (:func:`shown`), read by the
#: window check (FOLLOWUPS 187).
KEY = "end_door"
#: The foundation facts' key for why no GREEN plan came of it (:func:`missed`).
TRIED = "end_door_tried"
#: What holds a plan whose front doors no street sees (:mod:`flats.score.screen`).
SIDE_DOOR = "ENTRANCE-SIDE-DOOR"
#: What the one building was asked for on the townhouses' spot for (:func:`_one_building`).
ONE_BUILDING = "one_building"
#: A street line this near parallel to a long wall, on that wall's side of the
#: building, is a street the wall faces: read wide, so that no long wall on a
#: corner is missed.
WALL_TURN_DEG = 45.0

#: What facing the street missed by, for a plan that did not miss it.
NOT_MISSED = (0.0, 0.0)

Wall = tuple[tuple[float, float], tuple[float, float]]


def stands(s: Any) -> bool:
    """Whether ``s`` was searched with a front door on its street end."""
    return bool(getattr(getattr(getattr(s, "lot", None), "facts", None), "end_door", False))


def _ends(ring: Sequence[Sequence[float]], depth_ft: float) -> list[Wall]:
    pts = [(float(p[0]), float(p[1])) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) != 4:
        return []
    sides = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    got = [w for w in sides if abs(math.dist(*w) - depth_ft) <= END_TOL_FT]
    return got if len(got) == 2 else []


def wall_of(s: Any, drawing: Mapping[str, Any] | None = None) -> tuple[Wall, tuple[float, float]] | None:
    """The end wall of the building on ``drawing`` (``s``'s own where omitted)
    that faces a street the code lets the doors face, and the way it looks
    (unit): read as :func:`flats.ingest.quadfit.drawn_door_turned` reads a long
    wall, with 20 ft of street straight out in front, within the code's angle,
    not over the parking court. The nearer the street where both ends face one.
    None where neither does.

    Nor where the door stands too far from the building's longest street wall,
    in a place that measures it from there (Portland's apartment and commercial
    zones, 8 ft: :attr:`flats.rules.end_door.Place.within_ft`; Clackamas County
    from 2027-01-01, :attr:`~flats.rules.end_door.Place.later`). Off a corner
    that wall is the street end itself. On one, an 80 ft side faces the other
    street. Where it is the building's back, the end door is by its corner and
    near enough. Where it is the front, the end door is not, and the other
    three front doors, which stand on it, must face that street as the code
    asks. Where no long side is found to face a street the plan is not
    understood, and it fails.

    Nor where the home stands farther from its front yard setback than the
    place's list of design features lets it (:func:`near_front`)."""
    from shapely.geometry import LineString

    from flats.ingest import quadfit as q

    plan = (s.drawing if drawing is None else drawing) or {}
    ring = plan.get("building")
    limit = q.door_rule(s.rules, s.design)
    if limit is None or not ring or len(ring) < 4:
        return None
    ends = _ends(ring, float(s.design.footprint.depth_ft))
    if not ends:
        return None
    place = end_door.read(s.rules, s.design).place
    own = None if place is None or place.features is None else place.features.near_front_ft
    if own is not None and not near_front(s, ring, own):
        return None
    lines, runs, _ = q._door_faces(s, s.lot, ring)
    faced = q.walls_facing(ring, ends, lines, limit, runs, court=plan.get("court"))
    if not faced:
        return None
    streets = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in lines]
    streets += [LineString(r) for r in runs if len(r) >= 2]
    within = None if place is None else place.within(q._law_day())
    for near in sorted(faced, key=lambda w: min(LineString(w).distance(line) for line in streets)):
        far = next(w for w in ends if w != near)
        (ax, ay), (bx, by) = near
        (cx, cy), (dx, dy) = far
        ox, oy = (ax + bx - cx - dx) / 2.0, (ay + by - cy - dy) / 2.0
        size = math.hypot(ox, oy)
        out = (ox / size, oy / size)
        if within is None:
            return near, out
        # The front is on the right as seen from the street: a quarter turn.
        ahead = (-out[1], out[0])
        back, front = _long_walls(near, far, ahead)
        if not s.lot.facts.corner and not (
            # A lot the screen calls no corner may still have a road along an
            # 80 ft side, where the change names every street-facing wall.
            place.later is not None
            and (_on_a_street(s.lot, back, (-ahead[0], -ahead[1])) or _on_a_street(s.lot, front, ahead))
        ):
            return near, out
        if _on_a_street(s.lot, back, (-ahead[0], -ahead[1])):
            stands_near = foundation_settings.end_door().end_door_edge_ft <= within
        else:
            stands_near = _on_a_street(s.lot, front, ahead) and bool(
                q.walls_facing(ring, [front], lines, limit, runs, court=plan.get("court")))
        if stands_near:
            return near, out
    return None


def _fronts(s: Any) -> list[list[Wall]]:
    """The lines the front yard is measured from: of the front street on a corner,
    each street's by itself where nobody can say which one that is, or which the
    owner takes. Empty where the lot has none."""
    from flats.geom.corner import code_fronts, is_corner, name_front
    from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, EdgeClass, bearing_delta
    from flats.score.paper import front_lot_line_rule

    edges = s.lot.edges
    if edges is None:
        return []
    named: Sequence[float | None] = (None,)
    if (front := getattr(s, "front_deg", None)) is not None:
        named = (float(front),)
    elif is_corner(edges):
        named = code_fronts(edges, front_lot_line_rule(s.rules)) or tuple(float(b) for b in edges.front_bearings)
    return [
        [
            ((e.x1, e.y1), (e.x2, e.y2))
            for e in (edges if f is None else name_front(edges, f)).of_class(EdgeClass.front)
            if not e.alley and (f is None or bearing_delta(e.bearing_deg, f) <= BEARING_CLUSTER_TOL_DEG)
        ]
        for f in named
    ]


def near_front(s: Any, ring: Sequence[Sequence[float]], within_ft: float) -> bool:
    """Whether the home drawn at ``ring`` stands with a room within ``within_ft``
    of the front yard setback (Oregon City 17.14.040.A.21), read the strict way
    where the code is silent: off the front lot line as it is today, which holds off
    the line left once a strip is given to the road too, the plan standing behind
    that setback already; to the room, not the outside of its wall
    (``wall_ft``); and from each street that may be the front. No where the
    setback is not a number or the lot has no front line."""
    from shapely.geometry import LineString, Polygon

    yard = 0.0 if "setback_front_ft" in tuple(s.rules.exempted or ()) else s.rules.get("setback_front_ft")
    if isinstance(yard, bool) or not isinstance(yard, (int, float)):
        return False
    building, reach = Polygon(ring), float(yard) + within_ft - street_features.load().wall_ft
    fronts = _fronts(s)
    return bool(fronts) and all(
        any(building.distance(LineString(line)) <= reach for line in lines) for lines in fronts
    )


def _long_walls(near: Wall, far: Wall, ahead: tuple[float, float]) -> tuple[Wall, Wall]:
    """The building's back and front walls, given its two ends and the way its
    front looks."""
    ends = [sorted(wall, key=lambda p: p[0] * ahead[0] + p[1] * ahead[1]) for wall in (near, far)]
    return (ends[0][0], ends[1][0]), (ends[0][1], ends[1][1])


def _on_a_street(lot: Any, wall: Wall, looks: tuple[float, float]) -> bool:
    """Whether a street line (never an alley) runs along ``wall``, within
    :data:`WALL_TURN_DEG`, on the side it ``looks``."""
    from flats.geom.edges import EdgeClass

    at = ((wall[0][0] + wall[1][0]) / 2.0, (wall[0][1] + wall[1][1]) / 2.0)
    lines = list(lot.access)
    if lot.edges is not None:
        for kind in (EdgeClass.front, EdgeClass.street_side):
            lines += [(e.x1, e.y1, e.x2, e.y2) for e in lot.edges.of_class(kind) if not e.alley]
    for x1, y1, x2, y2 in lines:
        size = math.hypot(x2 - x1, y2 - y1)
        if not size:
            continue
        turned = abs((x2 - x1) * looks[0] + (y2 - y1) * looks[1]) / size
        ahead = ((x1 + x2) / 2.0 - at[0]) * looks[0] + ((y1 + y2) / 2.0 - at[1]) * looks[1]
        if turned <= math.sin(math.radians(WALL_TURN_DEG)) and ahead > 0.0:
            return True
    return False


def looks(s: Any, drawing: Mapping[str, Any] | None = None) -> tuple[float, float] | None:
    """The way the street end with home 1's front door looks; None where the
    plan was not searched with one, or no end faces the street."""
    if not stands(s):
        return None
    got = wall_of(s, drawing)
    return None if got is None else (round(got[1][0], 9), round(got[1][1], 9))


def marked(lot: Any, missed: tuple[float, float]) -> Any:
    """``lot`` (and its second reading) to be searched with its doors to a side
    yard and a front door on the street end: what facing the street ``missed``
    by is kept (:attr:`flats.score.screen.LotFacts.entrance_side_fit`)."""
    facts = dataclasses.replace(lot.facts, entrance_side_fit=missed, end_door=True)
    second = None if lot.second is None else marked(lot.second, missed)
    return dataclasses.replace(lot, facts=facts, second=second)


def _asks(s: Any) -> bool:
    """Whether ``s`` is a finished answer held for its street-facing door in a
    place whose text takes one on the street end. No place takes one for
    townhouses, so where the answer shown is theirs it is asked of the one
    apartment building the lot was screened as too: that one may have failed
    only with its doors to the side (FOLLOWUPS 605)."""
    facts = getattr(s.lot, "facts", None)
    forms = getattr(s, "forms", None) or {}
    building = forms.get("kept") == TOWNHOMES and bool(forms.get(APARTMENT))
    return (
        s.signed.colour is not flag_plan.Colour.green
        and getattr(facts, "entrance_side_fit", None) is not None
        and not facts.end_door
        and end_door.read(s.rules, s.design, building=building).passes
    )


def _proven(s: Any) -> bool:
    """Whether a GREEN ``s`` is drawn with its street end facing the street and
    its steps measured at the door there. The checks hold a plan without
    either; asked once more because GREEN rests on both."""
    return looks(s) is not None and (s.foundation or {}).get("door_face_rule") == doors.STREET_END


def shown(s: Any) -> Any:
    """``s`` with its street end on the drawing: the ``wall`` home 1's front
    door stands on, the way it ``looks`` out of the building, and the way the
    other three front doors do (``others_look``), a quarter turn from it --
    right, as seen from the street."""
    got = wall_of(s) if stands(s) else None
    if got is None:
        return s
    wall, (ox, oy) = got
    mark = {
        "wall": [[round(v, 2) for v in p] for p in wall],
        "looks": [round(ox, 4), round(oy, 4)],
        "others_look": [round(-oy, 4), round(ox, 4)],
    }
    return dataclasses.replace(s, drawing={**s.drawing, KEY: mark})


def missed(side: Any | None) -> dict[str, Any]:
    """Why ``side``, a lot screened with a front door on the street end, is no
    GREEN plan with it: whether one ``fits``, and of one that does its
    ``colour``, whether that end ``faces`` the street and its steps were
    measured at the door there (``steps``), what it fails, what holds it, and
    the same of the one apartment building where the plan shown is townhouses,
    which no place's end door serves. A record for the row (FOLLOWUPS 605):
    515 lots stood on their street-facing door alone in run 173, and the row
    said nothing of the other plan. Colours nothing."""
    if side is None or not (side.drawing or {}).get("fits"):
        return {"fits": False}
    loud = flag_plan.colour_rules().yellow_at_severity

    def held(binds: Iterable[Mapping[str, Any]], flags: Iterable[Any]) -> dict[str, Any]:
        return {
            "binds": [{k: b.get(k) for k in ("check", "observed", "threshold")} for b in binds],
            "holds": sorted({f.code for f in flags if flag_plan.severity_of(f) >= loud}),
        }

    out: dict[str, Any] = {
        "fits": True,
        "colour": side.signed.colour.value,
        "faces": looks(side) is not None,
        "steps": (side.foundation or {}).get("door_face_rule") == doors.STREET_END,
        **held((b.as_json() for b in side.signed.binds), side.signed.flags),
    }
    building = (getattr(side, "forms", None) or {}).get("apartment")
    if building:
        flags = map(flag_plan.Flag.from_json, building.get("flags") or ())
        out["apartment"] = {"colour": building["colour"], **held(building.get("binds") or (), flags)}
    return out


def asked(lot: Any, design: Any, again: Callable[[Any, Any], Any]) -> Any:
    """``design`` screened by ``again`` with a front door on the street end of a
    lot whose doors could face the street without: that plan short of window has
    more of it there (:mod:`flats.ingest.window_spot`, FOLLOWUPS 598). A GREEN
    that does not stand that end to the street, its steps measured at the door,
    is no such plan: None."""
    with doors_to_the_side():
        side = again(marked(lot, NOT_MISSED), design)
    if side.signed.colour is flag_plan.Colour.green and not _proven(side):
        return None
    return shown(side)


def _one_building(
    side: Any, design: Any, screen: Callable[[Any], Any], alone: Callable[[Any], Any] | None = None
) -> tuple[Any, int] | None:
    """``design`` as one apartment building where ``side`` stands its townhouses:
    None unless that is GREEN and :func:`_proven`. The two forms are searched
    apart, and the one building can fail where it was first stood while the
    townhouses' plan passes everything but the door, which no place's end door
    serves for townhouses and Portland's does for one building (FOLLOWUPS 663:
    1S2E16AA  -01600, its one building 169 ft of hose away and its townhouses
    in reach). The whole screen of that spot decides, as for any plan.

    Where that spot does not answer, ``alone`` screens the one building wherever
    it fits, never as townhouses: beside a better townhouse plan the screen
    leaves the one building where it first failed, and never moves it (1S2E10BD
    -01500 has no room for its steps there, and is GREEN about 20 ft over).
    Given with how many screens it took."""
    forms, drawing = getattr(side, "forms", None) or {}, side.drawing or {}
    if side.signed.colour is not flag_plan.Colour.yellow or side.signed.binds or looks(side) is None:
        return None
    if forms.get("kept") != TOWNHOMES or not forms.get(APARTMENT) or not drawing.get("building"):
        return None
    loud = flag_plan.colour_rules().yellow_at_severity
    if {f.code for f in side.signed.flags if flag_plan.severity_of(f) >= loud} != {SIDE_DOOR}:
        return None
    plan = {"building": drawing["building"], "room": known_plan._room_of(side.foundation or {})}
    there = screen(known_plan._asked(design, plan, 0.0))
    if there is not None and there.signed.colour is flag_plan.Colour.green and _proven(there):
        return there, 1
    there = None if alone is None else alone(design)
    if there is None or there.signed.colour is not flag_plan.Colour.green or not _proven(there):
        return None
    # Screened alone, no record of the two forms is written with it.
    both = {**forms, "works_as": APARTMENT, "kept": APARTMENT, APARTMENT: {"colour": there.signed.colour.value}}
    return dataclasses.replace(there, forms=both), 2


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
    leaves: Callable[[Any, str], bool] | None = None,
    alone: Callable[[Any, Any], Any | None] | None = None,
) -> list[Any]:
    """``got``, the lot's finished answers, each held for its street-facing door
    (:func:`_asks`) screened the whole way once more with a front door on the
    street end. That answer is taken where it is GREEN (:func:`_proven`). One
    shown as townhouses that only their doors hold is asked for as the one
    building on that spot, then by ``alone`` as that building anywhere (:func:`_one_building`). One
    held by a yard check alone is stood where ``leaves`` reads the yard left,
    and screened whole there (:func:`flats.ingest.end_spot.stood`): GREEN and
    proven, that plan is taken. Else the answer is taken where it is YELLOW and
    stands that end to the street: it then says what holds the lot besides its
    door. A RED takes any YELLOW. A lot with a GREEN is never asked, so none can lose one here.
    Why the end door made no GREEN is kept on the row (:func:`missed`)."""
    out = list(got)
    if lot.facts.end_door:
        return out
    for i, (design, s) in enumerate(zip(designs, out, strict=True)):
        if not _asks(s):
            continue
        here = marked(lot, s.lot.facts.entrance_side_fit)
        side = again(here, design)
        why = missed(side)
        if not why["fits"]:
            out[i] = end_spot.noted(s, why, TRIED)
            continue
        colour = side.signed.colour
        if colour is flag_plan.Colour.green:
            out[i] = shown(side) if _proven(side) else end_spot.noted(s, why, TRIED)
            continue

        def screen(asked: Any, at: Any = here) -> Any | None:
            return again(end_spot.afresh(at), asked)

        def by_itself(asked: Any, at: Any = here) -> Any | None:
            return None if alone is None else alone(end_spot.afresh(at), asked)

        if (one := _one_building(side, design, screen, by_itself)) is not None:
            out[i] = end_spot.noted(shown(one[0]), {"for": ONE_BUILDING, "tried": one[1]})
            continue
        looked = None
        if leaves is not None:
            there, looked = end_spot.stood(
                side, design, leaves=leaves, screen=screen,
                takes=lambda x: x.signed.colour is flag_plan.Colour.green and _proven(x),
            )
            if there is not None:
                out[i] = end_spot.noted(shown(there), looked)
                continue
        if colour is flag_plan.Colour.yellow and (
            looks(side) is not None or s.signed.colour is flag_plan.Colour.red
        ):
            out[i] = shown(side)
        out[i] = end_spot.noted(out[i], why, TRIED)
        if looked is not None:
            out[i] = end_spot.noted(out[i], looked)
    return out


__all__ = ["KEY", "TRIED", "asked", "checked", "looks", "marked", "missed", "near_front", "shown", "stands", "wall_of"]
