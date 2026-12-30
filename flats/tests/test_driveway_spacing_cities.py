"""Driveway spacing in the cities FOLLOWUPS 178 found unchecked: Gresham,
Oregon City, West Linn, Milwaukie, Fairview, Sherwood and Wilsonville.

Each city's figures are the printed ones (flats/config/driveway_spacing.yaml);
the measurement is :mod:`flats.geom.driveway_spacing`'s. A cross street's
half right-of-way is 30 ft in every case below.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from flats.geom import driveway_spacing as ds
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

GRESHAM = "or/multnomah/gresham"
OREGON_CITY = "or/clackamas/oregon-city"
WEST_LINN = "or/clackamas/west-linn"
MILWAUKIE = "or/clackamas/milwaukie"
FAIRVIEW = "or/multnomah/fairview"
SHERWOOD = "or/washington/sherwood"
WILSONVILLE = "or/clackamas/wilsonville"
CITIES = (GRESHAM, OREGON_CITY, WEST_LINN, MILWAUKIE, FAIRVIEW, SHERWOOD, WILSONVILLE)


def _rules(layer: str) -> ds.SpacingRules:
    rules = ds.rules_for(layer)
    assert rules is not None, layer
    return rules


def _at(cross: str | None) -> list[tuple[float, float, str | None]]:
    """One intersection, its centreline at the frontage's start."""
    return [(0.0, 30.0, cross)]


# --- the config ----------------------------------------------------------


def test_every_city_has_an_entry_on_its_own_map() -> None:
    from flats.ingest.sources import load_pipeline

    datasets = load_pipeline().datasets
    for layer in CITIES:
        rules = _rules(layer)
        assert rules.map in datasets and layer in datasets[rules.map].serves, layer


def test_every_unread_class_and_cross_is_a_named_class() -> None:
    for layer, rules in ds.load_rules().items():
        if rules.map is None:
            # No map: every frontage reads unread whatever the classes say
            # (Estacada was the case until its TSP figure was traced,
            # 2026-11-29); named once a map is lent.
            assert not rules.classes, layer
            continue
        named = {*rules.classes.values(), *([rules.unlisted] if rules.unlisted else [])}
        assert set(rules.unread) <= named, layer
        assert not set(rules.unread) & set(rules.frontage), layer
        for r in rules.intersections:
            assert r.unread_cross <= named, (layer, r)
            if r.unread_cross:
                assert r.unread_quote and r.unread_cite, (layer, r)


def test_the_printed_figures() -> None:
    gresham = _rules(GRESHAM)
    by_cross = {frozenset(r.cross): r for r in gresham.intersections}
    assert by_cross[frozenset({"major_arterial", "standard_arterial"})].figure_ft == 100
    assert by_cross[frozenset({"local", "collector", "minor_arterial"})].figure_ft == 45
    assert all(r.basis == "curb_return" for r in gresham.intersections)
    assert set(gresham.unread) == {"minor_arterial", "standard_arterial", "major_arterial"}

    oc = _rules(OREGON_CITY)
    assert {next(iter(r.on)): r.figure_ft for r in oc.intersections} == {
        "arterial": 175, "collector": 100, "local": 25,
    }
    assert not oc.frontage

    wl = _rules(WEST_LINN)
    assert {k: v.figure_ft for k, v in wl.frontage.items()} == {
        "neighborhood_route": 50, "collector": 75, "arterial": 150,
    }
    # The busy streets' own corner distances are asked only of a street line
    # long enough to hold a drive (FOLLOWUPS 368, test_own_line_368).
    (local,) = (r for r in wl.intersections if "local" in r.on)
    assert {
        (on, cross): r.figure_ft
        for r in wl.intersections if r is not local for on in r.on for cross in r.cross
    } == {
        **{("neighborhood_route", c): 50 for c in ("local", "neighborhood_route", "collector", "arterial")},
        ("collector", "arterial"): 100,
        **{("collector", c): 75 for c in ("local", "neighborhood_route", "collector")},
    }
    assert local.figure_ft == 50 and local.basis == "right_of_way_line"

    mw = _rules(MILWAUKIE)
    assert {k: v.figure_ft for k, v in mw.frontage.items()} == {"collector": 300, "arterial": 600}
    assert not mw.intersections

    fv = _rules(FAIRVIEW)
    assert set(fv.unread) == {"collector", "arterial"}
    (local,) = fv.intersections
    assert local.figure_ft == 50 and local.unread_cross == {"collector", "arterial"}

    sw = _rules(SHERWOOD)
    assert sw.frontage["collector"].figure_ft == 100
    assert sw.frontage["arterial"].figure_ft is None
    assert set(sw.unread) == {"neighborhood_route"}
    (local,) = sw.intersections
    assert local.figure_ft == 10 and local.basis == "curb_return"

    wv = _rules(WILSONVILLE)
    # Every lot since Steph 2026-12-05 (2026-12-05-wilsonville-driveway-rules-every-lot).
    assert wv.applies is None
    assert {k: v.figure_ft for k, v in wv.frontage.items()} == {"collector": 100, "arterial": 600}
    (any_street,) = wv.intersections
    assert any_street.figure_ft == 50 and any_street.basis == "curb_return"


