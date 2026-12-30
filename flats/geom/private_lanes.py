"""How wide a lane on private lots is paved, and whether a truck can turn at its
end (FOLLOWUPS 587).

:mod:`flats.fit.fire_roads` reads a street's width off the gap between the
private lots either side of it, and a dead end's room to turn off the same
fabric. A private road on private lots has no gap: its centreline stands ON a
lot, so both readings say nothing and the truck was stood on it whatever it is
built to. SE Carlton St off SE 122nd Ave, Portland: about 18 ft of paving where a
truck needs 20, and 395 ft to a dead end where Portland allows 300 without a
turnaround, under two GREENs (1S2E15DD  -01700 and -02000).

Such a lane is looked at once on an aerial, into a committed table
(:data:`TABLE`), one row a stretch:

* ``path`` -- the mapped centreline of the stretch, ``x y; x y`` (EPSG:2913),
  ending at the dead end where there is one;
* ``width_ft`` -- its paving, edge to edge, where it could be measured. Under the
  place's clear width the stretch is held as recorded thin paving is
  (:func:`flats.fit.narrow_paving.thin`): FIRE-NARROW-STREET, YELLOW, never RED
  for this. ``0``: mapped, but no made way is there to see. Empty: not measured,
  and the stretch is held as one nobody looked at is;
* ``turn`` -- what the aerial shows at the path's last point: ``none`` (it just
  stops), ``room`` (a bulb, a hammerhead, or a way through), or empty, not
  looked at. Read only where the taxlots say nothing of the end.

Never counted, in a width or as room to turn: a sidewalk, and anyone's own yard,
driveway or parking (rulings.yaml 2026-12-28-private-lane-fire). Some rows are
the ends of public streets whose mapped line runs onto a private lot (SE
Stephens, NE 155th); no row makes a street private.

A stretch in no row and in no city's record is held too, YELLOW and never RED: what
nobody measured may not carry a GREEN (:func:`measured`,
:func:`flats.fit.fire_roads.lane_spans`; rulings.yaml
2026-12-30-unmeasured-private-lane). It read as wide enough until 1S101DC04000 went
GREEN on a lane 10 ft wide that no list held (FOLLOWUPS 601).

A width is the paving seen, not a survey: read to about a foot. ``source`` names
the picture and ``seen`` the day.
"""

from __future__ import annotations

import csv
import functools
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shapely.geometry import LineString

from flats.geom import curbs

#: The lanes looked at.
TABLE = Path(__file__).resolve().parents[1] / "config" / "private_lanes.csv"
#: How near a street's mapped end a row's last point must be to speak of it.
END_FT = 10.0
#: What ``turn`` may say.
NONE = "none"
ROOM = "room"
TURNS = frozenset({"", NONE, ROOM})


@dataclass(frozen=True)
class Lane:
    """One stretch of private lane, as an aerial shows it."""

    name: str
    line: LineString
    width_ft: float | None
    turn: str
    source: str
    seen: str


def _lane(row: dict[str, str], where: str) -> Lane:
    pts = [tuple(float(v) for v in p.split()) for p in row["path"].split(";")]
    if len(pts) < 2 or any(len(p) != 2 for p in pts):
        raise ValueError(f"{where}: path must be 'x y; x y; ...'")
    width = float(row["width_ft"]) if row["width_ft"].strip() else None
    turn = row["turn"].strip()
    if turn not in TURNS:
        raise ValueError(f"{where}: turn must be none, room or empty, not {turn!r}")
    if width and not 5.0 <= width <= 80.0:
        raise ValueError(f"{where}: width_ft {width:g} is no lane's")
    if width is None and not turn:
        raise ValueError(f"{where}: a row says a width or a turn")
    if not row["source"].strip() or not row["seen"].strip():
        raise ValueError(f"{where}: a row names its picture and its day")
    return Lane(row["name"], LineString(pts), width, turn, row["source"], row["seen"])


@functools.lru_cache(maxsize=4)
def load(path: Path = TABLE) -> tuple[Lane, ...]:
    """The table; a row that does not read is refused, never skipped."""
    with path.open(encoding="utf-8", newline="") as f:
        lines = [line for line in f if not line.startswith("#")]
    return tuple(_lane(row, f"{path.name} {row['name']}") for row in csv.DictReader(lines))


def widths(lanes: Iterable[Lane] | None = None) -> list[tuple[LineString, float]]:
    """Each measured stretch and its paving; one under the narrowest a recorded
    width may be (:data:`flats.geom.curbs.MIN_WIDTH_FT`, below which a city's
    figure is no street's) at that, so an 8 ft lane is held and not passed over."""
    return [(ln.line, max(ln.width_ft, curbs.MIN_WIDTH_FT)) for ln in (load() if lanes is None else lanes) if ln.width_ft is not None]


def measured(edges: Any, lanes: Iterable[Lane] | None = None) -> curbs.StreetEdges:
    """Every width known beside a street, indexed: those of ``edges`` (an acquire
    snapshot's, or None) and the lanes' measured ones."""
    held = [] if edges is None else list(zip(edges.width_geoms, edges.width_ft))
    return curbs.StreetEdges.build(widths=[*held, *widths(lanes)])


class Ends:
    """The dead ends looked at: what each shows (:data:`NONE`, :data:`ROOM`)."""

    def __init__(self, lanes: Iterable[Lane] | None = None) -> None:
        self._seen = [(ln.line.coords[-1], ln.turn) for ln in (load() if lanes is None else lanes) if ln.turn]

    def at(self, xy: Sequence[float]) -> str | None:
        """What was seen at a street's end; None where nobody looked. Two rows
        at one end that disagree read as no room."""
        got = {turn for (x, y), turn in self._seen if math.hypot(x - xy[0], y - xy[1]) <= END_FT}
        return NONE if NONE in got else ROOM if got else None


__all__ = ["END_FT", "Ends", "Lane", "NONE", "ROOM", "TABLE", "load", "measured", "widths"]
