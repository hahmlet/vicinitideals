"""The pipes, easements, transmission lines and towers a snapshot holds, indexed.

:mod:`flats.geom.utility_ground` takes the ground they need off each lot. They
are read here, apart from the screen that module knows, so that what is kept of
them (:mod:`flats.kept`) rests on this code alone.
"""

from __future__ import annotations

import math
import re
import textwrap
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flats import kept
from flats.geom.pole_lines import pole_to_pole
from flats.geom.sewer_maps import _dataset_path, _kept, _manifest

#: An easement a city draws from its recorded papers (FOLLOWUPS 646).
RECORDED = "recorded"
#: An overhead main line, as drawn and laid pole to pole (FOLLOWUPS 637).
WIRE = "wire"
KINDS = ("main", "easement", "power", "tower", RECORDED, WIRE)
#: A recorded paper that covers a whole site and names no strip of it: no
#: ground of its own, a note (:attr:`Term.paper`).
PAPER = "paper"
#: What a drive or a parking court over the ground does: it needs the owner's
#: approval, the plan says it is there, or the lot waits for the easement to
#: be read.
APPROVAL, NOTE, HOLD = "approval", "note", "hold"


@dataclass(frozen=True, slots=True)
class Term:
    """What one kind of recorded easement does, told by its words. A layer's
    first term that fits a feature is the feature's; none, the layer's own."""

    #: Words of the record, each matched from its first letter ("TREE" is in
    #: "tree conservation" and not in "street"); or, ``whole``, the whole record.
    any_of: tuple[str, ...]
    whole: tuple[str, ...]
    paving: str
    #: On a record that names one of ``mixed_with`` too, only its ground this
    #: wide does it: a plat's easements are one shape, and the 10 ft strip along
    #: every street is not the way to the lot behind. Where none is that wide
    #: the whole shape does.
    wide_ft: float = 0.0
    mixed_with: tuple[str, ...] = ()
    #: A paper about upkeep, drawn as the site it is for: over most of a lot it
    #: names no strip to keep off.
    paper: bool = False

    def fits(self, text: str) -> bool:
        return text in self.whole or _says(self.any_of, text)


def _says(words: tuple[str, ...], text: str) -> bool:
    return any(re.search(rf"(?<![A-Z]){re.escape(w)}", text) for w in words)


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
    #: A pipe's distance from its own size (:class:`BySize`); None where every
    #: feature keeps ``off_ft``.
    by_size: BySize | None = None
    #: The attributes a recorded easement's kind is told from and named by, and
    #: what each kind does (:class:`Term`). ``record`` holds its number in the
    #: publisher's books: the first of these that is filled in.
    read: tuple[str, ...] = ()
    record: tuple[str, ...] = ()
    terms: tuple[Term, ...] = ()
    #: An overhead line's poles, by dataset, and how near a mapped stretch one
    #: carries it, feet; ``also`` names other datasets of lines read with it.
    poles: tuple[str, ...] = ()
    snap_ft: float = 0.0
    also: tuple[str, ...] = ()
    #: The step to the other place a line may stand, east and north, feet, where
    #: the map's own place cannot be settled: it is drawn in both.
    or_moved_ft: tuple[float, float] | None = None
    #: How far off it a building that has to move is stood, feet.
    clear_ft: float | None = None
    #: How far from a side, rear or alley lot line a wire may be drawn and still
    #: be taken to stand on it as well (:func:`flats.geom.pole_lines.lot_lines_beside`).
    lot_line_ft: float | None = None

    @property
    def datasets(self) -> tuple[str, ...]:
        """Every dataset the layer is read from, its own first."""
        return (self.key, *self.also, *self.poles)

    @property
    def reach_ft(self) -> float:
        """The farthest any feature's ground reaches, as far as the config
        says. A pipe bigger than ``by_size`` expects reaches farther, so the
        index is asked out to :func:`query_ft`, which reads the features."""
        return max(
            self.off_ft, self.paving_off_ft or 0.0, self.clear_ft or 0.0, self.wider[2] if self.wider else 0.0,
            self.by_size.unknown_ft if self.by_size else 0.0,
        )


