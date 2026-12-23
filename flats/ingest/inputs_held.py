"""A run whose maps are not all there says so, and answers nothing it cannot read (FOLLOWUPS 339).

2026-12-23: 32E07CD05500 came out GREEN on one computer and RED on the main
server, with the same code, the same lot row and the same settings. The
computer's copy of the elevation maps lacked one 1 m tile. The ground was read
off the 10 m model instead, as it rightly is where no 1 m model was ever
flown; that model draws the hillside flatter, the front steps came out shorter,
and the lot opened. Nothing said a map was missing.

Two copies can be short, and each now has a list to be held against:

* **the elevation tiles**: :data:`TILES_1M`, the 1 m tiles there are for the
  three counties. A folder holding any of them is a copy of that set, and so is
  an empty or absent one beside a 10 m model. A lot on
  a tile the copy lacks (or holds cut short) is refused; a lot no listed tile
  covers is read off the 10 m model as before, and so is one on a listed tile's
  own blank ground (Gresham, Fairview, Troutdale, east Portland). A folder of other tiles
  altogether is not judged.
* **a source snapshot**: its own ``manifest.json``, which names every layer it
  was made with and that file's size.

The scan refuses a short copy before it screens a lot (:func:`refuse_short_dem`,
:func:`refuse_short_snapshot`), and names what to copy. A tool that sets up a
worker by hand meets the same refusal: :func:`stand_in` puts an
:class:`AbsentTile` where each missing tile belongs, and reading it raises.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn

#: Every 1 m tile of the three counties (USGS 3DEP, UTM 10N), as the main
#: server holds them (``data/quadfit_demw/raw/dem``, listed 2026-12-23): its
#: name and its size in bytes. A tile's name says the ground it covers
#: (:func:`tile_bounds`). A tile that is added or fetched again changes its line here.
TILES_1M: Mapping[str, int] = {
    "USGS_1M_10_x48y503_OR_PortlandMetro_B24.tif": 11050563,
    "USGS_1M_10_x48y504_OR_PortlandMetro_B24.tif": 324983752,
    "USGS_1M_10_x48y505_OR_PortlandMetro_B24.tif": 304767784,
    "USGS_1M_10_x48y506_OR_PortlandMetro_B24.tif": 184156514,
    "USGS_1M_10_x49y503_OR_PortlandMetro_B24.tif": 94451759,
    "USGS_1M_10_x49y504_OR_PortlandMetro_B24.tif": 379187710,
    "USGS_1M_10_x49y505_OR_PortlandMetro_B24.tif": 375788247,
    "USGS_1M_10_x49y506_OR_PortlandMetro_B24.tif": 168613407,
    "USGS_1M_10_x50y502_OR_PortlandMetro_B24.tif": 15992384,
    "USGS_1M_10_x50y503_OR_PortlandMetro_B24.tif": 312943886,
    "USGS_1M_10_x50y504_OR_PortlandMetro_B24.tif": 383997547,
    "USGS_1M_10_x50y505_OR_PortlandMetro_B24.tif": 374962423,
    "USGS_1M_10_x50y506_OR_PortlandMetro_B24.tif": 166454465,
    "USGS_1M_10_x51y502_OR_PortlandMetro_B24.tif": 295174551,
    "USGS_1M_10_x51y503_OR_PortlandMetro_B24.tif": 382819947,
    "USGS_1M_10_x51y504_OR_PortlandMetro_B24.tif": 376770486,
    "USGS_1M_10_x51y505_OR_PortlandMetro_B24.tif": 375035216,
    "USGS_1M_10_x51y506_OR_PortlandMetro_B24.tif": 273291157,
    "USGS_1M_10_x52y502_OR_PortlandMetro_B24.tif": 356433675,
    "USGS_1M_10_x52y503_OR_PortlandMetro_B24.tif": 371023925,
    "USGS_1M_10_x52y504_OR_PortlandMetro_B24.tif": 373891218,
    "USGS_1M_10_x52y505_OR_PortlandMetro_B24.tif": 378768600,
    "USGS_1M_10_x52y506_OR_PortlandMetro_B24.tif": 78115065,
    "USGS_1M_10_x53y502_OR_PortlandMetro_B24.tif": 323606654,
    "USGS_1M_10_x53y503_OR_PortlandMetro_B24.tif": 357397300,
    "USGS_1M_10_x53y504_OR_PortlandMetro_B24.tif": 240654218,
    "USGS_1M_10_x53y505_OR_PortlandMetro_B24.tif": 133842373,
    "USGS_1M_10_x53y506_OR_PortlandMetro_B24.tif": 9035793,
    "USGS_1M_10_x54y502_OR_PortlandMetro_B24.tif": 41420903,
    "USGS_1M_10_x54y503_OR_PortlandMetro_B24.tif": 8284904,
    "USGS_1M_10_x54y505_WA_FEMAHQ_2018_D18.tif": 6268743,
    "USGS_1M_10_x54y506_WA_FEMAHQ_2018_D18.tif": 3690265,
    "USGS_1M_10_x55y505_WA_FEMAHQ_2018_D18.tif": 132156837,
    "USGS_1M_10_x55y506_WA_FEMAHQ_2018_D18.tif": 50955916,
}
#: The tiles' projection, metres.
TILES_EPSG = 26910
#: Ground read beyond a lot's own line, metres: the foundation's window is
#: 120 ft round the building, and a drive is followed a little into the street.
AROUND_M = 60.0
#: A layer its snapshot holds; any other (deferred, retired) names no file.
HELD = ("acquired", "present")


class MissingInput(FileNotFoundError):
    """A map this lot or this run is read off is not there."""


def tile_bounds(name: str) -> tuple[float, float, float, float]:
    """The ground a USGS 1 m tile covers (left, bottom, right, top; metres):
    ``x52y502`` is the 10 km square whose north-west corner is 520,000 east,
    5,020,000 north, and 6 m round it."""
    x, y = name.split("_")[3][1:].split("y")
    left, top = int(x) * 10_000.0, int(y) * 10_000.0
    return left - 6.0, top - 10_006.0, left + 10_006.0, top + 6.0


def is_the_set(dem_dir: Path) -> bool:
    """Whether ``dem_dir`` is a copy of the listed set, short or whole."""
    return Path(dem_dir).is_dir() and any(p.name in TILES_1M for p in Path(dem_dir).glob("*.tif"))


def _coarse_held(coarse: Path) -> bool:
    return any(coarse.glob("*.tif")) if coarse.is_dir() else coarse.is_file()


def lacking_tiles(dem_dir: Path, coarse: Path | None = None) -> tuple[str, ...]:
    """The listed tiles ``dem_dir`` does not hold whole; none where it holds
    other tiles only (another set). A folder with no tile at all lacks every
    one where a 10 m model (``coarse``) would answer in their place, and none
    where nothing would: that ground is unmeasured, and says so itself."""
    empty = not any(Path(dem_dir).glob("*.tif"))
    if not is_the_set(dem_dir) and not (empty and coarse is not None and _coarse_held(Path(coarse))):
        return ()
    held = {p.name: p.stat().st_size for p in Path(dem_dir).glob("*.tif")}
    return tuple(name for name, size in TILES_1M.items() if held.get(name) != size)


def _refuse_no_coarse(dem_dir: Path, coarse: Path) -> None:
    if not _coarse_held(coarse) and is_the_set(dem_dir):
        raise MissingInput(f"no 10 m elevation model in {coarse}, for the ground no 1 m tile covers (FOLLOWUPS 339)")


def _how_to(dem_dir: Path) -> str:
    return (
        f"copy the whole set the main server holds into {dem_dir} (a tile fetched again under the same name "
        "changes its size in flats.ingest.inputs_held.TILES_1M)"
    )


class AbsentTile:
    """Stands among a reader's tiles where a listed one is missing. It covers
    the tile's ground, so a lot there finds it, and it cannot be read."""

    def __init__(self, dem_dir: Path, name: str) -> None:
        from rasterio.coords import BoundingBox

        self.name = f"{Path(dem_dir) / name} (missing)"
        self.bounds = BoundingBox(*tile_bounds(name))
        self._says = f"elevation tile {name} is missing from {dem_dir} or cut short, and this ground stands on it: " + (
            f"the coarse 10 m map would draw it flatter than it is (FOLLOWUPS 339); {_how_to(dem_dir)}"
        )

    def _refuse(self) -> NoReturn:
        raise MissingInput(self._says)

    @property
    def transform(self) -> Any:
        self._refuse()

    def read(self, *_: Any, **__: Any) -> Any:
        self._refuse()


