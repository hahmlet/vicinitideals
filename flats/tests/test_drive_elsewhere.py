"""A plan held on where its drive is drawn is stood where the drive clears
(FOLLOWUPS 318, :mod:`flats.ingest.drive_elsewhere`).

Covered: which streets a drive may use, an unread class never taken for a quiet one;
which answers are searched, what a new answer must be to win and on which
readings; that nothing is moved where the lot does not ask, and what the
search asks of a placement where it does; the plan mirrored. The search over real lots is the
137 trial's (hand-off drive-mirror-318).
"""

from __future__ import annotations

import contextlib
import dataclasses
import math
from types import SimpleNamespace

import pytest

from flats.geom import driveway_spacing as ds
from flats.geom.edges import EdgeClass, LotEdges, Tier
from flats.geom.street_class import FRONT_ACCESS
from flats.ingest import drive_elsewhere as de
from flats.ingest import quadfit
from flats.score import flags as flag_plan
from flats.score.screen import Triage
from flats.tests.test_drive_spot import _plan as drive_spot_plan
from flats.tests.test_drive_spot import FRONT, SIDE, _box, _edge, _held, corpus, policies  # noqa: F401

pytestmark = pytest.mark.unit


def _plan(*a, **k):
    """:func:`flats.tests.test_drive_spot._plan`, screened on the lot it stands on."""
    return dataclasses.replace(drive_spot_plan(*a, **k), screened_on=None)


BY = de.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks)
#: The whole front clear, an intersection at its west end needing 60 ft.
AT = (((FRONT,), ds.CLEAR, ((0.0, 60.0),), None),)


# --- which street -------------------------------------------------------------


def _corner(front_rank, side_rank) -> LotEdges:
    edges = (
        dataclasses.replace(_edge(0, 0, 100, 0, EdgeClass.front), street_rank=front_rank),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear),
        dataclasses.replace(_edge(0, 150, 0, 0, EdgeClass.street_side), street_rank=side_rank),
    )
    return LotEdges(Tier.clean, edges, (90.0, 0.0), 100.0, 1.0)


def _access(s, value):
    from flats.tests.test_court_end import _rules_with

    return _rules_with(s, corner_access_street=value)


@pytest.mark.parametrize(
    "code, ranks, front, side",
    [
        ("any", (None, None), True, True),
        ("side", (1, 1), False, True),
        ("lowest_class", (1, 2), True, False),
        ("lowest_class", (2, 1), False, True),
        ("lowest_class", (1, 1), True, True),
        # An unread class is never taken for the quiet one.
        ("lowest_class", (None, 1), False, False),
        ("lowest_class", (1, None), False, False),
    ],
)
def test_the_street_the_code_lets_the_drive_use(corpus, policies, code, ranks, front, side) -> None:  # noqa: F811
    from shapely.geometry import LineString

    s = _plan(corpus, policies, lane_x=78, at=AT)
    edges = _corner(*ranks)
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, edges=edges), rules=_access(s, code))
    lets = de.street_lets(s, BY)
    assert lets(LineString(((40, 0), (52, 0)))) is front
    assert lets(LineString(((0, 80), (0, 92)))) is side


@pytest.mark.parametrize(
    "code, ranks, quiet, busy",
    [
        ("lowest_class", (0, 2), True, False),
        ("lowest_class", (0, 0), True, True),
        ("lowest_class", (0, None), True, True),
        ("any", (0, 2), True, True),
    ],
)
def test_two_streets_read_as_one_bend_keep_their_own_classes(corpus, policies, code, ranks, quiet, busy) -> None:  # noqa: F811
    """1N1E08DC  -01001: a wedge between a local street and a busier one, read
    as one street that bends; the drive may not come off the busier."""
    from shapely.geometry import LineString

    s = _plan(corpus, policies, lane_x=78, at=AT)
    here = LotEdges(
        Tier.clean,
        (
            dataclasses.replace(_edge(0, 0, 100, 0, EdgeClass.front), street_rank=ranks[0]),
            dataclasses.replace(_edge(100, 0, 190, 40, EdgeClass.front), street_rank=ranks[1]),
            _edge(190, 40, 0, 150, EdgeClass.rear),
            _edge(0, 150, 0, 0, EdgeClass.side),
        ),
        (90.0,), 100.0, 1.0,
    )
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, edges=here), rules=_access(s, code))
    lets = de.street_lets(s, BY)
    assert lets(LineString(((40, 0), (52, 0)))) is quiet
    assert lets(LineString(((136, 16), (154, 24)))) is busy
    # The search is worth it only for room on the lines the drive may use.
    frontage = tuple((e.x1, e.y1, e.x2, e.y2) for e in here.edges if e.cls is EdgeClass.front)
    for needs, worth in (((), True), (((0.0, 90.0),), quiet and busy), (((190.0, 95.0),), True)):
        lot = dataclasses.replace(s.lot, driveway_spacing_at=((frontage, "clear", needs),))
        assert de.worth_trying(s, lot, BY) is worth


