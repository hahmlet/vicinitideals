"""Whether a lot is plainly NOT a flag lot (FOLLOWUPS 205).

Portland writes its own standards for flag lots -- PCC 33.110.255 (the same
setback along every lot line, 15 ft in RF, R20 and R10 and 10 ft in R7, R5
and R2.5; a landscaped buffer round the flag; coverage on the flag alone; a
20 ft height on a small one) and 33.120.284 (10 ft along every line in RM1
to RM4, and a buffer). They turn on a fact about the lot's shape that nothing
measured: no zone held them, and a flag lot came out GREEN on five-foot side
and rear yards it does not have. The fact is ``pdx_flag_lot``, Portland's own
definition (33.910.030) and assumed unknown -- not the registry's older
``flag_lot``, which is assumed False wherever nobody looked.

This module answers the fact one way only. ``False`` where the lot's outline
is plainly an ordinary lot's, by the two tests ``flats/config/flag_lot.yaml``
states (a part at least the zone's minimum lot width across reaches the
street; or the outline is all but convex, with no ground in front of it for
another lot). Every other lot of a zone the file lists is left UNANSWERED,
and the screen then holds it out of GREEN on the fact by name: the zone's
side yard is ``qualified_by`` it, so no worst reading is tried
(:func:`flats.ingest.quadfit._bounded` skips an unencoded fact). ``True`` is
never answered. A lot of a city or zone the file does not list is not read.

Other cities (FOLLOWUPS 232, 2026-11-29) write their own flag-lot rules -- the
pole left out of the lot area (Canby 16.04.300, Estacada 16.08.010, Tigard
18.40.080.A, Cornelius 18.20.050 and its twins), Tigard's 10 ft side setback
(18.40.080.C) -- on their own definitions of a flag lot. Their fact is
``flag_lot_by_code`` (one name for every city's own definition), and their
entries add a third way a lot is plainly ordinary: its street frontage meets
the figure the definition itself turns on (Tigard's flag lot has "25 feet or
less of frontage"; Canby's "does not meet minimum frontage requirements").

The outline is the lot's own ring of edges (s4's ``edges_json``), the ring
the street classes are written on; a ring that does not close is unanswered.

A city entry may also name ``areas``: a traced area (a file under
``flats/config/areas``) inside which a zone's minimum lot width is another
figure. Portland's Glendoveer plan district makes the R7 width 70 ft
(33.530.030.C), so an R7 lot more than a tenth inside that outline is read
against 70 ft, the larger figure, and a pole 40 to 69 ft wide no longer clears
it (pdx-gaps-1204, 2026-12-04).
"""

from __future__ import annotations

from collections.abc import Sequence
import dataclasses
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

#: The registry's fact (:mod:`flats.rules.conditions`): Portland's own.
FACT = "pdx_flag_lot"
#: The fact every other listed city's definition answers (FOLLOWUPS 232).
CODE_FACT = "flag_lot_by_code"
#: Every fact this module answers.
FACTS = (FACT, CODE_FACT)

#: s4's class for a lot line on a street.
STREET_CLASS = "F"

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "flag_lot.yaml"


@dataclass(frozen=True)
class FlagLotRules:
    """One city's reading of a plainly ordinary lot."""

    layer: str
    #: The zone's minimum lot width -- what the code's pole is narrower than.
    widths: dict[str, float]
    #: How near the street the wide part of the lot must come, in feet.
    reach_ft: float
    #: The most ground the outline may leave inside its own convex hull.
    notch_sqft: float
    #: Taken off the width for the digitised line.
    tolerance_ft: float
    #: The fact the city's definition answers.
    fact: str = FACT
    #: The street frontage a lot of the zone may have and still be a flag
    #: lot, by the city's own definition: a lot with more than this (by the
    #: tolerance) is not one.
    frontage: dict[str, float] = dataclasses.field(default_factory=dict)
    #: Every zone the city's flag-lot rules reach (the widths' and the
    #: frontages' zones, and those read by the outline alone).
    zones: frozenset[str] = frozenset()
    #: Traced areas (file under ``flats/config/areas``, zone widths) inside
    #: which a zone's minimum lot width is the figure given instead, where it
    #: is the larger.
    areas: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = ()


#: A lot more than this share inside an ``areas`` outline is read against the
#: area's width (:data:`flats.geom.drawn.OUTSIDE_SHARE`, the share at or below
#: which a lot is outside a traced area).
AREA_SHARE = 0.1


