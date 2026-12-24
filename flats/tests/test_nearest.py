"""The bulk street-distance questions give the answers asking one window at a
time does, to the last bit (FOLLOWUPS 289): :mod:`flats.fit.nearest`, and the
choice :func:`flats.fit.draw._place` makes with it."""

from __future__ import annotations

import numpy as np
import pytest

from flats.fit import nearest
from flats.fit.draw import _near_tie, _Windows


def _every(x0, y0, x1, y1, pts):
    """Every box to every point."""
    dx = np.maximum(np.maximum(x0[:, None] - pts[:, 0], 0.0), pts[:, 0] - x1[:, None])
    dy = np.maximum(np.maximum(y0[:, None] - pts[:, 1], 0.0), pts[:, 1] - y1[:, None])
    return np.hypot(dx, dy).min(axis=1)


def _along(*ends: tuple[float, float], n: int = 90) -> np.ndarray:
    (ax, ay), (bx, by) = ends
    t = np.linspace(0.0, 1.0, n)
    return np.column_stack((ax + (bx - ax) * t, ay + (by - ay) * t))


X, Y = 7_654_321.0, 654_321.0
FLUSH = _along((X - 20, Y - 3), (X + 180, Y - 3))
SKEWED = _along((X - 20, Y - 11), (X + 180, Y + 30))
FAR_OFF = _along((X - 900, Y + 700), (X + 400, Y + 760), n=650)


@pytest.mark.parametrize("pts", [FLUSH, SKEWED, FAR_OFF, FLUSH[:1], np.concatenate([FLUSH, SKEWED, FAR_OFF])])
@pytest.mark.parametrize("spread_ft", [150, 6000])
def test_distances_are_the_least_hypot_to_the_last_bit(pts, spread_ft):
    """On state-plane coordinates, where a flush box is as near to many
    points: boxes crowded enough to be read a tile at a time, and scattered."""
    rng = np.random.default_rng(289)
    x0 = X + 0.5 * rng.integers(0, 2 * spread_ft, 9000)
    y0 = Y + 0.5 * rng.integers(0, 2 * spread_ft, 9000)
    x1, y1 = x0 + 76.33, y0 + 35.0
    assert np.array_equal(nearest.box_distance(x0, y0, x1, y1, pts), _every(x0, y0, x1, y1, pts))


def test_distances_do_not_need_boxes_of_one_size(monkeypatch):
    rng = np.random.default_rng(7)
    x0, y0 = rng.uniform(0, 40, 5000), rng.uniform(0, 40, 5000)
    x1, y1 = x0 + rng.uniform(1, 90, 5000), y0 + rng.uniform(1, 90, 5000)
    pts = rng.uniform(-300, 300, (137, 2))
    want = _every(x0, y0, x1, y1, pts)
    assert np.array_equal(nearest.box_distance(x0, y0, x1, y1, pts), want)
    monkeypatch.setattr(nearest, "BLOCK_CELLS", 100)
    assert np.array_equal(nearest.box_distance(x0, y0, x1, y1, pts), want)


@pytest.mark.parametrize("seed", range(6))
def test_a_tile_leaves_out_only_points_nearer_to_none_of_its_boxes(seed, monkeypatch):
    """rel29-speed: a lattice of windows inside a ring of streets, some flush
    with it and some not, at three sizes of tile and of block."""
    rng = np.random.default_rng(seed)
    turn = [0.0, 0.0, 0.003, 0.4, 1.1, np.pi / 4][seed]
    at = [(-30, -20), (330, -20), (330, 260), (120, 300), (-30, 260), (-30, -20)]
    ends = [(X + x * np.cos(turn) - y * np.sin(turn), Y + x * np.sin(turn) + y * np.cos(turn)) for x, y in at]
    pts = np.concatenate([_along(a, b, n=150) for a, b in zip(ends[:-1], ends[1:])])
    pts = pts[: [None, 300, None, 450, None, 150][seed]]
    x0, y0 = (g.ravel() for g in np.meshgrid(X + 0.5 * np.arange(400), Y + 0.5 * np.arange(320)))
    some = rng.random(len(x0)) < [1.0, 0.4, 0.1, 0.4, 0.2, 0.1][seed]
    x0, y0 = x0[some][:30_000], y0[some][:30_000]
    x1, y1 = x0 + 76.33, y0 + 35.0
    want = np.concatenate([_every(x0[i:i + 2000], y0[i:i + 2000], x1[i:i + 2000], y1[i:i + 2000], pts)
                           for i in range(0, len(x0), 2000)])
    assert np.array_equal(nearest.box_distance(x0, y0, x1, y1, pts), want)
    for tiles in ((8.0,), (32.0, 4.0, 2.0)):
        monkeypatch.setattr(nearest, "TILES_FT", tiles)
        monkeypatch.setattr(nearest, "BLOCK_CELLS", 3000)
        assert np.array_equal(nearest.box_distance(x0, y0, x1, y1, pts), want)


def test_no_boxes_have_no_distances():
    none = np.zeros(0)
    assert len(nearest.box_distance(none, none, none, none, FLUSH)) == 0


def test_a_figure_is_worked_out_once_for_each_place_asked():
    asked = []

    def ask(at):
        asked.extend(at.tolist())
        return at * 2.0

    got = nearest.Asked(10, ask)
    assert got(np.array([3, 5])).tolist() == [6.0, 10.0]
    assert got(np.array([5, 1, 3])).tolist() == [10.0, 2.0, 6.0]
    assert sorted(asked) == [1, 3, 5]


def test_the_first_to_stand_in_each_group():
    rng = np.random.default_rng(11)
    for share in (0.0, 0.01, 0.3, 1.0):
        groups = rng.integers(0, 25, 2000)
        one, two = rng.random(2000) < 0.9, rng.random(2000) < share
        want = [
            next((i for i in np.nonzero(groups == g)[0] if one[i] and two[i]), None) for g in range(25)
        ]
        got = nearest.first_in_each(groups, (lambda at: ~one[at], lambda at: ~two[at]))
        assert got.tolist() == sorted(i for i in want if i is not None)
    assert not len(nearest.first_in_each(np.zeros(0, dtype=int), ()))


def test_the_window_chosen_is_the_one_ranking_every_window_chooses():
    """:meth:`flats.fit.draw._Windows.nearest` works out a window's tie-breaks
    only where it is near enough to be chosen; ranking them all says the same."""
    rng = np.random.default_rng(5)
    none_left = 0
    for trial in range(300):
        n = int(rng.integers(1, 900))
        dist = rng.integers(0, 60, n) * 0.25
        spread, court = rng.integers(0, 4, n) * 1.0, rng.integers(0, 4, n) * 1.0
        out = [rng.random(n) < share for share in rng.choice([0.0, 0.4, 0.97, 1.0], 2)]
        windows = object.__new__(_Windows)
        windows.res = 0.5
        windows.court_ft = nearest.Asked(n, court.__getitem__)
        windows._each = [nearest.Asked(n, spread.__getitem__)]
        got = windows.nearest(dist, [nearest.Asked(n, bad.__getitem__, bool) for bad in out])
        ranked = _near_tie(np.where(out[0] | out[1], np.inf, dist), 0.5)
        best = int(np.lexsort((-court, spread, ranked))[0])
        if np.isfinite(ranked[best]):
            assert got == best
        else:
            none_left += 1
            assert got is None
    assert 0 < none_left < 300
