"""Which lot line is the front, and how much to trust the answer.

Setbacks are written per edge — front, side, rear — so the envelope cannot be
computed until each edge has a name. Nothing in the assessor data says which
line faces the street, so it is inferred: simplify the boundary to merge
collinear vertices, then measure each edge's midpoint to the nearest street
centerline. Close enough is frontage. Edges roughly parallel to a frontage
bearing are rear; everything else is side.

Alongside the classification comes a confidence tier, because the inference is
much safer on a rectangular interior lot than on a flag lot with a driveway
pole. The tier does not decide anything on its own — it selects how
conservative the envelope construction should be, and it travels with the
result so a reviewer knows what they are looking at.

**A lot with no street found is still a lot.** The predecessor pipeline dropped
those from its headline numbers, which is exactly the failure this project
exists to prevent: no street centerline nearby can mean landlocked, or it can
mean the street layer has a gap. One of those is a real exclusion and the other
is a data bug, and they are indistinguishable from here. So the lot keeps a
conservative envelope and carries :attr:`LotEdges.landlocked`, and the verdict
is somebody else's decision downstream.

**An alley is not a street, and the line on it is still a rear or a side.**
Eleven of the fourteen codes read for this say so outright, and every setback
table is written for the street. So an alley centerline never makes a front;
the edge on it keeps the orientation class its bearing gives it -- rear where it
runs with the frontage, side where it does not -- and carries
:attr:`Edge.alley` beside that class, because the codes carve that one line
out. Portland 33.110.220.D.9 waives the "side, rear, or garage entrance setback
... from a lot line abutting an alley"; the rear half of that is a rule about
the rear line and rides on the rear setback, and the side half is a rule about
ONE of the two side lines, which is why the flag is on the edge and not on the
lot. :meth:`LotEdges.alley_facts` reports the same three facts the quadfit
bridge (:mod:`flats.geom.alley`) does -- ``abuts_alley``, ``alley_at_rear``,
``alley_at_side`` -- so the edge the rules resolve on is the edge the envelope
cuts. A lot whose only public way is the alley takes it as frontage, as
quadfit's s4 does, so that a lot on a public way is not called landlocked; such
a lot owes its front setback to the alley and reports no alley facts.
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np
import shapely
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

#: An edge within this of a frontage bearing is the opposite lot line, not a side.
PARALLEL_TOL_DEG = 30.0
#: Frontage bearings closer than this are the same street direction.
BEARING_CLUSTER_TOL_DEG = 20.0
#: Area over convex-hull area below which a lot is treated as irregular.
CONVEXITY_IRREGULAR = 0.80
#: More boundary segments than a plausible platted lot has.
MAX_EDGES_REGULAR = 10
#: Inward buffer that collapses a flag lot's access pole (poles run ~15 ft).
POLE_TEST_BUFFER_FT = -7.5
#: Boundary segments shorter than this are survey noise, not lot lines.
MIN_EDGE_FT = 1.0


#: :attr:`Edge.street_rank` of a street line only a public footpath makes one
#: (s4 ``street_kind_json`` ``path``): above every class of every map, so that
#: whatever sends the car to the quieter street sends it to the other one.
#: Nobody drives in off a footpath, and no traffic map gives it a class
#: (rulings.yaml ``2026-12-28-footpath-is-nothing``).
FOOT_RANK = 99


class EdgeClass(str, enum.Enum):
    """Which setback governs an edge."""

    front = "front"
    rear = "rear"
    side = "side"
    #: The second street on a corner lot whose front the code has named
    #: (:func:`flats.geom.corner.name_front`). Takes the street-side setback,
    #: or the front setback where the code states none. Never produced by
    #: geometry alone: until a front is named every street edge is a front.
    street_side = "street_side"


class Tier(str, enum.Enum):
    """How much the frontage inference can be trusted for this shape."""

    #: Near-convex, one street direction. The per-edge envelope is reliable.
    clean = "clean"
    #: Two or more street directions — a corner. Which line is legally the
    #: front is unknowable from geometry, so the envelope takes the stricter
    #: of front and street-side on every street edge.
    corner = "corner"
    #: Concave, many-sided, or flag-shaped. Per-edge strips are not trustworthy,
    #: so the envelope falls back to a uniform inward buffer at the largest
    #: setback — strictly smaller than the real one.
    irregular = "irregular"
    #: No street centerline within reach. May be landlocked, may be a hole in
    #: the street data. Kept, flagged, and routed to review.
    landlocked = "landlocked"


@dataclass(frozen=True, slots=True)
class Edge:
    """One boundary segment and the setback class it takes."""

    x1: float
    y1: float
    x2: float
    y2: float
    length_ft: float
    bearing_deg: float
    cls: EdgeClass
    #: The line abuts an alley. Orthogonal to ``cls``: an alley edge is still
    #: rear or side by its bearing, and the flag is what lets a setback table
    #: carve that one line out (Portland waives the side and rear setback from
    #: it). Never set on a front -- an alley is not a street.
    alley: bool = False
    #: Where along an alley edge the alley really runs: quadfit s4's
    #: ``alley_cover_json`` for this edge, one ``1`` / ``0`` per ray from
    #: the first point (:func:`flats.geom.alley.cover_stretches`). The empty
    #: string where s4 recorded none (nothing measured the stretch, so none
    #: of it is vouched for). None where the edge came from a classifier
    #: that measures no stretch (:func:`classify`, a midpoint test): the
    #: flag then stands for the line as it did before 2026-09-28.
    cover: str | None = None
    #: A street line read surely OFF every Map 130-1 stretch
    #: (:func:`flats.geom.corridor.off_corridor`). Orthogonal to ``cls`` as
    #: ``alley`` is: it lets the zone's setback for a street line off the
    #: corridor (``setback_street_off_corridor_ft``) reach this one line while
    #: a line on Division keeps the corridor's 10 ft. False -- the default,
    #: and the answer wherever nothing read the line -- leaves the line on
    #: its class's number.
    off_corridor: bool = False
    #: A street line read ON a scenic corridor
    #: (:func:`flats.geom.corridor.on_line_maps`, Portland's Scenic Corridors
    #: layer; PCC 33.480.040.B.2.a). It carries the scenic corridor setback
    #: (``setback_scenic_corridor_ft``) to this one line, as the larger of it
    #: and whatever the line already takes. True tightens, so the reading is
    #: the liberal one; False -- the default, and the answer wherever the map
    #: was not read -- adds nothing.
    on_scenic: bool = False
    #: A street line read surely clear of every zone the code's
    #: across-the-street setback names -- every ray across the street found
    #: a lot of this city in a zone on the ``false_for`` side
    #: (:func:`flats.geom.neighbour.street_lines_clear`). With
    #: ``off_corridor`` it lets the zone's plain street setback
    #: (``setback_street_across_nonresidential_ft``) reach this one line.
    #: False -- the default, and the answer wherever nothing read the line --
    #: keeps the across-the-street number.
    across_clear: bool = False
    #: The functional class of the street this line abuts, ranked from 0
    #: (local) up in the city's own order, read off its TSP map
    #: (:func:`flats.geom.street_class.edge_rank`). None --
    #: the default, and the answer on every line that is not a street, or
    #: that no map reads -- ranks nothing.
    street_rank: int | None = None
    #: The same rank read off a map that serves a through lot's two ends and
    #: nothing else (:attr:`flats.geom.street_class.ClassSpec.through_access`,
    #: Clackamas County's road inventory): read only by
    #: :func:`flats.geom.corner.end_rank`, where :attr:`street_rank` is None.
    through_rank: int | None = None
    #: How far the street's centreline runs from this street lot line, at
    #: the narrowest point measured (:func:`flats.geom.dedication.half_width_ft`).
    #: None -- the default, and the answer where too little of the line has a
    #: centreline beside it -- is unmeasured. Negative where the centre line
    #: runs on the lot's side of the line (a tax lot drawn over the road,
    #: FOLLOWUPS 67 (b)). Read only where the lot's code asks a dedication
    #: (:func:`flats.geom.dedication.depth_ft`).
    half_width_ft: float | None = None
    #: The gap across the street from this street lot line to the first
    #: private lot of the taxlot fabric, at the narrowest ray
    #: (:func:`flats.geom.row_width.line_gap`, FOLLOWUPS 239). None -- the
    #: default, and the answer outside :data:`flats.geom.row_width.LAYERS`
    #: or where too few rays found a lot across -- is unmeasured. Read only
    #: with :attr:`half_width_ft`, as the lesser of the two
    #: (:func:`flats.geom.row_width.full_width_ft`), by a clear-vision rule
    #: sized by right-of-way width.
    row_gap_ft: float | None = None
    #: Each stretch-limited row of a named-street table whose street this
    #: line may be on, read for whether the line lies on the stretch, as
    #: ``(printed row label, True / False / None)`` pairs
    #: (:func:`flats.geom.dedication.stretch_readings`). Only a False lifts a
    #: row; a row left out, or None, holds (FOLLOWUPS 77).
    road_stretches: tuple[tuple[str, bool | None], ...] = ()
    #: The streets this line may be on, by name (:func:`flats.geom.dedication.street_key`),
    #: for a code that lists its distances by street; None where unread.
    road_names: tuple[str, ...] | None = None
    #: The named street this street lot line lies on, read off Metro's
    #: centrelines (:mod:`flats.geom.street_names`, FOLLOWUPS 147). None -- the
    #: default, and the answer where no centreline runs beside the line or
    #: nothing read it -- is unread, never a street of its own.
    street_name: str | None = None
    #: The transit the street this line abuts carries, off Metro's TriMet
    #: route lines (:mod:`flats.geom.transit_streets`): ``F`` a route flagged
    #: Frequent Service, ``T`` other routes only, ``N`` none. None -- the
    #: default, and the answer where nothing read the line or the reading was
    #: unsure -- is unread. Beaverton's primary frontage order (60.05.15.6.A.1).
    street_transit: str | None = None
    #: The street's class on each TSP map a dedication reads here, as
    #: ``(map key, class or None)`` pairs (:data:`flats.geom.dedication.BUCKETS`);
    #: a map left out, or a None, is unread.
    road_classes: tuple[tuple[str, str | None], ...] = ()
    #: The road-dedication measure read the street as a PRIVATE road or
    #: drive (:func:`flats.geom.dedication.measure`): nothing is dedicated
    #: there. False -- the default, and the answer wherever nothing read the
    #: street -- dedicates (the worst case). Distinct from ``public_road``,
    #: which relieves a bearing yard and so defaults the other way.
    road_private: bool = False
    #: The zones across this street line, spelled the way the lot's own
    #: layer screens them, where every ray across found a zone of the lot's
    #: own jurisdiction (s4 ``street_across_json``; :func:`flats.ingest.
    #: quadfit._across_zones`). None -- the default -- where any ray found
    #: none, split, stopped short or crossed into another jurisdiction:
    #: nothing is known about the land across. Read only by Oregon City's
    #: stand-in for the plan designation across the street
    #: (:meth:`flats.geom.dedication.Rule.standin`).
    across_zones: tuple[str, ...] | None = None
    #: The strip this street line gives up to the right-of-way, in feet:
    #: added to the line's setback (:meth:`flats.geom.envelope.Setbacks.for_edge`).
    dedication_ft: float = 0.0
    #: The least yard this street line takes behind its new lot line, in
    #: feet, whatever the zone's own yard: an arterial special setback
    #: (Wilsonville 4.177(.02)C.3; :meth:`flats.geom.dedication.Rule.
    #: yard_floor`). Zero -- the default -- adds nothing.
    yard_floor_ft: float = 0.0
    #: A street line on a public way -- s4's ``street_kind_json`` read
    #: ``street`` for it, not a private road or a drive. Clackamas ZDO
    #: 1005.02(L) relieves a line "abutting a public, County or state road"
    #: of its east-west separation and lets the street count toward the
    #: north one (:mod:`flats.geom.bearing`). False -- the default, and the
    #: answer wherever nothing read the way -- relieves nothing.
    public_road: bool = False
    #: A street line the doors may face where the code makes them face a
    #: street (:func:`flats.ingest.quadfit.door_bearings`). False on a line
    #: s4 read as a street only because a private road or drive runs by it
    #: (``street_kind_json`` ``drive``, ``drive_on_lot``, ``drive_off_lot``),
    #: unless the lot's code counts a private drive the lot abuts as a
    #: street a door may face (:attr:`flats.rules.model.PrivateDriveRuling.
    #: faces_doors`; FOLLOWUPS 64 round 5, fg5 #22), or no public street
    #: line touches the lot (any drive kind: Steph 2026-11-28, "If the only paved surface approaching the home is a
    #: private drive, that is the street"). True -- the default, and
    #: the answer on every line s4 recorded no kind for -- as before.
    door_street: bool = True

    @property
    def foot(self) -> bool:
        """A street line only a public footpath makes one (:data:`FOOT_RANK`):
        the code's street yards are owed on it, and no car comes in over it."""
        return self.street_rank == FOOT_RANK


