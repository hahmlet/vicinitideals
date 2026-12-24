"""Which lots have a street lot line on a mapped corridor.

Portland sets two standards off a line on a map rather than anything in the
parcel record, and the two are different maps:

* **Map 130-1, Civic Corridors with Required Setbacks** -- 33.130.215.B.1.a:
  "The minimum setback required from a street lot line adjacent to a Civic
  Corridor shown on Map 130-1 is 10 feet." Everywhere else in the commercial
  zones there is no minimum. The city publishes the map as "Civic Corridor
  Setbacks" (BPS zoning code layers, Ordinance 188177): five stretches --
  SW Barbur, SE Division, SE and NE 122nd, SE Stark. Condition
  ``civic_corridor_setback``.
* **Map 120-1 (and 130-3), Civic and Neighborhood Corridors** --
  33.120.225.B: RM2 coverage is 70 percent "on sites that abut a Civic
  Corridor or Neighborhood Corridor shown on Map 120-1", 60 elsewhere. The
  city publishes it as "Civic and Neighborhood Corridors (BPS)", 158 street
  segments. Condition ``civic_corridor``.

**What "adjacent" is.** 33.910 does not define it; it defines a street lot
line ("a lot line, or segment of a lot line, that abuts a street ... can
include front lot lines and side lot lines"). The corridor maps draw the
street, so a street lot line is adjacent to a corridor when the street it
abuts IS the corridor. Asked at points along the line: the street it abuts
is the nearest parallel RLIS centreline within :data:`FRONT_REACH_FT`; that
street is the corridor when a corridor line runs abreast of the point
within :data:`CORRIDOR_REACH_FT` and either carries the same street name or
runs within :data:`COINCIDE_FT` of that centreline. Most of the line's
points have to agree (:data:`MIN_SHARE`). The parallel test keeps the
side-street line of a corner lot from counting.

A fixed distance from the corridor's drawn line does not work, and the
first cut used one: a lot line on SE Division sits 25-55 ft from the drawn
line, one on SW Barbur -- a divided highway -- up to 100 ft, and the lots
one block back start not much further out. The bound on Portland's
commercial and RM2 lots (2026-09-27) found 49 street lines on the five
setback stretches between 50 and 60 ft that a 50 ft reach called off the
corridor, each a false GREEN on the 10 ft setback. Asking which street the
line abuts is what separates the wide street from the next block: the next
block's line abuts its own street first. Without a street network (a
snapshot with no ``rlis_streets``), or where no centreline runs beside the
line, the test falls back to the drawn line within :data:`REACH_FT`.

**Per line, answered per lot.** Both rules are about one street lot line,
and the rule layer holds a lot-level fact. The lot answers True when ANY of
its street lines is on the corridor. For the setback that is the tighter
side -- 10 ft on every street line of a lot whose one line is on Division --
so an approximation can only cost a lot, never pass one. For RM2 coverage
the fact relaxes, and "a site that abuts" a corridor is exactly a site with
one line on it, so ANY is the rule's own reading.

**The same map relaxes a second standard, and that one needs EVERY line.**
33.130.215.C.1: "the maximum a building can be set back from a street lot
line is 10 feet, except on Civic Corridors shown on Map 130-1, where the
maximum set back is 20 feet." A maximum raised is a standard loosened, and
the ANY-line fact above -- read the liberal way on purpose, drawn line or
street -- would hand the 20 to the side street of a corner lot whose one
line is on Division, and to a lot the drawn line merely passes near. So the
map answers a partner fact, ``civic_corridor_setback_all_streets``: True
only when the lot has street lines and EVERY one of them is on a stretch by
the street reading alone, at every sample point (:data:`EVERY_SHARE`), with
a street network in hand. Without the network it is left unasked. True is
the permissive answer, so it is the expensive one -- the same bargain as
``abuts_nonresidential_zone`` in :mod:`flats.geom.neighbour`. The per-line
field that would let one line take a 20 ft maximum and the next 10 is not
built: no screen reads a maximum front setback yet (HUMAN_TODO 12), so a
corner lot keeps a 10 ft maximum on every street line. The MINIMUM is per
line, below.

**Per line, where the map is read per line: OFF the stretch.** Map
130-1's 10 ft minimum is a rule about one street lot line (Table 130-2's row
is "Street Lot Line abutting selected Civic Corridors"), and the lot-level
fact above hands it to every street line of the lot. The envelope can do
better, line by line, but only in the relaxing direction and only where the
reading is sure: :func:`off_corridor` says a street line is OFF every
stretch when not one of its sample points agrees under the LIBERAL reading
(drawn line or street) and every point is placed -- a centreline beside it,
in a network in hand -- or when no stretch is drawn within
:data:`CORRIDOR_REACH_FT` of it at all. A line with some points on and most
off is neither on (for the any-line fact) nor off (for this): it keeps 10.
:func:`off_corridor_lines` answers it per edge, the edge carries it
(:attr:`flats.geom.edges.Edge.off_corridor`), and the per-line field
``setback_street_off_corridor_ft`` -- the plain "Street Lot Line" row --
cuts that line alone (:meth:`flats.geom.envelope.Setbacks.for_edge`). So a
corner lot on Division keeps 10 ft along Division and gets the ordinary
number along the side street. The lot-level fact is kept as it is: every
reader that has no edges (the paper fit, the lane charge) still takes 10.

**Only where the map is.** A condition is answered only on lots of the
layers the map serves (the registry's ``serves``); Gresham's
``civic_corridor`` is never answered from Portland's map. A lot with no
traced edges (quadfit tier ``D``) is left unasked as well.

**Corridors a code names by their streets** (:class:`NamedCorridor`,
``flats/config/corridors.yaml``). Gresham draws no map of "the areas of CMF
along the NE Glisan Street and NE 162nd Avenue corridors" (GDC Table 4.0420
note 2, Table 4.0430 note 14); the code names the streets. So the corridor's
lines are the RLIS centrelines carrying those names -- the same network the
street a lot line abuts is read from, so the name test above is exact -- and
"NE 162ND AVE" is 162nd north of Burnside by the address grid's own prefix
(SE 162nd is a different name). Gresham's Street Classifications layer draws
the same two streets but stops Glisan at 162nd, short of the two CMF lots
west of it; RLIS does not. Per lot of the named zones (Steph 2026-10-20,
"Yes, map it"):

* True -- a street lot line on one of the named streets (the any-line
  reading above, by the street the line abuts);
* else True -- the lot's land touches the corridor street: it comes within
  :data:`TOUCH_REACH_FT` of a named centreline, which is how far a lot drawn
  to its lot lines sits from the centreline when nothing but the
  right-of-way lies between them. This is the lot that touches the street
  only at a corner, or whose line on it the parallel test does not read as
  a street line (Steph 2026-10-21: "only lots actually touching the street
  count as 'along'. If it touches, it's along.");
* else False -- the lot lies in no block of the zone (contiguous zoning area,
  from the city's zoning layer) that comes within :data:`BLOCK_REACH_FT` of
  a named street: nothing of that district reaches the corridor;
* else the config's ``behind_frontage`` -- a lot in a block that reaches the
  corridor but whose own land does not touch it (behind the frontage, on a
  side street, the NE Halsey strip whose block touches 162nd only through
  its corner lot). ``false`` since Steph's 2026-10-21 ruling; ``null`` would
  leave it unanswered.

**How "touches" is measured.** By distance from the lot to the named
centreline, not by an edge: a lot that meets the right-of-way only at a
corner has no lot line parallel to the corridor, and s4 classes no street
edge on a lot with no traced edges at all. On the 2026-10-19 weekly the
Gresham CMF lots with a street line on the corridor sit 34-54 ft from its
centreline (half of Glisan's or 162nd's right-of-way); of the 33 left behind
the frontage, five sit 48-54 ft away with nothing but right-of-way (the
county's ``-STR`` taxlots) between them and the street, and the nearest of
the other 28 is 125 ft away with a whole lot in between. Any reach in that
gap separates them; :data:`TOUCH_REACH_FT` is the block reach, 75 ft.

Unanswered, too, whenever the data is short: no street network, no zoning
blocks, a named street the network does not carry, or a lot with no shape or
in no block of its zone.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any, Iterable, Sequence, Union

import yaml

from flats import kept
from flats.geom.edges import PARALLEL_TOL_DEG, bearing_deg, bearing_delta

#: s4's class letter for a street edge.
STREET_CLASS = "F"

#: The fallback with no street network: a street lot line within this of
#: the corridor's drawn line is on it -- quadfit's ``street_threshold_ft``.
REACH_FT = 50.0

#: How far out from a street lot line to look for the street it abuts --
#: s4's own reach for calling a lot line a street line (50 ft to a
#: centreline), with slack for asking at points along the line rather than
#: of the whole line. The first cut looked 120 ft out and found Division and
#: Belmont 105-118 ft beyond lot lines that abut no street there at all.
FRONT_REACH_FT = 60.0

#: How far a corridor's drawn line may sit from the lot line and still be
#: the street the line abuts, once the street is named. Wide enough for
#: Barbur's divided lanes; the name or the coincidence test does the rest.
CORRIDOR_REACH_FT = 150.0

#: A street centreline within this of the corridor's drawn line is the
#: corridor, whatever it is called (ramps, couplets, a renamed segment).
COINCIDE_FT = 30.0

#: The share of a street lot line's sample points that have to agree.
#: Half: a line the corridor's drawn end stops part way along still fronts it.
MIN_SHARE = 0.5

#: The share for an EVERY-line fact, whose True relaxes a standard: all of
#: them. A line the stretch ends part way along is off it for the 20 ft
#: maximum -- the part past the end keeps 10 -- and a point with no
#: centreline beside it does not agree.
EVERY_SHARE = 1.0

#: Points sampled along each street lot line, ends excluded.
SAMPLES = 9

#: Registry dataset -> the condition its lines answer.
CORRIDOR_MAPS: dict[str, str] = {
    "corridor_setbacks_pdx": "civic_corridor_setback",
    "corridors_pdx": "civic_corridor",
}

#: The conditions whose answer True TIGHTENS a standard (Map 130-1's 10 ft
#: setback, where elsewhere there is none). For these a line is on the
#: corridor when either reading says so -- the street it abuts, or the drawn
#: line within :data:`REACH_FT` -- because a miss is a false GREEN. For the
#: rest (Map 120-1 lifts RM2 coverage) only the street reading counts,
#: because a false hit is.
TIGHTENS: frozenset[str] = frozenset({"civic_corridor_setback"})

#: Registry dataset -> the name of a map read PER STREET LINE and nowhere
#: else: it answers no lot-level fact, it only marks the lot lines on it
#: (:func:`on_line_maps`). Portland's Scenic Corridors (PCC 33.480.040.B.2.a:
#: the scenic corridor setback "applies along street lot lines that abut the
#: Scenic Corridor"), which carry ``setback_scenic_corridor_ft`` to that line
#: alone. True tightens, so it takes the liberal reading of
#: :data:`TIGHTENS` -- the street the line abuts, or the drawn line within
#: :data:`REACH_FT`; the city's layer carries no street names, so the street
#: reading is the centreline coinciding with the drawn line.
LINE_MAPS: dict[str, str] = {
    "scenic_corridors_pdx": "scenic_corridor",
}

#: The feature values a per-line map keeps, per dataset: the Scenic Corridors
#: layer also draws scenic waterways, trails and the aerial tram, which are
#: not streets a "street lot line" can abut.
LINE_KEEP: dict[str, dict[str, frozenset[str]]] = {
    "scenic_corridors_pdx": {"Subtype": frozenset({"Scenic Drive"})},
}

#: The per-line maps' names: never a fact, never a relief.
LINE_ONLY: frozenset[str] = frozenset(LINE_MAPS.values())

#: A map's ANY-line condition -> its partner, true only when EVERY street
#: line of the lot is on the corridor by the street reading. Map 130-1's
#: 20 ft maximum front setback (33.130.215.C.1) relaxes the 10 ft one, so it
#: hangs on the partner, never on the liberal ANY-line fact.
EVERY_STREET: dict[str, str] = {
    "civic_corridor_setback": "civic_corridor_setback_all_streets",
}

#: The street network the lot lines are read against.
STREETS_KEY = "rlis_streets"

#: Only streets this near a corridor are kept in memory.
_STREET_KEEP_FT = CORRIDOR_REACH_FT + FRONT_REACH_FT

#: The corridors a code names by their streets (:class:`NamedCorridor`).
NAMED_PATH = Path(__file__).resolve().parents[1] / "config" / "corridors.yaml"

#: A zoning block within this of a named corridor street's centreline
#: reaches the corridor. A block drawn to the lot lines sits half a
#: right-of-way from the centreline; this is s4's street reach, with slack
#: for the wide stretches. Larger is the safe side: a block it takes in only
#: moves its lots from False to unanswered.
BLOCK_REACH_FT = 75.0

#: A lot whose land comes within this of a named corridor street's
#: centreline touches the corridor (Steph 2026-10-21, "If it touches, it's
#: along"). A lot drawn to its lot lines sits half a right-of-way from the
#: centreline -- 34-54 ft on Glisan and NE 162nd -- and the first lot behind
#: a frontage lot at least a lot's depth further: 125 ft is the nearest on the
#: 2026-10-19 weekly. The block reach, for the same reason as the block.
TOUCH_REACH_FT = BLOCK_REACH_FT

#: Zoning polygons closer than this to each other are one block: the map's
#: own seams, not a street between them.
BLOCK_JOIN_FT = 0.5

#: A lot overlapping a block by less than this is the zoning line failing to
#: meet the taxlot fabric (as in :mod:`flats.geom.split_zone`), not a lot in
#: it. Square feet.
BLOCK_PIECE_SQFT = 100.0

#: The facts, in the order they are reported.
CORRIDOR_FACTS: tuple[str, ...] = tuple(sorted({*CORRIDOR_MAPS.values(), *EVERY_STREET.values()}))

_WORDS = {"AVENUE": "AVE", "STREET": "ST", "BOULEVARD": "BLVD", "ROAD": "RD", "DRIVE": "DR"}


def street_name(name: object) -> str:
    """A street name spelled one way: upper case, the map's " - CIVIC CORRIDOR"
    tag dropped, long street types shortened. ``""`` for no name."""
    text = str(name or "").upper()
    text = re.split(r"\s*-\s*CIVIC CORRIDOR", text)[0]
    return " ".join(_WORDS.get(w, w) for w in text.split())


def drawn_at(geoms: Sequence[Any]) -> list[int]:
    """Where ``geoms`` holds a shape that is not empty, in order."""
    import numpy as np
    import shapely

    held = np.empty(len(geoms), dtype=object)
    held[:] = geoms
    return np.flatnonzero(~(shapely.is_missing(held) | shapely.is_empty(held))).tolist()


@dataclass(frozen=True)
class Lines:
    """Named polylines and their index."""

    lines: tuple[Any, ...]
    names: tuple[str, ...]
    tree: Any

    @classmethod
    def build(cls, lines: Iterable[Any], names: Iterable[object] | None = None) -> Lines:
        from shapely.strtree import STRtree

        geoms = list(lines)
        kept = drawn_at(geoms)
        shapes = tuple(geoms[i] for i in kept)
        if names is None:
            return cls(shapes, ("",) * len(shapes), STRtree(shapes))
        # A street is many lines of one name.
        labels = list(names)
        spelled = {n: street_name(n) for n in {labels[i] for i in kept if i < len(labels)}}
        if len(labels) < len(geoms):
            kept = [i for i in kept if i < len(labels)]
            shapes = tuple(geoms[i] for i in kept)
        return cls(shapes, tuple(spelled[labels[i]] for i in kept), STRtree(shapes))

    def near(self, geom: Any, distance: float) -> list[int]:
        return [int(i) for i in self.tree.query(geom, predicate="dwithin", distance=distance)]

    @cached_property
    def array(self) -> Any:
        """:attr:`lines` as an array, for the readings that ask shapely about
        many points at once (:func:`abreast_of`)."""
        import numpy as np

        out = np.empty(len(self.lines), dtype=object)
        out[:] = self.lines
        return out

    @cached_property
    def lengths(self) -> Any:
        """Each line's length, beside :attr:`array`."""
        import shapely

        return shapely.length(self.array)

    @cached_property
    def _fronts(self) -> dict[tuple[float, float, float, float, float], tuple[int | None, ...]]:
        """:func:`fronted_each`'s last readings, by the points' ends."""
        return {}

    @cached_property
    def memo(self) -> dict[Any, Any]:
        """Readings of these lines alone that another module keeps with them
        (each key starts with the reader's name)."""
        return {}

    def __getstate__(self) -> dict[str, Any]:
        # The lines alone: what is worked out from them is worked out again.
        return {"lines": self.lines, "names": self.names, "tree": self.tree}


