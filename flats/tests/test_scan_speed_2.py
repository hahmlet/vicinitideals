"""Pieces of the screen made quicker with the same answers (FOLLOWUPS 289,
second slice): the routed drive's search, one window of an elevation model, and
the order of a court's fixes. Each is held to the plain way of asking."""

from __future__ import annotations

import heapq
import math

import numpy as np
import pytest
import shapely

from flats.geom.dem_window import elevations
from flats.fit import front_drive
from flats.fit.front_drive import _cheapest
from flats.score import turns


def _plain_search(start, target, ok, weight, nx, res):
    """The search as it was written until 2026-12-22, a cell at a time."""
    ny = len(ok) // nx
    dist, prev = np.full(nx * ny, np.inf), np.full(nx * ny, -1, dtype=np.int64)
    heap = [(0.0, int(i)) for i in np.flatnonzero(start)]
    dist[start] = 0.0
    steps = [(dx, dy, math.hypot(dx, dy) * res) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
    while heap:
        d, i = heapq.heappop(heap)
        if d > dist[i]:
            continue
        if target[i]:
            way = [i]
            while prev[way[-1]] >= 0:
                way.append(int(prev[way[-1]]))
            return way[::-1]
        r, c = divmod(i, nx)
        for dx, dy, step in steps:
            rr, cc = r + dy, c + dx
            if not (0 <= rr < ny and 0 <= cc < nx) or not ok[rr * nx + cc]:
                continue
            j = rr * nx + cc
            nd = d + step * (weight[i] + weight[j]) / 2.0
            if nd < dist[j]:
                dist[j], prev[j] = nd, i
                heapq.heappush(heap, (nd, j))
    return []


def test_the_cheapest_way_is_the_one_a_cell_at_a_time_finds():
    rng = np.random.default_rng(3)
    ways = []
    for _ in range(60):
        nx, ny = (int(v) for v in rng.integers(1, 30, 2))
        ok = rng.random(nx * ny) < 0.75
        # Costs in halves, so many ways tie and the order they are met in shows.
        weight = 1.0 + 0.5 * rng.integers(0, 4, nx * ny)
        start, target = ok & (rng.random(nx * ny) < 0.05), ok & (rng.random(nx * ny) < 0.05)
        got = _cheapest(start, target, ok, weight, nx, 0.5)
        assert got == _plain_search(start, target, ok, weight, nx, 0.5)
        ways.append(len(got))
    assert max(ways) > 5 and 0 in ways


def test_a_window_of_the_elevation_model_reads_the_same_plainly(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.transform import from_origin
    from rasterio.windows import Window

    rng = np.random.default_rng(1)
    z = rng.uniform(10, 90, (60, 80)).astype("float32")
    z[5:9, 5:9] = -999999.0
    z[30, 30] = np.nan
    path = tmp_path / "dem.tif"
    with rasterio.open(
        path, "w", driver="GTiff", height=60, width=80, count=1, dtype="float32", nodata=-999999.0,
        crs="EPSG:26910", transform=from_origin(500_000, 5_000_000, 1, 1),
    ) as out:
        out.write(z, 1)

    def read(a, ds):
        a = a.astype(np.float64)
        a[a == ds.nodata] = np.nan
        return a

    with rasterio.open(path) as ds:
        for win in (
            Window(0, 0, 80, 60), Window(3, 2, 20, 30), Window(70, 50, 10, 10),
            Window(-4, 5, 20, 20), Window(65, 50, 30, 30), Window(200, 200, 5, 5),
        ):
            whole = ds.read(1, window=win, boundless=True, fill_value=np.nan, masked=False)
            assert np.array_equal(read(elevations(ds, win), ds), read(whole, ds), equal_nan=True), win


def test_a_courts_fixes_come_in_the_same_order():
    """No fix that asks as much of every lever as another, least paving first."""
    asked = 0
    for key in turns._LEDGER:
        shape = turns.parse(key)
        got = turns.fixes(shape)
        if isinstance(got, turns.Unsearched) or got == (turns.AS_DRAWN,) or shape.stall_w_ft > shape.stall_d_ft:
            continue
        held = turns._LEDGER[key]
        if "carried" in held:
            found = [turns.Fix(*f) for f in held["carried"]]
        else:
            found = [turns.Fix(**{lv: held[lv]}) for lv in turns.LEVERS if held.get(lv) is not None]
            found += [
                turns.Fix(aisle_ft=float(a), dead_end_ft=d)
                for a, d in dict(held.get("mixed") or {}).items() if d is not None
            ]
        kept = {
            f for f in found if not any(g != f and all(a <= b for a, b in zip(g, f)) for g in found)
        }
        assert got == tuple(sorted(kept, key=lambda fix: (turns.paving(shape, fix), fix)))
        asked += len(found) > 1
    assert asked > 10


def test_a_drive_is_routed_once_and_again_for_anything_it_is_read_from(monkeypatch):
    """FOLLOWUPS 528: the same drive on the same ground, asked for again, is
    the one found; another strip, place to avoid, raster, lot or plan is not."""
    routes = []
    route = front_drive._route
    monkeypatch.setattr(front_drive, "_route", lambda *a, **kw: routes.append(kw) or route(*a, **kw))
    front_drive._routed.cache_clear()
    plan = {
        "fits": True,
        "building": [[20, 40], [60, 40], [60, 70], [20, 70], [20, 40]],
        "court": [[20, 80], [60, 80], [60, 98], [20, 98], [20, 80]],
    }
    lot, how = shapely.box(0, 0, 80, 100), {"streets": ((0.0, 0.0, 80.0, 0.0),), "width_ft": 10.0}
    first = front_drive.routed(plan, lot, **how)
    assert first is not None and front_drive.routed(dict(plan), shapely.box(0, 0, 80, 100), **how).equals(first)
    assert len(routes) == 1
    others = (
        (plan, lot, {"keep_ft": 3.0}), (plan, lot, {"shift": 0.5}), (plan, lot, {"avoid": shapely.box(60, 40, 80, 45)}),
        (plan, lot, {"width_ft": 9.0}), (plan, shapely.box(0, 0, 81, 100), {}), ({**plan, "lane": plan["court"]}, lot, {}),
    )
    for n, (at, on, more) in enumerate(others, 2):
        assert front_drive.routed(at, on, **{**how, **more}) is not None
        assert len(routes) == n
    assert front_drive.routed({**plan, "fits": False}, lot, **how) is None and len(routes) == 7
