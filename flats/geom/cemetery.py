"""Cemeteries and graveyards: which lots are one, and which hold graves (FOLLOWUPS 347).

A cemetery is ground nobody builds on, whoever owns it, so it is read apart
from the parks and schools of :mod:`flats.geom.institutional` (whose Metro
layer is taken only where a public body owns the land: two cemeteries in three
are private). Four sources, none complete alone, are read together:

* outlines: OpenStreetMap's and Metro's Cemetery class;
* the county tax lot record's own words ("CEMETERY LAND", a class of
  CEMETERY/MAUSOLEUM), which describe the whole tax lot;
* an owner whose name is a cemetery's, or a funeral home the record taxes as
  cemetery land: not proof of graves;
* lone points: one family plot or headstone no outline shows.

**The answers.** :data:`RED` where the outlines cover ``min_share`` of the lot
or the record says the lot is a cemetery. :data:`HOLD` -- YELLOW, never GREEN
-- where graves are drawn on less of it, may be on it (a point, an owner), or
a person looked and could not rule them out. Nothing at all where the only
touch is a tracing drift (``drift_ft``) or the look cleared it.

**What it cannot see.** A grave no source marks. Everything here is a pure
function of the lots' outlines and the layer handed in, in feet.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "cemetery.yaml"
#: The category an institutional row carries for a cemetery.
CATEGORY = "cemetery"
RED = "red"
HOLD = "hold"
CLEAR = "clear"

#: What a tax lot record says: the lot is a cemetery, or only may be one.
IS_ONE = "cemetery"
MAY_BE = "may_be"

_LAND = re.compile(r"CEMETERY LAND|CEMETERY/MAUSOLEUM")
_FUNERAL = re.compile(r"FUNERAL|MORTUARY")
#: A cemetery by name, in the spellings the three rolls use.
_NAMED = re.compile(
    r"CEMET|CEMAT|CMTRY|MAUSOL|BURIAL|BURYING|GRAVE ?YARD|CREMAT|COLUMBAR|MEMORIAL (?:PARK|PARTNERS|GARDENS)"
)


@dataclass(frozen=True, slots=True)
class Rules:
    said: str
    layer: str
    min_share: float
    drift_ft: float
    point_reach_ft: float
    point_label_ft: float
    #: ``(county, TLID)`` -> (``hold`` or ``clear``, what the look saw).
    looked: Mapping[tuple[str, str], tuple[str, str]]

    def words(self, _category: str = CATEGORY) -> str:
        """What the land is, as :meth:`flats.geom.institutional.Rules.words` says it."""
        return self.said


@functools.lru_cache(maxsize=2)
def load_rules(path: Path = CONFIG) -> Rules:
    from flats.geom.institutional import load_rules as institutional_rules

    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    looked = {
        (str(r["county"]), str(r["tlid"]).rstrip()): (str(r["answer"]), str(r["why"])) for r in doc.get("looked") or ()
    }
    if bad := sorted({a for a, _ in looked.values()} - {HOLD, CLEAR}):
        raise ValueError(f"{path}: looked answers {bad} are neither {HOLD!r} nor {CLEAR!r}")
    return Rules(
        said=str(doc["words"]),
        layer=str(doc["layer"]),
        min_share=institutional_rules().min_share,
        drift_ft=float(doc["drift_ft"]),
        point_reach_ft=float(doc["point_reach_ft"]),
        point_label_ft=float(doc["point_label_ft"]),
        looked=looked,
    )


@dataclass(frozen=True, slots=True)
class Reading:
    """Why a lot is a cemetery (:data:`RED`) or held for one (:data:`HOLD`)."""

    answer: str
    #: Share of the lot the reading covers, 0..1; 0.0 where nothing measures it.
    share: float
    #: ``osm:way/123``, ``orca:Cemetery``, ``usgs:<id>`` or the record's words.
    source: str
    #: Said on the lot's page.
    said: str
    name: str | None = None


@dataclass(slots=True)
class Layer:
    """The pull, in the working CRS."""

    #: ``(outline, source, name)``.
    outlines: list[tuple[Any, str, str | None]] = field(default_factory=list)
    #: ``(point, source, name)``.
    points: list[tuple[Any, str, str | None]] = field(default_factory=list)
    #: ``(county, TLID)`` -> (:data:`IS_ONE` or :data:`MAY_BE`, the words).
    records: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)


def said_by_record(legal: str | None, class_name: str | None, owners: Sequence[str | None]) -> tuple[str, str] | None:
    """What a tax lot record says of cemeteries, or None: :data:`IS_ONE` or
    :data:`MAY_BE`, with the words. An owner is never named: the words say
    only that the name is a cemetery's."""
    text = f"{legal or ''} {class_name or ''}".upper()
    owner = " ".join(str(o or "") for o in owners).upper()
    land = _LAND.search(text)
    if land and not _FUNERAL.search(str(class_name or "").upper()):
        return IS_ONE, land.group(0)
    if land:
        return MAY_BE, f"{land.group(0)}, on a funeral home's lot"
    if got := _NAMED.search(text):
        return MAY_BE, got.group(0)
    if _NAMED.search(owner):
        return MAY_BE, "the owner's name is a cemetery's"
    return None


