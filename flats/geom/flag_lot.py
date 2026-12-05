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

The registry's own ``flag_lot`` (assumed False wherever nobody looked;
FOLLOWUPS 247, flag-shape lane, 2026-12-05) is read the same way in the
cities whose entries name it (Hillsboro, Milwaukie, unincorporated
Washington County), on every zone (``all_zones``), and answered BOTH ways:

* ``False`` on a plainly ordinary lot, by the tests above plus a fourth the
  entry may switch on (``widest_reaches_street``): the widest disc that fits
  anywhere in the lot also fits within ``reach_ft`` of a street line, so the
  main part of the lot is beside the street and nothing stands in front.
* ``True`` on a lot :func:`measure` finds to be plainly a flag lot -- a strip
  (the pole) reaching the street, at most ``pole_share`` of the widest part
  of the lot across and no wider than ``pole_max_ft``, at least ``pole_min_ft`` long, about as wide along its
  length as at the street, and the ground beside it missing from the
  outline (another lot stands there). The entry's ``held`` lists the city's
  flag-lot standards no field holds; a True answer is then held open by name
  (:func:`held_on_true`, read by :func:`flats.score.screen.held_open`), so a
  measured flag lot is never GREEN on the ordinary yards.
* nothing (the registry's assumption, named, and the bound's worst reading)
  on every other lot.

:func:`shape_record` writes the measure (pole width and length, the body's
area, which test settled it) beside the lot, so the answer cites its numbers.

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
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

#: The registry's fact (:mod:`flats.rules.conditions`): Portland's own.
FACT = "pdx_flag_lot"
#: The fact every other listed city's definition answers (FOLLOWUPS 232).
CODE_FACT = "flag_lot_by_code"
#: The registry's older fact, assumed False wherever nobody looked; read where
#: a city entry names it, and answered both ways (FOLLOWUPS 247).
REGISTRY_FACT = "flag_lot"
#: Every fact this module answers.
FACTS = (FACT, CODE_FACT, REGISTRY_FACT)

#: What :func:`classify` makes of a lot's shape.
ORDINARY = "ordinary"
FLAG = "flag"
UNSETTLED = "unsettled"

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
    #: Read on every zone of the layer, not only those named.
    all_zones: bool = False
    #: The fourth ordinary test: the lot's widest part reaches the street.
    widest_reaches_street: bool = False
    #: The slack, in feet, the widest-part test allows the measure.
    widest_tolerance_ft: float = 2.0
    #: Whether a lot :func:`measure` finds plainly a flag lot is answered True.
    confirm: bool = False
    #: The shortest pole, in feet, a plainly-flag reading accepts.
    pole_min_ft: float = 40.0
    #: The widest pole, as a share of the lot's widest part, it accepts.
    pole_share: float = 0.6
    #: The widest pole, in feet, it accepts: a flag lot's pole is a narrow
    #: accessway (Milwaukie 19.201 "a narrow accessway or 'pole'"), so a wide
    #: strip is left unsettled, never confirmed. A classification bound, not
    #: a code figure; an unconfirmed lot keeps the assumption.
    pole_max_ft: float = 30.0
    #: The city's flag-lot standards no field holds (quotes): a True answer
    #: is held open while any is listed.
    held: tuple[str, ...] = ()

    def reads(self, zone: str | None) -> bool:
        """Whether this city reads the shape of a lot in ``zone``."""
        return self.all_zones or str(zone) in self.zones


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
            all_zones=bool(body.get("all_zones", False)),
            widest_reaches_street=bool(body.get("widest_reaches_street", False)),
            widest_tolerance_ft=float(body.get("widest_tolerance_ft", 2.0)),
            confirm=bool(body.get("confirm", False)),
            pole_min_ft=float(body.get("pole_min_ft", 40.0)),
            pole_share=float(body.get("pole_share", 0.6)),
            pole_max_ft=float(body.get("pole_max_ft", 30.0)),
            held=tuple(str(h["quote"]) for h in body.get("held") or ()),
        )
        if out[layer].confirm and fact != REGISTRY_FACT:
            # Portland's and the by-code facts are assumed unknown and their
            # standards ride on `qualified_by`; True is never answered there.
            raise ValueError(f"{layer}: only {REGISTRY_FACT!r} is ever answered True")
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
    return _ordinary_by(edges, zone, rules) is not None


