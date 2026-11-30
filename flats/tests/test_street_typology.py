"""Beaverton Downtown's street types, traced off Figure 70.15.15.1, and the
building's share of each street frontage read by them (Table 70.20.05.4.A
S1; flats/geom/street_typology.py).

The trace names each RLIS centreline's drawn type and the S1 row its stretch
falls in; a lot's street takes one where its lines all read one; the screen
then owes each street its own row's share, with the primary the street of the
highest type (70.15.15.1.B). A street the figure leaves undrawn keeps the
zone's 90/50 band, held out of GREEN.
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import LineString

from flats.geom import street_typology as st
from flats.rules.loader import AREAS_ROOT, load_rules
from flats.rules.resolver import RuleSet
from flats.score.flags import Colour
from flats.score.screen import BUILDING_OTHER_SHARE, BUILDING_SHARE
from flats.score.slack import Verdict
from flats.tests.test_frontage_caps import quoted
from flats.tests.test_round2_rulings import F, R, S, SS, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

BEAVERTON = "or/washington/beaverton"
DOWNTOWN = ("RC-BC", "RC-OT", "RC-MU", "RC-DT")

LOOP_90 = ("loop", "Loop Streets: Hall and Watson between Canyon and Fourth Street")
LOOP_75 = ("loop", "Loop Streets: Hall and Watson North of Canyon")
COMMERCIAL = ("commercial", "Commercial Streets")
CANYON_70 = ("major", "Major streets: Canyon between Rose Biggi and East")
MAJOR_50 = ("major", "Major streets: All other Major Street frontages")
CONNECTOR_60 = ("connector", "Connector Streets: All other Connector Street frontages")
LOCAL = ("local", "Local Streets")

#: The Downtown table as the corpus prints it, and the band it replaces.
TABLE = [
    ["Loop Streets: Hall and Watson North of Canyon", 75],
    ["Loop Streets: Hall and Watson between Canyon and Fourth Street", 90],
    ["Commercial Streets", 90],
    ["Major streets: Canyon between Rose Biggi and East", 70],
    ["Major streets: All other Major Street frontages", 50],
    ["Connector Streets: All other Connector Street frontages", 60],
    ["Local Streets", 75],
]
TYPED = {
    "building_frontage_min_pct": 90,
    "building_frontage_min_pct_least": 50,
    "building_frontage_min_pct_by_street_type": TABLE,
    "setback_front_max_ft": 20,
}


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


# --- the trace --------------------------------------------------------------


def _traced() -> dict:
    return json.loads((AREAS_ROOT / st.TRACED).read_text(encoding="utf-8"))


def test_the_trace_is_drawn_provenance_with_every_type_and_row() -> None:
    data = _traced()
    src = data["source"]
    assert src["drawn"] is True
    assert "70.15.15.1" in src["map"]
    got = {}
    for f in data["features"]:
        p = f["properties"]
        assert p["street_type"] in st.TYPES
        # An undrawn line carries no row; a drawn one always does.
        assert (p["row"] is None) == (p["street_type"] == st.UNDRAWN), p
        got[p["street_type"]] = got.get(p["street_type"], 0) + 1
    assert got == src["counts"]
    assert got["undrawn"] > 0 and set(got) == st.TYPES


def test_every_traced_row_is_a_row_the_table_prints(corpus: RuleSet) -> None:
    rows = {p["row"] for p in (f["properties"] for f in _traced()["features"]) if p["row"]}
    for zone in DOWNTOWN:
        table = corpus.resolve(BEAVERTON, zone).values["building_frontage_min_pct_by_street_type"].value
        printed = {r[0] for r in table}
        assert rows == printed, zone
        # Each row's type is the head of its words.
        for f in _traced()["features"]:
            p = f["properties"]
            if p["row"]:
                assert p["row"].lower().startswith(p["street_type"]), p


def test_the_primary_order_is_the_codes() -> None:
    assert [st.primary_rank(t) for t in ("loop", "commercial", "connector", "major", "local")] == [0, 1, 2, 3, 4]
    with pytest.raises(ValueError):
        st.primary_rank("undrawn")


def _beside(rlis: int, offset: float, frac: tuple[float, float] = (0.25, 0.75)):
    """A lot line ``offset`` ft off traced line ``rlis`` along the given
    stretch of it, as an Edge."""
    feat = next(f for f in _traced()["features"] if f["properties"]["rlis_localid"] == rlis)
    line = LineString(feat["geometry"]["coordinates"])
    a, b = (line.interpolate(t, normalized=True) for t in frac)
    seg = LineString([a, b]).offset_curve(offset)
    (x1, y1), (x2, y2) = seg.coords[0], seg.coords[-1]
    return _edges([(x1, y1, x2, y2, F)], [0.0]).edges[0]


def test_a_lot_line_reads_the_traced_street_it_fronts() -> None:
    traced = st.load_street_typology()
    # Hall between Canyon and Fourth: the 90 Loop row.
    assert traced.edge_kind(_beside(208776, 30.0)) == LOOP_90
    # Canyon between Rose Biggi and East: 70.
    assert traced.edge_kind(_beside(208681, -30.0)) == CANYON_70
    assert traced.edge_kind(_beside(208574, 30.0)) == LOCAL
    # 124th, which the figure leaves undrawn: no type, ever.
    assert traced.edge_kind(_beside(208223, 30.0)) is False
    # Far from any traced street: nothing read.
    far = _edges([(7600000.0, 660000.0, 7600100.0, 660000.0, F)], [0.0]).edges[0]
    assert traced.edge_kind(far) is None


def test_a_street_takes_a_type_only_where_its_lines_agree() -> None:
    traced = st.load_street_typology()
    hall = _beside(208776, 30.0)
    assert traced.chain_kind([hall]) == LOOP_90
    # One line undrawn unseats the whole street.
    assert traced.chain_kind([hall, _beside(208223, 30.0)]) is None
    # Two rows on one street: no one share.
    assert traced.chain_kind([hall, _beside(208574, 30.0)]) is None


def test_only_downtown_lots_on_beavertons_layer_read_the_figure() -> None:
    lot = _edges(
        [(0, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0, 90.0]
    )
    assert st.observed_typology(lot, BEAVERTON, "RC-E") == ()
    assert st.observed_typology(lot, "or/multnomah/gresham", "RC-DT") == ()
    assert st.observed_typology(None, BEAVERTON, "RC-DT") == ()
    # In the zone, one answer per street, None where nothing is traced.
    assert st.observed_typology(lot, BEAVERTON, "RC-DT") == (None, None)
    # A real lot on Hall between Canyon and Fourth reads the 90 Loop row.
    front, back = _beside(208776, 30.0), _beside(208776, 130.0)
    hall = _edges(
        [
            (front.x1, front.y1, front.x2, front.y2, F),
            (front.x2, front.y2, back.x2, back.y2, S),
            (back.x2, back.y2, back.x1, back.y1, R),
            (back.x1, back.y1, front.x1, front.y1, S),
        ],
        [front.bearing_deg],
    )
    assert st.observed_typology(hall, BEAVERTON, "RC-DT") == (LOOP_90,)


# --- the screen -------------------------------------------------------------


def test_a_typed_street_fails_below_its_own_share_where_the_band_held() -> None:
    # 56 over 100 is 56 percent: between the band's 50 and 90, held.
    band = run(facts(street_lines_ft=(100.0,), building_frontage_pct=(56.0,)), rules(**TYPED, setback_side_ft=20))
    assert band.colour is Colour.yellow
    assert "MEASURE-FRONTAGE-STREET" in codes(band)
    # A Local owes 75, and inside 20 ft side yards (60 ft) no second pod
    # stands: RED.
    local = run(
        facts(street_lines_ft=(100.0,), street_line_typology=(LOCAL,), building_frontage_pct=(56.0,)),
        rules(**TYPED, setback_side_ft=20),
    )
    assert check(local, BUILDING_SHARE).verdict is not Verdict.passes
    assert local.colour is Colour.red
    # The other Major frontages owe 50: drawn at 56, it passes.
    major = run(
        facts(street_lines_ft=(100.0,), street_line_typology=(MAJOR_50,), building_frontage_pct=(56.0,)),
        rules(**TYPED, setback_side_ft=20),
    )
    assert check(major, BUILDING_SHARE).verdict is Verdict.passes
    assert check(major, BUILDING_SHARE).threshold == 50
    assert major.colour is Colour.green
    # Not drawn: held on the placement, not on the street type.
    held = run(facts(street_lines_ft=(100.0,), street_line_typology=(MAJOR_50,)), rules(**TYPED))
    assert check(held, BUILDING_SHARE) is None
    assert "MEASURE-BUILDING-FRONTAGE" in codes(held)
    assert "MEASURE-FRONTAGE-STREET" not in codes(held)


def test_a_wide_typed_street_more_pods_fill_is_yellow() -> None:
    # 200 ft of Major: three pods fill 84, past its 50.
    got = run(facts(street_lines_ft=(200.0,), street_line_typology=(MAJOR_50,)), rules(**TYPED))
    assert got.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(got)


def test_the_primary_is_the_street_of_the_highest_type() -> None:
    # A 150 ft Major the pod fills to 37 beside a 70 ft Connector it fills
    # to 80: the Connector ranks first and is the primary, so not RED.
    lot = dict(street_lines_ft=(150.0, 70.0), corner=True, street_line_typology=(MAJOR_50, CONNECTOR_60))
    got = run(facts(**lot), rules(**TYPED, setback_side_ft=20))
    assert got.colour is not Colour.red
    # GREEN needs the drawn plan to fill the primary to its 60 and the
    # Major to its own full 50 (S2's drop is not taken).
    green = run(facts(**lot, building_frontage_pct=(52.0, 80.0)), rules(**TYPED))
    assert check(green, BUILDING_SHARE).verdict is Verdict.passes
    assert check(green, BUILDING_SHARE).threshold == 60
    assert check(green, BUILDING_OTHER_SHARE).threshold == 50
    assert green.colour is Colour.green
    # The Major at 40 would pass only on a drop: held, never passed.
    short = run(facts(**lot, building_frontage_pct=(40.0, 80.0)), rules(**TYPED))
    assert short.colour is not Colour.green
    assert "MEASURE-BUILDING-FRONTAGE" in codes(short)


def test_the_other_street_never_makes_the_lot_red() -> None:
    # A Loop 60 ft (93 percent, past 90) beside a 300 ft Local: the Local
    # cannot be filled by one pod, and no ruling makes that RED.
    lot = dict(street_lines_ft=(60.0, 300.0), corner=True, street_line_typology=(LOOP_90, LOCAL))
    got = run(facts(**lot), rules(**TYPED, setback_side_ft=20))
    assert got.colour is not Colour.red
    # The Loop primary 60 ft short of the pod's 90 on a 150 ft line: RED.
    red = run(
        facts(street_lines_ft=(150.0, 60.0), corner=True, street_line_typology=(LOOP_90, LOCAL)),
        rules(**TYPED, setback_side_ft=40),
    )
    assert check(red, BUILDING_SHARE).threshold == 90
    assert check(red, BUILDING_SHARE).verdict is not Verdict.passes
    assert red.colour is Colour.red


def test_two_streets_of_one_type_leave_the_pick_to_the_applicant() -> None:
    lot = dict(street_lines_ft=(80.0, 80.0), corner=True, street_line_typology=(CONNECTOR_60, CONNECTOR_60))
    for drawn in ((70.0, 62.0), (62.0, 70.0)):
        got = run(facts(**lot, building_frontage_pct=drawn), rules(**TYPED))
        assert check(got, BUILDING_SHARE).verdict is Verdict.passes


def test_an_untyped_street_keeps_the_band() -> None:
    for typology in ((LOCAL, None), (None, None), (LOCAL,), ()):
        lot = facts(street_lines_ft=(80.0, 150.0), corner=True, street_line_typology=typology,
                    building_frontage_pct=(70.0, 40.0))
        got = run(lot, rules(**TYPED))
        assert got.colour is not Colour.green, typology
        assert "MEASURE-FRONTAGE-STREET" in codes(got), typology
    # A row the table does not print: the band.
    stray = facts(street_lines_ft=(100.0,), street_line_typology=(("local", "Alleys"),), building_frontage_pct=(56.0,))
    assert "MEASURE-FRONTAGE-STREET" in codes(run(stray, rules(**TYPED)))
    # And a zone with no table ignores the typology.
    band = {k: v for k, v in TYPED.items() if k != "building_frontage_min_pct_by_street_type"}
    plain = facts(street_lines_ft=(100.0,), street_line_typology=(LOCAL,), building_frontage_pct=(56.0,))
    assert "MEASURE-FRONTAGE-STREET" in codes(run(plain, rules(**band)))


# --- the corpus -------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules(strict=True))


@pytest.mark.parametrize("zone", DOWNTOWN)
def test_downtown_prints_its_share_row_by_row(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(BEAVERTON, zone).values["building_frontage_min_pct_by_street_type"]
    table = dict((r[0], r[1]) for r in got.value)
    assert len(table) == 12
    assert table["Loop Streets: Hall and Watson between Canyon and Fourth Street"] == 90
    assert table["Commercial Streets"] == 90
    assert table["Major streets: All other Major Street frontages"] == 50
    assert table["Local Streets"] == 75
    text = quoted(got.prov.quote)
    assert "Local Streets" in text and "75" in text
