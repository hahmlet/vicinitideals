"""Driveway spacing from intersections and along busy streets (FOLLOWUPS 169)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import LineString

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build
from flats.ingest.quadfit import lot_from_row, screen_lot, with_driveway_spacing
from flats.ingest.sources import load_pipeline
from flats.provenance.store import ProvenanceStore
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.screen import DRIVEWAY_SPACING_BLOCKED, DRIVEWAY_SPACING_UNREAD
from flats.tests.test_utility_easement import X0, Y0
from flats.tests.test_utility_easement import lot_row as _row

pytestmark = pytest.mark.unit

TIGARD = "or/washington/tigard"


# --- the config ----------------------------------------------------------


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = {20: "twenty", 30: "thirty", 40: "forty", 50: "fifty", 60: "sixty", 70: "seventy", 80: "eighty", 90: "ninety"}


def _spelled(figure: float) -> str | None:
    """A whole figure under 1,000 as a code spells it out (Forest Grove
    17.8.130 C.4, "Twenty feet on a local street"; D.7, "Two hundred
    seventy-five feet")."""
    n = int(figure)
    if n != figure or not 0 <= n < 1000:
        return None
    if n >= 100:
        rest = n % 100
        head = f"{_ONES[n // 100]} hundred"
        return head if not rest else f"{head} {_spelled(rest)}"
    if n < 20:
        return _ONES[n]
    tens, ones = _TENS[n - n % 10], n % 10
    return tens if not ones else f"{tens}-{_ONES[ones]}"


def test_every_quote_resolves_and_prints_its_figure() -> None:
    store = ProvenanceStore()
    for layer, rules in ds.load_rules().items():
        for quote, figure, _cite in rules.quotes():
            text = store.quote(quote)
            assert text.strip(), (layer, quote)
            if figure is not None:
                words = _spelled(figure)
                assert f"{figure:g}" in text or (words and words in text.lower()), (layer, quote, figure)


def test_every_map_is_registered_and_every_class_is_on_it() -> None:
    datasets = load_pipeline().datasets
    for layer, rules in ds.load_rules().items():
        if rules.map is None:
            assert not rules.classes, layer
            continue
        spec = ds.spec_of(rules.map)
        assert spec is not None, rules.map
        if spec.traced:
            # A map published only as a picture, traced into the repository
            # (Estacada's TSP Figure 12): it names the places it serves.
            from flats.rules.loader import AREAS_ROOT

            assert (AREAS_ROOT / spec.traced).is_file(), spec.traced
            serves = spec.serves
        else:
            assert rules.map in datasets, rules.map
            serves = datasets[rules.map].serves
        # A map borrowed from another place only under a ruling.
        assert layer in serves or rules.map_ruling, (layer, rules.map)
        assert set(rules.classes) <= set(spec.rank), layer
        named = {*rules.classes.values(), *([rules.unlisted] if rules.unlisted else [])}
        for word in rules.frontage:
            assert word in named, (layer, word)
        for r in rules.intersections:
            assert r.on <= named and r.cross <= named, (layer, r)


def test_the_spacing_maps_feed_no_other_rule() -> None:
    from flats.geom.street_class import CLASS_MAPS

    assert not set(ds.SPACING_MAPS) & set(CLASS_MAPS)


def test_the_tigard_figures_are_the_printed_ones() -> None:
    tigard = ds.rules_for(TIGARD)
    assert tigard is not None
    assert tigard.frontage["arterial"].figure_ft == 600
    assert tigard.frontage["collector"].figure_ft == 200
    (rule,) = tigard.intersections
    assert rule.figure_ft == 150 and rule.basis == "right_of_way_line"
    assert tigard.class_of_rank(4, ds.spec_of(tigard.map)) == "arterial"  # PCPL Arterial
    assert tigard.class_of_rank(5, ds.spec_of(tigard.map)) is None  # Freeway: unread


def test_durham_keeps_its_own_check() -> None:
    assert ds.rules_for("or/washington/durham") is None


# --- the measurement -----------------------------------------------------


def _tigard_map(front: LineString, cross: LineString, front_rank: int, cross_rank: int):
    return build(
        [TIGARD],
        [front, cross],
        ["", ""],
        ["MAIN ST", "OAK ST"],
        [front, cross],
        ["MAIN ST", "OAK ST"],
        [1500, 1500],
        [front_rank, cross_rank],
        key="street_class_tigard",
        access=False,
        by_name=True,
    )


def _midblock(w: float) -> tuple[str, list[float]]:
    edges = [
        [X0, Y0, X0 + w, Y0, "F"],
        [X0 + w, Y0, X0 + w, Y0 + 200, "S"],
        [X0 + w, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
    return json.dumps(edges), [0.0]


def _roads(w: float) -> tuple[LineString, LineString]:
    # The front street 20 ft south of the lot; a cross street 20 ft west.
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    cross = LineString(((X0 - 20, Y0 - 300), (X0 - 20, Y0 + 300)))
    return front, cross


def _read(w: float, front_rank: int, cross_rank: int) -> tuple[str, str]:
    front, cross = _roads(w)
    edges, bearings = _midblock(w)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    cmap = _tigard_map(front, cross, front_rank, cross_rank)
    return ds.read_lot(edges, bearings, network, cmap, ds.rules_for(TIGARD))


def test_a_long_local_frontage_clears_a_collector_intersection() -> None:
    answer, why = _read(400.0, 0, 2)
    assert answer == ds.CLEAR, why


def test_a_short_local_frontage_by_a_collector_is_blocked() -> None:
    # 120 ft of frontage, the collector's centreline 20 ft off its end: no
    # placement reaches 150 ft even centreline to centreline.
    answer, why = _read(120.0, 0, 2)
    assert answer == ds.BLOCKED, why


def test_between_the_bounds_is_unread() -> None:
    # 165 ft: a centreline 150 ft from the collector's fits, but not 150 ft
    # from its right-of-way line with the apron's width (the right-of-way
    # line measured off the lot's corner, 20 ft out: driveway-unread-2;
    # was 180 ft at the 40 ft default).
    answer, why = _read(165.0, 0, 2)
    assert answer == ds.UNREAD, why


def test_a_local_cross_street_holds_nothing_in_tigard() -> None:
    answer, why = _read(60.0, 0, 0)
    assert answer == ds.CLEAR, why


def test_an_arterial_frontage_is_blocked_whatever_its_length() -> None:
    answer, why = _read(2000.0, 4, 0)
    assert answer == ds.BLOCKED, why


def test_a_freeway_frontage_is_unread() -> None:
    answer, _ = _read(400.0, 5, 0)
    assert answer == ds.UNREAD


def test_no_map_is_unread() -> None:
    edges, bearings = _midblock(400.0)
    front, cross = _roads(400.0)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    answer, _ = ds.read_lot(edges, bearings, network, None, ds.rules_for(TIGARD))
    assert answer == ds.UNREAD


def test_an_unread_cross_street_is_the_strictest_for_a_pass_only() -> None:
    tualatin = ds.rules_for("or/clackamas/tualatin")
    assert tualatin is not None
    # 300 ft of local frontage, an unread street at station 0: 200 ft from
    # it fits (apron 205..225 by 5 ft inset end at 295).
    assert ds.chain_answer(300.0, [(0.0, 30.0, None)], "local", tualatin) == ds.CLEAR
    # 150 ft: an unread street never fails a lot, so the answer is unread.
    assert ds.chain_answer(150.0, [(0.0, 30.0, None)], "local", tualatin) == ds.UNREAD
    # A known arterial there fails it.
    assert ds.chain_answer(150.0, [(0.0, 30.0, "arterial")], "local", tualatin) == ds.BLOCKED


def test_washington_county_reaches_only_a_lot_with_every_frontage_busy(monkeypatch) -> None:
    county = ds.rules_for("or/washington/_unincorporated")
    assert county is not None
    corner = json.dumps(
        [
            [X0, Y0, X0 + 100, Y0, "F"],
            [X0 + 100, Y0, X0 + 100, Y0 + 100, "S"],
            [X0 + 100, Y0 + 100, X0, Y0 + 100, "R"],
            [X0, Y0 + 100, X0, Y0, "F"],
        ]
    )
    midblock, bearings = _midblock(100.0)
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: "collector")
    assert ds.read_lot(midblock, bearings, None, None, county)[0] == ds.CLEAR
    assert ds.read_lot(corner, [0.0, 90.0], None, None, county)[0] == ds.BLOCKED
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: None)
    assert ds.read_lot(corner, [0.0, 90.0], None, None, county)[0] == ds.UNREAD


# --- Cornelius on its own TSP Figure 8-1 (FOLLOWUPS 247(c)) ---------------
# Until 2026-12-05 Washington County's map stood in (Steph 2026-11-10,
# rulings.yaml 2026-11-10-cornelius-county-street-map); the city's 2020
# figure is traced now (flats/tests/test_street_class_maps_247c.py).


def test_cornelius_reads_its_own_traced_figure() -> None:
    cornelius = ds.rules_for("or/washington/cornelius")
    assert cornelius is not None
    assert cornelius.map == "street_class_cornelius"
    assert cornelius.map_ruling is None
    spec = ds.spec_of(cornelius.map)
    assert cornelius.class_of_rank(0, spec) == "local"
    assert cornelius.class_of_rank(2, spec) == "collector"
    assert cornelius.class_of_rank(3, spec) == "arterial"
    assert cornelius.class_of_rank(4, spec) == "arterial"  # Principal Arterial
    # The figure draws its local streets: an undrawn one is not read local.
    assert cornelius.unlisted is None and spec.unlisted is None


def _county_map(front: LineString, cls: str | None, osm: str = "residential"):
    """Cornelius's traced map: ``front`` drawn as ``cls``, or not drawn."""
    spec = ds.spec_of("street_class_cornelius")
    if cls is None:
        return build(
            ["or/washington/cornelius"], [], [], [], [front], [""], [1500],
            osm=[front], osm_classes=[osm], key="street_class_cornelius", access=False,
        )
    return build(
        ["or/washington/cornelius"], [front], [""], [""], [front], [""], [1500], [spec.rank.get(cls)],
        key="street_class_cornelius", access=False,
    )


def test_a_cornelius_lot_on_an_arterial_is_blocked() -> None:
    cornelius = ds.rules_for("or/washington/cornelius")
    edges, bearings = _midblock(400.0)
    front, cross = _roads(400.0)
    network = StreetNetwork.build([front, cross], ["ADAIR ST", "OAK ST"])
    # Busy is busy whatever the zoning says (none read here).
    for cls in ("Arterial", "Principal Arterial", "Collector"):
        answer, why = ds.read_lot(edges, bearings, network, _county_map(front, cls), cornelius)
        assert answer == ds.BLOCKED, (cls, why)


def _with_industry(layer: str = "or/washington/cornelius") -> ds.SpacingRules:
    """Cornelius's rules holding an industrial-street rule: its own map draws
    its industrial streets, so the hold is Canby's, read on Cornelius's
    districts."""
    from dataclasses import replace

    canby = ds.rules_for("or/clackamas/canby").industrial
    assert canby is not None
    held = replace(canby, zoning="rlis_zoning_metro", city="Cornelius", zones=frozenset({"M-1", "LI"}))
    return replace(ds.rules_for(layer), industrial=held)


def test_cornelius_reads_its_industrial_streets_off_the_figure() -> None:
    # FOLLOWUPS 327: the figure's Industrial Street band marks two local
    # streets, both held by the trace; no zoning is asked.
    assert ds.rules_for("or/washington/cornelius").industrial is None
    path = Path(__file__).parents[1] / "config/areas/or/washington/cornelius/street-class.geojson"
    lines = json.loads(path.read_text(encoding="utf-8"))["features"]
    banded = {f["properties"]["STREETNAME"] for f in lines if f["properties"]["tsp_class"] == "Industrial"}
    assert banded == {"7TH", "KODIAK"}


def _no_industry(network: StreetNetwork) -> ds.IndustrialReach:
    return ds.industrial_reach(network, [], 60.0)


def test_a_cornelius_local_street_clears_away_from_corners() -> None:
    cornelius = ds.rules_for("or/washington/cornelius")
    edges, bearings = _midblock(400.0)
    front, cross = _roads(400.0)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    # Drawn grey on the figure: local. 400 ft of frontage clears 100 ft from
    # any street's right-of-way (the cross street unread, so taken as the
    # strictest). No industrial district near either street.
    answer, why = ds.read_lot(
        edges, bearings, network, _county_map(front, "Local"), cornelius, None, _no_industry(network)
    )
    assert answer == ds.CLEAR, why


def test_a_local_street_that_touches_an_industrial_district_is_unread() -> None:
    from shapely.geometry import box

    cornelius = _with_industry()
    edges, bearings = _midblock(400.0)
    front, cross = _roads(400.0)
    # A far stretch of MAIN ST, past the block, runs beside an M-1 district.
    far = LineString(((X0 + 1500, Y0 - 20), (X0 + 2500, Y0 - 20)))
    network = StreetNetwork.build([front, cross, far], ["MAIN ST", "OAK ST", "MAIN ST"])
    district = box(X0 + 1600, Y0, X0 + 2000, Y0 + 400)
    reach = ds.industrial_reach(network, [district], cornelius.industrial.reach_ft)
    assert reach.may_be(network, (0,)) and not reach.may_be(network, (1,))
    answer, why = ds.read_lot(
        edges, bearings, network, _county_map(front, "Local"), cornelius, None, reach
    )
    assert answer == ds.UNREAD, why
    assert "industrial" in why


def test_a_local_street_that_may_be_industrial_with_no_zoning_read_is_unread() -> None:
    cornelius = _with_industry()
    edges, bearings = _midblock(400.0)
    front, cross = _roads(400.0)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    for reach in (None, ds.industrial_reach(network, None, 60.0)):
        got = ds.read_lot(edges, bearings, network, _county_map(front, "Local"), cornelius, None, reach)
        assert got[0] == ds.UNREAD, got[1]


def test_industrial_districts_are_read_off_the_zoning_map(tmp_path) -> None:
    def square(x: float) -> dict:
        ring = [[x, 0.0], [x + 10, 0.0], [x + 10, 10.0], [x, 10.0], [x, 0.0]]
        return {"type": "Polygon", "coordinates": [ring]}

    def feature(city: str, zone: str, x: float) -> dict:
        return {"type": "Feature", "properties": {"CITY": city, "ZONE": zone}, "geometry": square(x)}

    spec = ds.rules_for("or/washington/cornelius").industrial
    assert spec is not None
    path = tmp_path / f"{spec.zoning}.geojson"
    features = [
        feature("Cornelius", "M1", 0),  # M-1 on the map
        feature("Cornelius", "LI", 20),
        feature("Cornelius", "R7", 40),  # residential
        feature("Cornelius", "FD-20", 60),  # a county sliver, ruled
        feature("Cornelius", "QQ", 80),  # a code the layer cannot spell: may be industrial
        feature("Hillsboro", "M1", 100),  # another city's
    ]
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
    got = ds.industrial_polygons(tmp_path, "or/washington/cornelius", spec)
    assert got is not None
    assert sorted(round(g.bounds[0]) for g in got) == [0, 20, 80]
    # A map that draws nothing of the city is unread, not "no industry".
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": features[-1:]}), encoding="utf-8"
    )
    assert ds.industrial_polygons(tmp_path, "or/washington/cornelius", spec) is None
    assert ds.industrial_polygons(tmp_path / "none", "or/washington/cornelius", spec) is None


