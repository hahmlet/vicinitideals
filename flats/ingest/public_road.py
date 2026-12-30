"""Lots whose way in is a private road on a public body's or an institution's own land: YELLOW (FOLLOWUPS 619).

Steph 2026-12-05, rulings.yaml ``2026-12-05-private-road-right-assumed``: where a lot's
only way in is a private road over someone else's ground, "Assume the right exists".
That is about roads built to serve private lots. The rear of 16134 SE Powell Blvd
(1S2E12DA  -01300) was GREEN on it, and its only road is the gated entrance into Powell
Butte park, on land the city's water bureau owns. A park, a school or a utility lets the
public drive on its own road and owes the lot next door nothing, so there the right is a
fact nobody has read (coordinator call, rulings.yaml ``2026-12-30-road-on-public-land``).

Asked here at the assign step, of every lot that is not RED, off three tables the scan
already read: the lot's street lines, the street map and the tax lots. A street line is
**on public land** where the map's private road or drive nearest to it (types 1700 and
1800) runs over a tax lot whose owner of record is one of :data:`OWNERS`
(``flats/config/owner_records.csv``: kinds, never names). A public street is never asked,
whoever holds the ground under it: the map says it is public. The lot is held where

* it has no other street line: neither a public street nor a private road on anybody
  else's ground; or
* the plan as drawn brings its cars in over that line.

A lot that only stands beside such a road and drives out to its own street passes
(13032 SE Ramona St beside a school's drive; 18855 SW Madeline St beside a stadium's).
An alley is not counted as another street: where it is all else a lot has, the lot is held.
An owners' association's road is not asked: it is a road that serves private lots.

A RED row is left alone, and nothing here opens a lot. With no tables to read, every lot
that rests on the assumed right is held.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flats.geom import owner_record
from flats.ingest.holds import held as hold_rows

REASON, FLAG = "ROAD_ON_PUBLIC_LAND", "ACCESS-ROAD-PUBLIC-LAND"
#: The note on a lot let through on the assumed right (:mod:`flats.score.screen`).
ASSUMED_FLAG = "ACCESS-ROAD-RIGHT-ASSUMED"
#: quadfit's tables: the street map and the tax lots.
STREETS, FABRIC = "s1_streets.parquet", "s1_lots.parquet"
#: The street map's private roads and drives.
PRIVATE_TYPES = (1700, 1800)
#: s4's kinds of street line that such a road makes, and those no car may use.
PRIVATE_KINDS = frozenset({"drive", "drive_on_lot", "drive_off_lot"})
NO_WAY_IN = frozenset({"freeway", "limited", "rail", "path"})
#: The owners whose road carries no assumed right, and the words for each.
OWNERS: Mapping[str, str] = {
    owner_record.PUBLIC: "a city, a county or another public body",
    "public_school": "a school district",
    "public_utility": "a public utility",
    "school": "a school",
    "hospital": "a hospital",
    "utility": "a utility",
    "railroad": "a railroad",
    owner_record.HOUSING: "a housing authority",
}
#: How far from its line s4 looked for a street.
REACH_FT = 50.0
#: The least of the road, beside the line, that must lie on the owner's land: less is
#: the end of a road that only meets it.
ON_FT = 10.0
#: How near a drawn drive comes to the street line it leaves over, and the least of the
#: line it must run along.
TOUCH_FT, ALONG_FT = 1.0, 3.0

ASK = "Ask the owner whether homes on this lot may use the road, or find a recorded right to it, before buying"
UNREAD = (
    "The only street this lot has is a private road over someone else's land, and who owns that land was not checked. "
    "Find a recorded right to use the road before buying"
)


@dataclass(frozen=True)
class Roads:
    """The private roads and drives, and the tax lots of :data:`OWNERS`, each with its tree."""

    ways: Any
    way_tree: Any
    names: Sequence[str]
    plots: Any
    plot_tree: Any
    #: Each such tax lot's number and its owner's kind.
    owners: Sequence[tuple[str, str]]


def roads(ways: Sequence[tuple[Any, str]], plots: Sequence[tuple[Any, str, str]]) -> Roads:
    """:class:`Roads` of ``ways`` (centreline, name) and ``plots`` (outline, TLID, kind)."""
    import shapely

    lines, shapes = [w[0] for w in ways], [p[0] for p in plots]
    return Roads(
        lines, shapely.STRtree(lines), [w[1] for w in ways], shapes, shapely.STRtree(shapes), [p[1:] for p in plots],
    )


def load(quadfit_dir: Path, records: Mapping[owner_record.Key, owner_record.Record] | None = None) -> Roads | None:
    """:class:`Roads` off quadfit's tables; None where one is not there. Read a slice at a
    time: the tax lots are a large file and few of them are kept."""
    import pyarrow.parquet as pq
    import shapely

    if not all((quadfit_dir / f).is_file() for f in (STREETS, FABRIC)):
        return None
    records = owner_record.load_rules().records if records is None else records
    kinds = {tlid: r.kind for (_county, tlid), r in records.items() if r.kind in OWNERS}
    ways: list[tuple[Any, str]] = []
    for b in pq.ParquetFile(quadfit_dir / STREETS).iter_batches(4000, columns=["name", "ftype", "type", "wkb"]):
        for r in b.to_pylist():
            if r["type"] is not None and int(r["type"]) in PRIVATE_TYPES:
                ways.append((shapely.from_wkb(r["wkb"]), " ".join(str(r[c]).strip() for c in ("name", "ftype") if r[c])))
    plots: list[tuple[Any, str, str]] = []
    for b in pq.ParquetFile(quadfit_dir / FABRIC).iter_batches(4000, columns=["TLID", "wkb"]):
        shapes = b.column(1)
        for k, t in enumerate(b.column(0).to_pylist()):
            tlid = str(t).rstrip()
            if tlid in kinds and (raw := shapes[k].as_py()) is not None:
                plots.append((shapely.make_valid(shapely.from_wkb(raw)), tlid, kinds[tlid]))
    return roads(ways, plots)


def on_public_land(line: Any, tlid: str, on: Roads) -> tuple[str, str] | None:
    """The name of the private road at the street ``line`` of the lot ``tlid`` and the kind
    of owner whose land it runs on; None where it is on nobody's of :data:`OWNERS`."""
    near = on.way_tree.query(line, predicate="dwithin", distance=REACH_FT)
    if not len(near):
        return None
    i = min(near, key=lambda i: (on.ways[i].distance(line), i))
    beside = on.ways[i].intersection(line.buffer(REACH_FT))
    best: tuple[float, str] = (0.0, "")
    for j in on.plot_tree.query(beside, predicate="intersects"):
        owner, kind = on.owners[j]
        if owner != tlid:
            best = max(best, (on.plots[j].intersection(beside).length, kind))
    return (on.names[i], best[1]) if best[0] >= min(ON_FT, beside.length / 2) and best[1] else None


