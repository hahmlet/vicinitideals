"""GREEN plans whose front doors stand on a narrow side yard: a note (FOLLOWUPS 630).

The side-door building puts three of its front doors on a long side wall. Their steps run
3.5 to 5 ft out into a side yard of 5 to 8 ft, and leave no 3 ft way past them to the next
home. One raised concrete walk along the wall, with a landing at each door, solves it on
every such lot: Steph, 2026-12-31, "Green with note". **No colour comes from this.**

**Nothing may stand on that walk.** The upstairs bedroom escape windows look onto it, and
the 2023 Oregon Residential Specialty Code asks for "a yard or court having a minimum width
of 36 inches" outside them (R310.1), clear "from the ground to the sky" (R202). The 36 in is
the yard's, wall to lot line. The code does not say whether a walk may lie in it. A walk no
higher than 30 in needs no railing (R312.1.1), so nothing stands up in the yard. A lot whose
yard is itself under 36 in is no matter for a note: :func:`run` hands it back apart.

The steps are read off the ground as the screen reads them
(:func:`flats.ingest.foundation_cap.facts_for`), or taken where the plan holds them, so it
needs no re-screen. A door with the drive or the parking in front of it is left out: people
walk on the paving. A plan whose steps cannot be read says nothing and is counted.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

FLAG, REASON = "RAISED-WALK", "RAISED_WALK"
#: The least width of a walk, and of the yard an escape window opens to, ft (ORSC R310.1, R311.3).
WALK_FT = 3.0
#: What a tenth of a foot in the drawing can hide, ft.
ROUNDED_FT = 0.05
#: Above this a walk needs a railing (ORSC R312.1.1), in.
RAIL_OVER_IN = 30.0
#: Half the width of a door's step unit, ft.
HALF_FT = 2.0
#: The ground past a street line people walk on, ft.
STREET_FT = 6.0
_FAR = 200.0

Doors = list[dict[str, Any]]
#: A plan's steps (:func:`flats.ingest.foundation_cap.steps_of`), or None where they cannot be read.
Steps = Callable[[Mapping[str, Any], Sequence[Sequence[Any]], Sequence[tuple[float, float, float, float]]], "Doors | None"]


def _poly(ring: Any) -> Any:
    from shapely import make_valid
    from shapely.geometry import Polygon

    return make_valid(Polygon([p[:2] for p in ring])) if ring else Polygon()


def reader(terrain: Any) -> Steps:
    """:data:`Steps` off the bridge run's elevation models."""
    from flats.foundation import lowered
    from flats.ingest import foundation_cap

    def read(
        row: Mapping[str, Any], edges: Sequence[Sequence[Any]], streets: Sequence[tuple[float, float, float, float]],
    ) -> Doors | None:
        cap = json.loads(row.get("foundation_cap") or "{}") or {}
        if cap.get(foundation_cap.STEPS):
            return cap[foundation_cap.STEPS]
        drawing = json.loads(row.get("drawing") or "{}") or {}
        end = drawing.get("end_door")
        with lowered.to(float((cap.get("lowered") or {}).get("lower_in") or 0.0)):
            facts = foundation_cap.facts_for(
                drawing, terrain=terrain, streets=tuple(streets), lot=_poly(edges), required=False,
                classes=(cap.get("ground_class"), cap.get("alt_ground_class")),
                end=tuple(end["looks"]) if end else None, steps=True,
            )
        # The doors and the floor must be the ones the screen passed.
        same = ("door_face", "door_face_rule", "best")
        if facts is None or any(facts.get(k) != cap.get(k) for k in same):
            return None
        return facts[foundation_cap.STEPS]

    return read


def reader_at(raw: str | Path | None) -> Steps | None:
    """:func:`reader` off the elevation models the bridge run read (its ``meta.json``'s
    ``dem``); None where they are not on this machine."""
    if not raw or not (Path(raw) / "dem").is_dir():
        return None
    from flats.ingest import quadfit

    return reader(quadfit.terrain_at(Path(raw)))


