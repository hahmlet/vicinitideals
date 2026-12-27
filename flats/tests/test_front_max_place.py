"""A miss of a settled maximum front setback is RED only where it is proven
(FOLLOWUPS 323): the places tried at the owed street all failed, or the lot's
shape leaves none (:mod:`flats.ingest.front_max_place`)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import box

from flats.ingest import front_max_place as fp
from flats.ingest import quadfit
from flats.score.flags import Colour
from flats.score.screen import FRONT_MAX, TRANSIT_ELSE_ONE, TRANSIT_OR_DISTRICT_SETTLED, Triage
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

RM = {
    "setback_front_max_ft": 20,
    "setback_front_max_facade_pct": 50,
    "setback_front_max_streets": TRANSIT_OR_DISTRICT_SETTLED,
}
CE = {**RM, "setback_front_max_ft": 10, "setback_front_max_streets": TRANSIT_ELSE_ONE}
SOUTH = (0.0, 0.0, 200.0, 0.0)
EAST = (200.0, 0.0, 200.0, 200.0)


def _plan(env, rule=RM, *, stalls: int = 4):
    """A pod 80 by 36 with a rear court, on the buildable area ``env``."""
    parking = SimpleNamespace(parks=stalls > 0, stall_depth_ft=18.0, aisle_ft=24.0)
    return SimpleNamespace(
        rules=rules(**rule),
        envelope=SimpleNamespace(geom=env, source="flats"),
        design=SimpleNamespace(
            footprint=SimpleNamespace(width_ft=80.0, depth_ft=36.0), parking=parking
        ),
        lot=SimpleNamespace(lot_geom=env, facts=SimpleNamespace(alley=None, corner=False)),
        fit=SimpleNamespace(beside=False, column=False),
    )


@pytest.fixture(autouse=True)
def _stalls(monkeypatch):
    monkeypatch.setattr(fp, "court_across", lambda *a, **k: SimpleNamespace(stalls=4, stall_ft=9.0))


def _owed(*lines, every: bool = True) -> fp.Owed:
    return fp.Owed(tuple(np.array([[*x, 0.0]]) for x in lines), every, tuple(0.0 for _ in lines))


def test_room_at_the_street_is_no_proof() -> None:
    assert not fp.no_place(_plan(box(10, 10, 190, 190)), _owed(SOUTH))


def test_ground_that_starts_past_the_maximum_is_proof() -> None:
    # Buildable only 40 ft back; the maximum is 20 ft.
    assert fp.no_place(_plan(box(10, 40, 190, 190)), _owed(SOUTH))


def test_a_miss_inside_the_fits_tolerance_is_no_proof() -> None:
    assert not fp.no_place(_plan(box(10, 21, 190, 190)), _owed(SOUTH))


def test_two_owed_streets_need_one_place_near_both() -> None:
    # Room at the corner itself, and with the corner's ground gone.
    whole, cut = box(10, 10, 190, 190), box(10, 10, 190, 190).difference(box(90, 0, 200, 120))
    both = _owed(SOUTH, EAST)
    assert not fp.no_place(_plan(whole), both)
    assert fp.no_place(_plan(cut), both)
    # Either street alone is still met there.
    assert not fp.no_place(_plan(cut), _owed(SOUTH, EAST, every=False))


def test_no_ground_left_to_park_on_is_proof() -> None:
    # 180 by 40 ft along the street: the building takes the depth, and beside
    # it no two stalls and their aisle stand.
    strip = box(60, 10, 150, 50)
    assert fp.no_place(_plan(strip), _owed(SOUTH))
    assert not fp.no_place(_plan(strip, stalls=0), _owed(SOUTH))
    # The same strip with ground for the cars behind it.
    assert not fp.no_place(_plan(strip), _owed(SOUTH), strip.union(box(60, 50, 150, 110)))


def test_nothing_measured_is_no_proof() -> None:
    assert not fp.no_place(_plan(box(10, 40, 190, 190)), None)


# --- which streets the miss was read on ----------------------------------------


def _chain(line):
    return (SimpleNamespace(x1=line[0], y1=line[1], x2=line[2], y2=line[3], dedication_ft=5.0),)


def _facts(**kw):
    rows = ((True, 60.0, 60.0, 0.0), (True, 12.0, 12.0, 0.0))
    return facts(front_max_streets=rows, front_max_tried=True, **kw)


def test_only_the_settled_streets_are_owed() -> None:
    chains = (_chain(SOUTH), _chain(EAST))
    for rule in (RM, CE):
        got = fp.owed_streets(
            rules(**rule), _facts(front_max_reach=(True, False), front_max_settled=True), chains, strips=True
        )
        assert got is not None and len(got.streets) == 1 and got.every
        assert got.streets[0].tolist() == [[*SOUTH, 5.0]]
    assert fp.owed_streets(rules(**RM), _facts(front_max_reach=(False, False)), chains, strips=True) is None
    assert fp.owed_streets(rules(**RM), _facts(front_max_reach=(True, True)), chains[:1], strips=True) is None


def test_a_place_with_only_its_end_near_the_street_is_no_place() -> None:
    """FOLLOWUPS 374: a strip at 30 degrees to the street holds the building one
    way; its end wall stands half within the maximum there and does not face the
    street (60 degrees off), its long wall does and stands past it."""
    from shapely import affinity

    strip = affinity.rotate(box(60, 2, 144, 40), 30, origin=(60, 2))
    near = float(np.abs(strip.bounds[1]))
    assert near < 5.0
    assert fp.no_place(_plan(strip, {**RM, "setback_front_max_ft": 12}, stalls=0), _owed(SOUTH))
    # Laid along the street the same strip is a place.
    assert not fp.no_place(_plan(box(60, 2, 144, 40), {**RM, "setback_front_max_ft": 12}, stalls=0), _owed(SOUTH))


# --- the answer -----------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _S:
    facts: object = dataclasses.field(default_factory=lambda: facts(front_max_settled=True))
    rules: object = dataclasses.field(default_factory=lambda: rules(**RM))
    envelope: object = None
    lot: object = None
    screening: object = None
    signed: object = None
    design: object = dataclasses.field(default_factory=lambda: SimpleNamespace(key="pod"))
    forms: object = None
    front_max_proven: bool = False
    front_max_failed: int = 0


@pytest.mark.parametrize(
    ("tried", "none", "red"),
    [
        (fp.Tried(), True, True),  # no place: proven
        (fp.Tried(), False, False),  # nothing tried, and there is a place
        (fp.Tried(failed=3), False, True),  # tried, every one failed
        (fp.Tried(failed=3, stood=1), False, False),  # one held only by a question
    ],
)
def test_a_miss_is_open_unless_proven(monkeypatch, tried, none, red) -> None:
    monkeypatch.setattr(quadfit, "_front_max_failed", lambda s: True)
    monkeypatch.setattr(quadfit, "_front_max_edges", lambda s: "edges")
    monkeypatch.setattr(quadfit, "_front_max_chains", lambda e: ())
    monkeypatch.setattr(fp, "owed_streets", lambda *a, **k: None)
    monkeypatch.setattr(fp, "no_place", lambda *a, **k: none)
    assert quadfit._front_max_proven(_S(), None, tried) is red
    # Once proven, a later step that measures the drawing again keeps it.
    assert quadfit._front_max_proven(_S(front_max_proven=True), None, tried)


def _missed(rule, **kw):
    lot = facts(
        front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True, front_max_reach=(True,),
        front_max_settled=True, **kw,
    )
    got = run(lot, rules(**rule))
    assert check(got, FRONT_MAX).verdict is Verdict.fails and got.colour is Colour.red
    return got


@pytest.mark.parametrize("rule", [RM, CE])
def test_an_open_miss_is_yellow_never_green(rule) -> None:
    red = _missed(rule)
    got = quadfit.front_max_held(_S(screening=red, signed=red))
    for x in (got.screening, got.signed):
        assert x.colour is Colour.yellow and x.triage is Triage.unknown and not x.binds
        assert check(x, FRONT_MAX) is None and FRONT_MAX in x.unchecked
        assert fp.UNTRIED in {f.code for f in x.flags} and fp.REASON in x.reasons
    # A proven miss, and a plan that failed something else too, stay RED.
    proven = _S(screening=red, signed=red, front_max_proven=True)
    assert quadfit.front_max_held(proven) is proven
    # A street the code leaves in doubt is not this rule's.
    doubt = _S(facts(front_max_settled=False), screening=red, signed=red)
    assert quadfit.front_max_held(doubt) is doubt
    other = dataclasses.replace(red, binds=(*red.binds, dataclasses.replace(red.binds[0], check="fit_ft")))
    both = _S(screening=red, signed=other)
    assert quadfit.front_max_held(both) is both


STREETS = ((True, 60.0, 60.0, 0.0), (True, 60.0, 60.0, 0.0))


@pytest.mark.parametrize(
    ("which", "kw", "named"),
    [
        ("every", {}, True),
        ("one", {}, True),
        ("corner_every", {"front_max_corner": True}, True),
        # A through lot whose streets no map ranks, and one it does.
        ("corner_every", {}, False),
        ("corner_every", {"front_max_highest": (True, False)}, True),
        # Two fronts, one of them the code's.
        ("front", {}, False),
        ("named_front", {"front_max_streets": (STREETS[0], (False, 60.0, 60.0, 0.0))}, True),
        # Nothing says which street, or whether the maximum reaches the lot.
        (None, {}, False),
        ("conditional", {}, False),
    ],
)
def test_a_miss_is_ours_to_prove_only_where_the_code_names_the_street(which, kw, named) -> None:
    rule = {"setback_front_max_ft": 20, **({} if which is None else {"setback_front_max_streets": which})}
    lot = facts(**{"front_max_streets": STREETS, "front_max_tried": True, **kw})
    assert fp.settled(rules(**rule), lot) is named
    # Nor where it measures to a door or a share of the building's ground.
    assert not fp.settled(rules(**rule, setback_front_max_measure="primary_entrance"), lot)


def test_a_named_street_missed_untried_is_yellow_outside_the_transit_zones() -> None:
    rule = {"setback_front_max_ft": 10, "setback_front_max_streets": "every"}
    lot = facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True)
    red = run(lot, rules(**rule))
    assert red.colour is Colour.red
    got = quadfit.front_max_held(_S(lot, rules(**rule), screening=red, signed=red))
    assert got.signed.colour is Colour.yellow
    left = rules(**rule, setback_front_max_measure="structure_share")
    same = _S(lot, left, screening=red, signed=red)
    assert quadfit.front_max_held(same) is same


def test_a_fail_at_the_spot_the_maximum_rules_out_does_not_keep_it_red() -> None:
    """1N1E22DA 12300: drawn 178 ft back, its steps 2.5 in over the cap there."""
    red = _missed(RM)
    more = [dataclasses.replace(red.binds[0], check=c) for c in ("foundation_steps_cap", "fire_access_ft")]
    steps = dataclasses.replace(red, binds=(*red.binds, *more), reasons=(*red.reasons, "FOUNDATION_STEPS_CAP"))
    # The unsigned reading asks no maximum, and shows the same drawing's steps.
    drawn = dataclasses.replace(red, binds=tuple(more[:1]), reasons=("FOUNDATION_STEPS_CAP",))
    both = quadfit.front_max_held(_S(screening=drawn, signed=steps))
    assert both.screening.colour is not Colour.red and not both.screening.binds
    got = both.signed
    assert got.colour is Colour.yellow and not got.binds and "FOUNDATION_STEPS_CAP" not in got.reasons
    assert {FRONT_MAX, "foundation_steps_cap", "fire_access_ft"} <= set(got.unchecked)
    # The same fails on a plan within the maximum are its own.
    here = dataclasses.replace(red, binds=tuple(more))
    alone = _S(screening=here, signed=here)
    assert quadfit.front_max_held(alone) is alone


def test_the_miss_is_held_only_after_every_other_try() -> None:
    """The tries that ask a RED plan alone (the building turned) see it RED."""
    from flats.designs.model import Orientation, Plat
    from flats.ingest.turned import worth_turning

    red = _missed(RM)
    size = SimpleNamespace(width_ft=80.0, depth_ft=25.0)
    s = SimpleNamespace(
        screening=red, signed=red, rules=rules(**RM),
        fit=SimpleNamespace(orientation=Orientation.width_facing, slack_ft=5.0),
        design=SimpleNamespace(key="pod", footprint=size, entrance=None, plat=Plat.one_lot),
    )
    assert worth_turning(s) is Orientation.depth_facing
    # Stood at the owed street and YELLOW there, it is still asked: it was RED
    # as first drawn.
    s.screening = s.signed = quadfit.front_max_held(_S(screening=red, signed=red)).signed
    assert worth_turning(s) is None
    s.front_moved = True
    assert worth_turning(s) is Orientation.depth_facing


# --- standing the building at the owed street (part B) ----------------------------


def test_each_owed_street_is_named_by_itself() -> None:
    got = fp.Owed((np.array([[*SOUTH, 5.0]]), np.array([[*EAST, 0.0]])), True, (0.0, 1.0)).each(20.0)
    assert [lines for lines, _ in got] == [(SOUTH,), (EAST,)]
    # The strip the street takes and the reading's own slack are added.
    assert got[0][1] - got[1][1] == pytest.approx(4.0)
    assert got[1][1] >= 20.0 + 1.0 + fp.LISTED_FT


def test_a_listing_left_unfinished_proves_nothing() -> None:
    assert fp.Tried(failed=5).proven
    assert not fp.Tried(failed=5, short=True).proven


@pytest.fixture
def _place(monkeypatch):
    """:func:`quadfit.front_max_placed` on a RED miss, its search ``find``."""
    red = _missed(RM)

    def go(find, *, failed=True, **screens):
        monkeypatch.setattr(quadfit, "_front_max_failed", lambda s: failed)
        monkeypatch.setattr(quadfit, "_front_max_edges", lambda s: "edges")
        monkeypatch.setattr(quadfit, "_front_max_chains", lambda e: ())
        monkeypatch.setattr(quadfit, "cap_inputs", lambda s: {})
        monkeypatch.setattr(fp, "owed_streets", lambda *a, **k: _owed(SOUTH, EAST))
        monkeypatch.setattr(quadfit, "stood_elsewhere", find)
        s = _P(facts=facts(front_max_settled=True), rules=rules(**RM), screening=screens.get("screening", red),
               signed=screens.get("signed", red))
        return s, quadfit.front_max_placed(
            s, "lot", "fitter", None, rules=s.rules, policy=None, relief=None, step_deg=1.0, roads=None
        )

    return go


@dataclasses.dataclass(frozen=True)
class _P(_S):
    fit: object = "fit"
    drawing: object = dataclasses.field(default_factory=lambda: {"building": "first"})
    screened_on: object = None
    front_moved: bool = False


def test_a_place_that_passes_at_the_owed_street_is_taken(_place) -> None:
    asked = []

    def find(s, *a, toward, court_anywhere, **k):
        asked.append(toward[0])
        # The court is listed wherever it stands: its yard is read on the plan.
        assert court_anywhere
        return dataclasses.replace(s, drawing={"building": "second"}) if toward[0] == (EAST,) else None

    s, got = _place(find)
    assert asked == [(SOUTH,), (EAST,)]
    assert got.drawing == {"building": "second"} and got.front_moved


def test_a_place_held_only_on_a_question_is_kept_yellow(_place) -> None:
    seen_at = SimpleNamespace(binds=(), colour=Colour.yellow)

    def find(s, *a, seen, **k):
        seen.append(dataclasses.replace(s, drawing={"building": "asked"}, screening=seen_at, signed=seen_at))

    _, got = _place(find)
    assert got.drawing == {"building": "asked"} and got.front_moved


@pytest.mark.parametrize("cut", [False, True])
def test_every_place_failing_proves_the_miss(_place, cut) -> None:
    bad = SimpleNamespace(binds=(SimpleNamespace(check="wall_opening_gap_ft"),), colour=Colour.red)

    def find(s, *a, seen, **k):
        seen.extend([dataclasses.replace(s, screening=bad, signed=bad), *([None] if cut else [])])

    s, got = _place(find)
    # Kept as first drawn; still open where the listing was cut short.
    assert got.drawing == s.drawing and not got.front_moved
    assert got.front_max_proven is not cut
    assert bool(got.front_max_failed) is cut


def test_a_plan_that_failed_something_else_is_not_moved(_place) -> None:
    red = _missed(RM)
    other = dataclasses.replace(red, binds=(*red.binds, dataclasses.replace(red.binds[0], check="fit_ft")))
    s, got = _place(lambda *a, **k: pytest.fail("searched"), signed=other)
    assert got is s


def _asking(*codes: str):
    """A YELLOW reading held on ``codes`` alone, the maximum's own first."""
    from flats.score import flags as flag_plan

    flags = tuple(SimpleNamespace(code=c, key="@" + flag_plan.SEP + quadfit.FRONT_MAX, severity=3, bounds=None) for c in codes)
    return SimpleNamespace(binds=(), colour=Colour.yellow, flags=flags, unchecked=())


