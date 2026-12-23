"""A near miss measured again on a finer grid (FOLLOWUPS 334).

The half-foot grid rounds several lengths of one fit against the lot, so a lot
that holds the plan could be called up to a foot and a half short of it, and
RED. These tests hold where that comes from, that the finer grid is asked only
of a near miss, that it still rounds against the lot, and that what is drawn is
the finer grid's own plan."""

from __future__ import annotations

import dataclasses
import json
import math

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import Polygon, box  # noqa: E402

from flats.fit.finer import FINE_FT, WITHIN_FT  # noqa: E402
from flats.fit.raster import GRID_FT  # noqa: E402
from flats.fit.rectangle import Fitter  # noqa: E402
from flats.fit.searches import Searches  # noqa: E402
from flats.ingest import quadfit as q  # noqa: E402
from flats.ingest.quadfit import CheckVerdict, lot_from_row, screen_lot  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.tests.test_fire import X0, Y0, bridge_row, pod  # noqa: E402
from flats.tests.test_quadfit_bridge import corpus, policies  # noqa: E402, F401  (fixtures)

pytestmark = pytest.mark.unit


def test_three_roundings_stack_on_one_depth() -> None:
    # A room 40 ft wide whose front line stands behind a corner of the envelope
    # (the grid's lines start at the corner), with the court's run past the
    # envelope to the rear lot line. Every length is just over a whole cell.
    front, room, run = 0.05, 30.05, 14.05
    env = box(0, front, 40, front + room).union(box(-20, 0, 0, front + room))
    ground = env.union(box(-20, front, 40, front + room + run))
    exact = room
    miss = {}
    for res in (GRID_FT, FINE_FT):
        fitter = Fitter(env.intersection(box(-1, -1, 41, 99)), (0.0,), res=res, ground=ground)
        got, _ = fitter._best(39.5, over_ft=run)
        assert got <= exact + 1e-6
        miss[res] = exact - got
    assert miss[GRID_FT] > 2 * GRID_FT
    assert miss[FINE_FT] <= 3 * FINE_FT


def test_no_grid_finds_more_room_than_the_ground_has() -> None:
    for turn in (0.0, 7.0, 33.0):
        env = shapely.affinity.rotate(box(0, 0, 60.3, 47.7), turn, origin=(0, 0))
        fitter = Fitter(env, (turn,), res=FINE_FT)
        got, grid = fitter._best(60.0)
        assert 47.7 - 2 * FINE_FT <= got <= 47.7 + 1e-6
        stood = fitter.fit(60.0, got, allow_flip=False).placement
        assert env.buffer(1e-3).contains(stood)


def test_a_search_is_not_shared_between_two_sizes_of_cell() -> None:
    held, env = Searches(), box(0, 0, 60, 60)
    coarse, fine = held.fitter(env, (0.0,), None), held.fitter(env, (0.0,), None, res=FINE_FT)
    assert (coarse.res, fine.res) == (GRID_FT, FINE_FT)
    assert held.fitter(env, (0.0,), None) is coarse
    assert held.fitter(env, (0.0,), None, res=FINE_FT) is fine


def _deep(d: float, step: float = 0.0) -> dict[str, object]:
    """:func:`flats.tests.test_fire.tight_row`, ``d`` ft deep, its envelope
    standing ``step`` ft further out at one front and one rear corner, which
    is where the grid's lines then start."""
    edges = [
        [X0, Y0, X0 + 80, Y0, "F"],
        [X0 + 80, Y0, X0 + 80, Y0 + d, "S"],
        [X0 + 80, Y0 + d, X0, Y0 + d, "R"],
        [X0, Y0 + d, X0, Y0, "S"],
    ]
    return bridge_row(
        edges_json=json.dumps(edges),
        lot_depth_ft=d,
        area_sqft=80 * d,
        wkb=shapely.to_wkb(
            box(X0 + 5, Y0 + 10, X0 + 75, Y0 + d - 5)
            .union(box(X0 + 5, Y0 + 10 - step, X0 + 10, Y0 + 12))
            .union(box(X0 + 70, Y0 + d - 7, X0 + 75, Y0 + d - 5 + step))
        ),
        lot_wkb=shapely.to_wkb(box(X0, Y0, X0 + 80, Y0 + d)),
    )


def _screened(corpus, policies, d: float, step: float = 0.0):  # noqa: F811
    lot = lot_from_row(_deep(d, step), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return s


def _short(s) -> float:
    return next(c.shortfall for c in s.signed.checks if c.check == "fit_ft")


def _coarse_only(monkeypatch) -> None:
    monkeypatch.setattr(q, "_near_miss", lambda s: False)


def test_a_near_miss_the_finer_grid_fits_is_drawn_on_it(corpus, policies, monkeypatch) -> None:  # noqa: F811
    # 89 ft holds the plan, so this lot is a quarter of a foot short, inside the
    # fit's half foot. The half-foot grid calls it a whole foot short.
    deep, step = 88.75, 0.15
    with monkeypatch.context() as m:
        _coarse_only(m)
        coarse = _screened(corpus, policies, deep, step)
    assert _short(coarse) == 1.0 and coarse.signed.colour is Colour.red
    s = _screened(corpus, policies, deep, step)
    assert 0.25 <= _short(s) <= 0.5
    assert s.signed.colour is not Colour.red
    drawn = s.drawing
    assert drawn and drawn["fits"]
    lot = box(X0, Y0, X0 + 80, Y0 + deep)
    for part in ("building", "court", "lane"):
        for x, y in drawn[part]:
            assert lot.distance(shapely.Point(x, y)) <= 0.5 + 0.1  # the fit's allowance, and the ring's rounding
    assert s.envelope.geom.buffer(0.1).contains(Polygon(drawn["building"]))


def test_a_lot_that_fits_or_misses_by_far_is_never_measured_twice(corpus, policies, monkeypatch) -> None:  # noqa: F811
    asked = []
    real = q._aisle_on

    def spy(*args, res=GRID_FT, **kw):
        asked.append(res)
        return real(*args, res=res, **kw)

    monkeypatch.setattr(q, "_aisle_on", spy)
    for d in (120.0, 70.0):
        _screened(corpus, policies, d)
    assert asked and set(asked) == {GRID_FT}


def test_only_the_fit_makes_a_near_miss(corpus, policies, monkeypatch) -> None:  # noqa: F811
    _coarse_only(monkeypatch)
    s = _screened(corpus, policies, 87.0)
    monkeypatch.undo()
    fit = next(c for c in s.signed.checks if c.check == "fit_ft")
    assert fit.verdict is CheckVerdict.fails

    def with_checks(*checks):
        return dataclasses.replace(s, signed=dataclasses.replace(s.signed, checks=checks))

    near = dataclasses.replace(fit, slack=-1.5)
    far = dataclasses.replace(fit, slack=-(WITHIN_FT + 0.01))
    other = dataclasses.replace(near, check="coverage_pct")
    assert q._near_miss(with_checks(near))
    assert q._near_miss(with_checks(dataclasses.replace(near, check="steep_ground")))
    assert not q._near_miss(with_checks(far))
    assert not q._near_miss(with_checks(near, other))
    assert not q._near_miss(with_checks(dataclasses.replace(near, verdict=CheckVerdict.tolerated)))
    assert math.isclose(FINE_FT * 4, GRID_FT)
