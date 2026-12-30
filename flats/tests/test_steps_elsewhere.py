"""A plan RED on its front steps alone, stood where the steps clear
(FOLLOWUPS 338, :mod:`flats.ingest.steps_elsewhere`).

Covered: which answers are searched; that a lot with no ground flat enough
stops before any screen, and ground not measured stops nothing; what a spot
is asked; that GREEN takes a plan passing everything and YELLOW one failing
nothing; that the RED stands otherwise. The search over real lots is the 137
trial's (hand-off cap-stair-338).
"""

from __future__ import annotations

import contextlib
import dataclasses

import numpy as np
import pytest
import shapely

from flats.designs.model import StairRoom
from flats.foundation import cap as caps
from flats.ingest import court_spot, quadfit, turned, wall_openings
from flats.ingest import drive_elsewhere as de
from flats.ingest import foundation_cap as fc
from flats.ingest import steps_elsewhere as se
from flats.score import flags as flag_plan
from flats.tests.test_all_holds import AHEAD, AT, BEHIND, _held
from flats.tests.test_drive_spot import _box, corpus, policies  # noqa: F401
from flats.tests.test_drive_spot import _plan as drive_spot_plan

pytestmark = pytest.mark.unit

RED = flag_plan.Colour.red
YELLOW = flag_plan.Colour.yellow
GREEN = flag_plan.Colour.green


class _Ground:
    """An elevation model: ``z(x, y)`` everywhere, from ``source``."""

    def __init__(self, z, source="dem_1m") -> None:
        self.z, self.source = z, source

    def z_reader(self, ring, *, coarse: bool = False):
        def read(pts):
            at = np.asarray(pts, dtype=float).reshape(-1, 2)
            return self.z(at[:, 0], at[:, 1])

        return (read if self.source else None), self.source, 1.0


FLAT = _Ground(lambda x, y: 0.0 * x)
STEEP = _Ground(lambda x, y: 0.4 * x + 0.4 * y)
#: Level to 60 ft north, then a bank.
BANK = _Ground(lambda x, y: np.maximum(0.0, y - 60.0))
LOT = shapely.box(0, 0, 100, 150)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(fc, "dem_of", lambda terrain: terrain)


def _plan(corpus, policies, lane_x=78, court=BEHIND):  # noqa: F811
    s = drive_spot_plan(corpus, policies, lane_x=lane_x, at=AT)
    lot = dataclasses.replace(s.lot, observed={**s.lot.observed, "through_lot": False})
    return dataclasses.replace(s, lot=lot, screened_on=None, drawing={**s.drawing, "court": _box(court)})


def _red(s, *checks):
    """``s`` RED on ``checks``."""
    from flats.score.screen import Triage

    binds = tuple(flag_plan.Bind(c, 55.0, 51.5, 3.5, source="x") for c in checks)
    return dataclasses.replace(s, **{
        name: dataclasses.replace(getattr(s, name), triage=Triage.red, binds=binds) for name in ("screening", "signed")
    })


def _steps(ground=FLAT, doors=None, clears=True, end=lambda s, lot: s):
    return se.Steps(
        doors=lambda s, terrain: doors or (lambda at: {"state": caps.FITS}), clears=lambda s, lot: clears,
        end=end, ground=se.Ground(ground, LOT),
    )


def _by(**kw):
    return de.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks, **kw)


def _opened(first, run, *, ground=FLAT, lot=None):
    return se.opened(
        lot or first.lot, [first], by=_by(), steps=lambda: _steps(ground), run=run, fronts=lambda x: (),
        fronting=lambda w: contextlib.nullcontext(),
    )[0]


@pytest.fixture
def sound(monkeypatch):
    """The way in's own measures are tested with the court's and the turned
    building's searches."""
    monkeypatch.setattr(court_spot, "sound", lambda first, s, lot: court_spot.clear_of_front_yard(s))
    monkeypatch.setattr(turned, "approach_held", lambda s, lot: s)


# --- which answers are searched ----------------------------------------------


def test_only_a_red_on_its_steps_alone_is_searched(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies)
    assert se.held_alone(_red(s, fc.CHECK)) and se.held_alone(_red(s, fc.STAIR_CHECK, fc.CHECK))
    assert not se.held_alone(s)
    assert not se.held_alone(_held(s, "SLOPE-GRADE"))
    assert not se.held_alone(_red(s, fc.CHECK, "fit_ft"))
    assert not se.held_alone(_red(s))  # RED, and nothing says on what
    one = _red(s, fc.CHECK)
    assert not se.held_alone(dataclasses.replace(one, screening=_red(s, "fit_ft").screening))
    assert not se.held_alone(dataclasses.replace(one, drawing={**one.drawing, "fits": False}))
    # What else it holds is no bar: it can still turn YELLOW.
    more = _held(one, "PARKING-STRIP-UNCONFIRMED")
    assert se.held_alone(more) and not se.could_be_green(more) and se.could_be_green(one)


