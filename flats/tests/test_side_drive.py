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
import random

import numpy as np
import pytest

shapely = pytest.importorskip("shapely")
pytest.importorskip("shapely.affinity")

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


def _curved(deep: float, x: float = 0.0) -> shapely.Polygon:
    """The lot with its side street edge, x = 0, bowed ``deep`` ft into it."""
    arc = [(x + deep * (1 - ((y - 75.0) / 75.0) ** 2), y) for y in range(150, -1, -10)]
    return shapely.Polygon([(100, 0), (100, 150), *arc])


@pytest.mark.parametrize("deep", [0.8, 1.4])
def test_a_drive_out_over_a_curved_street_edge_is_proven(plan, deep) -> None:
    """FOLLOWUPS 584, 1N2E23DC  -11600 and 20 more: the street line is drawn
    straight and the lot's own edge bows in short of it, so the last foot of
    every drive read as off the lot."""
    drive = _drive(plan(lot=_curved(deep)))
    assert drive is not None and drive.bounds[0] == 0.0
    # The ground it is given is the street's, between the two lines alone.
    site = sd.Site(plan(lot=_curved(deep)))
    given = site.ground.difference(_curved(deep))
    assert given.area > 50.0 and given.bounds[0] >= -0.02 and given.bounds[2] <= deep + 0.02
    assert sd.Site(plan()).ground.equals(LOT)


def test_a_bow_gives_a_drive_none_of_a_neighbours_ground(plan) -> None:
    """The bow is the crossed street line's alone: another line bowing in as
    much is a neighbour's, and more than a traced line can stray is not a bow."""
    assert _drive(plan(lot=_curved(2.5))) is None
    # The rear line bows in 1.4 ft; nothing past it is the drive's.
    rear = shapely.Polygon([(0, 0), (100, 0), (100, 150), (50, 148.6), (0, 150)])
    assert sd.Site(plan(lot=rear)).ground.equals(rear)
    # Nor past the front line, which the code does not let this drive cross.
    front = shapely.Polygon([(0, 0), (50, 1.4), (100, 0), (100, 150), (0, 150)])
    assert sd.Site(plan(lot=front)).ground.equals(front)
    assert not sd.Site(plan(lot=front, access="any")).named <= {WEST}
    # A neighbour's strip between the court and the street still stops it.
    assert _drive(plan(lot=_curved(1.4).difference(shapely.box(3, 60, 5, 120)))) is None


def test_overlay_ground_in_the_way_proves_nothing(plan) -> None:
    strip = shapely.box(3, 0, 7, 150)
    assert _drive(plan(carve=strip)) is None


def test_steep_ground_is_gone_round_where_it_can_be_and_crossed_where_not(plan) -> None:
    """Its climb judges the one that crosses it (Steph 2026-12-24)."""
    free = _drive(plan())
    x0, y0, x1, y1 = free.bounds
    beside = shapely.box(3, y0, 7, y0 + 1)
    assert _drive(plan(steep=beside)).intersection(beside).area <= sd.GRAZE_SQFT
    assert _drive(plan(steep=shapely.box(3, 0, 7, 150))).equals(free)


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


def test_a_turned_plan_on_a_tight_fit_is_asked_its_drive_too(plan) -> None:
    """The half foot of a tight fit skipped the question (FOLLOWUPS 530)."""
    from flats.fit.rectangle import only_orientation

    s = plan()
    stale = {**s.drawing, "court": _box(shapely.box(2, 65, 90, 110)), "fits": True}
    tight = dataclasses.replace(s, fit=dataclasses.replace(s.fit, fits=False), drawing=stale)
    with only_orientation(s.fit.orientation):
        lost = sd.settled(tight)
    assert COURT_END in _flags(lost) and lost.signed.colour is Colour.yellow


def test_a_drive_proven_on_a_tight_fit_is_no_hold(plan) -> None:
    """``proved`` refuses any drawing marked tight, as a spot to move a plan to,
    so every plan kept on one read YELLOW, its drive proven or not
    (1N2E19CA  -14800; FOLLOWUPS 526)."""
    from flats.fit.rectangle import only_orientation

    s = plan()
    tight = dataclasses.replace(s, fit=dataclasses.replace(s.fit, fits=False), drawing={**s.drawing, "tight": True})
    with only_orientation(s.fit.orientation):
        kept = sd.settled(tight)
    assert COURT_END not in _flags(kept) and kept.signed.colour is s.signed.colour
    assert kept.drawing["tight"] and kept.drawing[sd.KEY] == sd.settled(sd.marked(s)).drawing[sd.KEY]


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


# --- the search made quicker (FOLLOWUPS 289) ------------------------------


