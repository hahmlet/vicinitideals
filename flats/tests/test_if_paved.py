"""A lot is not RED for a street only an old record calls gravel
(:mod:`flats.ingest.if_paved`, FOLLOWUPS 540)."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, box

from flats.fit import fire_roads
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan, if_paved, quadfit
from flats.score import relief as relief_mod
from flats.score import slack as slack_mod
from flats.score.flags import Colour
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_passing_plan import _held

pytestmark = pytest.mark.unit

GRAVEL_FLAG = "FIRE-GRAVEL-STREET"


def _network(*pieces: fire_roads.Piece) -> fire_roads.Network:
    geoms = np.asarray([p.geom for p in pieces], dtype=object)

    def walks(stand: str) -> fire_roads.Walks:
        far = np.full(len(pieces), 1000.0)
        return fire_roads.Walks(np.asarray([bool(getattr(p, stand)) for p in pieces]), far, far)

    roads = fire_roads.Roads(shapely.STRtree(geoms), geoms, *(walks(k) for k in ("stand", "free", "row", "gravel")))
    return fire_roads.Network({150.0: roads}, fire_roads.rules())


def _piece(line: LineString, *, stand: bool = False, free: bool = False, gravel: bool = True) -> fire_roads.Piece:
    return fire_roads.Piece(line, stand, free=free, row=True, gravel=gravel)


def _lot(green, line: LineString, gap: float):  # noqa: F811
    x0, y0, x1, _ = line.bounds
    return dataclasses.replace(green.lot, lot_geom=box(x0, y0 - gap - 100, x1, y0 - gap), layer_id=None)


STREET = LineString([(0, 0), (100, 0)])


def _asked(s, lot, rough, other):
    calls = []

    def again(asked, design, roads):
        calls.append((asked, design, roads))
        return other

    return if_paved.settled(s, lot, rough, again), calls


def test_only_a_red_lot_near_such_a_street_is_read_again(green) -> None:  # noqa: F811
    rough = if_paved.driven(_network(_piece(STREET)))
    near, far = _lot(green, STREET, 40.0), _lot(green, STREET, if_paved.NEAR_FT + 10)
    yellow = _held(green, fc.NEAR_FLAG)
    assert len(_asked(_red(green), near, rough, yellow)[1]) == 1
    for s, lot, on in ((_red(green), far, rough), (yellow, near, rough), (green, near, rough), (_red(green), near, None)):
        got, calls = _asked(s, lot, on, yellow)
        assert got is s and not calls
    # A street that is one either way asks nothing.
    paved = if_paved.driven(_network(_piece(STREET, stand=True, free=True)))
    assert not _asked(_red(green), near, paved, yellow)[1]


def test_the_plan_found_is_yellow_and_never_green(green) -> None:  # noqa: F811
    rough, lot = if_paved.driven(_network(_piece(STREET))), _lot(green, STREET, 40.0)
    red, yellow = _red(green), _held(green, fc.NEAR_FLAG)
    out, _ = _asked(red, lot, rough, yellow)
    assert out.signed.colour is Colour.yellow and out.foundation[if_paved.KEY] == {"instead_of": [fc.CHECK]}
    held, _ = _asked(red, lot, rough, green)
    assert held.signed.colour is Colour.yellow and held.screening.colour is Colour.yellow
    assert held_plan.UNSETTLED in {f.code for f in held.signed.flags}
    assert _asked(red, lot, rough, _red(green))[0] is red


def test_the_second_reading_drives_the_street_and_holds_nothing_of_the_first(green) -> None:  # noqa: F811
    net = _network(_piece(STREET), _piece(LineString([(0, 300), (100, 300)]), gravel=False))
    lot = _lot(green, STREET, 40.0)
    _, ((asked, _, roads),) = _asked(_red(green), lot, if_paved.driven(net), green)
    at = roads.at(None)
    assert list(at.walks.stand) == list(at.freed.stand) == [True, False]
    assert not net.at(None).walks.stand.any()
    assert asked.searches is not lot.searches and asked.searches.work is not lot.searches.work


def test_no_network_no_second_reading() -> None:
    assert if_paved.driven(None) is None
    assert if_paved.driven((None, None, None)) is None


def test_the_plan_is_measured_from_the_roads_as_known_and_keeps_its_holds(green, monkeypatch) -> None:  # noqa: F811
    known, seen = object(), []

    def fire_checked(s, lot, roads, *, policy, relief, fitter):
        seen.append((roads, fitter, s.facts.fire_route_ft, s.facts.fire_route_tried))
        return _held(s, GRAVEL_FLAG)

    monkeypatch.setattr(quadfit, "fire_checked", fire_checked)
    one = _held(green, fc.NEAR_FLAG)
    out = quadfit._hose_again(one, known, policy=slack_mod.load_policy(), relief=relief_mod.load_policy())
    assert seen == [(known, None, None, False)]
    assert out.signed.colour is Colour.yellow
    assert {GRAVEL_FLAG, fc.NEAR_FLAG} <= {f.code for f in out.signed.flags}