# --- the ground, first --------------------------------------------------------


def test_the_lot_with_no_ground_flat_enough_is_never_screened(corpus, policies) -> None:  # noqa: F811
    first = _red(_plan(corpus, policies), fc.CHECK)

    def boom(here, design):
        raise AssertionError("screened")

    assert _opened(first, boom, ground=STEEP) is first
    # Any lot already asked: no search inside the search.
    assert _opened(first, boom, lot=de.asked(first.lot, _by())) is first
    green = _plan(corpus, policies)
    assert _opened(green, boom) is green


def test_ground_is_read_everywhere_on_the_lot() -> None:
    assert se.Ground(FLAT, LOT).holds() and se.Ground(BANK, LOT).holds()
    assert not se.Ground(STEEP, LOT).holds()
    # The level end is too small for the building any way round.
    level = _Ground(lambda x, y: np.maximum(0.0, y - 12.0))
    assert not se.Ground(level, LOT).holds()
    # No room for the building at all.
    assert not se.Ground(FLAT, shapely.box(0, 0, 40, 40)).holds()


def test_ground_not_measured_at_a_metre_stops_nothing() -> None:
    steep = shapely.box(0, 0, 80, 25)
    for source in ("dem_10m", None):
        ground = se.Ground(_Ground(STEEP.z, source), LOT)
        assert ground.holds() and ground.clears(_box(steep))
    holes = se.Ground(_Ground(lambda x, y: np.where(x > 50, np.nan, 0.4 * x)), LOT)
    assert holes.holds()
    assert se.Ground(None, LOT).holds()


def test_a_spot_is_read_on_its_own_ground() -> None:
    bank = se.Ground(BANK, LOT)
    assert bank.clears(_box(shapely.box(10, 20, 90, 45)))
    assert not bank.clears(_box(shapely.box(10, 60, 90, 85)))
    # The bank's foot under the back wall: 3 ft up, the doors within the cap.
    assert bank.clears(_box(shapely.box(10, 38, 90, 63)))
    # The flatter it is at the doors, the fewer the risers.
    flat, near = _box(shapely.box(10, 20, 90, 45)), _box(shapely.box(10, 38, 90, 63))
    assert 0 <= bank.risers(flat) < bank.risers(near)
    assert se.Ground(_Ground(BANK.z, "dem_10m"), LOT).risers(near) == 0


# --- what a spot is asked -------------------------------------------------------


HOW = dict(rules=None, policy=None, relief=None, step_deg=5.0, roads=None)


def _search(offers, asked):
    """The fit lists ``offers``; each asked for by name is put to ``keep`` and ``take``."""
    def stood(at, lot, fitter, terrain, keep, *, take=None, given=None, across=False, **k):
        assert k["verify_max"] == se.VERIFY_MAX and k["side_fed"]
        keep = de.keeping(keep, at, lot)
        if given is None:
            assert across and lot.drive_try is None
            assert not any(keep(at, spot.drawing) for spot in offers)
            return None
        for _, drawn in given:
            spot = next(o for o in offers if o.drawing is drawn)
            asked.append(keep(at, drawn) and take(spot))
            if asked[-1]:
                return spot
        return None

    return stood