def test_the_class_words_off_each_map() -> None:
    def words(layer: str) -> list[str | None]:
        rules = _rules(layer)
        spec = ds.spec_of(rules.map)
        return [rules.class_of_rank(r, spec) for r in sorted(set(spec.rank.values()))]

    # Local, Minor / Standard / Major Collector, Minor / Standard / Major
    # Arterial, Principal Arterial (ODOT), Freeway (ODOT).
    assert words(GRESHAM) == [
        "local", "collector", "collector", "collector",
        "minor_arterial", "standard_arterial", "major_arterial", None, None,
    ]
    assert words(OREGON_CITY) == ["local", "collector", "arterial", "arterial", None]
    assert words(WEST_LINN) == ["local", "neighborhood_route", "collector", "arterial", "arterial", None]
    assert words(MILWAUKIE) == ["local", "neighborhood_route", "collector", "arterial"]
    assert words(FAIRVIEW) == ["local", "collector", "collector", "arterial", "arterial", None]
    assert words(SHERWOOD) == ["local", "neighborhood_route", "collector", "arterial", "arterial"]
    assert words(WILSONVILLE) == ["local", "collector", "arterial", "arterial"]


# --- Gresham PWS 6.03 ----------------------------------------------------


def test_gresham_arterial_frontage_is_unread_whatever_its_length() -> None:
    g = _rules(GRESHAM)
    for cls in ("minor_arterial", "standard_arterial", "major_arterial"):
        assert ds.chain_answer(2000.0, [], cls, g) == ds.UNREAD


def test_gresham_local_frontage_by_a_standard_arterial() -> None:
    g = _rules(GRESHAM)
    # Pass: 100 ft + 30 ft half right-of-way + 35 ft return = 165 ft to the
    # drive's centre, and half the 12 ft drive: 171 ft.
    assert ds.chain_answer(171.0, _at("standard_arterial"), "local", g) == ds.CLEAR
    # A centreline 100 ft out fits on 120 ft, the pass does not: unread.
    assert ds.chain_answer(120.0, _at("standard_arterial"), "local", g) == ds.UNREAD
    # 60 ft: short of 100 ft at every placement.
    assert ds.chain_answer(60.0, _at("major_arterial"), "local", g) == ds.BLOCKED


def test_gresham_local_frontage_by_a_local_street_takes_45_ft() -> None:
    g = _rules(GRESHAM)
    # 45 + 30 + 35 = 110 to the drive's centre, and half the 12 ft drive: 116
    # (FOLLOWUPS 616; until then a 20 ft apron 5 ft in, 135).
    assert ds.chain_answer(116.0, _at("local"), "local", g) == ds.CLEAR
    assert ds.chain_answer(115.0, _at("minor_arterial"), "collector", g) == ds.UNREAD
    assert ds.chain_answer(40.0, _at("local"), "local", g) == ds.BLOCKED
    # An ODOT street across (unread) is the strictest, for a pass only.
    assert ds.chain_answer(140.0, _at(None), "local", g) == ds.UNREAD


def test_gresham_mid_block_lot_clears() -> None:
    assert ds.chain_answer(60.0, [], "local", _rules(GRESHAM)) == ds.CLEAR


