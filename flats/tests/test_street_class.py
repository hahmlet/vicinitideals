"""local_street from a city's TSP map: two sources for local, one for not.

The fact switches a looser number on (Milwaukie's 12 ft driveway apron,
Villebois's 12 ft front yard), so True is the expensive answer: it needs the
city's map and Metro's street type to agree, on every street line of the
lot. False -- a collector or an arterial on every line -- keeps the base
every encoding already uses, and needs the map alone.
"""

from __future__ import annotations

import json

from shapely.geometry import LineString, Point

from flats.geom.street_class import (
    CLASS_MAPS,
    LOCAL_STREET,
    build,
    class_kind,
    edge_class,
    observed_local_street,
)
from flats.ingest.quadfit import OBSERVABLE, observed_facts, with_local_street
from flats.rules.conditions import CONDITIONS

MILWAUKIE = "or/clackamas/milwaukie"

# Main St runs east along y=0; Oak Ave runs north along x=400.
MAIN = LineString([(-200, 0), (400, 0)])
OAK = LineString([(400, -200), (400, 400)])


def cmap(main_kind: str = "local", oak_kind: str = "other", main_type: int = 1500, oak_type: int = 1450):
    return build(
        [MILWAUKIE],
        [MAIN, OAK],
        [main_kind, oak_kind],
        ["SE MAIN ST", "SE OAK AVE"],
        [MAIN, OAK],
        ["SE MAIN ST", "SE OAK AVE"],
        [main_type, oak_type],
    )


# Street lines 20 ft back from the centreline, as a lot line sits.
ON_MAIN = [100.0, 20.0, 200.0, 20.0, "F"]
ON_OAK = [380.0, 100.0, 380.0, 200.0, "F"]
SIDE = [100.0, 20.0, 100.0, 120.0, "S"]


def test_a_lot_on_a_local_street_is_on_a_local_street() -> None:
    m = cmap()
    assert edge_class(ON_MAIN, m) == "local"
    assert observed_local_street([ON_MAIN, SIDE], MILWAUKIE, [m]) == {LOCAL_STREET: True}


def test_a_lot_on_a_collector_is_not() -> None:
    m = cmap()
    assert edge_class(ON_OAK, m) == "other"
    assert observed_local_street([ON_OAK, SIDE], MILWAUKIE, [m]) == {LOCAL_STREET: False}


def test_a_corner_of_a_local_and_a_collector_is_left_unasked() -> None:
    assert observed_local_street([ON_MAIN, ON_OAK], MILWAUKIE, [cmap()]) == {}


def test_local_needs_metros_street_type_to_agree() -> None:
    # The city map says local, Metro types the street a neighbourhood
    # collector: a TSP newer than the plan in force would pass this lot.
    m = cmap(main_type=1450)
    assert edge_class(ON_MAIN, m) == ""
    assert observed_local_street([ON_MAIN], MILWAUKIE, [m]) == {}
    # Not local needs no agreement: it is the stricter answer.
    assert observed_local_street([ON_OAK], MILWAUKIE, [cmap(oak_type=1500)]) == {LOCAL_STREET: False}


def test_a_class_the_code_does_not_settle_reads_as_unknown() -> None:
    spec = CLASS_MAPS["street_class_milwaukie"]
    assert class_kind("Local Street", spec) == "local"
    assert class_kind("Collector", spec) == "other"
    assert class_kind("Through Movement Priority Arterial", spec) == "other"
    for value in ("Neighborhood Routes", "Proposed Local", "", None):
        assert class_kind(value, spec) == ""
    assert observed_local_street([ON_MAIN], MILWAUKIE, [cmap(main_kind="")]) == {}
    wilsonville = CLASS_MAPS["street_class_wilsonville"]
    assert class_kind("Minor Arterial", wilsonville) == "other"


def test_wilsonvilles_tsp_map_never_calls_a_villebois_street_local() -> None:
    # Villebois's Collector Avenues are the master plan's (Figure 7), which
    # draws Minor Collectors on streets the TSP map calls Local Street: the
    # TSP map can say a street is a collector, never that it is not one.
    wilsonville = CLASS_MAPS["street_class_wilsonville"]
    assert not wilsonville.local
    assert class_kind("Local Street", wilsonville) == ""
    assert class_kind("Collector", wilsonville) == "other"