def test_the_spot_that_clears_everything_comes_before_one_that_only_clears_the_steps(
    corpus, policies, monkeypatch,  # noqa: F811
) -> None:
    s = _plan(corpus, policies, court=AHEAD)
    drive_off, good = _plan(corpus, policies, lane_x=10), _plan(corpus, policies)
    fails = repr(s.drawing["court"])

    def doors(at):
        return {"state": caps.RED if repr(at.drawing["court"]) == fails else caps.FITS}

    monkeypatch.setattr(de, "mirrored", lambda s, fitter: None)
    asked: list[bool] = []
    monkeypatch.setattr(wall_openings, "stood_elsewhere", _search([s, drive_off, good], asked))
    lot = de.asked(s.lot, _by(steps=_steps(doors=doors)))
    got = se.spot_checked(s, lot, object(), object(), **HOW)
    assert got.drawing is good.drawing and got.door_moved is True and asked == [False, False, True]
    # The same plan met again in the same screen: there first.
    asked.clear()
    assert se.spot_checked(s, lot, object(), object(), **HOW).drawing is good.drawing and asked == [True]
    # None whose drive stands: the one whose steps clear, for a look.
    lot = de.asked(s.lot, _by(steps=_steps(doors=doors)))
    monkeypatch.setattr(wall_openings, "stood_elsewhere", _search([s, drive_off], asked))
    assert se.spot_checked(s, lot, object(), object(), **HOW).drawing is drive_off.drawing
    # One near the cap is kept only where none is clear; one over it never is.
    near = de.asked(s.lot, _by(steps=_steps(doors=lambda at: {"state": caps.NEAR})))
    monkeypatch.setattr(wall_openings, "stood_elsewhere", _search([good], asked))
    red = de.asked(s.lot, _by(steps=_steps(doors=lambda at: {"state": caps.RED})))
    assert se.spot_checked(s, red, object(), object(), **HOW) is s
    unread = de.asked(s.lot, _by(steps=_steps(doors=lambda at: None)))
    assert se.spot_checked(s, unread, object(), object(), **HOW) is s
    assert se.spot_checked(s, near, object(), object(), **HOW) is s  # near the cap where it stands too


def test_a_spot_on_ground_too_steep_is_not_read(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s, good = _plan(corpus, policies, court=AHEAD), _plan(corpus, policies)
    monkeypatch.setattr(de, "mirrored", lambda s, fitter: None)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", _search([good], []))

    def boom(at):
        raise AssertionError("read")

    steps = _steps(ground=STEEP, doors=boom)
    lot = de.asked(s.lot, _by(steps=steps))
    assert se.spot_checked(s, lot, object(), object(), **HOW) is s
    # And the same plan is looked for only so often.
    assert len(steps.missed) == 1
    assert se.spot_checked(s, lot, object(), object(), **HOW) is s and len(steps.missed) == se.MISSES_MAX == 2
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **k: pytest.fail("searched"))
    assert se.spot_checked(s, lot, object(), object(), **HOW) is s


def test_a_lot_that_has_had_its_share_is_searched_no_more(corpus, policies, monkeypatch) -> None:  # noqa: F811
    first = _red(_plan(corpus, policies), se.fc.CHECK)
    monkeypatch.setattr(se.all_holds, "spent", lambda lot: True)
    assert _opened(first, lambda here, design: pytest.fail("screened")) is first
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **k: pytest.fail("searched"))
    lot = de.asked(first.lot, _by(steps=_steps()))
    s = _plan(corpus, policies, court=AHEAD)
    assert se.spot_checked(s, lot, object(), object(), **HOW) is s


def test_a_plan_clear_where_it_stands_and_a_lot_not_asked_stay(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s = _plan(corpus, policies)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **k: pytest.fail("searched"))
    assert se.spot_checked(s, de.asked(s.lot, _by(steps=_steps())), object(), object(), **HOW) is s
    assert se.spot_checked(s, s.lot, object(), object(), **HOW) is s
    assert se.spot_checked(s, de.asked(s.lot, _by()), object(), object(), **HOW) is s


# --- what wins ----------------------------------------------------------------


def test_a_plan_passing_everything_elsewhere_reads_green(corpus, policies, sound) -> None:  # noqa: F811
    first = _red(_plan(corpus, policies, lane_x=10, court=AHEAD), fc.CHECK)
    good = _plan(corpus, policies)
    ran = []

    def run(here, design):
        ran.append(here.drive_try.steps)
        return dataclasses.replace(good, lot=here, screened_on=here)

    got = _opened(first, run)
    assert got.signed.colour is GREEN and got.drawing == good.drawing
    facts = got.foundation[se.KEY]
    assert facts["colour"] == "green" and facts["way"] == "stood elsewhere"
    assert got.lot.drive_try is None and got.screened_on.drive_try is None
    assert len(ran) == 1 and ran[0] is not None


def test_a_plan_failing_nothing_elsewhere_reads_yellow(corpus, policies, sound) -> None:  # noqa: F811
    first = _red(_plan(corpus, policies, lane_x=10, court=AHEAD), fc.CHECK)
    look = _held(_plan(corpus, policies), "SLOPE-GRADE")
    got = _opened(first, lambda here, design: look)
    assert got.signed.colour is YELLOW and got.foundation[se.KEY]["colour"] == "yellow"


