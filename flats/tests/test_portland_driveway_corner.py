"""Portland's driveway distance from the corner and its lowest-classified
street (PBOT TRN-10.40 D.1 Table 1 and D.6, reached from PCC 17.28.110.G;
FOLLOWUPS 227).

The figures are the stored rule's (or/multnomah/portland/trn-10.40.txt); the
measurement is :mod:`flats.geom.driveway_spacing`'s. A cross street's half
right-of-way is 30 ft in every case below.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import CLASS_MAPS, build, class_rank
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
DOC = "or/multnomah/portland/trn-10.40.txt"
TSP = "or/multnomah/portland/tsp-traffic-classifications.txt"
LS = "local_service"
TANC = "traffic_access_neighborhood_collector"
DC = "district_collector"
MCT = "major_city_traffic"
RTMCT = "major_city_traffic_regional"


def _rules() -> ds.SpacingRules:
    rules = ds.rules_for(PORTLAND)
    assert rules is not None
    return rules


def _line(n: int) -> str:
    return ProvenanceStore().quote(f"{DOC}#L{n}")


def _at(cross: str | None) -> list[tuple[float, float, str | None]]:
    """One intersection, its centreline at the frontage's start."""
    return [(0.0, 30.0, cross)]


# --- the stored text ------------------------------------------------------


def test_table_1_is_stored_as_printed() -> None:
    assert "Separation from Property Corner" in _line(44)
    assert "corner of a lot where two streets intersect" in _line(44)
    assert "Table 1" in _line(52)
    rows = {n: " ".join(_line(n).split()) for n in range(55, 61)}
    assert rows[55] == "Local Service Traffic All All 25 feet"
    assert rows[56] == "Traffic Access, Neighborhood Collector All All 50 feet"
    assert rows[57] == "District Collector All Unsignalized 50 feet"
    assert rows[58] == "District Collector All Signalized 75 feet"
    assert rows[59] == "Major City Traffic All Unsignalized 75 feet"
    assert rows[60] == "Major City Traffic All Signalized 150 feet"


def test_d6_sends_the_driveway_to_the_lowest_classified_street() -> None:
    text = _line(78)
    assert "Location on Lowest Classified Street" in text
    assert "only from the street with the lowest traffic classification" in text
    assert "Transportation System Plan" in text


def test_the_entry_holds_the_printed_figures() -> None:
    p = _rules()
    by_on = {min(r.on): r for r in p.intersections}
    # A Regional Trafficway that is also a Major City Traffic Street takes the
    # latter's rows (the TSP's own words; FOLLOWUPS 616).
    assert by_on[MCT].on == {MCT, RTMCT}
    assert {k: r.figure_ft for k, r in by_on.items()} == {LS: 25, TANC: 50, DC: 75, MCT: 150}
    # Signals are not mapped: a miss is short of the unsignalized figure.
    assert {k: r.fail_ft for k, r in by_on.items()} == {LS: 25, TANC: 50, DC: 50, MCT: 75}
    # "All" intersecting streets, measured from the lot's corner.
    assert all(r.cross == {LS, TANC, DC, MCT, RTMCT} for r in p.intersections)
    assert all(r.basis == "right_of_way_line" for r in p.intersections)
    assert not p.frontage and not p.unread and p.corner_hold is None
    assert p.lowest_only is not None and p.lowest_only.quote == f"{DOC}#L78"
    # The TSP classes every street it does not class higher Local Service:
    # the code's own words, not a map's silence (FOLLOWUPS 227, 2026-11-29).
    assert p.quiet_unlisted is None
    assert p.unlisted_default is not None and p.unlisted_default.rank == 0
    assert p.unlisted_default.quote == f"{TSP}#L175-L177"
    assert p.signals is not None and p.signals.map == "signals_portland"
    assert p.t_intersection is not None and p.t_intersection.on == {LS} and p.t_intersection.cross == {LS}


def test_the_class_words_off_the_tsp_map() -> None:
    p = _rules()
    spec = ds.spec_of(p.map)
    assert spec is CLASS_MAPS["street_class_portland"]
    words = [p.class_of_rank(r, spec) for r in sorted(set(spec.rank.values()))]
    # Local Service; Traffic Access and Neighborhood Collector (one Table 1
    # row); District Collector; Major City Traffic, alone and on a Regional
    # Trafficway too; a Regional Trafficway alone (not in Table 1: unread).
    assert words == [LS, TANC, DC, MCT, RTMCT, None]
    text = " ".join(ProvenanceStore().quote(f"{TSP}#L29-L31").split())
    assert "retain the operational characteristics of a Major City Traffic Street" in text
    for code in ("N/A", "UNK", None, "", "Proposed"):
        assert class_rank(code, spec) is None