@dataclass(frozen=True, slots=True)
class LotEdges:
    """The classified boundary of one lot."""

    tier: Tier
    edges: tuple[Edge, ...]
    #: Distinct street directions, widest frontage first. At most two are kept;
    #: a third street on one lot changes nothing about which rotations to try.
    front_bearings: tuple[float, ...]
    frontage_ft: float
    #: Lot area over convex-hull area. 1.0 is convex.
    convexity: float
    #: The imaginary rear lot lines quadfit s4 drew on an odd-shaped lot the
    #: screen labelled itself (Steph 2026-12-05, rulings.yaml
    #: 2026-12-05-odd-shapes-screen-decides; s4 ``rear_lines_json``): "a line
    #: 10 feet in length within the lot parallel to and at a maximum distance
    #: from the front lot line", ``(x1, y1, x2, y2)`` each. The envelope takes
    #: the rear setback from each of them too (:func:`flats.geom.envelope.buildable`).
    rear_lines: tuple[tuple[float, float, float, float], ...] = ()

    @property
    def landlocked(self) -> bool:
        return self.tier is Tier.landlocked

    def of_class(self, cls: EdgeClass) -> tuple[Edge, ...]:
        return tuple(e for e in self.edges if e.cls is cls)

    def alley_facts(self) -> dict[str, bool]:
        """The three alley site facts, as ``configure(observed=...)`` takes them.

        The same shape :func:`flats.geom.alley.observed_alley` returns from
        quadfit's edge record, produced here from this classification so a
        caller that names its own edges resolves the rules on the line it is
        about to cut. Every key is always present: a False is a measurement.
        """
        rear = any(e.alley and e.cls is EdgeClass.rear for e in self.edges)
        side = any(e.alley and e.cls is EdgeClass.side for e in self.edges)
        return {"abuts_alley": rear or side, "alley_at_rear": rear, "alley_at_side": side}


