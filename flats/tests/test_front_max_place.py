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
from flats.score.screen import FRONT_MAX, TRANSIT_ELSE_ONE, TRANSIT_OR_DISTRICT_SETTLED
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


# --- the screen -----------------------------------------------------------------


@pytest.mark.parametrize("rule", [RM, CE])
def test_an_unproven_miss_is_held_and_a_proven_one_fails(rule) -> None:
    def go(unproven: bool, near: float = 60.0):
        lot = facts(
            front_max_streets=((True, near, near, 0.0),), front_max_tried=True, front_max_reach=(True,),
            front_max_settled=True, front_max_unproven=unproven,
        )
        return run(lot, rules(**rule))

    red, held, near = go(False), go(True), go(True, 8.0)
    assert check(red, FRONT_MAX).verdict is Verdict.fails and red.colour is Colour.red
    assert check(held, FRONT_MAX) is None and held.colour is Colour.yellow
    assert "MEASURE-FRONT-MAX-UNTRIED" in {f.code for f in held.flags}
    # A building that meets it passes, whatever was held before it moved.
    assert check(near, FRONT_MAX).verdict is Verdict.passes and near.colour is Colour.green


@dataclasses.dataclass(frozen=True)
class _S:
    facts: object
    rules: object = None
    envelope: object = None
    lot: object = None


@pytest.mark.parametrize(
    ("tried", "none", "red"),
    [
        (fp.Tried(), True, True),  # no place: proven
        (fp.Tried(), False, False),  # nothing tried, and there is a place
        (fp.Tried(failed=3), False, True),  # tried, every one failed
        (fp.Tried(failed=3, stood=1), False, False),  # one held only by a question
    ],
)
def test_the_miss_stays_red_only_where_proven(monkeypatch, tried, none, red) -> None:
    monkeypatch.setattr(quadfit, "_front_max_failed", lambda s: True)
    monkeypatch.setattr(quadfit, "_front_max_edges", lambda s: "edges")
    monkeypatch.setattr(quadfit, "_front_max_chains", lambda e: ())
    monkeypatch.setattr(quadfit, "_front_max_screened", lambda s, **k: s)
    monkeypatch.setattr(fp, "owed_streets", lambda *a, **k: None)
    monkeypatch.setattr(fp, "no_place", lambda *a, **k: none)
    s = _S(facts(front_max_settled=True))
    got = quadfit._front_max_held(s, None, tried, policy=None, relief=None)
    assert got.facts.front_max_unproven is not red


def test_a_miss_the_code_does_not_settle_is_left_as_it_was() -> None:
    s = _S(facts(front_max_settled=False))
    assert quadfit._front_max_held(s, None, fp.Tried(), policy=None, relief=None) is s
