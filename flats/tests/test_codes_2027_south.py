"""The codes adopted for 2027 on the Clackamas side (FOLLOWUPS 612).

Clackamas County Ord. ZDO-294 (effective 2027-01-01), Milwaukie Ord. 2267 (in
force since 2026-11-19), Happy Valley Ord. 607 and Estacada Ord. 2026-012: each
place where the adopted text is stricter for four attached homes, and the day it
starts to bind.
"""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from flats.geom import door_nearest
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg
from flats.ingest import end_door
from flats.ingest import quadfit as q
from flats.rules import end_door as table
from flats.rules.loader import law_in_force
from flats.tests.test_door_far import _said
from flats.tests.test_end_door import _on_a_corner, corpus, end_on  # noqa: F401

pytestmark = pytest.mark.unit

CLACKAMAS = "or/clackamas/_unincorporated"
NEW_YEAR = date(2027, 1, 1)
EVE = date(2026, 12, 31)


def _flat(text: str) -> str:
    return "".join(text.split())


# --- Clackamas County: the street nearest the building --------------------------


@pytest.mark.parametrize("section", door_nearest.sections(), ids=lambda s: s.name)
def test_the_words_and_the_day_are_the_ordinances(section) -> None:
    assert _flat(section.says) in _flat(_said(section.quote))
    assert _said(section.enacted).strip().endswith(f"effective on {section.effective:%B} {section.effective.day}, 2027.")


def test_the_end_doors_new_measure_is_the_ordinances() -> None:
    (place,) = [p for p in table.load().places if p.layer == CLACKAMAS]
    assert _flat(place.later.says) in _flat(_said(place.later.quote))
    assert (place.within(EVE), place.within(NEW_YEAR)) == (None, 8)


def test_the_rule_starts_with_the_year_and_only_there(corpus) -> None:  # noqa: F811
    r10 = corpus.resolve(CLACKAMAS, "R10")
    assert door_nearest.governs(r10, EVE) is None
    assert door_nearest.governs(r10, NEW_YEAR)
    assert door_nearest.governs(corpus.resolve("or/multnomah/portland", "R5"), NEW_YEAR) is None


def _line(x1, y1, x2, y2, cls=EdgeClass.front, **kw) -> Edge:
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), cls, **kw)


def _lot(*edges) -> LotEdges:
    return LotEdges(Tier.corner, tuple(edges), (0.0, 90.0), 100.0, 1.0)


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


SOUTH, WEST = _line(0, 0, 120, 0), _line(0, 120, 0, 0, EdgeClass.street_side)
NORTH, EAST = _line(120, 120, 0, 120), _line(120, 0, 120, 120, EdgeClass.side)


def test_the_nearer_of_two_streets_is_the_one() -> None:
    lot = _lot(SOUTH, EAST, _line(120, 120, 0, 120, EdgeClass.rear), WEST)
    assert door_nearest.nearest(lot, _box(5, 20, 85, 45)) == (WEST,)
    assert door_nearest.nearest(lot, _box(25, 20, 105, 45)) == (SOUTH,)
    # "Where two streets are located equidistant": the applicant chooses.
    assert set(door_nearest.nearest(lot, _box(20, 20.1, 100, 45))) == {SOUTH, WEST}


def test_a_lot_on_one_street_is_asked_nothing_new() -> None:
    bend = _line(0, 0, 60, 0), _line(60, 0, 115, 30)
    for street in ((SOUTH,), bend):
        assert door_nearest.nearest(_lot(*street, EAST), _box(5, 40, 85, 65)) is None


def test_a_street_that_curves_in_short_lines_is_one_street() -> None:
    """22E05CC03800: four lines under 40 ft, each 9 degrees off the last."""
    curve = _line(0, 0, 38, 0), _line(38, 0, 75.5, 6), _line(75.5, 6, 111.6, 17.8), _line(111.6, 17.8, 145.4, 35)
    assert door_nearest.nearest(_lot(*curve), _box(20, 45, 100, 70)) is None


def test_small_turns_that_make_a_corner_leave_two_streets() -> None:
    turn = _line(120, 0, 145, 14), _line(145, 14, 159, 39), _line(159, 39, 159, 150)
    got = door_nearest.nearest(_lot(SOUTH, *turn), _box(60, 40, 85, 120))
    assert SOUTH in got and turn[-1] not in got


