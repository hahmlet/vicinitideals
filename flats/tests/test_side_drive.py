"""A corner court off the side street may stand elsewhere only on a proven
drive (:mod:`flats.ingest.side_drive`; wrong-red round 2, cause 1).

The contracts:

* the drive runs straight from the court's aisle to the street the code names,
  over the lot, clear of the building, of overlay ground and of steep ground,
  and goes into the drawing;
* the court keeps its street yard, the mouth keeps off the corner, and where
  the city spaces drives the spot keeps every distance;
* each lot the round held back stays out of GREEN: an unclassed street
  (1N1E35DB 01100, 32E05C 00400, 1S224CA01500, 1S206D000800), a court up to
  the sidewalk (1N2E22BC 06300, 3.8 ft from Sandy; 1N1E35DB 01100, 2.9 ft),
  a mouth on the corner's own short line (1N2E22BC 06300);
* the red search is open to these plans alone.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom.edges import EdgeClass, LotEdges, Tier  # noqa: E402
from flats.ingest import passing_plan as pp  # noqa: E402
from flats.ingest import side_drive as sd  # noqa: E402
from flats.ingest.quadfit import COURT_END  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_court_end import LOT, _box, _edge, _rules_with  # noqa: E402
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

# The lot is 100 x 150: the front street south, the side street west. The
# building runs across it, the court 45 ft deep behind (a 5 ft gap, an 18 ft
# row, a 22 ft aisle), its west end 10 ft off the side street.
BUILDING = shapely.box(10, 20, 90, 60)
COURT = shapely.box(10, 65, 90, 110)
WEST = (0.0, 150.0, 0.0, 0.0)
SOUTH = (0.0, 0.0, 100.0, 0.0)


def _edges(front_rank: int | None = 1, side_rank: int | None = 0, extra=()) -> LotEdges:
    def ranked(e, rank):
        return dataclasses.replace(e, street_rank=rank)

    edges = [
        ranked(_edge(0, 0, 100, 0, EdgeClass.front), front_rank),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear),
        ranked(_edge(0, 150, 0, 0, EdgeClass.street_side), side_rank),
        *extra,
    ]
    return LotEdges(Tier.clean, tuple(edges), (90.0, 180.0), 100.0, 1.0)


@pytest.fixture
def plan(corpus, policies):  # noqa: F811
    def make(*, access="side", court=COURT, building=BUILDING, edges=None, carve=None, steep=None, lot=LOT,
             envelope=None, **rules):
        _, s = _green(corpus, policies)
        here = dataclasses.replace(
            s.lot,
            facts=dataclasses.replace(s.lot.facts, corner=True, alley_at_rear=False),
            edges=edges or _edges(),
            lot_geom=lot,
            carve=carve,
            steep=steep,
            # Oregon City spaces drives: every street read clear here.
            driveway_spacing_at=(((WEST,), ds.CLEAR, ()), ((SOUTH,), ds.CLEAR, ())),
        )
        env = dataclasses.replace(s.envelope, geom=envelope or shapely.box(10, 10, 95, 130))
        drawing = {"fits": True, "building": _box(building), "court": _box(court)}
        return dataclasses.replace(
            s, rules=_rules_with(s, corner_access_street=access, **rules), lot=here, envelope=env, drawing=drawing
        )

    return make


def _drive(s):
    got = sd.proved(s, s.drawing)
    return None if got is None else shapely.Polygon(got[sd.KEY])


# --- the drive ------------------------------------------------------------


def test_the_drive_runs_from_the_aisle_to_the_side_street(plan) -> None:
    s = plan()
    assert sd.side_fed(s)
    drive = _drive(s)
    x0, y0, x1, y1 = drive.bounds
    assert (x0, x1) == (0.0, 10.0)
    assert y1 - y0 == pytest.approx(sd._width(s))
    # Out the end of an aisle: the near one 70..92, the far one 88..110.
    assert 70.0 <= y0 and y1 <= 110.0
    # The drawing it was given is left alone.
    assert sd.KEY not in s.drawing


def test_a_neighbours_ground_between_the_court_and_the_street_proves_nothing(plan) -> None:
    lot = LOT.difference(shapely.box(0, 60, 4, 120))
    assert _drive(plan(lot=lot)) is None


def test_overlay_and_steep_ground_in_the_way_prove_nothing(plan) -> None:
    strip = shapely.box(3, 0, 7, 150)
    assert _drive(plan(carve=strip)) is None
    assert _drive(plan(steep=strip)) is None


def test_the_building_in_the_way_proves_nothing(plan) -> None:
    # An L of the building standing between the court's end and the street.
    s = plan()
    drawn = {**s.drawing, "building": [[2, 20], [90, 20], [90, 60], [8, 60], [8, 112], [2, 112], [2, 20]]}
    assert sd.proved(s, drawn) is None


def test_a_plan_that_does_not_fit_or_is_tight_proves_nothing(plan) -> None:
    s = plan()
    assert sd.proved(s, {**s.drawing, "fits": False}) is None
    assert sd.proved(s, {**s.drawing, "tight": True}) is None
    assert sd.proved(s, None) is None


# --- the street the code names ---------------------------------------------


def test_the_lowest_classed_street_is_named(plan) -> None:
    assert sd.named_lines(plan(access="lowest_class")) == (WEST,)
    assert WEST not in sd.named_lines(plan(access="lowest_class", edges=_edges(0, 1)))
    # The court's end meets the west line only: with the front the quieter,
    # nothing is proven.
    assert _drive(plan(access="lowest_class", edges=_edges(0, 1))) is None


def test_no_street_named_is_no_drive(plan) -> None:
    assert sd.named_lines(plan(access="front")) == ()


@pytest.mark.parametrize("ranks", [(None, 0), (0, None), (None, None)])
def test_an_unclassed_street_is_never_settled(plan, ranks) -> None:
    """1N1E35DB 01100 (Davis St), 32E05C 00400, 1S224CA01500, 1S206D000800."""
    s = plan(access="lowest_class", edges=_edges(*ranks))
    assert sd.rank_unread(s)
    assert not sd.rank_unread(plan(access="side", edges=_edges(*ranks)))
    assert not sd.rank_unread(plan(access="lowest_class"))


# --- the street yard and the corner ------------------------------------------


@pytest.mark.parametrize("off", [2.9, 3.8])
def test_a_court_up_to_the_sidewalk_is_not_proven(plan, off) -> None:
    """1N1E35DB 01100 (2.9 ft off the line) and 1N2E22BC 06300 (3.8 ft): a
    zone that keeps no yard there still keeps the caution."""
    court = shapely.box(off, 65, 90, 110)
    bare = shapely.box(0, 0, 100, 130)
    assert _drive(plan(court=court, envelope=bare)) is None
    assert _drive(plan(court=shapely.box(5, 65, 90, 110), envelope=bare)) is not None


def test_the_parking_setback_the_zone_states_is_kept(plan) -> None:
    assert _drive(plan(parking_street_setback_ft=10.0)) is not None
    assert _drive(plan(parking_street_setback_ft=15.0)) is None


def test_the_court_keeps_the_yard_the_ground_keeps(plan) -> None:
    # The buildable ground stands 20 ft off the side street.
    assert _drive(plan(envelope=shapely.box(20, 10, 95, 130))) is None


def test_a_mouth_near_another_street_is_not_proven(plan) -> None:
    """1N2E22BC 06300: the exit ran onto the corner's short diagonal line."""
    # A third street along the north line, 25 ft from any mouth the aisle has
    # needs the mouth's top at 125 or lower: 110 clears it, 135 does not.
    third = [_edge(100, 150, 0, 150, EdgeClass.street_side)]
    assert _drive(plan(edges=_edges(extra=third))) is not None
    high = plan(
        court=shapely.box(10, 95, 90, 140), building=shapely.box(10, 50, 90, 90),
        edges=_edges(extra=third), envelope=shapely.box(10, 10, 95, 145),
    )
    drive = _drive(high)
    assert drive is None or 150.0 - drive.bounds[3] >= sd.CORNER_CLEAR_FT


