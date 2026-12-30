"""The State's lidar under the lots no federal 1 m tile covers (FOLLOWUPS 501).

Gresham, Troutdale, Fairview and outer east Portland were read off the 10 m
model, which can only ever be a closer look. The State flew them in 2014.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import shapely

pytest.importorskip("rasterio")

from flats.fit.slope import FINE, ONE_M, STATE_1M, TEN_M, Terrain, load_rules  # noqa: E402
from flats.foundation.terrain import Dem  # noqa: E402
from flats.ingest import inputs_held as held  # noqa: E402
from flats.ingest import quadfit as q  # noqa: E402
from flats.ingest.foundation_cap import _terrain_key  # noqa: E402
from flats.tests.dem import plane, write_dem  # noqa: E402
from flats.tests.test_quadfit_bridge import X0, Y0  # noqa: E402

pytestmark = pytest.mark.unit

LOT = shapely.box(X0, Y0, X0 + 100, Y0 + 100)
#: 2,000 ft east: past the federal tile, on the State's.
EAST = shapely.box(X0 + 2_000, Y0, X0 + 2_100, Y0 + 100)
#: 6 miles east: on neither.
FAR = shapely.box(X0 + 33_000, Y0, X0 + 33_100, Y0 + 100)
FEDERAL, STATE = "USGS_1M_10_x52y504_OR_PortlandMetro_B24.tif", "DOGAMI_1M_10_x52y504_OR_OLCMetro_2014.tif"


@pytest.fixture()
def raw(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The federal tile (4%) under LOT, the State's (9%) under LOT and EAST, the 10 m model (2%) under all three."""
    where = tmp_path / "raw"
    write_dem(where / "dem" / FEDERAL, LOT.bounds, plane(4.0))
    write_dem(where / "dem_state" / STATE, (*LOT.bounds[:2], *EAST.bounds[2:]), plane(9.0))
    write_dem(where / "dem10_utm" / "t.tif", (*LOT.bounds[:2], *FAR.bounds[2:]), plane(2.0), res_m=10.0)
    monkeypatch.setattr(held, "TILES_1M", {FEDERAL: (where / "dem" / FEDERAL).stat().st_size})
    monkeypatch.setattr(held, "TILES_STATE", {STATE: (where / "dem_state" / STATE).stat().st_size})
    return where


def test_each_lot_is_read_off_the_best_ground_there_is_and_says_which(raw: Path) -> None:
    t = q.terrain_at(raw)
    for lot, source, pct in ((LOT, ONE_M, 4.0), (EAST, STATE_1M, 9.0), (FAR, TEN_M, 2.0)):
        got = t.grade([lot])
        assert got.source == source and got.pct == pytest.approx(pct, abs=0.2)
        assert t.surface(lot).grade([lot]).source == source
        assert t.steep(lot, 15.0).source == source
        assert Dem.sharing(t).z_reader(list(lot.exterior.coords))[1] == source
        line = shapely.LineString([(lot.bounds[0] + 5, Y0 + 50), (lot.bounds[0] + 60, Y0 + 50)])
        assert (t.profile(line, 10.0) is None) == (source == TEN_M)


def test_the_state_s_lidar_is_judged_as_lidar(raw: Path) -> None:
    ruled = load_rules()
    assert FINE == (ONE_M, STATE_1M)
    assert ruled.band(16.0, STATE_1M) == ruled.band(16.0, ONE_M) == "red"
    assert ruled.band(16.0, TEN_M) == "closer"
    # A bank under 4 ft high is walked across, as on the federal lidar, not
    # read highest to lowest along the patch.
    write_dem(raw / "dem_state" / STATE, EAST.bounds, lambda x, y: np.where(x > 15.0, 0.9, 0.0) + y * 0.05)
    held.TILES_STATE[STATE] = (raw / "dem_state" / STATE).stat().st_size  # type: ignore[index]
    got = q.terrain_at(raw).steep(EAST, 15.0, min_bank_ft=4.0)
    assert got.source == STATE_1M and got.sqft == 0.0


def test_two_surveys_are_never_mixed_in_one_reading(raw: Path) -> None:
    """A lot half on the federal tile: a step between two flights would read
    as a bank, so the State's lidar answers for the whole of it."""
    import rasterio

    with rasterio.open(raw / "dem" / FEDERAL) as ds:
        edge = ds.bounds.right
    t = q.terrain_at(raw)
    x = t._back.transform(edge, ds.bounds.bottom + 60)[0]
    seam = shapely.box(x - 50, Y0, x + 50, Y0 + 100)
    got = t.steep(seam, 5.0)
    assert got.source == STATE_1M and got.sqft == pytest.approx(seam.area, rel=0.02)
    assert t.grade([seam]).source == STATE_1M
    # The foundation reads the federal tile where it holds half the window,
    # and is given the State's whole one when the grid has a blank cell in it.
    near = list(shapely.box(x - 60, Y0, x - 10, Y0 + 80).exterior.coords)
    assert Dem.sharing(t).z_reader(near)[1] == ONE_M
    assert Dem.sharing(t).z_reader(near, coarse=True)[1] == STATE_1M
    assert Dem.sharing(t).z_reader(list(EAST.exterior.coords), coarse=True)[1] == TEN_M


