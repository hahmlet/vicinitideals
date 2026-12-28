"""The most homes a lot might ever hold: the "theoretical maximum" beside its price.

Steph, 2026-12-27 (FOLLOWUPS 561): the price over the homes shown to fit is "our
current best estimate"; the lower one, over the most the lot's size could hold, is
"the theoretical maximum". This module works out that second number. It is never
checked against the ground, and never touches a colour, the main price, or the filter.

    size      one building of four for each ``pod_sqft`` of lot, after a road share on
              lots big enough for ``road_from_pods`` buildings.
    zone      held to what the zone lets stand on one lot
              (``flats/config/homes_per_lot.yaml``, cited row by row) and to the
              density limits its rules file already holds.
    division  where the lot is big enough to cut into lots that each take four homes,
              the count over all of them, if that is more.

A zone with no row has not been read: the size count is shown and says so.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import yaml

from flats.rules.fields import SQFT_PER_ACRE
from flats.score.price import PriceSettings, ZoneCap, as_decimal

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "homes_per_lot.yaml"

#: What a theoretical maximum rests on.
UNREAD = "unread"  # lot size only; the zone's limit on one lot was not read
ACRE = "acre"  # lot size and the zone's homes-per-acre limit
FLOOR = "floor"  # lot size and the zone's floor area limit
DIVIDED = "divided"  # only if the land is divided into more lots


@dataclass(frozen=True)
class LotLimit:
    """What one zone lets stand on one lot. Exactly one of the first three is set."""

    homes: int | None = None
    per_acre: Decimal | None = None
    far: Decimal | None = None
    #: ``per_acre`` is reached only with a lot for each home.
    divided: bool = False
    #: Land each new lot of four homes needs, where that was read.
    land_per_lot: Decimal | None = None
    cite: str = ""
    land_cite: str = ""


@dataclass(frozen=True)
class MostHomes:
    homes: int
    basis: str
    #: The rule text behind it; empty where the zone was not read.
    cite: str = ""


@lru_cache(maxsize=1)
def rows() -> dict[str, list[dict[str, Any]]]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}


def lot_limits(ruleset: Any) -> dict[tuple[str, str], LotLimit]:
    """Every (layer, zone) read for this, with the floor-area zones' ratio taken
    from their own rules. A floor-area zone whose rules hold no ratio is left out."""
    out: dict[tuple[str, str], LotLimit] = {}
    for layer_id, entries in rows().items():
        for row in entries:
            for zone in row["zones"]:
                far = None
                if row.get("floor_area"):
                    held = ruleset.resolve(layer_id, zone, lot={"lot_sqft": 15_000.0}).values.get("max_far")
                    far = as_decimal(held.value) if held is not None else None
                    if far is None or far <= 0:
                        continue
                out[(layer_id, zone)] = LotLimit(
                    homes=row.get("homes"),
                    per_acre=as_decimal(row.get("per_acre")),
                    far=far,
                    divided=bool(row.get("divided")),
                    land_per_lot=as_decimal((row.get("land_per_lot") or {}).get(zone)),
                    cite=row["cite"],
                    land_cite=row.get("land_cite", ""),
                )
    return out


def most_homes(
    area_sqft: Any,
    cfg: PriceSettings,
    *,
    limit: LotLimit | None = None,
    cap: ZoneCap | None = None,
    net_area_sqft: Any = None,
) -> MostHomes | None:
    """The theoretical maximum, or ``None`` where it is no more than the homes
    already shown to fit (one building's)."""
    area = as_decimal(area_sqft)
    if area is None or area <= 0:
        return None
    each = cfg.homes_shown  # homes in a building

    def whole(homes: Decimal) -> int:
        """That many homes, in whole buildings."""
        return math.floor(homes / each) * each

    roads = area / cfg.pod_sqft >= cfg.road_from_pods
    usable = area * (1 - cfg.road_share_pct / Decimal(100)) if roads else area
    by_size = math.floor(usable / cfg.pod_sqft) * each
    if cap is not None:
        for held in (cap.density_homes(area, as_decimal(net_area_sqft)), cap.unit_lot_homes(area)):
            if held is not None:
                by_size = min(by_size, whole(held))
    # The rules' own most-homes figure is for one lot; dividing the land gets past it.
    one_lot = by_size if cap is None or cap.max_units is None else min(by_size, whole(cap.max_units))

    if limit is None:
        best = MostHomes(one_lot, UNREAD)
    elif limit.homes is not None:
        best = MostHomes(min(one_lot, limit.homes), DIVIDED, limit.cite)
    elif limit.per_acre is not None:
        homes = min(one_lot, whole(limit.per_acre * area / Decimal(SQFT_PER_ACRE)))
        best = MostHomes(homes, DIVIDED if limit.divided else ACRE, limit.cite)
    else:
        homes = min(one_lot, math.floor((limit.far or Decimal(0)) * area / cfg.pod_floor_sqft) * each)
        best = MostHomes(homes, FLOOR, limit.cite)

    if limit is not None and limit.land_per_lot:
        homes = min(by_size, math.floor(area / limit.land_per_lot) * each)
        if homes > best.homes:
            best = MostHomes(homes, DIVIDED, limit.land_cite)
    return best if best.homes > each else None
