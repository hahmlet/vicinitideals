"""A lot is not RED for a street only an old record calls gravel (FOLLOWUPS 540).

Such a street (:data:`flats.fit.fire_roads.GRAVEL_UNSURE`) is no truck road, so
the hose starts farther off and the fit moves the building to where it reaches.
The plan it finds there can fail on something else, and the lot then reads RED
for a street nobody has looked at (1N2E18CB  -07700: YELLOW beside its street,
RED on its steps 60 ft back). The street is a question, and a question is YELLOW
(rulings.yaml ``2026-12-25-gravel-street-by-the-citys-record-coordinator-call``).

So a RED lot near one (:data:`NEAR_FT`) is screened once more as if those
streets were paved. A plan found that way has its hose measured again from the
roads as they are known, which is what holds it with FIRE-GRAVEL-STREET, and is
shown YELLOW. It is never GREEN: one the known roads would pass is held as well
(:func:`flats.ingest.held_plan.held_over`). A lot RED either way stays RED.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any

import numpy as np

from flats.fit.fire_roads import Network
from flats.fit.searches import Searches
from flats.ingest import held_plan

#: How far off a street can be and still change where a building may stand: the
#: hose's 155 ft, and the width of a wide street.
NEAR_FT = 250.0
#: What the answer's record (``foundation``) says of the second reading under.
KEY = "if_paved"
DOUBT = "it stands where the hose reaches only if a street the city's old record calls gravel is paved"


@dataclasses.dataclass(frozen=True)
class IfPaved:
    """A run's truck roads as if every street that may be gravel were paved."""

    roads: Network
    known: Network

    def beside(self, lot: Any) -> bool:
        """Whether such a street is near enough to ``lot`` to matter."""
        if lot.lot_geom is None:
            return False
        net = self.known.at(lot.layer_id)
        if net.gravel is None:
            return False
        near = net.tree.query(lot.lot_geom, predicate="dwithin", distance=NEAR_FT)
        return bool(np.any(net.gravel.stand[near] & ~net.freed.stand[near]))


def driven(roads: Any) -> IfPaved | None:
    """``roads`` with the streets that may be gravel driven; None where the run
    has no network that names them."""
    if not isinstance(roads, Network) or all(r.gravel is None or r.gravel is r.freed for r in roads.by_ft.values()):
        return None
    by_ft = {
        key: r if r.gravel is None else dataclasses.replace(r, walks=r.gravel, freed=r.gravel)
        for key, r in roads.by_ft.items()
    }
    return IfPaved(dataclasses.replace(roads, by_ft=by_ft), roads)


def fresh(lot: Any) -> Any:
    """``lot`` with nothing held from another reading's searches, and a share
    of work of its own."""
    searches = Searches()
    second = lot.second and dataclasses.replace(lot.second, searches=Searches(searches.work))
    return dataclasses.replace(lot, second=second, searches=searches)


def settled(s: Any, lot: Any, rough: IfPaved | None, again: Callable[[Any, Any, Network], Any]) -> Any:
    """``s``, or where it is RED beside a street that may be gravel the plan
    ``again(lot, design, roads)`` finds with that street driven, held YELLOW."""
    if held_plan.rank(s) or rough is None or not rough.beside(lot):
        return s
    other = again(fresh(lot), s.design, rough.roads)
    if held_plan.rank(other) == held_plan.GREEN:
        other = held_plan.held_over(other, s, DOUBT)
    if not held_plan.rank(other):
        return s
    note = {"instead_of": sorted({b.check for b in s.signed.binds})}
    return dataclasses.replace(other, foundation={**(other.foundation or {}), KEY: note})


__all__ = ["IfPaved", "KEY", "NEAR_FT", "driven", "fresh", "settled"]
