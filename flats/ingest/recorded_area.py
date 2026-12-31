"""GREENs drawn on ground the county's own record does not count (FOLLOWUPS 542).

We measure a lot on its mapped outline. The county also records the area it
taxes, and where the outline is over :data:`OVER` times that area one of the
two is wrong: the line may be drawn on the neighbour's ground (1N2E19CB
-12300, 75 ft wide by its deed and drawn 100), or the record is old, rounded,
or leaves out a vacated street the lot did take in. The 91 such GREENs of run 158 were read, and the outline
was right on more than eight in ten, so the record alone never takes a GREEN
away. The assign step asks whether the plan needs the unproven ground:

* a lot a person read (``flats/config/recorded_area.yaml``) either has a sound
  outline and is not asked again, or names each side that may be lost and how
  far. There the doubt is real, so the plan must stand as drawn: the building
  still inside its setbacks, the parking and the drive as far from the lost
  ground as they were from the line (:data:`CLEAR_FT` at most);
* a lot nobody read could lose its extra ground on any side. The record is weak
  evidence, so building and parking may move straight away from the loss, but
  there must be room for them whichever of the four sides it is. They move together,
  or, where the parking stands on an alley and no lane joins the two, each on its own,
  as far apart as drawn or :data:`APART_FT` (FOLLOWUPS 647).

Either way the lot's own sizes and shares must pass on the recorded area. A
GREEN that fails is held YELLOW, as every reader's hold is
(:func:`flats.ingest.holds.held`): nothing here gives a lot a colour.

The recorded areas are the region's tax lot layer's
(``flats/config/recorded_area.csv``, written by
``scripts/flats_recorded_area.py``). It lists only the lots drawn over.

The county records no area for a lot it values by the lot: most of Clackamas
County's platted lots and some of Washington's. For those the figure is the
county's tax map, which prints the length of each side
(``flats/config/printed_area.csv``, read by ``scripts/flats_printed_area.py`` and
by eye, 2026-12-30). A printed length is not rounded as a recorded acre is, so
the outline is asked about sooner (:data:`PRINTED_OVER`).

The same file holds the GREENs of run 174 drawn over a record by less than
:data:`OVER` and by more than the plan could give up (FOLLOWUPS 623), nearly all
Multnomah County's. There the record is mostly the loose figure: a printed width
times depth with the fractions dropped, an acre to two places, or a street strip
left in or out. So each was read on the tax map as above. A side printed shorter
than it is drawn is a few feet on a known line, off an end nobody can name:
building and parking may move, and must fit whichever end is lost
(:attr:`Reading.may_move`). Where nothing is printed on the side in doubt
(``no_print``) the record is the only figure, and is asked the same way.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from flats.ingest.holds import held as hold_rows

CONFIG = Path(__file__).resolve().parents[1] / "config" / "recorded_area.yaml"
RECORDS = CONFIG.with_suffix(".csv")
PRINTED = CONFIG.with_name("printed_area.csv")
UNPROVEN_GROUND = "PLAN_NEEDS_UNPROVEN_GROUND"
FLAG = "PLAN-ON-UNPROVEN-GROUND"

#: An outline up to this many times the record is not asked about: Clackamas and
#: Washington counties round to 0.01 acre, near 9% of a 5,000 sq ft lot.
OVER = 1.10
#: The same for the area the tax map's printed sides make: about half a foot on a
#: 100 ft side, which is as near as the drawing is kept (:data:`DRAWN_FT`).
PRINTED_OVER = 1.005
#: The most room the court and drive are asked to keep to the lost ground: the
#: usual parking setback. A plan that stood nearer to the line may stay so.
CLEAR_FT = 5.0
#: The ground kept between a building and parking off an alley that move apart from each
#: other: the 12 ft square Portland asks as outdoor area, and a 3 ft walk. Less where less was drawn.
APART_FT = 15.0
#: How far the drawing (hundredths of a foot, simplified) may be off.
DRAWN_FT = 0.6
#: A paved piece touching the lost side for no longer than this crosses it: the
#: way in, which crosses whatever ground lies there. A longer touch lies along it.
WAY_IN_FT = 30.0

SIDES = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}
CAUSES = ("record_short", "rounded", "street", "combined", "part_left_out", "map_error", "shared", "not_settled", "no_print")

#: Lot standards a smaller lot may miss, by how the measured number moves.
AREAS = ("min_lot_area_sqft", "open_space_sqft", "home_lot_area_sqft")
SHARES_LEFT = ("open_space_pct", "landscaped_pct")
SHARES_USED = ("coverage_pct", "far", "impervious_pct", "density_du_per_acre")
WIDTHS = ("min_lot_width_ft", "min_average_lot_width_ft", "min_frontage_ft")
DEPTHS = ("min_lot_depth_ft",)


@dataclass(frozen=True)
class Reading:
    """What a person found: no ``lost`` side means the outline is sound."""

    cause: str
    saw: str
    lost: tuple[tuple[str, float], ...] = field(default=())
    #: Building and parking may move away from the side lost; else the plan must stand as drawn.
    may_move: bool = False
    #: The code text that asks no distance of parking from the side lost, or "".
    parking_at_line: str = ""


def load(path: Path = CONFIG) -> dict[str, Reading]:
    """TLID -> what a person read. A reading without its cause or evidence is
    refused, and so is a side or a distance that says nothing."""
    out: dict[str, Reading] = {}
    for tlid, said in (yaml.safe_load(path.read_text(encoding="utf-8")).get("lots") or {}).items():
        said = said or {}
        cause, saw = said.get("cause"), str(said.get("saw") or "").strip()
        lost = tuple((str(side), float(ft)) for side, ft in (said.get("lost") or {}).items())
        if cause not in CAUSES or not saw:
            raise ValueError(f"{path.name}: {tlid!r} needs a cause ({', '.join(CAUSES)}) and what was seen")
        if any(side not in SIDES or not ft > 0 for side, ft in lost):
            raise ValueError(f"{path.name}: {tlid!r} loses a side ({', '.join(SIDES)}) by some feet")
        if cause in ("map_error", "shared", "not_settled", "no_print") and not lost:
            raise ValueError(f"{path.name}: {tlid!r} is {cause} and names no side lost")
        move = said.get("may_move", False)
        if move not in (True, False) or (move and not lost):
            raise ValueError(f"{path.name}: {tlid!r} says may_move (true or false) of the sides it loses")
        at_line = str(said.get("parking_at_line") or "")
        if at_line and not (move and "#L" in at_line):
            raise ValueError(f"{path.name}: {tlid!r} says parking_at_line: the code's lines, on a plan that may_move")
        out[str(tlid).rstrip()] = Reading(cause, saw, lost, move, at_line)
    return out


def records(path: Path = RECORDS) -> dict[str, float]:
    """TLID -> the area the county records, sq ft."""
    with path.open(encoding="utf-8", newline="") as f:
        return {r["tlid"].rstrip(): float(r["recorded_sqft"]) for r in csv.DictReader(f)}


def printed_areas(path: Path = PRINTED) -> dict[str, float]:
    """TLID -> the area the tax map's printed sides make, sq ft, for the lots the
    county records no area for, or one the outline is only a little over."""
    with path.open(encoding="utf-8", newline="") as f:
        return {r["tlid"].rstrip(): float(r["printed_sqft"]) for r in csv.DictReader(f)}


def _axes(lot: Any) -> list[tuple[tuple[float, float], float]]:
    """The four outward directions of the lot's own box, and how far it runs in each."""
    c = list(lot.minimum_rotated_rectangle.exterior.coords)[:4]
    out = []
    for a, b in ((c[0], c[1]), (c[1], c[2])):
        far = math.dist(a, b)
        n = ((b[0] - a[0]) / far, (b[1] - a[1]) / far)
        out += [(n, far), ((-n[0], -n[1]), far)]
    return out


