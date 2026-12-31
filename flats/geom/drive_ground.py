"""Whose ground a drive drives onto when it leaves the lot (FOLLOWUPS 546).

quadfit s4 calls a lot line a street line where a centreline runs within 50 ft
of it, and never asks what lies between the two. So a drive was drawn out
through the side hedge onto the next complex's parking (1S2E10AB  -04100), over
the neighbourhood's planted strip (1N232BA03900), or onto the driveway of the
houses behind (1S110BD12100), and the lot was GREEN: of 6,229 GREEN drawings of
run 158, a hundred leave onto another tax lot.

Most of those hundred are right. What makes them right, read one by one on the
photos, is the rule here (coordinator call, rulings.yaml
``2026-12-26-drive-lands-on-a-street-coordinator-call``). A drive may leave
over a point of a street line where the ground just outside is

* no tax lot at all: the right-of-way. But a private lane's tract is often on
  no tax lot map we hold, and reads the same. Where the nearest street is a
  lane with no name, the public street is past :data:`STRIP_FT` and the county
  draws no road parcel there, it is that lane, and only a lot the roll gives a
  share of a tract (:mod:`flats.ingest.tract_shares`) may use it (FOLLOWUPS
  562: 1N2E22CC  -02801 left over the tract of the plat next door);
* a tax lot the **public street** runs in, that nobody could build on: the
  county gives it no value, or a public body holds it. Or the street's
  centreline runs along the lot line itself (:data:`ALONG_FT`): an old lot is
  drawn to the middle of its road, and the tax lot across begins there;
* the **private street's own ground**: a street with a name, no farther than
  :data:`STRIP_FT` from the line, on a tax lot of no value (a tract);
* or any street, on anybody's ground, that is in the lot's **own address**.

A named private street's own ground is a street only for the homes it was made
for. The short court of the plat next door is theirs, in shares or through their
association (FOLLOWUPS 619, 622; rulings.yaml
``2026-12-30-drive-onto-another-plats-court``). ``courts`` names the lines that
lie on one (:func:`flats.ingest.plat_road.courts`), and the whole of such a line
is barred where the lot has a **public** street to use instead: 15015 SW Trenton
Ct (1S105AB01900) was drawn out through its back fence onto Cyber Ct.

Anything else is somebody else's ground: a neighbour's lot, a strip between the
lot and its street, or a lane with no name, whose owners nobody has asked. A
lane with no name is the ordinary driveway of the houses behind.

:func:`barred` gives those stretches of the lot's street lines. **Only where
the lot has another street**: a lot reached by nothing but a private road over
a neighbour's land keeps it (Steph 2026-12-05, rulings.yaml
``2026-12-05-private-road-right-assumed``: "Assume the right exists"). An alley
is no such street: whether a mapped alley can be driven is FOLLOWUPS 545's.

A barred stretch is still a street line for every yard. Only the drive may not
use it: :mod:`flats.ingest.others_ground` writes it on the row, the plan is
looked for again with its drive on the other street
(:mod:`flats.ingest.drive_elsewhere`), and where none is found the lot is
YELLOW, never RED.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

#: s4's letter for a street line.
STREET_CLASS = "F"
#: RLIS centrelines: a named private road, a drive with no name, an alley
#: (:data:`flats.geom.street_class` holds the domain; s4's ``DRIVE_TYPES``).
PRIVATE_TYPES = frozenset({1700, 1800})
ALLEY_TYPES = frozenset({1600})
#: s4's kinds of street line no drive may use anyway
#: (:data:`flats.ingest.quadfit.LIMITED_STREET_KINDS`, less the connector), and a
#: private lane the map does not say the lot may use (:mod:`flats.ingest.lane_streets`).
NO_WAY_IN = frozenset({"freeway", "limited", "rail", "lane"})
#: s4's kinds of street line that a private road makes.
PRIVATE_KINDS = frozenset({"drive", "drive_on_lot", "drive_off_lot"})
#: How far apart a line is asked, and how far off its ends the first point is.
STEP_FT, END_FT = 10.0, 5.0
#: How far off the lot line the ground is looked at: past the crooks of two
#: lines drawn for one, and in a strip of a yard or more.
PROBES_FT = (3.0, 8.0)
#: How far inside the lot the point lies that tells the lot itself, and
#: anything stacked on it, from the ground beside it.
SELF_FT = 2.0
#: How far from its line s4 looked for a street.
REACH_FT = 50.0
#: A centreline this near the lot line runs along it: the two lots across meet
#: in the middle of their road. Farther in, it is a drive on the other's lot.
ALONG_FT = 5.0
#: Half of a fifty-foot street, and a foot: a lot line farther than this from
#: a private street has something else between, a row of trees or parked cars.
STRIP_FT = 26.0
#: The least street line a drive could use instead.
OTHER_FT = 20.0
#: The kinds of street as the map and the county's addresses shorten them.
SUFFIXES = {"LP": "LOOP", "WY": "WAY", "AV": "AVE", "TR": "TER", "TERR": "TER", "LANE": "LN", "CR": "CIR", "PK": "PKWY"}
KNOWN_SUFFIXES = frozenset(
    {"ALY", "AVE", "BLVD", "CIR", "CT", "DR", "HWY", "LN", "LOOP", "PKWY", "PL", "RD", "ST", "TER", "TRL", "WAY"}
)
#: Why a stretch is barred.
LOT, STRIP, LANE, COURT = "lot", "strip", "lane", "court"
WORDS = {
    LOT: "another owner's lot",
    STRIP: "a strip of another owner's ground between the lot and the street",
    LANE: "a private lane with no name, on another owner's ground",
    COURT: "a private road made for the homes of another plat",
}


@dataclass(frozen=True)
class Ground:
    """The tax lots and the street centrelines, each with its tree."""

    polys: Any
    tree: Any
    #: Whether a tax lot has no value of any kind on the roll, or a public
    #: body holds it (property class 9xx).
    nobodys: Any
    ways: Any
    way_tree: Any
    names: Any
    suffixes: Any
    types: Any
    #: Each tax lot's address on the county's roll, by TLID.
    addresses: Mapping[str, str]
    #: The county's road and river parcels (``-STR``, ``ROADS``), a tree, and
    #: the TLIDs of the lots with a share of a private tract.
    road_tree: Any = None
    shares: frozenset[str] = frozenset()


def load(fabric: Path, roads: Path, shares: frozenset[str] = frozenset()) -> Ground:
    """:class:`Ground` off the taxlot fabric (s1_lots) and the street map
    (s1_streets, with its alleys)."""
    import pandas as pd
    import shapely

    from flats.geom import roll
    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    f = pd.read_parquet(fabric, columns=["TLID", "PROP_CODE", "SITEADDR", *roll.VALUE_FIELDS, "wkb"])
    off_roll = f["TLID"].astype(str).str.rstrip().str.contains(NOT_A_TAXLOT_RE)
    road_tree = shapely.STRtree(shapely.from_wkb(f.loc[off_roll, "wkb"].to_numpy()))
    f = f[~off_roll]
    zero = np.ones(len(f), dtype=bool)
    for c in roll.VALUE_FIELDS:
        # No value on the roll is no price either: a street's own ground is
        # carried with none in two of the three counties.
        zero &= pd.to_numeric(f[c], errors="coerce").fillna(0.0).to_numpy() == 0
    public = f["PROP_CODE"].astype(str).str.fullmatch(r"9\d\d").to_numpy()
    polys = shapely.from_wkb(f["wkb"].to_numpy())
    said = f.loc[f["SITEADDR"].notna(), ["TLID", "SITEADDR"]].astype(str)
    addresses = dict(zip(said["TLID"].str.rstrip(), said["SITEADDR"]))
    s = pd.read_parquet(roads, columns=["name", "ftype", "type", "wkb"])
    types = pd.to_numeric(s["type"], errors="coerce").fillna(0).astype(int).to_numpy()
    keep = ~np.isin(types, list(ALLEY_TYPES))
    ways = shapely.from_wkb(s["wkb"].to_numpy()[keep])
    names, suffixes = (s[c].fillna("").astype(str).str.strip().str.upper().to_numpy()[keep] for c in ("name", "ftype"))
    return Ground(
        polys, shapely.STRtree(polys), zero | public, ways, shapely.STRtree(ways), names, suffixes, types[keep],
        addresses, road_tree, shares,
    )


def addressed(address: Any, name: str, suffix: str = "") -> bool:
    """Whether a street (``DOGWOOD``, ``PL``) stands in the lot's address. An
    address on the street of the same name and another kind (``5195 SW DOGWOOD
    LN``) is not on it."""
    if not name:
        return False
    m = re.search(rf"\b{re.escape(name)}\b\s*([A-Z]*)", str(address or "").upper())
    if m is None:
        return False
    said = SUFFIXES.get(m.group(1), m.group(1))
    return not suffix or said not in KNOWN_SUFFIXES or said == SUFFIXES.get(suffix, suffix)


def _unmapped_lane(p: Any, outside: Sequence[Any], g: Ground) -> bool:
    """Whether ground on no tax lot is a private lane's, not a street's
    (module docstring)."""
    import shapely

    near = g.way_tree.query(p, predicate="dwithin", distance=REACH_FT)
    if not len(near):
        return False
    far = shapely.distance(g.ways[near], p)
    private = np.isin(g.types[near], list(PRIVATE_TYPES))
    k = int(np.argmin(far))
    if not private[k] or g.names[near[k]] or bool((far[~private] <= STRIP_FT).any()):
        return False
    return g.road_tree is None or not any(len(g.road_tree.query(q, predicate="intersects")) for q in outside)


def _why(
    x: float, y: float, own: Any, inside: Any, outside: Sequence[Any], address: Any, g: Ground, share: bool = False,
) -> str:
    """Why a drive may not leave the lot at ``(x, y)`` of its line; "" where
    it may. ``own`` is the lot, ``outside`` the points looked at."""
    import shapely

    on = None
    for p in outside:
        for i in g.tree.query(p, predicate="intersects"):
            if not g.polys[i].contains(inside):
                on = int(i)
                break
        if on is not None:
            break
    p = shapely.Point(x, y)
    if on is None:
        return LANE if not share and _unmapped_lane(p, outside, g) else ""
    near = g.way_tree.query(p, predicate="dwithin", distance=REACH_FT)
    if not len(near):
        return ""
    far = shapely.distance(g.ways[near], p)
    public = ~np.isin(g.types[near], list(PRIVATE_TYPES))
    pick = np.flatnonzero(public) if public.any() else np.arange(len(near))
    k = min(pick, key=lambda k: far[k])
    # Any street of the kind that would do, will do: two may meet here. So will
    # the private street in the lot's address, where a public one lies past it.
    mine = [*pick, *(j for j in range(len(near)) if far[j] <= far[k])]
    if any(addressed(address, g.names[near[j]], g.suffixes[near[j]]) for j in mine):
        return ""
    way, d = g.ways[near[k]], float(far[k])
    at = way.interpolate(way.project(p))
    carried = g.polys[on].distance(at) < 0.5
    if public.any():
        if d <= ALONG_FT or (carried and g.nobodys[on]):
            return ""
        return LOT if carried or not g.nobodys[on] else STRIP
    if not g.names[near[k]]:
        return LANE if g.nobodys[on] else LOT
    if d <= ALONG_FT or (carried and g.nobodys[on] and d <= STRIP_FT):
        return ""
    return STRIP if g.nobodys[on] else LOT


def barred(
    edges: Sequence[Sequence[Any]], kinds: Sequence[Any] | None, lot: Any, address: Any, g: Ground, share: bool = False,
    courts: frozenset[int] = frozenset(),
) -> list[list[Any]]:
    """The stretches of one lot's street lines (s4 ``edges_json``, with
    ``street_kind_json``) a drive may not leave over, and why; none where the
    lot has no other street (module docstring). ``share``: whether the roll
    gives the lot a share of a private tract; ``courts``: which of ``edges`` lie on
    another plat's private road, barred whole where a public street is left."""
    import shapely

    from flats.geom.private_street import outward

    kinds = kinds if isinstance(kinds, list) and len(kinds) == len(edges) else [None] * len(edges)
    out: list[list[Any]] = []
    other = public = 0.0
    for at, (e, kind) in enumerate(zip(edges, kinds)):
        if len(e) < 5 or e[4] != STREET_CLASS or kind in NO_WAY_IN:
            continue
        x1, y1, x2, y2 = (float(v) for v in e[:4])
        length = math.hypot(x2 - x1, y2 - y1)
        way = outward(x1, y1, x2, y2, lot) if length > 2 * END_FT else None
        if way is None:
            continue
        nx, ny = way
        n = max(1, round((length - 2 * END_FT) / STEP_FT))
        open_ft = 0.0
        run: list[Any] | None = None
        for k in range(n):
            a, b = k / n, (k + 1) / n
            t = (END_FT + (k + 0.5) * (length - 2 * END_FT) / n) / length
            x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
            inside = shapely.Point(x - nx * SELF_FT, y - ny * SELF_FT)
            why = COURT if at in courts else _why(x, y, lot, inside, [shapely.Point(x + nx * d, y + ny * d) for d in PROBES_FT], address, g, share)
            if not why:
                open_ft += (b - a) * length
                run = None
                continue
            if run is None:
                run = [x1 + (x2 - x1) * a, y1 + (y2 - y1) * a, 0.0, 0.0, why]
                out.append(run)
            run[2:4] = [x1 + (x2 - x1) * b, y1 + (y2 - y1) * b]
        other = max(other, open_ft)
        if kind not in PRIVATE_KINDS:
            public = max(public, open_ft)
    if courts and public < OTHER_FT:
        # No public street of its own: the right to use the court is assumed.
        return barred(edges, kinds, lot, address, g, share)
    if other < OTHER_FT:
        return []
    return [[round(r[0], 2), round(r[1], 2), round(r[2], 2), round(r[3], 2), r[4]] for r in out]


__all__ = ["COURT", "LANE", "LOT", "STRIP", "WORDS", "Ground", "addressed", "barred", "load"]