def _ordinary_by(edges: Sequence[Sequence[Any]], zone: str | None, rules: FlagLotRules) -> str | None:
    """Which test shows the lot plainly ordinary ("width", "frontage",
    "outline" or "widest"), else None."""
    zone = str(zone)
    lot = outline(edges)
    street = street_lines(edges)
    if not rules.reads(zone) or lot is None or not street:
        return None
    width = rules.widths.get(zone)
    wider = area_width(lot, zone, rules) if rules.areas else None
    if wider is not None:
        width = wider if width is None else max(width, wider)
    if width is not None and wide_at_street(lot, street, width - rules.tolerance_ft, rules.reach_ft):
        return "width"
    most = rules.frontage.get(zone)
    if most is not None and sum(s.length for s in street) >= most + rules.tolerance_ft:
        return "frontage"
    if notch_sqft(lot) < rules.notch_sqft:
        return "outline"
    if rules.widest_reaches_street:
        shape = measure(edges, rules.reach_ft)
        if shape is not None and shape.body_width_ft - shape.pole_width_ft <= rules.widest_tolerance_ft:
            return "widest"
    return None


@dataclass(frozen=True)
class FlagShape:
    """A lot's outline read as a pole and a body (:func:`measure`).

    ``pole_width_ft`` is the widest disc that fits in the lot within the reach
    of a street line; ``body_width_ft`` the widest that fits anywhere. Where
    the first is the narrower, the lot is opened (morphologically) at a width
    a little over the pole's: what survives is the body, its distance from the
    street the pole's length, and what is left between them the pole."""

    frontage_ft: float
    pole_width_ft: float
    body_width_ft: float
    pole_length_ft: float
    pole_sqft: float
    body_sqft: float
    notch_sqft: float

    def as_record(self) -> dict[str, float]:
        return {k: round(v, 1) for k, v in dataclasses.asdict(self).items()}


def widest(lot: Polygon) -> float:
    """The diameter of the widest disc that fits inside ``lot``."""
    return 2.0 * float(shapely.maximum_inscribed_circle(lot, 0.25).length)


def widest_at_street(lot: Polygon, street: Sequence[LineString], reach_ft: float, most: float) -> float:
    """The diameter of the widest disc (at most ``most``) that fits inside
    ``lot`` with its edge within ``reach_ft`` of a street line, to 0.1 ft."""
    lo, hi = 0.0, most
    if not wide_at_street(lot, street, min(1.0, most), reach_ft):
        return 0.0
    while hi - lo > 0.1:
        mid = (lo + hi) / 2.0
        if wide_at_street(lot, street, mid, reach_ft):
            lo = mid
        else:
            hi = mid
    # The disc the lot's own widest is measured to: equal within the step.
    return most if wide_at_street(lot, street, most, reach_ft) else lo


def measure(edges: Sequence[Sequence[Any]], reach_ft: float = 10.0) -> FlagShape | None:
    """The lot's pole and body (:class:`FlagShape`), None where the ring does
    not close or no line is on a street."""
    return _measure(_frozen(edges), reach_ft)


def _frozen(edges: Sequence[Sequence[Any]]) -> tuple[tuple[Any, ...], ...]:
    return tuple(tuple(e) for e in edges)


@lru_cache(maxsize=8)
def _measure(edges: tuple[tuple[Any, ...], ...], reach_ft: float) -> FlagShape | None:
    lot = outline(edges)
    street = street_lines(edges)
    if lot is None or not street:
        return None
    reached = unary_union(street)
    frontage = sum(s.length for s in street)
    body_w = widest(lot)
    pole_w = widest_at_street(lot, street, reach_ft, body_w)
    notch = notch_sqft(lot)
    if body_w - pole_w <= 0.1 or pole_w <= 0.0:
        return FlagShape(frontage, pole_w, body_w, 0.0, 0.0, lot.area, notch)
    # Open the lot a little wider than the pole: the pole falls away.
    d = min(max(pole_w * 1.5, pole_w + 6.0), body_w * 0.9)
    opened = lot.buffer(-d / 2.0, join_style="mitre").buffer(d / 2.0, join_style="mitre").intersection(lot)
    parts = [g for g in getattr(opened, "geoms", [opened]) if not g.is_empty and g.area > 1.0]
    if not parts:
        return FlagShape(frontage, pole_w, body_w, 0.0, lot.area, 0.0, notch)
    body = max(parts, key=lambda g: g.area)
    rest = lot.difference(body)
    near = [g for g in getattr(rest, "geoms", [rest]) if not g.is_empty and g.distance(reached) < 1.0]
    pole_sqft = float(unary_union(near).area) if near else 0.0
    return FlagShape(frontage, pole_w, body_w, float(body.distance(reached)), pole_sqft, float(body.area), notch)