def _polygons(shape: Any) -> list[Any]:
    parts = getattr(shape, "geoms", [shape])
    return [p for q in parts for p in getattr(q, "geoms", [q]) if p.geom_type == "Polygon" and p.area > 0]


def width_ft(shape: Any) -> float:
    """The widest circle the shape holds, across."""
    import shapely

    return max((2 * shapely.maximum_inscribed_circle(p, tolerance=0.1).length for p in _polygons(shape)), default=0.0)


def read(lots: Sequence[tuple[tuple[str, str], Any]], layer: Layer, rules: Rules) -> dict[tuple[str, str], Reading]:
    """The reading of each lot that has one: ``lots`` is ``((county, TLID), outline)``;
    a lot with no outline is read off its tax lot record alone."""
    import numpy as np
    import shapely

    keys = [(c, str(t).rstrip()) for (c, t), _ in lots]
    shapes = np.array([g for _, g in lots] or [None], dtype=object)
    tree = shapely.STRtree(shapes)
    pieces: dict[int, list[tuple[Any, str, str | None]]] = {}
    drawn = [shapely.make_valid(g) for g, _, _ in layer.outlines]
    for ground, (_, source, name) in zip(drawn, layer.outlines, strict=True):
        for i in tree.query(ground, predicate="intersects"):
            piece = shapely.intersection(shapely.make_valid(shapes[i]), ground)
            if piece.area > 0:
                pieces.setdefault(int(i), []).append((piece, source, name))

    out: dict[tuple[str, str], Reading] = {}
    for i, parts in pieces.items():
        covered = shapely.union_all([p for p, _, _ in parts])
        area = float(shapes[i].area)
        share = min(float(covered.area) / area, 1.0) if area > 0 else 0.0
        _, source, name = max(parts, key=lambda p: p[0].area)
        if share >= rules.min_share:
            out[keys[i]] = Reading(RED, share, source, rules.said, name)
        elif (across := width_ft(covered)) > rules.drift_ft:
            said = f"{rules.said} is drawn on {100 * share:.0f}% of the lot, up to {across:.0f} ft wide"
            out[keys[i]] = Reading(HOLD, share, source, said, name)

    # The record describes the whole tax lot, so it says RED with no outline.
    for i, key in enumerate(keys):
        if key not in layer.records or (key in out and out[key].answer == RED):
            continue
        kind, words = layer.records[key]
        if kind == IS_ONE:
            out[key] = Reading(RED, 1.0, f'the county\'s tax lot record ("{words}")', rules.said)
        elif key not in out:
            out[key] = Reading(HOLD, 0.0, "the county's tax lot record", f"may be part of {rules.said}: {words}")

    outlines = shapely.STRtree(drawn)
    for point, source, name in layer.points:
        if len(outlines.query(point, predicate="dwithin", distance=rules.point_label_ft)):
            continue
        for i in tree.query(point, predicate="dwithin", distance=rules.point_reach_ft):
            off = shapely.distance(shapes[i], point)
            where = "on the lot" if off <= 0 else f"{off:.0f} ft from the lot"
            out.setdefault(keys[i], Reading(HOLD, 0.0, source, f"a grave or small graveyard is marked {where}", name))

    here = set(keys)
    for key, (answer, why) in rules.looked.items():
        got = out.get(key)
        if answer == HOLD and key in here:
            source = got.source if got else "a look at the aerial"
            out[key] = Reading(HOLD, got.share if got else 0.0, source, why, got.name if got else None)
        elif answer == CLEAR and got is not None and got.answer == HOLD:
            del out[key]
    return out


__all__ = [
    "CATEGORY",
    "CLEAR",
    "CONFIG",
    "HOLD",
    "IS_ONE",
    "Layer",
    "MAY_BE",
    "RED",
    "Reading",
    "Rules",
    "load_rules",
    "read",
    "said_by_record",
    "width_ft",
]