@dataclass(frozen=True, slots=True)
class BySize:
    """A pipe keeps half its own width plus ``plus_ft`` off the building
    (FOLLOWUPS 533): the map draws a pipe's centre line, and a building 1 ft
    off the centre of a 50 inch main stands on the main."""

    #: The attribute that holds the pipe's size.
    field: str
    #: Feet per unit of that attribute.
    ft_per_unit: float
    plus_ft: float
    #: A pipe whose size is missing, zero or unreadable: the cautious figure.
    unknown_ft: float

    def off(self, props: Mapping[str, Any]) -> float:
        try:
            size = float(props.get(self.field) or 0.0)
        except (TypeError, ValueError):
            return self.unknown_ft
        if not math.isfinite(size) or size <= 0:
            return self.unknown_ft
        return size * self.ft_per_unit / 2.0 + self.plus_ft


_UNITS = {"in": 1.0 / 12.0, "ft": 1.0}


def _by_size(key: str, v: Mapping[str, Any]) -> BySize | None:
    raw = v.get("by_size")
    if raw is None:
        return None
    if v.get("wider") is not None:
        raise ValueError(f"utility_ground.yaml {key}: by_size and wider say one thing two ways; keep one")
    if not isinstance(raw, Mapping) or not str(raw.get("field") or "").strip():
        raise ValueError(f"utility_ground.yaml {key}: by_size names no field")
    if raw.get("unit") not in _UNITS:
        raise ValueError(f"utility_ground.yaml {key}: by_size unit {raw.get('unit')!r} is none of {tuple(_UNITS)}")
    plus, unknown = float(raw.get("plus_ft", 0.0)), raw.get("unknown_ft")
    if unknown is None or plus < 0 or float(unknown) <= plus:
        raise ValueError(
            f"utility_ground.yaml {key}: by_size needs plus_ft of 0 or more and an unknown_ft past it"
        )
    return BySize(str(raw["field"]), _UNITS[raw["unit"]], plus, float(unknown))


def _term(key: str, t: Mapping[str, Any]) -> Term:
    def upper(name: str) -> tuple[str, ...]:
        return tuple(str(x).upper() for x in t.get(name) or ())

    got = Term(
        upper("words"), upper("whole"), str(t.get("paving")), float(t.get("wide_ft") or 0.0), upper("mixed_with"),
        bool(t.get("paper")),
    )
    if not (got.any_of or got.whole) or got.paving not in (APPROVAL, NOTE, HOLD):
        raise ValueError(f"utility_ground.yaml {key}: a term needs its words and what paving on it does: {dict(t)}")
    if bool(got.wide_ft) != bool(got.mixed_with):
        raise ValueError(f"utility_ground.yaml {key}: wide_ft and mixed_with go together: {dict(t)}")
    return got


def parse(doc: Mapping[str, Any], sewer_drops: Mapping[str, Mapping[str, frozenset[str]]]) -> tuple[Layer, ...]:
    """The layers of the config. ``sewer_drops`` is what ``sewer.yaml`` drops
    from its mains: one list, used by both."""
    out = []
    for key, v in (doc.get("layers") or {}).items():
        if v["kind"] not in KINDS:
            raise ValueError(f"utility_ground.yaml {key}: kind {v['kind']!r} is none of {KINDS}")
        if float(v["off_ft"]) < 0 or not str(v.get("basis") or "").strip():
            raise ValueError(f"utility_ground.yaml {key}: a distance, and what it rests on, are both needed")
        if (v["kind"] == RECORDED) != bool(v.get("read")):
            raise ValueError(f"utility_ground.yaml {key}: `read` names a {RECORDED} layer's attributes, and only its")
        if v.get("paving", "") not in ("", APPROVAL, NOTE):
            raise ValueError(f"utility_ground.yaml {key}: paving {v['paving']!r} is neither {APPROVAL} nor {NOTE}")
        if (v["kind"] == WIRE) != bool(v.get("poles")) or bool(v.get("poles")) != (float(v.get("snap_ft") or 0) > 0):
            raise ValueError(f"utility_ground.yaml {key}: a {WIRE} layer, and only one, names its poles and a snap_ft")
        if v.get("lot_line_ft") is not None and (v["kind"] != WIRE or float(v["lot_line_ft"]) <= 0):
            raise ValueError(f"utility_ground.yaml {key}: lot_line_ft is a {WIRE} layer's, and a distance")
        drops = {str(f): frozenset(str(x).upper() for x in vals) for f, vals in (v.get("exclude") or {}).items()}
        wider = v.get("wider")
        out.append(Layer(
            key=str(key), kind=str(v["kind"]), what=str(v["what"]), off_ft=float(v["off_ft"]),
            paving_off_ft=None if v.get("paving_off_ft") is None else float(v["paving_off_ft"]),
            paving=str(v.get("paving") or ""),
            exclude={**(sewer_drops.get(str(key)) or {}), **drops},
            wider=(str(wider["field"]), float(wider["over"]), float(wider["off_ft"])) if wider else None,
            name_field=v.get("name_field"),
            by_size=_by_size(str(key), v),
            read=tuple(str(x) for x in v.get("read") or ()),
            record=tuple(str(x) for x in v.get("record") or ()),
            terms=tuple(_term(str(key), t) for t in v.get("terms") or ()),
            poles=tuple(str(x) for x in v.get("poles") or ()), snap_ft=float(v.get("snap_ft") or 0.0),
            also=tuple(str(x) for x in v.get("also") or ()),
            lot_line_ft=None if v.get("lot_line_ft") is None else float(v["lot_line_ft"]),
            clear_ft=None if v.get("clear_ft") is None else float(v["clear_ft"]),
            or_moved_ft=(float(v["or_moved_ft"][0]), float(v["or_moved_ft"][1])) if v.get("or_moved_ft") else None,
        ))
    if not out:
        raise ValueError("utility_ground.yaml names no layer")
    return tuple(out)