@lru_cache(maxsize=4)
def load_rules(path: Path = CONFIG_PATH) -> dict[str, FlagLotRules]:
    """Every listed city's rules, by layer id."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, FlagLotRules] = {}
    for layer, body in (raw.get("jurisdictions") or {}).items():
        widths: dict[str, float] = {}
        for block in body.get("min_lot_width_ft") or []:
            for zone, ft in (block.get("zones") or {}).items():
                widths[str(zone)] = float(ft)
        frontage: dict[str, float] = {}
        for block in body.get("frontage_ft") or []:
            for zone, ft in (block.get("zones") or {}).items():
                frontage[str(zone)] = float(ft)
        areas = tuple(
            (str(block["file"]), tuple((str(z), float(ft)) for z, ft in (block.get("zones") or {}).items()))
            for block in body.get("areas") or []
        )
        fact = str(body.get("fact") or FACT)
        if fact not in FACTS:
            raise ValueError(f"{layer}: flag-lot fact {fact!r} is not one of {FACTS}")
        out[layer] = FlagLotRules(
            layer=layer,
            widths=widths,
            reach_ft=float(body["reach_ft"]),
            notch_sqft=float(body["notch_sqft"]),
            tolerance_ft=float(body["tolerance_ft"]),
            fact=fact,
            frontage=frontage,
            zones=frozenset(widths) | frozenset(frontage) | frozenset(str(z) for z in body.get("zones") or ()),
            areas=areas,
        )
    return out


def outline(edges: Sequence[Sequence[Any]]) -> Polygon | None:
    """The lot's ring as one polygon, None where the edges do not close."""
    lines = []
    for e in edges:
        x1, y1, x2, y2 = (float(v) for v in e[:4])
        if (x1, y1) != (x2, y2):
            lines.append(LineString([(x1, y1), (x2, y2)]))
    if len(lines) < 3:
        return None
    rings = list(polygonize(unary_union(lines)))
    if len(rings) != 1 or rings[0].is_empty or not rings[0].is_valid:
        return None
    return rings[0]


def street_lines(edges: Sequence[Sequence[Any]]) -> list[LineString]:
    """The lot lines on a street."""
    out = []
    for e in edges:
        if len(e) >= 5 and e[4] == STREET_CLASS:
            x1, y1, x2, y2 = (float(v) for v in e[:4])
            if (x1, y1) != (x2, y2):
                out.append(LineString([(x1, y1), (x2, y2)]))
    return out


def wide_at_street(lot: Polygon, street: Sequence[LineString], width_ft: float, reach_ft: float) -> bool:
    """Whether a part of ``lot`` at least ``width_ft`` across comes within
    ``reach_ft`` of a street line: a disc that wide fits inside the lot with
    its edge that near the street."""
    radius = width_ft / 2.0
    if radius <= 0 or not street:
        return False
    core = lot.buffer(-radius)
    if core.is_empty:
        return False
    return core.distance(unary_union(list(street))) - radius <= reach_ft


def notch_sqft(lot: Polygon) -> float:
    """The ground between the outline and its own convex hull."""
    return max(0.0, lot.convex_hull.area - lot.area)


def area_width(lot: Polygon, zone: str, rules: FlagLotRules) -> float | None:
    """The largest minimum lot width an ``areas`` outline the lot lies more
    than :data:`AREA_SHARE` inside gives its zone, else None."""
    from flats.geom.drawn import load_area

    best: float | None = None
    for file, widths in rules.areas:
        ft = dict(widths).get(zone)
        if ft is None or lot.area <= 0:
            continue
        if lot.intersection(load_area(file)).area > AREA_SHARE * lot.area:
            best = ft if best is None else max(best, ft)
    return best


def plainly_ordinary(edges: Sequence[Sequence[Any]], zone: str | None, rules: FlagLotRules) -> bool:
    """Whether the outline is plainly an ordinary lot's (the module docstring's
    tests). False is NOT "a flag lot": it is "not shown to be ordinary"."""
    zone = str(zone)
    lot = outline(edges)
    street = street_lines(edges)
    if zone not in rules.zones or lot is None or not street:
        return False
    width = rules.widths.get(zone)
    wider = area_width(lot, zone, rules) if rules.areas else None
    if wider is not None:
        width = wider if width is None else max(width, wider)
    if width is not None and wide_at_street(lot, street, width - rules.tolerance_ft, rules.reach_ft):
        return True
    most = rules.frontage.get(zone)
    if most is not None and sum(s.length for s in street) >= most + rules.tolerance_ft:
        return True
    return notch_sqft(lot) < rules.notch_sqft


def observed_flag_lot(
    edges: Sequence[Sequence[Any]], layer_id: str | None, zone: str | None
) -> dict[str, bool]:
    """``{<the city's fact>: False}`` on a plainly ordinary lot of a listed
    zone, else nothing: the fact is left unanswered, never answered True."""
    rules = load_rules().get(layer_id or "")
    if rules is None or str(zone) not in rules.zones:
        return {}
    return {rules.fact: False} if plainly_ordinary(edges, zone, rules) else {}