@dataclass(frozen=True)
class CorridorMap:
    """One corridor map: the condition it answers, where, its lines, and the
    street network its lot lines are read against (``None``: the fallback)."""

    condition: str
    serves: tuple[str, ...]
    corridor: Lines
    streets: Lines | None = None

    def covers(self, layer_id: str | None) -> bool:
        return bool(layer_id) and any(layer_id == s or layer_id.startswith(f"{s}/") for s in self.serves)

    @classmethod
    def from_lines(
        cls,
        condition: str,
        serves: Iterable[str],
        lines: Iterable[Any],
        names: Iterable[object] | None = None,
        streets: Lines | None = None,
    ) -> CorridorMap:
        return cls(condition, tuple(serves), Lines.build(lines, names), streets)


@dataclass(frozen=True)
class NamedSpec:
    """One entry of ``flats/config/corridors.yaml``: a corridor the code names
    by its streets, and where the zoning blocks it is read against live."""

    key: str
    condition: str
    serves: tuple[str, ...]
    zones: frozenset[str]
    streets: tuple[str, ...]
    blocks: str
    zone_field: str
    #: The answer for a lot in a block that reaches the corridor whose own
    #: land does not touch it: True, False, or None (unanswered).
    behind_frontage: bool | None


@lru_cache(maxsize=None)
def named_specs(path: str = "") -> tuple[NamedSpec, ...]:
    """The named corridors in ``path`` (default :data:`NAMED_PATH`)."""
    file = Path(path) if path else NAMED_PATH
    if not file.is_file():
        return ()
    raw = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    out: list[NamedSpec] = []
    for key, spec in (raw.get("corridors") or {}).items():
        behind = spec.get("behind_frontage")
        if behind is not None and not isinstance(behind, bool):
            raise ValueError(f"{file}: {key}.behind_frontage must be true, false or null")
        streets = tuple(street_name(n) for n in spec.get("streets") or ())
        zones = frozenset(str(z) for z in spec.get("zones") or ())
        if not streets or not zones:
            raise ValueError(f"{file}: {key} must name its streets and its zones")
        out.append(
            NamedSpec(
                key=str(key),
                condition=str(spec["condition"]),
                serves=tuple(str(x) for x in spec.get("serves") or ()),
                zones=zones,
                streets=streets,
                blocks=str(spec["blocks"]),
                zone_field=str(spec.get("zone_field") or "ZONE"),
                behind_frontage=behind,
            )
        )
    return tuple(out)


