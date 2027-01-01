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

from flats.geom import sewer, wire_readings
from flats.geom.pole_lines import lot_lines_beside
from flats.geom.utility_maps import (
    APPROVAL,
    HOLD,
    KINDS,
    NOTE,
    PAPER,
    RECORDED,
    WIRE,
    Layer,
    load_maps,
    parse,
    query_ft,
)
from flats.geom.utility_maps import missing as _missing

CONFIG = Path(__file__).resolve().parents[1] / "config" / "utility_ground.yaml"
#: The row's record: what lies near the lot. Written only where something does.
ROW_KEY = "utility_ground_json"
#: Feet of overlap, square, a building may have with that ground and be clear
#: of it: the drawing's corners are rounded to a tenth of a foot.
TOUCH_SQFT = 1.0
#: A recorded easement's overlap with the lot narrower than this, feet, is two
#: maps drawn apart: the city's line and the county's are up to a foot off.
SLIVER_FT = 1.0
#: A plan whose building's middle is this near the one a reader looked at is
#: that plan; one that has moved is held to the map again.
SAME_SPOT_FT = 1.0
#: Of the lot, the share past which an upkeep paper
#: (:attr:`flats.geom.utility_maps.Term.paper`) is about the whole site.
WHOLE_SITE = 0.75
#: The parts of a drawing that are paving.
PAVING = ("court", "lane", "drive")
_PAVED = {"court": "parking court", "lane": "drive", "drive": "drive"}


#: The row's second record (FOLLOWUPS 533): the pipe maps, of
#: :data:`PIPE_MAPS`, that measured nothing by the lot -- none serves its place,
#: or the lot lies past the edge of the one that does. Written only where one
#: is missing; a row without it raises nothing.
UNMAPPED_KEY = "pipe_maps_missing"
PIPE_MAPS = ("water", "storm", "sewer")
PIPELINE = CONFIG.parent / "pipeline.yaml"


@lru_cache(maxsize=1)
def load_layers(path: Path = CONFIG) -> tuple[Layer, ...]:
    return parse(yaml.safe_load(path.read_text(encoding="utf-8")), sewer.load_spec().mains)


@dataclass(frozen=True)
class PipeMaps:
    """``pipe_maps`` in the config: which layers map each kind of pipe, which
    places each layer serves, and how near a lot its place's map must come."""

    #: Kind of pipe -> its layers.
    layers: Mapping[str, tuple[str, ...]]
    #: Layer -> the place paths it serves (pipeline.yaml ``serves:``).
    serves: Mapping[str, tuple[str, ...]]
    near_ft: float
    #: The kinds every built street has, so none near a lot means the map ends
    #: short of it. Of the rest, none near only says no such pipe is there.
    edge: frozenset[str] = frozenset({"water"})

    def missing(self, layer_id: str | None, near: Mapping[str, bool]) -> tuple[str, ...]:
        """The kinds of pipe no layer maps by a lot of place ``layer_id``:
        none serves the place, or, for the kinds in ``edge``, none that does
        came within ``near_ft`` (``near``: layer -> whether it did)."""
        return tuple(
            kind for kind, keys in self.layers.items()
            if not any(
                _under(layer_id, self.serves.get(k, ())) and (kind not in self.edge or near.get(k, False)) for k in keys
            )
        )


def _under(layer_id: str | None, places: Iterable[str]) -> bool:
    return bool(layer_id) and any(layer_id == p or layer_id.startswith(p.rstrip("/") + "/") for p in places)


def parse_pipe_maps(doc: Mapping[str, Any], pipeline: Mapping[str, Any], layers: tuple[Layer, ...]) -> PipeMaps:
    raw = doc.get("pipe_maps") or {}
    known = {layer.key for layer in layers}
    got = {k: tuple(str(x) for x in (raw.get(k) or ())) for k in PIPE_MAPS}
    if lacking := sorted(k for k, v in got.items() if not v):
        raise ValueError(f"utility_ground.yaml pipe_maps: no layer named for {lacking}")
    if stray := sorted({x for v in got.values() for x in v} - known):
        raise ValueError(f"utility_ground.yaml pipe_maps: layers not under layers: {stray}")
    near = float(raw.get("near_ft") or 0)
    if near <= 0:
        raise ValueError("utility_ground.yaml pipe_maps: near_ft must be a positive distance")
    datasets = pipeline.get("datasets") or {}
    serves = {
        k: tuple(str(p) for p in ((datasets.get(k) or {}).get("serves") or ())) for v in got.values() for k in v
    }
    edge = frozenset(str(x) for x in (raw.get("edge") or ()))
    if stray := sorted(edge - set(PIPE_MAPS)):
        raise ValueError(f"utility_ground.yaml pipe_maps: edge names no such map: {stray}")
    return PipeMaps(got, serves, near, edge)


