"""The pipes, easements, transmission lines and towers a snapshot holds, indexed.

:mod:`flats.geom.utility_ground` takes the ground they need off each lot. They
are read here, apart from the screen that module knows, so that what is kept of
them (:mod:`flats.kept`) rests on this code alone.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flats import kept
from flats.geom.sewer_maps import _dataset_path, _kept, _manifest

KINDS = ("main", "easement", "power", "tower")
#: What a drive or a parking court over the ground does: it needs the owner's
#: approval, or the plan says it is there.
APPROVAL, NOTE = "approval", "note"


@dataclass(frozen=True, slots=True)
class Layer:
    """One layer of ``flats/config/utility_ground.yaml``."""

    key: str
    kind: str
    #: What stands there, in words.
    what: str
    #: How far the building keeps from it, feet.
    off_ft: float
    #: How far paving does; None where paving may stand on it.
    paving_off_ft: float | None = None
    #: :data:`APPROVAL`, :data:`NOTE` or "": what paving over it does.
    paving: str = ""
    #: {field: values that drop a feature}.
    exclude: Mapping[str, frozenset[str]] | None = None
    #: (field, more than, feet): a bigger pipe's own distance.
    wider: tuple[str, float, float] | None = None
    #: The attribute that names a feature in the publisher's records.
    name_field: str | None = None

    @property
    def reach_ft(self) -> float:
        return max(self.off_ft, self.paving_off_ft or 0.0, self.wider[2] if self.wider else 0.0)


def parse(doc: Mapping[str, Any], sewer_drops: Mapping[str, Mapping[str, frozenset[str]]]) -> tuple[Layer, ...]:
    """The layers of the config. ``sewer_drops`` is what ``sewer.yaml`` drops
    from its mains: one list, used by both."""
    out = []
    for key, v in (doc.get("layers") or {}).items():
        if v["kind"] not in KINDS:
            raise ValueError(f"utility_ground.yaml {key}: kind {v['kind']!r} is none of {KINDS}")
        if float(v["off_ft"]) < 0 or not str(v.get("basis") or "").strip():
            raise ValueError(f"utility_ground.yaml {key}: a distance, and what it rests on, are both needed")
        if v.get("paving", "") not in ("", APPROVAL, NOTE):
            raise ValueError(f"utility_ground.yaml {key}: paving {v['paving']!r} is neither {APPROVAL} nor {NOTE}")
        drops = {str(f): frozenset(str(x).upper() for x in vals) for f, vals in (v.get("exclude") or {}).items()}
        wider = v.get("wider")
        out.append(Layer(
            key=str(key), kind=str(v["kind"]), what=str(v["what"]), off_ft=float(v["off_ft"]),
            paving_off_ft=None if v.get("paving_off_ft") is None else float(v["paving_off_ft"]),
            paving=str(v.get("paving") or ""),
            exclude={**(sewer_drops.get(str(key)) or {}), **drops},
            wider=(str(wider["field"]), float(wider["over"]), float(wider["off_ft"])) if wider else None,
            name_field=v.get("name_field"),
        ))
    if not out:
        raise ValueError("utility_ground.yaml names no layer")
    return tuple(out)


@dataclass(frozen=True)
class Drawn:
    """One layer's features: the index, and by its positions each one's
    distance and name."""

    tree: Any
    off_ft: tuple[float, ...]
    names: tuple[str, ...]


def missing(sources: Path | None, layers: tuple[Layer, ...]) -> tuple[str, ...]:
    """The layers a snapshot lacks; every one where there is no snapshot."""
    if sources is None:
        return tuple(layer.key for layer in layers)
    manifest = _manifest(sources)
    return tuple(layer.key for layer in layers if not _dataset_path(sources, manifest, layer.key).is_file())


def load_maps(sources: Path, layers: tuple[Layer, ...]) -> dict[str, Drawn]:
    """What ``layers`` name, off the snapshot at ``sources``."""
    manifest = _manifest(sources)
    return kept.keep(
        "utility-ground",
        lambda: _read(sources, manifest, layers),
        module=__name__,
        files={
            "manifest": sources / "manifest.json",
            **{layer.key: _dataset_path(sources, manifest, layer.key) for layer in layers},
        },
        args=layers,
    )


def _off(layer: Layer, props: Mapping[str, Any]) -> float:
    if layer.wider is None:
        return layer.off_ft
    field, over, ft = layer.wider
    try:
        return ft if float(props.get(field) or 0.0) > over else layer.off_ft
    except (TypeError, ValueError):
        return ft  # A size nobody can read: the wider distance.


def _read(sources: Path, manifest: Mapping[str, Any], layers: tuple[Layer, ...]) -> dict[str, Drawn]:
    import shapely
    from shapely.geometry import shape
    from shapely.strtree import STRtree

    from flats.ingest.delta import iter_features

    out: dict[str, Drawn] = {}
    for layer in layers:
        shapes: list[Any] = []
        offs: list[float] = []
        names: list[str] = []
        path = _dataset_path(sources, manifest, layer.key)
        for f in iter_features(path) if path.is_file() else ():
            props = f.get("properties") or {}
            if not f.get("geometry") or not _kept(props, layer.exclude or {}):
                continue
            geom = shape(f["geometry"])
            if geom.geom_type in ("Polygon", "MultiPolygon"):
                geom = shapely.make_valid(geom)
            # A whole network can be one feature (PGE's lines are).
            for part in shapely.get_parts(geom):
                if not part.is_empty:
                    shapes.append(part)
                    offs.append(_off(layer, props))
                    names.append(str(props.get(layer.name_field) or "") if layer.name_field else "")
        if shapes:
            out[layer.key] = Drawn(STRtree(shapes), tuple(offs), tuple(names))
    return out


__all__ = ["KINDS", "Drawn", "Layer", "load_maps", "missing", "parse"]
