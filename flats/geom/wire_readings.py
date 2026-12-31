"""Where a named reader found the utility's map of a power line wrong (FOLLOWUPS 637).

The maps lie 10 to 25 ft off in places. ``flats/config/wire_readings.csv`` holds
the lots a person looked at on two sets of photos and found no wire where the
map draws one. The finding is about the building as it was drawn that day, so it
beats the map only while the building stands there
(:meth:`flats.geom.utility_ground.Part.read_clear`): a plan that has moved is
measured against the map again.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "config" / "wire_readings.csv"


@lru_cache(maxsize=2)
def load(path: Path = CONFIG) -> dict[str, tuple[float, float]]:
    """Each lot (its TLID with no trailing space) and the middle of the building read."""
    with path.open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(line for line in src if not line.startswith("#")))
    out: dict[str, tuple[float, float]] = {}
    for r in rows:
        tlid = (r["tlid"] or "").rstrip()
        if not tlid or tlid in out or not all((r[k] or "").strip() for k in ("address", "found", "by", "read")):
            raise ValueError(f"{path.name}: {r['tlid']!r} stands twice, or lacks its address, what was found, by whom or when")
        out[tlid] = float(r["x"]), float(r["y"])
    return out


__all__ = ["CONFIG", "load"]