def _every_drive(s, drawn):
    """:func:`flats.ingest.side_drive.proved` as it was written until
    2026-12-22: each way out drawn and asked about as it is found."""
    building, court = (shapely.Polygon(drawn[k]) for k in ("building", "court"))
    named, streets = set(sd.named_lines(s)), sd._streets(s)
    if any(court.distance(sd._lines(x)) + sd.TOL_FT < sd.street_yard_ft(s, x, streets) for x in streets):
        return None
    width, land = sd._width(s), s.lot.lot_geom.buffer(sd.TOL_FT)
    turn, c, b = sd._frame(court, building)
    cb, bb = c.bounds, b.bounds
    up = cb[1] + cb[3] >= bb[1] + bb[3]
    near = cb[1] if up else cb[3]
    frame = sd._turned(turn, streets, s.lot.lot_geom)
    best = None
    for t0, t1 in sd._aisles(s, cb[3] - cb[1]):
        lo, hi = sorted((near + t0, near + t1) if up else (near - t0, near - t1))
        if hi - lo + 1e-6 < width:
            continue
        for start in [lo + i * sd.STEP_FT for i in range(int((hi - lo - width) / sd.STEP_FT) + 1)] + [hi - width]:
            for end, way in ((cb[2], 1.0), (cb[0], -1.0)):
                got = sd._run(end, way, start, width, named, frame)
                if got is None:
                    continue
                drive, mouth = (
                    shapely.affinity.rotate(g, -turn, origin=(0.0, 0.0))
                    for g in (
                        shapely.Polygon([(end, start), *got.mouth, (end, start + width)]),
                        shapely.LineString(got.mouth),
                    )
                )
                if drive.is_empty or not drive.is_valid or drive.area < 1.0:
                    continue
                if best is not None and got.length >= best[0]:
                    continue
                barred = [building, *(g for g in (s.lot.carve, s.lot.steep) if g is not None)]
                if not land.covers(drive) or any(drive.intersection(g).area > sd.GRAZE_SQFT for g in barred):
                    continue
                if any(mouth.distance(sd._lines(x)) < sd.CORNER_CLEAR_FT for x in streets if x is not got.street):
                    continue
                mid = mouth.interpolate(0.5, normalized=True)
                if not ds.spot_clear(s.lot.driveway_spacing_at, (mid.x, mid.y), mouth.length):
                    continue
                best = (got.length, drive)
    if best is None or best[1].distance(shapely.union_all([sd._lines(x) for x in streets])) > sd.LINE_FT:
        return None
    return {**drawn, sd.KEY: [[round(x, 1), round(y, 1)] for x, y in best[1].exterior.coords]}


def test_the_drive_proven_is_the_one_drawing_every_way_out_finds(plan) -> None:
    """On courts stood askew and ground barred here and there: the same
    corners, or none, and the same from one search's shared :class:`Site`."""
    rng = random.Random(289)
    proven = lost = moved = 0
    for _ in range(12):
        x, y = rng.uniform(1, 9), rng.uniform(40, 120)
        s = plan(
            access=rng.choice(["side", "any"]),
            carve=shapely.box(x, y, x + 1.5, y + rng.uniform(2, 40)) if rng.random() < 0.6 else None,
            steep=shapely.box(0, 95, 9, 97) if rng.random() < 0.3 else None,
        )
        site = sd.Site(s)
        for _ in range(12):
            turn, over = rng.choice([0.0, rng.uniform(-6, 6)]), rng.uniform(-4, 6)
            drawn = {
                "fits": True,
                **{
                    k: [[round(a, 1), round(b, 1)] for a, b in shapely.affinity.translate(
                        shapely.affinity.rotate(g, turn, origin=(50, 60)), over, over / 2).exterior.coords]
                    for k, g in (("building", BUILDING), ("court", COURT))
                },
            }
            # Off the steep ground, else over it.
            over = dataclasses.replace(s, lot=dataclasses.replace(s.lot, steep=None))
            want = _every_drive(s, drawn) or _every_drive(over, drawn)
            assert sd.proved(s, drawn) == want
            turned = dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=turn))
            assert sd.with_way_in(drawn, turned, (), site) == want
            proven, lost = proven + (want is not None), lost + (want is None)
            moved += want is not None and s.lot.carve is not None
    assert proven > 20 and lost > 20 and moved > 5


def test_many_mouths_are_read_as_each_alone_is() -> None:
    """:func:`flats.geom.driveway_spacing.spots_clear`: on each frontage, off
    them all, at the corner two share, by a hair of the distance asked."""
    each = (
        ((WEST,), ds.CLEAR, ((20.0, 30.0), (150.0, 40.0))),
        ((SOUTH,), ds.CLEAR, None),
        (((100.0, 0.0, 100.0, 60.0), (100.0, 60.0, 104.0, 150.0)), ds.CLEAR, ((0.0, 50.0),)),
        (((0.0, 150.0, 104.0, 150.0),), "blocked", ()),
        ((), ds.CLEAR, ()),
    )

    def alone(x, y, width):
        """As it was written until 2026-12-22."""
        best = None
        for got in each:
            if not got[0]:
                continue
            path = shapely.LineString([got[0][0][:2], *(line[2:] for line in got[0])])
            off = path.distance(shapely.Point(x, y))
            if best is None or off < best[0]:
                best = (off, got, path)
        if best[0] > ds.SPOT_LINE_FT or best[1][1] != ds.CLEAR or best[1][2] is None:
            return False
        here = best[2].project(shapely.Point(x, y))
        return all(abs(here - at) - width / 2.0 >= feet - 1e-6 for at, feet in best[1][2])

    rng = random.Random(7)
    spots = [(0.0, 0.0, 12.0), (0.0, 94.0, 12.0), (0.0, 93.999, 12.0), (100.0, 0.0, 12.0), (50.0, 50.0, 12.0)]
    spots += [(rng.choice([0.0, 1.9, 2.1, 100.0, 101.0]), rng.uniform(-5, 155), rng.uniform(8, 24)) for _ in range(400)]
    want = [alone(*spot) for spot in spots]
    assert 40 < sum(want) < 360
    got = ds.spots_clear(each, shapely.points([s[:2] for s in spots]), np.array([s[2] for s in spots]))
    assert got.tolist() == want
    assert [ds.spot_clear(each, s[:2], s[2]) for s in spots] == want