def _named(lot: Any, side: str) -> tuple[tuple[float, float], float]:
    """The lot's own side facing nearest the compass word."""
    at = math.radians(SIDES[side])
    return max(_axes(lot), key=lambda a: a[0][0] * math.sin(at) + a[0][1] * math.cos(at))


def _less(shape: Any, n: tuple[float, float], ft: float) -> Any:
    """``shape`` with every line facing ``n`` moved in by ``ft``."""
    from shapely.affinity import translate

    return shape.intersection(translate(shape, -n[0] * ft, -n[1] * ft))


def _depth_of(lot: Any, n: tuple[float, float], far: float, extra: float) -> float:
    """How far side ``n`` moves in for the lot to lose ``extra`` sq ft."""
    lo, hi = 0.0, far
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if lot.area - _less(lot, n, mid).area < extra else (lo, mid)
    return hi


def _pieces(drawing: Mapping[str, Any]) -> dict[str, Any]:
    """The plan's drawn shapes, and the ground its setbacks leave (``room``)."""
    import shapely
    from shapely.geometry import Polygon

    out = {
        k: Polygon(drawing[k]).buffer(0) for k in ("building", "court", "lane", "drive") if len(drawing.get(k) or ()) >= 4
    }
    if rings := [Polygon(r).buffer(0) for r in drawing.get("envelope") or [] if len(r) >= 4]:
        out["room"] = shapely.union_all(rings)
    return out