def test_a_line_no_street_runs_beside_is_unread() -> None:
    far = [100.0, 300.0, 200.0, 300.0, "F"]
    assert edge_class(far, cmap()) == ""
    assert observed_local_street([far], MILWAUKIE, [cmap()]) == {}


def test_only_where_a_map_serves_the_lot() -> None:
    assert observed_local_street([ON_MAIN], "or/clackamas/oregon-city", [cmap()]) == {}
    assert observed_local_street([SIDE], MILWAUKIE, [cmap()]) == {}
    assert observed_local_street([], MILWAUKIE, [cmap()]) == {}


def test_the_bridge_carries_the_answer_into_the_facts(monkeypatch, tmp_path) -> None:
    import flats.ingest.quadfit as bridge

    monkeypatch.setattr(bridge, "load_class_maps", lambda sources: (cmap(),))
    rows = [
        {"TLID": "local", "jurisdiction": "milwaukie", "edges_json": json.dumps([ON_MAIN, SIDE])},
        {"TLID": "collector", "jurisdiction": "milwaukie", "edges_json": json.dumps([ON_OAK])},
        {"TLID": "corner", "jurisdiction": "milwaukie", "edges_json": json.dumps([ON_MAIN, ON_OAK])},
        {"TLID": "elsewhere", "jurisdiction": "gresham", "edges_json": json.dumps([ON_MAIN])},
    ]
    assert with_local_street(rows, tmp_path) == 2
    got = {r["TLID"]: r for r in rows}
    assert observed_facts(got["local"])[LOCAL_STREET] is True
    assert observed_facts(got["collector"])[LOCAL_STREET] is False
    assert LOCAL_STREET not in observed_facts(got["corner"])
    assert LOCAL_STREET not in observed_facts(got["elsewhere"])
    assert with_local_street(rows, None) == 0


def test_the_fact_is_observable_and_still_assumes_nothing() -> None:
    assert LOCAL_STREET in OBSERVABLE
    assert CONDITIONS[LOCAL_STREET].assume is None


# --- which street a lowest-class corner lot's driveway uses (41(i)) --------

def ranked(main: int | None = 0, oak: int | None = 1):
    return build(
        [MILWAUKIE],
        [MAIN, OAK],
        ["local", "other"],
        ["SE MAIN ST", "SE OAK AVE"],
        [MAIN, OAK],
        ["SE MAIN ST", "SE OAK AVE"],
        [1500, 1450],
        [main, oak],
    )


