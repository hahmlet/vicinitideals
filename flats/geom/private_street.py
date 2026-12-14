"""Whether a lot's only street is a private one (fg6 leftovers, 2026-12-12).

Some codes cap the homes a private street may serve: West Linn CDC 48.030(D)
makes "Access to five or more single-family homes" a public street, waivable
only by variance (``flats/config/private_street_homes.yaml`` holds the place,
its quote and why the cap is held, not applied).

Two readings say a street line is private:

* s4 drew it from a private road or unnamed drive (``street_kind_json``
  ``drive``, ``drive_on_lot``, ``drive_off_lot``: RLIS TYPE 1700 / 1800);
* the street runs on a tax lot: just across the line lies a PRIVATE lot of
  the taxlot fabric (right-of-way, river and rail polygons are not private,
  :data:`flats.ingest.normalize.NOT_A_TAXLOT_RE`), as on a street built in
  an HOA tract that RLIS still draws as an ordinary local street
  (21E24DD00207: Windham Oaks Ct, TYPE 1500, in tract 21E24DD00210).

The bridge records the second per street line (:func:`on_parcel`,
``private_street_json``); :func:`private_only` reads both off a row.
"""

from __future__ import annotations

import functools
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "private_street_homes.yaml"
#: The bridge row key: one entry per street line (s4 class ``F``) in
#: ``edges_json`` order, True (on a private lot), False (open right-of-way)
#: or None (unread).
ROW_KEY = "private_street_json"
STREET_CLASS = "F"
#: s4's street kinds for a line only a private road or drive makes
#: (:data:`flats.ingest.quadfit.DRIVE_STREET_KINDS`).
DRIVE_KINDS: frozenset[str] = frozenset({"drive", "drive_on_lot", "drive_off_lot"})
#: Where along a line the points are set (s4's ``ALLEY_SAMPLES``).
SAMPLES: tuple[float, ...] = (0.1, 0.3, 0.5, 0.7, 0.9)
#: How far off the lot a point is set: inside any street's pavement, short of
#: the lot across even on a 20 ft private road.
OFF_FT = 5.0
#: How far inside the lot the point lies that says which polygons are the
#: lot itself (or stacked on it) and are looked through.
SELF_FT = 2.0
#: Points that must land on a private lot for the line to be read private,
#: and on none for it to be read public: a majority of :data:`SAMPLES`.
MIN_READ = len(SAMPLES) // 2 + 1
#: A street line shorter than this (a rounded corner's chord) is not read.
MIN_EDGE_FT = 15.0


@dataclass(frozen=True, slots=True)
class Place:
    layer_id: str
    section: str
    max_homes_on_private: int
    quote: str
    reaches: str
    single_family: str


@functools.lru_cache(maxsize=2)
def load(path: Path = CONFIG) -> dict[str, Place]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {
        str(k): Place(
            layer_id=str(k),
            section=str(v["section"]),
            max_homes_on_private=int(v["max_homes_on_private"]),
            quote=str(v["quote"]),
            reaches=str(v["reaches"]),
            single_family=str(v["single_family"]),
        )
        for k, v in (doc.get("places") or {}).items()
    }


def place_for(layer_id: str | None) -> Place | None:
    """The cap reaching lots of ``layer_id``, or None."""
    return load().get(str(layer_id or ""))


def applies(layer_id: str | None) -> bool:
    return place_for(layer_id) is not None


def _outward(x1: float, y1: float, x2: float, y2: float, lot: Any) -> tuple[float, float] | None:
    from shapely.geometry import Point

    n = math.hypot(x2 - x1, y2 - y1)
    if n == 0:
        return None
    nx, ny = -(y2 - y1) / n, (x2 - x1) / n
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    left = lot.contains(Point(mx + nx * 0.5, my + ny * 0.5))
    right = lot.contains(Point(mx - nx * 0.5, my - ny * 0.5))
    if left == right:
        return None
    return (-nx, -ny) if left else (nx, ny)


def on_parcel(edge: Sequence[Any], lot: Any, tree: Any, polys: Sequence[Any]) -> bool | None:
    """Whether the street beside one street lot line runs on a private lot of
    the taxlot fabric (``polys``, indexed by ``tree``): True where a majority
    of the :data:`SAMPLES` points :data:`OFF_FT` off the lot land on one
    (other than the lot itself or anything stacked on it), False where a
    majority land on none, else None (unread; also a short line or one whose
    outward side the lot's shape does not tell)."""
    from shapely.geometry import Point

    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    if math.hypot(x2 - x1, y2 - y1) < MIN_EDGE_FT or lot is None or lot.is_empty:
        return None
    out = _outward(x1, y1, x2, y2, lot)
    if out is None:
        return None
    ox, oy = out
    hits = misses = 0
    for f in SAMPLES:
        px, py = x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
        inside = Point(px - ox * SELF_FT, py - oy * SELF_FT)
        probe = Point(px + ox * OFF_FT, py + oy * OFF_FT)
        found = False
        for i in tree.query(probe, predicate="intersects"):
            poly = polys[int(i)]
            if poly.contains(inside):
                continue
            found = True
            break
        hits += found
        misses += not found
    if hits >= MIN_READ:
        return True
    if misses >= MIN_READ:
        return False
    return None


def lines(edges: Sequence[Sequence[Any]], lot: Any, tree: Any, polys: Sequence[Any]) -> list[bool | None]:
    """:func:`on_parcel` for every street line of one lot (s4 ``edges_json``),
    in order: the bridge's ``private_street_json``."""
    return [on_parcel(e, lot, tree, polys) for e in edges if len(e) > 4 and e[4] == STREET_CLASS]


def private_only(row: Mapping[str, Any]) -> bool:
    """Whether every street line of the row is private -- s4 drew it from a
    private road or drive (:data:`DRIVE_KINDS`) or it runs on a private lot
    (:data:`ROW_KEY` True) -- and at least one is read so: no line is read
    as open right-of-way. A line read neither way (short, unread, no kind)
    does not open the lot; a row with no street lines, or neither reading,
    is False (a landlocked lot keeps its own NO_FRONTAGE answer)."""
    try:
        edges = json.loads(row.get("edges_json") or "[]")
        kinds = json.loads(row.get("street_kind_json") or "null")
        parcel = json.loads(row.get(ROW_KEY) or "null")
    except (TypeError, ValueError):
        return False
    street = [i for i, e in enumerate(edges) if len(e) > 4 and e[4] == STREET_CLASS]
    if not street:
        return False
    if not isinstance(kinds, list) or len(kinds) != len(edges):
        kinds = [None] * len(edges)
    if not isinstance(parcel, list) or len(parcel) != len(street):
        parcel = [None] * len(street)
    private = 0
    for j, i in enumerate(street):
        drive = kinds[i] in DRIVE_KINDS
        if drive or parcel[j] is True:
            private += 1
        elif parcel[j] is False:
            return False
    return private > 0


__all__ = [
    "CONFIG",
    "DRIVE_KINDS",
    "ROW_KEY",
    "Place",
    "applies",
    "lines",
    "load",
    "on_parcel",
    "place_for",
    "private_only",
]