def test_a_stretch_as_wide_as_the_plans_own_drive_is_worth_a_search(corpus, policies) -> None:  # noqa: F811
    """FOLLOWUPS 624: 1N2E29BA  -10300 clears on the last 14 ft of its street.
    Its 12 ft lane fits there, but only a 20 ft stretch was ever looked at, so
    the plan was never stood there."""
    s = _plan(corpus, policies, lane_x=78, at=AT)
    own = de.own_drive_ft(s)
    assert own == 12.0
    frontage = tuple((e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.edges if e.cls is EdgeClass.front)
    long = sum(math.dist(line[:2], line[2:]) for line in frontage)

    def lot(room: float):
        return dataclasses.replace(s.lot, driveway_spacing_at=((frontage, "clear", ((0.0, long - room),)),))

    assert de.worth_trying(s, lot(14.0), BY, own) is True
    assert de.worth_trying(s, lot(own - 1.0), BY, own) is False
    # A search that may move a plan GREEN as it stands still asks the full 20 ft.
    assert de.worth_trying(s, lot(14.0), BY) is False


@pytest.mark.parametrize(
    "code, ranks, moved",
    [
        ("any", (None, None), True),
        ("lowest_class", (1, 1), True),
        ("lowest_class", (1, 2), True),
        ("lowest_class", (2, 1), False),
        ("lowest_class", (None, 1), False),
        ("lowest_class", (1, None), False),
        ("side", (1, 1), False),
    ],
)
def test_the_drive_off_the_front_only_where_the_code_lets_it(corpus, policies, code, ranks, moved) -> None:  # noqa: F811
    from flats.geom.street_class import FRONT_ACCESS

    s = _plan(corpus, policies, lane_x=78, at=AT)
    edges = _corner(*ranks)
    front = next(e.bearing_deg for e in edges.edges if e.cls is EdgeClass.front)
    got = de.fronted(_access(s, code), edges, front)
    assert (got is not None) is moved
    if moved:
        held = got.values["corner_access_street"]
        assert (held.value, held.shadowed) == (FRONT_ACCESS, code)
        # Off a lot that does not ask for it, the rules as they came.
        rules = _access(s, code)
        assert de.access(rules, s.lot, edges, front) is rules
        assert de.access(rules, de.asked(s.lot, BY), edges, front) is rules
        off = de.asked(s.lot, dataclasses.replace(BY, front=True))
        assert de.access(rules, off, edges, front).values["corner_access_street"].value == FRONT_ACCESS


def test_an_unranked_corner_is_searched_on_the_street_its_reading_charges(corpus, policies) -> None:  # noqa: F811
    """1N2E26AB  -06100: GREEN rests on the drive working off either street, and
    the reading held on its climb had no street to look for another spot on."""
    s = _plan(corpus, policies, lane_x=78, at=AT)
    edges = _corner(None, 1)
    front = next(e.bearing_deg for e in edges.edges if e.cls is EdgeClass.front)
    lot, as_read = dataclasses.replace(s.lot, edges=edges), dataclasses.replace(BY, as_read=True)
    side = dataclasses.replace(s, lot=lot, rules=_access(s, "lowest_class"), front_deg=front)
    held = side.rules.values["corner_access_street"]
    values = {**side.rules.values, "corner_access_street": dataclasses.replace(held, value=FRONT_ACCESS, shadowed="lowest_class")}
    off_front = dataclasses.replace(side, rules=dataclasses.replace(side.rules, values=values))
    for at, lets in ((side, (False, True)), (off_front, (True, False))):
        got = {lines[0][:2] == (0, 0): ok for lines, ok in de._streets(at, as_read)}
        assert (got[True], got[False]) == lets
        # Every other search: an unread class is never taken for the quiet one.
        assert not any(ok for _, ok in de._streets(at, BY))
    assert not any(ok for _, ok in de._streets(dataclasses.replace(side, front_deg=None), as_read))


def test_the_court_opened_on_the_front_only_where_it_measures_the_quieter(corpus, policies) -> None:  # noqa: F811
    from flats.geom.street_class import measured_access

    s = _plan(corpus, policies, lane_x=78, at=AT)
    for ranks, opened in (((1, 2), True), ((2, 1), False), ((1, 1), False), ((None, 1), False)):
        edges = _corner(*ranks)
        front = next(e.bearing_deg for e in edges.edges if e.cls is EdgeClass.front)
        rules = measured_access(_access(s, "lowest_class"), edges, front)
        got = de.court_on_front(rules)
        assert (got is not None) is opened
        if opened:
            assert got.values["corner_access_street"].value == "lowest_class"
            assert de.access(rules, de.asked(s.lot, dataclasses.replace(BY, court=True)), edges, front).values == got.values
            assert de.access(rules, de.asked(s.lot, BY), edges, front) is rules
            # The busier side street stays shut to the drive.
            here = dataclasses.replace(s, lot=dataclasses.replace(s.lot, edges=edges), rules=got)
            assert [ok for _, ok in de._streets(here, BY)].count(True) == 1
            tried = [w[:2] for w in de._ways(dataclasses.replace(here, rules=rules), ())]
            assert tried == [("stood elsewhere", ""), ("the court opened on the front street", "court")]
    assert de.court_on_front(_access(s, "any")) is None


# --- which answers, and what wins ---------------------------------------------


def _green(s):
    return all(x.triage is Triage.green for x in (s.screening, s.signed))


def _replaced(s, run, lot=None, fronts=()):
    lot = lot or s.lot
    return de.replaced(
        lot, [s], by=BY, run=run, fronts=lambda x: fronts, fronting=lambda f: contextlib.nullcontext(),
    )[0]


def test_a_mirrored_plan_whose_drive_stands_wins(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, at=AT)
    first = quadfit.drive_spot_checked(s, s.lot)
    assert _held(first) and first.drive_held and de.may_clear(first)
    good = _plan(corpus, policies, lane_x=78, at=AT)
    seen = []

    def run(here, design):
        seen.append(here)
        return dataclasses.replace(good, lot=here, screened_on=here)

    got = _replaced(first, run)
    assert _green(got) and got.drawing == good.drawing
    assert got.foundation[de.KEY]["way"] == "stood elsewhere"
    # Asked of the further screen's lot, and left on no answer.
    assert [x.drive_try is not None for x in seen] == [True]
    assert got.lot.drive_try is None and got.screened_on.drive_try is None


def test_nothing_that_passes_leaves_the_first_answer(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, at=AT)
    first = quadfit.drive_spot_checked(s, s.lot)
    assert _replaced(first, lambda here, design: None) is first
    # GREEN by colour, its drive still inside the 60 ft: not taken.
    assert _replaced(first, lambda here, design: s) is first
    # Its shown drive inside it: not taken either.
    import shapely

    good = _plan(corpus, policies, lane_x=78, at=AT)
    route = {"building": good.drawing["building"], "drive": _box(shapely.box(10, 0, 22, 20))}
    shown = dataclasses.replace(good, drawing={**good.drawing, quadfit.STRIP_ROUTE_KEY: route})
    assert _replaced(first, lambda here, design: shown) is first


def test_an_answer_not_held_on_the_drive_is_not_searched(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, at=AT)
    first = quadfit.drive_spot_checked(s, s.lot)

    def no(here, design):
        raise AssertionError("searched")

    assert _replaced(s, no) is s
    # Held on something no spot moves too.
    more = flag_plan.Flag("PARKING-STRIP-DRIVE", flag_plan.LOT, "CLOSER_LOOK_DRIVE_STRIP")
    other = dataclasses.replace(first, signed=dataclasses.replace(first.signed, flags=(*first.signed.flags, more)))
    assert _replaced(other, no) is other
    # On its doors alone, the drive check never having held a plan of it.
    moved = flag_plan.Flag("FOUNDATION-STAIR-MOVED", flag_plan.LOT, "FOUNDATION_STAIR_MOVED")
    doors = dataclasses.replace(first.signed, flags=(moved,), reasons=())
    unheld = dataclasses.replace(first, signed=doors, screening=doors, drive_held=False)
    assert not de.may_clear(unheld) and _replaced(unheld, no) is unheld
    assert de.may_clear(dataclasses.replace(unheld, drive_held=True))
    # The check's own flag says so too, whoever copied the answer.
    assert de.may_clear(dataclasses.replace(first, drive_held=False))
    # No frontage reads clear with room for a drive.
    tight = dataclasses.replace(s.lot, driveway_spacing_at=(((FRONT,), ds.CLEAR, ((0.0, 95.0),), None),))
    held = dataclasses.replace(first, lot=tight)
    assert _replaced(held, no, lot=tight) is held
    # The further screen itself searches no further.
    asked = de.asked(s.lot, BY)
    assert de.replaced(asked, [first], by=BY, run=no, fronts=lambda x: (), fronting=None) == [first]


def test_each_reading_of_a_doubtful_private_drive_must_pass(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, at=AT)
    lot = dataclasses.replace(s.lot, second=dataclasses.replace(s.lot, tlid="second"))
    first = dataclasses.replace(quadfit.drive_spot_checked(s, s.lot), lot=lot)
    good = _plan(corpus, policies, lane_x=78, at=AT)
    seen = []

    def run(bad):
        def once(here, design):
            seen.append((here.tlid, here.second is not None))
            return first if here.tlid == bad else dataclasses.replace(good, lot=here)

        return once

    assert _replaced(first, run("second"), lot=lot) is first
    seen.clear()
    got = _replaced(first, run("none"), lot=lot)
    assert _green(got) and got.foundation[de.KEY]["readings"] == 3
    assert seen == [(lot.tlid, True), (lot.tlid, False), ("second", False)]
    # The drive must stand as each reading measures its own frontages.
    near = dataclasses.replace(lot.second, driveway_spacing_at=(((FRONT,), ds.CLEAR, ((100.0, 60.0),), None),))
    split = dataclasses.replace(lot, second=near)
    held = dataclasses.replace(first, lot=split)
    assert _replaced(held, run("none"), lot=split) is held


def test_a_re_placement_is_held_to_the_drive_only_where_asked(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, at=AT)
    good = _plan(corpus, policies, lane_x=78, at=AT)

    def keep(at, drawn):
        return True

    assert de.keeping(keep, s, s.lot) is keep
    asked = de.keeping(keep, s, de.asked(s.lot, BY))
    assert asked(s, good.drawing) is True
    assert asked(s, s.drawing) is False
    assert de.spot_checked(s, s.lot, object(), None, rules=None, policy=None, relief=None, step_deg=5, roads=None) is s


def test_the_side_frontage_counts_only_where_the_code_sends_the_drive(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=78, at=(((SIDE,), ds.CLEAR, (), None), ((FRONT,), ds.UNREAD, None, None)))
    lot = dataclasses.replace(s.lot, edges=_corner(1, 2))
    for code, want in (("any", True), ("lowest_class", False), ("side", True)):
        here = dataclasses.replace(s, lot=lot, rules=_access(s, code))
        assert de.worth_trying(here, lot, BY) is want


def test_the_search_asks_the_drive_then_the_doors_then_the_drive_alone(corpus, policies, monkeypatch) -> None:  # noqa: F811
    from flats.ingest import wall_openings

    s = _plan(corpus, policies, lane_x=10, at=AT)
    good = _plan(corpus, policies, lane_x=78, at=AT)
    how = dict(rules=None, policy=None, relief=None, step_deg=5.0, roads=None)
    tried = []

    def search(at, lot, fitter, terrain, keep, **k):
        assert k["court_anywhere"] and k["side_fed"]
        keep = de.keeping(keep, at, lot)
        for spot in (s, good):
            tried.append(spot is good)
            if keep(at, spot.drawing):
                return spot
        return None

    monkeypatch.setattr(wall_openings, "stood_elsewhere", search)
    # (The mirrored plan's own turn is tested below.)
    monkeypatch.setattr(de, "mirrored", lambda s, fitter: None)
    read = []

    def doors(clear):
        def of(first, terrain):
            def test(at):
                read.append(at.drawing)
                return clear

            return test

        return of

    lot = de.asked(s.lot, dataclasses.replace(BY, doors=doors(True)))
    assert de.spot_checked(s, lot, object(), object(), **how) is good
    # The doors are read only where the drive stands.
    assert read == [good.drawing] and tried == [False, True]
    # No spot whose doors read clear: any whose drive stands.
    lot = de.asked(s.lot, dataclasses.replace(BY, doors=doors(False)))
    assert de.spot_checked(s, lot, object(), object(), **how) is good
    # A plan whose drive stands is not moved.
    assert de.spot_checked(good, lot, object(), object(), **how) is good
    # None found: the plan as it came.
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **k: None)
    assert de.spot_checked(s, lot, object(), object(), **how) is s


