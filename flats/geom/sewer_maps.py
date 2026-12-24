"""The public sewer mains and service areas a snapshot holds, indexed.

:mod:`flats.geom.sewer` reads each lot against them. They are read here, apart
from the screen that module knows, so that what is kept of them
(:mod:`flats.kept`) rests on this code alone.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flats import kept


@dataclass(frozen=True, slots=True)
class Spec:
    """``flats/config/sewer.yaml``, read."""

    reach_ft: float
    reach_quote: str
    #: Another provider's main this close holds a lot back from RED.
    front_ft: float
    #: Mains layer key -> {field: values that drop a feature}.
    mains: Mapping[str, Mapping[str, frozenset[str]]]
    #: Mains layer key -> the place paths its provider serves.
    serves: Mapping[str, tuple[str, ...]]
    areas: tuple[str, ...]
    #: Place path prefix -> what maps it.
    measured: Mapping[str, str]

    @property
    def keys(self) -> tuple[str, ...]:
        return (*self.mains, *self.areas)

    def measures(self, layer_id: str | None) -> bool:
        """Whether a place's sewer is mapped here: the place itself, or a
        county path above it, is in ``measured``."""
        return _under(layer_id, self.measured)

    def own(self, key: str, layer_id: str | None) -> bool:
        """Whether mains layer ``key`` is the place's own provider's."""
        return _under(layer_id, self.serves.get(key, ()))


def _under(layer_id: str | None, places: Iterable[str]) -> bool:
    if not layer_id:
        return False
    return any(layer_id == p or layer_id.startswith(p.rstrip("/") + "/") for p in places)


def parse(doc: Mapping[str, Any]) -> Spec:
    per = float(doc["reach_ft_per_dwelling"])
    dwellings = int(doc["dwellings"])
    if per <= 0 or dwellings <= 0:
        raise ValueError("sewer reach must be positive")
    mains = {
        str(k): {str(f): frozenset(str(v).upper() for v in vals) for f, vals in ((v or {}).get("exclude") or {}).items()}
        for k, v in (doc.get("mains") or {}).items()
    }
    serves = {
        str(k): tuple(str(p) for p in ((v or {}).get("serves") or ())) for k, v in (doc.get("mains") or {}).items()
    }
    areas = tuple(str(k) for k in (doc.get("areas") or {}))
    if not mains:
        raise ValueError("sewer.yaml names no mains")
    if lacking := sorted(k for k, v in serves.items() if not v):
        raise ValueError(f"sewer.yaml: mains that serve no place: {lacking}")
    return Spec(
        reach_ft=per * dwellings,
        reach_quote=str(doc.get("reach_quote") or ""),
        front_ft=float(doc["front_ft"]),
        mains=mains,
        serves=serves,
        areas=areas,
        measured={str(k): str(v) for k, v in (doc.get("measured") or {}).items()},
    )


def _manifest(sources: Path) -> dict[str, Any]:
    path = sources / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _dataset_path(sources: Path, manifest: Mapping[str, Any], key: str) -> Path:
    entry = (manifest.get("datasets") or {}).get(key) or {}
    return sources / str(entry.get("file") or f"{key}.geojson")


def _kept(props: Mapping[str, Any], exclude: Mapping[str, frozenset[str]]) -> bool:
    return not any(str(props.get(f) or "").strip().upper() in vals for f, vals in exclude.items())


@dataclass(frozen=True)
class Maps:
    """Every public main and service polygon a snapshot holds, indexed."""

    #: Mains layer key -> STRtree over its lines (a layer with none is left out).
    mains: Mapping[str, Any]
    areas: Any  # shapely STRtree over polygons, or None
    main_count: int
    area_count: int


def load_maps(sources: Path, spec: Spec) -> Maps:
    """The maps ``spec`` names, off the snapshot at ``sources``."""
    manifest = _manifest(sources)
    return kept.keep(
        "sewer",
        lambda: _read(sources, manifest, spec),
        module=__name__,
        files={
            "manifest": sources / "manifest.json",
            **{k: _dataset_path(sources, manifest, k) for k in spec.keys},
        },
        args=spec,
    )


def _read(sources: Path, manifest: Mapping[str, Any], spec: Spec) -> Maps:
    import shapely
    from shapely.geometry import shape
    from shapely.strtree import STRtree

    from flats.ingest.delta import iter_features

    trees: dict[str, Any] = {}
    count = 0
    for key, exclude in spec.mains.items():
        lines: list[Any] = []
        path = _dataset_path(sources, manifest, key)
        for f in iter_features(path) if path.is_file() else ():
            if f.get("geometry") and _kept(f.get("properties") or {}, exclude):
                g = shape(f["geometry"])
                if not g.is_empty:
                    lines.append(g)
        if lines:
            trees[key] = STRtree(lines)
            count += len(lines)
    polys: list[Any] = []
    for key in spec.areas:
        path = _dataset_path(sources, manifest, key)
        for f in iter_features(path) if path.is_file() else ():
            if f.get("geometry"):
                g = shapely.make_valid(shape(f["geometry"]))
                if not g.is_empty:
                    polys.append(g)
    return Maps(
        mains=trees,
        areas=STRtree(polys) if polys else None,
        main_count=count,
        area_count=len(polys),
    )
