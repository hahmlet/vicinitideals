"""A plan held on two or more readings of its spot at once, or on one its own
search left, stood where all of them clear together (FOLLOWUPS 325, 357,
:mod:`flats.ingest.all_holds`).

Covered: which answers are searched; that a spot is asked every hold at once;
that a lot whose holds each clear alone, but not both on one plan, stays
YELLOW; what an answer must be to win. The search over real lots is the 137
trial's (hand-off multi-hold-325).
"""

from __future__ import annotations

import contextlib
import dataclasses
from types import SimpleNamespace

import pytest
import shapely
import shapely.affinity

from flats.designs.model import Orientation
from flats.geom import driveway_spacing as ds
from flats.geom import lot_line_buffer, plan_clearances
from flats.geom.edges import EdgeClass
from flats.ingest import all_holds, court_spot, quadfit, wall_openings
from flats.ingest import drive_elsewhere as de
from flats.score import flags as flag_plan
from flats.tests.test_court_end import _edge
from flats.tests.test_drive_spot import FRONT, _box, corpus, policies  # noqa: F401
from flats.tests.test_drive_spot import _plan as drive_spot_plan

pytestmark = pytest.mark.unit

#: The whole front clear, an intersection at its west end needing 60 ft: a
#: lane at 78 ft along it stands, one at 10 ft does not.
AT = (((FRONT,), ds.CLEAR, ((0.0, 60.0),), None),)
OFF, ON = 10, 78
BEHIND = shapely.box(10, 65, 90, 110)
AHEAD = shapely.box(10, 1, 90, 15)
CODES = {"DRIVE": quadfit.DRIVE_SPOT, "COURT": court_spot.COURT_FLAG}


def _plan(corpus, policies, lane_x, court=BEHIND, through=False):  # noqa: F811
    s = drive_spot_plan(corpus, policies, lane_x=lane_x, at=AT)
    lot = dataclasses.replace(s.lot, observed={**s.lot.observed, "through_lot": through})
    return dataclasses.replace(s, lot=lot, screened_on=None, drawing={**s.drawing, "court": _box(court)})


def _held(s, *codes):
    """``s`` YELLOW on ``codes``."""
    flags = tuple(flag_plan.Flag(c, flag_plan.LOT, c) for c in codes)

    def ask(x):
        return dataclasses.replace(x, flags=(*x.flags, *flags))

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _by(**kw):
    how = dict(every=lambda s, lot: all_holds.spot_clear(s), end=lambda s, lot: True)
    return de.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks, **{**how, **kw})


def _replaced(first, run, lot=None):
    lot = lot or first.lot
    return de.replaced(
        lot, [first], by=_by(), run=run, fronts=lambda x: (), fronting=lambda w: contextlib.nullcontext(),
        search=all_holds.SEARCH,
    )[0]


@pytest.fixture
def sound(monkeypatch):
    """The way in's own measures are tested with the court's search; here only
    the front yard."""
    monkeypatch.setattr(court_spot, "sound", lambda first, s, lot: court_spot.clear_of_front_yard(s))


# --- which answers are searched ----------------------------------------------


def test_two_or_more_readings_of_the_spot_are_searched(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, OFF, AHEAD)
    both = _held(s, *CODES.values())
    assert all_holds.may_clear(both, both.lot, _by())
    assert not all_holds.may_clear(s, s.lot, _by())  # GREEN
    # One alone only where this search tries what its own does not.
    for code in ("SLOPE-GRADE", "MEASURE-FIRE-ROUTE", "MEASURE-WALL-OPENINGS"):
        one = _held(s, code)
        assert not all_holds.may_clear(one, one.lot, _by())
    for code in all_holds.ONE_HELD:
        one = _held(s, code)
        assert all_holds.may_clear(one, one.lot, _by())
        # Not beside a hold no spot answers.
        more = _held(one, "PARKING-STRIP-UNCONFIRMED")
        assert not all_holds.may_clear(more, more.lot, _by())
    # A third hold no spot answers.
    more = _held(both, "PARKING-STRIP-UNCONFIRMED")
    assert not all_holds.may_clear(more, more.lot, _by())
    # Its drive's spacing read clear nowhere: no spot's to answer.
    unread = dataclasses.replace(both.lot, driveway_spacing_at=(((FRONT,), ds.UNREAD, None, None),))
    assert not all_holds.may_clear(both, unread, _by())
    undrawn = dataclasses.replace(both, drawing={**both.drawing, "fits": False})
    assert not all_holds.may_clear(undrawn, undrawn.lot, _by())
    bind = flag_plan.Bind("FRONT_MAX", 1.0, 0.0, -1.0, source="x")
    bound = dataclasses.replace(both, screening=dataclasses.replace(both.screening, binds=(bind,)))
    assert not all_holds.may_clear(bound, bound.lot, _by())


