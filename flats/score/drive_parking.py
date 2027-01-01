"""Two car parks for a building stood end-on with its drive down one long side
(FOLLOWUPS 660): what each asks of the lot, where the code lets it stand.

The sizes are the car's, proven on :mod:`flats.fit.drive_court` and held in
``flats/config/drive_courts.json``: a court the car was not searched on is not
offered. A zone's own figure, where larger, must be met by the held court too.
Where each may stand is read place by place in ``flats/config/
drive_parking_places.yaml`` (FOLLOWUPS 665).
The design carries which one is asked (:attr:`flats.designs.model.Parking.
drive_court`); only the screen's last try sets it (:mod:`flats.ingest.
drive_parking`), so no plan that stands today reads anything here.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterator, NamedTuple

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


class Yards(NamedTuple):
    """What the zone keeps clear around the plan, for :func:`worth`."""

    front_ft: float = FRONT_FT
    rear_ft: float = REAR_FT
    #: The building's side yard, and what the paving keeps off the far line.
    side_ft: float = BESIDE_STRIP_FT - 25.0
    kept_ft: float = 0.0
    #: The same where the drive to the street runs down the far line (``end``).
    end_kept_ft: float = 0.0
    #: What the code keeps clear behind the paving.
    back_ft: float = 0.0
    #: Whether the court beside the building is tried here too, so that a lot
    #: wide enough for it is not asked.
    beside: bool = True


def yards(rules: "ZoneResolution") -> Yards:
    """The zone's own yards; Portland's the least of its zones', as every lot
    there was asked them (FOLLOWUPS 660)."""
    from flats.score.paper import behind_wall_ft, side_yard_court_overlap_ft

    if rules.jurisdiction == PORTLAND:
        return Yards()
    side = max(_number(rules, "setback_side_ft"), _number(rules, "setback_side_total_ft") / 2)
    beside = side - side_yard_court_overlap_ft(rules, side)
    return Yards(
        front_ft=_number(rules, "setback_front_ft"),
        rear_ft=(rear := _number(rules, "setback_rear_ft")),
        back_ft=behind_wall_ft(500.0, rear, rules) - 500.0,
        side_ft=side,
        kept_ft=beside + edge_ft(rules, ALONG),
        end_kept_ft=beside + edge_ft(rules, END),
        beside="parking_side_prohibited" in rules.exempted or rules.get("parking_side_prohibited") is False,
    )


def asked(
    design: "Design", rules: "ZoneResolution", frontage_ft: float | None = None, *, corner: bool = False, side_yard: bool = True
) -> "Iterator[tuple[Design, DriveCourt | None]]":
    """``design`` with each car park its place's text lets stand, the best for
    the doors first.

    On a ``corner`` (FOLLOWUPS 664) each is asked for on the flank away from the
    side street, and before them the row beside the building (None), which an
    interior lot was offered long before this try; the side street's yard as the
    code states it in all (:mod:`flats.score.corner_yard`), where ``side_yard``
    says it is known which street that is."""
    if corner:
        parking = design.parking.model_copy(update={"corner_front": True})
        design = design.model_copy(update={"parking": parking, "corner_yard": side_yard})
        yield design, None
    place = places().get(rules.jurisdiction, {})
    for gap_ft, walk in STRIPS:
        if walk and not (rules.zone in place["walk"] if isinstance(place.get("walk"), list) else place.get("walk")):
            continue
        for kind in KINDS:
            parking = design.parking.model_copy(update={"drive_court": kind, "building_gap_ft": gap_ft, "drive_walk": walk})
            one = design.model_copy(update={"parking": parking})
            court = court_for(one, rules, frontage_ft)
            if court is not None:
                yield one, court


def worth(
    court: DriveCourt | None, width_ft: float | None, depth_ft: float | None = None, around: Yards = Yards(),
    frontage_ft: float | None = None, *, side_street_ft: float = 0.0,
) -> bool:
    """Whether a lot this wide and deep on average could turn on ``court``
    (None: a corner's row beside the building).
    ``frontage_ft`` stands in for a width the code gave nobody a reason to
    measure: a lot wider than its street line is still asked with the whole
    strip, and one no wider with the narrower ones too. ``side_street_ft`` is the
    yard a corner keeps along its side street where another lot keeps the side
    yard (FOLLOWUPS 664)."""
    if width_ft is not None and side_street_ft:
        width_ft -= max(0.0, side_street_ft - SIDE_FT)
    if court is None:
        return (width_ft is None or width_ft >= BESIDE_STRIP_FT + ROW_FT - UNDER_FT) and (
            depth_ft is None or depth_ft >= FRONT_FT + LONG_FT + REAR_FT - SHALLOW_FT
        )
    needs = around.front_ft + max(court.long_ft + around.back_ft, court.deep_ft + around.rear_ft)
    if depth_ft is not None and depth_ft < needs - SHALLOW_FT:
        return False
    if width_ft is None:
        if court.gap_ft == STRIPS[0][0] or frontage_ft is None:
            return court.gap_ft == STRIPS[0][0]
        width_ft = frontage_ft
    over = width_ft - around.side_ft - 25.0 - court.across_ft - (around.end_kept_ft if court.kind == END else around.kept_ft)
    most = OVER_FT if court.gap_ft != STRIPS[0][0] else WIDE_FT if around.beside else float("inf")
    return -UNDER_FT <= over <= most


LEDGER = Path(__file__).resolve().parents[1] / "config" / "drive_courts.json"

PORTLAND = "or/multnomah/portland"
#: The places whose parking text has been read for these two car parks.
TEXT = Path(__file__).resolve().parents[1] / "config" / "drive_parking_places.yaml"


@lru_cache(maxsize=1)
def places() -> dict[str, dict[str, Any]]:
    """Layer id to what its text lets stand (:data:`TEXT`)."""
    import yaml

    out: dict[str, dict[str, Any]] = {}
    for name, body in yaml.safe_load(TEXT.read_text("utf-8"))["places"].items():
        if not body.get("kinds") or set(body["kinds"]) - set(KINDS) or "walk" not in body or not body.get("cite"):
            raise ValueError(f"{TEXT.name}: {name}: kinds of {KINDS}, a walk yes or no, and a cite")
        out[str(name)] = body
    return out


def read_for(rules: "ZoneResolution") -> dict[str, Any] | None:
    """The place's answer for this zone, or None where nobody read it or the
    place is switched off."""
    place = places().get(rules.jurisdiction)
    if place is None or "not_asked" in place or ("zones" in place and rules.zone not in place["zones"]):
        return None
    return place


def side_open(rules: "ZoneResolution") -> bool:
    """Whether the place's text was read to let these stand beside the
    building where its own file leaves ``parking_side_prohibited`` unread."""
    place = read_for(rules)
    return place is not None and "side" in place and rules.get("parking_side_prohibited") is None


def edge_ft(rules: "ZoneResolution", kind: str) -> float:
    """How much further off the side line than the side yard lets it the plan
    keeps its far edge: for the planted strip (Beaverton: 6 ft in a 5 ft yard),
    and, where the drive to the street runs down that line (``end``), for the
    most the code keeps a driveway off one (``flats/config/driveway_lot_line.
    yaml``: Oregon City 5 ft, unincorporated Clackamas County 2 ft)."""
    from flats.geom.driveway_lot_line import place_for
    from flats.score.paper import side_yard_court_overlap_ft

    side = max(_number(rules, "setback_side_ft"), _number(rules, "setback_side_total_ft") / 2)
    strip = max(0.0, _number(rules, "parking_lot_line_buffer_ft") - side)
    line = place_for(rules.jurisdiction, rules.zone) if kind == END and not _near(places().get(rules.jurisdiction)) else None
    if line is None:
        return strip
    return max(strip, line.figures_ft[-1] - (side - side_yard_court_overlap_ft(rules, side)))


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


def _near(place: dict[str, Any] | None) -> bool:
    """Whether the ``end`` court's drive runs beside the building there."""
    return bool(place) and place.get("end_drive") == "building"


def counted_ft(court: DriveCourt, place: dict[str, Any]) -> float:
    """How wide ``court`` is under a cap on the width of parking and manoeuvring
    ground: all it paves, the ground to turn on behind the building too, or the
    strip beside the building where the place's cap is on the front alone
    (``cap_on_front``)."""
    left, _, right, _ = court.paving().bounds
    return court.strip_ft if place.get("cap_on_front") else right - left


def court_for(design: "Design", rules: "ZoneResolution", frontage_ft: float | None = None) -> DriveCourt | None:
    """The narrowest held court ``design`` asks for that meets ``rules``, or None."""
    kind = design.parking.drive_court
    place = read_for(rules)
    if kind is None or place is None or kind not in place["kinds"] or _number(rules, "parking_row_end_island_ft"):
        return None
    gap = max(design.parking.building_gap_ft, _number(rules, "parking_building_buffer_ft"), _number(rules, "driveway_walkway_ft"))
    drive = max(_number(rules, "driveway_min_width_two_way_ft"), 9.0)
    parallel = place.get("parallel", {})
    front = 0.0 if "setback_front_ft" in rules.exempted else rules.get("setback_front_ft")
    street = max(_number(rules, "parking_street_setback_ft"), float(place.get("row_from_street_ft", 0.0)))
    if street and not isinstance(front, (int, float)):
        return None  # a distance nobody can compute
    back = max(0.0, street - float(front or 0.0))
    clear = max(back, _number(rules, "parking_drive_clear_ft") - float(front or 0.0))
    cap = _number(rules, "parking_area_max_width_ft") or float("inf")
    share = _number(rules, "parking_area_max_frontage_pct")
    if share:
        if frontage_ft is None:
            return None
        cap = min(cap, share / 100.0 * frontage_ft)

    def owed(name: str, stated: float | None) -> float:
        return _number(rules, name) or float(stated or 0.0)

    meet = []
    for court in held():
        wide = max(court.drive_ft, drive)
        if court.kind != kind or court.gap_ft != gap or court.near != (kind == END and _near(place)) or counted_ft(court, place) > cap:
            continue
        if kind == ALONG:
            aisle = court.strip_ft - court.stall_deep_ft
            length = owed("parking_parallel_stall_length_ft", parallel.get("length_ft"))
            across = owed("parking_parallel_stall_width_ft", parallel.get("width_ft"))
            two_way = owed("parking_parallel_aisle_two_way_ft", parallel.get("aisle_ft"))
            unstated = bool(parallel) and "aisle_ft" not in parallel  # read, and none printed
            meets = (
                court.stall_ft >= length > 0
                and court.stall_deep_ft >= across > 0
                and (aisle >= two_way > 0 or unstated)
                and court.start_ft >= clear
                and wide <= aisle
            )
        else:
            two_way = owed("parking_aisle_two_way_ft", place.get("aisle_ft"))
            unstated = "aisle_ft" not in place and rules.get("parking_aisle_two_way_ft") is None
            meets = (
                court.stall_ft >= max(_number(rules, "parking_stall_width_ft"), float(place.get("stall_width_ft", 0.0))) > 0
                and court.stall_deep_ft >= max(_number(rules, "parking_stall_depth_ft"), float(place.get("stall_depth_ft", 0.0))) > 0
                and (court.turn_ft >= two_way > 0 or unstated)
                and court.long_ft - court.stall_deep_ft >= clear
                and wide <= court.strip_ft
            )
        if meets:
            # A drive as wide as the code asks holds the one searched, and more.
            meet.append(court._replace(drive_ft=wide))
    return min(meet, key=lambda c: (c.across_ft, c.long_ft, c.stall_deep_ft), default=None)


def paved_sqft(court: DriveCourt, front_ft: float, *, stalls: bool = True) -> float:
    """What ``court`` and its drive across a front yard ``front_ft`` deep pave."""
    cells = court.stalls * court.stall_ft * court.stall_deep_ft
    return court.paving().area - (0.0 if stalls else cells) + court.drive_ft * front_ft


__all__ = [
    "ALONG", "END", "KINDS", "STRIPS", "Yards", "asked", "court_for", "edge_ft", "held",
    "paved_sqft", "places", "read_for", "side_open", "worth", "yards",
]
