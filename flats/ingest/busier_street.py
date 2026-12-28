"""A GREEN whose drawn drive opens on a street the code does not send it to
(FOLLOWUPS 366).

A code that sends a lot with two streets to the one of the lowest class
(``corner_access_street: lowest_class``) was asked of the plan the screen
CHARGED: a corner's named front (:func:`flats.geom.street_class.
measured_access`) and a through lot's drawn end
(:func:`flats.geom.corner.through_drive_held`). Nothing asked it of the drive
as DRAWN and shown. The plan may be moved after it is charged, a court's band
may run out to the other street, and two streets that meet at a sharp corner
are neither a corner nor a through lot to those checks. The drive's spot was
read for its spacing alone, and a busier street can be spaced clear
(Washington County 1S113BA04100: charged off the quiet front, drawn onto the
Neighborhood Route). The same holds of a lot the code sends to its alley,
whether or not the alley could feed its court (:func:`to_alley`, FOLLOWUPS
537): "If the lot abuts an alley, all parking and vehicle access to the site
must be from the alley" (or/multnomah/portland/33.266/33.266.120.txt#L33-L34).

:func:`lets` is that question, of one place a drive meets the lot line. It
refuses only what the lot's own readings show: a street of a class read
higher than another of the lot's streets, or any street where the code sends
the lot to its alley. A line of no class refuses nothing here: an unread class
is the hold of the readings above (rulings.yaml
``2026-10-09-unranked-corner-yellow``), which this neither repeats nor lifts.
It refuses a public footpath in every place, whatever the code says of
streets: nobody drives in off one (:attr:`flats.geom.edges.Edge.foot`).

:func:`unranked` is the same question of a lot on two streets, one of them of
no class, and no named front. A corner with a named front is screened with its
drive off each street and the worse kept (:func:`flats.geom.street_class.
unknown_access`); a lot whose every street is a front was not, so nothing said
its drive was on the street the code allows. There only a line of the lowest
class of all, or the alley, will do. Two streets that lie along lines
of the lot that do not touch are two whatever the angle between them
(:func:`_two_apart`, FOLLOWUPS 520: 1N224DA15500, 185th Ave and the turning
circle of Lapine St, 26 degrees apart: neither a corner nor a through lot).

:func:`hold` makes the lot YELLOW, never RED: another plan may put its drive
on the right street, and :mod:`flats.ingest.drive_elsewhere` looks for one.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.geom.edges import FOOT_RANK, EdgeClass
from flats.score import flags as flag_plan
from flats.score.screen import DRIVE_BUSIER_STREET, Screening, Triage

FLAG = "ACCESS-DRIVE-BUSIER-STREET"
RULING = "rulings.yaml 2026-12-23-drawn-drive-on-the-allowed-street"
#: What :func:`flats.ingest.quadfit.drive_spot_missed` says of a drive refused.
WRONG = "a drive meets a street the code does not send it to"
#: A drive meets a lot line where it lies along it within this, feet: both are
#: the lot's own lines, so only rounding parts them.
ON_FT = 0.5
#: A drive takes a street line it lies along for at least this, feet.
MEETS_FT = 1.0
#: The rank of the lowest class on every map (:mod:`flats.geom.street_class`):
#: no street of unread class can be lower.
LOWEST = 0


def to_alley(s: Any, lot: Any) -> bool:
    """Whether the code sends ``lot``'s drive to an alley it has a line on. An
    alley too little of which was measured beside the lot to feed its court
    (:func:`flats.score.paper.alley_fed`) leaves the plan its lane from the
    street, and the rule none the less: 1S1E24AA  -06000, on a strip read as an
    alley that nothing shows built."""
    from flats.score.paper import alley_fed

    if s.rules.get("parking_alley_access_required") is not True:
        return False
    return alley_fed(s.rules, lot.facts.alley) or any(e.alley for e in lot.edges.edges)


def lets(s: Any, lot: Any) -> Callable[[Any], bool] | None:
    """The test of a drive's mouth (a shapely line on the lot line) on
    ``lot``: False where the code sends the drive to another street (module
    docstring). None where nothing is asked."""
    from flats.ingest.drive_elsewhere import _code_access

    if lot.edges is None:
        return None
    if to_alley(s, lot):
        return _off(lot.edges, lambda rank: True)
    if _code_access(s.rules) != "lowest_class":
        return _off(lot.edges, lambda rank: rank == FOOT_RANK) if any(e.foot for e in _streets(lot.edges)) else None
    low = min((e.street_rank for e in _streets(lot.edges) if e.street_rank is not None and not e.foot), default=None)
    return _off(lot.edges, lambda rank: rank is not None and (rank == FOOT_RANK or (low is not None and rank > low)))


def unranked(s: Any) -> Callable[[Any], bool] | None:
    """The same test on a lot of two streets, one of no class, whose drive no
    second reading put on each street (module docstring): False on any street
    line not read of the lowest class there is. None on any other lot."""
    from flats.ingest.drive_elsewhere import _code_access

    lot = s.lot
    if lot.edges is None or s.front_deg is not None:
        return None
    if not lot.facts.corner and not _two_apart(_streets(lot.edges)):
        return None
    if _code_access(s.rules) != "lowest_class" or to_alley(s, lot):
        return None
    if all(e.street_rank is not None for e in _streets(lot.edges)):
        return None
    return _off(lot.edges, lambda rank: rank != LOWEST)


def _two_apart(streets: Sequence[Any]) -> bool:
    """Whether a street line of no class lies apart from one of another street:
    no run of street lines joins the two, and not one name was read on both.
    With neither classed, only two names tell two streets from one a neighbour
    stands before the middle of."""
    run = list(range(len(streets)))
    ends = [((e.x1, e.y1), (e.x2, e.y2)) for e in streets]
    for i in range(len(streets)):
        for j in range(i):
            if any(abs(p[0] - q[0]) < ON_FT and abs(p[1] - q[1]) < ON_FT for p in ends[i] for q in ends[j]):
                old, new = run[i], run[j]
                run = [new if r == old else r for r in run]
    return any(
        a.street_rank is None
        and run[i] != run[j]
        and not (a.street_name and a.street_name == b.street_name)
        and (b.street_rank is not None or bool(a.street_name and b.street_name))
        for i, a in enumerate(streets)
        for j, b in enumerate(streets)
    )


def _streets(edges: Any) -> list[Any]:
    return [e for e in edges.edges if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley]


def _off(edges: Any, wrong: Callable[[int | None], bool]) -> Callable[[Any], bool]:
    """False of a mouth along a street line whose class is ``wrong``."""
    from shapely.geometry import LineString

    barred = [
        LineString(((e.x1, e.y1), (e.x2, e.y2))).buffer(ON_FT) for e in _streets(edges) if wrong(e.street_rank)
    ]
    return lambda mouth: all(line.intersection(mouth).length < MEETS_FT for line in barred)


def hold(s: Any, off: Sequence[str]) -> Any:
    """``s`` held YELLOW for its drive's street; ``off`` says, in words, where
    each drive of its plan opens."""
    flag = flag_plan.Flag(
        FLAG,
        flag_plan.LOT,
        DRIVE_BUSIER_STREET,
        source=(
            "the code sends the drive to the lot's alley, or to the street of the lowest class, and the drawn "
            f"plan's drive opens on another ({RULING}): " + "; ".join(dict.fromkeys(off))
        ),
    )

    def ask(x: Screening) -> Screening:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if DRIVE_BUSIER_STREET in x.reasons else (*x.reasons, DRIVE_BUSIER_STREET),
            flags=x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag),
        )

    # drive_held: another drive may be looked for (flats.ingest.drive_elsewhere).
    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed), drive_held=True)


__all__ = ["FLAG", "RULING", "WRONG", "hold", "lets", "to_alley", "unranked"]