def test_a_near_miss_of_the_front_maximum_is_the_spots_to_answer(corpus, policies) -> None:  # noqa: F811
    """1N2E18CB-04900: 21.1 ft off one street with a maximum of 20, and within
    it on both turned three degrees. A near miss of anything else is no
    spot's."""
    s = _plan(corpus, policies, OFF, BEHIND)

    def near(on, *checks):
        flags = [flag_plan.Flag("MEASURE-TOLERANCE", f"@|pod|{c}", "TOLERANCE") for c in checks]
        return dataclasses.replace(on, signed=dataclasses.replace(on.signed, flags=(*on.signed.flags, *flags)))

    front = near(s, "front_setback_max_ft")
    assert all_holds.may_clear(front, front.lot, _by())
    # The unsigned answer's own hold, the zone nobody has signed, is no other.
    nobody = flag_plan.Flag("RULE-UNSIGNED", "or/x|R5", "RULE_UNSIGNED")
    front = dataclasses.replace(front, screening=dataclasses.replace(front.screening, flags=(nobody,)))
    assert quadfit._front_max_asks_alone(front)
    for checks in (("coverage_pct",), ("front_setback_max_ft", "coverage_pct")):
        other = near(s, *checks)
        assert not all_holds.may_clear(other, other.lot, _by())
        assert not quadfit._front_max_asks_alone(other)


def test_a_site_fact_unread_beside_the_spots_hold_is_no_bar(corpus, policies) -> None:  # noqa: F811
    """1N2E21AA-00700: the doors' hold with a neighbour's zone unread beside
    it. The fact alone is no spot's to answer, nor one read true on a note
    that states no number."""
    s = _plan(corpus, policies, OFF, BEHIND)

    def fact(on, source):
        flag = flag_plan.Flag("FACT-ABUTS-NONRESIDENTIAL-ZONE", "x|y", "FACT_UNOBSERVED", source=source)
        return dataclasses.replace(on, signed=dataclasses.replace(on.signed, flags=(*on.signed.flags, flag)))

    doors = _held(s, "ENTRANCE-DRAWN")
    assert all_holds.may_clear(fact(doors, "unobserved"), doors.lot, _by())
    assert not all_holds.may_clear(fact(doors, "held"), doors.lot, _by())
    assert not all_holds.may_clear(fact(s, "unobserved"), s.lot, _by())


def test_a_lot_of_unread_streets_held_on_its_court_is_left_alone(corpus, policies) -> None:  # noqa: F811
    for through in (True, None):
        s = _held(_plan(corpus, policies, OFF, AHEAD, through=through), *CODES.values())
        assert all_holds.may_clear(s, s.lot, _by()) is (through is True)
        doors = _held(_plan(corpus, policies, OFF, through=through), quadfit.DRIVE_SPOT, "ENTRANCE-DRAWN")
        assert all_holds.may_clear(doors, doors.lot, _by())


@pytest.mark.parametrize("flag", sorted(all_holds.UNSEARCHED))
def test_a_hold_no_other_search_moves_a_plan_off_is_searched_alone(corpus, policies, flag) -> None:  # noqa: F811
    s = _held(_plan(corpus, policies, ON), flag)
    assert all_holds.may_clear(s, s.lot, _by())


def test_on_a_block_end_only_a_court_behind_the_building_from_every_street_clears(corpus, policies) -> None:  # noqa: F811
    """FOLLOWUPS 357, 1N1E36CD  -07600's shape: streets west, south and east,
    each a front. The building along an end street leaves its court facing the
    other end; along the street between, the court is behind it from all."""
    s = _plan(corpus, policies, ON, through=True)
    edges = dataclasses.replace(s.lot.edges, edges=(
        _edge(0, 0, 100, 0, EdgeClass.front),
        _edge(100, 0, 100, 150, EdgeClass.front),
        _edge(100, 150, 0, 150, EdgeClass.side),
        _edge(0, 150, 0, 0, EdgeClass.front),
    ))
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, edges=edges))

    def clear(building, court):
        return court_spot.clear_of_front_yard(dataclasses.replace(s, drawing={
            **s.drawing, "building": _box(building), "court": _box(court),
        }))

    assert not clear(shapely.box(10, 10, 35, 90), shapely.box(38, 20, 88, 60))
    assert clear(shapely.box(10, 10, 90, 35), shapely.box(30, 38, 66, 88))
    # Reaching past the building toward an end street: in that one's yard.
    assert not clear(shapely.box(10, 10, 90, 35), shapely.box(56, 38, 98, 88))