@pytest.mark.parametrize("code", ["MEASURE-FRONT-MAX-STREET", "MEASURE-TOLERANCE"])
def test_a_plan_the_maximum_only_asks_of_is_searched_too(_place, monkeypatch, code) -> None:
    """1N2E22AD-03800 (0.4 ft past the maximum and its allowance) and
    1N2E19DA-03600 (turned 45 degrees just): moved to a place that clears it,
    and left alone, unproven, where none does (FOLLOWUPS 374)."""
    ask = _asking(code)
    monkeypatch.setattr(quadfit.flag_plan, "severity_of", lambda f, reg=None: f.severity)
    s, got = _place(lambda s, *a, **k: dataclasses.replace(s, drawing={"building": "second"}), failed=False, screening=ask, signed=ask)
    assert got.drawing == {"building": "second"} and got.front_moved


def test_a_plan_the_maximum_only_asks_of_is_never_proven_or_held_elsewhere(_place, monkeypatch) -> None:
    ask = _asking("MEASURE-FRONT-MAX-STREET")
    monkeypatch.setattr(quadfit.flag_plan, "severity_of", lambda f, reg=None: f.severity)
    bad = SimpleNamespace(binds=(SimpleNamespace(check="wall_opening_gap_ft"),), colour=Colour.red)
    for seen_at in (bad, SimpleNamespace(binds=(), colour=Colour.yellow)):

        def find(s, *a, seen, **k):
            seen.append(dataclasses.replace(s, drawing={"building": "asked"}, screening=seen_at, signed=seen_at))

        s, got = _place(find, failed=False, screening=ask, signed=ask)
        assert got is s


