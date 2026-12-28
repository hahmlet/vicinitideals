"""Two facing rows of stalls on one aisle behind the building (FOLLOWUPS 282).

These hold that the two-row court is the screen's last try and never a
weaker answer: a lot RED only because one long row does not fit, and deep
enough for the second row, is no longer RED; a lot too shallow for two rows
stays RED on its one-row plan; a GREEN lot is never screened again; and a
two-row court the car was never searched in is never kept.
"""

from __future__ import annotations

import dataclasses
import json
import math

import pytest

shapely = pytest.importorskip("shapely")

from flats.designs.model import load_catalog  # noqa: E402
from flats.fit.two_rows import TwoRowCourt, hardest_first, parked_pose  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    TWO_ROWS_READ,
    lot_from_row,
    screen_lot,
    two_rows_drawn,
    two_rows_kept,
)
from flats.score import flags as flag_plan  # noqa: E402
from flats.score import two_rows  # noqa: E402
from flats.score.paper import Across, court_across, court_depth, two_rows_narrower  # noqa: E402
from flats.score.screen import TWO_ROW_COURT  # noqa: E402
from flats.score.turns import AS_DRAWN, LEVERS, UNSEARCHED, Fix  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    X0,
    Y0,
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
    row,
)

pytestmark = pytest.mark.unit

CANBY = "or/clackamas/canby"
CANBY_SHAPE = "5+3|8.5|18|24|20|5"


def _pod():
    return load_catalog().active()[0]


def _lot(corpus, jurisdiction: str, zone: str, w: float, d: float):  # noqa: F811
    edges = [
        [X0, Y0, X0 + w, Y0, "F"],
        [X0 + w, Y0, X0 + w, Y0 + d, "S"],
        [X0 + w, Y0 + d, X0, Y0 + d, "R"],
        [X0, Y0 + d, X0, Y0, "S"],
    ]
    r = row(
        jurisdiction=jurisdiction.rsplit("/", 1)[-1],
        zone=zone,
        area_sqft=w * d,
        frontage_ft=w,
        lot_width_ft=w,
        lot_depth_ft=d,
        edges_json=json.dumps(edges),
        lot_wkb=shapely.to_wkb(shapely.box(X0, Y0, X0 + w, Y0 + d)),
    )
    return lot_from_row(r, corpus.layers)


@pytest.fixture
def usable_as_drawn(monkeypatch):
    """Canby's two-row court as a car uses it as drawn: the screen's logic
    under test, whatever the ledger's own search answered."""
    monkeypatch.setitem(two_rows._LEDGER, CANBY_SHAPE, dict.fromkeys(LEVERS, 0.0))


def _screen(corpus, policies, jurisdiction, zone, w, d, *, on: bool, monkeypatch):  # noqa: F811
    monkeypatch.setattr(quadfit, "TWO_ROWS", on)
    (s,) = screen_lot(
        _lot(corpus, jurisdiction, zone, w, d),
        [_pod()],
        rules=corpus,
        policy=policies[0],
        relief=policies[1],
        step_deg=30.0,
    )
    return s


def _codes(s) -> set[str]:
    return {f.code for x in (s.screening, s.signed) for f in x.flags}


# --- the court ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("stalls", "stall", "lane", "split", "width"),
    [
        (10, 8.5, 12.0, (6, 4), 51.0),  # Molalla: 85 ft in one row
        (8, 8.5, 20.0, (5, 3), 45.5),  # Canby: 68 ft
        (6, 8.0, 12.0, (4, 2), 32.0),  # Estacada: 48 ft
        (4, 9.0, 12.0, (3, 1), 27.0),
        (4, 9.0, 9.0, (3, 1), 27.0),  # (2, 2) is 27 too: a tie goes to the fewer near stalls
        (1, 9.0, 12.0, (1, 0), 9.0),
    ],
)
def test_the_rows_are_split_the_narrowest_way(stalls, stall, lane, split, width) -> None:
    assert two_rows.split(stalls, stall, lane) == split
    assert two_rows.width(*split, stall, lane) == width


def test_a_shape_key_reads_back() -> None:
    shape = two_rows.parse(CANBY_SHAPE)
    assert shape == two_rows.TwoShape(5, 3, 8.5, 18.0, 24.0, 20.0, 5.0)
    assert shape.key == CANBY_SHAPE and shape.stalls == 8