@dataclass(frozen=True)
class Drawn:
    """One layer's features: the index, and by its positions each one's
    distance and name, and a recorded easement's own paving rule and whether it
    is a :attr:`Term.paper` (empty for any other layer)."""

    tree: Any
    off_ft: tuple[float, ...]
    names: tuple[str, ...]
    paving: tuple[str, ...] = ()
    paper: tuple[bool, ...] = ()


def missing(sources: Path | None, layers: tuple[Layer, ...]) -> tuple[str, ...]:
    """The datasets a snapshot lacks; every one where there is no snapshot."""
    keys = tuple(dict.fromkeys(k for layer in layers for k in layer.datasets))
    if sources is None:
        return keys
    manifest = _manifest(sources)
    return tuple(k for k in keys if not _dataset_path(sources, manifest, k).is_file())


def load_maps(sources: Path, layers: tuple[Layer, ...]) -> dict[str, Drawn]:
    """What ``layers`` name, off the snapshot at ``sources``."""
    manifest = _manifest(sources)
    return kept.keep(
        "utility-ground",
        lambda: _read(sources, manifest, layers),
        module=__name__,
        files={
            "manifest": sources / "manifest.json",
            **{k: _dataset_path(sources, manifest, k) for layer in layers for k in layer.datasets},
        },
        args=layers,
    )


def query_ft(layer: Layer, drawn: Drawn) -> float:
    """How far from a lot the index is asked for ``layer``'s features: the
    farthest any of them reaches, configured or read, so no pipe is left out
    for being bigger than the config expected."""
    return max(layer.reach_ft, max(drawn.off_ft, default=0.0))


def _off(layer: Layer, props: Mapping[str, Any]) -> float:
    if layer.by_size is not None:
        return layer.by_size.off(props)
    if layer.wider is None:
        return layer.off_ft
    field, over, ft = layer.wider
    try:
        return ft if float(props.get(field) or 0.0) > over else layer.off_ft
    except (TypeError, ValueError):
        return ft  # A size nobody can read: the wider distance.


#: A piece of a mixed record's wide ground smaller than this many times its
#: width, squared, is a corner where two strips meet, not a way.
CORNER_PIECE = 1.5


def record_of(layer: Layer, props: Mapping[str, Any]) -> str:
    """What the record says of itself: the attributes ``layer`` reads."""
    said = (" ".join(str(props.get(f) or "").split()) for f in layer.read)
    return ", ".join(dict.fromkeys(x for x in said if x))


def _easement(layer: Layer, props: Mapping[str, Any], geom: Any) -> list[tuple[Any, str, bool]]:
    """One recorded easement as (ground, paving rule, paper): the whole shape,
    and with it the part a drive may not cross unread where that is less."""
    text = record_of(layer, props).upper()
    term = next((t for t in layer.terms if t.fits(text)), None)
    if term is None:
        return [(geom, layer.paving, False)]
    if not term.wide_ft or not _says(term.mixed_with, text):
        return [(geom, term.paving, term.paper)]
    wide = _wide(geom, term.wide_ft)
    return [(geom, term.paving, False)] if wide is None else [(geom, layer.paving, False), (wide, term.paving, False)]


