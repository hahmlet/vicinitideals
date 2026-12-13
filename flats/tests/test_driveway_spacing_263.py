"""Driveway spacing in Multnomah County, Troutdale and Wood Village
(FOLLOWUPS 263 part A, lane drive-spacing-3, 2026-12-12).

Multnomah County's Design and Construction Manual prints Table 1.2.5 in
metres (held as printed, ``figure_m``, read in feet); Troutdale's 2014 TSP
Table 4-8 spaces collectors and arterials only, its county roads read by the
county's rules too; Wood Village prints no spacing of its own and is read on
its county roads only. Every move is GREEN to YELLOW: an entry can hold a
lot, never open one.
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import LineString, box

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

MULTCO = "or/multnomah/_unincorporated"
TROUTDALE = "or/multnomah/troutdale"
WOOD_VILLAGE = "or/multnomah/wood-village"
PUBLIC = 1500
M = 1 / 0.3048


def _text(quote: str) -> str:
    return ProvenanceStore().quote(quote)


# --- metres ------------------------------------------------------------------


def test_the_county_figures_are_held_in_metres_as_printed() -> None:
    county = ds.rules_for(MULTCO)
    want = {
        "neighborhood_collector": 30,
        "major_collector": 45,
        "minor_arterial": 90,
        "major_arterial": 120,
        "principal_arterial": 120,
    }
    assert {c: ds.printed(f.figure_ft, f.metres) for c, f in county.frontage.items()} == want
    for c, m in want.items():
        assert county.frontage[c].metres
        assert county.frontage[c].figure_ft == pytest.approx(m * M)
    # The quote checks see the printed metres, never the converted feet.
    figures = {f for _, f, _ in county.quotes() if f is not None}
    assert figures == {15, 30, 45, 60, 90, 120}


def test_the_setback_takes_the_larger_reading_to_pass_the_smaller_to_fail() -> None:
    county = ds.rules_for(MULTCO)
    by_cross = {frozenset(r.cross): r for r in county.intersections}
    assert by_cross[frozenset({"local"})].figure_ft == pytest.approx(15 * M)
    assert by_cross[frozenset({"local"})].fail_figure_ft is None
    for cross, metres in (
        ({"neighborhood_collector"}, 30),
        ({"major_collector"}, 30),
        ({"minor_arterial"}, 45),
        ({"major_arterial", "principal_arterial"}, 60),
    ):
        r = by_cross[frozenset(cross)]
        assert (ds.printed(r.figure_ft, True), ds.printed(r.fail_figure_ft, True)) == (metres, 15)
        assert r.basis == "curb_return" and r.on == {"local"}
    # The standing-queue rule beside a major collector or arterial.
    unread = set().union(*(r.unread_cross for r in county.intersections))
    assert unread == {"major_collector", "minor_arterial", "major_arterial", "principal_arterial"}
    assert "maximum standing queue length" in _text(by_cross[frozenset({"major_collector"})].unread_quote)


def test_feet_and_metres_together_are_refused() -> None:
    with pytest.raises(ValueError):
        ds._parse("x", {"frontage": {"collector": {"figure_ft": 1, "figure_m": 1, "cite": "c", "quote": "q"}}})
    with pytest.raises(ValueError):
        ds._parse(
            "x",
            {
                "from_intersections": [
                    {
                        "driveway_on": ["local"], "cross": ["local"], "figure_m": 30, "fail_figure_ft": 10,
                        "basis": "centreline", "cite": "c", "quote": "q", "fail_quote": "q",
                    }
                ]
            },
        )


def test_the_table_and_its_scope_are_the_stored_words() -> None:
    county = ds.rules_for(MULTCO)
    text = _text(county.frontage["neighborhood_collector"].quote)
    assert "spacing standards on Multnomah County roadways" in " ".join(text.split())
    assert "Neighborhood Collector" in text
    note = _text("or/multnomah/_unincorporated/dcm.1.2.4.access.txt#L142-L143")
    assert "no minimum spacing standard for single" in note


# --- the county frontage -----------------------------------------------------


def _junction_at(station: float, cls: str | None) -> tuple:
    return (station, 30.0, cls)


def test_a_county_collector_frontage_is_barred() -> None:
    county = ds.rules_for(MULTCO)
    for cls in ("neighborhood_collector", "major_collector", "minor_arterial", "major_arterial"):
        assert ds.chain_answer(400.0, [], cls, county) == ds.BLOCKED


def test_a_county_local_frontage_by_an_arterial_is_never_shown_clear() -> None:
    county = ds.rules_for(MULTCO)
    # 250 ft of frontage, a major arterial meeting it at one end: a 20 ft
    # apron past 60 m (197 ft) + its 30 ft half width + the 35 ft return
    # allowance does not fit, and 15 m (49 ft) is met at the far end.
    got = ds.chain_answer(250.0, [_junction_at(0.0, "major_arterial")], "local", county)
    assert got == ds.UNREAD
    # Far from any junction: clear.
    assert ds.chain_answer(300.0, [], "local", county) == ds.CLEAR
    # A local cross street at one end of a long frontage: 15 m + 30 + 35
    # leaves room.
    assert ds.chain_answer(300.0, [_junction_at(0.0, "local")], "local", county) == ds.CLEAR


def test_a_county_local_frontage_short_of_15_m_everywhere_is_blocked() -> None:
    county = ds.rules_for(MULTCO)
    # 60 ft of frontage between two local junctions: every centreline is
    # within 49 ft (15 m) of one of them.
    got = ds.chain_answer(60.0, [_junction_at(0.0, "local"), _junction_at(60.0, "local")], "local", county)
    assert got == ds.BLOCKED


# --- Troutdale ---------------------------------------------------------------


def test_troutdale_spaces_collectors_and_arterials_only() -> None:
    t = ds.rules_for(TROUTDALE)
    assert {c: f.figure_ft for c, f in t.frontage.items()} == {"collector": 150, "arterial": 530}
    assert t.intersections == ()
    assert t.classes["Neighborhood Collector"] == "local"
    assert "Collector 530 Feet 150 Feet" in " ".join(_text(t.frontage["collector"].quote).split())
    assert "Collector 530 Feet 150 Feet" in _text("or/multnomah/troutdale/tsp.2014.access-management.txt#L32")
    assert "Neighborhood/Local 530 Feet -" in _text("or/multnomah/troutdale/tsp.2014.access-management.txt#L33")
    assert "local and neighborhood streets function to provide access" in " ".join(
        _text("or/multnomah/troutdale/tsp.2014.access-management.txt#L10-L11").split()
    )
    assert ds.chain_answer(200.0, [], "local", t) == ds.CLEAR
    assert ds.chain_answer(200.0, [], "collector", t) == ds.BLOCKED


def test_troutdale_and_wood_village_read_county_roads_by_the_county() -> None:
    for place in (TROUTDALE, WOOD_VILLAGE):
        r = ds.rules_for(place)
        assert r.county_roads is not None and r.county_roads.rules_of == MULTCO
        both = " ".join((_text(r.county_roads.quote) + " " + _text(r.county_roads.quote_also)).split())
        assert "spacing standards on Multnomah County roadways" in both
    assert "Meet Multnomah County access requirements on arterials and collectors" in _text(
        ds.rules_for(TROUTDALE).county_roads.quote
    )
    wv = ds.rules_for(WOOD_VILLAGE)
    assert wv.map == "street_class_multco" and wv.map_ruling and wv.classes == {"UL": "local"}
    assert not wv.frontage and not wv.intersections and wv.street_end is None


def test_the_maps_are_wanted_and_troutdales_is_registered() -> None:
    from flats.ingest.sources import load_pipeline

    wanted = ds.wanted_maps()
    assert {"street_class_troutdale", "street_class_multco"} <= set(wanted)
    entry = load_pipeline().datasets["street_class_troutdale"]
    assert TROUTDALE in entry.serves
    assert "street_class_troutdale" in ds.SPACING_MAPS
    # Read from the repository's copy, checked against the 2022 figure
    # (FOLLOWUPS 263 D9): the snapshot need not hold it.
    assert ds.SPACING_MAPS["street_class_troutdale"].traced == "or/multnomah/troutdale/street-class.geojson"


# --- a dead end on a county road (stem_on_county_road) ------------------------

EDGES = json.dumps(
    [
        [X0, Y0, X0 + 100, Y0, "F"],
        [X0 + 100, Y0, X0 + 100, Y0 + 200, "S"],
        [X0 + 100, Y0 + 200, X0, Y0 + 200, "S"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
)
STEM_X = X0 + 50
END_Y = Y0 - 20


def _troutdale_end(stem_is_county: bool, place: str = TROUTDALE) -> tuple[str, str]:
    """A local stub ending 20 ft short of the lot's frontage, 400 ft long, off
    a local cross street; the county's map draws the stub (as an urban local)
    or nothing. ``place``'s own map is the city's (Troutdale's layer drawing
    every line Local; for Wood Village, the county's lines alone)."""
    jy = END_Y - 400.0
    stem = LineString(((STEM_X, jy), (STEM_X, END_Y)))
    west = LineString(((X0 - 600, jy), (STEM_X, jy)))
    east = LineString(((STEM_X, jy), (X0 + 700, jy)))
    lines = [stem, west, east]
    names = ["ELM CT", "MAIN ST", "MAIN ST"]
    county_lines = [stem] if stem_is_county else [LineString(((X0 + 5000, Y0), (X0 + 5100, Y0)))]
    county = build(
        [MULTCO], county_lines, [""], ["ELM CT"], lines, names, [PUBLIC] * 3, [0],
        key="street_class_multco", access=False,
    )
    if place == TROUTDALE:
        cmap = build(
            [TROUTDALE], lines, ["", "", ""], names, lines, names, [PUBLIC] * 3, [0, 0, 0],
            key="street_class_troutdale", access=False,
        )
    else:
        # The county's map, every street it leaves out read as a quiet one
        # (the entry's unlisted_quiet, Metro and OpenStreetMap agreeing).
        cmap = build(
            [MULTCO], county_lines, [""], ["ELM CT"], lines, names, [PUBLIC] * 3, [0],
            unlisted=0, unlisted_osm=False, key="street_class_multco", access=False,
        )
    network = StreetNetwork.build(lines, names)
    ends = ds.StreetEnds.build(network, [PUBLIC] * 3, [False] * 3)
    fabric = ds.Fabric.build(
        [box(STEM_X - 120, jy + 30, STEM_X - 20, END_Y - 5), box(STEM_X + 20, jy + 30, STEM_X + 120, END_Y - 5)]
    )
    return ds.read_lot(
        EDGES, [0.0], network, cmap, ds.rules_for(place), fabric=fabric, ends=ends, county_map=county
    )


def test_a_troutdale_dead_end_off_the_county_map_clears() -> None:
    answer, why = _troutdale_end(stem_is_county=False)
    assert answer == ds.CLEAR, why
    assert "street end" in why


def test_a_troutdale_dead_end_on_a_county_road_stays_unread() -> None:
    answer, why = _troutdale_end(stem_is_county=True)
    assert answer == ds.UNREAD, why
    assert "may be a county road" in why


def test_a_wood_village_dead_end_on_a_city_street_clears() -> None:
    # No spacing code of its own: a city cul-de-sac has no rule to fail.
    assert ds.rules_for(WOOD_VILLAGE).county_roads_only
    assert not ds.rules_for(TROUTDALE).county_roads_only
    answer, why = _troutdale_end(stem_is_county=False, place=WOOD_VILLAGE)
    assert answer == ds.CLEAR, why
    assert "street end" in why


def test_a_wood_village_dead_end_on_a_county_road_stays_unread() -> None:
    answer, why = _troutdale_end(stem_is_county=True, place=WOOD_VILLAGE)
    assert answer == ds.UNREAD, why
    assert "may be a county road" in why
