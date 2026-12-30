"""A lot RED on the fire hose alone beside a road somebody doubts (FOLLOWUPS 601).

Where only a private road on other land, or one across the lot itself, makes a
street line of the lot's, the lot is screened as s4 read it and again without
that line, and the worse kept (:func:`flats.ingest.quadfit.drive_reading`). The
second reading is asked for the yards: such a road may make none. It took the
road from under the fire truck too, so the hose came from the lot's other
street, or from nowhere, and the lot read RED on a road nobody had shown a
truck cannot use.

A doubtful road is YELLOW (rulings.yaml ``2026-11-10-narrow-street-fire-yellow``,
``2026-11-10-fire-long-dead-end-yellow``, ``2026-12-28-two-streets-meet-fire-yellow``).
So a lot RED on the hose alone is screened once more with the truck on every
street it touches in both readings
(:func:`flats.ingest.quadfit.hose_from_every_street`), and what passes is held
YELLOW with LOT-READING-UNSETTLED (:func:`flats.ingest.held_plan.held_over`),
the flag saying how far the hose is without the road. **Never GREEN.** Past plans have been
asked this since 2026-12-30 (:mod:`flats.ingest.known_plan`); this is the same
question of every other lot. Its yards stay the worse reading's: only where the
hose starts changes.

Which roads carry a truck, and how far along them, is read as for any lot
(:mod:`flats.fit.fire_roads`), so a road too far off to reach the back of the
homes, or one the truck cannot enter, leaves the lot RED.

**Asked last, and only of a RED**, as :mod:`flats.ingest.tied_streets` is. No
GREEN and no YELLOW can move.

Of the 223 such lots of run 173, 33 are within the hose's reach from the
doubted road at the plan they show; 30 of those were read on aerial photos
(2026-12-30), 29 with a road or lane in plain use at the doubted line.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.ingest import held_plan
from flats.ingest.widened_street import CHECK

#: How the open question reads in the flag.
DOUBT = (
    "a private road by the lot may not be one a fire truck can use: "
    "the hose reaches from it, and is {far} without it"
)


def checked(
    lot: Any,
    got: Sequence[Any],
    every_street: Callable[[Any], Any | None],
    again: Callable[[Any, Any], Any | None],
) -> list[Any]:
    """``got``, the finished answers, each RED on the hose alone taken YELLOW
    where the hose reaches with the truck on the doubted road too (module
    docstring). ``every_street`` is the lot read so, None where no road of its
    is in doubt; ``again`` screens one design on that reading. The plan taken
    keeps the RED's longer hose as its own, so nothing after this can pass it
    on the shorter."""
    asked = every_street(lot)
    out: list[Any] = []
    for s in got:
        binds = s.signed.binds
        alone = not held_plan.rank(s) and bool(binds) and all(b.check == CHECK for b in binds)
        found = again(asked, s.design) if asked is not None and alone else None
        if found is None or not held_plan.rank(found):
            out.append(s)
            continue
        far = None if s.facts is None else s.facts.fire_route_ft
        facts = found.facts and dataclasses.replace(found.facts, fire_route_ft=far)
        doubt = DOUBT.format(far="not measured" if far is None else f"{far:.0f} ft")
        out.append(held_plan.held_over(dataclasses.replace(found, lot=s.lot, facts=facts), s, doubt))
    return out


__all__ = ["DOUBT", "checked"]