def test_a_building_in_the_clear_area_is_slid_to_the_nearest_spot_clear_of_it(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """FOLLOWUPS 373: the listings find none (each spot raised a note the
    first did not, 21E24BD01800), so the nearest that still passes is taken."""
    from flats.ingest import wall_openings

    s = _plan(corpus, policies, lane_x=78, at=AT)
    good = _plan(corpus, policies, lane_x=70, at=AT)
    how = dict(rules=None, policy=None, relief=None, step_deg=5.0, roads=None)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **k: None)
    monkeypatch.setattr(de, "mirrored", lambda s, fitter: None)
    asked = []

    def near(at, lot, fitter, terrain, keep):
        # Only a spot clear of the area is taken.
        asked.append((keep(at, s.drawing), keep(at, good.drawing)))
        return good

    by = dataclasses.replace(BY, near=near, sight=lambda x, lot: x.drawing == s.drawing)
    assert de.spot_checked(s, de.asked(s.lot, by), object(), None, **how) is good
    assert asked == [(False, True)]
    # A plan held on its drive's spot alone is not looked for this way.
    off = _plan(corpus, policies, lane_x=10, at=AT)
    assert de.spot_checked(off, de.asked(off.lot, by), object(), None, **how) is off
    assert len(asked) == 1
    # None near: the plan as it came.
    none = dataclasses.replace(by, near=lambda *a: None)
    assert de.spot_checked(s, de.asked(s.lot, none), object(), None, **how) is s