# --- the city's driveway spacing ---------------------------------------------


def _at(answer, needs=()):
    return (((WEST,), answer, tuple(needs)),)


def test_the_spot_keeps_the_citys_distances(plan, monkeypatch) -> None:
    s = plan()
    monkeypatch.setattr(ds, "load_rules", lambda *a, **k: {s.rules.jurisdiction: object()})
    at = lambda got: _drive(dataclasses.replace(s, lot=dataclasses.replace(s.lot, driveway_spacing_at=got)))  # noqa: E731
    # Never measured on this lot: nothing proven.
    assert at(()) is None
    assert at(_at(ds.CLEAR)) is not None
    assert at(_at(ds.UNREAD)) is None
    assert at(_at(ds.BLOCKED)) is None
    # A corner at the front street's line (station 150 from the north end): a
    # 60 ft distance leaves the mouth above y = 60, 90 ft none at all.
    assert at(_at(ds.CLEAR, [(150.0, 60.0)])).bounds[1] >= 60.0
    assert at(_at(ds.CLEAR, [(150.0, 105.0)])) is None


def test_spot_clear_reads_the_mouths_own_frontage() -> None:
    each = (
        ((WEST,), ds.CLEAR, ((150.0, 50.0),)),
        ((SOUTH,), ds.BLOCKED, ()),
    )
    assert ds.spot_clear(each, (0.0, 80.0), 12.0)
    assert not ds.spot_clear(each, (0.0, 50.0), 12.0)
    assert not ds.spot_clear(each, (50.0, 0.0), 12.0)
    # Off every line read, or nothing read at all.
    assert not ds.spot_clear(each, (50.0, 50.0), 12.0)
    assert not ds.spot_clear((), (0.0, 80.0), 12.0)