def zone_blocks(polygons: Iterable[Any]) -> tuple[Any, ...]:
    """Contiguous areas of a zone: its polygons unioned, seams under
    :data:`BLOCK_JOIN_FT` closed, one polygon per block."""
    import shapely

    parts = [p.buffer(BLOCK_JOIN_FT) for p in polygons if p is not None and not p.is_empty]
    if not parts:
        return ()
    merged = shapely.union_all(parts)
    return tuple(getattr(merged, "geoms", (merged,)))


@dataclass(frozen=True)
class NamedCorridor:
    """A corridor a code names by its streets, answered per lot of its zones.

    ``cmap`` is an ordinary :class:`CorridorMap` whose lines are the street
    network's own segments carrying the names; ``blocks`` are the zone's
    contiguous areas and ``reaches`` which of them come within
    :data:`BLOCK_REACH_FT` of a named street.
    """

    spec: NamedSpec
    cmap: CorridorMap
    blocks: tuple[Any, ...]
    reaches: tuple[bool, ...]
    tree: Any

    @property
    def condition(self) -> str:
        return self.spec.condition

    def covers(self, layer_id: str | None) -> bool:
        return self.cmap.covers(layer_id)

    @classmethod
    def build(cls, spec: NamedSpec, streets: Lines, block_polygons: Iterable[Any]) -> NamedCorridor | None:
        """``None`` when the data cannot answer: no blocks, or a named street
        the network does not carry (a renamed street would otherwise read
        every block as off the corridor)."""
        from shapely.strtree import STRtree

        idx = [i for i, n in enumerate(streets.names) if n in spec.streets]
        if not idx or {streets.names[i] for i in idx} != set(spec.streets):
            return None
        blocks = zone_blocks(block_polygons)
        if not blocks:
            return None
        corridor = Lines(
            tuple(streets.lines[i] for i in idx),
            tuple(streets.names[i] for i in idx),
            STRtree([streets.lines[i] for i in idx]),
        )
        reaches = tuple(bool(corridor.near(b, BLOCK_REACH_FT)) for b in blocks)
        cmap = CorridorMap(spec.condition, spec.serves, corridor, streets)
        return cls(spec, cmap, blocks, reaches, STRtree(list(blocks)))

    def answer(self, street_edges: Sequence[Sequence[object]], lot: Any) -> bool | None:
        """The fact for one lot of the named zones: see the module docstring."""
        if any(on_corridor(e, self.cmap) for e in street_edges):  # type: ignore[arg-type]
            return True
        if isinstance(lot, (bytes, bytearray, memoryview)):
            import shapely

            lot = shapely.from_wkb(bytes(lot))
        if lot is None or lot.is_empty or lot.area <= 0:
            return None
        if not lot.is_valid:
            lot = lot.buffer(0)
        if self.cmap.corridor.near(lot, TOUCH_REACH_FT):
            return True
        inside = [
            int(i)
            for i in self.tree.query(lot, predicate="intersects")
            if self.blocks[int(i)].intersection(lot).area >= min(BLOCK_PIECE_SQFT, 0.5 * lot.area)
        ]
        if not inside:
            return None
        if any(self.reaches[i] for i in inside):
            return self.spec.behind_frontage
        return False


