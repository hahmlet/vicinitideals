"""Whether a lot lies inside an area a layer traced itself (``drawn_areas``).

Some codes switch a use on inside a boundary they draw within a zone and
publish only as a picture. Tualatin's Residential Sub-District is ten blocks
of Comprehensive Plan Map 10-3 (TDC 58.200(2)(a)), and housing is permitted
in the CC zone there and nowhere else; the city's GIS has no layer for the
blocks. The layer traces the area into a GeoJSON file
(:class:`flats.rules.model.DrawnArea`) and this module answers the fact for
each lot of the zones the area names. The same holds for a boundary a city
publishes apart from its zoning (West Linn's Willamette Historic District)
and for one the code draws in words along a named street (Gresham's "land
lying north of Marine Drive").

**The answer is the share of the lot inside.** At least
:data:`INSIDE_SHARE` of the lot's area inside is True; at most
:data:`OUTSIDE_SHARE` is False; anything between is a lot the line cuts
through, and is left unanswered -- the lot screens UNKNOWN on the fact
exactly as if nothing had been traced. A tracing built from the taxlots the
map draws (Tualatin's is) puts every lot the map puts in a block wholly
inside and every other lot wholly outside; the band is for a lot split or
merged since the map was drawn.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from flats.geom.split_zone import PIECE_MIN_SQFT
from flats.rules.loader import AREAS_ROOT

#: At least this share of the lot inside the area is inside.
INSIDE_SHARE = 0.9
#: At most this share inside is outside.
OUTSIDE_SHARE = 0.1


@lru_cache(maxsize=None)
def load_area(file: str) -> Any:
    """The traced area in ``file`` (under ``flats/config/areas``) as one
    shapely geometry in EPSG:2913, every feature unioned."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    return unary_union([shape(f["geometry"]).buffer(0) for f in data["features"]])


def share_inside(lot_geom: Any, area: Any) -> float | None:
    """The share of ``lot_geom``'s area inside ``area``; None for a lot with
    no area to share."""
    if lot_geom is None or lot_geom.is_empty or lot_geom.area <= 0:
        return None
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    return lot.intersection(area).area / lot.area


def observed_drawn(lot_geom: Any, area: Any) -> bool | None:
    """Whether the lot lies inside ``area``: True, False, or None where the
    boundary cuts through it (or the lot has no shape)."""
    share = share_inside(lot_geom, area)
    if share is None:
        return None
    if share >= INSIDE_SHARE:
        return True
    if share <= OUTSIDE_SHARE:
        return False
    return None


#: The other side of an answered lot smaller than this is the tracing's line
#: failing to meet the taxlot fabric, not ground the lot holds on that side:
#: the split-zone reading's own noise line, so a district line and a zone line
#: are read alike.
EDGE_MIN_SQFT = PIECE_MIN_SQFT


def edge_piece(lot_geom: Any, area: Any, answer: bool) -> Any | None:
    """The ground of a lot answered ``answer`` that lies on the other side of
    ``area``'s line (FOLLOWUPS 188): outside it for a lot answered inside, in
    it for one answered outside. None where that ground is under
    :data:`EDGE_MIN_SQFT` or the lot has no shape.

    An answered lot is at least :data:`INSIDE_SHARE` on one side, so the
    district's rules were applied (or not) to the whole of it; a building
    standing on this piece stands where the other answer holds -- the same
    question a lot in two zoning districts asks (ruling 2026-10-14-split-zones).
    """
    if lot_geom is None or lot_geom.is_empty or lot_geom.area <= 0:
        return None
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    piece = lot.difference(area) if answer else lot.intersection(area)
    if piece.is_empty or piece.area < EDGE_MIN_SQFT:
        return None
    return piece


#: A lot is shrunk this far before it is asked whether it touches a traced
#: permit area, so a shared lot line is not a touch (quadfit's s5o does the
#: same for every overlay flag).
TOUCH_SHRINK_FT = 0.5


@lru_cache(maxsize=None)
def load_edged_area(file: str) -> Any:
    """The traced area in ``file`` with each feature grown by its own
    ``EDGE_FT`` property, as one prepared shapely geometry in EPSG:2913.

    A boundary traced off a printed map is only as sharp as the line the
    map draws it with; ``EDGE_FT`` is that width on the ground, stated per
    feature in the file, and a lot within it is read as touching. A feature
    taken from a published layer states 0.
    """
    import shapely
    from shapely.geometry import shape

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    parts = []
    for f in data["features"]:
        geom = shape(f["geometry"]).buffer(0)
        edge = float((f.get("properties") or {}).get("EDGE_FT") or 0.0)
        parts.append(geom.buffer(edge) if edge > 0 else geom)
    area = shapely.union_all(parts)
    shapely.prepare(area)
    return area


def touches_area(lot_geom: Any, area: Any) -> bool:
    """Whether any of the lot, less a :data:`TOUCH_SHRINK_FT` rim, lies in
    ``area``. False for a lot with no shape: nothing was measured."""
    if lot_geom is None or lot_geom.is_empty:
        return False
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    inner = lot.buffer(-TOUCH_SHRINK_FT)
    if inner.is_empty:
        inner = lot
    return bool(area.intersects(inner))


@lru_cache(maxsize=None)
def edge_ft(file: str) -> float:
    """The widest ``EDGE_FT`` any feature of the traced area in ``file``
    states: how far off the tracing's line can be, on the ground."""
    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    return max((float((f.get("properties") or {}).get("EDGE_FT") or 0.0) for f in data["features"]), default=0.0)


