"""Whether a public street stops at the lot, to be carried on through it.

Washington County CDC 408-5.3 (or/washington/_unincorporated/
cdc.408.neighborhood-circulation.txt#L263-L265): "For all development which is
not single-family or Duplex residential, on-site streets and/or trails shall
connect to all existing or approved stub streets or trails which abut the
development site". The pod's four-stall court is a "parking lot" under the
county's own uses (Steph 2026-12-05, rulings.yaml
``2026-12-05-washco-parking-lot-definition``), and 408-2.1 C applies 408-4 to
408-9 "To construction of new parking lots" with no Middle Housing exception
(#L64-L66), so 408-5.3 reaches every pod on land no Local Street Connectivity
map shows. 408-6.2 E says the same on the mapped lands (#L372-L373), and
418-2.3 places "all on-site structures in such a way as to not preclude
extension of that stub street into or through the site"
(cdc.418-419.setbacks-height.txt#L47-L49) whatever the use. A street carried
through the lot is a street connection, and "If we have to build a street
connection, the lots won't work anyways" (Steph, the same ruling): the court
fails check ``parking_lot_street``.

"Abut" is read END-ON: the stub street's end meets the site, the way 418-2.3
and 501-8.1 B(8) speak of the stub's "extension ... into or through the
site". A lot beside the stub already fronts it.

What is measured. Quadfit s1's street centrelines give every place a street
ends (:func:`stub_street_rays`), each with the direction it was running. A
ray is SURE where the whole non-alley network stops there AND a public line
(RLIS TYPE not in :data:`~flats.geom.street_end.NOT_PUBLIC`) is the one that
stops, and no other line passes within :data:`NODE_TOL_FT` (an unnoded T is
not an end). A private road's end, or a public street running on as a
private road, is an end but not a sure one: a private street is a "street"
to 408-3.9, a driveway is not, and the file does not tell them apart.

The street's own line, carried on past its end (:func:`stub_street_reading`):

* enters the lot within :data:`~flats.geom.stub_end.ABUT_FT` of a sure end --
  **True**, the stub abuts the lot;
* enters it within that reach of an end that is not sure, or between that
  and :data:`NEAR_FT` (the centreline may be drawn short, or a strip lie
  between), or the lot already covers the line behind the end (a lot drawn
  over the street) -- **None**, unknown;
* misses the lot, or meets it only farther on -- no stub here.

A lot on a cul-de-sac bulb (s4's ``fronts_cul_de_sac``) is reached through
its bulb, which is a turnaround and not a stub: a line carried on that
enters such a lot across one of its street lines is not read. A stub behind
or beside the bulb lot still is.

Residuals, not measured: an APPROVED stub street not yet built is in no
centreline file; a trail stub (408-5.3's "or trails") is held by
``washington_408_accessway`` where the county's TSP trail layer puts one.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Iterable, Sequence

from flats.geom.street_end import NOT_PUBLIC, REACH_FT
from flats.geom.stub_end import ABUT_FT, BACK_FT, Ray, _end_rays, decode_rays, rays_near

#: The site fact, named the way the registry names it.
FACT = "abuts_stub_street"

#: The row key the bridge writes (:func:`stub_street_column`).
ROW_KEY = "stub_streets_json"

#: How far past the end the carried-on line may first meet the lot and the
#: lot still be possibly the stub's: a centreline drawn short of its
#: right-of-way's end, or a strip between. Not a code figure.
NEAR_FT = 80.0

#: An end point this near another street line is a junction drawn without a
#: shared vertex, not an end. Not a code figure.
NODE_TOL_FT = 3.0

#: An entry this near one of a cul-de-sac lot's street lines is through that
#: line: the bulb.
ON_LINE_FT = 1.5


def stub_street_rays(
    geoms: Sequence[Any], types: Sequence[float | int | None], alley: Sequence[bool]
) -> list[Ray]:
    """Every street end as ``(x, y, dx, dy, sure)``, ``sure`` where a public
    street truly stops there (the module docstring). Ends within
    :data:`NODE_TOL_FT` of another line are dropped."""
    import numpy as np
    import shapely

    public, street = [], []
    for g, t, a in zip(geoms, types, alley):
        if a or g is None or g.is_empty:
            continue
        street.append(g)
        known = t is not None and t == t
        if known and int(t) not in NOT_PUBLIC:
            public.append(g)
    whole = _end_rays(street)
    part = _end_rays(public)
    cand = [(k, d, k in part) for k, d in whole.items()]
    cand += [(k, d, False) for k, d in part.items() if k not in whole]
    if not cand:
        return []
    tree = shapely.STRtree(street)
    pts = shapely.points(np.asarray([k for k, _, _ in cand], dtype=float))
    out: list[Ray] = []
    for (key, d, sure), pt in zip(cand, pts):
        near = tree.query(pt, predicate="dwithin", distance=NODE_TOL_FT)
        # The line that ends here is itself within the tolerance; any second
        # line there makes it a junction.
        if len(near) > 1:
            continue
        out.append((float(key[0]), float(key[1]), d[0], d[1], bool(sure)))
    return sorted(out)


def stub_street_column(frame: Any, streets: Path) -> list[str | None]:
    """``stub_streets_json`` for every row of a bridge frame holding
    ``lot_wkb``, from s1's centrelines (:func:`flats.geom.stub_end.rays_near`).
    None everywhere for a file without RLIS TYPE: with no way to tell a
    public street from a driveway, nothing is read."""
    import pandas as pd
    import pyarrow.parquet as pq
    import shapely

    if "lot_wkb" not in frame.columns:
        return [None] * len(frame)
    if not {"type", "alley", "wkb"} <= set(pq.read_schema(streets).names):
        return [None] * len(frame)
    roads = pd.read_parquet(streets, columns=["type", "alley", "wkb"])
    rays = stub_street_rays(
        shapely.from_wkb(roads["wkb"].to_numpy()),
        pd.to_numeric(roads["type"], errors="coerce").tolist(),
        roads["alley"].fillna(False).astype(bool).tolist(),
    )
    lots = [shapely.from_wkb(w) if isinstance(w, (bytes, bytearray)) else None for w in frame["lot_wkb"]]
    return rays_near(lots, rays)


def _on_line(x: float, y: float, edges: Iterable[Any]) -> bool:
    for e in edges:
        ex, ey = e.x2 - e.x1, e.y2 - e.y1
        n2 = ex * ex + ey * ey
        u = 0.0 if n2 <= 0 else max(0.0, min(1.0, ((x - e.x1) * ex + (y - e.y1) * ey) / n2))
        if math.hypot(x - (e.x1 + u * ex), y - (e.y1 + u * ey)) <= ON_LINE_FT:
            return True
    return False


def _ray_reading(lot: Any, ray: Ray, street_edges: Sequence[Any], cul_de_sac: bool) -> bool | None | str:
    """One ray against one lot: True, None, or ``"clear"`` (no stub here)."""
    from shapely.geometry import LineString, Point

    x, y, dx, dy, sure = ray
    start = (x - BACK_FT * dx, y - BACK_FT * dy)
    seg = LineString([start, (x + NEAR_FT * dx, y + NEAR_FT * dy)])
    inter = lot.intersection(seg)
    if inter.is_empty:
        return "clear"
    if lot.contains(Point(start)):
        # The lot covers the street's own line behind its end: a lot drawn
        # over the road, which says nothing about where the road stops.
        return None
    best: tuple[float, float, float] | None = None
    for part in getattr(inter, "geoms", [inter]):
        for px, py in part.coords:
            t = (px - x) * dx + (py - y) * dy
            if best is None or t < best[0]:
                best = (t, px, py)
    if best is None:
        return "clear"
    t, px, py = best
    if cul_de_sac and _on_line(px, py, street_edges):
        return "clear"
    if t <= ABUT_FT:
        return True if sure else None
    return None


def stub_street_reading(
    lot_geom: Any, street_edges: Sequence[Any], rays: Sequence[Ray] | None, *, cul_de_sac: bool = False
) -> bool | None:
    """Whether a stub street abuts the lot: True, False, or None (unknown),
    as the module docstring sets out. None where the rays were not read or
    the lot has no shape."""
    if rays is None or lot_geom is None or lot_geom.is_empty:
        return None
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    unknown = False
    for ray in rays:
        got = _ray_reading(lot, ray, street_edges, cul_de_sac)
        if got is True:
            return True
        if got is None:
            unknown = True
    return None if unknown else False


def observed_stub_street(
    raw: object,
    lot_geom: Any,
    street_edges: Sequence[Any],
    street_end_ft: float | None,
    *,
    cul_de_sac: bool = False,
) -> dict[str, bool]:
    """The fact for one bridge row, as ``configure`` takes it: False where no
    street ends within :data:`~flats.geom.street_end.REACH_FT`; else read off
    ``raw``, the row's ``stub_streets_json``; nothing (unknown) where
    unread. ``cul_de_sac`` is s4's ``fronts_cul_de_sac``."""
    if street_end_ft is not None and street_end_ft == street_end_ft and street_end_ft > REACH_FT:
        return {FACT: False}
    got = stub_street_reading(lot_geom, street_edges, decode_rays(raw), cul_de_sac=cul_de_sac)
    return {} if got is None else {FACT: got}


__all__ = [
    "FACT",
    "NEAR_FT",
    "NODE_TOL_FT",
    "ROW_KEY",
    "observed_stub_street",
    "stub_street_column",
    "stub_street_rays",
    "stub_street_reading",
]