def test_a_plan_asked_something_else_too_is_not_moved_for_the_maximum(_place, monkeypatch) -> None:
    monkeypatch.setattr(quadfit.flag_plan, "severity_of", lambda f, reg=None: f.severity)
    ask = _asking("MEASURE-FRONT-MAX-STREET", "MEASURE-FIRE-ROUTE")
    s, got = _place(lambda *a, **k: pytest.fail("searched"), failed=False, screening=ask, signed=ask)
    assert got is s


def test_a_very_big_lot_is_not_searched(_place, monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "FRONT_MAX_PLACED_ACRES", 0.0)
    s, got = _place(lambda *a, **k: pytest.fail("searched"))
    assert got is s


def test_toward_a_street_the_building_stands_along_it_or_end_on() -> None:
    """The street itself decides the angles, not the lot's other streets."""
    from flats.ingest import wall_openings

    grids = [SimpleNamespace(angle_deg=float(a)) for a in range(0, 180, 5)]
    s = SimpleNamespace(fit=SimpleNamespace(angle_deg=37.0))
    short_stub = (0.0, 0.0, 10.0, 10.0)
    got = wall_openings._toward_angles(s, SimpleNamespace(grids=grids), (short_stub, SOUTH))
    assert got == [0.0, 90.0, 5.0]
    s.fit.angle_deg = 90.0
    assert wall_openings._toward_angles(s, SimpleNamespace(grids=grids), (SOUTH,))[0] == 90.0