def _reach(shape: Any, n: tuple[float, float]) -> float:
    """How far ``shape`` goes toward side ``n``."""
    import shapely

    return max(x * n[0] + y * n[1] for x, y in shapely.get_coordinates(shape))


def _has_room(
    lot: Any, plan: Mapping[str, Any], n: tuple[float, float], ft: float, *, alone: bool = False, at_most: float = CLEAR_FT
) -> bool:
    """Building and parking fit on what is left when side ``n`` is ``ft`` less,
    moved straight away from it, a foot at a time: together, or with ``alone``
    each by itself. ``at_most``: the most room the parking is asked to keep,
    of the line nearest it and of the lines on side ``n`` and opposite."""
    from shapely.affinity import translate

    room = _less(plan["room"], n, ft).buffer(DRAWN_FT)
    court = plan["court"].intersection(lot) if "court" in plan else None
    clear = 0.0 if court is None else min(court.distance(lot.boundary), at_most)
    ground = _less(lot, n, ft).buffer(DRAWN_FT / 2 - clear)
    steps = [(-n[0] * by, -n[1] * by) for by in range(math.ceil(ft) + 1)]
    built = {at for at in steps if room.covers(translate(plan["building"], *at))}
    if court is None:
        return bool(built)
    # Parking on an alley has no room at that line, which says nothing of the two lines it moves between.
    back = (-n[0], -n[1])
    ahead, behind = (_reach(lot, side) - _reach(court, side) for side in (n, back))
    parked = {
        at
        for by, at in enumerate(steps)
        if ground.covers(translate(court, *at))
        and ahead - ft + by >= min(ahead, at_most) - DRAWN_FT / 2
        and behind - by >= min(behind, at_most) - DRAWN_FT / 2
    }
    if built & parked:
        return True
    if not alone:
        return False
    gap = min(plan["building"].distance(court), APART_FT)
    return gap > 0 and any(
        translate(plan["building"], *b).distance(translate(court, *c)) >= gap for b in built for c in parked
    )


def _off_the_plan(lot: Any, plan: Mapping[str, Any], n: tuple[float, float], ft: float) -> str | None:
    """What of the plan needs the ground lost, or None when it stands as drawn."""
    import shapely

    if not _less(plan["room"], n, ft).buffer(DRAWN_FT).covers(plan["building"]):
        return "the building"
    lost = shapely.difference(lot, _less(lot, n, ft)).buffer(-DRAWN_FT / 2)
    if lost.is_empty:
        return None
    edge = shapely.difference(lot, _less(lot, n, 1.0))
    for key, name in (("court", "the parking"), ("lane", "the drive"), ("drive", "the drive")):
        if key not in plan:
            continue
        paved = plan[key].intersection(lot)
        now = paved.distance(edge)
        if now < DRAWN_FT and key != "court":
            along = [n[0] * y - n[1] * x for x, y in shapely.get_coordinates(paved.intersection(lost))]
            if not along or max(along) - min(along) <= WAY_IN_FT:
                continue
        if paved.intersects(lost) or paved.distance(lost) < min(now, CLEAR_FT) - DRAWN_FT:
            return name
    return None


def _too_small(row: Mapping[str, Any], lot: Any, recorded: float, cuts: Iterable[tuple[float, float]]) -> str | None:
    """A lot standard the row passes on the outline and not on the record.
    ``cuts``: how far the lot runs across each lost side, and the feet lost."""
    margins = json.loads(row.get("margins") or "{}")
    extra = lot.area - recorded
    wide, deep = (float(row.get(c) or math.nan) for c in ("lot_width_ft", "lot_depth_ft"))
    lost = {"wide": 0.0, "deep": 0.0}
    for far, ft in cuts:
        # The loss is off the width or the depth, whichever is nearer in length; off both where that is not plain.
        off_width, off_depth = abs(far - wide), abs(far - deep)
        if not off_width > off_depth + 0.1 * far:
            lost["wide"] = max(lost["wide"], ft)
        if not off_depth > off_width + 0.1 * far:
            lost["deep"] = max(lost["deep"], ft)
    for key, (have, need, _slack) in margins.items():
        at_most = key in SHARES_USED
        if key in AREAS:
            have -= extra
        elif key in SHARES_LEFT:
            have = 100 * (have / 100 * lot.area - extra) / recorded
        elif at_most:
            have *= lot.area / recorded
        elif key in WIDTHS or key in DEPTHS:
            have -= lost["wide" if key in WIDTHS else "deep"]
        else:
            continue
        if have > need if at_most else have < need:
            return key.removesuffix("_sqft").removesuffix("_pct").removesuffix("_ft").replace("_", " ")
    return None


