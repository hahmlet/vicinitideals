"""Buffers owed along the lot lines that are not streets by the NEIGHBOUR'S
use, measured against the drawn plan (FOLLOWUPS 222; fg5 round 5, F1).

Gresham 9.0110(A) requires the buffers of the matrix in Table 9.0111(A); its
row for "Single Detached Dwellings and Middle Housing" -- the quadplex and
the townhouse -- owes standard A, a 10 ft buffer, beside every other use
(``9/9.0100.buffering.txt#L224-L228,L254-L257``), and nothing but plants,
fences, walkways and the like may stand in it (#L26-L37). The fit knows
nothing of it: the side setbacks are 5 ft and the lane and court may stand
anywhere inside the envelope. On the fg5 read a Gresham CMF lot's drawn lane
and court stood 4-5 ft off a multi-family line.

The matrix keys on use; the only per-line record is the ZONE quadfit's s4
reads across each line (:class:`flats.geom.neighbour.Line`). A place's
``not_owed_beside`` list names the neighbour zones read as owing nothing;
every other zone, and every line not read wholly into the lot's own city's
codes, owes the buffer. :func:`checked` holds a GREEN out of GREEN (YELLOW,
MEASURE-LOT-LINE-BUFFER) where a drawn building, lane or court stands inside
the width of such a line. It never moves a lot toward GREEN and never makes
one RED: another placement may hold the plan clear, which
:mod:`flats.ingest.all_holds` searches. The figures live in ``flats/config/lot_line_buffers.yaml``.

**Public or institutional neighbours** (coordinator 2026-11-28, rel12 (a)):
a line read wholly across ``not_owed_beside`` zones is read as houses only
where the lot across it is NOT public or institutional land by the owner
data the screen already uses -- the public-owner list of
``flats/config/roll_red.yaml`` (``public_owner``) and the institutional
reading the bridge leaves out of the scan (:mod:`flats.geom.institutional`).
Gresham's LDR-5, LDR-7, TR and TLDR let schools, parks and civic uses in by
special use review (4.0120.txt#L32,L52-L57), uses the zoning layer cannot
see but the owner can. The bridge records those neighbours' outlines on the
row (:data:`PUBLIC_BESIDE_KEY`, :func:`flats.ingest.quadfit.with_public_beside`);
a lot it did not measure owes the buffer on every line ("neighbour's owner
unread"), the conservative answer.

**A yard owed by the neighbour's ZONE** (FOLLOWUPS 222, cov-mult 2026-12-05):
Multnomah County MCC 39.4990(K) asks an apartment structure in MR-4 for "a
yard equal to the structure height ... between the structure in this base
zone and any adjacent LR base zone lot line" (``39/39.4990.txt#L24``). The
same check holds it, with three settings a place may state: ``per_height_ft``
in place of ``width_ft`` (the width is that share of
:data:`flats.rules.fields.DESIGN_HEIGHT_FT`, the figure the code does not
print), ``owner_matters: false`` (the rule turns on the zone alone, so the
neighbours' owners are neither measured nor asked) and
``other_places_owe: false`` (a line read wholly into another jurisdiction's
zoned lots is not owed: the zones it names are the place's own). A line
nobody read still owes.
"""

from __future__ import annotations

import dataclasses
import functools
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import yaml

from flats.geom.edges import Edge, EdgeClass
from flats.rules.fields import DESIGN_HEIGHT_FT

CONFIG = Path(__file__).resolve().parents[1] / "config" / "lot_line_buffers.yaml"

#: The flag a held plan carries.
FLAG = "MEASURE-LOT-LINE-BUFFER"
#: The drawn parts a place may keep out of its buffer.
PARTS = frozenset({"building", "lane", "court"})
#: How far inside the buffer a drawn part may stand before it is in it, feet:
#: the drawing rounds its rings to 0.1 ft.
TOL_FT = 0.1
#: The row column holding the outlines of the public or institutional lots
#: within :data:`PUBLIC_REACH_FT` of the lot (WKB; ``b""`` where none is).
#: Absent: not measured.
PUBLIC_BESIDE_KEY = "public_beside_wkb"
#: How near a public or institutional lot must come to the middle of a line
#: to be read across it, feet: the taxlot fabric leaves slivers between
#: lots that share a line.
PUBLIC_REACH_FT = 3.0
#: The share of each end of a line left out when asking what lies across
#: it: a lot that meets the line only at its corner is not across it.
END_TRIM = 0.1