def test_a_cornelius_street_the_figure_does_not_draw_stays_unread() -> None:
    cornelius = ds.rules_for("or/washington/cornelius")
    edges, bearings = _midblock(400.0)
    front, cross = _roads(400.0)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    # Not drawn, even where Metro and OpenStreetMap both call it residential:
    # the figure draws local streets, so one it leaves out is not read local.
    for osm in ("residential", "secondary"):
        got = ds.read_lot(
            edges, bearings, network, _county_map(front, None, osm), cornelius, None, _no_industry(network)
        )
        assert got[0] == ds.UNREAD, (osm, got[1])
    # Nor a line it draws but the trace could not settle, nor a private road.
    for cls in ("Undrawn", "Private", "Industrial"):
        got = ds.read_lot(
            edges, bearings, network, _county_map(front, cls), cornelius, None, _no_industry(network)
        )
        assert got[0] == ds.UNREAD, (cls, got[1])


# --- the screen ----------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def _screen(corpus, policies, lot):
    (s,) = screen_lot(
        lot,
        [load_catalog().latest("pod56x36")],
        rules=corpus,
        policy=policies[0],
        relief=policies[1],
        step_deg=30.0,
    )
    return s


def _lot_2s110db01500(**over: object) -> dict[str, object]:
    """2S110DB01500's shape: a Tigard RES-E lot whose only frontage, 323 ft,
    is Highway 99W (TSP Principal Arterial), Naeve St 270 ft along it."""
    return _row(
        323.0,
        260.0,
        TLID="2S110DB01500",
        jurisdiction="tigard",
        zone="RES-E",
        **over,
    )