def test_a_plan_still_held_on_its_drives_spot_is_looked_for_along_the_whole_clear_frontage(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """FOLLOWUPS 624 (1S2E17AB  -02600): the listings screened the six clear
    spots nearest the street, none passed, and no other was tried."""
    from flats.ingest import wall_openings

    held, good = _plan(corpus, policies, lane_x=10, at=AT), _plan(corpus, policies, lane_x=70, at=AT)
    how = dict(rules=None, policy=None, relief=None, step_deg=5.0, roads=None)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **k: pytest.fail("the listings had their turn"))
    kept = []

    def near(at, lot, fitter, terrain, keep):
        kept.append((keep(at, at.drawing), keep(at, good.drawing)))
        return good

    by = dataclasses.replace(BY, near=near, nearby=True)
    assert de.spot_checked(held, de.asked(held.lot, by), object(), None, **how) is good
    assert kept == [(False, True)]
    # The spot has to clear every other reading of it too.
    every = dataclasses.replace(by, every=lambda s, lot: False)
    de.spot_checked(held, de.asked(held.lot, every), object(), None, **how)
    assert kept[-1] == (False, False)
    # None found, or none to look with: the plan as it came. A drive that stands is not moved.
    for one in (dataclasses.replace(by, near=lambda *a: None), dataclasses.replace(by, near=None)):
        assert de.spot_checked(held, de.asked(held.lot, one), object(), None, **how) is held
    assert de.spot_checked(good, de.asked(good.lot, by), object(), None, **how) is good