# --- D.1 Table 1 ----------------------------------------------------------


def test_a_local_service_frontage_takes_25_ft_from_the_corner() -> None:
    p = _rules()
    # Pass: 25 ft + 30 ft half right-of-way, then the plan's 9 ft drive:
    # 64 ft (FOLLOWUPS 616; until then a 20 ft apron 5 ft in, 80 ft).
    assert ds.chain_answer(64.0, _at(LS), LS, p) == ds.CLEAR
    assert ds.chain_answer(63.0, _at(MCT), LS, p) == ds.UNREAD
    assert ds.chain_answer(20.0, _at(LS), LS, p) == ds.BLOCKED
    # A cross street the map does not read (a Regional Trafficway): the
    # same 25 ft, "All", for a pass; never a miss on its own.
    assert ds.chain_answer(80.0, _at(None), LS, p) == ds.CLEAR
    assert ds.chain_answer(20.0, _at(None), LS, p) == ds.UNREAD


def test_a_neighborhood_collector_frontage_takes_50_ft() -> None:
    p = _rules()
    assert ds.chain_answer(89.0, _at(LS), TANC, p) == ds.CLEAR
    assert ds.chain_answer(88.0, _at(LS), TANC, p) == ds.UNREAD
    assert ds.chain_answer(45.0, _at(LS), TANC, p) == ds.BLOCKED


def test_a_district_collector_clears_the_signalized_figure_and_misses_the_unsignalized() -> None:
    p = _rules()
    # 75 + 30 + 9 = 114.
    assert ds.chain_answer(114.0, _at(LS), DC, p) == ds.CLEAR
    # 60 ft from the centreline clears an unsignalized corner (50 ft), not
    # a signalized one (75 ft): signals are not mapped, so unread.
    assert ds.chain_answer(100.0, _at(LS), DC, p) == ds.UNREAD
    assert ds.chain_answer(60.0, _at(LS), DC, p) == ds.UNREAD
    # Short of 50 ft everywhere.
    assert ds.chain_answer(45.0, _at(LS), DC, p) == ds.BLOCKED


def test_a_major_city_traffic_frontage_takes_150_ft_signalized() -> None:
    p = _rules()
    # 150 + 30 + 9 = 189.
    assert ds.chain_answer(189.0, _at(LS), MCT, p) == ds.CLEAR
    assert ds.chain_answer(188.0, _at(LS), MCT, p) == ds.UNREAD
    assert ds.chain_answer(80.0, _at(LS), MCT, p) == ds.UNREAD
    assert ds.chain_answer(70.0, _at(LS), MCT, p) == ds.BLOCKED


def test_a_mid_block_frontage_clears() -> None:
    p = _rules()
    for cls in (LS, TANC, DC, MCT):
        assert ds.chain_answer(60.0, [], cls, p) == ds.CLEAR


# --- D.6 lowest classified street -----------------------------------------


def test_the_lowest_frontages() -> None:
    lo = _rules().lowest_only
    assert lo is not None
    assert ds.lowest_frontages([MCT, LS], lo) == [1]
    assert ds.lowest_frontages([DC, TANC], lo) == [1]
    assert ds.lowest_frontages([TANC, TANC], lo) == [0, 1]
    # An unread street cannot be below Local Service ...
    assert ds.lowest_frontages([None, LS], lo) == [1]
    # ... but may be below anything busier: which street is lowest is not known.
    assert ds.lowest_frontages([None, DC], lo) is None
    assert ds.lowest_frontages([None, None], lo) is None


CORNER = json.dumps(
    [
        [X0, Y0, X0 + 300, Y0, "F"],
        [X0 + 300, Y0, X0 + 300, Y0 + 300, "S"],
        [X0 + 300, Y0 + 300, X0, Y0 + 300, "R"],
        [X0, Y0 + 300, X0, Y0, "F"],
    ]
)


def _corner(monkeypatch, classes: list[str | None], answers: dict[str, str]) -> tuple[str, str]:
    it = iter(classes)
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: next(it))
    monkeypatch.setattr(ds, "chain_junctions", lambda *a, **k: [])
    monkeypatch.setattr(ds, "chain_answer", lambda length, junctions, on, rules: answers[on])
    return ds.read_lot(CORNER, [0.0, 90.0], StreetNetwork.build([], []), None, _rules())