def test_2s110db01500_is_not_green(corpus, policies) -> None:
    w = 323.0
    front = LineString(((X0 - 600, Y0 - 50), (X0 + w + 600, Y0 - 50)))
    naeve = LineString(((X0 + w + 270, Y0 - 300), (X0 + w + 270, Y0 - 50)))
    edges, bearings = _midblock(w)
    network = StreetNetwork.build([front, naeve], ["PACIFIC HWY", "NAEVE ST"])
    cmap = build(
        [TIGARD], [front, naeve], ["", ""], ["PACIFIC HWY", "NAEVE ST"],
        [front, naeve], ["PACIFIC HWY", "NAEVE ST"], [1200, 1500], [4, 0],
        key="street_class_tigard", access=False, by_name=True,
    )
    answer, why = ds.read_lot(edges, bearings, network, cmap, ds.rules_for(TIGARD))
    assert answer == ds.BLOCKED, why
    row = _lot_2s110db01500(driveway_spacing=answer, driveway_spacing_why=why)
    got = _screen(corpus, policies, lot_from_row(row, corpus.layers))
    assert got.signed.colour is not flag_plan.Colour.green
    assert DRIVEWAY_SPACING_BLOCKED in got.signed.reasons
    assert "ACCESS-DRIVEWAY-SPACING" in {f.code for f in got.signed.flags}


