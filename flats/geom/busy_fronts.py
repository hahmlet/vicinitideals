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

The entry's ``townhouse_front`` (``flats/config/driveway_spacing.yaml``) holds
the sentence, the busy classes and the zones its section covers.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple

from flats.designs.model import Plat
from flats.geom.corner_rank import Classed

Line = tuple[float, float, float, float]

#: Every public frontage is on a busy street: the rule reaches the site.
ONLY = "only"
#: A public frontage's class is not read, and none is on a quiet street.
UNREAD = "unread"
#: The row's key (:func:`flats.ingest.quadfit.with_driveway_spacing`).
ROW_KEY = "busy_fronts"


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
    """One lot's answer: :data:`ONLY` or :data:`UNREAD`, and the lines of its
    public street frontages, whose yards take no townhouse's parking."""

    answer: str
    lines: tuple[Line, ...]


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


__all__ = ["ONLY", "ROW_KEY", "UNREAD", "BusyFronts", "TownhouseFront", "of_row", "parse", "reading", "townhouse_lines"]