@lru_cache(maxsize=1)
def load_pipe_maps(path: Path = CONFIG, pipeline: Path = PIPELINE) -> PipeMaps:
    return parse_pipe_maps(
        yaml.safe_load(path.read_text(encoding="utf-8")),
        yaml.safe_load(pipeline.read_text(encoding="utf-8")),
        load_layers(path),
    )


def unmapped_of(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The pipe maps that measured nothing by the lot (:data:`UNMAPPED_KEY`);
    empty on a row without the fact."""
    raw = row.get(UNMAPPED_KEY)
    if not isinstance(raw, str) or not raw:
        return ()
    return tuple(k for k in PIPE_MAPS if k in raw.split(","))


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
    #: (:data:`~flats.geom.utility_maps.APPROVAL`, ``HOLD``, ``NOTE`` or "").
    paving: str = ""
    #: The middle of the drawn building a named reader found no wire by, though
    #: the map draws one (:mod:`flats.geom.wire_readings`); None: nobody did.
    read_at: tuple[float, float] | None = None
    #: How far off it a building that has to move is stood, feet, where that is
    #: more than ``off_ft``.
    clear_ft: float | None = None

    def read_clear(self, body: Any) -> bool:
        """Whether ``body`` stands where that reader looked."""
        return self.read_at is not None and body.centroid.distance(shapely.Point(self.read_at)) <= SAME_SPOT_FT

    @cached_property
    def building_off(self) -> Any:
        """The ground no building may stand on."""
        if self.kind == PAPER:
            return shapely.Polygon()
        return self.geom.buffer(self.off_ft) if self.off_ft else self.geom

    @cached_property
    def closed(self) -> Any:
        """The ground a building that has to move is kept out of."""
        return self.building_off if self.clear_ft is None else self.geom.buffer(self.clear_ft)

    @cached_property
    def paving_off(self) -> Any:
        if self.paving in (APPROVAL, HOLD):
            return self.building_off
        return None if self.paving_off_ft is None else self.geom.buffer(self.paving_off_ft)

    def words(self, body: Any) -> str:
        """Where it runs by ``body``, a drawn building."""
        ft = self.geom.distance(body)
        if ft >= 0.1:
            return f"{self.what} is {ft:.1f} ft from the drawn building, which keeps {round(self.off_ft, 2):g} ft off it"
        return f"{self.what} is under the drawn building" if self.kind in ("main", "easement", RECORDED) else (
            f"{self.what} is on or over the drawn building"
        )


@dataclass(frozen=True)
class Reading:
    parts: tuple[Part, ...]

    @cached_property
    def building_off(self) -> Any:
        """What is closed to a building that has to move."""
        return shapely.union_all([p.closed for p in self.parts])

    @cached_property
    def no_wall(self) -> tuple[tuple[str, Any], ...]:
        """What no low retaining wall is dug or stands on (FOLLOWUPS 528), each
        with its ground: a pipe, a sewer easement, a tower, and a line whose
        owner approves what stands under it. Another line's wires pass over a
        wall as over parking."""
        return tuple(
            (p.what, p.building_off) for p in self.parts
            if p.kind not in (PAPER, WIRE) and (p.kind != "power" or p.paving == APPROVAL)
        )

    @cached_property
    def paving_off(self) -> Any:
        off = [p.paving_off for p in self.parts if p.paving_off is not None]
        return shapely.union_all(off) if off else None

    def stands_on(self, plan: Mapping[str, Any] | None) -> tuple[tuple[Part, str], ...]:
        """What the plan as drawn stands on, each with its words; every part
        where no building is drawn (nothing shows it clear)."""
        body = _shape(plan, "building")
        if body is None:
            return tuple(
                (p, f"{p.what} is on the lot and no building is drawn to measure from it")
                for p in self.parts if p.kind != PAPER
            )
        paved = _paved(plan)
        out = []
        for p in self.parts:
            if p.read_clear(body):
                continue
            if p.building_off.intersection(body).area > TOUCH_SQFT:
                out.append((p, p.words(body)))
            elif p.paving_off is not None and (
                on := next((n for n, g in paved if p.paving_off.intersection(g).area > TOUCH_SQFT), None)
            ):
                name = _PAVED[on]
                if p.paving == APPROVAL:
                    # Not the building's ground: its own kind, its own flag.
                    out.append((replace(p, kind=APPROVAL), f"the drawn {name} is on or under {p.what}"))
                elif p.paving == HOLD:
                    out.append((replace(p, kind=HOLD), f"the drawn {name} is on {p.what}"))
                else:
                    out.append((p, f"{p.what} stands in the drawn {name}"))
        return tuple(out)

    def over_paving(self, plan: Mapping[str, Any] | None) -> tuple[str, ...]:
        """The lines the plan's paving stands under that only want saying so
        (:data:`~flats.geom.utility_maps.NOTE`), in words."""
        paved = _paved(plan)
        return tuple(dict.fromkeys(
            f"{p.what} is over or within {round(p.off_ft, 2):g} ft of the drawn {_PAVED[n]}"
            for p in self.parts if p.paving == NOTE and p.kind not in (RECORDED, PAPER)
            for n, g in paved if p.building_off.intersection(g).area > TOUCH_SQFT
        ))

    def over_recorded(self, plan: Mapping[str, Any] | None) -> tuple[str, ...]:
        """The recorded easements the plan's paving crosses and may (FOLLOWUPS
        646), and the upkeep papers that cover the lot whole, in words."""
        paved = _paved(plan)
        return tuple(dict.fromkeys(
            [f"the whole lot is in {p.what}" for p in self.parts if p.kind == PAPER]
            + [
                f"the drawn {_PAVED[n]} crosses {p.what}" for p in self.parts if p.kind == RECORDED
                for n, g in paved if p.building_off.intersection(g).area > TOUCH_SQFT
            ]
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


def with_utility(
    rows: Iterable[dict[str, Any]], sources: Path | None, log: Any = None, layer_id_of: Any = None
) -> dict[str, int]:
    """Write :data:`ROW_KEY` onto every row a part's ground reaches, in place;
    how many lots each kind reaches. With ``layer_id_of`` (row -> place path),
    :data:`UNMAPPED_KEY` too where a pipe map measured nothing by the lot,
    counted under ``unmapped``. Nothing without a snapshot (the bridge refuses
    one missing a layer)."""
    counts = dict.fromkeys(KINDS, 0)
    if sources is None:
        return counts
    if layer_id_of is not None:
        counts["unmapped"] = 0
    from flats.ingest import load_rows

    layers = load_layers()
    maps = load_maps(sources, layers)
    shaped = [r for r in rows if r.get("lot_wkb")]
    if not shaped:
        return counts
    pipes = load_pipe_maps() if layer_id_of is not None else None
    found = load_rows.each_run(
        shaped,
        lambda run: _near(
            [shapely.from_wkb(bytes(r["lot_wkb"])) for r in run], layers, maps, pipes,
            [layer_id_of(r) for r in run] if pipes is not None else None,
            [json.loads(r.get("edges_json") or "[]") for r in run],
        ),
        label="pipes and power lines",
        log=log,
    )
    readings = wire_readings.load()
    for row, (parts, unmapped) in zip(shaped, found, strict=True):
        if parts:
            if (seen := readings.get(str(row.get("TLID") or "").rstrip())) is not None:
                parts = [{**p, "read_at": list(seen)} if p["kind"] == WIRE else p for p in parts]
            row[ROW_KEY] = json.dumps(parts, separators=(",", ":"))
            for kind in {RECORDED if p["kind"] == PAPER else p["kind"] for p in parts}:
                counts[kind] += 1
        if unmapped:
            row[UNMAPPED_KEY] = ",".join(unmapped)
            counts["unmapped"] += 1
    return counts


def _near(
    lots: list[Any], layers: tuple[Layer, ...], maps: Mapping[str, Any],
    pipes: PipeMaps | None = None, layer_ids: list[str | None] | None = None,
    edges: list[Any] | None = None,
) -> list[tuple[list[dict[str, Any]], tuple[str, ...]]]:
    parts = _parts(lots, layers, maps, edges)
    if pipes is None or layer_ids is None:
        return [(p, ()) for p in parts]
    near: list[dict[str, bool]] = [{} for _ in lots]
    for key in {k for keys in pipes.layers.values() for k in keys}:
        held = maps.get(key)
        if held is None:
            continue
        at, _ = held.tree.query(lots, predicate="dwithin", distance=pipes.near_ft)
        for i in set(at.tolist()):
            near[i][key] = True
    return [(p, pipes.missing(layer_ids[i], near[i])) for i, p in enumerate(parts)]


def _parts(
    lots: list[Any], layers: tuple[Layer, ...], maps: Mapping[str, Any], edges: list[Any] | None = None
) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = [[] for _ in lots]
    for layer in layers:
        held = maps.get(layer.key)
        if held is None:
            continue
        # Out to the biggest pipe read, not only the config's figure.
        at, which = held.tree.query(lots, predicate="dwithin", distance=query_ft(layer, held))
        for i, j in sorted(zip(at.tolist(), which.tolist())):
            geom = held.tree.geometries[j]
            reach = max(held.off_ft[j], layer.paving_off_ft or 0.0, layer.clear_ft or 0.0)
            if geom.buffer(max(reach, 1e-6)).intersection(lots[i]).area < 0.01:
                continue
            kind, paving, record = layer.kind, layer.paving, "city record "
            if layer.kind == RECORDED:
                on = geom.intersection(lots[i])
                if on.buffer(-SLIVER_FT / 2.0).is_empty:
                    continue
                paving, record = held.paving[j], ""
                if held.paper[j] and on.area >= WHOLE_SITE * lots[i].area:
                    kind = PAPER
            # A little past its reach, so the cut end keeps the ground square.
            part = geom.intersection(lots[i].buffer(reach + 5.0))
            name = f" ({record}{held.names[j]})" if held.names[j] else ""
            out[i].append({
                "kind": kind, "what": f"{layer.what}{name}", "off": held.off_ft[j],
                **({} if layer.paving_off_ft is None else {"paving_off": layer.paving_off_ft}),
                **({"paving": paving} if paving else {}),
                **({} if layer.clear_ft is None else {"clear": layer.clear_ft}),
                "wkb": shapely.to_wkb(part, hex=True),
            })
        if layer.lot_line_ft is not None and edges is not None:
            for i, own in enumerate(_on_lot_lines(layer, held, lots, edges)):
                out[i] += own
    return out


def _on_lot_lines(layer: Layer, held: Any, lots: list[Any], edges: list[Any]) -> list[list[dict[str, Any]]]:
    """Each lot's side, rear and alley lines a wire of ``layer`` follows, the wire taken
    to stand on them: back-yard poles do, and the map draws them up to 35 ft off."""
    assert layer.lot_line_ft is not None
    near: list[list[Any]] = [[] for _ in lots]
    for i, j in zip(*(x.tolist() for x in held.tree.query(lots, predicate="dwithin", distance=layer.lot_line_ft))):
        near[i].append(held.tree.geometries[j])
    return [
        [
            {
                "kind": layer.kind, "what": f"{layer.what}, taken to stand on the lot line it follows,", "off": layer.off_ft,
                **({} if layer.clear_ft is None else {"clear": layer.clear_ft}), "wkb": shapely.to_wkb(side, hex=True),
            }
            for side in (lot_lines_beside(own, lines, layer.lot_line_ft) if lines else ())
        ]
        for own, lines in zip(edges, near, strict=True)
    ]


def reading_of(row: Mapping[str, Any]) -> Reading | None:
    raw = row.get(ROW_KEY)
    if not isinstance(raw, str) or not raw:
        return None
    return Reading(tuple(
        Part(
            p["kind"], p["what"], float(p["off"]), p.get("paving_off"), shapely.from_wkb(p["wkb"]), p.get("paving", ""),
            None if p.get("read_at") is None else (float(p["read_at"][0]), float(p["read_at"][1])),
            p.get("clear"),
        )
        for p in json.loads(raw)
    ))


__all__ = [
    "PAVING", "PIPE_MAPS", "ROW_KEY", "UNMAPPED_KEY", "Part", "PipeMaps", "Reading", "load_layers", "load_pipe_maps",
    "missing", "parse_pipe_maps", "reading_of", "unmapped_of", "with_utility",
]
