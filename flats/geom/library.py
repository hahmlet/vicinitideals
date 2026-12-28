"""The geometry library a scan must run on, and the refusal of any other (FOLLOWUPS 574).

Every area, distance and cut a lot's answer rests on is worked out by shapely
and the GEOS it carries. Two versions could part at the edge of a limit, so one
scan runs on one version, on every machine: :func:`refuse_another` stops a run
whose own library is not the one the code was proven on, and the pool compares
:func:`loaded` of every worker with the driver's
(:data:`flats.ingest.pool.STAMP_KEYS`). Both read the library really loaded,
not the list of packages installed: a process begun before an upgrade still
runs the old one.

:data:`SHAPELY` is the version ``pyproject.toml`` and ``uv.lock`` pin;
``test_geometry_library`` holds the three together. They move only after a
proof run in which no column of any lot moved.
"""

from __future__ import annotations

import shapely

SHAPELY = "2.2.0"
GEOS = "3.14.1"


def loaded() -> dict[str, str]:
    """The library this process has loaded."""
    return {"shapely": shapely.__version__, "geos": shapely.geos_version_string}


def refuse_another() -> None:
    """Stop unless this process runs on the version the code was proven on."""
    have = loaded()
    if have != {"shapely": SHAPELY, "geos": GEOS}:
        raise RuntimeError(
            f"this machine runs shapely {have['shapely']} (GEOS {have['geos']}); this code screens on shapely "
            f"{SHAPELY} (GEOS {GEOS}) alone. Upgrade every machine first (docs/ops/compute-pool.md, "
            "'Moving the geometry library'); nothing was screened"
        )
