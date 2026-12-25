"""A mapped street the city's own paving record does not show (FOLLOWUPS 532):
the drive that opens onto one, or the doors that face one, are no GREEN
(:mod:`flats.ingest.street_paved`)."""

from __future__ import annotations

import csv
import dataclasses
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, box

from flats.geom.curbs import StreetEdges
from flats.geom.edges import EdgeClass
from flats.ingest import street_paved as sp
from flats.score.flags import Colour, registry
from flats.score.screen import Triage
from flats.tests.test_each_reading_302 import green  # noqa: F401 -- the fixture
from flats.tests.test_strip_lines import _as

pytestmark = pytest.mark.unit

RECORD = "pave_width_portland"
#: A lot 100 ft by 150, a street 30 ft off along its south line and another
#: along its east.
LOT = box(0.0, 0.0, 100.0, 150.0)
SOUTH = LineString([(-200.0, -30.0), (300.0, -30.0)])
EAST = LineString([(130.0, -200.0), (130.0, 300.0)])
#: The building, its court behind it, and a drive south from the court.
PLAN = {
    "building": [[10, 20], [35, 20], [35, 100], [10, 100], [10, 20]],
    "court": [[40, 60], [85, 60], [85, 110], [40, 110], [40, 60]],
    "drive": [[60, 0], [72, 0], [72, 60], [60, 60], [60, 0]],
}


def _edge(x1, y1, x2, y2, cls=EdgeClass.front, alley=False, public=True, name=None):
    return SimpleNamespace(x1=x1, y1=y1, x2=x2, y2=y2, cls=cls, alley=alley, public_road=public, street_name=name)


FRONT, EDGE_E = _edge(0, 0, 100, 0), _edge(100, 0, 100, 150, EdgeClass.street_side)


def _lot(*edges, access=()):
    return SimpleNamespace(edges=SimpleNamespace(edges=edges), lot_geom=LOT, access=access, jurisdiction="portland")


def _record(*lines):
    return StreetEdges.build(widths=[(ln, 28.0) for ln in lines], keys=(RECORD,))


def test_the_drives_mouth_is_asked_of_the_street_it_opens_onto():
    (mouth,) = sp.mouths(_lot(FRONT, EDGE_E), PLAN)
    assert mouth == pytest.approx((66.0, 0.0, 0.0, -1.0))
    assert sp.built(*mouth, _record(SOUTH))
    assert not sp.built(*mouth, _record(EAST))  # another street's record is not this one's


def test_a_record_that_ends_short_of_the_mouth_is_no_street_there():
    """1N2E26AB  -06100: 132nd Ave is paved up the block, not beside the lot."""
    (mouth,) = sp.mouths(_lot(FRONT), PLAN)
    assert not sp.built(*mouth, _record(LineString([(-200.0, -30.0), (40.0, -30.0)])))


def test_a_drive_drawn_short_of_the_line_opens_onto_the_street_ahead_of_it():
    """1N2E18CC  -06500: the drive stops at the building's front, 9 ft off a
    jog in the street line to its side and 21 ft off the street it runs to."""
    plan = {**PLAN, "drive": [[84, 20], [96, 20], [96, 60], [84, 60], [84, 20]],
            "court": [[80, 60], [96, 60], [96, 110], [80, 110], [80, 60]]}
    (mouth,) = sp.mouths(_lot(FRONT, EDGE_E), plan)
    assert mouth[1:] == pytest.approx((0.0, 0.0, -1.0))
    assert 80 < mouth[0] < 100
    alley = _edge(0, 0, 100, 0, EdgeClass.rear, alley=True)
    assert list(sp.mouths(_lot(alley, EDGE_E), plan)) == []


def test_an_alley_a_private_road_or_a_private_drive_is_not_asked_about():
    alley = _edge(0, 0, 100, 0, EdgeClass.rear, alley=True)
    private = _edge(0, 0, 100, 0, public=False)
    assert list(sp.mouths(_lot(alley, EDGE_E), PLAN)) == []
    assert list(sp.mouths(_lot(private, EDGE_E), PLAN)) == []
    side = _edge(0, 0, 100, 0, EdgeClass.side)
    assert list(sp.mouths(_lot(side, EDGE_E, access=((0.0, 0.0, 100.0, 0.0),)), PLAN)) == []


