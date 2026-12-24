"""A copy of the maps that is short of a file says so (FOLLOWUPS 339).

32E07CD05500 came out GREEN where the elevation copy lacked tile x52y502 and
RED where it was whole: the ground was read off the coarse 10 m map, unsaid.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import shapely

pytest.importorskip("rasterio")

from flats.fit.slope import ONE_M, TEN_M, Terrain  # noqa: E402
from flats.foundation.terrain import Dem  # noqa: E402
from flats.ingest import inputs_held as held  # noqa: E402
from flats.ingest import quadfit as q  # noqa: E402
from flats.tests.dem import plane, write_dem  # noqa: E402
from flats.tests.test_quadfit_bridge import X0, Y0, _stage_files, row  # noqa: E402

pytestmark = pytest.mark.unit

LOT = shapely.box(X0, Y0, X0 + 100, Y0 + 100)
#: A lot some 6 miles east, on no listed tile of these tests: ground no 1 m model covers.
FAR = shapely.box(X0 + 33_000, Y0, X0 + 33_100, Y0 + 100)
#: The listed tile LOT stands on, by its UTM square, and another one.
HERE = "USGS_1M_10_x52y504_OR_PortlandMetro_B24.tif"
OTHER = "USGS_1M_10_x48y503_OR_PortlandMetro_B24.tif"


@pytest.fixture()
def raw(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A whole copy of a set of two tiles, and a 10 m model under both lots."""
    where = tmp_path / "raw"
    write_dem(where / "dem" / HERE, LOT.bounds, plane(20.0))
    write_dem(where / "dem" / OTHER, (X0 - 160_000, Y0 - 30_000, X0 - 159_900, Y0 - 29_900), plane(0.0))
    write_dem(where / "dem10_utm" / "t.tif", (*LOT.bounds[:2], *FAR.bounds[2:]), plane(3.0), res_m=10.0)
    monkeypatch.setattr(held, "TILES_1M", {n: (where / "dem" / n).stat().st_size for n in (HERE, OTHER)})
    monkeypatch.setattr(held, "TILES_STATE", {})  # the State's tiles: test_state_dem
    return where


def test_a_tile_s_name_says_the_ground_it_covers() -> None:
    # as rasterio printed them on the main server, 2026-12-23
    assert held.tile_bounds("USGS_1M_10_x52y502_OR_PortlandMetro_B24.tif") == (519994.0, 5009994.0, 530006.0, 5020006.0)
    assert held.tile_bounds("USGS_1M_10_x55y506_WA_FEMAHQ_2018_D18.tif") == (549994.0, 5049994.0, 560006.0, 5060006.0)
    assert len(held.TILES_1M) == 34
    assert all(held.tile_bounds(n)[0] < held.tile_bounds(n)[2] and size > 0 for n, size in held.TILES_1M.items())


def test_a_whole_copy_is_read_as_it_always_was(raw: Path) -> None:
    terrain = q.terrain_at(raw)
    assert len(terrain.tiles) == 2 and not any(isinstance(t, held.AbsentTile) for t in terrain.tiles)
    fine, coarse = terrain.grade([LOT]), terrain.grade([FAR])
    assert fine.source == ONE_M and fine.pct == pytest.approx(20.0, abs=0.2)
    assert coarse.source == TEN_M  # truly only the 10 m map: still answered


@pytest.mark.parametrize("cut_short", [False, True])
def test_a_lot_on_a_missing_tile_is_refused_not_read_off_the_coarse_map(raw: Path, cut_short: bool) -> None:
    # What went wrong: a 20 percent slope reads as 3 off the coarse map.
    whole = raw / "dem" / HERE
    if cut_short:
        held.TILES_1M[HERE] += 1  # type: ignore[index]
    else:
        whole.unlink()
        assert Terrain(raw / "dem", raw / "dem10_utm").grade([LOT]).source == TEN_M
    terrain = q.terrain_at(raw)
    for ask in (
        lambda: terrain.grade([LOT]),
        lambda: terrain.steep(LOT, 15.0),
        lambda: terrain.surface(LOT),
        lambda: terrain.profile(shapely.LineString([(X0 + 5, Y0 + 5), (X0 + 60, Y0 + 5)]), 10.0),
        lambda: Dem.sharing(terrain).z_reader(list(LOT.exterior.coords)),
    ):
        with pytest.raises(held.MissingInput, match=HERE):
            ask()
    assert terrain.grade([FAR]).source == TEN_M  # a place with only the 10 m map is not broken