def test_the_narrower_drives_look_takes_two_rows_too(corpus) -> None:  # noqa: F811
    """Portland's 9 ft drive is tried on the two-row court as on the one-row court. The check for a
    lane standing outside its court (FOLLOWUPS 351, 563) read a figure a two-row court has not, and
    stopped the whole lot's screen."""
    from flats.score import turns
    from flats.score.paper import narrow_lane_rules

    assert isinstance(turns.fixes(two_rows.parse(CANBY_SHAPE)), turns.Unsearched)
    rules = corpus.resolve("or/multnomah/portland", "R2.5")
    assert narrow_lane_rules(two_rows.two_row_design(_pod()), rules) is not None


def test_two_rows_stand_half_as_wide_and_a_stall_deeper(corpus) -> None:  # noqa: F811
    pod = _pod()
    rules = corpus.resolve(CANBY, "R-2")
    one, two = court_across(pod, rules, turning=False), court_across(
        two_rows.two_row_design(pod), rules, turning=False
    )
    assert (one.rows, one.stalls, one.width_ft) == (1, 8, 68.0)
    assert (two.rows, two.stalls, two.near, two.width_ft) == (2, 8, 3, 45.5)
    assert two.turn_shape == two_rows.parse(CANBY_SHAPE)
    deep_one = court_depth(pod, rules, fix=AS_DRAWN)[0]
    deep_two = court_depth(two_rows.two_row_design(pod), rules, fix=AS_DRAWN)[0]
    assert deep_two - deep_one == pod.parking.stall_depth_ft
    # The catalog design is untouched: one row.
    assert pod.parking.rows == 1


def test_the_seat_count_reads_the_rows() -> None:
    assert Across(stall_ft=9.0).width_for(5) == 45.0
    two = Across(stall_ft=8.5, lane_ft=20.0, rows=2, fix=Fix(dead_end_ft=3.0))
    assert two.width_for(8) == 45.5 + 3.0
    assert two.width_for(10) == max(6 * 8.5, 4 * 8.5 + 20.0) + 3.0


def test_two_rows_are_tried_only_where_they_stand_narrower(corpus) -> None:  # noqa: F811
    pod = _pod()
    assert two_rows_narrower(pod, corpus.resolve(CANBY, "R-2"))
    # Already two rows: never asked again.
    assert not two_rows_narrower(two_rows.two_row_design(pod), corpus.resolve(CANBY, "R-2"))


def test_an_unread_court_shape_is_unsearched_and_a_failed_one_unusable(monkeypatch) -> None:
    shape = two_rows.parse(CANBY_SHAPE)
    monkeypatch.setattr(two_rows, "_LEDGER", {})
    assert two_rows.fixes(shape) is UNSEARCHED
    monkeypatch.setattr(two_rows, "_LEDGER", {CANBY_SHAPE: dict.fromkeys(LEVERS)})
    assert two_rows.fixes(shape) == ()
    monkeypatch.setattr(
        two_rows, "_LEDGER", {CANBY_SHAPE: {"aisle_ft": 4.0, "stall_ft": None, "dead_end_ft": 6.0}}
    )
    assert set(two_rows.fixes(shape)) == {Fix(aisle_ft=4.0), Fix(dead_end_ft=6.0)}


def test_the_ledger_holds_every_court_the_corpus_draws() -> None:
    missing = sorted(s.key for s in two_rows.corpus_shapes() if two_rows.fixes(s) is UNSEARCHED)
    assert not missing, f"two-row courts the ledger lacks (python -m flats.score.two_rows): {missing}"


# --- the car's court ----------------------------------------------------------


def test_the_near_row_stands_between_the_standoff_and_the_aisle_beside_the_lane() -> None:
    court = TwoRowCourt(far=5, near=3, stall_w_ft=8.5, stall_d_ft=18.0, aisle_ft=24.0, lane_ft=20.0)
    stalls = [court.stall(i) for i in range(court.stalls)]
    for i, a in enumerate(stalls):
        for b in stalls[i + 1 :]:
            assert a.intersection(b).area == pytest.approx(0.0)
    near = stalls[court.far]
    assert near.bounds == pytest.approx((-8.5, 5.0, 0.0, 23.0))
    far = stalls[0]
    assert far.bounds == pytest.approx((11.5, 47.0, 20.0, 65.0))
    # Every other stall is taken while one is used.
    ground = court.ground(court.far)
    for j, other in enumerate(stalls):
        if j != court.far:
            assert ground.intersection(other).area == pytest.approx(0.0)
    # The near row's car faces the building, nose in.
    assert parked_pose(court, court.far).heading == pytest.approx(-math.pi / 2)
    assert hardest_first(court)[:2] == [4, 7]