# --- what a spot is asked ----------------------------------------------------


def test_every_wall_facing_a_street_is_near_enough_to_it() -> None:
    """1S2E17BA-12400: turned 45 degrees, the short end's half stands within
    10 ft of the street and the 80 ft wall the doors are on does not."""
    lot = SimpleNamespace(edges=SimpleNamespace(edges=(
        _edge(-200, 0, 200, 0, EdgeClass.front), _edge(200, 0, 200, 300, EdgeClass.side),
    )))
    rules = {"setback_front_max_ft": 10, "setback_front_max_facade_pct": 50}

    def near(turn, rules=rules, lot=lot):
        box = shapely.affinity.rotate(shapely.box(0, 0, 80, 25), turn, origin=(0, 0))
        box = shapely.affinity.translate(box, 0, 0.4 - box.bounds[1])
        ring = [list(p) for p in box.exterior.coords]
        return all_holds.walls_near(SimpleNamespace(rules=rules, lot=lot, drawing={"building": ring}))

    assert near(0) and near(90)  # square to the street, either way round
    assert near(-10)  # its long wall is the one the screen reads
    assert not near(45) and not near(-30)
    assert near(-60)  # past 45 degrees the long wall faces no street
    assert near(45, rules={})  # no maximum
    assert not near(-30, rules={"setback_front_max_ft": 10})  # the whole wall owed

    # The same street in pieces, a wall running past one piece's end, and a
    # corner's chord: read as the one street they are.
    pieces = SimpleNamespace(edges=SimpleNamespace(edges=(
        _edge(-200, 0, 30, 0, EdgeClass.front), _edge(30, 0, 32, 0, EdgeClass.front),
        _edge(32, 0, 82, 0, EdgeClass.front), _edge(82, 0, 87, 3, EdgeClass.street_side),
        _edge(87, 3, 87, 200, EdgeClass.street_side),
    )))
    assert near(0, lot=pieces) and not near(-30, lot=pieces)
    # A street behind the building, nearer to it, is another street.
    through = SimpleNamespace(edges=SimpleNamespace(edges=(
        _edge(-200, 0, 200, 0, EdgeClass.front), _edge(-200, 62, 200, 62, EdgeClass.street_side),
    )))
    assert near(0, lot=through) and not near(-30, lot=through)


