"""Portland streets the city's own record says are not paved (FOLLOWUPS 540).

Steph 2026-10-01: a gravel or unimproved road is no fire truck road. Two maps
could have said which streets those are, and neither did. The regional street
map's own word for one, TYPE 2000, was set aside where the city's pavement
record ran beside the street (:data:`flats.fit.fire.PAVED_IF_WIDE_TYPES`), and
that record keeps a width for its gravel streets too: 1,113 of the widths in
``pave_width_portland`` are of streets the same record calls GRAVEL or
UNKNOWN. So the truck was stood on gravel, and a street nobody built counted
as built (28 wrong GREENs on run 158, 2026-12-25).

:data:`AREA` is that record's surface (PBOT's "Street Surface" layer), the two
kinds that are not pavement: GRAVEL, "passable but [with] a dirt or gravel
surface", and UNKNOWN, "mapped, but no passable road surface exists". Its
inspections are of 2002 to 2018, so a street may have been paved since. How
much it takes (rulings.yaml
``2026-12-25-gravel-street-by-the-citys-record-coordinator-call``):

* :data:`KNOWN`: a second source agrees -- the regional map's TYPE 2000, or a
  dated photo a reader saw it unpaved on (:data:`SEEN_PATH`) -- and no paved
  street of the record runs there too. No truck road: the hose is measured
  from the nearest street that is one.
* :data:`UNSURE`: the record alone, or another record beside it that says
  paved. Whether it is paved is a question: a lot the hose reaches only from
  it is YELLOW (FIRE-GRAVEL-STREET), never GREEN and never RED for this alone.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import shapely

from flats.geom.curbs import PARALLEL_DEG, WIDTH_REACH_FT, _bearing
from flats.rules.loader import AREAS_ROOT

AREA = AREAS_ROOT / "or" / "multnomah" / "portland" / "street-surface.geojson"
#: ``x,y,street,why``: streets of the record a reader saw unpaved on a dated photo.
SEEN_PATH = Path(__file__).resolve().parents[1] / "config" / "streets_seen_unpaved.csv"
#: How far along the street from such a point it is still that street.
SEEN_FT = 60.0
#: The record's words, and what each is.
GRAVEL, IMPASSABLE = "gravel", "impassable"
KINDS = {"GRAVEL": GRAVEL, "UNKNOWN": IMPASSABLE}
#: What a stretch of street map centreline beside the record is
#: (:func:`beside`).
KNOWN, UNSURE = "known", "unsure"
#: The regional map's TYPE of an unimproved street.
UNIMPROVED_TYPE = 2000
#: A width line this near the record's own segment, end to end, is that segment.
SAME_FT = 1.0
#: Two lines this close to equally near a point are both beside it.
TIE_FT = 1.0


@dataclass(frozen=True)
class Surfaces:
    """The record's unpaved segments, indexed, and what each is."""

    geoms: np.ndarray
    kinds: np.ndarray
    seen: tuple[tuple[float, float], ...] = ()
    tree: Any = field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        object.__setattr__(self, "tree", shapely.STRtree(self.geoms))

    def own(self, width_geoms: np.ndarray) -> np.ndarray:
        """Which of a snapshot's width lines are the record's unpaved segments
        themselves: a gravel street's width is no pavement."""
        out = np.zeros(len(width_geoms), dtype=bool)
        if not len(width_geoms) or not len(self.geoms):
            return out
        mids = shapely.line_interpolate_point(width_geoms, 0.5, normalized=True)
        wi, gi = self.tree.query(mids, predicate="dwithin", distance=SAME_FT)
        if len(wi):
            same = shapely.hausdorff_distance(width_geoms[wi], self.geoms[gi]) <= SAME_FT
            out[wi[same]] = True
        return out

    def ahead(self, x: float, y: float, box: Any, paved: Any = ()) -> str:
        """What the nearest street of the record inside ``box`` is, asked from
        ``(x, y)``: :data:`GRAVEL`, :data:`IMPASSABLE`, or "" where the record
        calls none of them unpaved or one of the ``paved`` lines is as near."""
        got = self.tree.query(box, predicate="intersects")
        if not len(got):
            return ""
        at = shapely.Point(x, y)
        off = shapely.distance(shapely.intersection(self.geoms[got], box), at)
        k = int(off.argmin())
        if len(paved) and float(shapely.distance(shapely.intersection(paved, box), at).min()) <= off[k] + TIE_FT:
            return ""
        return str(self.kinds[got[k]])


