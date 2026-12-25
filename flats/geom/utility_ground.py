"""The ground a public pipe, a power line or a tower keeps a building off
(FOLLOWUPS 514).

A fresh read of 100 GREENs found a transmission tower inside one drawn building
and a public sewer main under another: the screen had never asked. The layers
and distances are ``flats/config/utility_ground.yaml``'s; :func:`with_utility`
writes what lies near each lot on its row, and :class:`Reading` measures a
drawn plan against it. What the screen does about a plan that stands there is
:mod:`flats.ingest.clear_of_utility`'s.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import shapely
import yaml

from flats.geom import sewer
from flats.geom.utility_maps import APPROVAL, KINDS, NOTE, Layer, load_maps, parse
from flats.geom.utility_maps import missing as _missing

CONFIG = Path(__file__).resolve().parents[1] / "config" / "utility_ground.yaml"
#: The row's record: what lies near the lot. Written only where something does.
ROW_KEY = "utility_ground_json"
#: Feet of overlap, square, a building may have with that ground and be clear
#: of it: the drawing's corners are rounded to a tenth of a foot.
TOUCH_SQFT = 1.0
#: The parts of a drawing that are paving.
PAVING = ("court", "lane", "drive")
_PAVED = {"court": "parking court", "lane": "drive", "drive": "drive"}


@lru_cache(maxsize=1)
def load_layers(path: Path = CONFIG) -> tuple[Layer, ...]:
    return parse(yaml.safe_load(path.read_text(encoding="utf-8")), sewer.load_spec().mains)


def missing(sources: Path | None) -> tuple[str, ...]:
    """The layers a snapshot lacks. Without one a building over a pipe would
    pass GREEN unread, so the bridge refuses a snapshot missing any."""
    return _missing(sources, load_layers())


@dataclass(frozen=True)
class Part:
    """One pipe, easement, line or tower near the lot."""

    kind: str
    what: str
    off_ft: float
    paving_off_ft: float | None
    #: As its publisher draws it, cut to the lot's surroundings.
    geom: Any
    #: What a drive or a parking court on its ground does
    #: (:data:`~flats.geom.utility_maps.APPROVAL`, ``NOTE`` or "").
    paving: str = ""

    @cached_property
    def building_off(self) -> Any:
        """The ground no building may stand on."""
        return self.geom.buffer(self.off_ft) if self.off_ft else self.geom

    @cached_property
    def paving_off(self) -> Any:
        if self.paving == APPROVAL:
            return self.building_off
        return None if self.paving_off_ft is None else self.geom.buffer(self.paving_off_ft)

    def words(self, body: Any) -> str:
        """Where it runs by ``body``, a drawn building."""
        ft = self.geom.distance(body)
        if ft >= 0.1:
            return f"{self.what} is {ft:.1f} ft from the drawn building, which keeps {self.off_ft:g} ft off it"
        return f"{self.what} is under the drawn building" if self.kind in ("main", "easement") else (
            f"{self.what} is on or over the drawn building"
        )


@dataclass(frozen=True)
class Reading:
    parts: tuple[Part, ...]

    @cached_property
    def building_off(self) -> Any:
        return shapely.union_all([p.building_off for p in self.parts])

    @cached_property
    def paving_off(self) -> Any:
        off = [p.paving_off for p in self.parts if p.paving_off is not None]
        return shapely.union_all(off) if off else None

    def stands_on(self, plan: Mapping[str, Any] | None) -> tuple[tuple[Part, str], ...]:
        """What the plan as drawn stands on, each with its words; every part
        where no building is drawn (nothing shows it clear)."""
        body = _shape(plan, "building")
        if body is None:
            return tuple((p, f"{p.what} is on the lot and no building is drawn to measure from it") for p in self.parts)
        paved = _paved(plan)
        out = []
        for p in self.parts:
            if p.building_off.intersection(body).area > TOUCH_SQFT:
                out.append((p, p.words(body)))
            elif p.paving_off is not None and (
                on := next((n for n, g in paved if p.paving_off.intersection(g).area > TOUCH_SQFT), None)
            ):
                name = _PAVED[on]
                if p.paving == APPROVAL:
                    # Not the building's ground: its own kind, its own flag.
                    out.append((replace(p, kind=APPROVAL), f"the drawn {name} is on or under {p.what}"))
                else:
                    out.append((p, f"{p.what} stands in the drawn {name}"))
        return tuple(out)

    def over_paving(self, plan: Mapping[str, Any] | None) -> tuple[str, ...]:
        """The lines the plan's paving stands under that only want saying so
        (:data:`~flats.geom.utility_maps.NOTE`), in words."""
        paved = _paved(plan)
        return tuple(dict.fromkeys(
            f"{p.what} is over or within {p.off_ft:g} ft of the drawn {_PAVED[n]}"
            for p in self.parts if p.paving == NOTE
            for n, g in paved if p.building_off.intersection(g).area > TOUCH_SQFT
        ))


def _paved(plan: Mapping[str, Any] | None) -> list[tuple[str, Any]]:
    return [(n, g) for n in PAVING if (g := _shape(plan, n)) is not None]


def _shape(plan: Mapping[str, Any] | None, name: str) -> Any:
    ring = (plan or {}).get(name)
    if not ring or len(ring) < 4:
        return None
    try:
        got = shapely.Polygon(ring)
    except (TypeError, ValueError):  # not one ring: nothing this reads
        return None
    return got if got.is_valid else got.buffer(0)


def with_utility(rows: Iterable[dict[str, Any]], sources: Path | None, log: Any = None) -> dict[str, int]:
    """Write :data:`ROW_KEY` onto every row a part's ground reaches, in place;
    how many lots each kind reaches. Nothing without a snapshot (the bridge
    refuses one missing a layer)."""
    counts = dict.fromkeys(KINDS, 0)
    if sources is None:
        return counts
    from flats.ingest import load_rows

    layers = load_layers()
    maps = load_maps(sources, layers)
    shaped = [r for r in rows if r.get("lot_wkb")]
    if not maps or not shaped:
        return counts
    found = load_rows.each_run(
        shaped,
        lambda run: _near([shapely.from_wkb(bytes(r["lot_wkb"])) for r in run], layers, maps),
        label="pipes and power lines",
        log=log,
    )
    for row, parts in zip(shaped, found, strict=True):
        if parts:
            row[ROW_KEY] = json.dumps(parts, separators=(",", ":"))
            for kind in {p["kind"] for p in parts}:
                counts[kind] += 1
    return counts


def _near(lots: list[Any], layers: tuple[Layer, ...], maps: Mapping[str, Any]) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = [[] for _ in lots]
    for layer in layers:
        held = maps.get(layer.key)
        if held is None:
            continue
        at, which = held.tree.query(lots, predicate="dwithin", distance=layer.reach_ft)
        for i, j in sorted(zip(at.tolist(), which.tolist())):
            geom = held.tree.geometries[j]
            reach = max(held.off_ft[j], layer.paving_off_ft or 0.0)
            if geom.buffer(max(reach, 1e-6)).intersection(lots[i]).area < 0.01:
                continue
            # A little past its reach, so the cut end keeps the ground square.
            part = geom.intersection(lots[i].buffer(reach + 5.0))
            name = f" (city record {held.names[j]})" if held.names[j] else ""
            out[i].append({
                "kind": layer.kind, "what": f"{layer.what}{name}", "off": held.off_ft[j],
                **({} if layer.paving_off_ft is None else {"paving_off": layer.paving_off_ft}),
                **({"paving": layer.paving} if layer.paving else {}),
                "wkb": shapely.to_wkb(part, hex=True),
            })
    return out


def reading_of(row: Mapping[str, Any]) -> Reading | None:
    raw = row.get(ROW_KEY)
    if not isinstance(raw, str) or not raw:
        return None
    return Reading(tuple(
        Part(p["kind"], p["what"], float(p["off"]), p.get("paving_off"), shapely.from_wkb(p["wkb"]), p.get("paving", ""))
        for p in json.loads(raw)
    ))


__all__ = ["PAVING", "ROW_KEY", "Part", "Reading", "load_layers", "missing", "reading_of", "with_utility"]