def bearing_deg(x1: float, y1: float, x2: float, y2: float) -> float:
    """Edge direction in [0, 180) — a lot line has no front and back."""
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0


def bearing_delta(a: float, b: float) -> float:
    """Smallest angle between two directions, mod 180."""
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def cluster_bearings(bearings_lengths: Iterable[tuple[float, float]]) -> list[float]:
    """Collapse frontage bearings into distinct street directions.

    Length-weighted and greedy: the longest frontage anchors a cluster and
    shorter edges join it if they point roughly the same way. Weighting by
    length keeps a two-foot jog in a curb line from registering as a second
    street.
    """
    clusters: list[list[float]] = []  # [center, total length]
    for b, ln in sorted(bearings_lengths, key=lambda t: -t[1]):
        for c in clusters:
            if bearing_delta(b, c[0]) <= BEARING_CLUSTER_TOL_DEG:
                w = c[1] + ln
                delta = b - c[0]
                if delta > 90:
                    delta -= 180
                elif delta < -90:
                    delta += 180
                c[0] = (c[0] + delta * ln / w) % 180.0
                c[1] = w
                break
        else:
            clusters.append([b, ln])
    clusters.sort(key=lambda c: -c[1])
    return [c[0] for c in clusters]


class StreetIndex:
    """Street centerlines, queryable for nearest distance.

    A lot line on a street abuts the right-of-way, so the distance from the
    line's midpoint to the centerline is a sound frontage proxy — roughly
    half the right-of-way width plus any planting strip. The taxlot layers
    do draw the right-of-way, as their own rows (Multnomah's ``-STR`` per
    quarter-section, Clackamas's ``ROADS``; quadfit's ``NOT_A_TAXLOT_RE``
    names them), and where an alley is platted as nothing at all the gap in
    the fabric is the alley — which is how its width is measured. Neither
    reaches this index: it holds centerlines only.
    """

    def __init__(self, streets: Sequence[BaseGeometry]) -> None:
        self.geoms = np.array(list(streets), dtype=object)
        self.tree = STRtree(self.geoms) if len(self.geoms) else None

    def __len__(self) -> int:
        return len(self.geoms)

    def distance(self, point: Point) -> float:
        """Distance to the nearest centerline, or infinity when there are none."""
        if self.tree is None:
            return math.inf
        return float(point.distance(self.geoms[self.tree.nearest(point)]))