def test_the_last_look_takes_only_an_answer_that_passes(corpus, policies, monkeypatch) -> None:  # noqa: F811
    held, good = _plan(corpus, policies, lane_x=10, at=AT), _plan(corpus, policies, lane_x=70, at=AT)
    terms = dict(by=BY, fronts=lambda s: (), fronting=None, search=de.NEARBY)
    monkeypatch.setattr(de, "_colouring", lambda x: frozenset({de.DRIVE_FLAG}))
    took = {}

    def passed(s, first, lot, by):
        return took["pass"]

    search = dataclasses.replace(de.NEARBY, passes=passed)
    for ok in (False, True):
        took["pass"] = ok
        (got,) = de.replaced(held.lot, [held], run=lambda here, design: good, **{**terms, "search": search})
        assert (got is held) is not ok
    assert got.foundation["drive_nearby"]["way"] == "stood on the clear frontage"
    # Held on its spacing no more: nothing is screened again.
    monkeypatch.setattr(de, "_colouring", lambda x: frozenset())
    (got,) = de.replaced(held.lot, [held], run=lambda *a: pytest.fail("screened again"), **terms)
    assert got is held


def test_only_the_searches_for_a_held_drive_look_at_the_narrower_stretch(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """FOLLOWUPS 624: a plan another search finds (its steps, its square drive)
    stands where it stood before."""
    from flats.ingest import all_holds, mirror_last

    assert {de.KEY, de.NEARBY.key, all_holds.SEARCH.key, mirror_last.KEY} == de.OWN_ROOM
    held, good = _plan(corpus, policies, lane_x=10, at=AT), _plan(corpus, policies, lane_x=70, at=AT)
    monkeypatch.setattr(de, "_streets", lambda *a: ())
    asked = []
    monkeypatch.setattr(de, "worth_trying", lambda s, lot, by, room=20.0: asked.append(room) or False)
    how = dict(rules=None, policy=None, relief=None, step_deg=5.0, roads=None)
    for own in (False, True):
        de.spot_checked(held, de.asked(held.lot, dataclasses.replace(BY, own_room=own)), object(), None, **how)
    assert asked == [20.0, 12.0]
    seen = []
    for key in (de.KEY, "square_drive"):
        search = de.Search(key, lambda *a: True, lambda s, f: [("stood elsewhere", "", None)], lambda *a: True)
        de.replaced(held.lot, [held], by=BY, fronts=lambda s: (), fronting=None, search=search,
                    run=lambda here, design: seen.append(here.drive_try.own_room) or good)
    assert seen == [True, False]


# --- the plan mirrored --------------------------------------------------------


@pytest.mark.parametrize(
    "ring",
    [
        [(0, 0), (100, 3), (90, 60), (20, 80)],
        # A notch: some rows of cells are crossed twice.
        [(0, 0), (100, 3), (90, 60), (60, 70), (50, 20), (40, 70), (20, 80)],
    ],
)
def test_the_ground_read_half_a_turn_round_is_the_same_ground(ring) -> None:
    import numpy as np
    import shapely

    from flats.fit.rectangle import Fitter

    fitter = Fitter(shapely.Polygon(ring), (17.0, 60.0), res=1.0)
    turned = fitter.turned()
    assert [g.angle_deg for g in turned.grids] == [197.0, 240.0]
    for was, now in zip(fitter.grids, turned.grids):
        cells = was.windows(1, 1)
        assert cells.any() and not cells.all()
        assert np.array_equal(now.windows(1, 1), cells[::-1, ::-1])
        assert np.array_equal(now.windows(9, 14), was.windows(9, 14)[::-1, ::-1])
        assert now.max_depth_cells(14) == was.max_depth_cells(14)
        back = now.turned()
        assert (back.minx, back.miny) == pytest.approx((was.minx, was.miny))
        assert np.array_equal(back.windows(1, 1), cells)


def test_a_lane_in_the_side_yard_is_drawn_on_the_other_flank_too() -> None:
    import shapely

    from flats.designs.model import Orientation
    from flats.fit.draw import draw
    from flats.fit.rectangle import Fit, Fitter

    # 87 ft of buildable ground, five more of side yard on either side: the
    # building's 80 and the lane's 12 need the lane in one of them.
    fitter = Fitter(shapely.box(5, 10, 92, 140), (0.0,), res=1.0)
    fit = Fit(
        fits=True, width_ft=80.0, depth_ft=25.0, best_depth_ft=130.0, slack_ft=65.0, angle_deg=0.0,
        orientation=Orientation.width_facing, across_ft=87.0,
    )

    def lanes(on, angle):
        how = dict(
            width_ft=80.0, depth_ft=25.0, lane_ft=12.0, court_depth_ft=40.0, court_beyond_ft=40.0,
            street=((0.0, 0.0, 97.0, 0.0),), lane_overlap_ft=5.0,
        )
        at = dataclasses.replace(fit, angle_deg=angle)
        listing: list = []
        draw(on, at, listing=listing, **how)
        got = [draw(on, at, where=w, **how) for w in listing]
        return {(round(d.lane.bounds[0]), round(d.lane.bounds[2])) for d in got}

    one, other = lanes(fitter, 0.0), lanes(fitter.turned(), 180.0)
    assert one == {(0, 12)}
    assert other == {(85, 97)}


@dataclasses.dataclass(frozen=True)
class _Fit:
    angle_deg: float | None


@dataclasses.dataclass(frozen=True)
class _Fitted:
    fit: _Fit
    lot: SimpleNamespace


def test_the_mirrored_plan_is_asked_for_at_its_own_angle() -> None:
    """Half a turn round, the plan's own angle is no angle the listing holds:
    asked for as it was, no place at it was ever listed (FOLLOWUPS 526)."""
    import shapely

    from flats.fit.rectangle import Fitter
    from flats.ingest import flatter

    # Side lines 20 degrees off square to the street: the angles nearest
    # square to it come first, and the plan's own is not among them.
    fitter = Fitter(shapely.box(5, 10, 92, 140), tuple(float(a) for a in range(0, 90, 5)), res=5.0)
    s = _Fitted(fit=_Fit(60.0), lot=SimpleNamespace(front_bearings=(0.0,)))
    turned = fitter.turned()
    held = {g.angle_deg for g in turned.grids}
    assert 240.0 in held and not {60.0, 240.0} & (set(flatter._angles(s, turned)) & held)
    about = de.turned_about(s, turned)
    assert flatter._angles(about, turned)[0] == 240.0 and about.lot is s.lot
    assert de.turned_about(about, fitter).fit.angle_deg == 60.0
    assert de.turned_about(_Fitted(fit=_Fit(62.5), lot=s.lot), turned) is None
    assert de.turned_about(_Fitted(fit=_Fit(None), lot=s.lot), turned) is None


def test_the_mirror_is_asked_only_where_the_lane_overlaps_a_side_yard(corpus, policies) -> None:  # noqa: F811
    from flats.tests.test_court_end import _rules_with

    class Turns:
        def turned(self):
            return "turned"

    s = _plan(corpus, policies, lane_x=10, at=AT)
    let = dataclasses.replace(s, rules=_rules_with(
        s, parking_side_yard_allowed="lane", parking_side_prohibited=False, setback_side_ft=5.0,
        parking_lot_line_buffer_ft=0.0,
    ))
    assert de.mirrored(let, Turns()) == "turned"
    assert de.mirrored(let, None) is None
    kept = dataclasses.replace(let, rules=_rules_with(let, parking_side_prohibited=True))
    assert de.mirrored(kept, Turns()) is None
    corner = dataclasses.replace(let.lot, facts=dataclasses.replace(let.lot.facts, corner=True))
    assert de.mirrored(dataclasses.replace(let, lot=corner), Turns()) is None


def test_a_court_beside_the_building_is_mirrored_only_where_asked(corpus, policies) -> None:  # noqa: F811
    """Its end open on the street, no lane: until 2026-12-31 never turned round
    (2811 SE 120th Ave), and left so in every search but the main wires'."""
    from flats.tests.test_court_end import _rules_with

    class Turns:
        def turned(self):
            return "turned"

    s = _plan(corpus, policies, lane_x=10, at=AT)
    s = dataclasses.replace(
        s, fit=dataclasses.replace(s.fit, beside=True), drawing={**s.drawing, "lane": None},
        rules=_rules_with(
            s, parking_side_yard_allowed="lane_and_court", parking_side_prohibited=False, setback_side_ft=5.0,
            parking_lot_line_buffer_ft=0.0,
        ),
    )
    assert de.mirrored(s, Turns()) is None and de.mirrored(s, Turns(), True) == "turned"
    # The parking kept out of the side yard, or a corner: both flanks are listed.
    lane_only = dataclasses.replace(s, rules=_rules_with(s, parking_side_yard_allowed="lane"))
    assert de.mirrored(lane_only, Turns(), True) is None
    corner = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, corner=True))
    assert de.mirrored(dataclasses.replace(s, lot=corner), Turns(), True) is None

    # And it is stood only where a drive runs straight in from the street.
    by = de.DriveTry(missed=_never, ranks=_never, routed=lambda at, lot: at.drawing["court"] == "far", beside=True)
    ok = de.court_reached(s, s.lot, by)
    assert ok(s, {"court": "near"}) and not ok(s, {"court": "far"})
    assert de.court_reached(s, s.lot, dataclasses.replace(by, beside=False)) is None
    assert de.court_reached(dataclasses.replace(s, fit=dataclasses.replace(s.fit, beside=False)), s.lot, by) is None


