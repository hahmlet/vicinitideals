"""The rows a rasterized envelope is held as, against the cell-by-cell reading
they replaced (FOLLOWUPS 289, 2026-12-21).

The replacement changes no answer, so this file holds that reading as its
ruler: every corner tested in turn and every window counted cell by cell, slow
and plain. ``fixtures/fit_cases.json`` is real lots of awkward shapes (flags,
slivers, curved fronts, holes, several parts), the searches the scan asked of
them, and what the code before the change answered.
"""

from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely import affinity

from flats.designs.model import Orientation
from flats.fit import spans
from flats.fit.raster import EDGE_EPS, MIN_PART_SQFT, rasterize_all
from flats.fit.rectangle import Fitter, only_orientation
from flats.fit.spans import Bits, Runs

RES = 0.5
CASES = Path(__file__).parent / "fixtures" / "fit_cases.json"


# --- the ruler -----------------------------------------------------------------


def _corners(part, xs, ys, eps):
    """Which corners stand in ``part``: each row read just above and just below
    its line, a corner in where either reading puts it in or on the edge."""
    out = np.zeros((len(ys), len(xs)), dtype=bool)
    step = float(xs[1] - xs[0])
    rings = [np.asarray(ring.coords)[:, :2] for ring in (part.exterior, *part.interiors)]
    edges = np.concatenate([np.column_stack([c[:-1], c[1:]]) for c in rings])
    x0, y0, x1, y1 = edges[edges[:, 1] != edges[:, 3]].T
    low, high, slope = np.minimum(y0, y1), np.maximum(y0, y1), (x1 - x0) / (y1 - y0)
    for r, line in enumerate(ys):
        for y in (line - eps / 2, line + eps / 2):
            hit = (low <= y) & (y < high)
            at = np.sort(x0[hit] + (y - y0[hit]) * slope[hit])
            for a, b in zip(at[0::2], at[1::2]):
                first = max(0, math.ceil((a - eps / 2 - xs[0]) / step))
                last = min(len(xs), math.floor((b + eps / 2 - xs[0]) / step) + 1)
                out[r, first : max(first, last)] = True
    return out


def _by_corner(part, minx, miny, ncols, nrows, res=RES):
    inside = _corners(part, minx + np.arange(ncols + 1) * res, miny + np.arange(nrows + 1) * res, res * EDGE_EPS)
    return inside[:-1, :-1] & inside[1:, :-1] & inside[:-1, 1:] & inside[1:, 1:]


def _grids_by_corner(envelope, angle, origin, res=RES):
    out = []
    for part in shapely.get_parts(affinity.rotate(envelope, -angle, origin=origin)):
        if part.area < MIN_PART_SQFT:
            continue
        minx, miny, maxx, maxy = part.bounds
        ncols, nrows = max(1, math.ceil((maxx - minx) / res)), max(1, math.ceil((maxy - miny) / res))
        cells = _by_corner(part, minx, miny, ncols, nrows, res)
        if cells.any():
            out.append((minx, miny, cells))
    return out


def _windows(cells, d, w):
    """Which ``d`` x ``w`` windows are all buildable, each one counted."""
    rows, cols = cells.shape
    if d > rows or w > cols:
        return None
    s = np.zeros((rows + 1, cols + 1), dtype=np.int64)
    s[1:, 1:] = cells.cumsum(axis=0).cumsum(axis=1)
    return s[d:, w:] - s[:-d, w:] - s[d:, :-w] + s[:-d, :-w] == d * w


def _fits(cells, d, w):
    got = _windows(cells, d, w)
    return got is not None and bool(got.any())


def _most(fits, limit):
    return max((n for n in range(1, limit + 1) if fits(n)), default=0)


# --- shapes ----------------------------------------------------------------------


def _shapes():
    flag = shapely.box(0, 0, 80, 60).union(shapely.box(0, -70, 16, 1))
    notch = shapely.box(0, 0, 90, 70).difference(shapely.box(40, 30, 200, 200))
    ring = shapely.box(0, 0, 80, 80).difference(shapely.box(30, 35, 50, 45))
    star = shapely.Polygon(
        [((60, 25)[i % 2] * math.cos(math.pi * i / 6), (60, 25)[i % 2] * math.sin(math.pi * i / 6)) for i in range(12)]
    )
    parts = shapely.union_all([shapely.box(0, 0, 50, 40), shapely.box(53, 5, 90, 45), shapely.box(0, -20, 10, -10)])
    return {
        "square": shapely.box(0, 0, 50, 50),
        "off the grid": shapely.box(0, 0, 50.3, 41.7),
        "sliver": shapely.Polygon([(0, 0), (120, 9), (121, 14), (1, 8)]),
        "triangle": shapely.Polygon([(0, 0), (90, 10), (40, 80)]),
        "curved": shapely.Point(0, 0).buffer(35),
        "flag": flag,
        "notch": notch,
        "hole": ring,
        "star": star,
        "parts": parts,
        # One word of bits is 64 cells: 32 ft.
        "word wide": shapely.box(0, 0, 32, 40).difference(shapely.box(10, 10, 12, 12)),
        "words and one": shapely.box(0, 0, 64.5, 40).difference(shapely.box(31, 10, 33, 12)),
    }