#: What :func:`load_maps` returns and the bridge hands around.
Corridor = Union[CorridorMap, NamedCorridor]


def _dataset_path(sources: Path, manifest: dict[str, Any], key: str) -> Path:
    entry = (manifest.get("datasets") or {}).get(key) or {}
    return sources / str(entry.get("file") or f"{key}.geojson")


def _name_of(props: dict[str, Any]) -> str:
    """A corridor feature's street name (the two maps spell the field two ways)."""
    return str(props.get("StreetName") or props.get("STREETNAME") or "")


def load_maps(
    sources: Path, pipeline: Any | None = None, named: str = ""
) -> tuple[Corridor, ...]:
    """Every corridor map the snapshot at ``sources`` holds, per the registry,
    then every named corridor (``named``, default :data:`NAMED_PATH`) whose
    zoning blocks and street network the snapshot holds.

    A dataset missing from the snapshot is skipped: its condition stays
    unasked, as it was before the map was acquired. The snapshot's RLIS
    streets near any corridor are loaded once and shared; a named corridor
    gets its own set, the streets near its blocks.
    """
    from shapely.geometry import shape
    from shapely.ops import unary_union

    from flats.ingest.delta import iter_features
    from flats.ingest.sources import CONFIG_PATH, load_pipeline

    manifest_path = sources / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    if pipeline is None:
        names_at = Path(named) if named else NAMED_PATH
        keys = {*CORRIDOR_MAPS, *LINE_MAPS, STREETS_KEY, *(s.blocks for s in named_specs(named))}
        return kept.keep(
            "corridors",
            lambda: load_maps(sources, load_pipeline(), named),
            module=__name__,
            files={"manifest": manifest_path, **{k: _dataset_path(sources, manifest, k) for k in keys}},
            config=(CONFIG_PATH, names_at),
        )
    found: list[tuple[str, tuple[str, ...], list[Any], list[str]]] = []
    for key, condition in {**CORRIDOR_MAPS, **LINE_MAPS}.items():
        ds = pipeline.datasets.get(key)
        path = _dataset_path(sources, manifest, key)
        if ds is None or not path.is_file():
            continue
        keep = LINE_KEEP.get(key) or {}
        feats = [
            f
            for f in iter_features(path)
            if f.get("geometry")
            and all(str((f.get("properties") or {}).get(k) or "") in v for k, v in keep.items())
        ]
        geoms = [shape(f["geometry"]) for f in feats]
        names = [_name_of(f.get("properties") or {}) for f in feats]
        found.append((condition, tuple(ds.serves), geoms, names))
    blocks: list[tuple[NamedSpec, list[Any]]] = []
    for spec in named_specs(named):
        path = _dataset_path(sources, manifest, spec.blocks)
        if spec.blocks not in pipeline.datasets or not path.is_file():
            continue
        polys = [
            shape(f["geometry"]).buffer(0)
            for f in iter_features(path)
            if f.get("geometry") and str((f.get("properties") or {}).get(spec.zone_field) or "") in spec.zones
        ]
        if polys:
            blocks.append((spec, polys))
    if not found and not blocks:
        return ()
    path = _dataset_path(sources, manifest, STREETS_KEY)
    zones: list[Any] = []
    if found:
        zones.append(unary_union([g for _, _, geoms, _ in found for g in geoms]).buffer(_STREET_KEEP_FT))
    if blocks:
        zones.append(unary_union([g for _, polys in blocks for g in polys]).buffer(_STREET_KEEP_FT))
    import shapely

    for zone in zones:
        shapely.prepare(zone)
    near: list[list[Any]] = [[] for _ in zones]
    labels: list[list[str]] = [[] for _ in zones]
    if path.is_file():
        for f in iter_features(path):
            if not f.get("geometry"):
                continue
            g = shape(f["geometry"])
            p = f.get("properties") or {}
            label = " ".join(str(p.get(k) or "") for k in ("PREFIX", "STREETNAME", "FTYPE"))
            for k, zone in enumerate(zones):
                if g.intersects(zone):
                    near[k].append(g)
                    labels[k].append(label)
    nets = [Lines.build(g, n) if path.is_file() else None for g, n in zip(near, labels)]
    out: list[Corridor] = [
        CorridorMap.from_lines(c, serves, geoms, names, nets[0]) for c, serves, geoms, names in found
    ]
    named_net = nets[-1] if blocks else None
    if named_net is not None:
        for spec, polys in blocks:
            built = NamedCorridor.build(spec, named_net, polys)
            if built is not None:
                out.append(built)
    return tuple(out)