@dataclass(frozen=True, slots=True)
class Place:
    """One place's buffer, as printed."""

    width_ft: float
    keeps_out: tuple[str, ...]
    not_owed_beside: frozenset[str]
    quote: str
    #: The lot's zones the check runs in; empty means every zone.
    zones: frozenset[str] = frozenset()
    #: Whether a public or institutional lot across a line owes the buffer
    #: whatever its zone (Gresham, coordinator 2026-11-28). False where the
    #: code keys the yard on the neighbour's zone alone.
    owner_matters: bool = True
    #: Whether a line read into another jurisdiction owes the buffer. False
    #: where every zone the code names is the place's own.
    other_places_owe: bool = True
    #: Who the buffer is owed to, in the flag's words.
    owed_by: str = "the neighbour's use"
    #: The share of the building's height the width is, where the code
    #: states the width that way (``width_ft`` is then the product).
    per_height_ft: float | None = None


def _place(layer: str, body: Any) -> Place:
    if not isinstance(body, dict):
        raise ValueError(f"{layer}: a mapping")
    width = body.get("width_ft")
    per_height = body.get("per_height_ft")
    if per_height is not None:
        if width is not None:
            raise ValueError(f"{layer}: 'width_ft' or 'per_height_ft', not both")
        if isinstance(per_height, bool) or not isinstance(per_height, (int, float)) or per_height <= 0:
            raise ValueError(f"{layer}.per_height_ft: a positive ratio")
        width = float(per_height) * DESIGN_HEIGHT_FT
    if isinstance(width, bool) or not isinstance(width, (int, float)) or width <= 0:
        raise ValueError(f"{layer}.width_ft: a positive length")
    for key in ("owner_matters", "other_places_owe"):
        if not isinstance(body.get(key, True), bool):
            raise ValueError(f"{layer}.{key}: true or false")
    keeps = tuple(str(p) for p in body.get("keeps_out") or ())
    if not keeps or not set(keeps) <= PARTS:
        raise ValueError(f"{layer}.keeps_out: some of {sorted(PARTS)}")
    quote = str(body.get("quote") or "")
    if "#L" not in quote:
        raise ValueError(f"{layer}.quote: a path#Lnn into the stored code text")
    return Place(
        width_ft=float(width),
        keeps_out=keeps,
        not_owed_beside=frozenset(str(z) for z in body.get("not_owed_beside") or ()),
        quote=quote,
        zones=frozenset(str(z) for z in body.get("zones") or ()),
        owner_matters=body.get("owner_matters", True),
        other_places_owe=body.get("other_places_owe", True),
        owed_by=str(body.get("owed_by") or "the neighbour's use"),
        per_height_ft=None if per_height is None else float(per_height),
    )


@functools.lru_cache(maxsize=1)
def places(path: Path = CONFIG) -> dict[str, Place]:
    """Every place's buffer, keyed by corpus layer id."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(k): _place(str(k), v) for k, v in (raw.get("places") or {}).items()}


def public_across(edge: Edge, public: Any | None) -> bool | None:
    """Whether a public or institutional lot lies across ``edge``: one of
    ``public`` (their outlines, :data:`PUBLIC_BESIDE_KEY`) within
    :data:`PUBLIC_REACH_FT` of the line's middle (its ends trimmed by
    :data:`END_TRIM`). None where nothing measured the neighbours' owners."""
    if public is None:
        return None
    if public.is_empty:
        return False
    from shapely.geometry import LineString
    from shapely.ops import substring

    seg = LineString(((edge.x1, edge.y1), (edge.x2, edge.y2)))
    if seg.length <= 0:
        return False
    middle = substring(seg, END_TRIM * seg.length, (1.0 - END_TRIM) * seg.length)
    return bool(public.distance(middle) < PUBLIC_REACH_FT)


def owed(
    place: Place, line: Any | None, jurisdiction: str, public: bool | None = None
) -> str | None:
    """Why ``line`` owes the buffer, or None where it is read as owing none.

    ``line`` is s4's reading across it (:class:`flats.geom.neighbour.Line`),
    None where nothing read it. Only a line read wholly -- every sample on a
    zoned lot in the lot's own city, every code on ``not_owed_beside`` --
    and with no public or institutional lot across it (``public`` False,
    :func:`public_across`) owes nothing; ``public`` None (the owners were
    not measured) owes. A place with ``other_places_owe`` False skips the
    samples in another jurisdiction, and one with ``owner_matters`` False
    never asks the owners."""
    if line is None:
        return "neighbour unread"
    if line.unresolved or not line.zones:
        return "neighbour unread"
    for juris, code in line.zones:
        if juris != jurisdiction:
            if place.other_places_owe:
                return f"neighbour in {juris}"
            continue
        if code not in place.not_owed_beside:
            return f"beside {code}"
    if not place.owner_matters:
        return None
    if public is None:
        return "neighbour's owner unread"
    if public:
        return "beside public or institutional land"
    return None