def test_a_busier_frontage_that_clears_does_not_clear_the_lot(monkeypatch) -> None:
    answer, why = _corner(monkeypatch, [MCT, LS], {MCT: ds.CLEAR, LS: ds.BLOCKED})
    assert answer == ds.BLOCKED and "lowest-classified" in why
    answer, _ = _corner(monkeypatch, [MCT, LS], {MCT: ds.CLEAR, LS: ds.UNREAD})
    assert answer == ds.UNREAD
    answer, _ = _corner(monkeypatch, [MCT, LS], {MCT: ds.BLOCKED, LS: ds.CLEAR})
    assert answer == ds.CLEAR


def test_two_frontages_of_one_class_either_serves(monkeypatch) -> None:
    answer, _ = _corner(monkeypatch, [LS, LS], {LS: ds.CLEAR})
    assert answer == ds.CLEAR


def test_an_unread_frontage_beside_a_busier_one_holds_the_lot(monkeypatch) -> None:
    answer, why = _corner(monkeypatch, [None, DC], {DC: ds.CLEAR})
    assert answer == ds.UNREAD and "not read" in why
    # Beside a Local Service frontage the unread one cannot be lower.
    answer, _ = _corner(monkeypatch, [None, LS], {LS: ds.CLEAR})
    assert answer == ds.CLEAR


def test_only_portland_takes_the_driveway_from_the_lowest_street_alone() -> None:
    assert [k for k, r in ds.load_rules().items() if r.lowest_only is not None] == [PORTLAND]


# --- read off the map -----------------------------------------------------


def _map(front: LineString, cross: LineString, front_code: str, cross_code: str):
    spec = CLASS_MAPS["street_class_portland"]
    return build(
        [PORTLAND],
        [front, cross],
        ["", ""],
        ["SE MAIN ST", "SE 30TH AVE"],
        [front, cross],
        ["SE MAIN ST", "SE 30TH AVE"],
        [1500, 1500],
        [spec.rank[front_code], spec.rank[cross_code]],
        key="street_class_portland",
    )


def _read(w: float, front_code: str, cross_code: str = "LS") -> tuple[str, str]:
    # The lot's west line 20 ft east of the cross street's centreline, its
    # front 20 ft north of the front street's.
    edges = json.dumps(
        [
            [X0, Y0, X0 + w, Y0, "F"],
            [X0 + w, Y0, X0 + w, Y0 + 200, "S"],
            [X0 + w, Y0 + 200, X0, Y0 + 200, "R"],
            [X0, Y0 + 200, X0, Y0, "S"],
        ]
    )
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    cross = LineString(((X0 - 20, Y0 - 300), (X0 - 20, Y0 + 300)))
    network = StreetNetwork.build([front, cross], ["SE MAIN ST", "SE 30TH AVE"])
    return ds.read_lot(edges, [0.0], network, _map(front, cross, front_code, cross_code), _rules())


def test_a_lot_on_a_mapped_local_service_street() -> None:
    answer, why = _read(100.0, "LS")
    assert answer == ds.CLEAR, why
    # 20 ft of frontage, 20 to 40 ft from the cross street's centreline: a
    # driveway centreline can sit past 25 ft, but not 25 ft past the
    # right-of-way line with the apron: unread.
    answer, why = _read(20.0, "LS")
    assert answer == ds.UNREAD, why


def test_a_lot_on_a_mapped_major_city_traffic_street_near_the_corner() -> None:
    # 100 ft of frontage starting 20 ft from the cross street's centreline:
    # 150 ft signalized cannot be shown, 75 ft unsignalized can: unread.
    answer, why = _read(100.0, "MCT")
    assert answer == ds.UNREAD, why
    # 40 ft: short of 75 ft from the centreline everywhere.
    answer, why = _read(40.0, "MCT")
    assert answer == ds.BLOCKED, why


def test_a_lot_on_a_regional_trafficway_is_unread() -> None:
    answer, why = _read(400.0, "RT")
    assert answer == ds.UNREAD and "not read" in why


# --- the quieter street on the drawing ------------------------------------