def _along(line: Any, point: Any) -> float:
    """A line's bearing where it passes nearest ``point``."""
    d = line.project(point)
    a = line.interpolate(max(0.0, d - 5.0))
    b = line.interpolate(min(line.length, d + 5.0))
    if a.equals(b):
        return 0.0
    return bearing_deg(a.x, a.y, b.x, b.y)


def _abreast(line: Any, point: Any, own: float, reach: float) -> bool:
    """Whether ``point`` sits beside ``line``, within ``reach`` and parallel.

    The nearest point has to be strictly inside the line rather than at a
    drawn end -- a point past the end is not beside it -- and the line's
    bearing there within :data:`PARALLEL_TOL_DEG` of ``own``.
    """
    d = line.project(point)
    if d <= 0.0 or d >= line.length:
        return False
    return line.distance(point) <= reach and bearing_delta(own, _along(line, point)) <= PARALLEL_TOL_DEG


def _fronted(point: Any, own: float, streets: Lines) -> int | None:
    """The street a lot line abuts at ``point``: the nearest parallel centreline."""
    best: tuple[float, int] | None = None
    for i in streets.near(point, FRONT_REACH_FT):
        line = streets.lines[i]
        if _abreast(line, point, own, FRONT_REACH_FT):
            d = line.distance(point)
            if best is None or d < best[0]:
                best = (d, i)
    return None if best is None else best[1]


