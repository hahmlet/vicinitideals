"""Portland's rules for two buildings of four on one lot (FOLLOWUPS 561).

The reader of ``flats/config/second_building.yaml``: which lots the
second-building pass may try, and the numbers that change at eight homes. Only
that pass (:mod:`flats.ingest.second_building`) reads it; normal screening does
not, so no colour can rest on it. Anything the file does not hold keeps the lot
at four homes.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "second_building.yaml"

#: The reasons that mean somebody looked and it did not fit, nearest last.
TRIED = ("first_building", "second_building", "both_together")

MULTI_DWELLING = "multi_dwelling"
COMMERCIAL = "commercial"


@dataclass(frozen=True)
class EightHomes:
    """What one zone asks of eight homes on a lot of ``lot_sqft``. Feet, square
    feet and percent; None where the zone's group is not asked it."""

    zone: str
    group: str
    homes: int
    outdoor_sqft: float
    outdoor_square_ft: tuple[float, float]
    common_sqft: float
    common_min_sqft: float
    common_min_side_ft: float
    separation_ft: float
    separation_at_street_ft: float | None
    driveway_min_ft: float
    driveway_busier_ft: float
    driveway_max_ft: float
    entrance_within_ft: float | None
    driveways_apart_ft: float
    max_stalls: int
    aisle_ft: float
    parking_edge_ft: float
    parking_paved_max_pct: float | None
    parking_frontage_max_pct: float
    front_yard_paved_max_pct: float
    side_street_yard_paved_max_pct: float
    street_front_near_pct: float
    walk_ft: float
    walk_branch_ft: float
    walk_detour_ft: float
    walk_detour_pct: float
    bike_rack_ft: tuple[float, float]
    hose_ft: float


@dataclass(frozen=True)
class TruckDrive:
    """When a fire truck may stand on the shared car park's drive."""

    width_ft: float
    dead_end_ft: float
    grade_max_pct: float
    turn_room_ft: float
    parked_ft: float
    stand_back_ft: float


@lru_cache(maxsize=1)
def load(path: Path = CONFIG_PATH) -> Mapping[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def truck_drive() -> TruckDrive:
    return TruckDrive(**{k: float(v["value"]) for k, v in load()["fire_truck_drive"].items()})


def reason_words(code: str) -> str:
    """Why a lot stays at four, in plain words. KeyError on a code not written."""
    return load()["keeps_four"][code]["says"]


def blocked(
    place: str | None, zone: str | None, letters: Iterable[str] | None, districts: Iterable[str] | None
) -> str | None:
    """The reason a lot is not tried for eight homes, or None where it may be.

    ``letters`` are the zoning map's overlay letters on the lot, ``districts``
    its plan districts by ``PLDIST``; None where the map could not be read."""
    cfg = load()
    keeps = cfg["keeps_four"]
    if place != cfg["place"] or not zone:
        return "zone_not_covered"
    if zone in keeps["design_review"]["zones"]:
        return "design_review"
    if zone not in cfg["zones"]:
        return "zone_not_covered"
    if letters is None or districts is None:
        return "map_unread"
    for letter in sorted(set(letters) - set(cfg["overlays_clear"])):
        named = [code for code, k in keeps.items() if letter in k.get("overlays", ())]
        return named[0] if named else "overlay_unread"
    if set(districts) - set(cfg["plan_districts_clear"]):
        return "plan_district_unread"
    return None


def numbers(zone: str, lot_sqft: float) -> EightHomes:
    """The numbers for a lot in ``zone``. KeyError on a zone not read."""
    cfg = load()
    row, homes = cfg["zones"][zone], int(cfg["homes"])
    group = row["group"]

    def n(key: str) -> Any:
        entry = cfg["numbers"][key]
        return entry["value"] if entry.get("zones") in (None, group) else None

    over = lot_sqft > n("outdoor_step_sqft")
    common = n("common_area_pct")
    return EightHomes(
        zone=zone,
        group=group,
        homes=homes,
        outdoor_sqft=homes * row["outdoor_sqft"][over],
        outdoor_square_ft=tuple(n("outdoor_square_ft")),
        common_sqft=lot_sqft * common / 100 if over and common is not None else 0.0,
        common_min_sqft=n("common_area_min_sqft"),
        common_min_side_ft=n("common_area_min_side_ft"),
        separation_ft=n("separation_ft"),
        separation_at_street_ft=n("separation_at_street_ft"),
        driveway_min_ft=n("driveway_min_ft"),
        driveway_busier_ft=n("driveway_busier_ft"),
        driveway_max_ft=n("driveway_max_ft"),
        entrance_within_ft=n("entrance_within_ft"),
        driveways_apart_ft=n("driveways_apart_ft"),
        max_stalls=min(int(homes * n("parking_max_per_home")), n("driveway_max_stalls")),
        aisle_ft=n("aisle_ft"),
        parking_edge_ft=n("parking_edge_ft"),
        parking_paved_max_pct=n("parking_paved_max_pct"),
        parking_frontage_max_pct=n("parking_frontage_max_pct"),
        front_yard_paved_max_pct=n("front_yard_paved_max_pct"),
        side_street_yard_paved_max_pct=n("side_street_yard_paved_max_pct"),
        street_front_near_pct=n("street_front_near_pct"),
        walk_ft=n("walk_ft") if group == MULTI_DWELLING else n("walk_commercial_ft"),
        walk_branch_ft=n("walk_branch_ft"),
        walk_detour_ft=n("walk_detour_ft"),
        walk_detour_pct=n("walk_detour_pct"),
        bike_rack_ft=tuple(n("bike_rack_ft")),
        hose_ft=n("hose_ft"),
    )