def test_portland_sends_a_corner_lots_driveway_to_the_lowest_class() -> None:
    from flats.encode.load import load_trusted

    corpus = load_trusted(strict=False).rules
    for zone in ("R5", "R2.5", "RM1", "RM2"):
        resolved = corpus.resolve("or/multnomah/portland", zone)
        got = resolved.values["corner_access_street"]
        assert got.value == "lowest_class", zone
        assert got.prov.quote == f"{DOC}#L78", zone


# --- the TSP's own class for a street its map does not draw ---------------


def test_the_tsp_classes_every_other_street_local_service() -> None:
    text = " ".join(ProvenanceStore().quote(f"{TSP}#L175-L177").split())
    assert "Streets that allow motor vehicles and are not classified as Regional" in text
    assert "District Collectors, or Neighborhood Collectors are classified as Local Service Traffic Streets" in text


def _edges(w: float) -> str:
    return json.dumps(
        [
            [X0, Y0, X0 + w, Y0, "F"],
            [X0 + w, Y0, X0 + w, Y0 + 200, "S"],
            [X0 + w, Y0 + 200, X0, Y0 + 200, "R"],
            [X0, Y0 + 200, X0, Y0, "S"],
        ]
    )


def _undrawn_front(w: float, front_type: int, osm_agree: bool = False) -> tuple[str, str]:
    """The `_read` lot, its front street left off the TSP map (the cross
    street drawn Local Service), Metro typing the front street ``front_type``."""
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    cross = LineString(((X0 - 20, Y0 - 300), (X0 - 20, Y0 + 300)))
    network = StreetNetwork.build([front, cross], ["SE MAIN ST", "SE 30TH AVE"])
    spec = CLASS_MAPS["street_class_portland"]
    cmap = build(
        [PORTLAND], [cross], [""], ["SE 30TH AVE"], [front, cross], ["SE MAIN ST", "SE 30TH AVE"],
        [front_type, 1500], [spec.rank["LS"]], 0, key="street_class_portland", unlisted_osm=osm_agree,
    )
    return ds.read_lot(_edges(w), [0.0], network, cmap, _rules())


def test_a_public_local_street_the_map_leaves_out_is_local_service() -> None:
    answer, why = _undrawn_front(100.0, 1500)
    assert answer == ds.CLEAR, why


def test_a_private_road_the_map_leaves_out_is_not_a_tsp_street() -> None:
    # RLIS 1700 private road, 1800 private drive: not read as a TSP street
    # (never the map's unlisted class). Since 2026-12-07 (lane
    # drive-unread-big3, rulings.yaml 2026-12-07-private-road-frontage-no-
    # public-cut) such a Portland frontage is clear as a private road: PCC
    # 17.28.110 B permits only a driveway in the public right-of-way. It was
    # unread before.
    for private in (1700, 1800):
        answer, why = _undrawn_front(100.0, private)
        assert answer == ds.CLEAR and "private road or drive" in why, why
        assert "local_service" not in why, why


def test_elsewhere_an_undrawn_street_still_needs_openstreetmap() -> None:
    # The same map read the 2026-10-09 way (both must agree), with no
    # OpenStreetMap roads: unread.
    answer, why = _undrawn_front(100.0, 1500, osm_agree=True)
    assert answer == ds.UNREAD, why


def test_portlands_map_is_loaded_with_the_tsp_default(monkeypatch) -> None:
    from flats.geom import street_class

    seen = {}

    def fake(sources, specs=None, **kw):
        seen.update(specs or {})
        return ()

    monkeypatch.setattr(street_class, "load_class_maps", fake)
    ds.load_maps(Path("."))
    got = seen["street_class_portland"]
    assert got.unlisted == 0 and got.unlisted_osm is False
    # Every other map keeps the both-agree reading, but for a city whose own
    # plan classes the streets its map leaves out (FOLLOWUPS 327).
    stated = {r.map for r in ds.load_rules().values() if r.unlisted_default is not None}
    assert "street_class_portland" in stated
    assert all(s.unlisted_osm is (k not in stated) for k, s in seen.items())


# --- signals settle Table 1's two figures ---------------------------------


def test_a_signal_map_settles_the_major_city_traffic_figure() -> None:
    p = _rules()
    # 160 ft of Major City Traffic frontage from the corner's centreline.
    assert ds.chain_answer(160.0, [(0.0, 30.0, LS)], MCT, p) == ds.UNREAD
    assert ds.chain_answer(160.0, [(0.0, 30.0, LS, False)], MCT, p) == ds.CLEAR
    assert ds.chain_answer(160.0, [(0.0, 30.0, LS, True)], MCT, p) == ds.UNREAD
    # 140 ft: short of 150 ft signalized everywhere.
    assert ds.chain_answer(140.0, [(0.0, 30.0, LS, True)], MCT, p) == ds.BLOCKED
    assert ds.chain_answer(140.0, [(0.0, 30.0, LS)], MCT, p) == ds.UNREAD