# --- Oregon City 16.12.035.A-B -------------------------------------------


def test_oregon_city_holds_the_pod_to_the_street_corner_distance() -> None:
    oc = _rules(OREGON_CITY)
    # Arterial: 175 + 30 + 20 + 5 = 230.
    assert ds.chain_answer(300.0, _at("local"), "arterial", oc) == ds.CLEAR
    assert ds.chain_answer(150.0, _at("local"), "arterial", oc) == ds.BLOCKED
    # Collector: 100 ft.
    assert ds.chain_answer(160.0, _at("local"), "collector", oc) == ds.CLEAR
    assert ds.chain_answer(90.0, _at("local"), "collector", oc) == ds.BLOCKED
    # Local: 25 + 30 + 20 + 5 = 80.
    assert ds.chain_answer(100.0, _at("collector"), "local", oc) == ds.CLEAR
    assert ds.chain_answer(60.0, _at("local"), "local", oc) == ds.UNREAD
    assert ds.chain_answer(20.0, _at("local"), "local", oc) == ds.BLOCKED


# --- West Linn 48.060 and TSP Table 15 -----------------------------------


def test_west_linn_bars_the_busier_classes() -> None:
    wl = _rules(WEST_LINN)
    for cls in ("neighborhood_route", "collector", "arterial"):
        assert ds.chain_answer(2000.0, [], cls, wl) == ds.BLOCKED


def test_west_linn_local_frontage_takes_50_ft() -> None:
    wl = _rules(WEST_LINN)
    # 50 + 30 + 20 + 5 = 105.
    assert ds.chain_answer(120.0, _at("arterial"), "local", wl) == ds.CLEAR
    assert ds.chain_answer(100.0, _at("local"), "local", wl) == ds.UNREAD
    assert ds.chain_answer(40.0, _at("local"), "local", wl) == ds.BLOCKED


# --- Milwaukie 12.16.040 -------------------------------------------------


def test_milwaukie_bars_collectors_and_arterials_only() -> None:
    mw = _rules(MILWAUKIE)
    assert ds.chain_answer(2000.0, [], "collector", mw) == ds.BLOCKED
    assert ds.chain_answer(2000.0, [], "arterial", mw) == ds.BLOCKED
    # (B)(5)(a)'s 45 ft relieves an existing lot by its own words.
    assert ds.chain_answer(30.0, _at("arterial"), "local", mw) == ds.CLEAR
    assert ds.chain_answer(30.0, _at("local"), "neighborhood_route", mw) == ds.CLEAR


# --- Fairview 19.162.020(G) ----------------------------------------------


def test_fairview_busy_frontage_is_unread() -> None:
    fv = _rules(FAIRVIEW)
    assert ds.chain_answer(2000.0, [], "collector", fv) == ds.UNREAD
    assert ds.chain_answer(2000.0, [], "arterial", fv) == ds.UNREAD


def test_fairview_local_frontage() -> None:
    fv = _rules(FAIRVIEW)
    # By a local street: 50 + 30 + 20 + 5 = 105.
    assert ds.chain_answer(120.0, _at("local"), "local", fv) == ds.CLEAR
    assert ds.chain_answer(40.0, _at("local"), "local", fv) == ds.BLOCKED
    # By a collector (a stop or signal may stand there; its TSP figure is
    # not held): unread within 150 + 30 + 25 = 205 ft ...
    assert ds.chain_answer(120.0, _at("collector"), "local", fv) == ds.UNREAD
    assert ds.chain_answer(250.0, _at("arterial"), "local", fv) == ds.CLEAR
    # ... and failed only on the code's own 50 ft.
    assert ds.chain_answer(40.0, _at("collector"), "local", fv) == ds.BLOCKED