def test_a_lot_read_without_its_freeway_line_is_asked_of_its_named_streets():
    """1N2E26AB  -06100, beside I-84: that reading says of no line that it is
    a public street."""
    named, freeway = _edge(0, 0, 100, 0, public=False, name="132ND AVE"), _edge(100, 0, 100, 150, public=False)
    (mouth,) = sp.mouths(_lot(named, freeway), PLAN)
    assert mouth == pytest.approx((66.0, 0.0, 0.0, -1.0))


def test_a_court_with_no_drive_is_asked_of_the_street_it_stands_nearest():
    plan = {**PLAN, "drive": None}
    ((x, y, nx, ny),) = sp.mouths(_lot(FRONT, EDGE_E), plan)
    assert (x, nx, ny) == pytest.approx((100.0, 1.0, 0.0)) and 60.0 <= y <= 110.0


def test_the_doors_need_20_ft_of_recorded_street_before_them():
    wall, line = [((10.0, 100.0), (10.0, 20.0))], [(-5.0, 0.0, -5.0, 150.0)]
    west = LineString([(-35.0, -200.0), (-35.0, 300.0)])
    ask = lambda edges: sp.doors_ft(wall, (22.0, 60.0), line, 0.6, edges)  # noqa: E731
    assert ask(_record(west)) == pytest.approx((80.0, 80.0))
    assert ask(_record(EAST)) == pytest.approx((80.0, 0.0))
    sees, paved = ask(_record(LineString([(-35.0, -200.0), (-35.0, 30.0)])))
    assert sees == pytest.approx(80.0) and 0.0 < paved < sp.DOORS_MIN_FT


def test_a_street_seen_built_stands(monkeypatch):
    (mouth,) = sp.mouths(_lot(FRONT), PLAN)
    monkeypatch.setattr(sp, "seen", lambda: ((66.0, -20.0),))
    assert sp.built(*mouth, _record(EAST))
    monkeypatch.setattr(sp, "seen", lambda: ((66.0, 160.0),))  # behind the lot
    assert not sp.built(*mouth, _record(EAST))


def _shown(green, jurisdiction="portland"):  # noqa: F811
    lot = dataclasses.replace(green.lot, jurisdiction=jurisdiction)
    return dataclasses.replace(green, lot=lot, screened_on=lot)


def test_a_green_on_an_unrecorded_street_is_yellow_with_the_question(green, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sp, "mouths", lambda lot, plan: iter([(0.0, 0.0, 0.0, -1.0)]))
    here = _shown(green)
    out = sp.checked(here, _record(LineString([(5000.0, 0.0), (5000.0, 100.0)])))
    for x in (out.screening, out.signed):
        assert x.triage is Triage.yellow and x.reasons.count(sp.REASON) == 1
        (flag,) = [f for f in x.flags if f.code == sp.FLAG]
        assert "the drive opens onto" in flag.source and sp.RULING in flag.source
    assert out.signed.colour is Colour.yellow and registry()[sp.FLAG].severity >= 1


def test_no_place_without_a_record_and_no_other_colour_is_asked(green, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sp, "mouths", lambda lot, plan: iter([(0.0, 0.0, 0.0, -1.0)]))
    far = _record(LineString([(5000.0, 0.0), (5000.0, 100.0)]))
    for s, edges in (
        (_shown(green, "gresham"), far),  # it keeps no such record
        (_shown(green), None),
        (_shown(green), dataclasses.replace(far, keys=("curbs_tigard",))),  # the snapshot does not hold it
    ):
        assert sp.checked(s, edges) is s
    for colour in ("yellow", "red"):
        s = _as(_shown(green), colour)
        assert sp.checked(s, far) is s


def test_each_street_seen_built_says_who_saw_what():
    with sp.SEEN_PATH.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows and len(sp.seen()) == len(rows)
    for r in rows:
        assert r["street"] and len(r["why"]) > 20, r
        assert 7_500_000 < float(r["x"]) < 7_800_000 and 500_000 < float(r["y"]) < 800_000