def _never(*_):
    raise AssertionError("not asked")


def test_a_mirrored_lane_keeps_on_the_lot_and_off_its_strip(corpus, policies) -> None:  # noqa: F811
    import shapely

    from flats.tests.test_court_end import _rules_with

    s = _plan(corpus, policies, lane_x=10, at=AT)
    x1 = max(e.x1 for e in s.lot.edges.edges if e.cls is EdgeClass.side)

    def at(lane_right, **rules):
        here = dataclasses.replace(s, rules=_rules_with(s, **rules))
        lane = _box(shapely.box(lane_right - 12, 20, lane_right, 60))
        return de.clear_of_side(here, s.lot, {**s.drawing, "lane": lane, "court": None})

    assert at(x1, parking_lot_line_buffer_ft=0.0)
    assert not at(x1 + 3, parking_lot_line_buffer_ft=0.0)
    assert not at(x1 - 2, parking_lot_line_buffer_ft=5.0)
    assert at(x1 - 5, parking_lot_line_buffer_ft=5.0)
    # A strip that names the parking spaces only does not reach the lane.
    assert at(x1 - 2, parking_lot_line_buffer_ft=5.0, parking_lot_line_buffer_lane=False)


def test_a_drive_the_drawing_does_not_show_does_not_stand(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, at=AT)
    good = _plan(corpus, policies, lane_x=78, at=AT)
    read = []

    def missed(at, lot, lets):
        read.append(at.drawing)
        return quadfit.drive_spot_missed(at, lot, lets)

    def keeping(by):
        return de.keeping(lambda at, drawn: True, s, de.asked(s.lot, by))

    straight = dataclasses.replace(BY, missed=missed, routed=lambda at, lot: False)
    ask = keeping(straight)
    assert ask(s, good.drawing) and de.stands(good, s.lot, straight)
    # One that missed is not measured twice.
    read.clear()
    assert not ask(s, s.drawing) and not ask(s, s.drawing)
    assert len(read) == 1
    # The same good plan, its drawn lane reaching no street: the check would
    # route a drive nobody sees, so neither the search nor the last test takes it.
    routed = dataclasses.replace(straight, routed=lambda at, lot: True)
    assert not keeping(routed)(s, good.drawing)
    assert not de.stands(good, s.lot, routed)