def test_two_streets_that_meet_in_a_point_are_two() -> None:
    """A wedge: 27 degrees apart, but the one turns back from the other."""
    slant = _line(120, 60, 0, 0)
    assert door_nearest.nearest(_lot(SOUTH, slant), _box(60, 5, 85, 25)) in ((SOUTH,), (slant,))


def test_the_rounding_of_a_corner_is_no_street_of_its_own() -> None:
    south, round_, west = _line(10, 0, 120, 0), _line(0, 10, 10, 0), _line(0, 120, 0, 10, EdgeClass.street_side)
    assert door_nearest.nearest(_lot(south, EAST, west, round_), _box(5, 6, 85, 31)) == (west,)


def test_an_alley_is_not_a_street() -> None:
    alley = _line(0, 120, 0, 0, EdgeClass.side, alley=True)
    assert door_nearest.nearest(_lot(SOUTH, alley), _box(5, 40, 85, 65)) is None


@pytest.mark.parametrize(("rank", "names"), [(0, True), (1, False), (None, False)])
def test_a_through_lots_near_line_must_be_a_local_street(rank, names) -> None:
    """On a collector it may be the lot's rear line, which the rule leaves out:
    then the far street is the one, and which is so is not read."""
    south = _line(0, 0, 120, 0, through_rank=rank)
    got = door_nearest.nearest(_lot(south, _line(120, 120, 0, 120, through_rank=1)), _box(5, 10, 85, 35))
    assert got == ((south,) if names else ())


def _clackamas(corpus, s, side, monkeypatch, on=NEW_YEAR):  # noqa: F811
    monkeypatch.setitem(q._WORKER, "law_on", on)
    got = _on_a_corner(corpus, s, side)
    return dataclasses.replace(got, rules=corpus.resolve(CLACKAMAS, "R10"))


def _moved(s, dx: float = 0.0, dy: float = 0.0, turn: bool = False):
    """``s``'s drawing with its building moved, or turned side-on in place."""
    ring = s.drawing["building"]
    cx, cy = sum(x for x, _ in ring[:4]) / 4, sum(y for _, y in ring[:4]) / 4
    at = [[cx + (y - cy), cy + (x - cx)] if turn else [x, y] for x, y in ring]
    return {**s.drawing, "building": [[x + dx, y + dy] for x, y in at], "court": None}


def test_from_new_year_the_end_door_must_be_on_the_nearest_street(corpus, end_on, monkeypatch) -> None:  # noqa: F811
    s = _clackamas(corpus, end_on, "west", monkeypatch)
    xs, ys = zip(*s.drawing["building"][:4], strict=True)
    south = min(ys) - min(e.y1 for e in s.lot.edges.edges)
    west = min(xs) - min(e.x1 for e in s.lot.edges.edges)
    near = _moved(s, dx=south + 5.0 - west)  # the south street, which the end faces, 5 ft nearer
    far = _moved(s, dx=south - 5.0 - west)
    assert end_door.wall_of(s, near) and not q.drawn_door_turned(s, near)
    assert end_door.wall_of(s, far) is None and q.drawn_door_turned(s, far)
    eve = _clackamas(corpus, end_on, "west", monkeypatch, EVE)
    assert end_door.wall_of(eve, far) and not q.drawn_door_turned(eve, far)


def test_a_street_whose_line_was_moved_in_is_nearest_from_the_mapped_line_too(corpus, end_on, monkeypatch) -> None:  # noqa: F811
    """22E09CB05800: the doors' lane was nearest only from its moved line, 3 ft into the lot."""
    s = _clackamas(corpus, end_on, "west", monkeypatch)
    xs, ys = zip(*s.drawing["building"][:4], strict=True)
    low = min(e.y1 for e in s.lot.edges.edges)
    south, west = min(ys) - low, min(xs) - min(e.x1 for e in s.lot.edges.edges)

    def moved_in(ft: float):
        out = tuple(
            dataclasses.replace(e, y1=e.y1 - ft * (abs(e.y1 - low) < 0.01), y2=e.y2 - ft * (abs(e.y2 - low) < 0.01))
            for e in s.lot.edges.edges
        )
        uncut = dataclasses.replace(s.lot, edges=dataclasses.replace(s.lot.edges, edges=out))
        return dataclasses.replace(s, lot=dataclasses.replace(s.lot, uncut=uncut))

    plan = _moved(s, dx=south + 1.0 - west)  # the west street 1 ft farther than the moved south line
    assert end_door.wall_of(s, plan)
    assert end_door.wall_of(moved_in(0.5), plan)
    assert end_door.wall_of(moved_in(3.0), plan) is None and q.drawn_door_turned(moved_in(3.0), plan)