def test_a_green_way_is_looked_for_past_a_yellow_one(corpus, policies, sound, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(se.all_holds, "ways", lambda s, fronts: [("one", "", None), ("two", "", None)])
    good = _plan(corpus, policies)
    look = _held(good, "SLOPE-GRADE")
    first = _red(_plan(corpus, policies, lane_x=10, court=AHEAD), fc.CHECK)
    offers = iter([look, good])
    got = _opened(first, lambda here, design: next(offers))
    assert got.signed.colour is GREEN and got.foundation[se.KEY]["way"] == "two"
    # Only so far, with a YELLOW in hand.
    monkeypatch.setattr(se.all_holds, "ways", lambda s, fronts: [(n, "", None) for n in ("one", "two", "three")])
    offers = iter([look, look, good])
    got = _opened(first, lambda here, design: next(offers))
    assert got.signed.colour is YELLOW and got.foundation[se.KEY]["way"] == "one"
    # Not where the first holds what no spot of it answers.
    offers = iter([look])
    got = _opened(_held(first, "PARKING-STRIP-UNCONFIRMED"), lambda here, design: next(offers))
    assert got.signed.colour is YELLOW and got.foundation[se.KEY]["way"] == "one"


def test_the_red_stands_where_no_other_plan_does(corpus, policies, sound, monkeypatch) -> None:  # noqa: F811
    first = _red(_plan(corpus, policies, lane_x=10, court=AHEAD), fc.CHECK)
    good = _plan(corpus, policies)
    assert _opened(first, lambda here, design: None) is first
    assert _opened(first, lambda here, design: _red(good, fc.CHECK)) is first
    # The same spot, whatever it reads.
    assert _opened(first, lambda here, design: dataclasses.replace(good, drawing=first.drawing)) is first
    # Steps with no room, whatever the colour.
    no_room = dataclasses.replace(_held(good, "SLOPE-GRADE"), foundation={"stair_room": {"hits": [{"door": "x"}]}})
    assert _opened(first, lambda here, design: no_room) is first
    # GREEN by colour, its drive standing nowhere: neither GREEN nor a look.
    drive_off = _plan(corpus, policies, lane_x=10)
    assert drive_off.signed.colour is GREEN
    assert _opened(first, lambda here, design: drive_off) is first
    # Its lane reaching no street.
    monkeypatch.setattr(turned, "approach_held", lambda s, lot: None)
    assert _opened(first, lambda here, design: _held(good, "SLOPE-GRADE")) is first


# --- room for the steps at the flatter spot -------------------------------------


def _no_room(**need):
    return {"state": caps.FITS, "stair_room": {"hits": [{"door": "front door 1", "hits": fc.LANE}], "need": need}}


def test_a_flatter_spot_lacking_only_room_is_looked_for_with_that_room_kept(
    corpus, policies, sound,  # noqa: F811
) -> None:
    """A plan over the cap was never given room for its steps, so each flatter
    spot listed for it had them on the lane (1S1E19CA  -09100)."""
    first = _red(_plan(corpus, policies, lane_x=10, court=AHEAD), fc.CHECK)
    good = _plan(corpus, policies)
    kept = []

    def run(here, design):
        kept.append(design.stairs)
        if design.stairs is not None:
            return good
        for flank in (6.0, 4.5):
            here.drive_try.steps.wanted.append(se._room_wanted(first, _no_room(flank_ft=flank)))
        return _red(good, fc.CHECK)

    got = _opened(first, run)
    assert got.signed.colour is GREEN and kept[0] is None
    assert [r.flank_ft for r in kept[1:]] == [4.5]  # the least of them, once
    # Nothing asked for room: the way is not screened again.
    ran = []
    assert _opened(first, lambda here, design: ran.append(1) or _red(good, fc.CHECK)) is first
    assert len(ran) == len(se.all_holds.ways(first, ()))


def test_only_a_spot_within_the_cap_asks_for_room(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies)
    assert se._room_wanted(s, _no_room(flank_ft=5.0)).flank_ft == 5.0
    assert se._room_wanted(s, {**_no_room(flank_ft=5.0), "state": caps.RED}) is None
    assert se._room_wanted(s, {"state": caps.FITS}) is None and se._room_wanted(s, None) is None
    assert se.room_for([]) is None


def test_a_spot_read_hands_its_wanted_room_to_the_way(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s, spot = _plan(corpus, policies, court=AHEAD), _plan(corpus, policies)
    monkeypatch.setattr(de, "mirrored", lambda s, fitter: None)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", _search([spot], []))
    steps = _steps(doors=lambda at: _no_room(flank_ft=4.0))
    assert se.spot_checked(s, de.asked(s.lot, _by(steps=steps)), object(), object(), **HOW) is s
    assert {r.flank_ft for r in steps.wanted} == {4.0}


def test_a_listing_whose_sampled_spots_all_fail_is_left_there(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s = _plan(corpus, policies, court=AHEAD)
    spots = [_plan(corpus, policies, court=shapely.box(10, 65, 90, 110 - k / 100)) for k in range(30)]
    monkeypatch.setattr(de, "mirrored", lambda s, fitter: None)
    read: list[str] = []
    works: set[str] = set()

    def doors(at):
        read.append(repr(at.drawing["court"]))
        return {"state": caps.FITS if read[-1] in works else caps.RED}

    def search():
        read.clear()
        asked: list[bool] = []
        monkeypatch.setattr(wall_openings, "stood_elsewhere", _search(spots, asked))
        lot = de.asked(s.lot, _by(steps=_steps(doors=doors)))
        return se.spot_checked(s, lot, object(), object(), **HOW), asked

    got, asked = search()
    own = repr(s.drawing["court"])
    assert got is s and not asked and len([r for r in read if r != own]) == se.SAMPLED
    # The last of the flattest works, or one far down the list: all are asked.
    for k in (se.SAMPLED // 2 - 1, se.SAMPLED // 2):
        works = {repr(spots[k].drawing["court"])}
        got, asked = search()
        assert got.drawing is spots[k].drawing and asked[-1] is True
    # A plan keeping room for its steps has every spot read.
    works = set()
    s = dataclasses.replace(s, design=s.design.reserving(StairRoom(flank_ft=4.0)))
    got, asked = search()
    assert got is s and len(asked) > se.SAMPLED


# --- parking beside the building (FOLLOWUPS 585) ---------------------------------


def _beside(s, fix=(2.0, 0.0, 0.0)):
    return dataclasses.replace(s, fit=dataclasses.replace(s.fit, beside=True, court_fix=fix))


def test_a_spot_whose_steps_clear_and_whose_drive_is_unproven_is_a_look(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """1S3E01DC  -00800: three feet over its steps clear, and no drive is
    proven there or anywhere else, so no spot was listed and it read RED."""
    s, good = _plan(corpus, policies, court=AHEAD), _plan(corpus, policies)
    monkeypatch.setattr(de, "mirrored", lambda s, fitter: None)
    first = repr(s.drawing["court"])

    def doors(at):
        return {"state": caps.RED if repr(at.drawing["court"]) == first else caps.FITS}

    found = _search([good], [])
    monkeypatch.setattr(wall_openings, "stood_elsewhere",
                        lambda *a, way_in=None, **k: None if way_in is None else found(*a, **k))
    lot = de.asked(s.lot, _by(steps=_steps(doors=doors)))
    beside = _beside(s)
    assert se.spot_checked(beside, lot, object(), object(), **HOW).drawing is good.drawing
    # The same plan met again: there first, asked for the same way.
    assert lot.drive_try.steps.found and se.spot_checked(beside, lot, object(), object(), **HOW).drawing is good.drawing
    # Parking behind the building is moved by its proven drive alone, as before.
    lot = de.asked(s.lot, _by(steps=_steps(doors=doors)))
    assert se.spot_checked(s, lot, object(), object(), **HOW) is s


def test_every_other_car_park_is_looked_for_where_no_spot_of_the_first_clears(corpus, policies, sound) -> None:  # noqa: F811
    offered = ((1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 0.5, 0.0), (0.0, 0.0, 5.0))
    first = _beside(_red(_plan(corpus, policies, lane_x=10, court=AHEAD), fc.CHECK))
    good, asked = _plan(corpus, policies), []

    def opened(first, clears):
        asked.clear()

        def run(here, design):
            asked.append(() if design.stairs is None else design.stairs.fixes_tried)
            return good if asked[-1] == clears else _red(good, fc.CHECK)

        return se.opened(
            first.lot, [first], by=_by(), steps=_steps, run=run, fronts=lambda x: (),
            fronting=lambda w: contextlib.nullcontext(), courts=lambda s: offered,
        )[0]

    got = opened(first, offered[:3])
    assert got.signed.colour is GREEN and got.foundation[se.KEY]["fixes_tried"] == [list(f) for f in offered[:3]]
    assert asked[-2:] == [offered[:2], offered[:3]] and set(asked[:-2]) == {()}
    assert opened(first, ()).foundation[se.KEY]["colour"] == "green" and asked == [()]
    assert opened(first, None) is first and asked[-1] == offered[:3]
    # The row behind the building is not asked.
    behind = dataclasses.replace(first, fit=dataclasses.replace(first.fit, beside=False))
    assert opened(behind, offered[:3]) is behind
