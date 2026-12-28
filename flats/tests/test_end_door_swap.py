"""Whether a plan drawn with the standard building could be the side-door one, as it
stands (FOLLOWUPS 187; :mod:`flats.ingest.end_door_swap`): the steps at home 1's end
door, off the drawing and the ground."""

from __future__ import annotations

import json

import numpy as np
import pytest

from flats.foundation.frame import frame
from flats.ingest import end_door_swap as swap
from flats.ingest import foundation_cap as fc

pytestmark = pytest.mark.unit

X0, Y0 = 7650000.0, 680000.0
# A 110 x 120 ft corner lot, a street along its south side and its west one.
SOUTH, WEST = (X0, Y0, X0 + 110, Y0), (X0, Y0 + 120, X0, Y0)
EDGES = [[*SOUTH, "F"], [X0 + 110, Y0, X0 + 110, Y0 + 120, "S"], [X0 + 110, Y0 + 120, X0, Y0 + 120, "S"], [*WEST, "F"]]
PDX, WASHCO, BEAVERTON = (("or/multnomah/portland", "R5"), ("or/washington/_unincorporated", "R-5"),
                          ("or/washington/beaverton", "RMB"))


class _Slope:
    """Ground rising ``rise`` ft per ft north and ``east`` ft per ft east."""

    def __init__(self, rise=0.0, east=0.0, blank=False):
        self.rise, self.east, self.blank = rise, east, blank

    def z_reader(self, ring, *, coarse=False):
        if self.blank:
            return None, None, None

        def z(pts):
            p = np.asarray(pts, dtype=float).reshape(-1, 2)
            return 100.0 + self.rise * (p[:, 1] - Y0) + self.east * (p[:, 0] - X0)
        return z, "dem_1m", 1.0


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    fc._CACHE.clear()
    monkeypatch.setattr(fc, "dem_of", lambda terrain: terrain)
    yield
    fc._CACHE.clear()


def _box(x, y, wide, deep):
    return [[X0 + x, Y0 + y], [X0 + x + wide, Y0 + y], [X0 + x + wide, Y0 + y + deep], [X0 + x, Y0 + y + deep], [X0 + x, Y0 + y]]


def _ask(terrain, *, left=15.0, front=20.0, place=PDX, lane=None, drive=None, flags=(), cap=None, best="A dry", **row):
    """The answer on an 80 x 25 building ``left`` ft from the west street, its front ``front``
    ft from the south one: home 1 is on the left, toward the west street."""
    ring = _box(left, front, 80, 25)
    fr = frame(ring, [SOUTH])
    full = {
        "TLID": "A  -1", "layer_id": place[0], "zone": place[1], "observed": json.dumps({"corner_lot": True}),
        "flags": json.dumps(list(flags)),
        "drawing": json.dumps({"building": ring, "envelope": [_box(left, front, 80, 60)], "lane": lane, "drive": drive}),
        "foundation_cap": json.dumps({"best": best, "ground_class": "B", **(cap or {})}), **row,
    }
    return swap.reader(terrain)(fr, full, EDGES, [SOUTH, WEST])


#: A fall of 3 ft in 100 toward the west street: three steps at home 1's end.
FALL = _Slope(east=0.03)


def test_an_end_door_with_room_for_its_steps_is_shown():
    assert _ask(_Slope()) == "" and _ask(FALL) == ""


def test_an_end_door_over_six_steps_is_not():
    # Falling 12 ft in 100 to the west: home 1's end stands ten feet out of the ground.
    assert _ask(_Slope(east=0.12), best="B") == "a door would stand more than six steps up"


def test_a_floor_that_would_move_is_not():
    assert _ask(FALL, best="B") == "the building would need another floor height"


def test_steps_that_reach_the_lane_or_the_drive_are_not():
    beside = _box(12, 0, 3, 120)
    assert "into the lane" in _ask(FALL, lane=beside) and "into the drive" in _ask(FALL, drive=beside)
    assert "off the lot" in _ask(FALL, left=3.0) or "lot line" in _ask(FALL, left=3.0)


def test_a_place_that_keeps_steps_out_of_a_street_yard_holds_it():
    assert swap.kept_ft({"layer_id": BEAVERTON[0], "zone": BEAVERTON[1]}, 3) is None
    # Washington County lets steps to 30 in up into every yard (418-1.3), taller ones into none beside a street.
    low = _Slope(east=0.012)
    assert "into the yard" in _ask(low, place=BEAVERTON) and _ask(low, place=WASHCO) == ""
    assert "into the yard" in _ask(FALL, place=WASHCO)


def test_steps_keep_off_an_easement_along_the_street():
    row = {"layer_id": PDX[0], "zone": PDX[1]}
    assert swap.kept_ft(row, 3) == 0
    eight = [{"code": "UTILITY-EASEMENT-ASSUMED", "bounds": [8.0]}]
    assert swap.kept_ft({**row, "flags": json.dumps(eight)}, 3) == 8
    assert swap.kept_ft({**row, "sidewalk_easement_ft": 6.0}, 3) == 6
    assert _ask(FALL, left=9.0) == "" and "into the yard" in _ask(FALL, left=9.0, flags=eight)


def test_steps_out_on_somebody_elses_road_are_not(monkeypatch):
    """FOLLOWUPS 578: a private road along the west line, inside the lot."""
    from shapely.geometry import box

    assert _ask(FALL, left=15.0) == "" and _ask(_Slope(), left=11.0) == ""
    monkeypatch.setattr(swap.others_way, "own_ground", lambda tlid, lot: box(X0, Y0, X0 + 10, Y0 + 120))
    assert "somebody else's road" in _ask(FALL, left=13.0)
    # Level with the ground: the landing keeps off it too.
    assert "somebody else's road" in _ask(_Slope(), left=11.0)
    assert _ask(FALL, left=20.0) == ""


def test_ground_that_cannot_be_read_and_a_lowered_floor_are_not_shown():
    assert _ask(_Slope(blank=True)) == _ask(None) == swap.UNREAD
    assert "set lower into the slope" in _ask(FALL, cap={"lowered": {"depth_in": 24}})