# --- the screen ---------------------------------------------------------------


def test_a_lot_one_row_misses_fits_two(corpus, policies, monkeypatch, usable_as_drawn) -> None:  # noqa: F811
    # 60 x 200 ft in Canby R-2: eight stalls in one row are 68 ft across,
    # wider than the lot; in two rows 45.5.
    today = _screen(corpus, policies, CANBY, "R-2", 60, 200, on=False, monkeypatch=monkeypatch)
    assert today.signed.colour is flag_plan.Colour.red
    assert any(c.check == "fit_ft" and c.verdict.value == "fail" for c in today.signed.checks)
    got = _screen(corpus, policies, CANBY, "R-2", 60, 200, on=True, monkeypatch=monkeypatch)
    assert got.signed.colour is not flag_plan.Colour.red
    assert got.design.parking.rows == 2
    assert (got.drawing or {}).get("court_kind") == "two_rows"
    assert TWO_ROWS_READ in _codes(got) and TWO_ROW_COURT in got.signed.reasons
    assert not any(c.verdict.value == "fail" for c in got.signed.checks)


def test_a_lot_too_shallow_for_two_rows_stays_red(corpus, policies, monkeypatch, usable_as_drawn) -> None:  # noqa: F811
    got = _screen(corpus, policies, CANBY, "R-2", 60, 150, on=True, monkeypatch=monkeypatch)
    assert got.signed.colour is flag_plan.Colour.red
    assert got.design.parking.rows == 1
    assert (got.drawing or {}).get("court_kind") is None
    assert TWO_ROWS_READ not in _codes(got)


def test_a_green_lot_is_never_screened_again(corpus, policies, monkeypatch, usable_as_drawn) -> None:  # noqa: F811
    asked: list[object] = []
    real = quadfit.two_row_design

    def spy(d):
        asked.append(d)
        return real(d)

    monkeypatch.setattr(quadfit, "two_row_design", spy)
    off = _screen(corpus, policies, CANBY, "R-2", 120, 220, on=False, monkeypatch=monkeypatch)
    got = _screen(corpus, policies, CANBY, "R-2", 120, 220, on=True, monkeypatch=monkeypatch)
    assert got.signed.colour is flag_plan.Colour.green
    assert not asked
    assert got.design.parking.rows == 1
    assert got.signed.colour is off.signed.colour and got.signed.reasons == off.signed.reasons


def test_a_court_the_car_was_never_searched_in_is_never_kept(corpus, policies, monkeypatch) -> None:  # noqa: F811
    for held in ({}, {CANBY_SHAPE: dict.fromkeys(LEVERS)}):
        # Unsearched (the court left unchecked) or searched and unusable.
        monkeypatch.setattr(two_rows, "_LEDGER", held)
        got = _screen(corpus, policies, CANBY, "R-2", 60, 200, on=True, monkeypatch=monkeypatch)
        assert got.signed.colour is flag_plan.Colour.red
        assert got.design.parking.rows == 1


def test_a_kept_court_must_be_drawn_and_driven(corpus, policies, monkeypatch, usable_as_drawn) -> None:  # noqa: F811
    got = _screen(corpus, policies, CANBY, "R-2", 60, 200, on=True, monkeypatch=monkeypatch)
    assert two_rows_drawn(got)
    shape = two_rows.parse(CANBY_SHAPE)
    for across in (
        Across(turn_shape=shape, turns=None, rows=2, lane_ft=20.0),
        Across(turn_shape=shape, turns=False, rows=2, lane_ft=20.0),
        Across(),
    ):
        monkeypatch.setattr(quadfit, "court_across", lambda *a, _x=across, **k: _x)
        assert not two_rows_drawn(got)
        assert two_rows_kept(got, got) is got  # the plan itself, never the alt
    monkeypatch.setattr(quadfit, "court_across", court_across)
    for drawing in (None, {"fits": False, "court": got.drawing["court"]}, {"fits": True, "court": []}):
        assert not two_rows_drawn(dataclasses.replace(got, drawing=drawing))