def _points_array(points: Sequence[Any]) -> Any:
    import numpy as np

    out = np.empty(len(points), dtype=object)
    out[:] = points
    return out


def abreast_of(points: Sequence[Any], own: float, lines: Lines, reach: float) -> list[list[tuple[int, float]]]:
    """For each point, every line of ``lines`` :func:`_abreast` of it within
    ``reach``, with its distance, in the order :meth:`Lines.near` finds them.

    The same shapely calls on the same numbers as asking :func:`_abreast` of
    one line and one point at a time, made once for all the points: the loop
    over them was most of a full re-screen's two hours of loading
    (2026-12-16). ``flats/tests/test_load_speed.py`` holds the two equal."""
    import numpy as np
    import shapely

    out: list[list[tuple[int, float]]] = [[] for _ in points]
    if not points or not lines.lines:
        return out
    pts = _points_array(points)
    at_point, at_line = lines.tree.query(pts, predicate="dwithin", distance=reach)
    if not len(at_point):
        return out
    roads, spots = lines.array[at_line], pts[at_point]
    d = shapely.line_locate_point(roads, spots)
    length = lines.lengths[at_line]
    away = shapely.distance(roads, spots)
    keep = np.flatnonzero(~((d <= 0.0) | (d >= length)) & (away <= reach))
    if not len(keep):
        return out
    roads, d, length = roads[keep], d[keep], length[keep]
    a = shapely.get_coordinates(shapely.line_interpolate_point(roads, np.maximum(0.0, d - 5.0))).tolist()
    b = shapely.get_coordinates(shapely.line_interpolate_point(roads, np.minimum(length, d + 5.0))).tolist()
    for p, i, gap, (ax, ay), (bx, by) in zip(
        at_point[keep].tolist(), at_line[keep].tolist(), away[keep].tolist(), a, b
    ):
        along = 0.0 if ax == bx and ay == by else bearing_deg(ax, ay, bx, by)
        if bearing_delta(own, along) <= PARALLEL_TOL_DEG:
            out[p].append((i, gap))
    return out


