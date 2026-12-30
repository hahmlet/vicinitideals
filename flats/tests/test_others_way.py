"""Somebody else's road or driveway on the lot (FOLLOWUPS 336, fg8 W1 and W2).

22E07DC02206 sat GREEN with SE Tracie Ln's pavement drawn over, 21E01DB02620
with its rear neighbour's only driveway under the parking. The contracts:

* a strip measured off the aerial comes off the lot; where the place's code runs
  the yard from the easement the lot line moves to the strip's edge, where it
  runs it from the lot line the line stays and nothing stands on the strip;
* a way nobody measured holds a would-be GREEN at YELLOW, in words;
* a cleared lot, a lot in no row and a RED lot are untouched;
* the lot's own drive may cross a private road's strip, never a neighbour's
  driveway; no lot moves toward GREEN.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom import driveway_spacing, flag_lot  # noqa: E402
from flats.geom import others_way as ow  # noqa: E402
from flats.ingest import held_plan, moved_line, shared_drive, state_highway  # noqa: E402
from flats.ingest.quadfit import envelope_for, lot_from_row, screen_lot  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_plan_on_carve import _box, _greened, _with  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    X0,
    Y0,
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_shown_green_gates import held_on_its_own, triage_only_yellow  # noqa: E402
from flats.tests.test_split_zone import D, W, big_row  # noqa: E402

pytestmark = pytest.mark.unit

STORE = Path(__file__).resolve().parents[1] / "provenance" / "docs"
CLACKAMAS = "or/clackamas/_unincorporated"
PORTLAND = "or/multnomah/portland"
TLID = "1S2E20AA -15100"
EAST = (X0 + W, Y0, X0 + W, Y0 + D)


def _way(**over) -> ow.Way:
    base = dict(
        tlid=TLID, status=ow.MEASURED, kind=ow.NEIGHBOUR_DRIVE, line=EAST, depth_ft=12.0,
        serves="1S2E20AA -15200", source="aerial", seen="2026-12-23",
    )
    return ow.Way(**{**base, **over})


def _bridged(layer: str, *ways: ow.Way, **over):
    row = big_row(jurisdiction="oregon_city", zone="R-6", **over)
    counts = ow.with_ways([row], lambda _r: layer, {TLID: ways})
    return row, counts


def _ground(row) -> object:
    return shapely.from_wkb(bytes(row["lot_wkb"]))


# --- the tables ---------------------------------------------------------------


def test_every_row_of_the_tables_is_whole_and_a_look_beats_the_maps() -> None:
    seen, both = ow.load(ow.TABLE, None), ow.load()
    assert {w.status for ways in seen.values() for w in ways} == set(ow.STATUSES)
    assert set(seen) < set(both) and all(both[t] == ways for t, ways in seen.items())
    unseen = [w for t, ways in both.items() if t not in seen for w in ways]
    assert unseen and {w.status for w in unseen} == {ow.LIKELY}
    for ways in both.values():
        assert len({w.status for w in ways}) == 1, ways[0].tlid
        for w in ways:
            assert re.fullmatch(r"\d{4}-\d\d-\d\d", w.seen), w.tlid


def test_the_finding_lots_are_in_the_table() -> None:
    table = ow.load()
    # 22E07DC02206 has two: its side of the road, and the road's round end past its south corner.
    # 21E01DB02623 was read clear on a photo laid 3.6 ft off its lot line (FOLLOWUPS 586).
    for tlid, *depths in (("22E07DC02206", 11, 12), ("21E01DB02620", 16.5), ("22E17DA00100", 7),
                          ("1N2E27BA -03700", 17), ("21E01DB02623", 5)):
        assert [(way.status, way.depth_ft) for way in table[tlid]] == [(ow.MEASURED, d) for d in depths], tlid


@pytest.mark.parametrize(
    "bad",
    [{"status": "maybe"}, {"kind": "alley"}, {"source": ""}, {"depth_ft": None}, {"line": None},
     {"path": ((0.0, 0.0), (1.0, 1.0)), "width_ft": 12.0}],
)
def test_a_row_that_says_too_little_or_two_things_is_refused(bad) -> None:
    with pytest.raises(ValueError):
        _way(**bad)


def test_the_cites_say_where_the_yard_is_measured_from() -> None:
    def said(cite: str) -> str:
        path, _, span = cite.partition("#L")
        a, _, b = span.partition("-L")
        return " ".join((STORE / path).read_text(encoding="utf-8").splitlines()[int(a) - 1 : int(b or a)])

    for layer, place in ow.places().items():
        assert place.doc, layer
        for cite in place.doc:
            assert said(cite).strip(), cite
    assert "easement granted" in said(ow.place_for(CLACKAMAS).doc[0])
    assert "easement for public travel" in " ".join(said(c) for c in ow.place_for("or/washington/_unincorporated").doc)
    assert ow.place_for("or/washington/_unincorporated").datum("S") == ow.EASEMENT
    assert ow.place_for("or/washington/beaverton").datum("F") == ow.EASEMENT
    assert ow.place_for("or/washington/beaverton").datum("S") == ow.LOT_LINE
    assert ow.place_for(PORTLAND).datum("F") == ow.LOT_LINE
    # An unread place takes the stricter answer.
    assert ow.place_for("or/nowhere") == ow.Place(ow.EASEMENT, ow.EASEMENT, True)


# --- the bridge ---------------------------------------------------------------


def test_where_the_yard_runs_from_the_easement_the_lot_line_moves() -> None:
    was = big_row(jurisdiction="oregon_city", zone="R-6")
    row, counts = _bridged(CLACKAMAS, _way())
    assert counts == {ow.MEASURED: 1, ow.LIKELY: 0}
    assert _ground(row).equals(shapely.box(X0, Y0, X0 + W - 12, Y0 + D))
    edges = json.loads(row["edges_json"])
    assert [X0 + W - 12, Y0, X0 + W - 12, Y0 + D, "S"] in edges
    assert [X0, Y0, X0 + W - 12, Y0, "F"] in edges
    assert row["area_sqft"] == pytest.approx(was["area_sqft"] - 12 * D)
    assert row["lot_width_ft"] == was["lot_width_ft"] - 12
    # Quadfit's own envelope stood its yard off the old line; it moves too.
    old, new = (shapely.from_wkb(bytes(r["wkb"])) for r in (was, row))
    assert new.bounds[2] <= old.bounds[2] - 12 + 0.01 or new.bounds[2] <= X0 + W - 12
    assert ow.OFF_KEY not in row


def test_where_the_yard_runs_from_the_lot_line_the_strip_is_ground_nothing_stands_on(corpus) -> None:  # noqa: F811
    was = big_row(jurisdiction="oregon_city", zone="R-6")
    row, _ = _bridged(PORTLAND, _way())
    assert row["lot_wkb"] == was["lot_wkb"] and row["edges_json"] == was["edges_json"]
    assert row["area_sqft"] == was["area_sqft"]
    lot = lot_from_row(row, corpus.layers)
    strip = shapely.box(X0 + W - 12, Y0, X0 + W, Y0 + D)
    assert lot.others_way.off.symmetric_difference(strip).area < 0.01
    assert lot.others_way.no_drive.equals(lot.others_way.off)


def test_the_envelope_keeps_off_the_strip(corpus, policies) -> None:  # noqa: F811
    rules = {}
    for name, ways in (("bare", ()), ("strip", (_way(depth_ft=30.0),))):
        row, _ = _bridged(PORTLAND, *ways)
        lot = lot_from_row(row, corpus.layers)
        (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
        rules[name] = s.envelope.geom
    assert callable(envelope_for)
    strip = shapely.box(X0 + W - 30, Y0, X0 + W, Y0 + D)
    assert rules["bare"].intersection(strip).area > 100
    assert rules["strip"].intersection(strip).area < 0.01


def test_the_ground_for_steps_and_the_room_kept_for_them_are_clear_of_the_strip(corpus, policies) -> None:  # noqa: F811
    """FOLLOWUPS 578: the yard lets low steps to the lot line, and the strip is
    inside it. The room the next placement keeps stands clear of it too."""
    from flats.designs.model import StairRoom
    from flats.ingest import quadfit

    strip = shapely.box(X0 + W - 12, Y0, X0 + W, Y0 + D)
    for ways, on in (((), True), ((_way(),), False)):
        row, _ = _bridged(PORTLAND, *ways)
        (s,) = screen_lot(lot_from_row(row, corpus.layers), [pod()], rules=corpus, policy=policies[0],
                          relief=policies[1], step_deg=30.0)
        grounds = [quadfit._stair_ground(s, s.lot, dataclasses.replace(s.envelope.setbacks, side_ft=0.0))]
        grounds += quadfit.stair_yards_of(s).ground.values()
        for risers in (0, 1):
            kept = dataclasses.replace(s, design=s.design.reserving(StairRoom(lot_ft=3.0, yard_risers=risers, passes=1)))
            grounds.append(quadfit.stair_lot_of(kept).lot)
        assert any(g.intersection(strip).area > 1.0 for g in grounds) is on
        got = quadfit.cap_inputs(s)["others"]
        assert got is None if on else got.equals(s.lot.others_way.off)


def test_low_steps_stand_in_the_yard_beside_a_way_where_the_place_lets_them(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """FOLLOWUPS 585, 1S118BD01300: a neighbour's driveway through the lot takes
    the side yard past it from the building. Washington County lets a deck of
    30 in. or less into any yard (CDC 418-1.3), so low steps keep off the
    driveway alone; a place that keeps them out of a yard keeps them out there."""
    from flats.designs.model import StairRoom
    from flats.ingest import quadfit
    from flats.rules import step_projections

    monkeypatch.setattr(ow, "load", lambda *a: {TLID: (_middle(),)})
    row, _ = _bridged("or/washington/_unincorporated", _middle(), env_setbacks_json=YARDS)
    way, yard = shapely.box(X0 + 30, Y0, X0 + 50, Y0 + D), shapely.box(X0 + 25, Y0, X0 + 55, Y0 + D)
    lot = lot_from_row(row, corpus.layers)
    assert _same(lot.others_way.off, yard)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    read = step_projections.kept

    def at(place, zone):
        monkeypatch.setattr(step_projections, "kept", lambda j, z, *a, **k: read(place, zone, *a, **k))
        ground = quadfit.stair_yards_of(s).ground
        kept = dataclasses.replace(s, design=s.design.reserving(StairRoom(lot_ft=3.0, yard_risers=1, passes=1)))
        return {n: g.intersection(yard).area for n, g in ground.items()}, quadfit.stair_lot_of(kept).lot

    got, room = at("or/washington/_unincorporated", "R-24")
    # Low steps come up to the way on both sides, behind the street's own ground;
    # a railed unit reads as taller than any figure.
    assert got[1] == got[2] > 800.0 and room.intersection(way).area < 0.01
    assert room.intersection(yard).area == pytest.approx(got[1])
    assert got[0] < 0.01 and got[max(got)] < 0.01
    # Clackamas keeps a deck 10 ft from a front or rear line; an unread place, the whole yard.
    for place, zone in ((CLACKAMAS, "R-10"), ("or/nowhere", "R-1")):
        got, room = at(place, zone)
        assert max(got.values()) < 0.01 and room.intersection(yard).area < 0.01, place
    # A landing at a door level with the ground keeps off the way, as off a lot line.
    assert _same(quadfit.cap_inputs(s)["others"], way)


def test_a_ways_own_ground_off_the_table(monkeypatch) -> None:
    lot = shapely.box(X0, Y0, X0 + W, Y0 + D)
    held = {TLID: (_way(),), "A": (_middle(),), "B": (_way(status=ow.CLEAR),)}
    monkeypatch.setattr(ow, "load", lambda *a: held)
    assert _same(ow.own_ground(TLID.replace(" ", "  "), lot), shapely.box(X0 + W - 12, Y0, X0 + W, Y0 + D))
    assert _same(ow.own_ground("A", lot), shapely.box(X0 + 30, Y0, X0 + 50, Y0 + D))
    assert ow.own_ground("B", lot) is None and ow.own_ground("C", lot) is None


def test_a_private_road_is_not_shut_to_the_lots_own_drive(corpus) -> None:  # noqa: F811
    row, _ = _bridged(PORTLAND, _way(kind=ow.PRIVATE_ROAD, serves="Tracie Ln"))
    got = lot_from_row(row, corpus.layers).others_way
    assert got.off is not None and got.no_drive is None
    assert "the private road Tracie Ln, 12 ft inside the lot line" in got.taken[0]


def test_a_way_through_the_middle_comes_off_everywhere() -> None:
    row, _ = _bridged(PORTLAND, _middle())
    assert ow.of_row(row).off.equals(shapely.box(X0 + 30, Y0, X0 + 50, Y0 + D))
    # The yard goes with it where the code runs one from the easement: a side
    # line lies beyond it on both sides, so 5 ft and not the front's 20
    # (FOLLOWUPS 568). The street and rear lines it runs across are on neither.
    row, _ = _bridged(CLACKAMAS, _middle(), env_setbacks_json=YARDS)
    assert _same(ow.of_row(row).off, shapely.box(X0 + 25, Y0, X0 + 55, Y0 + D))


YARDS = json.dumps({"F": 20, "R": 15, "S": 5})


def _middle(x: float = 40.0, **over) -> ow.Way:
    path = ((X0 + x, Y0 - 5.0), (X0 + x, Y0 + D + 5.0))
    return _way(**{**dict(line=None, depth_ft=None, path=path, width_ft=20.0), **over})


def _same(a, b) -> bool:
    return a.symmetric_difference(b).area < 0.5


def test_each_side_of_a_way_keeps_the_yard_of_the_line_beyond_it() -> None:
    edges = json.loads(big_row()["edges_json"])
    edges[1][4] = "R"  # the east line a rear line, 15 ft
    row, _ = _bridged(CLACKAMAS, _middle(), env_setbacks_json=YARDS)
    row2 = big_row(jurisdiction="oregon_city", zone="R-6", env_setbacks_json=YARDS)
    row2["edges_json"] = json.dumps(edges)
    ow.with_ways([row2], lambda _r: CLACKAMAS, {TLID: (_middle(),)})
    # The ground on the west keeps the east line's yard, and the other way about.
    assert _same(ow.of_row(row2).off, shapely.box(X0 + 15, Y0, X0 + 55, Y0 + D))
    assert not _same(ow.of_row(row2).off, ow.of_row(row).off)
    # Drawn the other way along, the same.
    back = _middle(path=tuple(reversed(_middle().path)))
    row3 = {**big_row(jurisdiction="oregon_city", zone="R-6", env_setbacks_json=YARDS), "edges_json": json.dumps(edges)}
    ow.with_ways([row3], lambda _r: CLACKAMAS, {TLID: (back,)})
    assert _same(ow.of_row(row3).off, ow.of_row(row2).off)


def test_a_way_across_a_corner_takes_the_front_yard() -> None:
    path = ((X0 + W - 60.0, Y0 - 10.0), (X0 + W + 10.0, Y0 + 60.0))
    row, _ = _bridged(CLACKAMAS, _middle(path=path), env_setbacks_json=YARDS)
    ground = shapely.box(X0, Y0, X0 + W, Y0 + D)
    assert _same(ow.of_row(row).off, shapely.LineString(path).buffer(30, cap_style="square").intersection(ground))


def test_a_private_road_takes_at_least_the_front_yard() -> None:
    row, _ = _bridged(CLACKAMAS, _middle(kind=ow.PRIVATE_ROAD, serves="Tracie Ln"), env_setbacks_json=YARDS)
    assert _same(ow.of_row(row).off, shapely.box(X0 + 10, Y0, X0 + 70, Y0 + D))


def test_a_way_with_no_line_beyond_it_or_no_two_sides_keeps_the_largest_yard() -> None:
    row = big_row(jurisdiction="oregon_city", zone="R-6", env_setbacks_json=YARDS)
    row["edges_json"] = "[]"
    ow.with_ways([row], lambda _r: CLACKAMAS, {TLID: (_middle(),)})
    assert _same(ow.of_row(row).off, shapely.box(X0 + 10, Y0, X0 + 70, Y0 + D))
    # A path that comes back over itself.
    knot = ((X0 + 40.0, Y0 + 10.0), (X0 + 40.0, Y0 + 90.0), (X0 + 60.0, Y0 + 90.0), (X0 + 60.0, Y0 + 50.0), (X0 + 20.0, Y0 + 50.0))
    row, _ = _bridged(CLACKAMAS, _middle(path=knot), env_setbacks_json=YARDS)
    assert ow.of_row(row).off.contains(shapely.box(X0 + 11, Y0 + 5, X0 + 69, Y0 + 90))


def test_the_lots_area_loses_the_pavement_and_not_the_yards() -> None:
    was = big_row(jurisdiction="oregon_city", zone="R-6")
    row, _ = _bridged(CLACKAMAS, _middle(), env_setbacks_json=YARDS)
    assert row["area_sqft"] == pytest.approx(was["area_sqft"] - 20 * D)


def test_a_lot_whose_line_was_re_cut_is_held_not_guessed() -> None:
    row, counts = _bridged(CLACKAMAS, _way(line=(X0 + 500, Y0, X0 + 500, Y0 + D)))
    assert counts == {ow.MEASURED: 0, ow.LIKELY: 1}
    assert "not on the map any more" in ow.of_row(row).hold[0]


@pytest.mark.parametrize("layer", [CLACKAMAS, PORTLAND])
def test_a_line_written_from_its_other_end_cuts_the_same_side(layer) -> None:
    # Walked against the ring it took the three OTHER sides of the lot
    # (FOLLOWUPS 586), and the lot's own yards went with them.
    right, _ = _bridged(layer, _way())
    back, counts = _bridged(layer, _way(line=(*EAST[2:], *EAST[:2])))
    assert counts == {ow.MEASURED: 1, ow.LIKELY: 0}
    for key in ("lot_wkb", "wkb", ow.OFF_KEY):
        assert (key in right) == (key in back)
        if key in right:
            assert _same(shapely.from_wkb(bytes(right[key])), shapely.from_wkb(bytes(back[key]))), key
    assert json.loads(back["edges_json"]) == json.loads(right["edges_json"])
    assert (back["area_sqft"], back["lot_width_ft"]) == (right["area_sqft"], right["lot_width_ft"])


@pytest.mark.parametrize("flip", [False, True])
def test_two_ways_on_lines_that_meet_are_both_cut(flip) -> None:
    # The first cut moves the corner they share: the second line's end goes
    # with it (22E07DC02206, a private road and its round end).
    north = _way(line=(X0 + W, Y0 + D, X0, Y0 + D), depth_ft=10.0)
    ways = (north, _way()) if flip else (_way(), north)
    row, counts = _bridged(CLACKAMAS, *ways)
    assert counts == {ow.MEASURED: 1, ow.LIKELY: 0}
    assert ow.of_row(row).hold == ()
    assert _same(_ground(row), shapely.box(X0, Y0, X0 + W - 12, Y0 + D - 10))


#: Lots whose measured strip runs past the cut line's own neighbour (a rounded
#: corner, a jog), as rel40 read them: ring corners and the way along it.
PASSED = {
    "1N128CD03000": (  # NW 139th Pl, 9.5 ft in, past the curve onto the other street
        [(7608010.79, 690323.39), (7608006.55, 690146.86), (7607775.05, 690154.54), (7607775.91, 690220.13), (7607768.28, 690267.69),
         (7607766.48, 690297.02), (7607768.28, 690314.39), (7607777.01, 690325.86), (7607789.04, 690330.73)],
        (7607775.05, 690154.54, 7607768.28, 690314.39), 9.5,
    ),
    "1N128CD05600": (
        [(7608314.56, 690490.67), (7608306.86, 690380.57), (7608302.4, 690372.93), (7608296.56, 690371.27), (7608133.17, 690376.23),
         (7608141.56, 690496.21)],
        (7608314.56, 690490.67, 7608306.86, 690380.57), 6.0,
    ),
    "1S2E02CC  -10101": (  # the jog is before the line, not after it
        [(7680740.3, 676691.12), (7680739.27, 676646.13), (7680724.28, 676646.66), (7680720.71, 676486.63), (7680625.79, 676489.71),
         (7680630.37, 676694.97)],
        (7680724.28, 676646.66, 7680720.71, 676486.63), 15.0,
    ),
}


@pytest.mark.parametrize("tlid", PASSED)
def test_a_strip_that_runs_past_a_corner_leaves_a_whole_lot_line(tlid) -> None:
    """The ring after the cut is the ground after the cut (FOLLOWUPS 611)."""
    ring, line, depth = PASSED[tlid]
    lot = shapely.Polygon(ring)
    edges = [[*a, *b, "F"] for a, b in zip(ring, ring[1:] + ring[:1], strict=True)]
    row = {"TLID": tlid, "lot_wkb": shapely.to_wkb(lot), "edges_json": json.dumps(edges), "area_sqft": lot.area}
    assert ow.cut(row, _way(tlid=tlid, line=line, depth_ft=depth), area_excludes=False)
    now = json.loads(row["edges_json"])
    assert len(now) == len(edges), "the row's side tables count by the line"
    assert all((a[2], a[3]) == (b[0], b[1]) for a, b in zip(now, now[1:] + now[:1], strict=True))
    left = shapely.Polygon([e[:2] for e in now])
    assert left.is_valid and left.symmetric_difference(_ground(row)).area < 5.0


def test_a_corner_lot_beside_a_private_road_is_still_plainly_no_flag_lot() -> None:
    ring, line, depth = PASSED["1N128CD03000"]
    lot = shapely.Polygon(ring)
    edges = [[*a, *b, "R" if k < 2 else "F"] for k, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1], strict=True))]
    row = {"TLID": "1N128CD03000", "lot_wkb": shapely.to_wkb(lot), "edges_json": json.dumps(edges)}
    assert ow.cut(row, _way(tlid="1N128CD03000", line=line, depth_ft=depth), area_excludes=False)
    got = flag_lot.observed_flag_lot(json.loads(row["edges_json"]), "or/washington/_unincorporated", "R-5")
    assert got == {"flag_lot": False}


def test_a_cleared_lot_and_a_lot_in_no_row_carry_nothing() -> None:
    was = big_row(jurisdiction="oregon_city", zone="R-6")
    row, counts = _bridged(CLACKAMAS, _way(status=ow.CLEAR, line=None, depth_ft=None))
    assert row == was and counts == {ow.MEASURED: 0, ow.LIKELY: 0}
    assert ow.with_ways([row], lambda _r: CLACKAMAS, {}) == counts and row == was
    assert ow.of_row(row) is ow.NONE


# --- the screen ---------------------------------------------------------------


@pytest.fixture
def green(corpus, policies):  # noqa: F811
    lot = lot_from_row(big_row(jurisdiction="oregon_city", zone="R-6"), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return _greened(s)


STRIP = shapely.box(X0 + W - 12, Y0, X0 + W, Y0 + D)
CLEAR_OF_IT = dict(building=_box(X0 + 10, Y0 + 20, X0 + 30, Y0 + 60), lane=None, court=None)


def _codes(x) -> list[str]:
    return [f.code for f in x.flags]


def test_a_way_nobody_measured_holds_the_lot_yellow_in_words(green) -> None:
    got = ow.checked(green, ow.Reading(hold=("the private road Tracie Ln: not measured",)), tuple)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow and x.colour is flag_plan.Colour.yellow
        assert ow.REASON in x.reasons and _codes(x) == [ow.HOLD]
        assert "Tracie Ln" in x.flags[0].source


def test_a_strip_taken_off_is_a_note_and_the_colour_stays(green) -> None:
    s = _with(green, **CLEAR_OF_IT)
    got = ow.checked(s, ow.Reading(taken=("x",), off=STRIP, no_drive=STRIP), tuple)
    assert got.signed.triage is Triage.green and got.signed.colour is flag_plan.Colour.green
    assert _codes(got.signed) == [ow.TAKEN]


@pytest.mark.parametrize("part", ["building", "court", "lane"])
def test_a_plan_drawn_on_the_strip_is_held(green, part) -> None:
    ring = _box(X0 + W - 20, Y0 + 20, X0 + W - 2, Y0 + 60)
    s = _with(green, **{**CLEAR_OF_IT, part: ring})
    got = ow.checked(s, ow.Reading(taken=("x",), off=STRIP, no_drive=STRIP), tuple)
    assert got.signed.triage is Triage.yellow and part in got.signed.flags[0].source
    # Its own drive may cross a private road to reach it; the rest may not.
    road = ow.checked(s, ow.Reading(taken=("x",), off=STRIP), tuple)
    assert (road.signed.triage is Triage.green) is (part == "lane")


def test_the_drive_to_the_street_may_not_cross_a_neighbours(green) -> None:
    s = _with(green, **CLEAR_OF_IT)
    drive = shapely.box(X0 + W - 11, Y0, X0 + W - 1, Y0 + 20)
    got = ow.checked(s, ow.Reading(taken=("x",), off=STRIP, no_drive=STRIP), lambda: (drive,))
    assert got.signed.triage is Triage.yellow and "drawn drive crosses it" in got.signed.flags[0].source
    road = ow.checked(s, ow.Reading(taken=("x",), off=STRIP), lambda: (drive,))
    assert road.signed.triage is Triage.green


def test_no_drawing_no_green(green) -> None:
    s = dataclasses.replace(green, drawing=None)
    got = ow.checked(s, ow.Reading(taken=("x",), off=STRIP), tuple)
    assert got.signed.triage is Triage.yellow


def test_a_lot_green_on_the_map_only_is_measured_too(green) -> None:
    ring = _box(X0 + W - 20, Y0 + 20, X0 + W - 2, Y0 + 60)
    s = _with(triage_only_yellow(green), **{**CLEAR_OF_IT, "court": ring})
    got = ow.checked(s, ow.Reading(taken=("x",), off=STRIP), tuple)
    assert got.signed.colour is flag_plan.Colour.yellow and ow.HOLD in _codes(got.signed)


def test_a_red_lot_and_an_unlisted_lot_are_untouched(green) -> None:
    red = held_on_its_own(green, Triage.red, ow.HOLD, ow.REASON)
    reading = ow.Reading(hold=("x",), taken=("y",), off=STRIP)
    assert ow.checked(red, reading, tuple) is red
    assert ow.checked(green, ow.NONE, tuple) is green


# --- what lies on the moved line moves with it (falls-reader-1, pattern B) ----


FRONT_LINE = (X0, Y0, X0 + W, Y0)
CLEAR = driveway_spacing.CLEAR
FRONT_WAY = dict(kind=ow.PRIVATE_ROAD, line=FRONT_LINE, depth_ft=6.0, serves="Cox Lane")


def _spot(row, y: float, x: float = X0 + 40.0) -> bool | None:
    mouth = shapely.LineString([(x, y), (x + 12.0, y)])
    return driveway_spacing.span_clear(row["driveway_spacing_at"], mouth, 12.0)


def test_a_spacing_stretch_moves_with_the_lot_line_it_lies_on() -> None:
    """22E17DA00100: a stretch shorter than the line stayed behind, and the
    drive read as standing on no frontage."""
    stretch = ((X0 + 20.0, Y0, X0 + 80.0, Y0),)
    at = ((stretch, CLEAR, ((-10.0, 40.0),), (FRONT_LINE,), 2),)
    row, _ = _bridged(CLACKAMAS, _way(**FRONT_WAY), driveway_spacing_at=at,
                      driveway_spacing_sans={"0": (CLEAR, "", at), "1": None})
    (got,) = row["driveway_spacing_at"]
    assert got[0] == ((X0 + 20.0, Y0 + 6, X0 + 80.0, Y0 + 6),) and got[3] == ((X0, Y0 + 6, X0 + W, Y0 + 6),)
    # The distances are as they were read, and hold as they did.
    assert got[1:3] == at[0][1:3] and got[4] == 2
    assert _spot(row, Y0 + 6, X0 + 55.0) is True and _spot(row, Y0 + 6, X0 + 40.0) is False
    assert row["driveway_spacing_sans"] == {"0": (CLEAR, "", (got,)), "1": None}


def test_a_blocked_frontage_moves_too_and_stays_blocked() -> None:
    at = (((FRONT_LINE,), driveway_spacing.BLOCKED, (), None, None),)
    row, _ = _bridged(CLACKAMAS, _way(**FRONT_WAY), driveway_spacing_at=at)
    assert _spot(row, Y0 + 6) is False


def test_a_side_strip_leaves_the_front_distances_where_they_were() -> None:
    at = (((FRONT_LINE,), CLEAR, ((-10.0, 40.0),), None, None),)
    row, _ = _bridged(CLACKAMAS, _way(line=(X0, Y0 + D, X0, Y0)), driveway_spacing_at=at)
    assert row["driveway_spacing_at"] == at
    assert _spot(row, Y0, X0 + 29.0) is False and _spot(row, Y0, X0 + 31.0) is True


def test_a_frontage_half_on_the_cut_line_is_read_on_both_parts() -> None:
    corner = (X0 + W, Y0, X0 + W, Y0 + 30.0)
    at = (((FRONT_LINE, corner), CLEAR, ((W + 30.0, 20.0),), None, None),)
    row, _ = _bridged(CLACKAMAS, _way(**FRONT_WAY), driveway_spacing_at=at)
    assert len(row["driveway_spacing_at"]) == 2
    each = row["driveway_spacing_at"]
    assert _spot(row, Y0 + 6) is True
    # On the part that stayed: its distance to the far junction still holds it.
    up = shapely.LineString([(X0 + W, Y0 + 14), (X0 + W, Y0 + 26)])
    assert driveway_spacing.span_clear(each, up, 12.0) is False


def test_a_drive_on_the_moved_line_still_opens_on_the_highway() -> None:
    row, _ = _bridged(CLACKAMAS, _way(**FRONT_WAY), state_highway_at=((FRONT_LINE, "OR 99E"),))
    mouth = shapely.LineString([(X0 + 40, Y0 + 6), (X0 + 52, Y0 + 6)])
    assert state_highway.met(row["state_highway_at"], mouth) == "OR 99E"


def test_a_drive_that_opens_on_a_neighbours_driveway_is_held(corpus, green) -> None:  # noqa: F811
    s = _with(green, **CLEAR_OF_IT)
    for kind, colour in ((ow.NEIGHBOUR_DRIVE, Triage.yellow), (ow.PRIVATE_ROAD, Triage.green)):
        row, _ = _bridged(CLACKAMAS, _way(**{**FRONT_WAY, "kind": kind}))
        reading = lot_from_row(row, corpus.layers).others_way
        assert reading.off is None
        drive = shapely.box(X0 + 40, Y0 + 6, X0 + 52, Y0 + 40)
        assert ow.checked(s, reading, lambda drive=drive: (drive,)).signed.triage is colour, kind


def test_the_backwards_rows_are_cleared_and_named_roads_are_roads() -> None:
    table = ow.load()
    for tlid in ("21E02DA02000", "1S118BA01405"):
        (way,) = table[tlid]
        assert way.status == ow.CLEAR and way.note, tlid
    for ways in ow.load(ow.TABLE, None).values():
        for w in ways:
            assert not (w.kind == ow.NEIGHBOUR_DRIVE and w.serves == w.tlid)
    assert table["22E17DA00100"][0].kind == ow.PRIVATE_ROAD


# --- RED only because the homes may not share the driveway (pattern A) --------


SOUTH_STRIP = shapely.box(X0, Y0, X0 + W, Y0 + 20)
GROUND = shapely.box(X0, Y0 + 20, X0 + W, Y0 + D)
#: Canby 31E28DC02900 as it stood live: the homes clear of the driveway, their
#: lane on it, the court's end on it.
LIVE = dict(
    building=_box(X0 + 70, Y0 + 21, X0 + 95, Y0 + 101),
    lane=_box(X0 + 70, Y0 + 1, X0 + 95, Y0 + 21),
    court=_box(X0 + 23, Y0 + 1, X0 + 70, Y0 + 101),
)


def test_a_court_slides_clear_of_the_shared_driveway() -> None:
    got = shared_drive.clear_of({"fits": True, **LIVE}, SOUTH_STRIP, GROUND)
    court = shapely.Polygon(got["court"])
    assert court.bounds == pytest.approx((X0 + 23, Y0 + 20, X0 + 70, Y0 + 120)) and got["building"] == LIVE["building"]
    # Drawn longer than the fit asked, it is held to what the fit asked.
    tight = shapely.box(X0, Y0 + 20, X0 + W, Y0 + 114)
    assert shared_drive.clear_of({"fits": True, **LIVE}, SOUTH_STRIP, tight) is None
    got = shared_drive.clear_of({"fits": True, **LIVE}, SOUTH_STRIP, tight, 93.0)
    assert shapely.Polygon(got["court"]).bounds == pytest.approx((X0 + 23, Y0 + 20, X0 + 70, Y0 + 113))
    assert shared_drive.clear_of({"fits": True, **LIVE}, SOUTH_STRIP, tight, 95.0) is None
    # No room to slide it, or the homes themselves on the driveway: no plan.
    short = shapely.box(X0, Y0 + 20, X0 + W, Y0 + 110)
    assert shared_drive.clear_of({"fits": True, **LIVE}, SOUTH_STRIP, short) is None
    on = {**LIVE, "building": _box(X0 + 70, Y0 + 15, X0 + 95, Y0 + 95)}
    assert shared_drive.clear_of({"fits": True, **on}, SOUTH_STRIP, GROUND) is None
    assert shared_drive.clear_of(None, SOUTH_STRIP, GROUND) is None


def _shared(green, found, **reading):
    red = held_on_its_own(green, Triage.red, ow.HOLD, ow.REASON)
    way = ow.Reading(**{**dict(taken=("the only driveway of X",), off=SOUTH_STRIP, no_drive=SOUTH_STRIP), **reading})
    lot = dataclasses.replace(green.lot, others_way=way)
    red = dataclasses.replace(red, lot=lot)
    asked = []

    def again(here, design):
        asked.append(here.others_way)
        return None if found is None else dataclasses.replace(found, lot=here)

    (got,) = shared_drive.checked(lot, [green.design], [red], again)
    return red, got, asked


def test_a_lot_red_only_for_want_of_sharing_is_yellow_never_green(green) -> None:
    env = dataclasses.replace(green.envelope, ground=GROUND)
    found = dataclasses.replace(_with(green, **LIVE), envelope=env)
    red, got, asked = _shared(green, found)
    assert asked[0].off is None and asked[0].no_drive is None
    for x in (got.screening, got.signed):
        assert x.colour is flag_plan.Colour.yellow and x.triage is not Triage.green
    (flag,) = [f for f in got.signed.flags if f.code == held_plan.UNSETTLED]
    assert "the only driveway of X" in flag.source and "open question" in flag.source
    assert got.lot is red.lot
    # The homes on the driveway even so, or nothing found: it stays RED.
    on = dataclasses.replace(_with(green, **{**LIVE, "building": LIVE["lane"]}), envelope=env)
    for none in (on, None):
        was, same, _ = _shared(green, none)
        assert same is was


def test_only_a_neighbours_driveway_asks_the_question(green) -> None:
    for reading in (dict(no_drive=None), dict(off=None, no_drive=None), dict(hold=("x",))):
        was, got, asked = _shared(green, green, **reading)
        assert got is was and not asked


# --- RED once the line moved, looked at on the lot the map draws (FOLLOWUPS 568)


DESIGN_FIT = frozenset({"fit_ft"})
#: The east line's way 12 ft wide, its yard 5 ft, or 20 off a private road: the
#: homes clear of either, the court's last 8 ft on the way.
OVER = dict(
    building=_box(X0 + 10, Y0 + 20, X0 + 66, Y0 + 45),
    lane=_box(X0, Y0, X0 + 10, Y0 + 60),
    court=_box(X0 + 26, Y0 + 60, X0 + W - 4, Y0 + 100),
)


def _red(s, lot, short: float = 9.0, check: str = "fit_ft"):
    """``s`` RED on ``check``, ``short`` ft of it."""
    held = held_on_its_own(s, Triage.red, ow.HOLD, ow.REASON)
    bind = flag_plan.Bind(check, 60.0 - short, 60.0, short)

    def view(x):
        fit = [c for c in x.checks if c.check == "fit_ft"]
        assert fit
        missed = dataclasses.replace(fit[0], observed=60.0 - short, threshold=60.0, slack=-short)
        return dataclasses.replace(x, checks=(missed,), binding=(missed,), binds=(bind,), flags=(), fit_slack_ft=-short)

    return dataclasses.replace(held, lot=lot, screening=view(held.screening), signed=view(held.signed))


def _moved(corpus, green, drawing, *, kind=ow.NEIGHBOUR_DRIVE, drive=None, others=(), check="fit_ft"):  # noqa: F811
    """A lot whose east line moved, RED 9 ft short, the lot the map draws
    holding ``drawing``; ``others`` are the misses of its other screens."""
    row, _ = _bridged(CLACKAMAS, _way(kind=kind), env_setbacks_json=YARDS)
    lot = lot_from_row(row, corpus.layers)
    whole, cut = (shapely.from_wkb(bytes(r["lot_wkb"])) for r in (row[ow.UNCUT_KEY], row))
    red = _red(green, lot, check=check)
    red = dataclasses.replace(red, envelope=dataclasses.replace(green.envelope, geom=cut.buffer(-5), ground=cut))
    found = dataclasses.replace(
        _with(green, **drawing), envelope=dataclasses.replace(green.envelope, geom=whole.buffer(-5), ground=whole)
    )
    left, asked = list(others), []

    def again(here, design):
        asked.append(here)
        if here.lot_geom.equals(whole):
            return dataclasses.replace(found, lot=here)
        return _red(green, here, left.pop(0)) if left else None

    got = moved_line.checked(red, lot, placed=DESIGN_FIT, again=again, drives=lambda s, p: () if drive is None else (drive,))
    return red, got, asked


def test_the_row_keeps_the_lot_the_map_draws_on_the_smaller_lots_sizes(corpus) -> None:  # noqa: F811
    was = big_row(jurisdiction="oregon_city", zone="R-6")
    row, _ = _bridged(CLACKAMAS, _way(), env_setbacks_json=YARDS)
    lot = lot_from_row(row, corpus.layers)
    assert lot.uncut.lot_geom.equals(shapely.from_wkb(bytes(was["lot_wkb"]))) and lot.uncut.uncut is None
    assert lot.uncut.facts.lot_sqft == lot.facts.lot_sqft < was["area_sqft"]
    assert lot.uncut.facts.lot_width_ft == lot.facts.lot_width_ft
    (moved,) = lot.others_way.moved
    assert _same(moved.strip, STRIP) and _same(moved.keep, shapely.box(X0 + W - 17, Y0, X0 + W, Y0 + D))
    assert not moved.crossable and lot.others_way.off is None
    # No line moves where the yards run from the lot line, and a held lot is held.
    for layer, ways in ((PORTLAND, (_way(),)), (CLACKAMAS, (_way(), _way(status=ow.LIKELY)))):
        assert ow.UNCUT_KEY not in _bridged(layer, *ways)[0]


def test_parking_that_slides_clear_of_the_way_is_yellow_never_green(corpus, green) -> None:  # noqa: F811
    red, got, _ = _moved(corpus, green, OVER)
    for x in (got.screening, got.signed):
        assert x.colour is flag_plan.Colour.yellow and x.triage is not Triage.green
    (flag,) = [f for f in got.signed.flags if f.code == held_plan.UNSETTLED]
    assert "the only driveway of 1S2E20AA -15200" in flag.source and "aerial" in flag.source
    assert shapely.Polygon(got.drawing["court"]).bounds[2] == pytest.approx(X0 + W - 12)
    assert got.lot is red.lot
    # One that stood clear as drawn is no better than YELLOW either.
    clear = {**OVER, "court": _box(X0 + 10, Y0 + 60, X0 + 80, Y0 + 100)}
    assert _moved(corpus, green, clear)[1].signed.colour is flag_plan.Colour.yellow


def test_the_drive_may_cross_a_private_road_and_never_a_neighbours_drive(corpus, green) -> None:  # noqa: F811
    over = dict(drive=shapely.box(X0 + W - 11, Y0, X0 + W - 1, Y0 + 60))
    assert _moved(corpus, green, OVER, **over)[1].signed.colour is flag_plan.Colour.red
    assert _moved(corpus, green, OVER, kind=ow.PRIVATE_ROAD, **over)[1].signed.colour is flag_plan.Colour.yellow
    lane = {**OVER, "lane": _box(X0 + W - 11, Y0, X0 + W - 1, Y0 + 60)}
    assert _moved(corpus, green, lane)[1].signed.colour is flag_plan.Colour.red


def test_homes_in_the_ways_yard_stay_red_and_say_how_far_in_they_stand(corpus, green) -> None:  # noqa: F811
    near = {**OVER, "building": _box(X0 + 16, Y0 + 20, X0 + W - 14, Y0 + 45)}
    red, got, _ = _moved(corpus, green, near)
    assert got.signed.colour is flag_plan.Colour.red and got.drawing is red.drawing
    (bind,) = got.signed.binds
    assert (bind.check, bind.shortfall, bind.threshold) == ("fit_ft", pytest.approx(3.0), 60.0)
    assert got.screening.fit_slack_ft == pytest.approx(-3.0)
    # A private road is owed the front yard, 20 ft from its edge.
    road = _moved(corpus, green, near, kind=ow.PRIVATE_ROAD)[1]
    assert road.signed.binds[0].shortfall == 9.0


def test_a_red_says_its_smallest_miss_over_every_reading_and_way_round(corpus, green) -> None:  # noqa: F811
    far = {**OVER, "building": _box(X0 + 20, Y0 + 20, X0 + W - 1, Y0 + 45)}
    red, got, asked = _moved(corpus, green, far, others=(12.0, 4.0))
    assert got.signed.colour is flag_plan.Colour.red and got.signed.binds[0].shortfall == 4.0
    assert got.lot is red.lot and [a.uncut for a in asked[1:]] == [None, None]


def test_a_lot_too_small_without_the_way_stays_red_unasked(corpus, green) -> None:  # noqa: F811
    red, got, asked = _moved(corpus, green, OVER, check="min_lot_area_sqft")
    assert got is red and not asked
