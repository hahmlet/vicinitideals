"""Whether a street end near a lot can be the end of a Gresham Minor Access Street.

Gresham's Table 4.0131 note 5 caps the setback "from the end of a Minor Access
Street" at 25 feet (4/4.0130.txt#L179). No map names the Minor Access Streets:
Gresham's own street-class layer holds Local, Future Local, the collectors, the
arterials and Driveway, and nothing else (FOLLOWUPS 58). So until this module
every lot within :data:`flats.geom.street_end.REACH_FT` of ANY street end was
held on ``at_street_end`` (never answered True, unknown near an end).

The code defines the street by measure. Appendix 5.000, A5.501(F)
(a5.000.public-facilities.txt#L789-L798): "a minor access street is a dead-end
street ... 1. Limits: The maximum length of a minor access street shall be 250
feet. No more than ten residential units can have frontage and/or access to a
minor access street." The Public Works Standards say how a dead-end street is
measured: "from the right-of-way line at the furthest end of the dead-end street
to the nearest right-of-way line at the first intersecting street"
(pws.txt#L3061-L3062), and set a tighter 150 ft for a minor access street with
its turnaround (pws.txt#L3055-L3056). The code's 250 ft is the larger figure,
so it is the one held: a street must be longer than THAT to be read as not a
Minor Access Street, which classes fewer streets out than 150 ft would.

**Direction.** Being a Minor Access Street end only tightens (it adds the 25 ft
maximum), so the safe error is to read too MANY streets as minor access. An end
is cleared -- read as not a Minor Access Street's end -- only where the dead-end
run it closes is measured, conservatively, longer than 250 ft:

* the run is walked along the centreline from the end point, through every
  point where only two lines meet, to the first point where three or more
  lines meet -- ANY line, alleys, driveways and private roads included, so a
  driveway junction partway down cuts the run short (shorter is the safe side);
* where the street turns, at a bend, into a line of another name, the run
  stops at the bend: "a street or series of streets that can be accessed from
  only one point" (pws.txt#L1225) could make the L-shaped pair one dead-end
  street, but the named street alone is the shorter reading, so it is held;
* any other line touching the run between its two ends (a street drawn across
  it without a shared vertex) cuts it there too;
* a run that reaches another loose end without meeting a street, or that
  starts at a point where a line other than the run touches it, is not
  measured;
* the measured centreline length is reduced by :data:`ROW_MARGIN_FT`, half the
  widest right-of-way Table A5.501 prints (104 ft, a Major Arterial,
  a5.000.public-facilities.txt#L726, plus note 2's 4 ft in the plan areas,
  #L760-L761): the code measures to the cross street's near right-of-way line,
  the centreline to its middle;
* the end of the run is the centreline's end; the right-of-way the code
  measures from lies at or beyond it, which only lengthens the street.

Ten units is not used. Counting units that "have frontage and/or access" needs
a dwelling count per lot the county copy does not hold, and a short street's
lots are what note 5 is for; a short dead end stays held.

What it does not see: a Minor Access Street drawn in the file as part of a
longer line (a stub whose own end was never digitised), and a street not in
the file at all. The first would read long and clear the end wrongly only if
the stub's end is drawn but its junction is not -- and then the stub starts at
a loose end, which leaves it unmeasured. The second has no end to measure.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Sequence

from flats.geom.street_end import NOT_PUBLIC, REACH_FT

#: A5.501(F)1, a5.000.public-facilities.txt#L793: "The maximum length of a
#: minor access street shall be 250 feet."
MAX_LENGTH_FT = 250.0

#: Half the widest right-of-way in Table A5.501 (Major Arterial 104 ft,
#: a5.000.public-facilities.txt#L726) with note 2's 4 ft plan-area widening
#: (#L760-L761): 108 / 2. Taken off every centreline run, because the code
#: measures to the first intersecting street's near right-of-way line.
ROW_MARGIN_FT = 54.0

#: A line this close to the run, away from the run's own two ends, meets it.
TOUCH_FT = 3.0

#: Stop walking once the run is this long: it is already proven too long.
_ENOUGH_FT = MAX_LENGTH_FT + ROW_MARGIN_FT + 50.0


def _key(xy: Sequence[float]) -> tuple[int, int]:
    return (round(xy[0]), round(xy[1]))


def _parts(g: Any) -> list[Any]:
    import shapely

    if g is None or g.is_empty:
        return []
    return list(shapely.get_parts(g)) if g.geom_type != "LineString" else [g]


class _Network:
    """Every line, split into parts, indexed by its snapped end points."""

    def __init__(
        self,
        geoms: Sequence[Any],
        types: Sequence[float | int | None],
        alley: Sequence[bool],
        names: Sequence[str | None] | None = None,
    ) -> None:
        import shapely

        self.lines: list[Any] = []
        self.name: list[str] = []
        self.public: list[bool] = []
        self.street: list[bool] = []
        self.at: dict[tuple[int, int], list[int]] = defaultdict(list)
        names = list(names) if names is not None else [None] * len(geoms)
        for g, t, a, n in zip(geoms, types, alley, names):
            label = n.strip().upper() if isinstance(n, str) else ""
            known = t is not None and t == t
            pub = (not a) and known and int(t) not in NOT_PUBLIC
            for part in _parts(g):
                c = part.coords
                if len(c) < 2:
                    continue
                i = len(self.lines)
                self.lines.append(part)
                self.name.append(label)
                self.public.append(pub)
                self.street.append(not a)
                self.at[_key(c[0])].append(i)
                self.at[_key(c[-1])].append(i)
        self.tree = shapely.STRtree(self.lines) if self.lines else None

    def other_end(self, i: int, node: tuple[int, int]) -> tuple[int, int]:
        c = self.lines[i].coords
        a, b = _key(c[0]), _key(c[-1])
        return b if a == node else a

    def oriented(self, i: int, node: tuple[int, int]) -> list[tuple[float, float]]:
        c = list(self.lines[i].coords)
        return c if _key(c[0]) == node else c[::-1]


def run_length(net: _Network, end: tuple[int, int]) -> float | None:
    """The dead-end run from ``end`` to the first junction, in feet of
    centreline, cut short at any line touching it; None where it cannot be
    measured (no single line leaves the end, or the run meets no street)."""
    import shapely

    here = net.at.get(end, [])
    # Start on the public line where the end is a public street's end that
    # runs on as a private one (street_end counts that end too); otherwise
    # the one line that leaves the point.
    start = [i for i in here if net.street[i]]
    if len(start) > 1:
        start = [i for i in start if net.public[i]]
    if len(start) != 1:
        return None
    used = {start[0]}
    coords = net.oriented(start[0], end)
    node = net.other_end(start[0], end)
    total = shapely.LineString(coords).length
    closed = False
    while total < _ENOUGH_FT:
        nxt = [i for i in net.at.get(node, []) if i not in used]
        if len(net.at.get(node, [])) >= 3:
            closed = True
            break
        if len(nxt) != 1:
            return None  # a loose end: the run meets no street
        i = nxt[0]
        if net.name[i] != net.name[start[0]]:
            # The street turns into one of another name at a bend: the run
            # stops there, the shorter of the two readings of "a street or
            # series of streets that can be accessed from only one point"
            # (pws.txt#L1225).
            closed = True
            break
        used.add(i)
        part = net.oriented(i, node)
        coords.extend(part[1:])
        total += shapely.LineString(part).length
        node = net.other_end(i, node)
        if node == end:
            return None  # a loop back to its own start
    if not closed and len(net.at.get(node, [])) >= 3:
        closed = True  # long enough before the walk began, and at a junction
    path = shapely.LineString(coords)
    # A line meeting the run between its ends without a shared vertex.
    cut = path.length
    if net.tree is not None:
        for j in net.tree.query(path.buffer(TOUCH_FT)):
            if int(j) in used:
                continue
            g = net.lines[int(j)]
            if g.distance(path) > TOUCH_FT:
                continue
            meet = path.intersection(g.buffer(TOUCH_FT))
            if meet.is_empty:
                continue
            d = min(path.project(shapely.Point(p)) for p in _points(meet))
            if closed and d >= path.length - TOUCH_FT - 1.0:
                continue  # the junction the run closes at
            cut = min(cut, d)
    return cut


def _points(g: Any) -> list[tuple[float, float]]:
    import shapely

    out: list[tuple[float, float]] = []
    for part in shapely.get_parts(g):
        if part.geom_type == "Point":
            out.append((part.x, part.y))
        elif hasattr(part, "exterior"):
            out.extend(part.exterior.coords)
        else:
            out.extend(part.coords)
    return out


def proven_long(length_ft: float | None) -> bool:
    """True only where a measured run, less :data:`ROW_MARGIN_FT`, is longer
    than A5.501(F)1's 250 ft."""
    return length_ft is not None and length_ft - ROW_MARGIN_FT > MAX_LENGTH_FT