def test_a_tigard_lot_nothing_read_is_held(corpus, policies) -> None:
    row = _lot_2s110db01500(driveway_spacing=None)
    got = _screen(corpus, policies, lot_from_row(row, corpus.layers))
    assert got.signed.colour is not flag_plan.Colour.green
    assert DRIVEWAY_SPACING_UNREAD in got.signed.reasons


def test_a_clear_reading_adds_no_reason(corpus, policies) -> None:
    row = _lot_2s110db01500(driveway_spacing=ds.CLEAR)
    got = _screen(corpus, policies, lot_from_row(row, corpus.layers))
    assert DRIVEWAY_SPACING_BLOCKED not in got.signed.reasons
    assert DRIVEWAY_SPACING_UNREAD not in got.signed.reasons


def test_the_bridge_without_a_snapshot_leaves_tigard_unread(tmp_path) -> None:
    # Durham keeps its own check (no entry here). Portland was the no-rule
    # lot until TRN-10.40 was encoded (FOLLOWUPS 227, 2026-11-29).
    rows = [_lot_2s110db01500(driveway_spacing=None), _row(100.0, 200.0, jurisdiction="durham")]
    assert with_driveway_spacing(rows, None, tmp_path / "none.parquet") == 1
    assert rows[0]["driveway_spacing"] == ds.UNREAD
    assert rows[1]["driveway_spacing"] == ds.CLEAR  # Durham: no rule, untouched

