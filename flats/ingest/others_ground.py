"""A drive drawn off the lot onto somebody else's ground (FOLLOWUPS 546).

:mod:`flats.geom.drive_ground` reads which stretches of a lot's street lines
have another's lot, a strip, an unnamed private lane or another plat's private
court (:func:`flats.ingest.plat_road.courts`) outside them rather than a street. :func:`mark` writes them on the row beside the lines on a state
highway (:data:`flats.ingest.state_highway.ROW_KEY`): both are lines the lot
fronts and no drawn drive may open on, so every step that keeps a drive off a
highway -- the check of the drawn plan, the search for another
(:mod:`flats.ingest.drive_elsewhere`), the drive proved beside the building
(:mod:`flats.ingest.side_drive`), a lot line moved off a neighbour's driveway
(:mod:`flats.geom.others_way`) -- keeps it off these the same way.

:func:`hold` makes the lot YELLOW where no plan opens elsewhere, never RED: the
neighbour may let the drive across, and another plan may not need it to.
"""

from __future__ import annotations

import dataclasses
import json
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from flats.geom import drive_ground
from flats.ingest import corner_court, load_rows, plat_road, state_highway, tract_shares
from flats.score import flags as flag_plan
from flats.score.screen import DRIVE_ON_OTHERS_GROUND, Screening, Triage

FLAG = "ACCESS-DRIVE-OTHERS-GROUND"
RULING = "rulings.yaml 2026-12-26-drive-lands-on-a-street-coordinator-call"
#: How the words of a barred stretch begin: what tells it from a highway.
MARK = "somebody else's ground: "


def mark(rows: Sequence[dict[str, Any]], fabric: Path, roads: Path, log: Callable[[str], None] | None = None) -> Counter[str]:
    """Add every row's barred stretches to its lines no drive may open on
    (module docstring), and count the lots by why. A barred private court is no street of
    the corner's lowest-class rule either, where the code's words say so
    (:mod:`flats.ingest.corner_court`): asked after the lines' classes are read."""
    import shapely

    from flats.ingest.quadfit import _layer_id

    counts: Counter[str] = Counter()
    street = f'"{drive_ground.STREET_CLASS}"'
    reached = [r for r in rows if r.get("lot_wkb") and street in (r.get("edges_json") or "")]
    if not reached:
        return counts
    ground = drive_ground.load(fabric, roads, tract_shares.load())
    private = [f'"{k}"' for k in drive_ground.PRIVATE_KINDS]
    homes = plat_road.load(fabric, {str(r["TLID"]) for r in reached if any(k in (r.get("street_kind_json") or "") for k in private)})

    def read(row: dict[str, Any]) -> tuple[list[list[Any]], frozenset[int]]:
        edges, kinds = json.loads(row.get("edges_json") or "[]"), json.loads(row.get("street_kind_json") or "null")
        tlid = str(row["TLID"]).rstrip()
        courts = plat_road.courts(edges, kinds, tlid, ground, homes)
        return drive_ground.barred(
            edges,
            kinds,
            shapely.from_wkb(bytes(row["lot_wkb"])),
            ground.addresses.get(tlid),
            ground,
            tlid in ground.shares,
            courts,
        ), courts

    for row, (got, courts) in zip(reached, load_rows.each(reached, read, label="ground a drive lands on", log=log), strict=True):
        if got:
            row[state_highway.ROW_KEY] = (
                *(row.get(state_highway.ROW_KEY) or ()),
                *((tuple(g[:4]), MARK + drive_ground.WORDS[g[4]]) for g in got),
            )
            counts.update({g[4] for g in got})
            counts["lots"] += 1
            if any(g[4] == drive_ground.COURT for g in got) and corner_court.mark(row, _layer_id(row), courts):
                counts["court no street of the corner rule"] += 1
    return counts


def said(off: Sequence[str]) -> bool:
    """Whether the words of a plan's drives (:func:`flats.ingest.quadfit.
    drive_spot_missed`) say one opens on a barred stretch."""
    return any(MARK in words for words in off)


def hold(s: Any, off: Sequence[str]) -> Any:
    """``s`` held YELLOW for its drive onto somebody else's ground; ``off``
    says, in words, where each drive of its plan opens."""
    flag = flag_plan.Flag(
        FLAG,
        flag_plan.LOT,
        DRIVE_ON_OTHERS_GROUND,
        source=(
            "the drawn plan's drive leaves the lot onto a tax lot that is no street, and the lot has another street "
            f"({RULING}): " + "; ".join(dict.fromkeys(off))
        ),
    )

    def ask(x: Screening) -> Screening:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if DRIVE_ON_OTHERS_GROUND in x.reasons else (*x.reasons, DRIVE_ON_OTHERS_GROUND),
            flags=x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag),
        )

    # drive_held: another drive may be looked for (flats.ingest.drive_elsewhere).
    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed), drive_held=True)


__all__ = ["FLAG", "MARK", "RULING", "hold", "mark", "said"]