FAR_OFF = (7_654_321.123, 654_321.987)


@pytest.mark.parametrize("name", list(_shapes()))
@pytest.mark.parametrize("off", [(0.0, 0.0), FAR_OFF])
def test_the_cells_are_the_ones_read_corner_by_corner(name, off):
    shape = affinity.translate(_shapes()[name], *off)
    origin = (shape.centroid.x, shape.centroid.y)
    angles = (0.0, 30.0, 45.0, 90.0, 117.25)
    grids = rasterize_all(shape, angles, res=RES, origin=origin)
    want = [(angle, *got) for angle in angles for got in _grids_by_corner(shape, angle, origin)]
    assert [(g.angle_deg, g.minx, g.miny) for g in grids] == [w[:3] for w in want]
    for grid, (_angle, _x, _y, cells) in zip(grids, want):
        assert np.array_equal(grid.windows(1, 1), cells)


def test_both_ways_of_holding_rows_are_exercised():
    kinds = {
        name: {type(g.cells) for g in rasterize_all(shape, (0.0, 30.0))} for name, shape in _shapes().items()
    }
    assert kinds["square"] == kinds["triangle"] == {Runs}
    assert kinds["hole"] == kinds["star"] == {Bits}


@pytest.mark.parametrize("name", ["triangle", "notch", "hole", "star", "words and one"])
def test_every_window_is_the_one_counted_cell_by_cell(name):
    rnd = random.Random(name)
    for grid in rasterize_all(_shapes()[name], (0.0, 37.0)):
        cells = grid.windows(1, 1)
        for held in (grid.cells, grid.cells.bits(), Bits.of(cells)):
            for _ in range(12):
                d, w = rnd.randint(1, grid.rows + 1), rnd.randint(1, grid.cols + 1)
                want, got = _windows(cells, d, w), held.starts(d, w)
                assert (got is None) == (want is None)
                if want is None:
                    continue
                assert np.array_equal(got.mask(grid.cols - w + 1), want)
                assert got.any() == bool(want.any())
                first = np.argwhere(want)
                assert got.first() == (tuple(first[0]) if len(first) else None)
            for n in (1, 7, 40, 64, 65):
                assert held.deepest(n)[0] == _most(lambda d: _fits(cells, d, n), grid.rows)
                assert held.widest(n)[0] == _most(lambda w: _fits(cells, n, w), grid.cols)
                assert held.deepest(n, held.deepest(n)[0])[0] == 0


@pytest.mark.parametrize("name", ["triangle", "notch", "hole", "parts", "sliver"])
def test_a_sweep_answers_as_its_grids_do_one_by_one(name):
    """The deepest window over every angle, with and without a court's run onto
    the ground behind, and the FIRST angle that holds it."""
    shape = _shapes()[name]
    fitter = Fitter(shape, tuple(range(0, 180, 9)), ground=shape.buffer(9, join_style="mitre"))
    for w in (1, 12, 30, 61):
        assert fitter._sweep.deepest(w)[0] == max((g.max_depth_cells(w) for g in fitter.grids), default=0)
        assert fitter._sweep.widest(w)[0] == max((g.max_width_cells(w) for g in fitter.grids), default=0)
        for over in (0, 5, 26):
            deep, at = fitter._sweep.deepest(w, over)
            each = [_most(lambda d: fitter._has(g, d, w, over), g.rows) for g in fitter.grids]
            assert deep == max(each, default=0)
            assert at is (fitter.grids[each.index(deep)] if deep else None)
            some = fitter.angles[::3]
            assert fitter.holds(w * RES, 20.0, angles=some, over_ft=over * RES) == any(
                fitter._has(g, 40, w, over) for g in fitter.only(some).grids
            )


# --- real lots -----------------------------------------------------------------------


@lru_cache(maxsize=1)
def _cases():
    return json.loads(CASES.read_text())