@pytest.mark.parametrize("open_turned", [True, False])
def test_a_miss_is_proven_only_both_ways_round(open_turned) -> None:
    from flats.designs.model import Orientation, Plat
    from flats.ingest.turned import turned_checked

    @dataclasses.dataclass(frozen=True)
    class Plan(_S):
        fit: object = dataclasses.field(
            default_factory=lambda: SimpleNamespace(orientation=Orientation.width_facing, slack_ft=5.0)
        )

    red = _missed(RM)
    size = SimpleNamespace(width_ft=80.0, depth_ft=25.0)
    design = SimpleNamespace(id="pod", key="pod", footprint=size, entrance=None, plat=Plat.one_lot)
    first = Plan(screening=red, signed=red, rules=rules(**RM), design=design, front_max_proven=True)
    other = dataclasses.replace(first, front_max_proven=not open_turned)
    got = [first]
    (out,) = turned_checked("lot", [design], got, again=lambda d: pytest.fail("still RED"), first=lambda d: [other])
    assert out.front_max_proven is not open_turned and got == [first]


def test_a_missed_minimum_density_beside_it_does_not_keep_it_red() -> None:
    """1S2E09BA-05700: a minimum density missed is only ever a closer look
    (:func:`flats.score.screen._soft_floor`), so the pair is held as the
    maximum alone is."""
    lot = facts(
        front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True, front_max_reach=(True,),
        front_max_settled=True,
    )
    red = run(lot, rules(min_density_du_per_acre=5000.0, **RM))
    assert red.colour is Colour.red
    assert "min_density_du_per_acre" in {c.check for c in red.checks if c.verdict is Verdict.fails}
    got = quadfit.front_max_held(_S(screening=red, signed=red)).signed
    assert got.colour is Colour.yellow and fp.UNTRIED in {f.code for f in got.flags}
    assert check(got, "min_density_du_per_acre").verdict is Verdict.fails


