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
inspections are of 2002 to 2018, so a street may have been paved since.

:data:`UPKEEP` is the second source: the gravel streets the city's crews
regrade ("Gravel Street Maintenance"), the list as it stands this winter. The
regional map's TYPE 2000 is no second source: it may be copied from the record.
How much each takes (rulings.yaml
``2026-12-25-gravel-street-by-the-citys-record-coordinator-call``):

* :data:`KNOWN`: the record calls it unpaved and a second source agrees -- the
  upkeep list, or a reader who saw it unpaved on a dated photo
  (:data:`SEEN_PATH`, :data:`READ_PATH`) -- and no paved street of the record
  runs there too. No truck road: the hose is measured from the nearest street
  that is one.
* :data:`UNSURE`: the record alone; the list alone, where the record says paved
  or has no such street; another record beside it that says paved; or a street
  a reader found paved in part or too narrowly, or could not tell from pavement
  (:data:`PART_PATH` for a street the record calls paved). Whether it is
  paved is a question: a lot the hose reaches only from it is YELLOW
  (FIRE-GRAVEL-STREET), never GREEN and never RED for this alone.

A street of the record a reader saw paved from end to end is taken off both
(:data:`READ_PATH`): the ordinary checks of a paved street decide.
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
UPKEEP = AREA.with_name("gravel-street-upkeep.geojson")
#: ``x,y,street,why``: streets of the record a reader saw unpaved on a dated photo.
SEEN_PATH = Path(__file__).resolve().parents[1] / "config" / "streets_seen_unpaved.csv"
#: ``asset,street,read,why``: a segment of the record (its ASSET) a reader judged
#: whole on dated photos. ``read`` is one of :data:`READS`.
READ_PATH = SEEN_PATH.with_name("street_surface_read.csv")
#: ``x0,y0,x1,y1,street,why``: a stretch of the street map's own centreline where
#: a reader saw no pavement though the record calls the street paved: its pavement
#: ends short of where the map draws the street's end (FOLLOWUPS 591).
PART_PATH = SEEN_PATH.with_name("streets_seen_part_paved.csv")
#: How near the map's centreline such a stretch is drawn.
PART_FT = 3.0
UNPAVED, PAVED, UNSETTLED = "unpaved", "paved", "unsettled"
READS = (UNPAVED, PAVED, UNSETTLED)
#: How far along the street from such a point it is still that street.
SEEN_FT = 60.0
#: The record's words, and what each is.
GRAVEL, IMPASSABLE = "gravel", "impassable"
KINDS = {"GRAVEL": GRAVEL, "UNKNOWN": IMPASSABLE}
#: What a stretch of street map centreline beside the record is
#: (:func:`beside`).
KNOWN, UNSURE = "known", "unsure"
#: A width line this near the record's own segment, end to end, is that segment.
SAME_FT = 1.0
#: Two lines this close to equally near a point are both beside it.
TIE_FT = 1.0
#: The upkeep list is drawn by hand off some centrelines, by up to 18 ft: a
#: stretch this near a street, along it, is that street.
UPKEEP_FT = 20.0