def test_a_lane_past_the_lots_corner_needs_a_route(corpus, policies) -> None:  # noqa: F811
    from shapely.geometry import box

    good = _plan(corpus, policies, lane_x=78, at=AT)
    by = dataclasses.replace(BY, routed=quadfit.drive_needs_route)
    assert not quadfit.drive_needs_route(good, good.lot) and de.stands(good, good.lot, by)
    x0, y0, _, y1 = good.lot.lot_geom.bounds
    lane_right = max(x for x, _ in good.drawing["lane"])
    # The lot ends 2 ft short of the lane's far side, as at 1S2E19BA  -16600.
    cut = lane_right - 2
    edges = dataclasses.replace(
        good.lot.edges,
        edges=tuple(
            dataclasses.replace(e, x1=min(e.x1, cut), x2=min(e.x2, cut)) for e in good.lot.edges.edges
        ),
    )
    short = dataclasses.replace(good.lot, lot_geom=box(x0, y0, cut, y1), edges=edges)
    here = dataclasses.replace(good, lot=short, street_edges=None)
    assert quadfit.drive_needs_route(here, short) and not de.stands(here, short, by)


def test_a_lot_with_no_spacing_to_keep_is_searched_for_a_drawn_drive(corpus, policies) -> None:  # noqa: F811
    """FOLLOWUPS 355: held because the drawing shows no way in, on a lot whose
    city spaces no driveways: only the street the drive meets is asked."""
    s = _plan(corpus, policies, lane_x=78, at=())
    lot = dataclasses.replace(s.lot, edges=_corner(1, 2))
    for code, front in (("any", True), ("lowest_class", True), ("side", False)):
        here = dataclasses.replace(s, lot=lot, rules=_access(s, code))
        assert de.worth_trying(here, lot, BY) is True
        # The drawn lane comes off the front.
        assert de.stands(here, lot, BY) is front
        assert not de.stands(here, lot, dataclasses.replace(BY, routed=lambda at, lot: True))
    unread = dataclasses.replace(s, lot=lot, rules=_access(s, "lowest_class"))
    blind = dataclasses.replace(lot, edges=_corner(None, 2))
    assert de.worth_trying(dataclasses.replace(unread, lot=blind), blind, BY) is False
    # Its spacing asked and not read: held whatever is drawn.
    held = flag_plan.Flag(de.DRIVE_FLAG, flag_plan.LOT, "DRIVEWAY_SPACING_UNREAD")
    asked = dataclasses.replace(s, lot=lot, rules=_access(s, "any"))
    asked = dataclasses.replace(asked, signed=dataclasses.replace(asked.signed, flags=(held,)))
    assert de.worth_trying(asked, lot, BY) is False


