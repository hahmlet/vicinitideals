"""A code that leaves the driveway's street to the owner between classes of
street, on a lot fronting only those (FOLLOWUPS 365).

``corner_access_street: lowest_class`` sends a lot of two streets to the
quieter one. Washington County's middle-housing rule says no such thing of a
lot "with frontages only on local streets and/or neighborhood routes": it "may
have either" its approaches on one frontage or one on each (CDC 430-84.3
B(4)(c)(iii)). The lowest-class reading is held there for the lots with a
collector or arterial too, where the county's own access rules steer the drive
to the quieter street. Such an entry names the classes and the sentence
(``corner_rank.either`` in ``flats/config/driveway_spacing.yaml``).

:func:`eased` reads the zone's answer as ``any`` on such a lot: every street
line's class read, every one of them named, and two of them different (on one
class the lowest-class rule already lets the drive use each street). A line of
no class, or of any other class, leaves the code's reading as it was.

:func:`ways` is a corner plan's two ways in, its drive charged off the side
street or as a lane off the front, and :func:`better` the one kept: the owner's
choice, so the better, and on a tie the one on the quieter street, which was
the only one screened before.
"""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable, Sequence
from typing import Any

from flats.geom import driveway_spacing
from flats.geom.corner_rank import rank_of
from flats.geom.edges import EdgeClass
from flats.geom.street_class import measured_access

FIELD = "corner_access_street"
_STREET = (EdgeClass.front, EdgeClass.street_side)


@functools.lru_cache(maxsize=None)
def ranks_of(layer_id: str) -> frozenset[int]:
    """The map ranks of the classes ``layer_id``'s code lets the drive use as
    the owner likes; none where it names none."""
    entry = driveway_spacing.load_rules().get(layer_id)
    either = None if entry is None or entry.corner_rank is None else entry.corner_rank.either
    if entry is None or either is None:
        return frozenset()
    spec = driveway_spacing.spec_of(entry.map)
    ranks = [rank_of(cls, entry, spec) for cls in either.classes]
    return frozenset(r for r in ranks if r is not None)


def eased(rules: Any, layer_id: str, edges: Any) -> Any:
    """``rules``, its lowest-class access read ``any`` where every street of
    the lot is one the code lets the drive use (module docstring)."""
    held = rules.values.get(FIELD)
    named = ranks_of(layer_id)
    if not named or edges is None or held is None or held.value != "lowest_class":
        return rules
    read = {e.street_rank for e in edges.edges if e.cls in _STREET and not e.alley}
    if len(read) < 2 or not read <= named:
        return rules
    return dataclasses.replace(
        rules, values={**rules.values, FIELD: dataclasses.replace(held, value="any", shadowed="lowest_class")}
    )


def ways(rules: Any, edges: Any, front: float | None) -> tuple[Any, ...]:
    """The two ways into one named-front plan of an :func:`eased` corner lot,
    the quieter street's first; none on any other plan."""
    from flats.ingest.drive_elsewhere import fronted

    held = rules.values.get(FIELD)
    if held is None or held.value != "any" or held.shadowed != "lowest_class":
        return ()
    lane = fronted(rules, edges, front)
    if lane is None:
        return ()
    code = dataclasses.replace(rules, values={**rules.values, FIELD: dataclasses.replace(held, value="lowest_class")})
    return (rules, lane) if measured_access(code, edges, front) is code else (lane, rules)


def better(by_access: Sequence[tuple[Any, tuple[Any, Any]]], rank: Callable[[Any], tuple[Any, ...]]) -> tuple[Any, Any]:
    """The way in kept, and its plan: the better colour, the first on a tie."""
    return min(by_access, key=lambda v: rank(v[1][0])[:3])


__all__ = ["better", "eased", "ranks_of", "ways"]