def test_a_building_turned_round_must_fit_outright_with_its_doors_to_a_street(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """1N2E21AD-13100: the turned plan stood on the tight fit's half foot, so
    neither its doors nor its front steps were ever asked, and it took a held
    plan's place (FOLLOWUPS 522)."""
    first = _plan(corpus, policies, ON)
    monkeypatch.setattr(court_spot, "sound", lambda first, s, lot: True)
    monkeypatch.setattr(all_holds, "walls_near", lambda s: True)
    monkeypatch.setattr(all_holds.fc, "stair_hits", lambda s: ())
    green = SimpleNamespace(colour=flag_plan.Colour.green, binds=(), reasons=(), flags=(), triage=None)
    way = Orientation.width_facing

    def turned(fits=True, doors_off=False):
        return SimpleNamespace(
            fit=SimpleNamespace(orientation=way, fits=fits), drawing={"fits": True}, signed=green, screening=green,
            facts=SimpleNamespace(entrance_drawn_turned=doors_off), foundation=None,
        )

    assert all_holds.turn_passes(turned(), first, way, first.lot)
    assert not all_holds.turn_passes(turned(fits=False), first, way, first.lot)
    assert not all_holds.turn_passes(turned(doors_off=True), first, way, first.lot)


def test_a_spot_is_asked_for_every_hold_at_once(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s = _plan(corpus, policies, OFF, AHEAD)
    good = _plan(corpus, policies, ON, BEHIND)
    drive_only, court_only = _plan(corpus, policies, ON, AHEAD), _plan(corpus, policies, OFF, BEHIND)
    asked = []

    def search(offers):
        def stood(at, lot, fitter, terrain, keep, *, take, **k):
            assert k["side_fed"] and k["across"] and k["verify_max"] == all_holds.VERIFY_MAX
            keep = de.keeping(keep, at, lot)
            for spot in offers:
                asked.append(keep(at, spot.drawing) and take(spot))
                if asked[-1]:
                    return spot
            return None

        return stood

    how = dict(rules=None, policy=None, relief=None, step_deg=5.0, roads=None)
    lot = de.asked(s.lot, _by())
    monkeypatch.setattr(de, "mirrored", lambda s, fitter, **k: None)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", search([drive_only, court_only, good]))
    got = all_holds.spot_checked(s, lot, object(), None, **how)
    assert asked == [False, False, True]
    assert got.drawing is good.drawing and got.door_moved is True
    # Each hold clears at one of the spots, no spot clears both: not moved.
    monkeypatch.setattr(wall_openings, "stood_elsewhere", search([drive_only, court_only]))
    assert all_holds.spot_checked(s, lot, object(), None, **how) is s
    # A spot the checks at the end hold, or whose doors' steps do not clear.
    monkeypatch.setattr(wall_openings, "stood_elsewhere", search([good]))
    ends = de.asked(s.lot, _by(end=lambda s, lot: False))
    assert all_holds.spot_checked(s, ends, object(), None, **how) is s
    steps = de.asked(s.lot, _by(doors=lambda s, terrain: lambda at: False))
    assert all_holds.spot_checked(s, steps, object(), object(), **how) is s
    # A plan clear where it stands, and any lot that does not ask, stay.
    asked.clear()
    assert all_holds.spot_checked(good, lot, object(), None, **how) is good
    assert all_holds.spot_checked(s, s.lot, object(), None, **how) is s
    drive = de.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks)
    assert all_holds.spot_checked(s, de.asked(s.lot, drive), object(), None, **how) is s
    # And the drive's own search leaves this one's lots to it.
    assert de.spot_checked(s, lot, object(), None, **how) is s
    assert not asked


def test_the_end_reading_passes_over_what_its_spot_still_holds(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, ON)
    assert all_holds.end_clear(s)
    assert not all_holds.end_clear(_held(s, "SLOPE-GRADE"))
    # What no spot decides is the whole screen's to answer.
    assert all_holds.end_clear(_held(s, "PARKING-STRIP-UNCONFIRMED"))


# --- what wins ----------------------------------------------------------------


def test_each_hold_alone_cleared_but_not_both_stays_yellow(corpus, policies, sound) -> None:  # noqa: F811
    first = _held(_plan(corpus, policies, OFF, AHEAD), *CODES.values())
    # Its court clear, its drive still off the stretch: GREEN by colour or
    # not, the drive does not stand.
    drive_off = _plan(corpus, policies, OFF, BEHIND)
    # Its drive standing, its court still in the front yard.
    court_ahead = _plan(corpus, policies, ON, AHEAD)
    for half, code in ((drive_off, "DRIVE"), (court_ahead, "COURT")):
        assert _replaced(first, lambda here, design: half) is first
        assert _replaced(first, lambda here, design: _held(half, CODES[code])) is first
    # Offered in turn, the two never add up to one plan.
    offers = iter([drive_off, court_ahead])
    assert _replaced(first, lambda here, design: next(offers, None)) is first
    assert first.signed.colour is flag_plan.Colour.yellow


def test_one_plan_clear_of_both_wins(corpus, policies, sound) -> None:  # noqa: F811
    first = _held(_plan(corpus, policies, OFF, AHEAD), *CODES.values())
    good = _plan(corpus, policies, ON, BEHIND)
    got = _replaced(first, lambda here, design: dataclasses.replace(good, lot=here, screened_on=here))
    assert got.signed.colour is flag_plan.Colour.green and got.drawing == good.drawing
    facts = got.foundation[all_holds.KEY]
    assert facts["way"] == "stood elsewhere" and set(CODES.values()) <= set(facts["first_held"])
    assert got.lot.drive_try is None and got.screened_on.drive_try is None


def test_a_plan_left_on_any_other_hold_does_not_win(corpus, policies, sound) -> None:  # noqa: F811
    first = _held(_plan(corpus, policies, OFF, AHEAD), *CODES.values())
    good = _plan(corpus, policies, ON, BEHIND)
    assert _replaced(first, lambda here, design: _held(good, "SLOPE-GRADE")) is first
    assert _replaced(first, lambda here, design: _held(good, "PARKING-STRIP-UNCONFIRMED")) is first
    assert _replaced(first, lambda here, design: None) is first


def test_the_search_is_bounded_by_work(corpus, policies, monkeypatch) -> None:  # noqa: F811
    asked = []
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **k: asked.append((k["swept_max"], k["verify_max"])))
    s = _plan(corpus, policies, OFF, AHEAD)
    lot = dataclasses.replace(s.lot, drive_try=_by(end=lambda *a: False, every=lambda *a: False))
    kw = dict(rules=None, policy=None, relief=None, step_deg=1.0, roads=None)
    fitter = SimpleNamespace(turned=object)
    assert all_holds.spot_checked(s, lot, fitter, None, **kw) is s
    assert set(asked) == {(all_holds.SWEPT_MAX, all_holds.VERIFY_MAX)} and len(asked) == 2
    lot.searches.sought = all_holds.SWEPT_MAX
    assert all_holds.spot_checked(s, lot, fitter, None, **kw) is s and len(asked) == 2


