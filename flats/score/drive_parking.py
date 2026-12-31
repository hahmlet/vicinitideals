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
from typing import TYPE_CHECKING

from flats.fit.drive_court import ALONG, END, DriveCourt

if TYPE_CHECKING:
    from flats.designs.model import Design
    from flats.rules.resolver import ZoneResolution

KINDS = (END, ALONG)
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


__all__ = ["ALONG", "END", "KINDS", "PLACES", "court_for", "held", "paved_sqft"]