# --- Beaverton (fg4-fixes, round 4 batch D) ------------------------------

BEAVERTON = "or/washington/beaverton"


def test_beaverton_reads_its_own_map_and_the_edm_figures() -> None:
    bv = ds.rules_for(BEAVERTON)
    assert bv is not None and bv.map == "street_class_beaverton"
    spec = ds.spec_of(bv.map)
    # FUNC_CLASS ranks: 9 Local 0, 7 Neighborhood Route 1, 5 Collector 2,
    # 3 Arterial 3, 2 Principal Arterial 4, 1 Freeway 5.
    assert [bv.class_of_rank(r, spec) for r in range(6)] == [
        "local", "neighborhood_route", "collector", "arterial", "arterial", None,
    ]
    assert set(bv.frontage) == {"collector", "arterial"}
    by_on = {next(iter(r.on)): r for r in bv.intersections}
    assert by_on["local"].figure_ft == 25 and by_on["neighborhood_route"].figure_ft == 50
    assert all(r.basis == "right_of_way_line" for r in bv.intersections)


def test_8165_sw_sorrento_rd_is_blocked() -> None:
    # 1S128AA04601 (fg-rate-D): 78 ft on Sorrento Rd, a Collector on the
    # city's map (FUNC_CLASS 5). EDM 210.21 C/E: barred whatever its length.
    bv = ds.rules_for(BEAVERTON)
    assert ds.chain_answer(78.0, [], "collector", bv) == ds.BLOCKED
    assert ds.chain_answer(2000.0, [], "arterial", bv) == ds.BLOCKED