def test_a_lot_past_its_share_is_left_as_it_was(corpus, policies, sound) -> None:  # noqa: F811
    first = _held(_plan(corpus, policies, OFF, AHEAD), *CODES.values())
    good = _plan(corpus, policies, ON, BEHIND)
    ran = []

    def run(here, design):
        ran.append(design)
        here.searches.sought = all_holds.SWEPT_MAX
        return None

    assert len(all_holds.ways(first, ())) > 1
    assert _replaced(first, run) is first and len(ran) == 1
    # Spent before it starts: no whole screen is run at all.
    assert _replaced(first, lambda here, design: good) is first
    first.lot.searches.sought = 0
    assert _replaced(first, lambda here, design: dataclasses.replace(good, lot=here, screened_on=here)) is not first


def test_the_way_in_must_be_sound(corpus, policies, monkeypatch) -> None:  # noqa: F811
    first = _held(_plan(corpus, policies, OFF, AHEAD), *CODES.values())
    good = _plan(corpus, policies, ON, BEHIND)
    monkeypatch.setattr(court_spot, "sound", lambda first, s, lot: False)
    assert _replaced(first, lambda here, design: good) is first


def test_the_building_turned_round_is_tried_second(corpus, policies, monkeypatch) -> None:  # noqa: F811
    from flats.ingest import turned

    s = _held(_plan(corpus, policies, OFF, AHEAD), *CODES.values())
    monkeypatch.setattr(turned, "other_way", lambda s: Orientation.depth_facing)
    tried = all_holds.ways(s, (90.0, 0.0))
    assert [w[2] for w in tried[:2]] == [None, Orientation.depth_facing]
    assert len(tried) <= all_holds.WAYS_MAX
    monkeypatch.setattr(turned, "other_way", lambda s: None)
    assert all_holds.ways(s, ()) == de._ways(s, ())


def test_a_court_whose_end_misses_its_street_is_searched_every_way() -> None:
    """Its own search keeps only a court off the same side street
    (FOLLOWUPS 363: 1S2E12BA  -04500 stands clear elsewhere on the lot)."""
    assert "ACCESS-COURT-END" in all_holds.UNSEARCHED <= all_holds.SPOT_FLAGS


def test_a_plan_on_somebody_elses_drive_is_stood_off_it_where_the_drive_was_measured(corpus, policies) -> None:  # noqa: F811
    """1S2E03CD  -01900, 2026-12-23: held on the strip its plan was drawn on,
    and no search asked for a spot clear of it."""
    from flats.geom import others_way

    s = _held(_plan(corpus, policies, ON, BEHIND), others_way.HOLD)
    strip = shapely.Polygon(s.drawing["court"]).buffer(-1.0)
    on = others_way.Reading(taken=("x",), off=strip, no_drive=strip)
    off = others_way.Reading(taken=("x",), off=shapely.affinity.translate(strip, 5000.0), no_drive=None)

    def here(reading):
        lot = dataclasses.replace(s.lot, others_way=reading)
        return dataclasses.replace(s, lot=lot, screened_on=lot), lot

    held, lot = here(on)
    assert all_holds.may_clear(held, lot, _by()) and not all_holds.spot_clear(held)
    clear, _lot = here(off)
    assert all_holds.spot_clear(clear) == all_holds.spot_clear(here(others_way.NONE)[0]) is True
    # A way nobody measured: no spot is known to clear it.
    unmeasured, lot = here(others_way.Reading(hold=("the private road: not measured",)))
    assert not all_holds.may_clear(unmeasured, lot, _by())
