"""The one step from the lots' grid to the ground's (FOLLOWUPS 510)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("pyproj")

from flats.geom.ground_grid import from_ground, to_ground  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
UTM = "EPSG:26910"
FT_PER_M = 1 / 0.3048

#: Longitude, latitude, then the same point in the lots' feet and in UTM metres.
#: The first is on UTM 10N's own central meridian, where the easting is 500,000 exactly.
KNOWN = [
    ((-123.0, 45.5), (7561198.676, 678303.738), (500000.000, 5038496.504)),
    ((-122.6, 45.5), (7663717.550, 675384.385), (531250.716, 5038574.310)),
    ((-122.4, 45.5), (7714982.094, 674115.059), (546876.067, 5038671.569)),
]


@pytest.mark.parametrize("_, lot, ground", KNOWN)
def test_a_known_point_lands_on_itself_in_the_ground_model(_, lot, ground) -> None:
    assert to_ground(UTM).transform(*lot) == pytest.approx(ground, abs=0.002)
    assert from_ground(UTM).transform(*ground) == pytest.approx(lot, abs=0.005)


def test_the_datum_step_that_was_added_is_not() -> None:
    """What the readers did before: 3.7 ft west and 2.0 ft north of the lot."""
    from pyproj import Transformer

    _, lot, ground = KNOWN[1]
    was = Transformer.from_crs("EPSG:2913", UTM, always_xy=True).transform(*lot)
    east, north = ((was[i] - ground[i]) * FT_PER_M for i in (0, 1))
    if abs(east) < 0.01 and abs(north) < 0.01:
        pytest.skip("this PROJ adds no datum step of its own")
    assert (east, north) == pytest.approx((-3.70, 2.00), abs=0.05)


@pytest.mark.parametrize("a, b", [(2994, 6557), (26910, 6339), (26910, 3740)])
def test_the_datum_a_raster_names_does_not_move_it(a: int, b: int) -> None:
    """One grid published under two realisations of NAD83 is one place on the ground."""
    _, lot, _ = KNOWN[1]
    assert to_ground(a).transform(*lot) == pytest.approx(to_ground(b).transform(*lot), abs=0.002)


def test_a_raster_with_a_height_datum_is_read_by_its_grid() -> None:
    _, lot, _ = KNOWN[1]
    assert to_ground("EPSG:6557+6360").transform(*lot) == pytest.approx(to_ground(6557).transform(*lot), abs=0.002)


def test_a_raster_on_another_datum_is_refused() -> None:
    with pytest.raises(ValueError, match="no settled step"):
        to_ground("EPSG:32610")


def test_every_reader_of_the_ground_takes_the_one_step() -> None:
    """No reader makes a transform of its own between the lots' grid and a
    ground model's: a second one is the old fault, or shifts the ground twice."""
    own = re.compile(r"from_crs\(\s*[^)]*(26910|\bUTM\b|\bcrs\b,|\.crs\b|TILES_EPSG)")
    readers = [
        "flats/fit/slope.py", "flats/foundation/terrain.py", "flats/ingest/inputs_held.py", "flats/ingest/hazards.py",
        "scripts/flats_weekly_chain.py", "scripts/flats_west_linn_steep_banks.py", "scripts/flats_trace_flood_edge.py",
        "Lot Analysis/quadfit/s5o_overlays.py",
    ]
    for name in readers:
        text = (REPO / name).read_text(encoding="utf-8")
        assert "to_ground(" in text, name
        assert not own.search(text), (name, own.search(text))
    everywhere = [*(REPO / "flats").rglob("*.py"), *(REPO / "scripts").glob("flats_*.py"), *(REPO / "Lot Analysis/quadfit").glob("*.py")]
    named = re.compile(r"from_crs\([^)\n]*26910")
    found = [p.name for p in everywhere if p.name != Path(__file__).name and named.search(p.read_text(encoding="utf-8"))]
    assert not found


def test_the_slope_and_the_door_steps_read_the_ground_under_the_lot(tmp_path: Path) -> None:
    """A tile with a wall on a known easting is read as a wall there, by both readers."""
    np = pytest.importorskip("numpy")
    rasterio = pytest.importorskip("rasterio")
    from rasterio.transform import from_origin

    from flats.fit.slope import Terrain
    from flats.foundation.terrain import Dem

    _, (x, y), (e, n) = KNOWN[1]
    z = np.zeros((200, 200), dtype="float32")
    z[:, 100:] = 10.0  # 10 m up from the known point eastward
    (tmp_path / "dem").mkdir()
    with rasterio.open(tmp_path / "dem" / "t.tif", "w", driver="GTiff", height=200, width=200, count=1, dtype="float32",
                       crs=UTM, transform=from_origin(e - 100, n + 100, 1, 1)) as out:
        out.write(z, 1)
    terrain = Terrain(tmp_path / "dem")
    ring = [(x - 20, y - 20), (x + 20, y - 20), (x + 20, y + 20), (x - 20, y + 20)]
    for dem in (Dem(tmp_path / "dem"), Dem.sharing(terrain)):
        read, _, _ = dem.z_reader(ring)
        low, mid, high = read(np.array([(x - 2.5, y), (x, y), (x + 2.5, y)]))
        assert low == pytest.approx(0.0, abs=0.01) and high == pytest.approx(10 * FT_PER_M, abs=0.01)
        assert mid == pytest.approx(5 * FT_PER_M, abs=0.5)