def measured_lines(
    edges: Sequence[Edge], neighbour_lines: Sequence[Any | None]
) -> list[tuple[Edge, Any | None]]:
    """The lines a buffer may be owed on, each with what was read across it.

    Where s4 recorded a reading per edge, a street edge is the one it left
    None (9.0110(F): no buffer across a street for this use); an alley line
    keeps the zone across the alley. Where it recorded none, the rear and
    side lines no street is ranked on, each unread."""
    if neighbour_lines and len(neighbour_lines) == len(edges):
        return [(e, n) for e, n in zip(edges, neighbour_lines, strict=True) if n is not None]
    return [
        (e, None)
        for e in edges
        if e.cls in (EdgeClass.rear, EdgeClass.side) and e.street_rank is None
    ]


def breaches(
    place: Place,
    lines: Sequence[tuple[Edge, Any | None]],
    drawing: dict[str, Any] | None,
    jurisdiction: str,
    public: Any | None = None,
) -> list[str]:
    """What stands inside the buffer, in words; empty where nothing does.
    ``public``: the public or institutional neighbours' outlines, None where
    not measured (:func:`public_across`)."""
    owing = [
        (e, why)
        for e, n in lines
        if (
            why := owed(
                place, n, jurisdiction, public_across(e, public) if place.owner_matters else False
            )
        )
        is not None
    ]
    if not owing:
        return []
    if not drawing or not drawing.get("fits"):
        return ["no fitting plan drawn"]
    from shapely.geometry import LineString, Polygon

    shapes = []
    for name in place.keeps_out:
        ring = drawing.get(name)
        if not ring or len(ring) < 4:
            continue
        shape = Polygon(ring)
        shapes.append((name, shape if shape.is_valid else shape.buffer(0)))
    out: list[str] = []
    for edge, why in owing:
        seg = LineString(((edge.x1, edge.y1), (edge.x2, edge.y2)))
        for name, shape in shapes:
            gap = shape.distance(seg)
            if gap + TOL_FT < place.width_ft:
                out.append(f"{name} {gap:.1f} ft off a {edge.cls.value} line ({why})")
    return out


def stands_in(s: Any, lot: Any) -> list[str]:
    """What of ``s``'s drawn plan stands in a buffer owed on ``lot``, in words
    (:func:`breaches`); empty where nothing does, or the place owes none."""
    place = places().get(lot.layer_id or "")
    if place is None or (place.zones and lot.zone not in place.zones):
        return []
    if lot.edges is None:
        return ["no lot lines traced"]
    lines = measured_lines(lot.edges.edges, lot.neighbour_lines)
    return breaches(place, lines, s.drawing, lot.jurisdiction, getattr(lot, "public_beside", None))


def checked(s: Any, lot: Any) -> Any:
    """``s`` held out of GREEN where its drawn plan stands in a buffer the
    neighbour's use is owed, or may be (see the module). Only a GREEN (on
    either reading, a note on it or not: :func:`flats.score.flags.shown_green`)
    is asked; a lot in a place with no buffer is untouched.
    No traced edges on a GREEN that owes: held (nothing showed it clear)."""
    from flats.score import flags as flag_plan
    from flats.score.screen import CLOSER_LOOK_LOT_LINE_BUFFER, Triage

    place = places().get(lot.layer_id or "")
    if place is None or (place.zones and lot.zone not in place.zones):
        return s
    if not flag_plan.shown_green(s):
        return s
    found = stands_in(s, lot)
    if not found:
        return s
    flag = flag_plan.Flag(
        FLAG,
        flag_plan.LOT,
        CLOSER_LOOK_LOT_LINE_BUFFER,
        source=(
            f"{place.width_ft:g} ft buffer owed by {place.owed_by} ({place.quote}): "
            + "; ".join(found)
        ),
    )

    def ask(x: Any) -> Any:
        reasons = (
            x.reasons
            if CLOSER_LOOK_LOT_LINE_BUFFER in x.reasons
            else (*x.reasons, CLOSER_LOOK_LOT_LINE_BUFFER)
        )
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == FLAG for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def public_tlids(roll_rules: Any, skip: set[str], county: str) -> set[str]:
    """The lots of ``county`` read as public or institutional: the
    ``public_owner`` list of ``roll_rules`` (:mod:`flats.geom.roll`, any
    owner group) where it covers the county, and ``skip``, the institutional
    reading's whole lots (:func:`flats.ingest.institutional.skip_tlids`).
    Parcel numbers hold spaces: only their right end is stripped."""
    out = {str(t).rstrip() for t in skip}
    for tier in roll_rules.tiers:
        if tier.key == "public_owner" and county in tier.counties:
            out.update(str(t).rstrip() for t in tier.owners)
    return out


__all__ = [
    "CONFIG",
    "END_TRIM",
    "FLAG",
    "PUBLIC_BESIDE_KEY",
    "PUBLIC_REACH_FT",
    "Place",
    "breaches",
    "checked",
    "measured_lines",
    "owed",
    "places",
    "public_across",
    "public_tlids",
    "stands_in",
]