def test_a_beaverton_local_frontage_by_a_corner() -> None:
    bv = ds.rules_for(BEAVERTON)
    # The cross street's centreline at station 0, half-width 30 ft: the apron
    # (20 ft, 5 ft inset) clears 25 + 30 = 55 ft on a 100 ft frontage ...
    assert ds.chain_answer(100.0, [(0.0, 30.0, "collector")], "local", bv) == ds.CLEAR
    # ... not on 60 ft, where a centreline 25 ft out still fits: unread.
    assert ds.chain_answer(60.0, [(0.0, 30.0, "local")], "local", bv) == ds.UNREAD
    # 20 ft of frontage, every placement short centreline to centreline.
    assert ds.chain_answer(20.0, [(0.0, 30.0, "local")], "local", bv) == ds.BLOCKED
    # A Neighborhood Route frontage takes 50 ft.
    assert ds.chain_answer(100.0, [(0.0, 30.0, "local")], "neighborhood_route", bv) == ds.UNREAD
    assert ds.chain_answer(130.0, [(0.0, 30.0, "local")], "neighborhood_route", bv) == ds.CLEAR


def test_beaverton_plex_zones_take_s12_in_place_of_the_corner_clearance() -> None:
    # FOLLOWUPS 201 item 3: BDC Table 60.05.60.2 S12, "Notwithstanding the
    # corner clearance for driveway standards in the ... EDM, driveways may be
    # located as close as 3 or 6 feet from property lines" (60.05.60.txt#L397),
    # in the zones 60.05.60.1.A names. 6 ft from the cross street's line for a
    # pass; the sidewalk type that would allow 3 is not held.
    bv = ds.rules_for(BEAVERTON)
    assert bv.zone_relief is not None
    assert bv.zone_relief.zones == {"RMA", "RMB", "RMC", "CM-RM"}
    plex = bv.for_zone("RMC")
    assert [r.figure_ft for r in plex.intersections] == [6.0]
    assert next(iter(plex.intersections)).basis == "right_of_way_line"
    # 70 ft of local frontage by a corner (half-width 30): unread on the EDM's
    # 25 ft (30 + 25 + 20 + 5 = 80), clear on S12's 6 ft (30 + 6 + 20 + 5 = 61).
    assert ds.chain_answer(70.0, [(0.0, 30.0, "local")], "local", bv) == ds.UNREAD
    assert ds.chain_answer(70.0, [(0.0, 30.0, "local")], "local", plex) == ds.CLEAR
    # A Neighborhood Route frontage of 100 ft: unread on 50 ft, clear on 6.
    assert ds.chain_answer(100.0, [(0.0, 30.0, "local")], "neighborhood_route", plex) == ds.CLEAR
    # Too short for 6 ft: still not clear.
    assert ds.chain_answer(50.0, [(0.0, 30.0, "local")], "local", plex) != ds.CLEAR
    # 210.21 E (spacing between driveways on collectors and arterials) is
    # untouched: those frontages stay barred in the plex zones too.
    assert ds.chain_answer(2000.0, [], "collector", plex) == ds.BLOCKED
    assert ds.chain_answer(2000.0, [], "arterial", plex) == ds.BLOCKED