#: Lot lines whose :func:`fronted_each` reading one :class:`Lines` keeps: one
#: lot's lines are read several times over (its class on each map, its street's
#: name, its width), and a neighbour's share the street they cross.
_FRONTS_KEPT = 20_000


def fronts_of(edge: Sequence[float], points: Sequence[Any], own: float, streets: Lines) -> tuple[int | None, ...]:
    """:func:`fronted_each` at the sample ``points`` of the lot line ``edge``
    (bearing ``own``), read once per line: the points and the bearing are the
    line's own, so its ends and their number name the reading."""
    key = (float(edge[0]), float(edge[1]), float(edge[2]), float(edge[3]), float(len(points)))
    kept = streets._fronts
    got = kept.get(key)
    if got is None:
        if len(kept) >= _FRONTS_KEPT:
            kept.clear()
        got = kept[key] = tuple(fronted_each(points, own, streets))
    return got


def fronted_each(points: Sequence[Any], own: float, streets: Lines) -> list[int | None]:
    """:func:`_fronted` at every one of ``points``."""
    out: list[int | None] = []
    for beside in abreast_of(points, own, streets, FRONT_REACH_FT):
        best: tuple[float, int] | None = None
        for i, gap in beside:
            if best is None or gap < best[0]:
                best = (gap, i)
        out.append(None if best is None else best[1])
    return out


def feet_of(points: Sequence[Any], on: Sequence[int], lines: Lines) -> Any:
    """Where each point's line (``on``, its index in ``lines``) passes nearest
    it: ``line.interpolate(line.project(point))`` for every pair."""
    import shapely

    roads = lines.array[list(on)]
    return shapely.line_interpolate_point(roads, shapely.line_locate_point(roads, _points_array(points)))


def _on_at(point: Any, own: float, cmap: CorridorMap, near: list[int], strict: bool = False) -> bool:
    """Whether the street a lot line abuts at ``point`` is the corridor.

    ``strict`` is the reading for a fact whose True relaxes a standard: the
    street reading only, never the drawn line alone, and no agreement where
    no centreline runs beside the line or there is no network.
    """
    corridor = cmap.corridor
    if strict and cmap.streets is None:
        return False
    drawn = any(_abreast(corridor.lines[i], point, own, REACH_FT) for i in near)
    liberal = cmap.condition in TIGHTENS or cmap.condition in LINE_ONLY
    if cmap.streets is None or (drawn and liberal and not strict):
        return drawn
    s = _fronted(point, own, cmap.streets)
    if s is None:
        # No centreline beside the line here (a curve, a gap in the network):
        # the drawn line decides, as with no network -- except for a strict
        # reading, where a point nobody can place does not agree.
        return False if strict else drawn
    return _is_corridor(point, own, cmap, near, s)


def _is_corridor(point: Any, own: float, cmap: CorridorMap, near: list[int], s: int) -> bool:
    """Whether street ``s``, the one a lot line abuts at ``point``, is the
    corridor: a corridor line abreast of the point within
    :data:`CORRIDOR_REACH_FT` carrying its name or coinciding with it."""
    assert cmap.streets is not None
    corridor = cmap.corridor
    street, name = cmap.streets.lines[s], cmap.streets.names[s]
    foot = street.interpolate(street.project(point))
    for i in near:
        line = corridor.lines[i]
        if not _abreast(line, point, own, CORRIDOR_REACH_FT):
            continue
        if (name and name == corridor.names[i]) or line.distance(foot) <= COINCIDE_FT:
            return True
    return False


def _off_at(point: Any, own: float, cmap: CorridorMap, near: list[int]) -> bool:
    """Whether a lot line is surely OFF the corridor at ``point``: the drawn
    line is not abreast of it within :data:`REACH_FT`, a centreline runs
    beside it, and that street is not the corridor. A point nobody can place
    is not off."""
    corridor = cmap.corridor
    if cmap.streets is None:
        return False
    if any(_abreast(corridor.lines[i], point, own, REACH_FT) for i in near):
        return False
    s = _fronted(point, own, cmap.streets)
    if s is None:
        return False
    return not _is_corridor(point, own, cmap, near, s)


def off_corridor(edge: Sequence[float], cmap: CorridorMap) -> bool:
    """Whether one street lot line ``(x1, y1, x2, y2)`` is surely OFF the map.

    The reading for a per-line answer whose True RELAXES a standard -- the
    line takes the ordinary street setback instead of the corridor's. True
    when no stretch is drawn within :data:`CORRIDOR_REACH_FT` of the line, or,
    with a street network in hand, when EVERY sample point is placed on a
    street that is not the corridor and none has the drawn line abreast of
    it. Never merely "not on": a line the stretch ends part way along, or one
    with a point no centreline explains, is not off.
    """
    from shapely.geometry import LineString, Point

    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    seg = LineString([(x1, y1), (x2, y2)])
    if seg.length <= 0:
        return False
    near = cmap.corridor.near(seg, CORRIDOR_REACH_FT)
    if not near:
        return True
    own = bearing_deg(x1, y1, x2, y2)
    for k in range(1, SAMPLES + 1):
        p = Point(x1 + (x2 - x1) * k / (SAMPLES + 1), y1 + (y2 - y1) * k / (SAMPLES + 1))
        if not _off_at(p, own, cmap, near):
            return False
    return True