def _lot(case):
    return shapely.from_wkb(case["envelope"]), None if case["ground"] is None else shapely.from_wkb(case["ground"])


def _answer(got):
    if not hasattr(got, "best_depth_ft"):
        return got
    corners = None
    if got.placement is not None:
        ring = got.placement.exterior.coords
        corners = [*ring[0], *ring[2]]
    return dict(
        best_depth_ft=got.best_depth_ft,
        slack_ft=got.slack_ft,
        angle_deg=got.angle_deg,
        orientation=None if got.orientation is None else got.orientation.value,
        width_short_ft=got.width_short_ft,
        depth_at_short_width_ft=got.depth_at_short_width_ft,
        across_ft=got.across_ft,
        court_across_ft=got.court_across_ft,
        placement=corners,
    )


@pytest.mark.parametrize("at", range(len(_cases())), ids=lambda i: f"{_cases()[i]['kind']}-{i}")
def test_a_real_lot_is_answered_as_it_was_before(at):
    case = _cases()[at]
    envelope, ground = _lot(case)
    whole = Fitter(envelope, case["angles"], res=case["res"], ground=ground)
    for ask in case["asks"]:
        fitter = whole if ask["only"] is None else whole.only(ask["only"])
        if ask["doors"] is not None:
            fitter = fitter.facing(*ask["doors"])
        kw = dict(ask["kw"])
        if kw.get("orientation") is not None:
            kw["orientation"] = Orientation(kw["orientation"])
        for name in ("over", "beyond"):
            if isinstance(kw.get(name), list):
                kw[name] = dict(map(tuple, kw[name])).__getitem__
        if ask["way"] is None:
            got = _answer(getattr(fitter, ask["ask"])(*ask["args"], **kw))
        else:
            with only_orientation(Orientation(ask["way"])):
                got = _answer(getattr(fitter, ask["ask"])(*ask["args"], **kw))
        want = ask["answer"]
        if isinstance(want, dict):
            # The drawing's corners alone are stored rounded.
            stood, stands = want["placement"], got.pop("placement")
            want = {name: value for name, value in want.items() if name != "placement"}
            assert stands == (None if stood is None else pytest.approx(stood, rel=0, abs=0.002)), (case["lot"], ask)
        assert got == (tuple(want) if isinstance(want, list) else want), (case["lot"], ask)


@pytest.mark.parametrize("at", range(len(_cases())), ids=lambda i: f"{_cases()[i]['kind']}-{i}")
def test_a_real_lot_is_read_as_it_is_corner_by_corner(at):
    case = _cases()[at]
    envelope, ground = _lot(case)
    angles = tuple(case["angles"])[at % 7 :: 60]
    fitter = Fitter(envelope, angles, res=case["res"], ground=ground)
    origin = (envelope.centroid.x, envelope.centroid.y)
    want = [cells for angle in angles for _x, _y, cells in _grids_by_corner(envelope, angle, origin, fitter.res)]
    assert len(fitter.grids) == len(want)
    for grid, cells in zip(fitter.grids, want):
        assert np.array_equal(grid.windows(1, 1), cells)
        for d, w, over in ((60, 90, 0), (40, 40, 30)):
            ends = fitter.court_masks(grid, d, w, over * fitter.res)
            assert (ends is None) == (_windows(cells, d, w) is None)
            if ends is not None and not over:
                assert np.array_equal(ends[0], _windows(cells, d, w))


def test_the_joined_rows_held_are_bounded_over_every_grid(monkeypatch) -> None:
    """1S102BD03800 (2026-12-26): counted by their cells, five screens' grids
    held 10 GB of them."""
    held = spans._Wides()
    monkeypatch.setattr(spans, "_WIDES", held)
    rng = np.random.default_rng(3)
    cells = [rng.random((60, 200)) > 0.02 for _ in range(6)]
    asks = [(d, w) for w in (3, 5, 8) for d in (2, 9, 17)]
    want = [[Bits.of(c).starts(d, w).x.copy() for d, w in asks] for c in cells]
    assert held.size == 0 and not held._held  # gone with their grids
    monkeypatch.setattr(spans, "WIDES_BYTES", 60_000)
    grids = [Bits.of(c) for c in cells]
    for _round in range(2):
        for grid, answers in zip(grids, want):
            for (d, w), answer in zip(asks, answers):
                assert (grid.starts(d, w).x == answer).all()
                kept = [at for g in grids for at in g._wides.values()]
                assert held.size == sum(at.x.nbytes * len(at._levels) for at in kept) <= 60_000
    del grids, grid, kept
    assert held.size == 0
