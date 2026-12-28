"""Streets whose own record says the paving is too narrow for a fire truck
(FOLLOWUPS 515).

:func:`flats.fit.fire_roads.row_spans` asked for a street's recorded paving
only where the strip between the private lots was under 22 ft, and there only
to CLEAR it. A street recorded 12 to 19 ft wide on a 40 ft strip was never
looked at, and the truck was stood on it: SW Haines St, 16 ft, beside Portland
1S1E31CB  -07100; SW 66th Ave, 18 ft, beside Washington County 1S124DD00503.
Here the same record is read first. Where it says less than the road's clear
width (20 ft: OFC 503.2.1, ``or/ofc.2025.applications-guide.txt#L171-L173``;
Canby's 26 ft), the street is narrow however wide its strip is, and is held as
the narrow strips are: a lot the hose reaches only along it is YELLOW with
FIRE-NARROW-STREET, never GREEN and never RED for this alone.

The guides allow a 12 ft surface for three dwelling units or fewer
(``or/ofc.2025.applications-guide.txt#L174-L175``), and Tualatin Valley Fire &
Rescue for a drive serving two one- or two-family dwellings
(``or/tvfr.2025.residential-guide.txt#L177-L178``). The pod is four homes, and
a public street serves its neighbours too: neither reaches it.

What is recorded: the widths of the run's snapshot
(:data:`flats.geom.curbs.WIDTH_KEYS`: Portland, Multnomah County's roads,
Wilsonville) and the roads Washington County maintains, held in the repo
(:data:`AREA`). A Washington width set aside there because it cannot hold the
lanes recorded beside it (``UNUSED_FT``) is under 20 ft all the same, and is
read here: which of the two figures is wrong is not known, and a street that
may be too narrow is held. Washington's widths only hold a street here; none
clears one. A lane on private lots, which no city records, is read off the aerial
where it was looked at (:mod:`flats.geom.private_lanes`, FOLLOWUPS 587), and only
held too. A street with no record reads as it did.

Two records say less than the road is, found on the winter 2024 aerial
(portlandmaps.com, 2026-12-24), and are not read as thin (:func:`wider`):

* Portland's ``PaveWidth`` is the city's asphalt alone. On a curbed street
  (``Curb`` Y) its own ``RoadWidth`` is curb to curb, concrete parking strips
  and gutters with it: SE Liebe St, 10 ft against 28 and 27 on the picture.
  Where the curbs PBOT draws stand that far apart too, the street is as wide
  as they are. Where they do not, or only a shoulder's edge is drawn, or the
  street has no curb, ``PaveWidth`` stands (N Crawford St, 14 against 24, is
  14 on the picture).
* Multnomah County keeps some roads one side at a time, at half the
  right-of-way (25, 30 or 45 ft: :data:`HALF_ROW_FT`): Orient Dr, 15 ft, is
  29 on the picture, Cornell Rd, 10 ft, is 23. A width beside such a figure is
  half the road.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Collection, Sequence

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry

from flats.geom import curbs, private_lanes
from flats.geom.curbs import WIDTH_REACH_FT, StreetEdges
from flats.rules.loader import AREAS_ROOT

#: Washington County's recorded pavement widths, held in the repo.
AREA = AREAS_ROOT / "or" / "washington" / "pavement-width.geojson"

#: Multnomah County ``ROWwidth`` figures that are half a 50, 60 or 90 ft
#: right-of-way: the row is one side of the road.
HALF_ROW_FT = frozenset({25.0, 30.0, 45.0})
#: PBOT ``CurbType`` of a drawn edge that is a shoulder's, not a curb.
SHOULDER = 3140
#: How far short of the recorded curb-to-curb width the drawn curbs may stand
#: and still say the same street (both are given to about a foot).
AGREE_FT = 1.0
#: The spacing the drawn curbs are read at along a street, how far off its line
#: one is looked for, and the fewest places both must be found at.
_STEP_FT, _LOOK_FT, _FEWEST = 20.0, 30.0, 3
#: The widest clear width asked for (Canby's 26 ft): a record at or over it is
#: never thin.
_WIDEST_FT = 26.0


def _washington() -> list[tuple[BaseGeometry, float]]:
    from shapely.geometry import shape

    out = []
    for f in json.loads(AREA.read_text(encoding="utf-8"))["features"]:
        props = f["properties"]
        width = props["WIDTH_FT"] if props["WIDTH_FT"] is not None else props["UNUSED_FT"]
        out.append((shape(f["geometry"]), float(width)))
    return out


def curb_to_curb(line: BaseGeometry, curb_lines: np.ndarray, tree: shapely.STRtree) -> float | None:
    """The middle distance between the curbs drawn either side of ``line``;
    None where both are found at fewer than three places along it."""
    found: list[float] = []
    for part in getattr(line, "geoms", [line]):
        at = np.arange(_STEP_FT / 2, part.length, _STEP_FT)
        if not len(at):
            continue
        a = shapely.get_coordinates(shapely.line_interpolate_point(part, np.maximum(at - 2.0, 0.0)))
        b = shapely.get_coordinates(shapely.line_interpolate_point(part, np.minimum(at + 2.0, part.length)))
        run = np.hypot(*(b - a).T)
        mid, way = (a + b) / 2, (b - a) / np.maximum(run, 1e-9)[:, None]
        side = np.stack([-way[:, 1], way[:, 0]], axis=1)
        reach = []
        for sign in (1.0, -1.0):
            ray = shapely.linestrings(np.stack([mid, mid + sign * side * _LOOK_FT], axis=1))
            near = np.full(len(at), np.inf)
            ri, ci = tree.query(ray, predicate="intersects")
            if len(ri):
                hit = shapely.distance(shapely.points(mid[ri]), shapely.intersection(ray[ri], curb_lines[ci]))
                np.minimum.at(near, ri, hit)
            reach.append(near)
        both = reach[0] + reach[1]
        found += both[np.isfinite(both)].tolist()
    return float(np.median(found)) if len(found) >= _FEWEST else None


def wider(sources: Path | None) -> list[tuple[bytes, float]]:
    """The records of an acquire snapshot whose own figures say the road is
    wider than the width kept for it (module docstring): the line, and how wide
    the road is by them. Portland's curbed streets, at the lesser of the
    recorded and the drawn curb-to-curb width; Multnomah County's half roads,
    at twice the half."""
    from shapely.geometry import shape

    from flats.ingest.delta import iter_features

    if sources is None:
        return []
    manifest = curbs._manifest(sources)
    out: list[tuple[bytes, float]] = []
    path = curbs._dataset_path(sources, manifest, "road_width_multnomah")
    if path.is_file():
        for f in iter_features(path):
            props = f.get("properties") or {}
            width = props.get("RoadWidth")
            if f.get("geometry") and width and props.get("ROWwidth") in HALF_ROW_FT:
                out.append((shape(f["geometry"]).wkb, 2.0 * float(width)))
    path = curbs._dataset_path(sources, manifest, "pave_width_portland")
    drawn = curbs._dataset_path(sources, manifest, "curbs_portland")
    if path.is_file() and drawn.is_file():
        streets = []
        for f in iter_features(path):
            props = f.get("properties") or {}
            kept, road = props.get("PaveWidth"), props.get("RoadWidth")
            if f.get("geometry") and props.get("Curb") == "Y" and kept and road and kept < _WIDEST_FT and road > kept:
                streets.append((shape(f["geometry"]), float(road)))
        if streets:
            lines = []
            for f in iter_features(drawn):
                props = f.get("properties") or {}
                if (
                    f.get("geometry")
                    and props.get("CurbType") != SHOULDER
                    and str(props.get("CurbStyle") or "") not in {*curbs.SKIP_STYLES, "SHOULDER"}
                ):
                    lines.append(shape(f["geometry"]))
            curb_lines = np.asarray(lines, dtype=object)
            tree = shapely.STRtree(curb_lines)
            for street, road in streets:
                apart = curb_to_curb(street, curb_lines, tree)
                if apart is not None and apart >= road - AGREE_FT:
                    out.append((street.wkb, road))
    return out


def thin(
    edges: Any,
    clear_ft: float,
    more: Sequence[tuple[BaseGeometry, float]] | None = None,
    wide: Collection[tuple[bytes, float]] = (),
) -> StreetEdges:
    """The recorded widths under ``clear_ft``, indexed: those of ``edges``
    (a snapshot's, or None) but the ones ``wide`` (:func:`wider`) says are
    ``clear_ft`` or more, and ``more`` (Washington County's, and the private
    lanes' measured, where None)."""
    widths = list([*_washington(), *private_lanes.widths()] if more is None else more)
    if edges is not None:
        clear = {line for line, ft in wide if ft >= clear_ft}
        widths += [(g, w) for g, w in zip(edges.width_geoms, edges.width_ft) if w < clear_ft and g.wkb not in clear]
    return StreetEdges.build(widths=[(g, w) for g, w in widths if w < clear_ft])


def beside(line: BaseGeometry, at: np.ndarray, narrow: StreetEdges | None) -> np.ndarray:
    """Which of ``line``'s stations (distances ``at`` along it) a width of
    ``narrow`` runs beside, read as every recorded width is
    (:meth:`flats.geom.curbs.StreetEdges.width_beside`)."""
    out = np.zeros(len(at), dtype=bool)
    if narrow is None or narrow._widths is None:
        return out
    if not len(narrow._widths.query(line, predicate="dwithin", distance=WIDTH_REACH_FT)):
        return out
    feet = shapely.get_coordinates(shapely.line_interpolate_point(line, at))
    return np.isfinite(narrow.width_beside(feet, np.asarray([line] * len(at), dtype=object)))


__all__ = ["AREA", "HALF_ROW_FT", "beside", "curb_to_curb", "thin", "wider"]