@lru_cache(maxsize=None)
def load_core_area(file: str) -> Any:
    """The traced area in ``file`` less a rim :func:`edge_ft` wide: the
    ground that is inside it wherever in its drawn line the true edge runs.
    One prepared geometry; the features are unioned first, so two that
    share an edge lose no rim along it."""
    import shapely

    core = load_area(file).buffer(-edge_ft(file))
    shapely.prepare(core)
    return core


def reaches_past_edge(lot_geom: Any, file: str) -> bool:
    """Whether the traced area in ``file`` is on this lot by more than its
    own drawn line could explain (:func:`edge_ft`, 14 ft for a 1 pt line
    on a 1:12,000 sheet). True when either holds:

    * the area reaches further into the lot than that width -- the lot,
      inset by it, still meets the traced area;
    * the lot reaches further into the area than that width -- the lot
      (less the :data:`TOUCH_SHRINK_FT` rim) meets :func:`load_core_area`.

    False for an overlap that is everywhere within that width of both the
    lot's line and the area's: a strip along a shared line, which a tracing
    cannot tell from its own error. Two tests because each alone misses a
    case: a lot too narrow to survive the inset lying wholly inside the
    area, and a corridor of the area too thin to survive the erosion
    crossing the middle of a lot. False for a lot with no shape."""
    if lot_geom is None or lot_geom.is_empty:
        return False
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    edge = edge_ft(file)
    if edge <= 0:
        return touches_area(lot, load_area(file))
    core = load_core_area(file)
    if not core.is_empty and touches_area(lot, core):
        return True
    inner = lot.buffer(-edge)
    return bool(not inner.is_empty and load_area(file).intersects(inner))


# --- a line the code measures from (``within_ft``) ----------------------
#
# Some codes reach a lot by its distance to one edge of an area, not by the
# lot lying inside it: Oregon City's Thimble Creek southern perimeter
# transition binds a lot "where any portion of a lot is within twenty feet of
# the southern boundary" (OCMC 17.10.070.C.1-3). A share test cannot answer
# that -- a lot whose last few feet reach the strip is mostly outside it --
# so such an area is traced as the LINE the code measures from, and the
# answer is whether any of the lot comes within the stated distance of it.


@lru_cache(maxsize=None)
def load_line(file: str) -> Any:
    """The traced line in ``file`` (under ``flats/config/areas``) as one
    shapely geometry in EPSG:2913, every feature unioned. Not buffered: a
    polygon's ``buffer(0)`` would erase a line."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    return unary_union([shape(f["geometry"]) for f in data["features"] if not _released(f)])


def _released(feature: dict) -> bool:
    """A stretch of a traced line kept in the file for the record but
    answering no lot (``RELEASED: true``): a planned street built since,
    which the screen measures as the real street it now is (coordinator call
    2026-12-05-wilsonville-built-future-streets)."""
    return (feature.get("properties") or {}).get("RELEASED") is True


@lru_cache(maxsize=None)
def line_edge_ft(file: str) -> float:
    """The widest ``EDGE_FT`` any feature of the traced line in ``file``
    states: how far the tracing may sit from the true line on the ground
    (the boundary layer against the taxlot fabric). It is added to the
    code's distance, so a lot the error could put inside is held."""
    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    return max(
        (float((f.get("properties") or {}).get("EDGE_FT") or 0.0) for f in data["features"] if not _released(f)),
        default=0.0,
    )


def within_line(lot_geom: Any, line: Any, ft: float) -> bool | None:
    """Whether ANY portion of the lot comes within ``ft`` feet of ``line``:
    True or False, never a share. None for a lot with no shape -- nothing
    was measured, and the lot screens UNKNOWN on the fact."""
    if lot_geom is None or lot_geom.is_empty:
        return None
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    return bool(lot.distance(line) <= ft)


@lru_cache(maxsize=None)
def line_reaches(file: str) -> tuple[tuple[Any, float | None, float], ...] | None:
    """Each feature of the traced line in ``file`` with its own reach, when
    any feature states ``WITHIN_FT``: ``(geometry, WITHIN_FT or None,
    EDGE_FT)``. A file whose lines are of different kinds (Wilsonville's
    planned streets: an arterial's setback reaches further than a local
    street's, and a schematic figure sits further from the ground than a
    city vector) says each line's distance itself. None for a file no
    feature of which states one: the area's single ``within_ft`` and the
    widest edge answer it, as before."""
    from shapely.geometry import shape

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    feats = data["features"]
    if not any((f.get("properties") or {}).get("WITHIN_FT") is not None for f in feats):
        return None
    out = []
    for f in feats:
        if _released(f):
            continue
        props = f.get("properties") or {}
        within = props.get("WITHIN_FT")
        out.append(
            (
                shape(f["geometry"]),
                None if within is None else float(within),
                float(props.get("EDGE_FT") or 0.0),
            )
        )
    return tuple(out)


def observed_within(lot_geom: Any, file: str, ft: float) -> bool | None:
    """:func:`within_line` against the line traced in ``file``, the code's
    ``ft`` widened by the tracing's own :func:`line_edge_ft`. Where the
    file's features state their own reach (:func:`line_reaches`), the lot is
    within when it comes within any feature's ``WITHIN_FT`` (else ``ft``)
    plus that feature's ``EDGE_FT``."""
    reaches = line_reaches(file)
    if reaches is None:
        return within_line(lot_geom, load_line(file), ft + line_edge_ft(file))
    if lot_geom is None or lot_geom.is_empty:
        return None
    return any(
        within_line(lot_geom, geom, (ft if within is None else within) + edge)
        for geom, within, edge in reaches
    )