#: The share of the rectangle beside a pole (its length by the body's width
#: less its own) the convex-hull notch must reach. A straight pole along one
#: side or down the middle leaves exactly half that rectangle inside the
#: hull's cut; a wedge leaves none. A third keeps a bent or tapered pole.
NOTCH_SHARE = 1.0 / 3.0


def plainly_flag(shape: FlagShape, rules: FlagLotRules, zone: str | None) -> bool:
    """Whether the measured shape is plainly a flag lot's: a pole at most
    ``pole_share`` of the body across (and under the zone's width, where one
    is given, and no wider than ``pole_max_ft``), at least ``pole_min_ft``
    long, a strip rather than a wedge (no more than twice the area of a
    strip that wide and long), and the ground beside it missing from the
    outline, where the lot in front stands: the outline's notch inside its
    convex hull at least :data:`NOTCH_SHARE` of the rectangle between the
    pole and the body's width."""
    pole_w, body_w, length = shape.pole_width_ft, shape.body_width_ft, shape.pole_length_ft
    width = rules.widths.get(str(zone))
    return (
        pole_w > 0.0
        and pole_w <= rules.pole_share * body_w
        and pole_w <= rules.pole_max_ft
        and (width is None or pole_w < width - rules.tolerance_ft)
        and length >= rules.pole_min_ft
        and shape.pole_sqft <= 2.0 * pole_w * length
        and shape.notch_sqft >= NOTCH_SHARE * length * (body_w - pole_w)
    )


def classify(
    edges: Sequence[Sequence[Any]], zone: str | None, rules: FlagLotRules
) -> tuple[str, str | None, FlagShape | None]:
    """``(kind, test, shape)``: ORDINARY with the test that showed it, FLAG
    where :func:`plainly_flag` holds (only on an entry that confirms), else
    UNSETTLED. ``shape`` is measured wherever the cheap tests did not settle
    the lot, or a True answer is possible."""
    by = _ordinary_by(edges, zone, rules)
    if by is not None:
        shape = measure(edges, rules.reach_ft) if by == "widest" else None
        return ORDINARY, by, shape
    if not rules.reads(zone):
        return UNSETTLED, None, None
    shape = measure(edges, rules.reach_ft)
    if shape is not None and rules.confirm and plainly_flag(shape, rules, zone):
        return FLAG, "pole", shape
    return UNSETTLED, None, shape


def shape_record(
    edges: Sequence[Sequence[Any]], layer_id: str | None, zone: str | None
) -> dict[str, Any] | None:
    """What the lot's shape reading says, for the record beside the answer:
    the fact, the kind, the test and (where measured) the pole and body.
    None on a lot of a city or zone no entry reads."""
    rules = load_rules().get(layer_id or "")
    if rules is None or not rules.reads(zone) or not edges:
        return None
    kind, by, shape = classify(edges, zone, rules)
    out: dict[str, Any] = {"fact": rules.fact, "kind": kind}
    if by is not None:
        out["by"] = by
    if shape is not None:
        out.update(shape.as_record())
    return out


def held_on_true(layer_id: str | None) -> frozenset[str]:
    """The facts whose True answer the city's entry holds open: its flag-lot
    standards are listed under ``held``, no field holds them."""
    rules = load_rules().get(layer_id or "")
    return frozenset({rules.fact}) if rules is not None and rules.held else frozenset()


def observed_flag_lot(
    edges: Sequence[Sequence[Any]], layer_id: str | None, zone: str | None
) -> dict[str, bool]:
    """``{<the city's fact>: False}`` on a plainly ordinary lot of a listed
    zone, ``{flag_lot: True}`` on a plainly flag lot where the entry confirms
    (the registry's own fact only), else nothing: the fact is left
    unanswered."""
    rules = load_rules().get(layer_id or "")
    if rules is None or not rules.reads(zone):
        return {}
    kind, _, _ = classify(edges, zone, rules)
    if kind == ORDINARY:
        return {rules.fact: False}
    if kind == FLAG:
        return {rules.fact: True}
    return {}
