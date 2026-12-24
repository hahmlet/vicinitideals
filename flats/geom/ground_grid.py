"""The one step between the lots' grid and a ground raster's (FOLLOWUPS 510).

The lots are drawn in EPSG:2913: Oregon North, NAD83(HARN), international
feet. USGS's elevation tiles are UTM 10N and say EPSG:26910, plain NAD83, but
are made in a later realisation of it that lies within inches of the lots'.
Asked to go from 2913 to 26910, PROJ believes both names and adds the
1986-to-HARN datum step, so every slope, bank and door step was read 3.7 ft
west and 2.0 ft north of the lot until 2026-12-24. The curbs of three Portland
tiles say the same: they lie on the federal ground within about a foot of where
the projection alone puts them, and not where the datum step does.

So the step here is the projection alone. The lots' feet are taken as Oregon
North on the raster's own datum, whichever realisation of NAD83 that is, and
no datum step is left for PROJ to add. Everything that reads the ground under
a lot goes through :func:`to_ground` and :func:`from_ground`, quadfit's
``s5o_overlays.py`` too: a second transform of its own, or a tile already
moved to suit the old step, reads the ground somewhere else. Tiles of another
survey are laid on the same UTM grid first (``raw/dem_state``, FOLLOWUPS 501)
and are then read by the same step.
"""

from __future__ import annotations

from typing import Any

#: Oregon North in international feet, on each realisation of NAD83 a raster is published on.
OREGON_NORTH_FT = {"NAD83": 2269, "NAD83(HARN)": 2913, "NAD83(2011)": 6559}


def _lots_on_its_datum(crs: Any) -> Any:
    from pyproj import CRS

    geodetic = CRS.from_user_input(crs).geodetic_crs
    name = geodetic.name if geodetic is not None else str(crs)
    if name not in OREGON_NORTH_FT:
        raise ValueError(f"no settled step from the lots' grid to a raster on {name!r} (flats/geom/ground_grid.py)")
    return CRS.from_epsg(OREGON_NORTH_FT[name])


def to_ground(crs: Any) -> Any:
    """The transformer from the lots' feet to the grid of a raster in ``crs``."""
    from pyproj import Transformer

    return Transformer.from_crs(_lots_on_its_datum(crs), crs, always_xy=True)


def from_ground(crs: Any) -> Any:
    """The transformer from the grid of a raster in ``crs`` back to the lots' feet."""
    from pyproj import Transformer

    return Transformer.from_crs(crs, _lots_on_its_datum(crs), always_xy=True)


__all__ = ["OREGON_NORTH_FT", "from_ground", "to_ground"]