def test_fairview_holds_every_corner_lot(monkeypatch) -> None:
    # Ruling 2026-11-14-fairview-hold-every-corner: a stop-sign corner is not
    # mapped, so a corner lot is never clear, even on local streets with no
    # intersection in reach; a mid-block lot so placed still clears.
    fv = _rules(FAIRVIEW)
    assert fv.corner_hold is not None
    assert fv.corner_hold.ruling == "2026-11-14-fairview-hold-every-corner"
    corner = json.dumps(
        [
            [X0, Y0, X0 + 300, Y0, "F"],
            [X0 + 300, Y0, X0 + 300, Y0 + 300, "S"],
            [X0 + 300, Y0 + 300, X0, Y0 + 300, "R"],
            [X0, Y0 + 300, X0, Y0, "F"],
        ]
    )
    midblock = json.dumps(
        [
            [X0, Y0, X0 + 300, Y0, "F"],
            [X0 + 300, Y0, X0 + 300, Y0 + 300, "S"],
            [X0 + 300, Y0 + 300, X0, Y0 + 300, "R"],
            [X0, Y0 + 300, X0, Y0, "S"],
        ]
    )
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: "local")
    monkeypatch.setattr(ds, "chain_junctions", lambda *a, **k: [])
    network = object()
    assert ds.read_lot(midblock, [0.0], network, None, fv)[0] == ds.CLEAR
    answer, why = ds.read_lot(corner, [0.0, 90.0], network, None, fv)
    assert answer == ds.UNREAD and "corner lot" in why
    # A bend that may be two streets is held the same way.
    assert ds.read_lot(corner, [0.0, 25.0], network, None, fv)[0] == ds.UNREAD
    # Only Fairview holds every corner: the same corner clears in Oregon City.
    assert ds.read_lot(corner, [0.0, 90.0], network, None, _rules(OREGON_CITY))[0] == ds.CLEAR
    assert all(_rules(c).corner_hold is None for c in CITIES if c != FAIRVIEW)


# --- Sherwood 16.106.040.M.2 ---------------------------------------------


def test_sherwood_classes() -> None:
    sw = _rules(SHERWOOD)
    assert ds.chain_answer(2000.0, [], "collector", sw) == ds.BLOCKED
    assert ds.chain_answer(2000.0, [], "arterial", sw) == ds.BLOCKED
    assert ds.chain_answer(2000.0, [], "neighborhood_route", sw) == ds.UNREAD


def test_sherwood_local_frontage() -> None:
    sw = _rules(SHERWOOD)
    # By a local street: 10 + 30 + 35 + 20 + 5 = 100.
    assert ds.chain_answer(110.0, _at("local"), "local", sw) == ds.CLEAR
    # 10 ft centreline to centreline fails no frontage long enough to read.
    assert ds.chain_answer(60.0, _at("local"), "local", sw) == ds.UNREAD
    # By a collector: the standing queue holds it unread within 150 + 30 + 35.
    assert ds.chain_answer(110.0, _at("collector"), "local", sw) == ds.UNREAD
    assert ds.chain_answer(260.0, _at("neighborhood_route"), "local", sw) == ds.CLEAR


# --- Wilsonville 4.113(.14)D.4.c.ii --------------------------------------


def _corner() -> str:
    return json.dumps(
        [
            [X0, Y0, X0 + 100, Y0, "F"],
            [X0 + 100, Y0, X0 + 100, Y0 + 100, "S"],
            [X0 + 100, Y0 + 100, X0, Y0 + 100, "R"],
            [X0, Y0 + 100, X0, Y0, "F"],
        ]
    )


def _midblock() -> tuple[str, list[float]]:
    edges = [
        [X0, Y0, X0 + 100, Y0, "F"],
        [X0 + 100, Y0, X0 + 100, Y0 + 200, "S"],
        [X0 + 100, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
    return json.dumps(edges), [0.0]


def test_wilsonville_reaches_every_lot(monkeypatch) -> None:
    # Steph 2026-12-05 (2026-12-05-wilsonville-driveway-rules-every-lot): a
    # single arterial frontage is barred too, and PWS 201.2.23(e)'s 50 ft from
    # the nearest intersection holds a corner driveway on local streets.
    wv = _rules(WILSONVILLE)
    midblock, bearings = _midblock()
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: "arterial")
    assert ds.read_lot(midblock, bearings, None, None, wv)[0] == ds.BLOCKED
    assert ds.read_lot(_corner(), [0.0, 90.0], None, None, wv)[0] == ds.BLOCKED
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: "local")
    # No centrelines here, so the 50 ft from an intersection is unread.
    assert ds.read_lot(midblock, bearings, None, None, wv)[0] == ds.UNREAD
    assert ds.chain_answer(100.0, [], "local", wv) == ds.CLEAR
    assert ds.read_lot(_corner(), [0.0, 90.0], None, None, wv)[0] != ds.CLEAR
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: None)
    assert ds.read_lot(_corner(), [0.0, 90.0], None, None, wv)[0] == ds.UNREAD


