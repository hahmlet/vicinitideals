"""The one step between the lots' grid and a ground raster's (FOLLOWUPS 510).

The lots are drawn in EPSG:2913: Oregon North, NAD83(HARN), international
feet. USGS's elevation tiles are UTM 10N and say EPSG:26910, plain NAD83, but
are made in a later realisation of it that lies within inches of the lots'.
Asked to go from 2913 to 26910, PROJ believes both names and adds the
1986-to-HARN datum step, so every slope, bank and door step was read 3.7 ft
west and 2.0 ft north of the lot until 2026-12-24. Portland's curb lines and
the State's own flights, laid against the federal tiles, both put the tiles
where they should be and the reading off by that much.

So the step here is the projection, and the few inches between HARN and the
2011 realisation the ground is really made in (:data:`TO_2011_FT`): the lots'
feet are taken as Oregon North on the raster's own datum, and no datum step is
left for PROJ to add. Everything that reads the ground under a lot goes
through :func:`to_ground` and :func:`from_ground`, quadfit's
``s5o_overlays.py`` too: a second transform of its own, or a tile already
moved to suit the old step, reads the ground somewhere else. Tiles of another
survey are laid on the same UTM grid first (``raw/dem_state``, FOLLOWUPS 501)
and are then read by the same step.
"""

from __future__ import annotations

from typing import Any

#: Oregon North in international feet, on each realisation of NAD83 a raster is published on.
OREGON_NORTH_FT = {"NAD83": 2269, "NAD83(HARN)": 2913, "NAD83(2011)": 6559}
#: Feet east and north from a point's HARN coordinates to its 2011 ones: NOAA's
#: published grids over the metro (east 0.17 to 0.28, north 0.45 to 0.53),
#: measured for FOLLOWUPS 501, 2026-12-24. A raster named plain NAD83 is a
#: 2011 one here: USGS writes that name on tiles made in 2011's.
TO_2011_FT = (0.24, 0.49)


class Step:
    """A pyproj transformer with a move in feet before it (or after, coming back)."""

    def __init__(self, transformer: Any, before: tuple[float, float], after: tuple[float, float]) -> None:
        self._tf, self._before, self._after = transformer, before, after

    def transform(self, x: Any, y: Any) -> tuple[Any, Any]:
        import numpy as np

        (bx, by), (ax, ay) = self._before, self._after
        single = np.ndim(x) == 0
        gx, gy = self._tf.transform(np.asarray(x, dtype=float) + bx, np.asarray(y, dtype=float) + by)
        gx, gy = gx + ax, gy + ay
        return (float(gx), float(gy)) if single else (gx, gy)


def _lots_on_its_datum(crs: Any) -> tuple[Any, tuple[float, float]]:
    from pyproj import CRS

    geodetic = CRS.from_user_input(crs).geodetic_crs
    name = geodetic.name if geodetic is not None else str(crs)
    if name not in OREGON_NORTH_FT:
        raise ValueError(f"no settled step from the lots' grid to a raster on {name!r} (flats/geom/ground_grid.py)")
    return CRS.from_epsg(OREGON_NORTH_FT[name]), (0.0, 0.0) if name == "NAD83(HARN)" else TO_2011_FT


def to_ground(crs: Any) -> Step:
    """The step from the lots' feet to the grid of a raster in ``crs``."""
    from pyproj import Transformer

    lots, move = _lots_on_its_datum(crs)
    return Step(Transformer.from_crs(lots, crs, always_xy=True), move, (0.0, 0.0))


def from_ground(crs: Any) -> Step:
    """The step from the grid of a raster in ``crs`` back to the lots' feet."""
    from pyproj import Transformer

    lots, (dx, dy) = _lots_on_its_datum(crs)
    return Step(Transformer.from_crs(crs, lots, always_xy=True), (0.0, 0.0), (-dx, -dy))


__all__ = ["OREGON_NORTH_FT", "TO_2011_FT", "Step", "from_ground", "to_ground"]