def test_a_signal_map_settles_the_district_collector_figure() -> None:
    p = _rules()
    # 50 + 30 to the apron, 20 of apron, 5 of inset: 105 ft clears
    # unsignalized; signalized it needs 75 + 30 + 25.
    assert ds.chain_answer(105.0, [(0.0, 30.0, LS, False)], DC, p) == ds.CLEAR
    assert ds.chain_answer(105.0, [(0.0, 30.0, LS, True)], DC, p) == ds.UNREAD
    assert ds.chain_answer(70.0, [(0.0, 30.0, LS, True)], DC, p) == ds.BLOCKED


def _signal_read(w: float, signals) -> tuple[str, str]:
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    cross = LineString(((X0 - 20, Y0 - 300), (X0 - 20, Y0 + 300)))
    network = StreetNetwork.build([front, cross], ["SE MAIN ST", "SE 30TH AVE"])
    return ds.read_lot(
        _edges(w), [0.0], network, _map(front, cross, "MCT", "LS"), _rules(), signals=signals
    )


def _city(margin: float = 2000.0):
    from shapely.geometry import box

    return box(X0 - margin, Y0 - margin, X0 + margin, Y0 + margin)


def test_signals_read_off_the_map() -> None:
    from shapely.geometry import Point

    city = _city()
    at_corner = ds.SignalPoints.build([Point(X0 - 15, Y0 - 25)], city)
    far_off = ds.SignalPoints.build([Point(X0 - 20, Y0 - 1500)], city)
    # 158 ft from 20 ft past the cross street's centreline.
    assert _signal_read(158.0, None)[0] == ds.UNREAD
    assert _signal_read(158.0, far_off)[0] == ds.CLEAR
    assert _signal_read(158.0, at_corner)[0] == ds.UNREAD
    assert _signal_read(100.0, at_corner)[0] == ds.BLOCKED


def test_no_signal_is_unsignalized_only_where_the_maps_cover_every_agency() -> None:
    # FOLLOWUPS 227, 2026-11-29 (coordinator): a signal another agency runs
    # (a neighbour city, ODOT) is not in PBOT's map, so its absence there
    # never reads unsignalized: the stricter (signalized) figure passes.
    from shapely.geometry import LineString as Line
    from shapely.geometry import Point, box

    corner = (X0 - 20, Y0 - 20)
    nothing = [Point(X0 - 20, Y0 - 1500)]
    city = _city()
    # Well inside the city, off any state route: unsignalized.
    assert ds.SignalPoints.build(nothing, city).settle(corner) is False
    # No city limit read: never unsignalized.
    assert ds.SignalPoints.build(nothing).settle(corner) is None
    # Within 50 ft of the city limit, or past it.
    edge = box(X0 - 60, Y0 - 2000, X0 + 2000, Y0 + 2000)
    assert ds.SignalPoints.build(nothing, edge).settle(corner) is None
    outside = box(X0 + 500, Y0, X0 + 2000, Y0 + 2000)
    assert ds.SignalPoints.build(nothing, outside).settle(corner) is None
    # By a state route: unsignalized only with the state's signals read.
    route = [Line(((X0 - 2000, Y0 - 25), (X0 + 2000, Y0 - 25)))]
    assert ds.SignalPoints.build(nothing, city, route, routes_covered=False).settle(corner) is None
    assert ds.SignalPoints.build(nothing, city, route, routes_covered=True).settle(corner) is False
    # State routes declared but not read: never unsignalized.
    assert ds.SignalPoints.build(nothing, city, None).settle(corner) is None
    # A signal on the map settles it signalized wherever it stands.
    near = [Point(X0 - 15, Y0 - 25)]
    assert ds.SignalPoints.build(near).settle(corner) is True
    # And the lot reads as it would signalized: 158 ft is not enough.
    assert _signal_read(158.0, ds.SignalPoints.build(nothing, edge))[0] == ds.UNREAD


def test_portlands_signal_maps_cover_odot_and_the_city_limit() -> None:
    sig = ds.load_rules()[PORTLAND].signals
    assert sig.map == "signals_portland" and sig.also == ("signals_odot",)
    assert sig.covered == "city_limits_portland"
    assert sig.state_routes == "state_highways_odot" and sig.state_map == "signals_odot"