def side_doors(steps: Doors, ground: Any, paved: Any) -> list[dict[str, float]]:
    """The front doors that open onto the lot's own side yard: for each, its risers, the
    yard's width there (wall to the end of ``ground``, the lot and the street beside it)
    and what its steps leave of it, ft."""
    from shapely.geometry import LineString, Point

    dug = {u["door"] for u in steps if u.get("up")}
    inside = ground.buffer(0.02)
    out = []
    for u in steps:
        name = u["door"]
        if not name.startswith("front") or "street end" in name or not u["risers"] or (name in dug and not u.get("up")):
            continue
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = u["ring"]
        at, foot = ((ax + bx) / 2, (ay + by) / 2), ((cx + dx) / 2, (cy + dy) / 2)
        run = math.dist(at, foot)
        ox, oy = (foot[0] - at[0]) / run, (foot[1] - at[1]) / run

        def reach(shape: Any, leaves: bool, at: Any = at, ox: float = ox, oy: float = oy) -> float:
            got = [_FAR]
            for k in (-HALF_FT, 0.0, HALF_FT):
                x, y = at[0] - oy * k, at[1] + ox * k
                line = LineString([(x + ox * 0.2, y + oy * 0.2), (x + ox * _FAR, y + oy * _FAR)])
                hit = line.difference(shape) if leaves else line.intersection(shape)
                if not hit.is_empty:
                    got.append(hit.distance(Point(x, y)))
            return min(got)

        yard = reach(inside, True)
        if not paved.is_empty and reach(paved, False) < yard:
            continue
        out.append({"risers": u["risers"], "yard": yard, "left": yard - run})
    return out


def words(doors: Sequence[Mapping[str, float]], riser_in: float) -> str:
    """The note: how wide the yard is, what the steps leave, and what to build."""
    yard, left = min(d["yard"] for d in doors), min(d["left"] for d in doors)
    room = f"about {left:.1f} feet" if left >= 0.5 else "almost no room"
    many = {1: "One front door opens", 2: "Two front doors open", 3: "Three front doors open", 4: "Four front doors open"}
    high = max(d["risers"] for d in doors) * riser_in > RAIL_OVER_IN
    return (
        f"{many[len(doors)]} onto a side yard about {yard:.1f} feet wide, and the steps leave {room} to walk past. "
        "Build one raised concrete walk along that wall, 3 feet wide, with a landing at each door and steps down at the street end"
        + (". It stands more than 30 inches up, so it needs a railing on its open side. Keep the rest of that side clear, with no "
           "meters or heat pumps on it" if high else
           ". Keep that side clear, with no railing, meters or heat pumps on it")
        + ": the upstairs bedroom escape windows open above it"
    )


def run(frame: Any, streets: Mapping[str, Mapping[str, Any]], steps: Steps, rules: Any) -> tuple[Any, dict[str, list[str]]]:
    """The assign ``frame`` with the note on every GREEN whose steps leave under
    :data:`WALK_FT` on the lot's own side yard; and those lots, the ones whose steps were
    not read, and the ones whose yard is itself narrower than that. ``streets`` is
    :func:`flats.ingest.window_check.street_table`'s, ``rules`` the window check's."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    from flats.foundation import settings
    from flats.ingest import window_check

    s, plain = settings.load(), window_check._plain(rules)
    notes: dict[Any, tuple[str, str]] = {}
    got: dict[str, list[str]] = {"lots": [], "unread": [], "narrow": []}
    for i in frame.index[frame["colour"] == "green"] if len(frame) and "drawing" in frame else ():
        row = {k: v if isinstance(v, str) else None for k in ("drawing", "foundation_cap") for v in (frame.at[i, k],)}
        cap = json.loads(row["foundation_cap"] or "{}") or {}
        if cap.get("door_face_rule") == window_check.DOORS_TO_STREET:
            continue
        tlid = str(frame.at[i, "TLID"]).rstrip()
        lot = streets.get(tlid)
        if not row["drawing"] or lot is None or not lot.get("edges_json"):
            got["unread"].append(tlid)
            continue
        edges = json.loads(lot["edges_json"])
        kinds = json.loads(lot.get("street_kind_json") or "null") or [None] * len(edges)
        lines = [ln.seg for ln in window_check.street_lines(edges, kinds, plain)]
        read = steps(row, edges, lines)
        if read is None:
            got["unread"].append(tlid)
            continue
        drawing = json.loads(row["drawing"])
        paved = unary_union([_poly(drawing.get(k)) for k in ("lane", "drive", "court")])
        # Beside a street a person steps past on the sidewalk.
        beside = [LineString([ln[:2], ln[2:]]).buffer(STREET_FT, cap_style="flat") for ln in lines]
        doors = side_doors(read, unary_union([_poly(edges), *beside]), paved)
        if not doors or min(d["left"] for d in doors) >= WALK_FT - ROUNDED_FT:
            continue
        if min(d["yard"] for d in doors) < WALK_FT:
            got["narrow"].append(tlid)
            continue
        notes[i] = (REASON, words(doors, s.riser_in))
        got["lots"].append(tlid)
    return window_check.noted(frame, notes, FLAG), {k: sorted(set(v)) for k, v in got.items()}


__all__ = ["FLAG", "REASON", "reader", "reader_at", "run", "side_doors", "words"]
