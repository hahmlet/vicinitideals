"""Whether a site fronts busy streets alone, for a code that then keeps the
parking of townhouses out of their front yards (FOLLOWUPS 507).

Washington County CDC 430-84.4 B(5)(b): "Where a site has frontage(s) only on
collector and/or arterial road(s): ... Driveway(s) and approach(es) are not
allowed in the area directly between the front facade and front lot line of any
of the Townhouses ... No off-street parking shall be allowed in the front yard
of a Townhouse". It is a townhouse rule: 430-84.3, the fourplex's own section,
says nothing of the kind.

:func:`reading` answers it off the class of every street frontage as the
driveway-spacing check read them (:func:`flats.geom.driveway_spacing.read_lot`'s
``classed``). One frontage on a local street or a neighborhood route and the
rule does not reach the site. A frontage on a private road or drive is left
out: it is no collector or arterial, and it is no local street either, so it
neither brings the rule in nor lets the site out of it. A public frontage
nobody could class leaves the site unread, which holds as the rule does.

The parking half is read with every other front yard's
(:func:`flats.ingest.quadfit.court_yard_lines`), so the searches that stand a
court clear of one look here too. The driveway half is :func:`checked`, on the
drive the row shows. Either holds a plan YELLOW and never RED: another plan of
the lot, or its alley, may keep the rule.

The entry's ``townhouse_front`` (``flats/config/driveway_spacing.yaml``) holds
the sentence, the busy classes and the zones its section covers.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple

from flats.designs.model import Plat
from flats.geom.corner_rank import Classed
from flats.score import flags as flag_plan

Line = tuple[float, float, float, float]

#: Every public frontage is on a busy street: the rule reaches the site.
ONLY = "only"
#: A public frontage's class is not read, and none is on a quiet street.
UNREAD = "unread"
#: The row's key (:func:`flats.ingest.quadfit.with_driveway_spacing`).
ROW_KEY = "busy_fronts"
#: What the reading rests on where the code leaves a choice (rulings.yaml).
RULING = "2026-12-24-washco-townhouse-front-busy-streets"
#: The hold of a court in a front yard (:data:`flats.ingest.court_spot.COURT_FLAG`).
COURT_FLAG = "PARKING-COURT-FRONT-YARD"
#: The hold of a drive drawn between a townhouse's front wall and the street.
DRIVE_FLAG = "ACCESS-DRIVE-FRONT-YARD"
DRIVE_REASON = "CLOSER_LOOK_DRIVE_FRONT_YARD"
#: A wall within this many degrees of a street line faces it.
FACING_DEG = 45.0
#: Feet of a drive in front of the row's end that are the drawing's rounding.
DRAWN_TOL_FT = 1.0


@dataclass(frozen=True)
class TownhouseFront:
    """An entry's rule on the townhouses of a site fronting busy streets
    alone: the zones its section covers, the classes that are busy, and the
    sentences on parking and on the driveway."""

    zones: frozenset[str]
    busy: frozenset[str]
    cite: str
    quote: str
    drive_quote: str


class BusyFronts(NamedTuple):
    """One lot's answer: :data:`ONLY` or :data:`UNREAD`, the lines of its
    public street frontages, whose yards take no townhouse's parking, and the
    code's sentences on the parking and on the driveway."""

    answer: str
    lines: tuple[Line, ...]
    quote: str = ""
    drive_quote: str = ""


def parse(raw: Mapping[str, Any] | None) -> TownhouseFront | None:
    if not raw:
        return None
    got = TownhouseFront(
        frozenset(str(z) for z in raw["zones"]), frozenset(str(c) for c in raw["busy"]),
        str(raw["cite"]), str(raw["quote"]), str(raw["drive_quote"]),
    )
    if not got.zones or not got.busy:
        raise ValueError("townhouse_front needs zones and busy")
    return got


def reading(classed: Iterable[Classed], rule: TownhouseFront | None) -> BusyFronts | None:
    """Whether the lot ``classed`` reads fronts busy streets alone; None where
    the rule does not reach it: no such rule, a frontage on a quieter street,
    or no public street at all."""
    if rule is None:
        return None
    public = [c for c in classed if not c.private_road]
    if not public or any(c.cls is not None and c.cls not in rule.busy for c in public):
        return None
    return BusyFronts(
        UNREAD if any(c.cls is None for c in public) else ONLY,
        tuple(line for c in public for line in c.lines),
        rule.quote,
        rule.drive_quote,
    )


def of_row(row: Mapping[str, Any], zone: str | None, rules: Any) -> BusyFronts | None:
    """The row's reading, in a zone the entry's section covers."""
    rule = None if rules is None else rules.townhouse_front
    return row.get(ROW_KEY) if rule is not None and zone in rule.zones else None