# --- the end of the chain ------------------------------------------------------


def _flags(s):
    return {f.code for f in s.signed.flags}


def test_a_moved_court_is_proven_again_where_it_ends(plan) -> None:
    s = plan()
    assert sd.settled(s) is s
    moved = sd.settled(sd.marked(s))
    assert moved.drawing[sd.KEY] and moved.signed.colour is Colour.green
    # A later step stood it where no drive reaches: YELLOW, and no drive drawn.
    stale = {**s.drawing, "court": _box(shapely.box(2, 65, 90, 110)), sd.KEY: moved.drawing[sd.KEY]}
    lost = sd.settled(sd.marked(dataclasses.replace(s, drawing=stale)))
    assert sd.KEY not in lost.drawing
    assert COURT_END in _flags(lost)
    assert lost.signed.colour is Colour.yellow and lost.screening.triage is Triage.yellow


def test_the_drives_grade_is_read_along_it_not_across(plan) -> None:
    s = sd.settled(sd.marked(plan()))
    line, width = sd.centreline(s.drawing[sd.KEY])
    (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
    assert width == pytest.approx(sd._width(s), abs=0.1)
    assert x0 == pytest.approx(0.0, abs=0.1) and y0 == pytest.approx(y1, abs=0.1)
    assert abs(x1 - x0) == pytest.approx(sd.GRADE_RUN_FT, abs=0.1)
    assert sd.centreline([[0, 0], [1, 0]]) is None


# --- which plans are moved -------------------------------------------------------


def test_only_a_side_street_court_is_moved_by_its_drive(plan) -> None:
    s = plan()
    assert sd.moves(s)
    assert not sd.side_fed(plan(access="front"))
    inside = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, corner=False))
    assert not sd.side_fed(dataclasses.replace(s, lot=inside))


def test_the_red_search_is_open_to_these_plans_alone(plan) -> None:
    """The red search opened 0 of 303 other lots: it stays off for them."""
    assert pp.SEARCH_RED is False

    def red(s):
        cap = flag_plan.Bind("foundation_steps_cap", 8.0, 6.0, -2.0)
        v = dataclasses.replace(s.signed, triage=Triage.red, binds=(cap,), reasons=("foundation_steps_cap",))
        return dataclasses.replace(s, signed=v, screening=v)

    assert pp.red_on_doors(red(plan()))
    assert not pp.red_on_doors(red(plan(access="front")))
    assert not pp.red_on_doors(plan())