def leaves_over(drawing: Any, lines: Sequence[Any]) -> int | None:
    """Which of the street ``lines`` the drawn cars come in over. The drive's meeting with
    one, else the lane's, else the court's. A lane is often drawn only as far as the front
    yard, 10 to 20 ft short of the street: there, the line straight on from the court
    through it, else the nearest. None where nothing is drawn for a car."""
    from shapely.geometry import Point

    from flats.ingest.street_paved import _onward, _shape

    plan = json.loads(drawing) if isinstance(drawing, str) and drawing else {}
    parts = [g for k in ("drive", "lane", "court") if (g := _shape(plan.get(k))) is not None]
    if not parts or not lines:
        return None
    for part in parts:
        room = part.buffer(TOUCH_FT)
        met = [room.intersection(line).length for line in lines]
        if max(met) >= ALONG_FT:
            return met.index(max(met))
    if len(parts) > 1 and (way := _onward(parts[-1], parts[0])) is not None:
        start = Point(way.coords[0])
        ahead = [(way.intersection(line).distance(start), n) for n, line in enumerate(lines) if way.intersects(line)]
        if ahead:
            return min(ahead)[1]
    far = [line.distance(parts[0]) for line in lines]
    return far.index(min(far))


def why(row: Mapping[str, Any], tlid: str, drawing: Any, on: Roads) -> str | None:
    """The words a lot with these street lines (s4 ``edges_json``, ``street_kind_json``) is
    held with, or None where it passes."""
    import shapely

    edges = json.loads(row.get("edges_json") or "[]")
    kinds = json.loads(row.get("street_kind_json") or "null")
    if not isinstance(kinds, list) or len(kinds) != len(edges):
        return None  # no kinds were read: no line is known to be a private road
    lines, found = [], []
    for e, kind in zip(edges, kinds, strict=True):
        if len(e) < 5 or e[4] != "F" or kind in NO_WAY_IN:
            continue
        line = shapely.LineString([e[:2], e[2:4]])
        lines.append(line)
        found.append(on_public_land(line, tlid, on) if kind in PRIVATE_KINDS else None)
    if not any(found):
        return None
    if all(found):
        name, kind = next(f for f in found if f)
        said = "The only street this lot has is"
    else:
        at = leaves_over(drawing, lines)
        if at is None or (hit := found[at]) is None:
            return None
        name, kind = hit
        said = "The driveway as drawn opens onto"
    called = f" ({name})" if name else ""
    return f"{said} a private road{called} on land that belongs to {OWNERS[kind]}, not a public street, so a right to use it is not assumed. {ASK}"