def test_a_plan_held_on_no_drawn_drive_is_taken_from_a_spot_that_draws_one(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=78, at=())
    first = quadfit._drive_undrawn(s)
    assert first.drive_held and de.may_clear(first)
    assert _green(s) and _replaced(first, lambda here, design: dataclasses.replace(s, lot=here)).drawing == s.drawing
    # An answer that shows none is not taken.
    by = dataclasses.replace(BY, routed=lambda at, lot: True)
    assert de.replaced(
        s.lot, [first], by=by, run=lambda here, design: s, fronts=lambda x: (),
        fronting=lambda f: contextlib.nullcontext(),
    ) == [first]


def test_the_steps_own_move_is_passed_over_on_the_unsigned_reading_alone(corpus, policies) -> None:  # noqa: F811
    """1S114BD01900 (FOLLOWUPS 390): a plan stood again for its steps, its
    first placement in the drive's clear area. Signed it is GREEN outright;
    unsigned it stays YELLOW for the rules nobody has signed, marked as moved."""
    from flats.ingest import foundation_cap as fc

    def on(x, *held, colour="green"):
        flags = tuple(flag_plan.Flag(code, flag_plan.LOT, by) for code, by in held)
        return dataclasses.replace(x, flags=flags, reasons=tuple(by for _, by in held), triage=Triage(colour))

    unsigned, sight = ("RULE-UNSIGNED", "RULE_UNVERIFIED"), ("SIGHT-DRIVEWAY", "SIGHT_DRIVEWAY")
    moved, strip = (fc.STAIR_MOVED_FLAG, fc.STAIR_MOVED), ("PARKING-STRIP-UNCONFIRMED", "PARKING_STRIP_UNCONFIRMED")
    s = _plan(corpus, policies, lane_x=10, at=AT)
    first = quadfit.drive_spot_checked(s, s.lot)
    first = dataclasses.replace(
        first, screening=on(first.screening, unsigned, colour="yellow"),
    )
    good = _plan(corpus, policies, lane_x=78, at=AT)
    placed = dataclasses.replace(
        good, screening=on(good.screening, unsigned, sight, colour="yellow"), signed=on(good.signed, sight, colour="yellow"),
    )
    again = dataclasses.replace(good, screening=on(good.screening, unsigned, colour="yellow"), signed=on(good.signed))
    kept = fc.reconciled(placed, again)
    # The mark falls on the unsigned reading alone, and holds nothing.
    assert kept.signed == again.signed and fc.STAIR_MOVED in kept.screening.reasons
    assert de.moved_unsigned(kept) and not de.moved_unsigned(again)
    got = _replaced(first, lambda here, design: dataclasses.replace(kept, lot=here))
    assert got.drawing == good.drawing and got.signed.colour is flag_plan.Colour.green
    assert got.foundation[de.KEY]["steps_moved_unsigned"] is True
    # The answer still says the plan was moved.
    assert fc.STAIR_MOVED in got.screening.reasons
    # A plan that needed no passing over says nothing of it.
    plain = _replaced(first, lambda here, design: dataclasses.replace(again, lot=here))
    assert plain.drawing == good.drawing and "steps_moved_unsigned" not in plain.foundation[de.KEY]

    def refused(here):
        return _replaced(first, lambda at, design: dataclasses.replace(here, lot=at)) is first

    # On the signed reading it is still refused, whether or not on both.
    signed = on(good.signed, moved, colour="yellow")
    assert refused(dataclasses.replace(kept, signed=signed))
    assert refused(dataclasses.replace(again, signed=signed))
    # Its reason alone on the signed reading, the colour left GREEN, too.
    quiet = dataclasses.replace(good.signed, reasons=(fc.STAIR_MOVED,))
    assert quiet.colour is flag_plan.Colour.green and refused(dataclasses.replace(kept, signed=quiet))
    # Nothing else new on the unsigned reading rides along with it.
    more = on(good.screening, unsigned, moved, strip, colour="yellow")
    assert refused(dataclasses.replace(kept, screening=more))
    # Nor does a RED one.
    assert refused(dataclasses.replace(kept, screening=dataclasses.replace(kept.screening, triage=Triage.red)))