# --- the lot answer ------------------------------------------------------


def test_an_unread_frontage_reads_through_read_lot(monkeypatch) -> None:
    midblock, bearings = _midblock()
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules, *_: "standard_arterial")
    answer, why = ds.read_lot(midblock, bearings, None, None, _rules(GRESHAM))
    assert answer == ds.UNREAD and "not measured" in why


# --- the screen ----------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    from flats.score import relief, slack

    return slack.load_policy(), relief.load_policy()


def _screen(corpus, policies, row):
    from flats.designs.model import load_catalog
    from flats.ingest.quadfit import lot_from_row, screen_lot

    (s,) = screen_lot(
        lot_from_row(row, corpus.layers),
        [load_catalog().latest("pod56x36")],
        rules=corpus,
        policy=policies[0],
        relief=policies[1],
        step_deg=30.0,
    )
    return s


@pytest.mark.parametrize(
    "jurisdiction,zone",
    [
        ("gresham", "LDR-7"),
        ("oregon_city", "R-5"),
        ("west_linn", "R-10"),
        ("milwaukie", "R-MD"),
        ("fairview", "R-6"),
        ("sherwood", "MDRL"),
        ("wilsonville", "R"),
    ],
)
def test_a_lot_nothing_read_is_held_and_a_clear_one_is_not(corpus, policies, jurisdiction, zone) -> None:
    from flats.score import flags as flag_plan
    from flats.score.screen import DRIVEWAY_SPACING_BLOCKED, DRIVEWAY_SPACING_UNREAD
    from flats.tests.test_utility_easement import lot_row

    held = _screen(corpus, policies, lot_row(120.0, 200.0, jurisdiction=jurisdiction, zone=zone, driveway_spacing=None))
    assert held.signed.colour is not flag_plan.Colour.green
    assert DRIVEWAY_SPACING_UNREAD in held.signed.reasons
    blocked = _screen(
        corpus, policies,
        lot_row(120.0, 200.0, jurisdiction=jurisdiction, zone=zone, driveway_spacing=ds.BLOCKED,
                driveway_spacing_why="collector"),
    )
    assert blocked.signed.colour is not flag_plan.Colour.green
    assert DRIVEWAY_SPACING_BLOCKED in blocked.signed.reasons
    clear = _screen(corpus, policies, lot_row(120.0, 200.0, jurisdiction=jurisdiction, zone=zone, driveway_spacing=ds.CLEAR))
    assert DRIVEWAY_SPACING_UNREAD not in clear.signed.reasons
    assert DRIVEWAY_SPACING_BLOCKED not in clear.signed.reasons


# --- Gresham's map omits the Regional Center (FOLLOWUPS 194 item 4) ------