def test_cornelius_multi_family_zones_hold_the_drive_100_ft_from_every_intersection() -> None:
    # FOLLOWUPS 201 hunt (2026-12-05): CMC 18.35 Internal Access, "No entrance
    # or exit shall be located closer than 100 feet to any intersection of a
    # public street, unless there is no reasonable alternative"
    # (cmc.18.35.a-2.txt#L302) -- stricter than the Public Works Standards'
    # 25 ft from a local street. The engineer's way out makes a short
    # frontage BLOCKED (YELLOW with a flag), never clear.
    co = ds.rules_for("or/washington/cornelius")
    assert co.zone_relief is not None
    for zone in ("A-2", "A2", "CR", "GMU"):
        held = co.for_zone(zone)
        assert [r.figure_ft for r in held.intersections] == [100.0], zone
        assert next(iter(held.intersections)).basis == "right_of_way_line"
    # R-7 and R-10 print no such sentence: the entry's 25 ft stands.
    assert co.for_zone("R-7") is co
    a2 = co.for_zone("A-2")
    # 80 ft of local frontage by a local corner (half-width 30): clear on
    # 25 ft from the right-of-way, not on 100.
    assert ds.chain_answer(80.0, [(0.0, 30.0, "local")], "local", co) == ds.CLEAR
    assert ds.chain_answer(80.0, [(0.0, 30.0, "local")], "local", a2) != ds.CLEAR
    assert ds.chain_answer(2000.0, [], "collector", a2) == ds.BLOCKED


def test_the_bridge_reads_beaverton_by_the_lots_zone(tmp_path, monkeypatch) -> None:
    seen: dict[str, int] = {}

    def fake(edges, bearings, network, cmap, rules, *a, **k):
        seen[str(len(seen))] = len(rules.intersections)
        return ds.CLEAR, "stub"

    monkeypatch.setattr(ds, "read_lot", fake)
    rows = [
        _row(100.0, 200.0, TLID="A", jurisdiction="beaverton", zone="RMA"),
        _row(100.0, 200.0, TLID="B", jurisdiction="beaverton", zone="GC"),
    ]
    assert with_driveway_spacing(rows, None, tmp_path / "none.parquet") == 2
    # RMA takes S12's one rule; GC keeps the EDM's two.
    assert seen == {"0": 1, "1": 2}


def test_the_bridge_hands_on_each_frontages_own_answer(tmp_path, monkeypatch) -> None:
    """``driveway_spacing_at`` (flats.ingest.side_drive) comes back through the
    loader with the lot's answer, and with each second reading's."""
    at = (((0.0, 0.0, 50.0, 0.0),), ds.CLEAR, ((60.0, 25.0),))

    def fake(edges, bearings, network, cmap, rules, *a, **k):
        a[-1].append(at)
        return ds.CLEAR, "stub"

    monkeypatch.setattr(ds, "read_lot", fake)
    sans = json.dumps({"k": {"tier": "clean", "edges": [], "front_bearings": []}})
    rows = [_row(100.0, 200.0, TLID="A", jurisdiction="beaverton", zone="RMA", sans_drive_json=sans)]
    assert with_driveway_spacing(rows, None, tmp_path / "none.parquet") == 1
    assert (rows[0]["driveway_spacing"], rows[0]["driveway_spacing_at"]) == (ds.CLEAR, (at,))
    state, why, own = rows[0]["driveway_spacing_sans"]["k"]
    assert (state, own) == (ds.CLEAR, (at,)) and why.endswith("stub")