def _segments(geom: BaseGeometry, simplify_tol_ft: float) -> list[tuple[float, ...]]:
    simplified = geom.simplify(simplify_tol_ft, preserve_topology=True)
    ring = list(simplified.exterior.coords)
    out = []
    for (x1, y1), (x2, y2) in zip(ring[:-1], ring[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        if length >= MIN_EDGE_FT:
            out.append((x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2)))
    return out


def _is_irregular(geom: BaseGeometry, n_edges: int) -> tuple[bool, float]:
    hull_area = geom.convex_hull.area
    convexity = geom.area / hull_area if hull_area > 0 else 0.0
    shrunk = geom.buffer(POLE_TEST_BUFFER_FT)
    parts = shapely.get_parts(shrunk) if not shrunk.is_empty else []
    total = sum(p.area for p in parts)
    # A shape that breaks into pieces none of which dominates is a body plus a
    # pole — a flag lot, whose "frontage" is a driveway.
    pole_like = len(parts) > 1 and max((p.area for p in parts), default=0) < 0.8 * total
    irregular = convexity < CONVEXITY_IRREGULAR or n_edges > MAX_EDGES_REGULAR or pole_like
    return irregular, convexity


def classify(
    lot: BaseGeometry,
    streets: StreetIndex,
    *,
    street_threshold_ft: float,
    simplify_tol_ft: float = 1.0,
    alleys: StreetIndex | None = None,
) -> LotEdges:
    """Name every edge of one lot and rate the confidence of the naming.

    ``streets`` holds street centerlines only; ``alleys`` holds the alley
    centerlines, kept apart because an alley is not a street (see the module
    docstring). An edge within ``street_threshold_ft`` of an alley and not of
    a street is flagged :attr:`Edge.alley` and classed rear or side by its
    bearing like any other. Where a street wins, the street wins: a line
    within reach of both is frontage.
    """
    segments = _segments(lot, simplify_tol_ft)
    irregular, convexity = _is_irregular(lot, len(segments))

    if not segments:
        return LotEdges(Tier.landlocked, (), (), 0.0, convexity)

    mids = [Point((x1 + x2) / 2, (y1 + y2) / 2) for x1, y1, x2, y2, _len, _b in segments]
    fronts = [streets.distance(m) <= street_threshold_ft for m in mids]
    on_alley = [
        not f and alleys is not None and alleys.distance(m) <= street_threshold_ft
        for m, f in zip(mids, fronts)
    ]

    if not any(fronts) and any(on_alley):
        # The alley is the lot's only public way, so it is the frontage -- the
        # lot is not landlocked -- and no line is carved out as an alley line.
        fronts, on_alley = on_alley, [False] * len(segments)

    if not any(fronts):
        # No street found. Every edge is a side, which is the strictest reading
        # available, and the tier records why the lot needs a human.
        edges = tuple(
            Edge(x1, y1, x2, y2, length, b, EdgeClass.side)
            for x1, y1, x2, y2, length, b in segments
        )
        return LotEdges(Tier.landlocked, edges, (), 0.0, convexity)

    front_bearings = cluster_bearings(
        [(s[5], s[4]) for s, f in zip(segments, fronts) if f]
    )
    frontage_ft = sum(s[4] for s, f in zip(segments, fronts) if f)

    edges = []
    for (x1, y1, x2, y2, length, b), is_front, is_alley in zip(segments, fronts, on_alley):
        if is_front:
            cls = EdgeClass.front
        elif any(bearing_delta(b, fb) <= PARALLEL_TOL_DEG for fb in front_bearings):
            cls = EdgeClass.rear
        else:
            cls = EdgeClass.side
        edges.append(Edge(x1, y1, x2, y2, length, b, cls, alley=is_alley))

    if irregular:
        tier = Tier.irregular
    elif len(front_bearings) >= 2:
        tier = Tier.corner
    else:
        tier = Tier.clean

    return LotEdges(
        tier=tier,
        edges=tuple(edges),
        front_bearings=tuple(round(b, 4) for b in front_bearings[:2]),
        frontage_ft=frontage_ft,
        convexity=convexity,
    )