def test_the_run_names_the_missing_tiles_and_its_lots(raw: Path) -> None:
    lots = [("NEAR", shapely.to_wkb(LOT)), ("FAR", shapely.to_wkb(FAR)), ("NONE", None)]
    said: list[str] = []
    held.refuse_short_dem(raw, lots, said.append)
    assert said == []
    (raw / "dem" / HERE).unlink()
    with pytest.raises(held.MissingInput, match=rf"{HERE} \(1 lots, NEAR among them\)"):
        held.refuse_short_dem(raw, lots, said.append)
    # A run whose lots all stand elsewhere goes on, and says what is not there.
    held.refuse_short_dem(raw, lots[1:], said.append)
    assert len(said) == 1 and "no lot of this run" in said[0]


def test_a_copy_with_no_coarse_map_is_refused(raw: Path) -> None:
    for tif in (raw / "dem10_utm").glob("*.tif"):
        tif.unlink()
    with pytest.raises(held.MissingInput, match="no 10 m elevation model"):
        held.refuse_short_dem(raw, [])
    with pytest.raises(held.MissingInput, match="no 10 m elevation model"):
        q.terrain_at(raw)


@pytest.mark.parametrize("gone", [False, True])
def test_a_copy_with_only_the_coarse_map_is_refused(raw: Path, gone: bool) -> None:
    """No 1 m tile at all is the whole set missing, not a county with none."""
    for tif in (raw / "dem").glob("*.tif"):
        tif.unlink()
    if gone:
        (raw / "dem").rmdir()
    with pytest.raises(held.MissingInput, match=HERE):
        held.refuse_short_dem(raw, [("LOT", LOT.wkb)])
    with pytest.raises(held.MissingInput, match=HERE):
        q.terrain_at(raw).grade([LOT])


def test_a_folder_of_other_tiles_is_not_judged(tmp_path: Path) -> None:
    write_dem(tmp_path / "dem" / "flat.tif", LOT.bounds, plane(1.0))
    assert held.lacking_tiles(tmp_path / "dem") == () == held.lacking_tiles(tmp_path / "nothing")
    assert q.terrain_at(tmp_path).grade([LOT]).source == ONE_M


def _snapshot(where: Path, **layers: dict[str, object]) -> Path:
    where.mkdir()
    (where / "manifest.json").write_text(json.dumps({"datasets": layers}), encoding="utf-8")
    return where


def test_a_snapshot_that_lost_a_layer_is_refused(tmp_path: Path) -> None:
    snap = _snapshot(
        tmp_path / "snap",
        street_class_portland={"status": "acquired", "file": "street_class_portland.geojson", "bytes": 2},
        zoning_canby={"status": "present", "bytes": 2},
        dem_3dep={"status": "deferred"},
        rlis_ugb={"status": "retired"},
    )
    for key in ("street_class_portland", "zoning_canby"):
        (snap / f"{key}.geojson").write_text("{}", encoding="utf-8")
    held.refuse_short_snapshot((snap, None, snap))
    (snap / "zoning_canby.geojson").write_text("{", encoding="utf-8")
    (snap / "street_class_portland.geojson").unlink()
    assert held.absent_layers(snap) == ("street_class_portland", "zoning_canby")
    with pytest.raises(held.MissingInput, match="street_class_portland, zoning_canby"):
        q._init_worker(30.0, sources=snap)


def test_the_scan_refuses_before_it_screens_a_lot(raw: Path, tmp_path: Path) -> None:
    """Both refusals, through the run itself."""
    s4, s5o = _stage_files(tmp_path, [row()])
    pd.DataFrame(
        {"name": ["SE TEST ST"], "type": ["1500"], "ftype": ["ST"], "alley": [False],
         "wkb": [shapely.to_wkb(shapely.LineString([(X0 - 100, Y0 - 20), (X0 + 150, Y0 - 20)]))]}
    ).to_parquet(tmp_path / "s1_streets.parquet")
    pd.DataFrame({"TLID": pd.Series([], dtype=str), "wkb": pd.Series([], dtype=object)}).to_parquet(
        tmp_path / "s1_lots.parquet"
    )
    curbs = _snapshot(tmp_path / "curbs", street_class_gresham={"status": "acquired", "bytes": 9})
    for key in ("curbs_portland", "pave_width_portland", "road_width_multnomah", "street_width_wilsonville",
                "osm_land_use", "rlis_orca"):
        (curbs / f"{key}.geojson").write_text('{"type": "FeatureCollection", "features": []}', encoding="utf-8")
    (raw / "dem" / HERE).unlink()

    def run() -> None:
        q.run(tmp_path / "out", s4=s4, s5o=s5o, results=None, step_deg=30.0, dem=raw, curbs=curbs,
              institutional=curbs, log=lambda *_: None)

    with pytest.raises(held.MissingInput, match="street_class_gresham"):
        run()
    (curbs / "manifest.json").unlink()
    with pytest.raises(held.MissingInput, match=HERE):
        run()
    assert not (tmp_path / "out" / "lots.parquet").exists()