def test_beaverton_s12_does_not_reach_other_zones() -> None:
    bv = ds.rules_for(BEAVERTON)
    for zone in ("GC", "SC-HDR", "TC-MU", None, ""):
        assert bv.for_zone(zone) is bv
    # Other places hold no relief.
    assert ds.rules_for(TIGARD).for_zone("R-7") is ds.rules_for(TIGARD)


def _lot_1s128aa04601(**over: object) -> dict[str, object]:
    """8165 SW Sorrento Rd's shape: a Beaverton RMC lot, 78 ft on Sorrento Rd."""
    return _row(78.0, 200.0, TLID="1S128AA04601", jurisdiction="beaverton", zone="RMC", **over)


def test_1s128aa04601_is_not_green(corpus, policies) -> None:
    row = _lot_1s128aa04601(driveway_spacing=ds.BLOCKED, driveway_spacing_why="collector")
    got = _screen(corpus, policies, lot_from_row(row, corpus.layers))
    assert got.signed.colour is not flag_plan.Colour.green
    assert DRIVEWAY_SPACING_BLOCKED in got.signed.reasons
    assert "ACCESS-DRIVEWAY-SPACING" in {f.code for f in got.signed.flags}


def test_a_beaverton_lot_nothing_read_is_held(corpus, policies) -> None:
    row = _lot_1s128aa04601(driveway_spacing=None)
    got = _screen(corpus, policies, lot_from_row(row, corpus.layers))
    assert DRIVEWAY_SPACING_UNREAD in got.signed.reasons


def test_tualatin_reads_map_8_1_as_ord_1451_25_amended_it() -> None:
    # FOLLOWUPS 41 left-out item (2026-11-30): the spacing read the Street
    # Explorer layer of December 2024, the map before the 2045 TSP, which
    # holds no Primary Arterial (Table 75-1: 800 feet) and no Neighborhood
    # Route. It reads the amended Map 8-1 the through-lot rule reads.
    tualatin = ds.rules_for("or/clackamas/tualatin")
    assert tualatin is not None and tualatin.map == "street_class_tualatin_tsp"
    spec = ds.spec_of(tualatin.map)
    assert spec is not None and spec.serves == ("or/clackamas/tualatin",)
    # Every class the map draws has the table's word, and an undrawn
    # residential street is Local.
    assert set(tualatin.classes) == set(spec.rank)
    words = {v: tualatin.class_of_rank(r, spec) for v, r in spec.rank.items()}
    assert words["Primary Arterial"] == "primary_arterial"
    assert words["Neighborhood Route"] == "neighborhood_route"
    assert tualatin.class_of_rank(0, spec) == "local"
    assert tualatin.frontage["primary_arterial"].figure_ft == 800.0
    assert tualatin.frontage["arterial"].figure_ft == 400.0
    assert ds.chain_answer(2000.0, [], "primary_arterial", tualatin) == ds.BLOCKED
    # A Primary Arterial is an Arterial to the 200 ft intersection rule.
    assert ds.chain_answer(150.0, [(0.0, 30.0, "primary_arterial")], "local", tualatin) == ds.BLOCKED
    # A Neighborhood Route keeps 100 ft from a local intersection; a Local
    # street, now that the map draws the Routes, owes only the 200 ft from an
    # Arterial or Collector.
    assert ds.chain_answer(110.0, [(0.0, 30.0, "local")], "neighborhood_route", tualatin) == ds.UNREAD
    assert ds.chain_answer(110.0, [(0.0, 30.0, "local")], "local", tualatin) == ds.CLEAR
    for quote, figure, _ in tualatin.quotes():
        text = ProvenanceStore().quote(quote)
        assert text, quote
        if figure is not None:
            assert f"{figure:g} feet" in text, (quote, figure)
