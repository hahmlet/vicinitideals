"""A recorded pavement width puts the edge a clear-vision area is measured from
where it surely is, never too far from the lot (FOLLOWUPS 373)."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
import shapely

from flats.geom import pavement
from flats.geom.curbs import StreetEdges
from flats.ingest import quadfit

pytestmark = pytest.mark.unit

#: A lot line along y = 0, its street's centreline 27 ft off.
AT, ALONG, FOOT = (0.0, 0.0), (1.0, 0.0), (0.0, -27.0)


def _line(y: float, *, up: bool = False) -> shapely.LineString:
    return shapely.LineString([(0, y - 200), (0, y + 200)] if up else [(-200, y), (200, y)])


@pytest.fixture
def widths(monkeypatch):
    def put(*got):
        edges = StreetEdges.build(widths=got)
        monkeypatch.setattr(pavement, "recorded", lambda: edges)

    put()
    return put


def _edge(held=None, at=AT, along=ALONG, foot=FOOT):
    return pavement.edge_at_least_ft(at, along, foot, held)


def test_half_the_width_and_a_margin_come_off_the_nearer_centreline(widths) -> None:
    widths((_line(-27.0), 28.0))
    assert _edge() == pytest.approx(27.0 - 14.0 - pavement.MARGIN_FT)
    widths((_line(-24.0), 28.0))
    assert _edge() == pytest.approx(24.0 - 14.0 - pavement.MARGIN_FT)
    widths((_line(-30.0), 28.0))
    assert _edge() == pytest.approx(27.0 - 14.0 - pavement.MARGIN_FT)


def test_the_widest_road_recorded_there_counts(widths) -> None:
    widths((_line(-27.0), 20.0), (_line(-28.0), 36.0))
    assert _edge() == pytest.approx(27.0 - 18.0 - pavement.MARGIN_FT)
    assert _edge(StreetEdges.build(widths=[(_line(-27.0), 40.0)])) == pytest.approx(2.0)


def test_a_pavement_that_may_reach_the_lot_line_is_read_there(widths) -> None:
    widths((_line(-27.0), 50.0))
    assert _edge() == 0.0


def test_nothing_is_read_off_another_street(widths) -> None:
    assert _edge() is None
    widths((_line(-27.0, up=True), 28.0))  # the cross street
    assert _edge() is None
    widths((_line(-60.0), 28.0))  # too far from this street's centreline
    assert _edge() is None
    widths((_line(-27.0), 28.0))
    assert _edge(foot=(0.0, -80.0)) is None  # no street of this lot's


def test_the_county_widths_are_held_in_the_repo() -> None:
    got = pavement.recorded.__wrapped__()
    assert len(got.width_ft) == 4442
    used = got.width_ft[np.isfinite(got.width_ft)]
    # 63 cannot hold the lanes recorded beside them: the lot line there.
    assert len(used) == 4442 - 63
    assert used.min() >= 10.0 and used.max() == 104.0 and float(np.median(used)) == 28.0


def test_a_record_that_cannot_be_used_leaves_the_curb_at_the_lot_line(widths) -> None:
    widths((_line(-27.0), float("inf")), (_line(-28.0), 20.0))
    assert _edge() == 0.0


def _roads(edges=None):
    lines = np.array([_line(-27.0)], dtype=object)
    return shapely.STRtree(lines), lines, edges


@pytest.mark.parametrize(
    "basis,ft",
    [("pavement_edge", 8.0), ("curb", 8.0), ("travel_lane", 8.0), ("back_of_curb", 0.0), ("unstated", 0.0), ("lot_line", 0.0)],
)
def test_only_a_code_that_measures_from_the_road_is_read_there(widths, basis, ft) -> None:
    widths((_line(-27.0), 28.0))
    mouth = SimpleNamespace(cx=0.0, cy=0.0, tx=1.0, ty=0.0)
    assert quadfit._mouth_curb_ft(mouth, basis, _roads(), None) == (pytest.approx(ft), ft > 0)
    assert quadfit._mouth_curb_ft(mouth, basis, None, None) == (0.0, False)


def test_a_drawn_curb_comes_before_a_recorded_width(widths) -> None:
    widths((_line(-27.0), 28.0))
    drawn = StreetEdges.build(curbs=[_line(-12.0)], widths=[(_line(-27.0), 30.0)])
    mouth = SimpleNamespace(cx=0.0, cy=0.0, tx=1.0, ty=0.0)
    assert quadfit._mouth_curb_ft(mouth, "back_of_curb", _roads(drawn), None) == (pytest.approx(12.0), False)