def test_a_missing_state_tile_is_refused_and_ground_it_never_flew_is_not(raw: Path) -> None:
    lots = [("NEAR", LOT.wkb), ("EAST", EAST.wkb)]
    said: list[str] = []
    held.refuse_short_dem(raw, lots, said.append)
    assert said == []
    (raw / "dem_state" / STATE).unlink()
    with pytest.raises(held.MissingInput, match=STATE):
        held.refuse_short_dem(raw, lots)
    held.refuse_short_dem(raw, [("FAR", FAR.wkb)], said.append)
    assert len(said) == 1 and "dem_state" in said[0]
    t = q.terrain_at(raw)
    with pytest.raises(held.MissingInput, match=STATE):
        t.grade([EAST])
    assert t.grade([LOT]).source == ONE_M and t.grade([FAR]).source == TEN_M


def test_the_lots_answer_is_kept_apart_from_the_one_without_the_state_s_ground(raw: Path) -> None:
    without = Terrain(raw / "dem", raw / "dem10_utm")
    assert _terrain_key(q.terrain_at(raw)) != _terrain_key(without)


def test_the_lot_page_names_the_map_each_reading_came_from() -> None:
    from app.api.routers.ui_flats import _SLOPE_MAP_WORDS

    assert set(_SLOPE_MAP_WORDS) == {*FINE, TEN_M}
    assert "State" in _SLOPE_MAP_WORDS[STATE_1M] and "2014" in _SLOPE_MAP_WORDS[STATE_1M]


# --- the fetch -----------------------------------------------------------------


@pytest.fixture(scope="module")
def fetcher():
    path = Path(__file__).parents[2] / "scripts" / "flats_fetch_state_dem.py"
    spec = importlib.util.spec_from_file_location("flats_fetch_state_dem", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_feet_become_metres_and_no_data_stays_no_data(fetcher) -> None:
    got = fetcher.heights_m([[100.0, 0.0], [float("nan"), -3.4e38]])
    assert got[0, 0] == pytest.approx(30.48)
    assert np.isnan([got[0, 1], got[1, 0], got[1, 1]]).all()  # the service's 0 is a hole, never sea level


def test_a_piece_is_laid_on_the_grid_where_it_belongs_and_its_holes_stay(fetcher, tmp_path: Path) -> None:
    """A hillside in the State's own cells reads the same height at the same
    ground on the 1 m grid, and a hole is not filled from beside it."""
    import rasterio
    from pyproj import Transformer
    from rasterio.transform import from_origin

    px, py, n = 545_000, 5_038_000, 60
    to = Transformer.from_crs(fetcher.GRID_CRS, fetcher.SOURCE_CRS, always_xy=True)
    u, v = to.transform([px - 20, px + n + 20, px - 20, px + n + 20], [py - 20, py - 20, py + n + 20, py + n + 20])
    x0, y0, x1, y1 = fetcher.snapped((min(u), min(v), max(u), max(v)))
    w, h = round((x1 - x0) / 3), round((y1 - y0) / 3)
    cols, rows = np.meshgrid(np.arange(w), np.arange(h))
    east, north = x0 + (cols + 0.5) * 3, y1 - (rows + 0.5) * 3
    z = (400 + (east - x0) * 0.10 - (north - y0) * 0.05).astype("float32")
    z[h // 2, w // 2] = 0.0
    path = tmp_path / "piece.tif"
    with rasterio.open(path, "w", driver="GTiff", width=w, height=h, count=1, dtype="float32",
                       crs=fetcher.SOURCE_CRS, transform=from_origin(x0, y1, 3, 3)) as ds:
        ds.write(z, 1)
    got = fetcher.on_grid(path, px, py, n)
    X, Y = np.meshgrid(px + np.arange(n) + 0.5, py + n - np.arange(n) - 0.5)
    e, no = to.transform(X, Y)
    dx, dy = fetcher.SHIFT_FT
    want = (400 + (e - dx - x0) * 0.10 - (no - dy - y0) * 0.05) * 0.3048
    ok = np.isfinite(got)
    assert 1 <= (~ok).sum() <= 9
    assert np.abs(got - want)[ok].max() < 0.02  # metres; the half cell unmoved would be 0.07 off


def test_a_worker_keeps_few_blocks_of_the_elevation_files(tmp_path, monkeypatch) -> None:
    """GDAL's own rule is a twentieth of the machine's memory in every worker (FOLLOWUPS 574)."""
    import os

    from flats.geom import dem_window
    from flats.ingest import quadfit

    monkeypatch.setenv("GDAL_CACHEMAX", "0")  # so that it is put back as it was
    monkeypatch.delenv("GDAL_CACHEMAX")
    quadfit.terrain_at(tmp_path)
    assert os.environ["GDAL_CACHEMAX"] == str(dem_window.BLOCKS_MB)
    # What it does, asked of GDAL itself in a process that has read nothing yet.
    said = ("from flats.geom.dem_window import keep_few_blocks; keep_few_blocks(); "
            "from rasterio.env import get_gdal_config; print(get_gdal_config('GDAL_CACHEMAX'))")
    env = {k: v for k, v in os.environ.items() if k != "GDAL_CACHEMAX"}
    got = subprocess.run([sys.executable, "-c", said], capture_output=True, text=True, check=True, env=env,
                         cwd=Path(__file__).resolve().parents[2])
    assert int(got.stdout) == dem_window.BLOCKS_MB * 2**20
    # A machine that says how much itself is left alone.
    monkeypatch.setenv("GDAL_CACHEMAX", "128")
    quadfit.terrain_at(tmp_path)
    assert os.environ["GDAL_CACHEMAX"] == "128"