@dataclass(frozen=True)
class Surfaces:
    """The record's unpaved segments, indexed, and what each is."""

    geoms: np.ndarray
    kinds: np.ndarray
    seen: tuple[tuple[float, float], ...] = ()
    #: What a reader said of each segment: :data:`UNPAVED`, :data:`UNSETTLED` or "".
    reads: np.ndarray | None = None
    #: The stretches of the upkeep list.
    listed: np.ndarray = field(default_factory=lambda: np.asarray([], dtype=object))
    #: The stretches of :data:`PART_PATH`.
    part: np.ndarray = field(default_factory=lambda: np.asarray([], dtype=object))
    #: Those of ``listed`` on no street the record calls unpaved.
    alone: np.ndarray = field(init=False, repr=False, compare=False, default=None)
    tree: Any = field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        tree = shapely.STRtree(self.geoms)
        object.__setattr__(self, "tree", tree)
        mids = shapely.line_interpolate_point(self.listed, 0.5, normalized=True) if len(self.listed) else self.listed
        on = {int(i) for i in tree.query(mids, predicate="dwithin", distance=UPKEEP_FT)[0]} if len(mids) else set()
        object.__setattr__(self, "alone", self.listed[[i not in on for i in range(len(self.listed))]])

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
        calls none of them unpaved or one of the ``paved`` lines is as near. A
        stretch on the upkeep list alone is gravel, whatever the record says of
        the same street."""
        got = self.tree.query(box, predicate="intersects")
        at = shapely.Point(x, y)
        if not len(got):
            mine = self.alone[shapely.intersects(self.alone, box)] if len(self.alone) else self.alone
            if not len(mine):
                return ""
            off = float(shapely.distance(shapely.intersection(mine, box), at).min())
            near = math.inf if not len(paved) else float(shapely.distance(shapely.intersection(paved, box), at).min())
            return GRAVEL if off <= near + UPKEEP_FT else ""
        off = shapely.distance(shapely.intersection(self.geoms[got], box), at)
        k = int(off.argmin())
        if len(paved) and float(shapely.distance(shapely.intersection(paved, box), at).min()) <= off[k] + TIE_FT:
            return ""
        return str(self.kinds[got[k]])


def read(path: Path = READ_PATH) -> dict[str, str]:
    """What a reader said of each segment of the record, by its ASSET."""
    with path.open(encoding="utf-8", newline="") as fh:
        got = {r["asset"]: r["read"] for r in csv.DictReader(fh)}
    if bad := {k: v for k, v in got.items() if v not in READS}:
        raise ValueError(f"{path.name}: not one of {READS}: {bad}")
    return got


@lru_cache(maxsize=2)
def load(area: Path = AREA, seen: Path = SEEN_PATH, reads: Path = READ_PATH, upkeep: Path = UPKEEP,
         part: Path = PART_PATH) -> Surfaces:
    """The stored record and upkeep list, less the streets seen paved, with the
    stretches seen without pavement."""
    from shapely.geometry import LineString, shape

    said = read(reads)
    every = json.loads(area.read_text(encoding="utf-8"))["features"]
    rows = [f for f in every if said.get(f["properties"]["ASSET"]) != PAVED]
    paved = [shape(f["geometry"]) for f in every if said.get(f["properties"]["ASSET"]) == PAVED]
    listed = [shape(f["geometry"]) for f in json.loads(upkeep.read_text(encoding="utf-8"))["features"]]
    listed = [g for g in listed if not any(g.hausdorff_distance(p) <= UPKEEP_FT for p in paved)]
    with seen.open(encoding="utf-8", newline="") as fh:
        points = tuple((float(r["x"]), float(r["y"])) for r in csv.DictReader(fh))
    with part.open(encoding="utf-8", newline="") as fh:
        bare = [LineString([(float(r["x0"]), float(r["y0"])), (float(r["x1"]), float(r["y1"]))]) for r in csv.DictReader(fh)]
    return Surfaces(
        np.asarray([shape(f["geometry"]) for f in rows], dtype=object),
        np.asarray([KINDS[f["properties"]["SURFACE"]] for f in rows], dtype=object),
        points,
        np.asarray([said.get(f["properties"]["ASSET"], "") for f in rows], dtype=object),
        np.asarray(listed, dtype=object),
        np.asarray(bare, dtype=object),
    )


def _off(line: Any, pts: np.ndarray, geoms: np.ndarray, tree: Any, reach: float = WIDTH_REACH_FT) -> np.ndarray:
    """How far each point of ``line`` is from the nearest of ``geoms`` running
    beside it, as every recorded width is read
    (:meth:`flats.geom.curbs.StreetEdges.width_beside`); infinite where none."""
    out = np.full(len(pts), math.inf)
    if tree is None or not len(geoms):
        return out
    pi, gi = tree.query(pts, predicate="dwithin", distance=reach)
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
    #: Trees of the upkeep list, of its stretches on no street of the record,
    #: and of the record's segments by what a reader said of them.
    _listed: Any = field(init=False, repr=False, compare=False, default=None)
    _alone: Any = field(init=False, repr=False, compare=False, default=None)
    _read: Any = field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        s = self.surfaces
        reads = np.full(len(s.geoms), "", dtype=object) if s.reads is None else s.reads
        by = {k: s.geoms[reads == k] for k in (UNPAVED, UNSETTLED)}
        for name, value in (
            ("_tree", shapely.STRtree(self.paved) if len(self.paved) else None),
            ("_listed", shapely.STRtree(s.listed)), ("_alone", shapely.STRtree(s.alone)),
            ("_read", {k: (g, shapely.STRtree(g)) for k, g in by.items()}),
        ):
            object.__setattr__(self, name, value)

    @classmethod
    def of(cls, edges: Any, surfaces: Surfaces | None = None) -> Beside:
        """Against ``edges`` (:class:`flats.geom.curbs.StreetEdges`), or none."""
        surfaces = load() if surfaces is None else surfaces
        widths = np.asarray([], dtype=object) if edges is None else edges.width_geoms
        return cls(surfaces, widths[~surfaces.own(widths)] if len(widths) else widths)

    def at(self, line: Any, stations: np.ndarray) -> np.ndarray:
        """What each of ``line``'s ``stations`` (distances along it) is:
        :data:`KNOWN`, :data:`UNSURE` or "" where neither the record nor the
        upkeep list says anything of it."""
        out = np.full(len(stations), "", dtype=object)
        s = self.surfaces
        bare = s.part[shapely.dwithin(s.part, line, PART_FT)] if len(s.part) else s.part
        if not len(bare) and not any(
            len(t.query(line, predicate="dwithin", distance=UPKEEP_FT)) for t in (s.tree, self._alone)
        ):
            return out
        pts = shapely.line_interpolate_point(line, stations)
        rough = _off(line, pts, s.geoms, s.tree)
        paved = _off(line, pts, self.paved, self._tree)
        # Where two blocks meet, or two streets of the record run side by side,
        # the nearer one is the street's; with a paved one within reach too,
        # nothing is settled.
        held = np.isfinite(rough) & (rough <= paved + TIE_FT)
        read = {k: _off(line, pts, *got) <= rough for k, got in self._read.items()}
        agreed = np.isfinite(_off(line, pts, s.listed, self._listed, UPKEEP_FT)) | (read[UNPAVED] & np.isfinite(rough))
        if s.seen:
            agreed |= shapely.distance(pts, shapely.multipoints(np.asarray(s.seen))) <= SEEN_FT
        agreed &= ~np.isfinite(paved) & ~read[UNSETTLED]
        out[np.isfinite(_off(line, pts, s.alone, self._alone, UPKEEP_FT))] = UNSURE
        out[held] = np.where(agreed[held], KNOWN, UNSURE)
        for g in bare:
            out[(out != KNOWN) & np.isfinite(_off(line, pts, np.asarray([g]), shapely.STRtree([g]), PART_FT))] = UNSURE
        return out


__all__ = [
    "AREA", "GRAVEL", "IMPASSABLE", "KNOWN", "PART_PATH", "READ_PATH", "READS", "SEEN_PATH", "UNSURE", "UPKEEP", "Beside", "Surfaces",
    "load", "read",
]
