"""A lot RED on the hose alone beside a private road somebody doubts: YELLOW
where the hose reaches from it, RED where it does not
(:mod:`flats.ingest.doubted_road`, FOLLOWUPS 601).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("shapely")

import shapely  # noqa: E402
from shapely.geometry import LineString  # noqa: E402

from flats.designs.model import load_catalog  # noqa: E402
from flats.encode.load import load_trusted  # noqa: E402
from flats.fit import fire_roads  # noqa: E402
from flats.geom import curbs, dedication  # noqa: E402
from flats.ingest import doubted_road as dr  # noqa: E402
from flats.ingest.quadfit import lot_from_row, screen_lot  # noqa: E402
from flats.score import relief, slack  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_dedication import X0, Y0  # noqa: E402
from flats.tests.test_widened_street import _row  # noqa: E402

CODE = "LOT-READING-UNSETTLED"
WIDE = 110.0
#: The street's middle line ahead of the lot, ft: about as far as the code reaches
#: for a truck, and past it. Its hose is 157 ft and 198 ft.
NEAR, FAR = 49.0, 62.0


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def _doubted_row():
    """test_widened_street's lot, ``WIDE`` ft wide, its left line a street only
    by a private road on the lot next door."""
    row = _row(45.0)
    x1, y1 = X0 + WIDE, Y0 + 200.0
    without = [[X0, Y0, x1, Y0, "F"], [x1, Y0, x1, y1, "S"], [x1, y1, X0, y1, "R"], [X0, y1, X0, Y0, "S"]]
    edges = [*without[:3], [*without[3][:4], "F"]]
    second = dict(
        tier="A", tier_why="", lines_by="", rear_lines=None, edges=without, front_bearings=[], frontage_ft=WIDE,
        lot_width_ft=WIDE, lot_depth_ft=200.0, lot_widths_json=None, fronts_cul_de_sac=False,
    )
    road = [*dedication.key(*edges[0][:4]), 45.0, True, None, {"street_class_washington": "arterial"}]
    return {
        **row,
        "area_sqft": WIDE * 200.0,
        "frontage_ft": WIDE,
        "lot_width_ft": WIDE,
        "road_widths_json": json.dumps([road]),
        "wkb": shapely.to_wkb(shapely.box(X0 + 5, Y0 + 10, x1 - 5, y1 - 5)),
        "lot_wkb": shapely.to_wkb(shapely.box(X0, Y0, x1, y1)),
        "edges_json": json.dumps(edges),
        "street_kind_json": json.dumps(["street", None, None, "drive_off_lot"]),
        "sans_drive_json": json.dumps({"doubtful": second}),
    }


def _screened(corpus, *, ahead: float, lane_from: float, stands=(True, True)):
    """The street ``ahead`` ft off the front line, the private road 20 ft off the left
    line from ``lane_from`` ft behind the front line to the rear one: close to the
    front it would carry the truck for the front line too."""
    front = LineString([(X0 - 300, Y0 - ahead), (X0 + 400, Y0 - ahead)])
    lane = LineString([(X0 - 20, Y0 + lane_from), (X0 - 20, Y0 + 200)])
    geoms = np.array([front, lane], dtype=object)
    ends = np.array([700.0, 200.0 - lane_from])
    walks = fire_roads.Walks(np.array(stands), np.zeros(2), ends)
    edges = curbs.StreetEdges.build(widths=[(front, 24.0), (lane, 24.0)])
    (s,) = screen_lot(
        lot_from_row(_doubted_row(), corpus.layers), [load_catalog().latest("pod80x25")], rules=corpus,
        policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0,
        roads=(shapely.STRtree(geoms), geoms, edges, walks),
    )
    return s


def test_reached_from_the_doubted_road_the_lot_is_yellow_never_green(corpus) -> None:
    s = _screened(corpus, ahead=NEAR, lane_from=100.0)
    for x in (s.screening, s.signed):
        assert x.colour is Colour.yellow and x.triage is not Triage.green
        (note,) = [f for f in x.flags if f.code == CODE]
        assert "private road by the lot" in note.source and "misses fire_access_ft" in note.source
    # The figure kept is the one without the road, and so is the reading.
    assert s.facts.fire_route_ft > 155.0 and not s.lot.hose_from_doubted


def test_a_road_the_truck_cannot_use_leaves_the_lot_red(corpus) -> None:
    s = _screened(corpus, ahead=FAR, lane_from=-FAR, stands=(True, False))
    assert s.signed.colour is Colour.red and CODE not in {f.code for f in s.signed.flags}


# --- who is asked ------------------------------------------------------------


def _answer(colour: Colour, *binds: str):
    return SimpleNamespace(
        signed=SimpleNamespace(colour=colour, binds=tuple(SimpleNamespace(check=b) for b in binds)), design="pod",
        facts=SimpleNamespace(fire_route_ft=170.0),
    )


def test_only_a_lot_red_on_the_hose_alone_is_asked() -> None:
    def asked(s, every_street=lambda lot: "every"):
        seen: list = []
        (got,) = dr.checked("lot", [s], every_street, lambda lot, design: seen.append(lot))
        assert got is s
        return seen

    assert asked(_answer(Colour.red, dr.CHECK)) == ["every"]
    assert asked(_answer(Colour.red, dr.CHECK), lambda lot: None) == []
    for other in (
        _answer(Colour.green), _answer(Colour.yellow), _answer(Colour.red, dr.CHECK, "fit_ft"), _answer(Colour.red),
    ):
        assert asked(other) == []


def test_a_road_that_does_not_reach_either_leaves_the_red() -> None:
    red = _answer(Colour.red, dr.CHECK)
    (got,) = dr.checked("lot", [red], lambda lot: lot, lambda *_: _answer(Colour.red, dr.CHECK))
    assert got is red