def stand_in(reader: Any, dem_dir: Path, coarse: Path | None) -> Any:
    """``reader`` (a :class:`flats.fit.slope.Terrain` or a
    :class:`flats.foundation.terrain.Dem` over ``dem_dir`` and ``coarse``)
    with an :class:`AbsentTile` for each listed tile its copy lacks. Untouched
    where the copy is whole. A copy with no 10 m model at all is refused,
    unless the caller asked for none (``coarse`` None)."""
    if coarse is not None:
        _refuse_no_coarse(dem_dir, Path(coarse))
    if lacking := lacking_tiles(dem_dir, coarse):
        short = set(lacking)
        reader.tiles = [t for t in reader.tiles if Path(str(getattr(t, "name", ""))).name not in short]
        reader.tiles += [AbsentTile(dem_dir, name) for name in lacking]
    return reader


def refuse_short_dem(raw: Path, lots: Iterable[tuple[str, Any]], log: Any = print) -> None:
    """Refuse a run whose elevation copy (``raw``'s ``dem`` and ``dem10_utm``)
    lacks a tile one of its ``lots`` (TLID, WKB in the working CRS) stands on.
    A tile no lot of the run needs is only named."""
    dem_dir = Path(raw) / "dem"
    _refuse_no_coarse(dem_dir, Path(raw) / "dem10_utm")
    lacking = lacking_tiles(dem_dir, Path(raw) / "dem10_utm")
    if not lacking:
        return
    import numpy as np
    import shapely
    from pyproj import Transformer

    from flats.fit.slope import CRS_WORKING

    held = [(tlid, bytes(wkb)) for tlid, wkb in lots if isinstance(wkb, (bytes, bytearray, memoryview))]
    b = shapely.bounds(shapely.from_wkb([w for _, w in held])).reshape(-1, 4)
    to = Transformer.from_crs(CRS_WORKING, f"EPSG:{TILES_EPSG}", always_xy=True)
    xs, ys = to.transform(b[:, [0, 2, 0, 2]].ravel(), b[:, [1, 1, 3, 3]].ravel())
    xs, ys = np.reshape(xs, (-1, 4)), np.reshape(ys, (-1, 4))
    left, right = xs.min(axis=1) - AROUND_M, xs.max(axis=1) + AROUND_M
    bottom, top = ys.min(axis=1) - AROUND_M, ys.max(axis=1) + AROUND_M
    needed: list[str] = []
    for name in lacking:
        x0, y0, x1, y1 = tile_bounds(name)
        on = np.flatnonzero((left < x1) & (right > x0) & (bottom < y1) & (top > y0))
        if on.size:
            needed.append(f"{name} ({on.size:,} lots, {held[int(on[0])][0]} among them)")
    if needed:
        raise MissingInput(
            f"{len(needed)} elevation tiles this run's lots stand on are missing from {dem_dir} or cut short: "
            f"{', '.join(needed)}. The coarse 10 m map would answer for them and draw the ground flatter than it is; "
            + _how_to(dem_dir)
        )
    log(f"bridge: {len(lacking)} elevation tiles are not in {dem_dir}; no lot of this run stands on them")


