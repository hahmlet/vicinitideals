"""The yard along a corner's side street, where the code states it as a side
yard (FOLLOWUPS 664).

Portland's setback tables name a front, a side and a rear, and no row for the
side street. Unstated, the envelope keeps the FRONT's number there, the larger.
But 33.910 says which row it is: "On a corner lot, the longer lot line which
abuts a street is a side lot line", and a "side street lot line" is "both a side
lot line and a street lot line". So Table 110-4's side row (5 ft, 10 in the
largest zones) and Table 120-4's reach it. The commercial zones state one number
for every street lot line, and are not read here.

Read only by the screen's last try (:attr:`flats.designs.model.Design.
corner_yard`), of a lot RED on everything else, so no plan that stands moves,
and only where :func:`settled` says which street line is the side one. A
larger yard the code sets on the line stands beside it: a scenic corridor's
(33.480), the Springwater Corridor's strip (33.537) and Glendoveer's own side
yard (33.530) are read on the line or in the zone file, and the yards nobody
stored (33.540's maps, 33.550, 33.515's streetscape) keep their holds.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any

from flats.fit.frontage import street_chains
from flats.geom.corner import EQUAL_LINE_FT, _split_ends, is_corner
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, bearing_delta
from flats.geom.front_line import CLIP_MAX_FT, shortest, street_lines_ft

SIDE = "setback_side_ft"
STREET_SIDE = "setback_street_side_ft"

#: Each place whose definitions make a corner's longer street line a side lot
#: line, where that is said, and its zones whose table states a side yard and no
#: other for that line.
STATED: dict[str, tuple[str, frozenset[str]]] = {
    "or/multnomah/portland": (
        "or/multnomah/portland/33.910/33.910.030.txt#L546-L551",
        # 33.110.txt#L444-L453 (Table 110-4); 33.120.txt#L530-L534 (Table 120-4).
        # RF is left out: 33.110.265.E allows a fourplex in R20 through R2.5 only
        # (33.110.txt#L1431-L1432).
        frozenset({"R20", "R10", "R7", "R5", "R2.5", "RM1", "RM2"}),
    ),
}

#: A piece of street line this far off its street runs with neither street: a
#: cut or a rounded corner's chord.
CUT_OFF_DEG = 5.0


def _cut_ft(edges: Any) -> float:
    """How much of the street line is a cut or rounded corner: its pieces no
    longer than a clip that run with neither street."""
    streets = [float(b) for b in edges.front_bearings[:2]]
    return sum(
        e.length_ft
        for chain in street_chains(edges) for e in chain
        if e.length_ft <= CLIP_MAX_FT and min(bearing_delta(e.bearing_deg, b) for b in streets) > CUT_OFF_DEG
    )


def cut_decides(edges: Any) -> bool:
    """Whether a corner's two streets are nearer in length than its own cut or
    rounded corner, which belongs to neither: counted to one street or the other
    it would name the front, so nobody can say which street that is."""
    lines = street_lines_ft(edges) if is_corner(edges) else ()
    if not lines or not all(lines):
        return False
    cut = _cut_ft(edges)
    apart = (abs(min(x[k] for x in lines[0]) - min(x[k] for x in lines[1])) for k in (0, 2))
    return cut > EQUAL_LINE_FT and min(apart) <= cut


def settled(edges: Any) -> bool:
    """Whether a corner lot's lines say which street line is its side one.

    Not where nobody can say which street's is the shortest
    (:func:`flats.geom.front_line.shortest`, :func:`cut_decides`), nor where the
    side street runs along two opposite lines, or along a line that meets the
    front street nowhere: "a through lot has two front lot lines regardless"
    (33.910.030.txt#L539-L541), and each keeps the front yard. Lines read as no
    corner name no side street, and there is nothing to settle.
    """
    import shapely
    from shapely.geometry import LineString

    if edges is None or cut_decides(edges):
        return False
    if not is_corner(edges):
        return True
    named = shortest(edges)
    if named.doubt:
        return False
    streets = [e for chain in street_chains(edges) for e in chain]
    held = [(e.x1, e.y1, e.x2, e.y2) for e in streets]
    corners = [p for e in edges.edges for p in ((e.x1, e.y1), (e.x2, e.y2))]
    for front in named.bearings:
        fronts, sides = (
            [LineString([(e.x1, e.y1), (e.x2, e.y2)]) for e in streets if (bearing_delta(e.bearing_deg, front) <= BEARING_CLUSTER_TOL_DEG) is own]
            for own in (True, False)
        )
        others = [float(b) for b in edges.front_bearings if bearing_delta(float(b), front) > BEARING_CLUSTER_TOL_DEG]
        if any(_split_ends(held, corners, b) is not None for b in others):
            return False
        # Each run of side street, its pieces that touch taken as one.
        runs = shapely.get_parts(shapely.union_all([x.buffer(0.5) for x in sides])) if sides else ()
        if any(min((x.distance(f) for f in fronts), default=math.inf) > CLIP_MAX_FT for x in runs):
            return False
    return True


def read(rules: Any) -> Any:
    """``rules`` with the side street's yard the side yard's, or ``rules``."""
    held = STATED.get(rules.jurisdiction)
    side = rules.values.get(SIDE)
    if held is None or rules.zone not in held[1] or side is None or STREET_SIDE in rules.values or STREET_SIDE in rules.exempted:
        return rules
    return dataclasses.replace(rules, values={**rules.values, STREET_SIDE: dataclasses.replace(side, name=STREET_SIDE)})


class Rules:
    """A rule set every resolution of which is :func:`read`."""

    def __init__(self, rules: Any) -> None:
        self._rules = rules

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        return read(self._rules.resolve(*args, **kwargs))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def of(rules: Any, designs: Any) -> Any:
    """``rules``, or :class:`Rules` of them where ``designs`` ask for it."""
    return Rules(rules) if not isinstance(rules, Rules) and any(d.corner_yard for d in designs) else rules


__all__ = ["STATED", "Rules", "cut_decides", "of", "read", "settled"]
