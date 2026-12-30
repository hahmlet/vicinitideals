"""Which of two streets the fire truck uses, where they meet at the lot
(FOLLOWUPS 595).

A street lot line can stand as near one street as another: the two meet at a
corner or an elbow beside it. Nothing here says which of them the truck comes
in by, so the hose is measured from the one that leaves it longer
(:func:`flats.fit.fire.hose_offsets`), and a lot is GREEN only where it reaches
from that one too. Short from that one alone the lot is not proven RED: it can
be built if the truck uses the other. It is RED only where the hose is too
short from every street the truck can use. One it cannot use (gravel, too
narrow, a dead end) is left out of both readings while there is one it can.

**Never GREEN.** What passes from the nearer street alone is held YELLOW with
LOT-READING-UNSETTLED (:func:`flats.ingest.held_plan.held_over`; rulings.yaml
``2026-12-28-two-streets-meet-fire-yellow``, a coordinator call).

**Asked last, and only of a RED**, as :mod:`flats.ingest.widened_street` is:
:func:`checked` runs after the whole screen on a lot RED on the hose alone and
screens it once more with :attr:`flats.ingest.quadfit.QuadfitLot.nearer_street`
set, so that a plan the longer hose passed over is found. No GREEN and no
YELLOW can move.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.ingest import held_plan
from flats.ingest.widened_street import CHECK
from flats.score.screen import fire_reach_ft

#: How the open question reads in the flag.
DOUBT = (
    "two streets meet at the lot and nobody has settled which one the fire truck stops on: "
    "the hose is {near:.0f} ft from the nearer and {far} from the other"
)


def asked(lot: Any) -> Any:
    """``lot``, in each of its readings, with the truck on the nearer street."""
    second = lot.second and dataclasses.replace(lot.second, nearer_street=True)
    return dataclasses.replace(lot, second=second, nearer_street=True)


def checked(
    lot: Any,
    got: Sequence[Any],
    differs: Callable[[], bool],
    again: Callable[[Any, Any], Any | None],
    longer: Callable[[Any], float | None],
) -> list[Any]:
    """``got``, the finished answers, each RED on the hose alone taken YELLOW
    where the hose reaches from the nearer of two streets that meet at the lot
    (module docstring). ``differs`` is whether the lot has two such streets
    that start it differently; ``again`` screens one design on another reading
    of the lot; ``longer`` is the hose round a plan as every other lot's is
    measured. The plan taken keeps that longer figure as its own, so nothing
    after this can pass it on the shorter."""
    out: list[Any] = []
    for s in got:
        binds = s.signed.binds
        alone = not held_plan.rank(s) and bool(binds) and all(b.check == CHECK for b in binds)
        found = again(asked(lot), s.design) if alone and differs() else None
        near = None if found is None or found.facts is None else found.facts.fire_route_ft
        reach = fire_reach_ft(s.rules)
        if near is None or not held_plan.rank(found) or reach is None or near > reach:
            out.append(s)
            continue
        far = longer(found)
        if far is not None and far <= reach:
            # Reached from both: no doubt about the street moved this plan.
            out.append(s)
            continue
        doubt = DOUBT.format(near=near, far="not measured" if far is None else f"{far:.0f} ft")
        kept = dataclasses.replace(found, lot=s.lot, facts=dataclasses.replace(found.facts, fire_route_ft=far))
        out.append(held_plan.held_over(kept, s, doubt))
    return out


__all__ = ["DOUBT", "asked", "checked"]
