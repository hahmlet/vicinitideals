"""Private lanes only OpenStreetMap shows, as corners a drive keeps its distance from
(FOLLOWUPS 628; :mod:`flats.ingest.lane_mouths`)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from shapely.geometry import LineString, Point, box

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.ingest import lane_mouths as lm
from flats.ingest import side_lanes as s

pytestmark = pytest.mark.unit

CLACKAMAS, PORTLAND = "or/clackamas/_unincorporated", "or/multnomah/portland"
# The lot's street line runs along y = 0 from x = 0; its street's middle is at y = -20.
MAIN = LineString([(-600, -20), (800, -20)])
NET = StreetNetwork.build([MAIN], ["MAIN ST"])


class _Street:
    def __init__(self, cls: str | None = "local", private: bool = False):
        self.cls, self.private = cls, private


def _mouth(x: float = 110.0, up: float = -60.0, **kw) -> lm.Mouth:
    """A lane meeting Main St ``x`` ft along, across it from the lot unless ``up`` says otherwise."""
    held = {"osm": "1", "name": "", "kind": s.LANE, "lots": 2, "of": ("A", "B"), "over": "", "on": s.LOT, **kw}
    return lm.Mouth(at=(x, -20.0), to=(x, up), **held)


def _spaced(mouths, layer=CLACKAMAS, w=120.0, cls="local", tlid="OWN", net=NET, needs=(), answer=ds.CLEAR, **street):
    each = [(((0.0, 0.0, w, 0.0),), answer, tuple(needs), None, None)]
    rules = ds.rules_for(layer)
    return lm.spaced(answer, "why", each, [_Street(cls, **street)], rules, net, lm.Mouths(mouths), tlid)


# --- the distance -----------------------------------------------------------


def test_a_lane_across_the_road_is_kept_25_ft_from_and_the_drive_may_stand_elsewhere() -> None:
    # 5745 SE McNary Rd, 22E18AA00800: the drive drawn about 10 ft from a lane on the far side.
    answer, why, [got] = _spaced([_mouth()])
    assert answer == got[1] == ds.CLEAR and "OpenStreetMap" in why
    [need] = got[2]
    assert need[0] == pytest.approx(110.0) and need[1] == 25.0 and need[2]  # centre to centre
    assert ds.rules_for(CLACKAMAS).drive.width_ft == 12


def test_a_frontage_left_no_clear_place_is_unread_never_blocked() -> None:
    answer, why, [got] = _spaced([_mouth(x=20.0)], w=40.0)
    assert answer == got[1] == ds.UNREAD and "no clear place" in why


def test_another_street_of_the_lot_still_clear_keeps_the_lot_clear() -> None:
    each = [(((0.0, 0.0, 40.0, 0.0),), ds.CLEAR, (), None, None), (((40.0, 900.0, 40.0, 1000.0),), ds.CLEAR, (), None, None)]
    answer, _, got = lm.spaced(
        ds.CLEAR, "why", each, [_Street(), _Street()], ds.rules_for(CLACKAMAS), None, lm.Mouths([_mouth(x=20.0)]), "OWN")
    assert answer == ds.CLEAR and [g[1] for g in got] == [ds.UNREAD, ds.CLEAR]


def test_what_was_not_clear_stays_as_it_read() -> None:
    for answer in (ds.UNREAD, ds.BLOCKED):
        got = _spaced([_mouth()], answer=answer)
        assert got[0] == answer and got[1] == "why" and got[2][0][2] == ()


def test_portland_counts_the_lane_on_the_lots_side_alone() -> None:
    # TRN-10.40's corner is "a lot where two streets intersect": across_t.
    assert ds.rules_for(PORTLAND).across_t is not None
    assert _spaced([_mouth()], PORTLAND, cls="local_service")[1] == "why"
    _, _, [got] = _spaced([_mouth(up=25.0)], PORTLAND, cls="local_service")
    [need] = got[2]
    assert need[1] == 25.0 + lm.PRIVATE_HALF_FT


def test_portland_asks_half_as_much_of_a_lane_with_no_traffic_signal() -> None:
    # TRN-10.40 Table 1, Major City Traffic: 150 ft signalized, 75 ft unsignalized.
    def asked(signals):
        each = [(((0.0, 0.0, 120.0, 0.0),), ds.CLEAR, (), None, None)]
        _, _, [got] = lm.spaced(
            ds.CLEAR, "why", each, [_Street("major_city_traffic")], ds.rules_for(PORTLAND), NET,
            lm.Mouths([_mouth(up=25.0)]), "OWN", signals=signals)
        return got[1], got[2][0][1] - lm.PRIVATE_HALF_FT

    everywhere = box(-5000, -5000, 5000, 5000)
    assert asked(ds.SignalPoints.build([], everywhere, [], True)) == (ds.CLEAR, 75.0)
    assert asked(ds.SignalPoints.build([Point(110, -20)], everywhere, [], True)) == (ds.UNREAD, 150.0)
    assert asked(None) == (ds.UNREAD, 150.0)  # Nobody read where the signals are.


def test_a_lane_on_another_street_or_far_off_is_no_corner_of_this_one() -> None:
    other = StreetNetwork.build([MAIN, LineString([(110, -45), (110, -300)])], ["MAIN ST", "OAK ST"])
    away = replace(_mouth(), at=(110.0, -60.0), to=(150.0, -60.0))
    assert _spaced([away], net=other)[1] == "why"
    assert _spaced([_mouth(x=400.0)])[2][0][2] == ()
    assert _spaced([_mouth()], cls=None)[1] == "why"
    assert _spaced([_mouth()], private=True)[1] == "why"


# --- which lane counts ------------------------------------------------------


@pytest.mark.parametrize(("kw", "clackamas", "elsewhere"), [
    ({"lots": 5, "of": ()}, True, True),
    ({"lots": 2, "of": ("A", "B")}, True, True),
    # The neighbour's own drive, over its own land: a flag (2026-12-10-neighbour-driveway-gap-flag).
    ({"lots": 1, "of": ("A",), "over": "A"}, False, False),
    # Shared by this lot and one neighbour: still that neighbour's drive.
    ({"lots": 2, "of": ("A", "OWN"), "over": "A"}, False, False),
    # One home reached over somebody else's land: a "road" to Clackamas County alone.
    ({"lots": 1, "of": ("A",), "over": "B"}, True, False),
    ({"lots": 2, "of": ("A", "OWN"), "over": "OWN"}, True, False),
    ({"lots": 1, "of": ("A",), "over": ""}, True, False),
    # This lot's own drive is not another access, whatever it is called.
    ({"lots": 1, "of": ("OWN",), "over": "OWN"}, False, False),
    ({"lots": 1, "of": ("OWN",), "name": "Elm Ln"}, False, False),
    # Named, or drawn as a road.
    ({"lots": 1, "of": ("A",), "over": "A", "name": "Elm Ln"}, True, True),
    ({"lots": 0, "of": (), "kind": "residential"}, True, True),
])
def test_which_lanes_count(kw, clackamas, elsewhere) -> None:
    m = _mouth(**kw)
    # A lot's id is held with trailing spaces in the lot table.
    assert lm.counts(m, "OWN  ", CLACKAMAS) is clackamas
    assert lm.counts(m, "OWN  ", PORTLAND) is elsewhere


def test_a_car_park_aisle_is_no_corner_but_an_access_to_clackamas() -> None:
    # Read on the aerial photo and named in window_rules.yaml, for that lot alone.
    church = _mouth(osm="462437903", lots=5, of=())
    assert not lm.counts(church, "1S1E01DA  -06100", PORTLAND)
    assert lm.counts(church, "1S1E01DA  -06000", PORTLAND)
    # "existing access or roadway" (roadway.220.txt#L28-L29) is any access.
    assert lm.counts(_mouth(osm="462196651", lots=3, of=()), "22E09CB02800", CLACKAMAS)


# --- the file ---------------------------------------------------------------

OWN, STRIP = box(0, 0, 100, 120), box(100, 0, 130, 300)
BEHIND, FAR = box(0, 120, 100, 300), box(0, 300, 200, 420)
UP = {"osm": "7", "name": "", "class": s.LANE, "points": [(115.0, -20.0), (115.0, 200.0), (90.0, 200.0)]}
ON = {"osm": "8", "name": "", "class": s.LANE, "points": [(115.0, 200.0), (115.0, 310.0)]}
FRONT = [LineString([(0, 0), (100, 0)])]


def _lots(*rows):
    rows = [("OWN", OWN, True), *rows]
    return s.Lots([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows], {"OWN"})


def _build(ways, lots, metro=(MAIN,), names=("MAIN ST",)):
    return lm.build(ways, {(115.0, -20.0)}, lots, list(metro), list(names), FRONT)


def test_the_file_holds_where_a_lane_meets_the_street_and_whom_it_serves() -> None:
    lots = _lots(("STRIP", STRIP, False), ("BEHIND", BEHIND, True), ("FAR", FAR, True))
    [got] = _build([UP, ON], lots)
    assert got["at"] == [115.0, -20.0] and got["to"] == [115.0, 25.0]
    assert (got["lots"], got["on"], got["of"], got["over"]) == (2, s.TRACT, ["BEHIND", "FAR"], "STRIP")
    lm._mouth(json.loads(json.dumps(got)))
    # Drawn along the line between two lots it is over neither.
    [got] = _build([UP, ON], _lots(("STRIP", box(114.5, 0, 130, 300), False), ("BEHIND", BEHIND, True), ("FAR", FAR, True)))
    assert "over" not in got


def test_a_lane_metro_holds_a_kerb_cut_and_a_homes_own_drive_are_left_out() -> None:
    lots = _lots(("STRIP", STRIP, False), ("BEHIND", BEHIND, True), ("FAR", FAR, True))
    assert not _build([UP, ON], lots, (MAIN, LineString([(118, -20), (118, 200)])), ("MAIN ST", "ELM LN"))
    assert not _build([{**UP, "points": [(115.0, -20.0), (115.0, 5.0)]}], lots)
    flag = box(100, 0, 130, 300).union(BEHIND)
    assert not _build([UP], _lots(("FLAG", flag, True)))


def test_a_file_row_that_does_not_name_whom_it_serves_is_refused() -> None:
    row = {"osm": "1", "at": [0, 0], "to": [0, 40], "lots": 2, "on": s.LOT, "of": ["A"]}
    with pytest.raises(ValueError, match="no mouth"):
        lm._mouth(row)


def test_the_file_is_read_whole() -> None:
    held = lm.load()
    assert len(held.all) > 10_000
    # The lot this was found on, 22E18AA00800: a lane to three lots across SE McNary Rd, and one
    # to two lots along its north side. A drive has room between them.
    lines = ((7661679.94, 640158.25, 7661800.63, 640030.56), (7661800.63, 640030.56, 7661746.28, 639895.36))
    each = [(lines, ds.CLEAR, (), None, None)]
    answer, _, [got] = lm.spaced(
        ds.CLEAR, "why", each, [_Street()], ds.rules_for(CLACKAMAS), None, held, "22E18AA00800")
    assert answer == ds.CLEAR
    assert [round(n[0]) for n in got[2] if n[1] == 25.0] == [-23, 220]


# --- the tax map's own access strips (FOLLOWUPS 644) --------------------------------------------


def _strip(of=("A", "B")):
    return {"OWN": [{"lines": [[100, 0, 100, 120]], "lots": len(of), "on": s.LOT, "own": False, "osm": s.STRIP + of[0], "class": s.LANE, "of": list(of)}]}


def _pole_edges(x, w=12.0):
    return [[x, 0, x + w, 0, "F"], [x + w, 0, x + w, 200, "S"], [x + w, 200, x, 200, "R"], [x, 200, x, 0, "S"]]


def test_two_strips_come_out_as_one_mouth_in_their_middle() -> None:
    [got] = lm.strip_mouths(_strip(), {"A": _pole_edges(100), "B": _pole_edges(112)})
    assert got["at"] == [112.0, 0.0] and got["to"][0] == 112.0 and got["to"][1] > 20
    assert (got["osm"], got["lots"], got["of"]) == (s.STRIP + "A", 2, ["A", "B"])
    lm._mouth(json.loads(json.dumps(got)))


def test_a_mouth_the_street_map_has_one_not_known_and_a_wide_lots_are_left_out() -> None:
    fronts = {"A": _pole_edges(100), "B": _pole_edges(112)}
    assert not lm.strip_mouths(_strip(), fronts, [{"at": [115.0, -3.0]}])
    assert not lm.strip_mouths(_strip(), {"A": fronts["A"], "B": _pole_edges(400)})
    assert not lm.strip_mouths(_strip(), {"A": _pole_edges(100, 80.0)}) and not lm.strip_mouths(_strip(), {})


def test_the_files_strip_mouths_are_read() -> None:
    assert sum(m.osm.startswith(s.STRIP) for m in lm.load().all) == 389


@pytest.mark.parametrize("tlid, osm, layer", [
    ("1S2E15AA  -00200", "898311076", "or/multnomah/portland"),
    ("1S2E14DC  -02300", "896430937", "or/multnomah/portland"),
    ("1S2E01CC  -10100", "173090129", "or/multnomah/portland"),
    ("1S2E12BD  -06803", "462846372", "or/multnomah/portland"),
    ("1N2E20BD  -05102", "1422362190", "or/multnomah/portland"),
    ("1N331CB04200", "111876665", "or/washington/forest-grove"),
])
def test_a_lane_a_second_lot_only_touches_is_no_corner_to_the_lot_it_was_read_for_and_to_no_other(tlid, osm, layer):
    mouths = [m for m in lm.load().all if m.osm == osm]
    assert mouths and not any(lm.counts(m, tlid, layer) for m in mouths)
    assert all(lm.counts(m, "1S2E99ZZ  -99999", layer) for m in mouths)