def corner(main: int | None, oak: int | None):
    """A corner lot on Main (front) and Oak, its lines ranked."""
    from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg

    def edge(x1, y1, x2, y2, cls, rank=None):
        return Edge(
            x1, y1, x2, y2, length_ft=((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5,
            bearing_deg=bearing_deg(x1, y1, x2, y2), cls=cls, street_rank=rank,
        )

    lines = (
        edge(280, 20, 380, 20, EdgeClass.front, main),
        edge(380, 20, 380, 120, EdgeClass.front, oak),
        edge(380, 120, 280, 120, EdgeClass.rear),
        edge(280, 120, 280, 20, EdgeClass.side),
    )
    bearings = (lines[0].bearing_deg, lines[1].bearing_deg)
    return LotEdges(Tier.corner, lines, bearings, 200.0, 1.0), bearings


def access(value: str = "lowest_class"):
    from flats.rules.resolver import Resolved, ZoneResolution

    held = Resolved("corner_access_street", value, None, None, "or/clackamas/milwaukie", "defaults")  # type: ignore[arg-type]
    return ZoneResolution("milwaukie", "R-5", None, {"corner_access_street": held})  # type: ignore[arg-type]


def test_the_map_ranks_each_street_line() -> None:
    from flats.geom.street_class import edge_rank, street_ranks

    m = ranked()
    assert edge_rank(ON_MAIN, m) == 0
    assert edge_rank(ON_OAK, m) == 1
    assert street_ranks([ON_MAIN, ON_OAK, SIDE], MILWAUKIE, [m]) == [0, 1, None]
    assert street_ranks([ON_MAIN], "or/clackamas/oregon-city", [m]) == [None]
    assert street_ranks([ON_MAIN], MILWAUKIE, [ranked(main=None)]) == [None]
    spec = CLASS_MAPS["street_class_milwaukie"]
    assert spec.rank["Local Street"] < spec.rank["Neighborhood Routes"] < spec.rank["Collector"] < spec.rank["Arterial"]
    assert "Proposed Local" not in spec.rank


def test_every_ranking_map_starts_local_at_zero_and_ranks_no_proposal() -> None:
    from flats.geom.street_class import PRIVATE_RANK, class_rank
    from flats.ingest.sources import load_pipeline

    datasets = load_pipeline().datasets
    for key, spec in CLASS_MAPS.items():
        # A spec reading another's layer (street_row_milwaukie) names it.
        source = spec.dataset or key
        if spec.traced:
            # A picture traced into the repository (Happy Valley's TSP
            # Figure 8-3) names the places it serves itself.
            from flats.rules.loader import AREAS_ROOT

            assert spec.serves and (AREAS_ROOT / spec.traced).is_file(), key
        else:
            assert source in datasets and datasets[source].serves, key
        if spec.every_line is not None:
            # A route map: every line drawn ranks the same.
            assert spec.every_line == 0 and not spec.rank, key
            continue
        # A private street (Tigard's PRIVATE) sits below the public classes.
        public = [r for r in spec.rank.values() if r != PRIVATE_RANK]
        lowest = min([*public, *([] if spec.unlisted is None else [spec.unlisted])])
        assert lowest == 0, key
        assert not any("Proposed" in v for v in spec.rank), key
    beaverton = CLASS_MAPS["street_class_beaverton"]
    # Coded domains arrive as numbers or strings alike.
    assert class_rank(9, beaverton) == class_rank("9", beaverton) == 0
    assert class_rank("4", beaverton) is None  # Proposed Arterial
    west_linn = CLASS_MAPS["street_class_west_linn"]
    assert class_rank(10, west_linn) is None and class_rank(11, west_linn) is None
    washington = CLASS_MAPS["street_class_washington"]
    assert washington.unlisted == 0 and class_rank(5, washington) == 1  # Neighborhood Route
    assert class_rank(40, washington) is None  # Proposed Collector


def unlisted_map(
    oak: int | None = 2,
    main_type: int = 1500,
    osm: tuple[str, ...] | None = ("residential",),
):
    """Washington County's shape of map: Oak drawn (ranked ``oak``), Main
    not drawn at all, Metro typing Main ``main_type``, OpenStreetMap drawing
    a road along Main of each class in ``osm`` (None: no OpenStreetMap)."""
    return build(
        ["or/washington/_unincorporated"],
        [OAK],
        [""],
        [""],
        [MAIN, OAK],
        ["SE MAIN ST", "SE OAK AVE"],
        [main_type, 1450],
        [oak],
        unlisted=0,
        osm=[MAIN] * len(osm) if osm else (),
        osm_classes=osm or (),
    )


def test_a_street_the_map_leaves_out_is_local_only_where_metro_says_so() -> None:
    from flats.geom.street_class import edge_rank

    m = unlisted_map()
    assert edge_rank(ON_OAK, m) == 2
    assert edge_rank(ON_MAIN, m) == 0
    # Metro calls Main something busier: the absence alone ranks nothing.
    assert edge_rank(ON_MAIN, unlisted_map(main_type=1450)) is None
    # A drawn street of no rank (a proposal) is not read as undrawn.
    assert edge_rank(ON_OAK, unlisted_map(oak=None)) is None
    # A line no street runs beside stays unread.
    assert edge_rank([100.0, 900.0, 200.0, 900.0, "F"], m) is None
    # Every other map: an undrawn street is unread.
    no_unlisted = build(["x"], [OAK], [""], [""], [MAIN, OAK], ["", ""], [1500, 1450], [2])
    assert edge_rank(ON_MAIN, no_unlisted) is None


def test_a_street_the_map_leaves_out_is_quiet_only_where_openstreetmap_agrees() -> None:
    """Steph 2026-10-09, "yes, when both agree": Metro AND OpenStreetMap."""
    from flats.geom.street_class import edge_rank

    assert edge_rank(ON_MAIN, unlisted_map(osm=("residential",))) == 0
    assert edge_rank(ON_MAIN, unlisted_map(osm=("living_street",))) == 0
    # A busier class beside the line, alone or with a residential one.
    for busier in ("unclassified", "tertiary", "secondary", "primary"):
        assert edge_rank(ON_MAIN, unlisted_map(osm=(busier,))) is None
        assert edge_rank(ON_MAIN, unlisted_map(osm=("residential", busier))) is None
    # A service road never agrees alone, and is ignored beside a residential one.
    assert edge_rank(ON_MAIN, unlisted_map(osm=("service",))) is None
    assert edge_rank(ON_MAIN, unlisted_map(osm=("residential", "service"))) == 0
    # No OpenStreetMap road there, or none in the snapshot: a silent source.
    assert edge_rank(ON_MAIN, unlisted_map(osm=None)) is None
    # Metro disagreeing keeps it unranked whatever OpenStreetMap says.
    assert edge_rank(ON_MAIN, unlisted_map(main_type=1450)) is None
    # A drawn street's own rank never asks OpenStreetMap.
    assert edge_rank(ON_OAK, unlisted_map(osm=None)) == 2


def test_a_point_beside_the_joint_of_two_pieces_takes_the_class_both_carry() -> None:
    """OpenStreetMap cuts a street where it bends, and a point outside the bend
    is past the drawn end of both pieces (1S123DD10400, SW Garden Ln; FOLLOWUPS
    596). Both residential: agreed. Anything else there: not."""
    from dataclasses import replace as _replace

    from flats.geom.corridor import Lines
    from flats.geom.street_class import _osm_agrees, _samples

    base = unlisted_map(osm=("residential",))
    y = base.streets.lines[0].coords[0][1]
    own = _samples(ON_MAIN)[1]
    x = (ON_MAIN[0] + ON_MAIN[2]) / 2
    side = 1.0 if ON_MAIN[1] > y else -1.0  # the lot's side of the street
    joint = (x, y)
    west = LineString([joint, (x - 300, y - side * 26)])  # bends away from the lot both ways
    east = LineString([(x + 300, y - side * 26), joint])
    here = Point(x + 0.5, ON_MAIN[1])
    main = next(i for i, line in enumerate(base.streets.lines) if line.distance(Point(x, y)) < 1)

    def agrees(*pieces: tuple[LineString, str]) -> bool:
        m = _replace(base, osm=Lines.build([g for g, _ in pieces]), osm_classes=tuple(c for _, c in pieces))
        return _osm_agrees([here], own, [main], m)

    assert agrees((west, "residential"), (east, "residential"))
    assert agrees((west, "residential"), (east, "living_street"))
    # A service road at the joint is no piece of the street, on either side of the answer.
    assert agrees((west, "residential"), (east, "residential"), (west, "service"))
    assert not agrees((west, "residential"), (east, "service"))
    # They differ, or one of them has nothing drawn: the stricter.
    for busier in ("unclassified", "tertiary", "primary"):
        assert not agrees((west, "residential"), (east, busier))
        assert not agrees((west, "residential"), (east, "residential"), (east, busier))
    assert not agrees((west, "residential"))
    # Two ends that do not meet, and a side street off the joint, are not one street going on.
    apart = LineString([(x + 306, y - side * 26), (x + 6, y)])
    assert not agrees((LineString([(x - 6, y), (x - 300, y - side * 26)]), "residential"), (apart, "tertiary"))
    assert not agrees((west, "residential"), (LineString([joint, (x, y - side * 300)]), "residential"))
    # Beside a drawn piece, the joint is not asked.
    assert agrees((LineString([(x - 300, y), (x + 300, y)]), "residential"), (east, "tertiary"))


def test_the_loader_keeps_metros_whole_file_and_reads_the_snapshots_openstreetmap(tmp_path) -> None:
    """The washington map's rank is not clipped to its classified roads, and
    the OpenStreetMap roads come from the snapshot's own copy."""
    import json as _json

    from shapely.geometry import mapping

    from flats.geom.street_class import OSM_ROADS_KEY, load_class_maps
    from flats.ingest.sources import load_pipeline

    def write(name: str, features: list[dict]) -> None:
        (tmp_path / f"{name}.geojson").write_text(
            _json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8"
        )

    far = LineString([(0, 50_000), (600, 50_000)])  # 50,000 ft from any classified road
    write("street_class_washington", [
        {"type": "Feature", "geometry": mapping(OAK), "properties": {"FClass2": "4"}},
    ])
    write("rlis_streets", [
        {"type": "Feature", "geometry": mapping(far), "properties": {"STREETNAME": "FAR", "TYPE": 1500}},
    ])
    with_osm = load_pipeline()
    assert OSM_ROADS_KEY in with_osm.datasets
    assert with_osm.datasets[OSM_ROADS_KEY].native_srid == 4326
    for case in ("without", "with"):
        if case == "with":
            write(OSM_ROADS_KEY, [
                {"type": "Feature", "geometry": mapping(far), "properties": {"fclass": "residential"}},
            ])
        # A traced map (Tualatin's) loads from the repo whatever the snapshot.
        (washington,) = [
            m for m in load_class_maps(tmp_path, with_osm) if m.unlisted == 0 and m.key == "street_class_washington"
        ]
        assert len(washington.streets.lines) == 1  # far from the zone, kept
        assert (washington.osm is not None) is (case == "with")
        edge = [100.0, 50_000.0, 200.0, 50_000.0, "F"]
        from flats.geom.street_class import edge_rank

        assert edge_rank(edge, washington) == (0 if case == "with" else None)


def test_a_quiet_front_sends_the_driveway_to_the_front() -> None:
    from flats.geom.corner import name_front
    from flats.geom.street_class import FRONT_ACCESS, measured_access
    from flats.score.paper import side_street_fed

    edges, (main, oak) = corner(main=0, oak=2)
    rules = access()
    got = measured_access(rules, name_front(edges, main), main)
    assert got.get("corner_access_street") == FRONT_ACCESS
    assert got.values["corner_access_street"].shadowed == "lowest_class"
    assert side_street_fed(rules, None, True) and not side_street_fed(got, None, True)
    # The busy street named the front: the quiet side street serves.
    assert measured_access(rules, name_front(edges, oak), oak) is rules


def test_anything_short_of_a_measured_quieter_front_changes_nothing() -> None:
    from flats.geom.corner import name_front
    from flats.geom.street_class import measured_access

    for main, oak in ((1, 1), (2, 0), (None, 2), (0, None)):
        edges, (front, _) = corner(main, oak)
        rules = access()
        assert measured_access(rules, name_front(edges, front), front) is rules
    edges, (front, _) = corner(0, 2)
    rules = access()
    assert measured_access(rules, edges, None) is rules  # no front named
    assert measured_access(rules, None, front) is rules
    for value in ("any", "side"):
        other = access(value)
        assert measured_access(other, name_front(edges, front), front) is other


def test_each_plans_access_street_is_recorded_with_why() -> None:
    from flats.geom.corner import name_front
    from flats.geom.street_class import access_record, measured_access

    def record(main, oak, front_index, value="lowest_class"):
        edges, bearings = corner(main, oak)
        front = bearings[front_index]
        rules = access(value)
        named = name_front(edges, front)
        return access_record(rules, measured_access(rules, named, front), named, front)

    assert record(0, 2, 0)["access"] == "front" and record(0, 2, 0)["why"] == "front_quieter"
    assert record(2, 0, 0)["access"] == "side" and record(2, 0, 0)["why"] == "side_quieter_or_equal"
    for main, oak in ((None, 2), (0, None)):
        got = record(main, oak, 0)
        assert (got["access"], got["why"]) == ("side", "rank_missing")
    assert record(0, 2, 0, "side")["why"] == "code_names_street"
    edges, (front, _) = corner(0, 2)
    none = access_record(access(), access(), edges, None)
    assert (none["access"], none["why"], none["front_deg"]) == ("side", "no_front_named", None)


def test_a_street_class_nobody_measured_is_tried_both_ways() -> None:
    from flats.geom.corner import name_front
    from flats.geom.street_class import FRONT_ACCESS, unknown_access

    for main, oak in ((None, 2), (0, None), (None, None)):
        edges, (front, _) = corner(main, oak)
        rules = access()
        other = unknown_access(rules, name_front(edges, front), front)
        assert other is not None and other.get("corner_access_street") == FRONT_ACCESS
    # Both measured, or a code that names the street: nothing to try the other way.
    for main, oak in ((0, 2), (2, 0), (1, 1)):
        edges, (front, _) = corner(main, oak)
        assert unknown_access(access(), name_front(edges, front), front) is None
    edges, (front, _) = corner(None, 2)
    assert unknown_access(access(), edges, None) is None
    assert unknown_access(access(), None, front) is None
    for value in ("any", "side"):
        assert unknown_access(access(value), name_front(edges, front), front) is None


def test_a_settled_access_is_the_same_whatever_the_missing_class() -> None:
    """Where the ranks held already send the driveway to the side street, no
    class of the unranked lines sends it to the front (1S2E15DA  -02700: front
    3 and none, side 0)."""
    import itertools
    from types import SimpleNamespace

    from flats.geom.edges import EdgeClass
    from flats.geom.street_class import PRIVATE_RANK, access_settled, measured_access

    classes = range(PRIVATE_RANK, 6)
    rules = access()

    def lot(front, side):
        lines = [(EdgeClass.front, r) for r in front] + [(EdgeClass.street_side, r) for r in side]
        return SimpleNamespace(edges=[SimpleNamespace(cls=c, street_rank=r, bearing_deg=0.0) for c, r in lines])

    def filled(ranks):
        return itertools.product(*[(r,) if r is not None else classes for r in ranks])

    held = (None, PRIVATE_RANK, 0, 2, 5)
    for front in itertools.product(held, repeat=2):
        for side in itertools.product(held, repeat=2):
            served = {
                measured_access(rules, lot(f, s), 0.0) is rules for f in filled(front) for s in filled(side)
            }
            settled = access_settled(lot(front, side), 0.0)
            assert not settled or served == {True}, (front, side)
    assert access_settled(lot((3, None), (0,)), 0.0)
    assert not access_settled(lot((None,), (0,)), 0.0)  # a private street ranks below a local one
    assert not access_settled(lot((3,), (None,)), 0.0)


def test_the_bridge_carries_the_ranks_onto_the_lot_lines(monkeypatch, tmp_path) -> None:
    import flats.ingest.quadfit as bridge

    monkeypatch.setattr(bridge, "load_class_maps", lambda sources: (ranked(),))
    row = {
        "TLID": "corner", "jurisdiction": "milwaukie", "tier": "A",
        "edges_json": json.dumps([ON_MAIN, ON_OAK, SIDE]), "front_bearings_json": "[90.0, 0.0]",
    }
    with_local_street([row], tmp_path)
    assert json.loads(row["street_ranks_json"]) == [0, 1, None]
    edges = bridge.lot_edges(row)
    assert [e.street_rank for e in edges.edges] == [0, 1, None]
    # A row with no ranks (no map) ranks nothing.
    del row["street_ranks_json"]
    assert all(e.street_rank is None for e in bridge.lot_edges(row).edges)


def test_milwaukie_dedication_reads_only_the_citys_own_streets() -> None:
    """MMC 19.708.1.D.1 sends county and ODOT streets to their own standards
    (not held), so the dedication's class map keeps JURISDIC MILWAUKIE lines
    only, read off the same layer as street_class_milwaukie."""
    from flats.geom.street_class import _kept, class_rank

    spec = CLASS_MAPS["street_row_milwaukie"]
    assert spec.dataset == "street_class_milwaukie" and not spec.access
    assert _kept({"JURISDIC": "MILWAUKIE"}, spec)
    assert not any(_kept({"JURISDIC": j}, spec) for j in ("COUNTY", "STATE", "JOINT", "Portland", None))
    assert class_rank("Local Street", spec) == 0 and class_rank("Proposed Local", spec) is None
    # A route map ranks every line it draws the same, whatever its class.
    truck = CLASS_MAPS["street_route_milwaukie_truck"]
    assert class_rank("Truck Access Street", truck) == class_rank(None, truck) == 0
    assert _kept({}, truck)


def test_a_footpath_sends_the_driveway_to_the_real_street_whatever_its_class() -> None:
    """Steph 2026-12-28: a public footpath is never a way in for a car, and no
    traffic map gives it a class (1S2E02BB  -04800)."""
    from flats.geom.corner import name_front
    from flats.geom.edges import FOOT_RANK
    from flats.geom.street_class import FRONT_ACCESS, access_record, access_settled, measured_access, unknown_access

    rules = access()
    for real in (None, 0, 2, 5):
        # The street named the front: the car comes in off it, read or not.
        edges, (front, _) = corner(real, FOOT_RANK)
        named = name_front(edges, front)
        assert measured_access(rules, named, front).get("corner_access_street") == FRONT_ACCESS
        assert unknown_access(rules, named, front) is None
        assert not access_settled(named, front)
        # The path named the front: the side street takes it.
        edges, (_, side) = corner(real, FOOT_RANK)
        named = name_front(edges, side)
        got = measured_access(rules, named, side)
        assert got is rules and unknown_access(rules, named, side) is None
        assert access_settled(named, side)
        assert access_record(rules, got, named, side)["why"] != "rank_missing"