def test_the_signal_map_is_a_snapshot_the_bridge_needs(tmp_path) -> None:
    for key in ("signals_portland", "signals_odot", "city_limits_portland", "state_highways_odot"):
        assert key in ds.missing(tmp_path)
    assert ds.load_signals(tmp_path, "signals_portland") is None
    assert ds.load_signals(tmp_path, ds.load_rules()[PORTLAND].signals) is None


# --- the top of a "T" (D.1, #L50) -----------------------------------------


def test_the_t_relief_is_stored_as_printed() -> None:
    text = _line(50)
    assert 'At a "T" intersection of two Local Service Traffic streets' in text
    assert 'sited at the top of the "T" aligned with the opposing street' in text
    assert "The driveway cannot be in the legal crosswalk" in text
    # D.8's narrow corner lot is kept to a single house: not the pod.
    assert "with a single house are exempt per Paragraph D.8" in _line(48)


def _without_across() -> ds.SpacingRules:
    """Portland's rules as they were before Steph 2026-12-09 let the lot
    facing the top of a T through: the T window below is read only there."""
    from dataclasses import replace

    return replace(_rules(), across_t=None)


def _t_lot(
    stem_width: float | None,
    *,
    stem_north: bool = False,
    front_code: str = "LS",
    rules: ds.SpacingRules | None = None,
    stem_len: float = 380.0,
    stem_dx: float = 0.0,
):
    """A 100 ft lot fronting a through street 20 ft south of it, a stem
    meeting that street from the south at the frontage's middle."""
    from flats.geom.curbs import StreetEdges

    w = 100.0
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    stem = LineString(((X0 + 50, Y0 - 20), (X0 + 50 + stem_dx, Y0 - 20 - stem_len)))
    lines = [front, stem]
    if stem_north:  # the street runs on north: a crossing, not a T
        lines.append(LineString(((X0 + 50, Y0 - 20), (X0 + 50, Y0 + 400))))
    names = ["SE MAIN ST", "SE 30TH AVE", "SE 30TH AVE"][: len(lines)]
    network = StreetNetwork.build(lines, names)
    spec = CLASS_MAPS["street_class_portland"]
    codes = [front_code, "LS", "LS"][: len(lines)]
    cmap = build(
        [PORTLAND], lines, [""] * len(lines), names, lines, names, [1500] * len(lines),
        [spec.rank[c] for c in codes], key="street_class_portland",
    )
    widths = None if stem_width is None else StreetEdges.build(widths=[(stem, stem_width)])
    return ds.read_lot(_edges(w), [0.0], network, cmap, rules or _without_across(), widths=widths)


def _t_window(*, through: bool) -> float | None:
    from flats.geom.curbs import StreetEdges
    from flats.geom.durham_apron import Junction, frontage_chains

    front = LineString(((X0 - 600, Y0 - 20), (X0 + 700 if through else X0 + 50, Y0 - 20)))
    stem = LineString(((X0 + 50, Y0 - 20), (X0 + 50, Y0 - 400)))
    network = StreetNetwork.build([front, stem], ["SE MAIN ST", "SE 30TH AVE"])
    chain = frontage_chains(_edges(100.0), [0.0])[0]
    junction = Junction(50.0, 40.0, (X0 + 50, Y0 - 20), (1,))
    return ds.t_top_half(chain, junction, network, StreetEdges.build(widths=[(stem, 32.0)]))


def test_a_lot_at_the_top_of_a_t_takes_its_driveway_aligned_with_the_stem() -> None:
    # 25 ft + 40 ft from the stem's centreline either way leaves no room on
    # 100 ft of frontage centred on it; the stem's 32 ft of pavement, less 3
    # ft each side for the centreline's stray, is a 26 ft window: clear.
    assert _t_lot(None)[0] == ds.UNREAD
    answer, why = _t_lot(32.0)
    assert answer == ds.CLEAR, why


def test_the_t_relief_is_not_taken_where_any_part_is_unmeasured() -> None:
    # A stem whose pavement, less the stray, is narrower than the apron.
    assert _t_lot(24.0)[0] == ds.UNREAD
    # A through street that ends at the stem: a bend, not a T.
    assert _t_window(through=True) == 13.0
    assert _t_window(through=False) is None
    # A street running on to the lot's side: a crossing.
    assert _t_lot(32.0, stem_north=True)[0] != ds.CLEAR
    # Not two Local Service streets.
    assert _t_lot(32.0, front_code="NC")[0] != ds.CLEAR


