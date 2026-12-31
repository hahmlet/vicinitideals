"""A neighbour's way over the edge of the lot that the drawn plan stays clear of (FOLLOWUPS 642).

A person saw neighbours drive over a strip along one line of the lot. While the plan drawn
keeps off the strip the lot keeps its colour and says so, as with an easement the plan stays
out of; a GREEN whose plan stands on it, or is not drawn, is held YELLOW (rulings.yaml
``2026-12-31-neighbours-way-clear-of-the-plan-note-coordinator-call``).

``flats/config/others_ways_beside.csv`` holds the strips. Asked at the assign step of the plan
the lot has then, so a new plan is asked again and a new row needs no scan. A way measured so
that the plan is *kept* off it is :mod:`flats.geom.others_way`'s.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flats.geom import others_way

CONFIG = Path(__file__).resolve().parents[1] / "config" / "others_ways_beside.csv"
#: The drawn shapes that must keep off the strip.
PIECES = ("building", "court", "lane", "drive")


@dataclass(frozen=True)
class Way:
    tlid: str
    line: tuple[tuple[float, float], tuple[float, float]]
    depth_ft: float
    side: str
    use: str


def load(path: Path = CONFIG) -> tuple[Way, ...]:
    with path.open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(line for line in src if not line.startswith("#")))
    out = []
    for r in rows:
        line = (float(r["x1"]), float(r["y1"])), (float(r["x2"]), float(r["y2"]))
        way = Way(r["tlid"].rstrip(), line, float(r["depth_ft"]), r["side"].strip(), r["use"].strip())
        if line[0] == line[1] or way.depth_ft <= 0 or not (way.tlid and way.side and way.use):
            raise ValueError(f"{path.name}: {r['tlid']} names no line, depth, side or use")
        out.append(way)
    return tuple(out)


def on_it(drawing: str | None, way: Way) -> bool:
    """Whether the plan stands on the strip; a plan that is not drawn is taken to."""
    from shapely.geometry import LineString, Polygon

    drawn = json.loads(drawing or "{}")
    if len(drawn.get("building") or ()) < 4 or len(drawn.get("court") or ()) < 4:
        return True
    # Both sides of the line: the strip and the ground past the lot, where no plan is.
    strip = LineString(way.line).buffer(way.depth_ft, cap_style="square")
    return any(strip.intersects(Polygon(drawn[k]).buffer(0)) for k in PIECES if len(drawn.get(k) or ()) >= 4)


def run(frame: Any, ways: Iterable[Way]) -> tuple[Any, list[str], list[str]]:
    """The assign ``frame`` with every lot of ``ways`` that is not RED noted, or held YELLOW
    where its plan stands on the way; those held, and those noted."""
    from flats.ingest.holds import held
    from flats.ingest.window_check import noted

    of: dict[str, list[Way]] = {}
    for w in ways:
        of.setdefault(w.tlid, []).append(w)
    if not len(frame) or not of:
        return frame, [], []
    holds: dict[str, str] = {}
    notes: dict[Any, tuple[str, str]] = {}
    ours = frame["TLID"].map(lambda t: str(t).rstrip() in of)
    for i in frame.index[ours & (frame["colour"] != "red")]:
        tlid = str(frame.at[i, "TLID"]).rstrip()
        for w in of[tlid]:
            said = f"Neighbours drive over about {w.depth_ft:g} feet along the {w.side} of this lot to {w.use}."
            if on_it(frame.at[i, "drawing"], w):
                holds[tlid] = f"{said} Our plan stands on that ground. Find out what right they have before buying"
            else:
                notes[i] = (others_way.TAKEN_REASON, f"{said} Our plan stays clear of it. Check the title for a right of way.")
    notes = {i: n for i, n in notes.items() if str(frame.at[i, "TLID"]).rstrip() not in holds}
    frame, lots = held(frame, holds, others_way.HOLD, others_way.REASON)
    return noted(frame, notes, others_way.TAKEN), lots, sorted({str(frame.at[i, "TLID"]).rstrip() for i in notes})