def _gresham_omitted(osm: str, metro_type: int, *, unlisted: int | None = 0):
    """A Gresham lot 400 ft from any corner, on a street the city's layer
    does not draw (NE Kelly Ave, NW 5th St ... are not in its 4,419 lines)."""
    from shapely.geometry import LineString

    from flats.geom.durham_apron import StreetNetwork
    from flats.geom.street_class import build

    edges = [
        [X0, Y0, X0 + 100, Y0, "F"],
        [X0 + 100, Y0, X0 + 100, Y0 + 200, "S"],
        [X0 + 100, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
    front = LineString(((X0 - 400, Y0 - 20), (X0 + 500, Y0 - 20)))
    cmap = build(
        [GRESHAM], [], [], [], [front], ["NE KELLY AVE"], [metro_type],
        unlisted=unlisted, osm=[front], osm_classes=[osm], key="street_class_gresham",
    )
    network = StreetNetwork.build([front], ["NE KELLY AVE"])
    return json.dumps(edges), [0.0], network, cmap


def test_gresham_reads_a_street_its_map_omits_quiet_where_metro_and_osm_agree() -> None:
    g = _rules(GRESHAM)
    assert g.quiet_unlisted is not None
    assert g.quiet_unlisted.ruling == "2026-10-09-quiet-street-both-agree"
    assert g.class_of_rank(g.quiet_unlisted.rank, ds.spec_of(g.map)) == "local"
    edges, bearings, network, cmap = _gresham_omitted("residential", 1500)
    answer, why = ds.read_lot(edges, bearings, network, cmap, g)
    assert answer == ds.CLEAR, why
    # Before: the map as the city draws it ranks nothing it omits.
    edges, bearings, network, cmap = _gresham_omitted("residential", 1500, unlisted=None)
    answer, why = ds.read_lot(edges, bearings, network, cmap, g)
    assert answer == ds.UNREAD and "street class not read" in why


@pytest.mark.parametrize("osm,metro", [("tertiary", 1500), ("residential", 1400)])
def test_gresham_omitted_street_stays_unread_where_metro_and_osm_disagree(osm, metro) -> None:
    g = _rules(GRESHAM)
    edges, bearings, network, cmap = _gresham_omitted(osm, metro)
    answer, why = ds.read_lot(edges, bearings, network, cmap, g)
    assert answer == ds.UNREAD and "street class not read" in why


@pytest.mark.parametrize("zone", ["DRL-1", "DRL-2", "DCC", "DTM", "DMU", "DEM", "DCL"])
def test_gresham_downtown_keeps_the_map_as_drawn(zone) -> None:
    """GDC 4.1142(B)(7): on the Downtown Local street type a curb cut needs
    the City's permission; the quiet reading does not answer that."""
    g = _rules(GRESHAM)
    edges, bearings, network, cmap = _gresham_omitted("residential", 1500)
    held = ds.map_for(g, cmap, zone)
    assert held is not None and held.unlisted is None
    answer, why = ds.read_lot(edges, bearings, network, held, g)
    assert answer == ds.UNREAD and "street class not read" in why
    assert ds.map_for(g, cmap, "LDR-5") is cmap


def test_gresham_load_maps_ranks_the_omitted_street_on_the_spacing_reading_only(monkeypatch) -> None:
    from flats.geom import street_class

    seen = {}

    def fake(sources, pipeline=None, specs=None):
        seen.update(specs or {})
        return ()

    monkeypatch.setattr(street_class, "load_class_maps", fake)
    ds.load_maps(Path("."))
    assert seen["street_class_gresham"].unlisted == 0
    # The city's own map, read for the primary street, is unchanged.
    assert street_class.CLASS_MAPS["street_class_gresham"].unlisted is None


# --- Oregon City, West Linn, Milwaukie: a street the map omits (FOLLOWUPS 194
# leftover, 2026-12-05) ------------------------------------------------------


def _omitted(layer: str, key: str, osm: str, metro_type: int, *, unlisted: int | None = 0,
             drawn: list[tuple[str | None, int | None]] = ()):
    """A lot 400 ft from any corner on a street the city's layer does not
    draw (``drawn`` empty), or draws with the given class values (each line
    untyped where its value is one the map's spec draws with no type)."""
    from flats.geom.street_class import class_untyped
    from shapely.geometry import LineString

    from flats.geom.durham_apron import StreetNetwork
    from flats.geom.street_class import build

    edges = [
        [X0, Y0, X0 + 100, Y0, "F"],
        [X0 + 100, Y0, X0 + 100, Y0 + 200, "S"],
        [X0 + 100, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
    front = LineString(((X0 - 400, Y0 - 20), (X0 + 500, Y0 - 20)))
    lines = [front] * len(drawn)
    cmap = build(
        [layer], lines, ["" for _ in drawn], ["SE NEW ST" for _ in drawn], [front], ["SE NEW ST"],
        [metro_type], [rank for _, rank in drawn],
        unlisted=unlisted, osm=[front], osm_classes=[osm], key=key,
        untyped=[class_untyped(value, ds.spec_of(key)) for value, _ in drawn],
    )
    network = StreetNetwork.build([front], ["SE NEW ST"])
    return json.dumps(edges), [0.0], network, cmap


OMITTING = [
    (OREGON_CITY, "street_class_oregon_city"),
    (WEST_LINN, "street_class_west_linn"),
    (MILWAUKIE, "street_class_milwaukie"),
]


@pytest.mark.parametrize("layer,key", OMITTING)
def test_a_street_the_city_map_omits_reads_quiet_where_metro_and_osm_agree(layer, key) -> None:
    r = _rules(layer)
    assert r.map == key
    assert r.quiet_unlisted is not None
    assert r.quiet_unlisted.ruling == "2026-10-09-quiet-street-both-agree"
    assert not r.quiet_unlisted.held_zones
    assert r.class_of_rank(r.quiet_unlisted.rank, ds.spec_of(r.map)) == "local"
    edges, bearings, network, cmap = _omitted(layer, key, "residential", 1500)
    answer, why = ds.read_lot(edges, bearings, network, cmap, r)
    assert answer == ds.CLEAR, why
    # Before: the map as the city draws it ranks nothing it omits.
    edges, bearings, network, cmap = _omitted(layer, key, "residential", 1500, unlisted=None)
    answer, why = ds.read_lot(edges, bearings, network, cmap, r)
    assert answer == ds.UNREAD and "street class not read" in why


@pytest.mark.parametrize("layer,key", OMITTING)
@pytest.mark.parametrize("osm,metro", [("tertiary", 1500), ("residential", 1400)])
def test_an_omitted_street_stays_unread_where_metro_and_osm_disagree(layer, key, osm, metro) -> None:
    r = _rules(layer)
    edges, bearings, network, cmap = _omitted(layer, key, osm, metro)
    answer, why = ds.read_lot(edges, bearings, network, cmap, r)
    assert answer == ds.UNREAD and "street class not read" in why


#: The value each map draws a street with and no type (Steph 2026-12-07,
#: rulings.yaml 2026-12-07-untyped-street-both-agree).
UNTYPED = {
    "street_class_oregon_city": ["Unclassified - In Area, but not a valid street"],
    "street_class_west_linn": ["10"],
    "street_class_milwaukie": [None, "", "Proposed Local", "Proposed Neighborhood Routes"],
}


@pytest.mark.parametrize("layer,key", OMITTING)
def test_a_line_the_map_draws_without_a_type_reads_quiet_where_metro_and_osm_agree(layer, key) -> None:
    """West Linn's CITYCLASS 10 (no legend entry), Oregon City's
    "Unclassified - In Area, but not a valid street", Milwaukie's blank or
    Proposed values: the map draws the street with no type, and it is read as
    a street the map leaves out (Steph 2026-12-07, "trust if both agree")."""
    r = _rules(layer)
    for value in UNTYPED[key]:
        edges, bearings, network, cmap = _omitted(layer, key, "residential", 1500, drawn=[(value, None)])
        answer, why = ds.read_lot(edges, bearings, network, cmap, r)
        assert answer == ds.CLEAR, (value, why)


@pytest.mark.parametrize("layer,key", OMITTING)
@pytest.mark.parametrize("osm,metro", [("tertiary", 1500), ("residential", 1400), ("", 1500)])
def test_an_untyped_line_stays_unread_where_metro_and_osm_disagree_or_one_is_silent(layer, key, osm, metro) -> None:
    r = _rules(layer)
    for value in UNTYPED[key]:
        edges, bearings, network, cmap = _omitted(layer, key, osm, metro, drawn=[(value, None)])
        answer, why = ds.read_lot(edges, bearings, network, cmap, r)
        assert answer == ds.UNREAD and "street class not read" in why, (value, why)


@pytest.mark.parametrize("layer,key", OMITTING)
def test_an_untyped_line_stays_unread_where_the_reading_ranks_no_omitted_street(layer, key) -> None:
    """The corner and dedication readings of the same map rank nothing the
    map omits (no ``unlisted``): an untyped line stays unread there."""
    r = _rules(layer)
    value = UNTYPED[key][-1]
    edges, bearings, network, cmap = _omitted(layer, key, "residential", 1500, unlisted=None, drawn=[(value, None)])
    answer, why = ds.read_lot(edges, bearings, network, cmap, r)
    assert answer == ds.UNREAD and "street class not read" in why


@pytest.mark.parametrize("layer,key", OMITTING)
def test_an_untyped_line_beside_a_typed_one_keeps_the_map_as_drawn(layer, key) -> None:
    """A typed line on the same street beside the untyped one: the lines
    disagree, so the street stays unread as before (never read quiet over a
    busier class the map draws)."""
    r = _rules(layer)
    busy = max(ds.spec_of(key).rank.values())
    edges, bearings, network, cmap = _omitted(
        layer, key, "residential", 1500, drawn=[(UNTYPED[key][-1], None), ("busy", busy)]
    )
    answer, why = ds.read_lot(edges, bearings, network, cmap, r)
    assert answer != ds.CLEAR, why


@pytest.mark.parametrize(
    "layer,key,value",
    [(WEST_LINN, "street_class_west_linn", "11"), (WEST_LINN, "street_class_west_linn", "20"),
     (OREGON_CITY, "street_class_oregon_city", "County"),
     (OREGON_CITY, "street_class_oregon_city", "Unclassified - Out of Area")],
)
def test_the_other_unnamed_values_stay_unread(layer, key, value) -> None:
    r = _rules(layer)
    edges, bearings, network, cmap = _omitted(layer, key, "residential", 1500, drawn=[(value, None)])
    answer, why = ds.read_lot(edges, bearings, network, cmap, r)
    assert answer == ds.UNREAD and "street class not read" in why


def test_load_maps_ranks_the_omitted_streets_on_the_spacing_reading_only(monkeypatch) -> None:
    from flats.geom import street_class

    seen = {}

    def fake(sources, pipeline=None, specs=None):
        seen.update(specs or {})
        return ()

    monkeypatch.setattr(street_class, "load_class_maps", fake)
    ds.load_maps(Path("."))
    for _layer, key in OMITTING:
        assert seen[key].unlisted == 0, key
        assert street_class.CLASS_MAPS[key].unlisted is None, key


# --- Happy Valley TSP Table 8-2 (flats/new-cards, 2026-12-04) --------------


def test_happy_valley_bars_collectors_and_arterials_only() -> None:
    hv = _rules("or/clackamas/happy-valley")
    assert hv.map == "street_class_happy_valley" and hv.map_ruling is None
    assert {k: v.figure_ft for k, v in hv.frontage.items()} == {
        "collector": 200, "minor_arterial": 300, "major_arterial": 500,
    }
    assert not hv.intersections and not hv.unread
    for on in ("collector", "minor_arterial", "major_arterial"):
        assert ds.chain_answer(2000.0, [], on, hv) == ds.BLOCKED
    # Neighborhood and Local print only a maximum spacing: no rule to meet.
    assert ds.chain_answer(30.0, _at("major_arterial"), "local", hv) == ds.CLEAR
    assert ds.chain_answer(30.0, _at("collector"), "neighborhood", hv) == ds.CLEAR
    # Local, Neighborhood, Collector, Minor / Major Arterial; Expressway is
    # not in the table, and an undrawn or private line ranks nothing: unread.
    spec = ds.spec_of(hv.map)
    words = [hv.class_of_rank(r, spec) for r in sorted(set(spec.rank.values()))]
    assert words == ["local", "neighborhood", "collector", "minor_arterial", "major_arterial", None]


def test_sandy_holds_the_approach_fifteen_feet_past_the_curb_return() -> None:
    """SDC 17.98.100 E (lane drive-grade, 2026-12-10): the approach's nearest
    edge 15 ft past the point of curvature of the curb return, read past the
    cross street's right-of-way line and the 35 ft return allowance -- 80 ft
    from a 30 ft half-width cross street's centreline, where the 20 ft centre
    to centre of Table 17.98.80.A.1 alone cleared at 20."""
    sandy = _rules("or/clackamas/sandy")
    figures = sorted((r.figure_ft, r.basis) for r in sandy.intersections)
    assert figures == [(15, "curb_return"), (20, "centreline")]
    assert ds.chain_answer(90.0, _at("local"), "local", sandy) == ds.UNREAD
    assert ds.chain_answer(110.0, _at("local"), "local", sandy) == ds.CLEAR