#: The jurisdictions whose code defines a Minor Access Street this way.
JURISDICTIONS: frozenset[str] = frozenset({"gresham"})


def ends_all_long(
    lot: Any, ends: Sequence[tuple[int, int]], tree: Any, net: _Network, cache: dict
) -> bool | None:
    """Whether every street end within :data:`REACH_FT` of ``lot`` closes a
    run proven longer than A5.501(F)1's 250 ft. None where no end is near
    (the plain distance answers that lot) or the lot has no geometry."""
    if lot is None or lot.is_empty:
        return None
    near = tree.query(lot, predicate="dwithin", distance=REACH_FT)
    if len(near) == 0:
        return None
    for k in near:
        end = ends[int(k)]
        if end not in cache:
            cache[end] = run_length(net, end)
        if not proven_long(cache[end]):
            return False
    return True


def ends_long_column(frame: Any, streets: Any) -> list[bool | None]:
    """``street_end_runs_long`` for every row of a bridge frame: on a row of
    :data:`JURISDICTIONS`, True where every street end near the lot closes a
    dead-end run measured longer than 250 ft (so none is a Minor Access
    Street's end), False where one is not; None on every other row, and
    wherever s1's file lacks RLIS TYPE or street names."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    import shapely

    from flats.geom.street_end import street_ends

    out: list[bool | None] = [None] * len(frame)
    if "lot_wkb" not in frame.columns or "jurisdiction" not in frame.columns:
        return out
    hit = [i for i, j in enumerate(frame["jurisdiction"]) if str(j) in JURISDICTIONS]
    if not hit:
        return out
    if not {"type", "alley", "wkb", "name"} <= set(pq.read_schema(streets).names):
        return out
    roads = pd.read_parquet(streets, columns=["type", "alley", "wkb", "name"])
    geoms = shapely.from_wkb(roads["wkb"].to_numpy())
    types = pd.to_numeric(roads["type"], errors="coerce").tolist()
    alley = roads["alley"].fillna(False).astype(bool).tolist()
    ends = street_ends(geoms, types, alley)
    if not ends:
        return out
    net = _Network(geoms, types, alley, roads["name"].tolist())
    tree = shapely.STRtree(shapely.points(np.asarray(ends, dtype=float)))
    cache: dict = {}
    wkbs = frame["lot_wkb"].tolist()
    for i in hit:
        w = wkbs[i]
        lot = shapely.from_wkb(w) if isinstance(w, (bytes, bytearray)) else None
        out[i] = ends_all_long(lot, ends, tree, net, cache)
    return out


__all__ = [
    "JURISDICTIONS",
    "MAX_LENGTH_FT",
    "ROW_MARGIN_FT",
    "TOUCH_FT",
    "ends_all_long",
    "ends_long_column",
    "proven_long",
    "run_length",
]
