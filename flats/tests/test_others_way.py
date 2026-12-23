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

from flats.geom import others_way as ow  # noqa: E402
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
    for tlid, depth in (("22E07DC02206", 15), ("21E01DB02620", 17), ("22E17DA00100", 6), ("1N2E27BA -03700", 17)):
        (way,) = table[tlid]
        assert way.status == ow.MEASURED and way.depth_ft == depth, tlid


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


def test_a_private_road_is_not_shut_to_the_lots_own_drive(corpus) -> None:  # noqa: F811
    row, _ = _bridged(PORTLAND, _way(kind=ow.PRIVATE_ROAD, serves="Tracie Ln"))
    got = lot_from_row(row, corpus.layers).others_way
    assert got.off is not None and got.no_drive is None
    assert "the private road Tracie Ln, 12 ft inside the lot line" in got.taken[0]


def test_a_way_through_the_middle_comes_off_everywhere() -> None:
    path = ((X0 + 40.0, Y0 - 5.0), (X0 + 40.0, Y0 + D + 5.0))
    way = _way(line=None, depth_ft=None, path=path, width_ft=20.0)
    row, _ = _bridged(PORTLAND, way)
    assert ow.of_row(row).off.equals(shapely.box(X0 + 30, Y0, X0 + 50, Y0 + D))
    # The yard goes with it where the code runs one from the easement.
    row, _ = _bridged(CLACKAMAS, way, env_setbacks_json=json.dumps({"F": 20, "R": 15, "S": 5}))
    assert ow.of_row(row).off.equals(shapely.box(X0 + 10, Y0, X0 + 70, Y0 + D))


def test_a_lot_whose_line_was_re_cut_is_held_not_guessed() -> None:
    row, counts = _bridged(CLACKAMAS, _way(line=(X0 + 500, Y0, X0 + 500, Y0 + D)))
    assert counts == {ow.MEASURED: 0, ow.LIKELY: 1}
    assert "not on the map any more" in ow.of_row(row).hold[0]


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