def absent_layers(sources: Path) -> tuple[str, ...]:
    """The layers ``sources``' own manifest says it holds whose file is not
    there, or is not the size it was written at. None without a manifest."""
    listing = Path(sources) / "manifest.json"
    if not listing.is_file():
        return ()
    out = []
    for key, entry in (json.loads(listing.read_text(encoding="utf-8")).get("datasets") or {}).items():
        if entry.get("status") not in HELD:
            continue
        path = Path(sources) / str(entry.get("file") or f"{key}.geojson")
        size = entry.get("bytes")
        if not path.is_file() or (size is not None and path.stat().st_size != size):
            out.append(key)
    return tuple(out)


def refuse_short_snapshot(snapshots: Sequence[Path | None]) -> None:
    """Refuse a copy of a snapshot that lost a layer on the way: most layers
    are read only where they are there, so a lot would be answered as if the
    city mapped nothing on it."""
    for sources in dict.fromkeys(Path(s) for s in snapshots if s is not None):
        if gone := absent_layers(sources):
            raise MissingInput(
                f"{len(gone)} layers {sources / 'manifest.json'} names are missing from the snapshot or cut short: "
                f"{', '.join(gone)}. Copy the snapshot again (FOLLOWUPS 339)"
            )


__all__ = [
    "AbsentTile", "MissingInput", "TILES_1M", "absent_layers", "lacking_tiles", "refuse_short_dem",
    "refuse_short_snapshot", "stand_in", "tile_bounds",
]