def needs(
    row: Mapping[str, Any], lot: Any, recorded: float, reading: Reading | None, *, by_map: bool = False
) -> str | None:
    """Why a GREEN ``row`` cannot stand without its unproven ground, or None.
    ``by_map``: ``recorded`` is what the tax map's printed sides make."""
    if reading is not None and not reading.lost:
        return None
    by_map = by_map and (reading is None or reading.cause != "no_print")
    source = "the sides printed on the county tax map make" if by_map else "the county records"
    over = f"the map draws this lot at {lot.area:,.0f} sq ft and {source} {recorded:,.0f}"
    tail = "nobody has read which is right" if reading is None else reading.saw
    drawing = json.loads(row.get("drawing") or "{}")
    drawn = _pieces(drawing)
    # Parking off an alley with no lane to the building moves by itself.
    alone = drawing.get("row_at_alley_ft") is not None and "lane" not in drawn and "drive" not in drawn
    at_most = 0.0 if reading is not None and reading.parking_at_line else CLEAR_FT
    if "building" not in drawn or "room" not in drawn:
        return f"{over}: {tail}. The plan is not drawn, so it cannot be laid on the smaller lot"
    if reading is None:
        sides = [(n, far, _depth_of(lot, n, far, lot.area - recorded)) for n, far in _axes(lot)]
    else:
        sides = [(*_named(lot, side), ft) for side, ft in reading.lost]
    for n, _far, ft in sides:
        sooner = f"If the lot ends {round(ft, 1):g} ft sooner on its {_word(n)} side"
        if reading is None or reading.may_move:
            if not _has_room(lot, drawn, n, ft, alone=alone, at_most=at_most):
                return f"{over}: {tail}. {sooner}, the building and parking may not fit"
        elif what := _off_the_plan(lot, drawn, n, ft):
            return f"{over}: {tail}. {sooner}, {what} does not fit as drawn"
    if what := _too_small(row, lot, recorded, [(far, ft) for _n, far, ft in sides]):
        return f"{over}: {tail}. On the {'printed' if by_map else 'recorded'} area the lot misses its zone's {what}"
    return None


def _word(n: tuple[float, float]) -> str:
    words = {"N": "north", "S": "south", "E": "east", "W": "west"}
    at = math.degrees(math.atan2(*n)) % 360
    return "".join(words[c] for c in min(SIDES, key=lambda s: abs((at - SIDES[s] + 180) % 360 - 180)))


def plan(
    frame: Any,
    recorded: Mapping[str, float],
    readings: Mapping[str, Reading],
    outlines: Callable[[list[str]], Mapping[str, Any]],
    printed: Mapping[str, float] | None = None,
) -> dict[str, str]:
    """The GREEN lots of ``frame`` to hold, and the words for each. ``outlines``
    is asked once, for the outlines of the lots looked at. A lot the county
    records is asked of its record, any other of ``printed``."""
    printed = printed or {}
    asked = []
    for i in frame.index[frame["colour"] == "green"] if len(frame) else ():
        tlid = str(frame.at[i, "TLID"]).rstrip()
        by_map = tlid not in recorded
        reading, area = readings.get(tlid), (printed if by_map else recorded).get(tlid)
        if area is None or float(frame.at[i, "lot_sqft"] or math.inf) <= (PRINTED_OVER if by_map else OVER) * area:
            continue  # not over its record, or no longer: a redrawn lot is judged on its new outline
        if reading is None or reading.lost:
            asked.append((i, tlid, reading, area, by_map))
    if not asked:
        return {}
    lots = outlines(sorted({tlid for _i, tlid, *_ in asked}))
    out: dict[str, str] = {}
    columns = [c for c in ("drawing", "margins", "lot_width_ft", "lot_depth_ft") if c in frame.columns]
    for i, tlid, reading, area, by_map in asked:
        lot = lots.get(tlid)
        if lot is None:
            why = "the map draws this lot larger than the county records or prints, and its outline is not in the lot table"
        else:
            why = needs({c: frame.at[i, c] for c in columns}, lot, area, reading, by_map=by_map)
        if why:
            out.setdefault(tlid, f"{why} (FOLLOWUPS 542)")
    return out


def outlines_of(normalized: Path) -> Callable[[list[str]], Mapping[str, Any]]:
    """The outlines asked for, off the normalized lot table."""

    def read(tlids: list[str]) -> Mapping[str, Any]:
        import pandas as pd
        import shapely

        rows = pd.read_parquet(normalized / "lots.parquet", columns=["tlid", "wkb"], filters=[("tlid", "in", tlids)])
        return {str(t).rstrip(): shapely.make_valid(shapely.from_wkb(bytes(w))) for t, w in zip(rows["tlid"], rows["wkb"])}

    return read


def held(frame: Any, holds: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every lot of :func:`plan` held, and those lots."""
    return hold_rows(frame, holds, FLAG, UNPROVEN_GROUND)
