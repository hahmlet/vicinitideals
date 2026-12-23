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
Neighborhood Route). The same holds of a lot the code sends to its alley.

:func:`lets` is that question, of one place a drive meets the lot line. It
refuses only what the lot's own readings show: a street of a class read
higher than another of the lot's streets, or any street where the code sends
the lot to its alley. A line of no class refuses nothing here: an unread class
is the hold of the readings above (rulings.yaml
``2026-10-09-unranked-corner-yellow``), which this neither repeats nor lifts.

:func:`hold` makes the lot YELLOW, never RED: another plan may put its drive
on the right street, and :mod:`flats.ingest.drive_elsewhere` looks for one.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.geom.edges import EdgeClass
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


def lets(s: Any, lot: Any) -> Callable[[Any], bool] | None:
    """The test of a drive's mouth (a shapely line on the lot line) on
    ``lot``: False where the code sends the drive to another street (module
    docstring). None where nothing is asked."""
    from shapely.geometry import LineString

    from flats.ingest.drive_elsewhere import _code_access
    from flats.score.paper import alley_fed

    if lot.edges is None:
        return None
    alley_only = alley_fed(s.rules, lot.facts.alley)
    if not alley_only and _code_access(s.rules) != "lowest_class":
        return None
    streets = [
        (LineString(((e.x1, e.y1), (e.x2, e.y2))), e.street_rank)
        for e in lot.edges.edges
        if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley
    ]
    low = min((rank for _, rank in streets if rank is not None), default=None)

    def ok(mouth: Any) -> bool:
        for line, rank in streets:
            if line.buffer(ON_FT).intersection(mouth).length < MEETS_FT:
                continue
            if alley_only or (rank is not None and low is not None and rank > low):
                return False
        return True

    return ok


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


__all__ = ["FLAG", "RULING", "WRONG", "hold", "lets"]