def test_from_new_year_the_end_door_must_be_by_the_longest_street_wall(corpus, end_on, monkeypatch) -> None:  # noqa: F811
    """The end door is 7.6 ft from the building's back and some 17 ft from its
    front: with a street along the front, that wall is the longest."""
    s = _clackamas(corpus, end_on, "east", monkeypatch)
    xs = [x for x, _ in s.drawing["building"][:4]]
    ys = [y for _, y in s.drawing["building"][:4]]
    south = min(ys) - min(e.y1 for e in s.lot.edges.edges)
    east = max(e.x2 for e in s.lot.edges.edges) - max(xs)
    plan = _moved(s, dx=east - south - 5.0)
    assert end_door.wall_of(s, plan) is None
    assert end_door.wall_of(_clackamas(corpus, end_on, "east", monkeypatch, EVE), plan)
    # No street along either long side: the end is the longest street wall.
    plain = dataclasses.replace(end_on, rules=corpus.resolve(CLACKAMAS, "R10"))
    monkeypatch.setitem(q._WORKER, "law_on", NEW_YEAR)
    assert end_door.wall_of(plain)


# --- the cities: Milwaukie Ord. 2267, Happy Valley Ord. 607, Estacada Ord. 2026-012 ---


@pytest.mark.parametrize("zone", ["R-MD", "R-HD", "DMU", "NMU", "GMU", "SMU"])
def test_milwaukie_middle_housing_meets_the_zones_lot_standards(corpus, zone: str) -> None:
    held = corpus.layers["or/clackamas/milwaukie"].zones[zone].values
    assert "lot_of_record_relief" not in held
    words = _flat(_said("or/clackamas/milwaukie/amended/ord2267.txt#L3356-L3367"))
    assert _flat("All middle housing development") in words
    assert _flat("lot and development standards") in words


def test_happy_valley_mur_s_holds_the_ordinance_607_lot_rows(corpus) -> None:
    held = corpus.layers["or/clackamas/happy-valley"].zones["MURS"].values
    assert held["min_lot_width_ft"].value == 40
    assert held["min_lot_depth_ft"].value == 60
    assert held["min_frontage_ft"].value == 40
    assert held["max_coverage_pct"].value == 60
    # The looser 5,000 sq ft minimum waits for the signed ordinance.
    for zone in ("R5", "MURS"):
        assert corpus.layers["or/clackamas/happy-valley"].zones[zone].values["min_lot_sqft"].value == 7000


@pytest.mark.parametrize("code", ["C-1", "R-2"])
def test_estacada_drops_the_fourplex_on_its_day_and_not_before(corpus, code: str) -> None:  # noqa: F811
    def paths(day: date) -> list:
        zone = law_in_force(corpus.layers, day)["or/clackamas/estacada"].zones[code]
        use = zone.values["quadplex_allowed"]
        return [use.value, *(v.value for v in use.variants)]

    assert True in paths(date(2027, 1, 12))
    assert True not in paths(date(2027, 1, 13))


@pytest.mark.parametrize("zone", ["C-2", "CMU", "NCR"])
def test_estacada_four_townhome_lots_owe_ten_feet_at_the_free_sides(corpus, zone: str) -> None:
    def side(day: date) -> dict:
        row = law_in_force(corpus.layers, day)["or/clackamas/estacada"].zones[zone].values["setback_side_ft"]
        return {None: row.value, **{tuple(v.when): v.value for v in row.variants}}

    assert side(date(2027, 1, 12)) == {None: 5}
    assert side(date(2027, 1, 13)) == {None: 5, ("unit_lots",): 10}