def test_the_same_ground_is_swept_once_and_other_ground_afresh(monkeypatch) -> None:
    """32E05D 00209 swept one ground for each of thousands of plans (rel35)."""
    from flats.fit.searches import Searches

    swept = []
    real = fp._nowhere
    monkeypatch.setattr(fp, "_nowhere", lambda *a: swept.append(a) or real(*a))
    held = Searches()

    def plan(env, rule=RM, *, stalls: int = 4):
        s = _plan(env, rule, stalls=stalls)
        s.lot.searches = held
        return s

    near, far = box(10, 10, 190, 190), box(10, 40, 190, 190)
    for _ in range(3):
        assert not fp.no_place(plan(near), _owed(SOUTH)) and fp.no_place(plan(far), _owed(SOUTH))
    assert len(swept) == 2
    # Each thing the answer rests on asks again.
    fp.no_place(plan(near), _owed(EAST))
    fp.no_place(plan(near), _owed(SOUTH, EAST))
    fp.no_place(plan(near), _owed(SOUTH, EAST, every=False))
    fp.no_place(plan(near, {**RM, "setback_front_max_ft": 12}), _owed(SOUTH))
    fp.no_place(plan(near, {**RM, "setback_front_max_facade_pct": 60}), _owed(SOUTH))
    fp.no_place(plan(near, stalls=0), _owed(SOUTH))
    fp.no_place(plan(near), _owed(SOUTH), far)
    assert len(swept) == 9