# --- the lot facing the top of a T (Steph 2026-12-09) ---------------------


def test_the_across_release_is_portlands_and_quotes_the_corner_of_a_lot() -> None:
    across = _rules().across_t
    assert across is not None
    assert across.ruling == "2026-12-09-pdx-t-across-let-through"
    assert across.quote == f"{DOC}#L44"
    assert across.words in " ".join(_line(44).split())
    # 2026-12-11 (lane ttops-outside-pdx): carried by coordinator call to
    # Hillsboro and Oregon City (and Beaverton's plex zones through its
    # zone_relief), whose codes also measure from the lot's own side; pinned
    # in test_t_across_outside_pdx.py. Was: Portland only.
    others = sorted(k for k, r in ds.load_rules().items() if k != PORTLAND and r.across_t is not None)
    # Steph 2026-12-11 ("Yes, let them through") added Gresham, West Linn,
    # Gladstone, Fairview and Beaverton.
    assert others == [
        "or/clackamas/gladstone", "or/clackamas/oregon-city", "or/clackamas/west-linn",
        "or/multnomah/fairview", "or/multnomah/gresham", "or/washington/beaverton",
        "or/washington/hillsboro",
    ]


def test_a_lot_facing_the_top_of_a_t_is_not_spaced_from_the_stem() -> None:
    """Steph 2026-12-09, "Let them through": the stem meets the through
    street from the far side only, so the lot has no corner there. Before,
    with no pavement width to read the T window, it was unread."""
    assert _t_lot(None)[0] == ds.UNREAD
    answer, why = _t_lot(None, rules=_rules())
    assert answer == ds.CLEAR, why
    assert "meeting from across" in why and "2026-12-09-pdx-t-across-let-through" in why
    # A collector frontage too: the release is the corner's, not the class's.
    assert _t_lot(None, front_code="NC", rules=_rules())[0] == ds.CLEAR


def test_a_crossing_or_an_unproven_stem_is_still_a_corner() -> None:
    # The cross street runs on into the lot's side: a real corner, spaced.
    assert _t_lot(None, stem_north=True, rules=_rules())[0] == ds.UNREAD
    # A stem too short to probe: not proven across, still spaced.
    assert _t_lot(None, stem_len=20.0, rules=_rules())[0] == ds.UNREAD
    # A stem meeting so obliquely that neither probe clears the street.
    assert _t_lot(None, stem_len=380.0, stem_dx=2000.0, rules=_rules())[0] == ds.UNREAD


def test_cross_from_across_reads_the_far_side_only() -> None:
    from flats.geom.durham_apron import frontage_chains

    front = LineString(((X0 - 600, Y0 - 20), (X0 + 700, Y0 - 20)))
    south = LineString(((X0 + 50, Y0 - 20), (X0 + 50, Y0 - 400)))
    north = LineString(((X0 + 50, Y0 - 20), (X0 + 50, Y0 + 400)))
    chain = frontage_chains(_edges(100.0), [0.0])[0]
    point = (X0 + 50, Y0 - 20)
    t = StreetNetwork.build([front, south], ["SE MAIN ST", "SE 30TH AVE"])
    assert ds.cross_from_across(chain, t, (1,), point)
    x = StreetNetwork.build([front, south, north], ["SE MAIN ST", "SE 30TH AVE", "SE 30TH AVE"])
    assert not ds.cross_from_across(chain, x, (1, 2), point)
    assert not ds.cross_from_across(chain, t, (), point)


def _write(path, geoms) -> None:
    from shapely.geometry import mapping

    feats = [{"type": "Feature", "properties": {}, "geometry": mapping(g)} for g in geoms]
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")