def _wide(geom: Any, ft: float) -> Any:
    """The ground of ``geom`` at least ``ft`` wide, or None."""
    import shapely

    half = ft / 2.0
    got = [
        g for g in shapely.get_parts(geom.buffer(-half).buffer(half * 1.01).intersection(geom))
        if g.area >= CORNER_PIECE * ft * ft
    ]
    return shapely.union_all(got) if got else None


def _spans(sources: Path, manifest: Mapping[str, Any], layer: Layer) -> list[Any]:
    """An overhead line where its poles put it, each span straight from pole to
    pole, and where the utility drew it: the poles beside the drawing are not
    always its own (10600 SE Pardee St: 9.6 ft off by the poles, about 7 in the
    photos), so the nearer of the two holds."""
    import shapely
    from shapely.affinity import translate
    from shapely.geometry import shape

    from flats.ingest.delta import iter_features

    def parts(key: str) -> list[Any]:
        path = _dataset_path(sources, manifest, key)
        return [
            part for f in (iter_features(path) if path.is_file() else ())
            if f.get("geometry") and _kept(f.get("properties") or {}, layer.exclude or {})
            for part in shapely.get_parts(shapely.force_2d(shape(f["geometry"]))) if not part.is_empty
        ]

    lines = [line for key in (layer.key, *layer.also) for line in parts(key)]
    spans = lines + pole_to_pole(
        lines,
        [pole for key in layer.poles for pole in parts(key)], layer.snap_ft,
    )
    return spans if layer.or_moved_ft is None else [*spans, *(translate(s, *layer.or_moved_ft) for s in spans)]


def _read(sources: Path, manifest: Mapping[str, Any], layers: tuple[Layer, ...]) -> dict[str, Drawn]:
    import shapely
    from shapely.geometry import shape
    from shapely.strtree import STRtree

    from flats.ingest.delta import iter_features

    out: dict[str, Drawn] = {}
    for layer in layers:
        if layer.kind == WIRE:
            spans = _spans(sources, manifest, layer)
            if spans:
                out[layer.key] = Drawn(STRtree(spans), (layer.off_ft,) * len(spans), ("",) * len(spans))
            continue
        shapes: list[Any] = []
        offs: list[float] = []
        names: list[str] = []
        paving: list[str] = []
        paper: list[bool] = []
        path = _dataset_path(sources, manifest, layer.key)
        for f in iter_features(path) if path.is_file() else ():
            props = f.get("properties") or {}
            if not f.get("geometry") or not _kept(props, layer.exclude or {}):
                continue
            geom = shape(f["geometry"])
            if geom.geom_type in ("Polygon", "MultiPolygon"):
                geom = shapely.make_valid(geom)
            if layer.kind == RECORDED:
                # A shape that crosses itself comes back valid with stray lines.
                geom = shapely.union_all([g for g in shapely.get_parts(shapely.get_parts(geom)) if g.area > 0])
                said = textwrap.shorten(record_of(layer, props), 90, placeholder=" ...") or "kind not stated"
                number = next((n for f in layer.record if (n := str(props.get(f) or "").strip())), "")
                name = f"{said}, record {number}" if number else said
                for ground, rule, whole in _easement(layer, props, geom):
                    for part in shapely.get_parts(ground):
                        if part.area > 0:
                            shapes.append(part)
                            offs.append(_off(layer, props))
                            names.append(name)
                            paving.append(rule)
                            paper.append(whole)
                continue
            # A whole network can be one feature (PGE's lines are).
            for part in shapely.get_parts(geom):
                if not part.is_empty:
                    shapes.append(part)
                    offs.append(_off(layer, props))
                    names.append(str(props.get(layer.name_field) or "") if layer.name_field else "")
        if shapes:
            out[layer.key] = Drawn(STRtree(shapes), tuple(offs), tuple(names), tuple(paving), tuple(paper))
    return out


__all__ = [
    "APPROVAL", "HOLD", "KINDS", "NOTE", "PAPER", "RECORDED", "WIRE", "BySize", "Drawn", "Layer", "Term", "load_maps", "missing",
    "parse", "query_ft", "record_of",
]