@lru_cache(maxsize=2)
def load(area: Path = AREA, seen: Path = SEEN_PATH) -> Surfaces:
    """The stored record."""
    from shapely.geometry import shape

    rows = json.loads(area.read_text(encoding="utf-8"))["features"]
    with seen.open(encoding="utf-8", newline="") as fh:
        points = tuple((float(r["x"]), float(r["y"])) for r in csv.DictReader(fh))
    return Surfaces(
        np.asarray([shape(f["geometry"]) for f in rows], dtype=object),
        np.asarray([KINDS[f["properties"]["SURFACE"]] for f in rows], dtype=object),
        points,
    )


def _off(line: Any, pts: np.ndarray, geoms: np.ndarray, tree: Any) -> np.ndarray:
    """How far each point of ``line`` is from the nearest of ``geoms`` running
    beside it, as every recorded width is read
    (:meth:`flats.geom.curbs.StreetEdges.width_beside`); infinite where none."""
    out = np.full(len(pts), math.inf)
    if tree is None or not len(geoms):
        return out
    pi, gi = tree.query(pts, predicate="dwithin", distance=WIDTH_REACH_FT)
    if not len(pi):
        return out
    turn = np.abs(_bearing(np.asarray([line] * len(pi), dtype=object), pts[pi]) - _bearing(geoms[gi], pts[pi])) % 180.0
    ok = np.minimum(turn, 180.0 - turn) <= PARALLEL_DEG
    np.minimum.at(out, pi[ok], shapely.distance(pts[pi[ok]], geoms[gi[ok]]))
    return out


@dataclass(frozen=True)
class Beside:
    """The record against the street map's centrelines, with the snapshot's
    real pavement (its width lines but the record's own unpaved ones)."""

    surfaces: Surfaces
    paved: np.ndarray
    _tree: Any = field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        if len(self.paved):
            object.__setattr__(self, "_tree", shapely.STRtree(self.paved))

    @classmethod
    def of(cls, edges: Any, surfaces: Surfaces | None = None) -> Beside:
        """Against ``edges`` (:class:`flats.geom.curbs.StreetEdges`), or none."""
        surfaces = load() if surfaces is None else surfaces
        widths = np.asarray([], dtype=object) if edges is None else edges.width_geoms
        return cls(surfaces, widths[~surfaces.own(widths)] if len(widths) else widths)

    def at(self, line: Any, stations: np.ndarray, kind: float) -> np.ndarray:
        """What each of ``line``'s ``stations`` (distances along it) is:
        :data:`KNOWN`, :data:`UNSURE` or "" where the record says nothing of
        it. ``kind`` is the line's regional TYPE."""
        out = np.full(len(stations), "", dtype=object)
        s = self.surfaces
        if not len(s.geoms) or not len(s.tree.query(line, predicate="dwithin", distance=WIDTH_REACH_FT)):
            return out
        pts = shapely.line_interpolate_point(line, stations)
        rough = _off(line, pts, s.geoms, s.tree)
        paved = _off(line, pts, self.paved, self._tree)
        # Where two blocks meet, or two streets of the record run side by side,
        # the nearer one is the street's; with a paved one within reach too,
        # nothing is settled.
        held = np.isfinite(rough) & (rough <= paved + TIE_FT)
        agreed = np.full(len(pts), kind == UNIMPROVED_TYPE)
        if s.seen:
            agreed |= shapely.distance(pts, shapely.multipoints(np.asarray(s.seen))) <= SEEN_FT
        out[held] = np.where(agreed[held] & ~np.isfinite(paved[held]), KNOWN, UNSURE)
        return out


__all__ = [
    "AREA", "GRAVEL", "IMPASSABLE", "KNOWN", "SEEN_PATH", "UNSURE", "Beside", "Surfaces", "load",
]