def test_the_loader_reads_ownership_coverage_from_the_snapshot(tmp_path) -> None:
    from shapely.geometry import LineString as Line
    from shapely.geometry import Point

    sig = ds.load_rules()[PORTLAND].signals
    corner = (X0 - 20, Y0 - 20)
    _write(tmp_path / "signals_portland.geojson", [Point(X0 - 20, Y0 - 1500)])
    _write(tmp_path / "city_limits_portland.geojson", [_city()])
    _write(tmp_path / "state_highways_odot.geojson", [Line(((X0 - 2000, Y0 - 25), (X0 + 2000, Y0 - 25)))])
    # A state route at the corner and no ODOT signal map: not settled.
    assert ds.load_signals(tmp_path, sig).settle(corner) is None
    # ODOT's map read, with no signal there: unsignalized.
    _write(tmp_path / "signals_odot.geojson", [])
    assert ds.load_signals(tmp_path, sig).settle(corner) is False
    # ODOT's map with a signal there: signalized.
    _write(tmp_path / "signals_odot.geojson", [Point(X0 - 18, Y0 - 24)])
    assert ds.load_signals(tmp_path, sig).settle(corner) is True
    # No city limit in the snapshot: never unsignalized.
    _write(tmp_path / "signals_odot.geojson", [])
    (tmp_path / "city_limits_portland.geojson").unlink()
    assert ds.load_signals(tmp_path, sig).settle(corner) is None


# --- the rounded corner (rel16 Multnomah read, finding 4) -----------------


def _rounded(w: float = 100.0, r: float = 14.0) -> str:
    """A corner lot whose two streets meet in one 45-degree chord ``r`` ft
    on each leg (19.8 ft long), drawn into the front street's frontage."""
    return json.dumps(
        [
            [X0 + r, Y0, X0 + w, Y0, "F"],
            [X0 + w, Y0, X0 + w, Y0 + 200, "S"],
            [X0 + w, Y0 + 200, X0, Y0 + 200, "R"],
            [X0, Y0 + 200, X0, Y0 + r, "F"],
            [X0, Y0 + r, X0 + r, Y0, "F"],
        ]
    )


def _streets() -> tuple[LineString, LineString, StreetNetwork]:
    front = LineString(((X0 - 600, Y0 - 20), (X0 + 700, Y0 - 20)))
    cross = LineString(((X0 - 20, Y0 - 300), (X0 - 20, Y0 + 300)))
    return front, cross, StreetNetwork.build([front, cross], ["SE MAIN ST", "SE 30TH AVE"])


def test_the_corner_chord_reads_no_street_and_the_frontage_takes_the_rest() -> None:
    front, cross, _ = _streets()
    cmap = _map(front, cross, "LS", "NC")
    chains = ds.frontage_chains(_rounded(), [0.0, 90.0])
    (main,) = [c for c in chains if len(c) == 2]
    chord = min(main, key=lambda e: e.length_ft)
    assert 19 < chord.length_ft <= ds.CORNER_PIECE_FT
    assert ds.line_rank((chord.x1, chord.y1, chord.x2, chord.y2), cmap) is None
    assert ds.corner_pieces(main) == frozenset({main.index(chord)})
    assert ds.chain_class(main, cmap, _rules()) == LS


def test_a_frontage_whose_only_unread_line_is_the_corner_takes_its_class() -> None:
    # Before: "street class not read; lowest-classified frontage not read".
    front, cross, network = _streets()
    answer, why = ds.read_lot(_rounded(), [0.0, 90.0], network, _map(front, cross, "LS", "NC"), _rules())
    assert answer == ds.CLEAR, why
    assert "not read" not in why


def _piece(x1: float, y1: float, x2: float, y2: float):
    from flats.geom.edges import EdgeClass, bearing_deg

    from flats.geom.durham_apron import Edge

    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), EdgeClass.front)


def test_only_a_short_turned_line_at_an_end_is_a_corner() -> None:
    run = _piece(14, 0, 100, 0)
    chord = _piece(0, 14, 14, 0)  # 19.8 ft at 45 degrees
    straight = _piece(100, 0, 115, 0)  # runs on straight: the street itself
    long_turn = _piece(0, 30, 30, 0)  # 42 ft at 45 degrees: more than a corner
    assert ds.corner_pieces((chord, run)) == frozenset({0})
    assert ds.corner_pieces((run, straight)) == frozenset()
    assert ds.corner_pieces((long_turn, run)) == frozenset()
    # In the middle of a frontage it is no corner.
    assert ds.corner_pieces((run, chord, _piece(0, 14, 0, 100))) == frozenset()


def test_a_frontage_that_is_all_corner_stays_unread() -> None:
    front, cross, _ = _streets()
    cmap = _map(front, cross, "LS", "NC")
    (main,) = [c for c in ds.frontage_chains(_rounded(), [0.0, 90.0]) if len(c) == 2]
    chord = min(main, key=lambda e: e.length_ft)
    assert ds.chain_class((chord,), cmap, _rules()) is None