def off_corridor_lines(
    edges: Iterable[Sequence[object]], layer_id: str | None, maps: Sequence[Corridor]
) -> tuple[bool, ...]:
    """Per s4 edge, in order: a street line surely off EVERY tightening map
    (:data:`TIGHTENS`) that serves the lot's layer (:func:`off_corridor`).

    All False where no such map serves the layer -- nothing was read, and the
    line takes whatever the lot-level fact gave it -- and False on every edge
    that is not a street line.
    """
    edges = list(edges)
    serving = [
        m for m in maps if isinstance(m, CorridorMap) and m.condition in TIGHTENS and m.covers(layer_id)
    ]
    if not serving:
        return tuple(False for _ in edges)
    return tuple(
        len(e) >= 5
        and e[4] == STREET_CLASS
        and all(off_corridor(e, m) for m in serving)  # type: ignore[arg-type]
        for e in edges
    )


def on_line_maps(
    edges: Iterable[Sequence[object]], layer_id: str | None, maps: Sequence[Corridor], name: str
) -> tuple[bool, ...]:
    """Per s4 edge, in order: a street line on the per-line map ``name``
    (:data:`LINE_MAPS`) where it serves the lot's layer (:func:`on_corridor`,
    the liberal reading: True tightens).

    All False where no such map serves the layer or the snapshot does not
    hold it, and False on every edge that is not a street line.
    """
    edges = list(edges)
    serving = [m for m in maps if isinstance(m, CorridorMap) and m.condition == name and m.covers(layer_id)]
    if not serving:
        return tuple(False for _ in edges)
    return tuple(
        len(e) >= 5
        and e[4] == STREET_CLASS
        and any(on_corridor(e, m) for m in serving)  # type: ignore[arg-type]
        for e in edges
    )


def on_corridor(edge: Sequence[float], cmap: CorridorMap, *, strict: bool = False) -> bool:
    """Whether one street lot line ``(x1, y1, x2, y2)`` abuts a corridor.

    At least :data:`MIN_SHARE` of the line's sample points have to agree
    (:data:`EVERY_SHARE`, by the street reading only, when ``strict``). A
    sample may agree with a different corridor line than its neighbour: a
    corridor is drawn as many segments, and a lot line can span the join.
    """
    from shapely.geometry import LineString, Point

    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    seg = LineString([(x1, y1), (x2, y2)])
    if seg.length <= 0:
        return False
    reach = REACH_FT if cmap.streets is None else CORRIDOR_REACH_FT
    near = cmap.corridor.near(seg, reach)
    if not near:
        return False
    own = bearing_deg(x1, y1, x2, y2)
    hits = 0
    for k in range(1, SAMPLES + 1):
        p = Point(x1 + (x2 - x1) * k / (SAMPLES + 1), y1 + (y2 - y1) * k / (SAMPLES + 1))
        if _on_at(p, own, cmap, near, strict):
            hits += 1
    return hits / SAMPLES >= (EVERY_SHARE if strict else MIN_SHARE)


def observed_corridors(
    edges: Iterable[Sequence[object]],
    layer_id: str | None,
    maps: Sequence[Corridor],
    *,
    zone: object = None,
    lot: Any = None,
) -> dict[str, bool]:
    """The corridor facts for one lot, as ``configure`` takes them.

    ``edges`` is s4's ``edges_json`` decoded (``[x1, y1, x2, y2, cls]``). A
    fact is present only for a map that serves the lot's layer, and only
    when the lot has edges: True when any street line is on the corridor,
    else False. A map's :data:`EVERY_STREET` partner is answered beside it
    only with a street network and at least one street line: True when
    every street line is on the corridor by the strict reading, else False.

    A :class:`NamedCorridor` answers only lots of its zones (``zone``, the
    lot's map code), from its street lines and, failing those, the zoning
    block the lot's shape (``lot``: geometry or WKB) lies in; where it cannot
    say, the fact is left out.
    """
    edges = [e for e in edges]
    if not edges:
        return {}
    street = [e for e in edges if len(e) >= 5 and e[4] == STREET_CLASS]
    out: dict[str, bool] = {}
    for cmap in maps:
        if not cmap.covers(layer_id) or cmap.condition in LINE_ONLY:
            continue
        if isinstance(cmap, NamedCorridor):
            if zone is None or str(zone) not in cmap.spec.zones:
                continue
            got = cmap.answer(street, lot)
            if got is not None:
                out[cmap.condition] = out.get(cmap.condition, False) or got
            continue
        hit = any(on_corridor(e, cmap) for e in street)  # type: ignore[arg-type]
        out[cmap.condition] = out.get(cmap.condition, False) or hit
        every = EVERY_STREET.get(cmap.condition)
        if every and street and cmap.streets is not None:
            out[every] = all(on_corridor(e, cmap, strict=True) for e in street)  # type: ignore[arg-type]
    return out
