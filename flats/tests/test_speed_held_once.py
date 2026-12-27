"""What a slow lot asks over and over is worked out once (FOLLOWUPS 508): the
flag files, the raster a drive is routed over, the ground under a building."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
import shapely

from flats.fit import front_drive
from flats.fit.searches import Searches
from flats.foundation import lowered
from flats.ingest import foundation_cap as fc
from flats.ingest import steps_elsewhere as se
from flats.score import flags


def test_the_flag_files_are_read_once_in_a_run_and_afresh_outside_it(monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(flags, "load_registry", lambda: asked.append("registry") or ("r", len(asked)))
    monkeypatch.setattr(flags, "load_rules", lambda: asked.append("rules") or ("c", len(asked)))
    with flags.read_once():
        assert flags.registry() is flags.registry() and flags.colour_rules() is flags.colour_rules()
        assert asked == ["registry", "rules"]
    flags.registry(), flags.registry()
    assert asked == ["registry", "rules", "registry", "registry"]
    with flags.read_once():
        flags.registry()
    assert len(asked) == 5


# --- the drive routed over the lot --------------------------------------------

LOT = shapely.Polygon([(0, 0), (110, 4), (118, 150), (-6, 140)])
STREET = ((0.0, 0.0, 110.0, 4.0),)
STEEP = shapely.union_all([shapely.box(14 + 7 * i, 20 + 5 * i, 24 + 7 * i, 31 + 5 * i) for i in range(4)])


def _plan(dx: float) -> dict:
    def ring(x0, y0, x1, y1):
        return [[x0 + dx, y0], [x1 + dx, y0], [x1 + dx, y1], [x0 + dx, y1], [x0 + dx, y0]]

    return {"fits": True, "building": ring(20, 60, 100, 85), "court": ring(20, 88, 100, 130)}


@pytest.mark.parametrize("keep_ft", [0.0, 3.0])
@pytest.mark.parametrize("shift", [0.0, 0.5])
def test_barred_ground_kept_off_apart_is_the_route_kept_off_all_at_once(keep_ft, shift) -> None:
    """The lot's own barred ground is read once for every plan; the route is
    the one found with it and the steps closed together."""
    steps = shapely.box(30, 52, 60, 60)
    found = 0
    for dx in (-12.0, -6.0, 0.0):
        how = {"streets": STREET, "width_ft": 12.0, "keep_ft": keep_ft, "shift": shift}
        apart = front_drive.routed(_plan(dx), LOT, avoid=steps, barred=(STEEP,), **how)
        whole = front_drive.routed(_plan(dx), LOT, avoid=shapely.union_all([STEEP, steps]), **how)
        assert (apart is None) == (whole is None)
        found += apart is not None and apart.equals(whole)
        # And barred ground is ground kept off.
        assert apart is None or front_drive.routed(_plan(dx), LOT, avoid=steps, **how) is not None
    assert found


def test_the_raster_of_a_lot_is_made_once() -> None:
    front_drive._cells.cache_clear()
    for dx in (-3.0, -2.0, -1.0):
        front_drive.routed(_plan(dx), LOT, streets=STREET, width_ft=12.0)
    assert front_drive._cells.cache_info().misses == 1


# --- the foundation -----------------------------------------------------------


def test_a_full_store_lets_go_of_the_oldest_alone(monkeypatch) -> None:
    monkeypatch.setattr(fc, "_CACHE_MAX", 3)
    held = {}
    for k in range(5):
        fc._make_room(held)
        held[k] = k
    assert list(held) == [2, 3, 4]


def test_a_spot_is_read_off_the_ground_once_for_each_floor(monkeypatch) -> None:
    monkeypatch.setattr(fc, "dem_of", lambda terrain: terrain)
    read = []

    class Plane:
        def z_reader(self, ring, *, coarse: bool = False):
            return (lambda pts: read.append(1) or np.asarray(pts)[:, 1] * 0.1), "dem_1m", 1.0

    terrain, facts = Plane(), SimpleNamespace(end_door=False)
    lot = SimpleNamespace(lot_geom=shapely.box(0, 0, 200, 200), searches=Searches(), facts=facts)
    ground = se.Ground.of(terrain, lot)
    assert se.Ground.of(terrain, lot) is ground and se.Ground.of(Plane(), lot) is not ground
    ring = [[60, 60], [140, 60], [140, 85], [60, 85], [60, 60]]
    worst, n = ground.worst_in(ring), len(read)
    assert ground.worst_in(ring) == worst and ground.clears(ring) in (True, False) and len(read) == n
    assert worst == se.Ground(terrain, lot.lot_geom).worst_in(ring)
    with lowered.to(12):
        assert ground.worst_in(ring) == se.Ground(terrain, lot.lot_geom).worst_in(ring) != worst
    assert ground.worst_in([[x, y + 5] for x, y in ring]) == pytest.approx(worst)
