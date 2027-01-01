"""Two car parks for a building stood end-on with its drive down one long side
(FOLLOWUPS 660): what each asks of the lot, where the code lets it stand.

The sizes are the car's, proven on :mod:`flats.fit.drive_court` and held in
``flats/config/drive_courts.json``: a court the car was not searched on is not
offered. A zone's own figure, where larger, must be met by the held court too.
The design carries which one is asked (:attr:`flats.designs.model.Parking.
drive_court`); only the screen's last try sets it (:mod:`flats.ingest.
drive_parking`), so no plan that stands today reads anything here.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Iterator

from flats.fit.drive_court import ALONG, END, DriveCourt

if TYPE_CHECKING:
    from flats.designs.model import Design
    from flats.rules.resolver import ZoneResolution

KINDS = (END, ALONG)

#: Each try in turn: the clear strip kept along the drive-side wall, and whether
#: the doors on it share one raised walk as wide as the strip. The design's own
#: 5 ft first; half a foot less where the lot is that much too narrow (Steph
#: 2026-12-14: an inch is not a failure; the steps are read against the strip
#: that is left); then 3 ft with the walk (rulings.yaml
#: ``2026-12-31-parking-along-the-drive``). The paving is the same in all.
STRIPS: tuple[tuple[float, bool], ...] = ((5.0, False), (4.5, False), (3.0, True))
#: The building's end and the 5 ft yard past it: the paving runs to the far line.
BESIDE_STRIP_FT = 5.0 + 25.0
#: How much narrower than the plan a lot's average width may be and be tried,
#: and how much wider than the plan with the whole strip one is before a
#: narrower strip is no help.
UNDER_FT = 1.5
OVER_FT = 4.0
#: And how much wider than the plan a lot of any strip may be: one wider still
#: holds the court beside the building (75 ft), and was RED for its depth.
WIDE_FT = 15.0
#: The least front yard, and the least yard behind the building, of the zones
#: read; and how much less deep than the plan with them a lot's average depth
#: may be and be tried.
FRONT_FT = 10.0
REAR_FT = 5.0
SHALLOW_FT = 4.0
#: The side yard of :data:`BESIDE_STRIP_FT`; the least the row beside the
#: building takes past the building (5 ft off the wall, a 20 ft aisle, an 18 ft
#: stall); and the building's length.
SIDE_FT = 5.0
ROW_FT = 43.0
LONG_FT = 80.0


def asked(design: "Design", *, corner: bool = False, side_yard: bool = True) -> "Iterator[tuple[Design, DriveCourt | None]]":
    """``design`` with each held court in turn, the best for the doors first.

    On a ``corner`` (FOLLOWUPS 664) each is asked for on the flank away from the
    side street, and before them the row beside the building (None), which an
    interior lot was offered long before this try; the side street's yard as the
    code states it in all (:mod:`flats.score.corner_yard`), where ``side_yard``
    says it is known which street that is."""
    if corner:
        parking = design.parking.model_copy(update={"corner_front": True})
        design = design.model_copy(update={"parking": parking, "corner_yard": side_yard})
        yield design, None
    for gap_ft, walk in STRIPS:
        for court in (c for kind in KINDS for c in held() if c.kind == kind and c.gap_ft == gap_ft):
            parking = design.parking.model_copy(
                update={"drive_court": court.kind, "building_gap_ft": gap_ft, "drive_walk": walk}
            )
            yield design.model_copy(update={"parking": parking}), court


def worth(
    court: DriveCourt | None, width_ft: float | None, depth_ft: float | None = None, *, side_street_ft: float = 0.0
) -> bool:
    """Whether a lot this wide and deep on average could turn on ``court``
    (None: the row beside the building), ``side_street_ft`` the yard a corner
    keeps along its side street where another lot keeps the side yard."""
    if width_ft is not None and side_street_ft:
        width_ft -= max(0.0, side_street_ft - SIDE_FT)
    if court is None:
        return (width_ft is None or width_ft >= BESIDE_STRIP_FT + ROW_FT - UNDER_FT) and (
            depth_ft is None or depth_ft >= FRONT_FT + LONG_FT + REAR_FT - SHALLOW_FT
        )
    needs = FRONT_FT + max(court.long_ft, court.deep_ft + REAR_FT)
    if depth_ft is not None and depth_ft < needs - SHALLOW_FT:
        return False
    if width_ft is None:
        return court.gap_ft == STRIPS[0][0]
    over = width_ft - BESIDE_STRIP_FT - court.across_ft
    return -UNDER_FT <= over <= (WIDE_FT if court.gap_ft == STRIPS[0][0] else OVER_FT)


LEDGER = Path(__file__).resolve().parents[1] / "config" / "drive_courts.json"

#: The places whose parking text has been read for these two car parks. Portland:
#: spaces and the drive to them stand "entirely behind the front ... building
#: line" (33.266.120.C.1.a), the drive is no more than 40 percent of the front
#: yard (C.1.b), a space is at least 9 by 18 ft (D.1); no line keeps either out
#: of the side or rear yard.
PLACES = frozenset({"or/multnomah/portland"})


@lru_cache(maxsize=1)
def held() -> tuple[DriveCourt, ...]:
    """The courts every stall of which a car was found to use."""
    if not LEDGER.exists():
        return ()
    rows = json.loads(LEDGER.read_text(encoding="utf-8"))["courts"]
    return tuple(DriveCourt(**row["court"]) for row in rows if all(row["usable"]))


def _number(rules: "ZoneResolution", name: str) -> float:
    value = rules.get(name)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def court_for(design: "Design", rules: "ZoneResolution") -> DriveCourt | None:
    """The held court ``design`` asks for that meets ``rules``, or None."""
    kind = design.parking.drive_court
    if kind is None or rules.jurisdiction not in PLACES:
        return None
    gap = max(design.parking.building_gap_ft, _number(rules, "parking_building_buffer_ft"), _number(rules, "driveway_walkway_ft"))
    drive = max(_number(rules, "driveway_min_width_two_way_ft"), 9.0)
    for court in held():
        if court.kind != kind or court.gap_ft != gap or court.drive_ft < drive:
            continue
        if kind == ALONG:
            meets = (
                court.stall_ft >= _number(rules, "parking_parallel_stall_length_ft") > 0
                and court.stall_deep_ft >= _number(rules, "parking_parallel_stall_width_ft") > 0
                and court.strip_ft - court.stall_deep_ft >= _number(rules, "parking_parallel_aisle_two_way_ft") > 0
            )
        else:
            meets = (
                court.stall_ft >= _number(rules, "parking_stall_width_ft") > 0
                and court.stall_deep_ft >= _number(rules, "parking_stall_depth_ft") > 0
                and court.turn_ft >= _number(rules, "parking_aisle_two_way_ft") > 0
            )
        if meets:
            return court
    return None


def paved_sqft(court: DriveCourt, front_ft: float, *, stalls: bool = True) -> float:
    """What ``court`` and its drive across a front yard ``front_ft`` deep pave."""
    cells = court.stalls * court.stall_ft * court.stall_deep_ft
    return court.paving().area - (0.0 if stalls else cells) + court.drive_ft * front_ft


__all__ = ["ALONG", "END", "KINDS", "PLACES", "STRIPS", "asked", "court_for", "held", "paved_sqft", "worth"]