def plan(frame: Any, table: Mapping[str, Mapping[str, Any]], on: Roads) -> dict[str, str]:
    """TLID -> the words, for each lot of the assign ``frame`` that is held. ``table`` is
    :func:`flats.ingest.window_check.street_table`'s: a lot with two readings of its lines
    passes on both or not at all."""
    from flats.ingest.window_check import AGAIN

    out: dict[str, str] = {}
    drawn = frame["drawing"] if "drawing" in frame else [None] * len(frame)
    for tlid, colour, drawing in zip(frame["TLID"], frame["colour"], drawn, strict=True):
        t = str(tlid).rstrip()
        row = table.get(t)
        if colour == "red" or row is None or t in out:
            continue
        for read in (row, row.get(AGAIN)):
            if read and (said := why(read, t, drawing, on)):
                out[t] = said
                break
    return out


def _assumed(frame: Any) -> set[str]:
    """The lots of the ``frame``, not RED, let through on the assumed right."""
    ours = (frame["colour"] != "red") & frame["flags"].astype(str).str.contains(f'"{ASSUMED_FLAG}"', regex=False)
    return {str(t).rstrip() for t in frame.loc[ours, "TLID"]}


def run(frame: Any, quadfit_dir: Path | None) -> tuple[Any, list[str], bool]:
    """The assign ``frame`` with every such lot held, those lots, and whether the tables
    were there to ask. Where they were not, the lots on the assumed right are held."""
    from flats.ingest.window_check import LOTS, street_table

    if not len(frame):
        return frame, [], True
    on = load(quadfit_dir) if quadfit_dir is not None and (quadfit_dir / LOTS).is_file() else None
    if on is None or quadfit_dir is None:
        frame, lots = hold_rows(frame, dict.fromkeys(_assumed(frame), UNREAD), FLAG, REASON)
        return frame, lots, False
    asked: Iterable[str] = {str(t).rstrip() for t in frame.loc[frame["colour"] != "red", "TLID"]}
    frame, lots = hold_rows(frame, plan(frame, street_table(quadfit_dir, asked), on), FLAG, REASON)
    return frame, lots, True
