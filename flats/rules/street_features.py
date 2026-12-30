"""What our building's walls show a street, and the lists of design features
they are counted against (FOLLOWUPS 606; ``flats/config/street_features.yaml``).

Steph 2026-12-30 (rulings.yaml ``2026-12-30-trim-everywhere-grids-by-place``):
4 in trim on every window of every building; grids, sealed in the glass of the
street-facing windows, only where a city requires them.

A place's list wants so many features. :meth:`List.met` counts ours, each once:
a list that is not met holds the end-on building YELLOW
(:mod:`flats.rules.end_door`). One of ours is no fact of the building but of
where it stands (``near_front``): :attr:`List.near_front_ft` is asked of each
plan as it is drawn (:mod:`flats.ingest.end_door`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PATH = Path(__file__).parents[1] / "config" / "street_features.yaml"
RULING = "2026-12-30-trim-everywhere-grids-by-place"

TRIM, GRIDS, OPENINGS, NEAR_FRONT = "trim", "grids", "openings", "near_front"
_BY = {TRIM, GRIDS, OPENINGS, NEAR_FRONT}
_LIST_KEYS = {"layer", "section", "document", "zones", "asks", "says", "wants", "grids", "lacks", "counts"}
_ITEM_KEYS = {"item", "by", "worth", "cite", "says", "within_ft"}


@dataclass(frozen=True, slots=True)
class Item:
    """One feature of a list that our building has."""

    item: str
    by: str
    worth: int
    cite: str
    says: str
    within_ft: float | None = None


@dataclass(frozen=True, slots=True)
class List:
    """One place's list, and what of it is ours."""

    layer: str
    section: str
    document: str
    zones: frozenset[str]
    asks: str
    says: str
    wants: int
    grids: bool
    lacks: str | None
    counts: tuple[Item, ...]

    @property
    def met(self) -> bool:
        """Whether our building has enough of it, standing where it must."""
        return self.lacks is None and sum(i.worth for i in self.counts) >= self.wants

    @property
    def near_front_ft(self) -> float | None:
        """How near the front yard setback the home must stand for the list to be
        met; None where that is not one of the features counted."""
        return next((i.within_ft for i in self.counts if i.by == NEAR_FRONT), None)

    def governs(self, layer: str | None, zone: str | None) -> bool:
        return self.layer == layer and (not self.zones or zone in self.zones)


@dataclass(frozen=True, slots=True)
class Features:
    trim_in: float
    #: Square feet of clear glass left in a window with grids in it.
    grid_glass: Mapping[str, float]
    wall_ft: float
    lists: tuple[List, ...]


def _item(raw: Mapping[str, Any], where: str) -> Item:
    if set(raw) - _ITEM_KEYS or raw.get("by") not in _BY:
        raise ValueError(f"street_features {where}: {dict(raw)}")
    if (raw["by"] == NEAR_FRONT) is not (raw.get("within_ft") is not None):
        raise ValueError(f"street_features {where}: within_ft goes with {NEAR_FRONT}")
    return Item(
        item=str(raw["item"]), by=str(raw["by"]), worth=int(raw["worth"]), cite=str(raw["cite"]), says=str(raw["says"]),
        within_ft=None if raw.get("within_ft") is None else float(raw["within_ft"]),
    )


def _list(raw: Mapping[str, Any]) -> List:
    where = str(raw.get("section"))
    if unknown := set(raw) - _LIST_KEYS:
        raise ValueError(f"street_features {where}: unknown {sorted(unknown)}")
    counts = tuple(_item(i, where) for i in raw["counts"])
    if len({i.by for i in counts}) != len(counts):
        raise ValueError(f"street_features {where}: one thing of ours counted twice")
    if bool(raw.get("grids")) is not any(i.by == GRIDS for i in counts):
        raise ValueError(f"street_features {where}: grids are counted where the building has them, and nowhere else")
    return List(
        layer=str(raw["layer"]), section=where, document=str(raw["document"]),
        zones=frozenset(str(z) for z in raw.get("zones") or ()), asks=str(raw["asks"]), says=str(raw["says"]),
        wants=int(raw["wants"]), grids=bool(raw.get("grids")), lacks=raw.get("lacks"), counts=counts,
    )


@lru_cache(maxsize=4)
def load(path: Path = PATH) -> Features:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    ours = doc["building"]
    return Features(
        trim_in=float(ours["trim"]["width_in"]),
        grid_glass={str(k): float(v) for k, v in ours["grids"]["glass"].items()},
        wall_ft=float(ours["wall_ft"]),
        lists=tuple(_list(raw) for raw in doc["lists"]),
    )


def list_of(layer: str | None, zone: str | None) -> List | None:
    """The list of design features ``zone`` holds our building to; None where none
    was read."""
    return next((one for one in load().lists if one.governs(layer, zone)), None)


def grids(layer: str | None, zone: str | None) -> List | None:
    """The list that puts grids in the building's street windows there; None where
    it has none in them."""
    got = list_of(layer, zone)
    return got if got is not None and got.grids else None


def words(one: List) -> str:
    """What the building is counted for, for a flag."""
    names = {
        TRIM: f"{load().trim_in:g} in trim on every window", GRIDS: "grids in every window that faces a street",
        OPENINGS: "the width of its windows and front door",
        NEAR_FRONT: f"standing within {one.near_front_ft or 0:g} ft of the front yard setback",
    }
    return "; ".join(f"{names[i.by]} ({i.worth}, {i.cite})" for i in one.counts)


__all__ = ["Features", "GRIDS", "Item", "List", "NEAR_FRONT", "OPENINGS", "PATH", "RULING", "TRIM", "grids", "list_of", "load", "words"]