def townhouse_lines(s: Any) -> tuple[Line, ...]:
    """The street lines whose yard takes no parking and no driveway of the plan
    ``s``: its four homes on lots of their own, on such a site. Empty for one
    building on one lot, which the rule does not name."""
    held = getattr(s.lot, "busy_fronts", None)
    return () if held is None or s.design.plat is not Plat.unit_lots else held.lines


def ahead_ft(building: Any, drive: Any, lines: Iterable[Line]) -> float:
    """How many feet of the row's front ``drive`` stands before: the most, over
    the long walls of ``building`` that face a street of ``lines``, of the wall
    with the drive between it and that street, read square to the wall. The
    homes stand side by side along the long wall and each front door is on it,
    so an end wall is no front facade."""
    from shapely import affinity
    from shapely.geometry import LineString, box

    ring = list(building.minimum_rotated_rectangle.exterior.coords)
    (ax, ay), (bx, by) = max(zip(ring, ring[1:]), key=lambda e: math.dist(*e))
    turn, about = -math.degrees(math.atan2(by - ay, bx - ax)), building.centroid

    def level(shape: Any) -> Any:
        return affinity.rotate(shape, turn, origin=about)

    x0, y0, x1, y1 = level(building).bounds
    paved, worst = level(drive), 0.0
    for line in lines:
        (px, py), (qx, qy) = level(LineString((line[:2], line[2:]))).coords
        if abs(qx - px) < abs(qy - py):
            continue
        low, high = paved.bounds[1] - 1.0, paved.bounds[3] + 1.0
        up = (py + qy) / 2 > about.y
        if (high <= y1) if up else (low >= y0):
            continue
        inside = paved.intersection(box(x0, y1, x1, high) if up else box(x0, low, x1, y0))
        if inside.area:
            worst = max(worst, inside.bounds[2] - inside.bounds[0])
    return worst


def _cited(s: Any, shown: Mapping[str, Any], lines: tuple[Line, ...]) -> Any:
    """``s``, its court's hold resting on this rule's own sentence where the
    court stands between the homes and one of ``lines``."""
    from shapely.geometry import Polygon

    from flats.fit.draw import court_between

    if not any(f.code == COURT_FLAG for x in (s.screening, s.signed) for f in x.flags) or not shown.get("court"):
        return s
    if not court_between(Polygon(shown["building"]), Polygon(shown["court"]), lines):
        return s
    why = f"no parking in a townhouse's front yard on a site fronting busy streets alone ({s.lot.busy_fronts.quote}; {RULING})"

    def ask(x: Any) -> Any:
        return dataclasses.replace(
            x, flags=tuple(dataclasses.replace(f, source=why) if f.code == COURT_FLAG else f for f in x.flags)
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def checked(s: Any, shown: Mapping[str, Any] | None) -> Any:
    """``s`` held out of GREEN where the drive its row shows (``shown``) runs
    between a townhouse's front facade and a busy street
    (:func:`townhouse_lines`): "Driveway(s) and approach(es) are not allowed in
    the area directly between the front facade and front lot line of any of the
    Townhouses". A lane runs past the row's end, square to it, so it is never
    in front. A worse colour stays and carries the flag. Adds nothing twice."""
    lines = townhouse_lines(s)
    ring = (shown or {}).get("drive")
    if not lines or not (shown or {}).get("fits"):
        return s
    s = _cited(s, shown, lines)
    if not ring or len(ring) < 4:
        return s
    from shapely.geometry import Polygon

    from flats.score.screen import Triage

    drive = Polygon(ring)
    ahead = ahead_ft(Polygon(shown["building"]), drive if drive.is_valid else drive.buffer(0), lines)
    if ahead <= DRAWN_TOL_FT:
        return s
    flag = flag_plan.Flag(
        DRIVE_FLAG, flag_plan.LOT, DRIVE_REASON,
        source=f"the drive as drawn runs in front of {ahead:.0f} ft of the homes' front wall, on a site fronting busy "
        f"streets alone ({s.lot.busy_fronts.drive_quote}; {RULING})",
    )

    def ask(x: Any) -> Any:
        if any(f.code == DRIVE_FLAG for f in x.flags):
            return x
        reasons = x.reasons if DRIVE_REASON in x.reasons else (*x.reasons, DRIVE_REASON)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = [
    "DRIVE_FLAG", "DRIVE_REASON", "ONLY", "ROW_KEY", "UNREAD", "BusyFronts", "TownhouseFront", "ahead_ft", "checked",
    "of_row", "parse", "reading", "townhouse_lines",
]
