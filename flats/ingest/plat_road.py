"""Lots whose drive as drawn opens onto a private road of a plat they are no part of: YELLOW (FOLLOWUPS 619).

Steph 2026-12-05, rulings.yaml ``2026-12-05-private-road-right-assumed``: where a lot's
only way in is a private road, "Assume the right exists". A lot with a street of its own
asks for no such assumption, and the short private court beside it belongs to the plat
that made the court: its homes own it, in shares or through their association, and the
lot next door does not. :mod:`flats.geom.drive_ground` lets a drive leave over a named
private court's own tract all the same, so 15015 SW Trenton Ct (1S105AB01900) was GREEN
with its drive through the back fence onto Cyber Ct (coordinator call, rulings.yaml
``2026-12-30-drive-onto-another-plats-court``).

Asked at the assign step (:func:`flats.ingest.public_road.run`) of a GREEN lot whose drawn
cars come in over a private road, with a public street of its own besides. Only of a GREEN:
some 550 YELLOW lots are drawn so too, most onto a driveway with no name, and each is asked
the day the rest of it turns green.
The lot is one of the road's own where any of these says so:

* its address on the roll is on that road;
* the roll gives it a share of a private tract (:mod:`flats.ingest.tract_shares`, Portland);
* a lot of the same plat has its address on that road (:mod:`flats.ingest.plats`,
  Washington County);
* a person read it so (:data:`READ`).

Else it is held. The roll of Clackamas County names no plat we hold, so there only the
address speaks. A lot with no public street keeps the assumed right.

The screen asks the same first (:func:`courts`, FOLLOWUPS 622): such a line takes no
drive, so the plan is drawn again with its drive on the lot's own street and screened
whole. What reaches the assign step GREEN has its drive there, and this is the check of it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from flats.geom.drive_ground import KNOWN_SUFFIXES, PRIVATE_KINDS, PRIVATE_TYPES, REACH_FT, STREET_CLASS, Ground, addressed
from flats.ingest import plats, tract_shares

REASON, FLAG = "ROAD_OF_ANOTHER_PLAT", "ACCESS-ROAD-OTHER-PLAT"
#: Lots the committed files cannot place, read one by one (2026-12-30), and what was read.
READ: Mapping[str, str] = {
    "1S121DD24000": "7455 SW Sorrento Rd: the county describes it and Deer Oak Ln's tract as the same plat, Hidden Oaks",
    "22E09CB05800": "15815 SE Johnson Rd: the lane along its north side is in the county's own road parcel, on no tax lot",
}
ASK = (
    "The lot may still work with its driveway on its own street; that plan was not drawn. "
    "Find a recorded right to use the private road, or have the driveway moved, before buying"
)


@dataclass(frozen=True)
class Homes:
    """What ties a lot to a private road: addresses, plats and shares, by TLID."""

    address: Mapping[str, str] = field(default_factory=dict)
    plat: Mapping[str, str] = field(default_factory=dict)
    #: The addresses of each such plat's lots.
    on_plat: Mapping[str, Iterable[str]] = field(default_factory=dict)
    shares: frozenset[str] = frozenset()


def load(fabric: Path, asked: Iterable[str]) -> Homes:
    """:class:`Homes` for the ``asked`` lots, off quadfit's tax lots and the two committed pulls."""
    import pyarrow.parquet as pq

    want = {str(t).rstrip() for t in asked}
    named: dict[str, str] = {}
    if plats.CURRENT.is_file():
        for r in pq.read_table(plats.CURRENT, columns=["TLID", "plat"]).to_pylist():
            if r["plat"] and (key := plats.tlid_key(r["TLID"])):
                named[key] = str(r["plat"])
    of = {t: named[k] for t in want if (k := plats.tlid_key(t)) in named}
    ours = set(of.values())
    address: dict[str, str] = {}
    on_plat: dict[str, set[str]] = {}
    for b in pq.ParquetFile(fabric).iter_batches(20000, columns=["TLID", "SITEADDR"]):
        for t, said in zip(b.column(0).to_pylist(), b.column(1).to_pylist(), strict=True):
            tlid = str(t).rstrip()
            if not said:
                continue
            if tlid in want:
                address[tlid] = str(said)
            if (name := named.get(plats.tlid_key(tlid) or "")) in ours:
                on_plat.setdefault(str(name), set()).add(str(said))
    return Homes(address, of, on_plat, tract_shares.load())


def belongs(tlid: str, road: str, homes: Homes) -> bool:
    """Whether the lot is one of those the private ``road`` (``CYBER CT``) was made for."""
    if tlid in READ or tlid in homes.shares:
        return True
    name, _, suffix = road.upper().rpartition(" ")
    if not name or suffix not in KNOWN_SUFFIXES:
        name, suffix = road.upper(), ""
    said = (homes.address.get(tlid), *homes.on_plat.get(homes.plat.get(tlid, ""), ()))
    return any(addressed(a, name, suffix) for a in said)


def why(row: Mapping[str, Any], tlid: str, drawing: Any, on: Any, homes: Homes) -> str | None:
    """The words a lot with these street lines (s4 ``edges_json``, ``street_kind_json``) is
    held with, or None where it passes. ``on`` is :class:`flats.ingest.public_road.Roads`."""
    from flats.ingest.public_road import leaves_over, street_lines

    lines, kinds = street_lines(row)
    if not any(k in PRIVATE_KINDS for k in kinds) or all(k in PRIVATE_KINDS for k in kinds):
        return None
    at = leaves_over(drawing, lines)
    if at is None or kinds[at] not in PRIVATE_KINDS:
        return None
    near = on.way_tree.query(lines[at], predicate="dwithin", distance=REACH_FT)
    if not len(near):
        return None
    road = on.names[min(near, key=lambda i: (on.ways[i].distance(lines[at]), i))]
    if belongs(tlid, road, homes):
        return None
    called = f" ({road})" if road else ""
    return (
        f"The driveway as drawn opens onto a private road{called} that was made for the homes beside it, and nothing "
        f"read shows this lot is one of them. {ASK}"
    )


def courts(edges: Sequence[Sequence[Any]], kinds: Sequence[Any] | None, tlid: str, ground: Ground, homes: Homes) -> frozenset[int]:
    """Which of a lot's street lines (s4 ``edges_json``, ``street_kind_json``) lie on a
    **named** private road the lot is no part of. A lane with no name is
    :mod:`flats.geom.drive_ground`'s to read, off the ground beside it."""
    import numpy as np
    import shapely

    if not isinstance(kinds, list) or len(kinds) != len(edges):
        return frozenset()
    out = set()
    for n, (e, kind) in enumerate(zip(edges, kinds, strict=True)):
        if len(e) < 5 or e[4] != STREET_CLASS or kind not in PRIVATE_KINDS:
            continue
        line = shapely.LineString([e[:2], e[2:4]])
        near = ground.way_tree.query(line, predicate="dwithin", distance=REACH_FT)
        near = near[np.isin(ground.types[near], list(PRIVATE_TYPES))]
        if not len(near):
            continue
        k = min(near, key=lambda i: (ground.ways[i].distance(line), i))
        name = str(ground.names[k])
        if name and not belongs(tlid, f"{name} {ground.suffixes[k]}".strip(), homes):
            out.add(n)
    return frozenset(out)


__all__ = ["FLAG", "READ", "REASON", "Homes", "belongs", "courts", "load", "why"]
